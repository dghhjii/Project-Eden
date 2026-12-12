"""F4-C: real StoryDirector/coordinator with scripted completion and isolated saves."""
import asyncio
import json
from functools import partial

import pytest
from route_trace_assertions import capture_traces, codes, count, attempts, assert_trace
from fastapi.testclient import TestClient

from app import main as main_module
from app.database import get_connection
from app.repositories.sessions import create_session, get_session
from app.schemas import CacheMetrics, GameTurnRequest
from app.services import llm_client
from app.services.completion_port import CompletionResponseError
from app.services.decision_router import ActionRoute
from app.services.mock_deepseek_client import MockDeepSeekClient
from app.services.mock_jev_client import MockJevClient
from app.services.social_transition import run_jev_social_simulation
from app.services.story_director import direct_story_turn, StoryCompletionMetrics
from app.services.prompt_builder import build_story_messages
from test_source_claim_integrity import fixture
from test_state_engine import make_opening


USAGE = {"prompt_tokens": 100, "completion_tokens": 20,
         "prompt_tokens_details": {"cached_tokens": 50}}
MESSAGES = [{"role": "system", "content": "stable"}, {"role": "user", "content": "dynamic"}]


def run(awaitable):
    return asyncio.run(awaitable)


def envelope(content, usage=USAGE):
    payload = {"model": "configured-test", "choices": [{"message": {"content": content}}]}
    if usage is not None:
        payload["usage"] = usage
    return payload


def story_payload(action_id="practice", *, flat=False):
    turn = make_opening().model_dump(mode="json")
    turn["narration"] = "练习已经完成。"
    delta = {"time_advance_minutes": 0,
             "rule_actions": [{"action_id": action_id, "summary": "练习"}]}
    return json.dumps({**turn, "state_delta": delta} if flat else
                      {"turn": turn, "state_delta": delta}, ensure_ascii=False)


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    monkeypatch.setenv("EDEN_DATABASE_PATH", str(tmp_path / "completion.db"))
    monkeypatch.setenv("EDEN_BUDGET_ENABLED", "false")
    for prefix in ("EDEN_PRIMARY", "EDEN_JEV"):
        for suffix in ("_INPUT_USD_PER_MILLION", "_OUTPUT_USD_PER_MILLION",
                       "_CACHED_INPUT_USD_PER_MILLION"):
            monkeypatch.setenv(prefix + suffix, "")
    def no_http(*args, **kwargs):
        pytest.fail("real HTTP forbidden")
    monkeypatch.setattr(llm_client.httpx, "AsyncClient", no_http)


def prices(monkeypatch):
    # Synthetic estimates solely to exercise the accounting path.
    monkeypatch.setenv("EDEN_PRIMARY_INPUT_USD_PER_MILLION", "1")
    monkeypatch.setenv("EDEN_PRIMARY_OUTPUT_USD_PER_MILLION", "2")
    monkeypatch.setenv("EDEN_PRIMARY_CACHED_INPUT_USD_PER_MILLION", "0.5")


@pytest.mark.parametrize("payload,valid", [
    (envelope("hello"), True),
    (envelope([{"text": "one"}, {"text": "two"}]), True),
    (envelope("hello", None), True),
    (envelope("hello", "malformed usage"), True),
    ({"model": "returned-test", "usage": USAGE, "choices": []}, False),
    (envelope(" ", USAGE), False),
    (envelope([{"text": 42}], USAGE), False),
    ({"choices": [{"message": []}]}, False),
    ([], False),
])
def test_adapter_and_mock_share_response_contract(monkeypatch, payload, valid):
    monkeypatch.setenv("LLM_BASE_URL", "https://fixture.invalid/v1/")
    monkeypatch.setenv("LLM_API_KEY", "fixture-only")
    monkeypatch.setenv("LLM_MODEL", "explicit-configured-model")
    monkeypatch.setenv("LLM_CHAT_COMPLETIONS_PATH", "custom/completions")
    calls = []
    class FakeHTTP:
        def __init__(self, timeout):
            assert timeout.read == 240.0
        async def __aenter__(self):
            return self
        async def __aexit__(self, *args):
            return False
        async def post(self, url, headers, json):
            calls.append((url, headers, json))
            return self
        def raise_for_status(self):
            pass
        def json(self):
            return payload
    monkeypatch.setattr(llm_client.httpx, "AsyncClient", FakeHTTP)
    real = llm_client.OpenAICompatibleClient()
    mock = MockDeepSeekClient([payload])
    if valid:
        actual = run(real.complete(MESSAGES, max_tokens=9999))
        fake = run(mock.complete(MESSAGES, max_tokens=9999))
        assert actual.content == fake.content
        assert actual.usage == fake.usage
        assert fake.model == "mock-deepseek"
        assert actual.model == (payload.get("model") or real.model)
        if not isinstance(payload.get("usage"), dict):
            assert fake.usage == {}
    else:
        with pytest.raises(CompletionResponseError) as actual:
            run(real.complete(MESSAGES, max_tokens=9999))
        with pytest.raises(CompletionResponseError) as fake:
            run(mock.complete(MESSAGES, max_tokens=9999))
        assert actual.value.usage == fake.value.usage
        assert fake.value.model == "mock-deepseek"
    assert len(calls) == len(mock.calls) == 1
    url, headers, body = calls[0]
    assert url == "https://fixture.invalid/v1/custom/completions"
    assert headers["Authorization"] == "Bearer fixture-only"
    assert body == {"model": "explicit-configured-model", "messages": MESSAGES,
                    "temperature": 0.65, "max_tokens": 9999}
    assert mock.calls[0].messages == MESSAGES and mock.calls[0].max_tokens == 9999


def test_deterministic_mock_and_stable_story_prefix():
    world, state = fixture()
    request = GameTurnRequest(world=world, world_state=state, player_action="第一次")
    original = request.model_dump(mode="json")
    raw = envelope(story_payload())
    mock = MockDeepSeekClient([raw, raw, TimeoutError("fixture"), RuntimeError("fixture")])
    first = run(direct_story_turn(request, completion_client=mock))
    other = request.model_copy(update={"player_action": "第二次", "history": ["第一次"]})
    second = run(direct_story_turn(other, completion_client=mock))
    assert first[0:3] == second[0:3]
    assert mock.calls[0].messages == build_story_messages(request)
    assert mock.calls[0].messages[:2] == mock.calls[1].messages[:2]
    assert mock.calls[0].messages[-1] != mock.calls[1].messages[-1]
    assert mock.calls[0].max_tokens is None
    assert request.model_dump(mode="json") == original
    first[3].attempt.usage["prompt_tokens"] = 999
    assert second[3].attempt.usage["prompt_tokens"] == 100
    for _ in range(3):
        fallback = run(direct_story_turn(request, completion_client=mock))
        assert fallback[2] == "local-fallback"
        assert fallback[3].attempt.model == "mock-deepseek"
        assert fallback[3].attempt.usage == {}
    assert len(mock.calls) == 5
    assert set(first[3].model_dump()) == set(CacheMetrics().model_dump())


def test_unconfigured_real_and_mock_no_call(monkeypatch):
    monkeypatch.setenv("LLM_MODEL", "")
    monkeypatch.setenv("LLM_API_KEY", "fixture-only")
    monkeypatch.setenv("LLM_BASE_URL", "https://fixture.invalid")
    world, state = fixture()
    req = GameTurnRequest(world=world, world_state=state, player_action="核验")
    mock = MockDeepSeekClient(configured=False)
    for adapter in (llm_client.OpenAICompatibleClient(), mock):
        turn, delta, model, cache = run(direct_story_turn(req, completion_client=adapter))
        assert model == "local-fallback" and type(cache) is CacheMetrics
    assert mock.calls == []


FAILURE_CASES = {"json", "missing_field", "invalid_delta", "envelope", "timeout", "exception",
                 "unpriced_timeout", "unpriced_json", "budget_allowed_json"}


def script(case):
    if case in {"json", "unpriced_json", "budget_allowed_json"}:
        return envelope("{broken}")
    if case == "missing_field":
        return envelope('{"turn":{"chapter":"incomplete"}}')
    if case == "invalid_delta":
        return envelope(json.dumps({"turn": make_opening().model_dump(mode="json"),
                                    "state_delta": {"time_advance_minutes": -1}}))
    if case == "envelope":
        return {"choices": [], "usage": USAGE}
    if case in {"timeout", "unpriced_timeout"}:
        return TimeoutError("fixture")
    if case == "exception":
        return RuntimeError("fixture")
    usage = {"missing_usage": None, "total_only": {"total_tokens": 120},
             "partial_usage": {"prompt_tokens": 100},
             "zero_usage": {"prompt_tokens": 0, "completion_tokens": 0},
             "no_cache": {"prompt_tokens": 100, "completion_tokens": 20},
             "cache_clamp": {"prompt_tokens": 100, "completion_tokens": 20,
                             "prompt_tokens_details": {"cached_tokens": 900}}}.get(case, USAGE)
    return envelope(story_payload("unknown-action" if case == "rejected" else "practice",
                                  flat=case == "legacy_flat"), usage)


def wire_clients(monkeypatch, mock, social_calls):
    jev = MockJevClient(configured=False)
    monkeypatch.setattr(main_module, "direct_story_turn", partial(direct_story_turn, completion_client=mock))
    async def admitted_story(_request, *, runtime_metadata=None):
        # These cases exercise the already-admitted transport and SQL seams.
        # Production unavailable routes remain read-only, covered separately.
        return ActionRoute(mode="deepseek", reason="jev_unavailable", disposition="display")
    monkeypatch.setattr(main_module, "route_player_action", admitted_story)
    async def social(world, previous, state, turn_index, **kwargs):
        social_calls.append(state.model_usage_total_calls)
        return await run_jev_social_simulation(world, previous, state, turn_index,
                                               jev_client=jev, **kwargs)
    monkeypatch.setattr(main_module, "run_jev_social_simulation", social)
    return jev


@pytest.mark.parametrize("case", [
    "valid", "legacy_flat", "rejected", "json", "missing_field", "invalid_delta", "envelope",
    "timeout", "exception", "missing_usage", "total_only", "partial_usage", "no_cache",
    "cache_clamp", "unpriced", "unpriced_timeout", "unpriced_json", "disabled", "budget",
    "budget_allowed", "budget_allowed_json", "zero_usage",
])
def test_both_real_story_api_paths(monkeypatch, case):
    traces = capture_traces(monkeypatch)
    world, _ = fixture()
    created = create_session(world, make_opening())
    sid = created["session_id"]
    initial = get_session(sid)
    if not case.startswith("unpriced"):
        prices(monkeypatch)
    if case in {"budget", "budget_allowed", "budget_allowed_json"}:
        monkeypatch.setenv("EDEN_BUDGET_ENABLED", "true")
        monkeypatch.setenv("EDEN_SESSION_BUDGET_USD", "0.000001" if case == "budget" else "10")
        monkeypatch.setenv("EDEN_PRIMARY_MAX_OUTPUT_TOKENS", "512")
    retry = case == "budget_allowed_json"
    expected_calls = 0 if case in {"disabled", "budget"} else 2 if retry else 1
    mock = MockDeepSeekClient([script(case)] * (2 * max(1, expected_calls)), configured=case != "disabled")
    # The saved path includes accepted scene history; preflight estimates must
    # reflect each actual prompt rather than artificially matching an ephemeral one.
    from app.services import story_director as director
    from app.services.budget_manager import estimate_call_cost, load_budget_config
    real_budget_check = director.check_runtime_budget
    preflights = []
    def capture_budget(budget, provider, prompt, limit, **kwargs):
        result = real_budget_check(budget, provider, prompt, limit, **kwargs)
        preflights.append((prompt, limit, result))
        return result
    monkeypatch.setattr(director, "check_runtime_budget", capture_budget)
    social_calls = []
    jev = wire_clients(monkeypatch, mock, social_calls)
    client = TestClient(main_module.app)
    request = {"player_action": "我想练习", "request_id": "completion-turn"}
    ephemeral = client.post("/api/game/turn", json={
        "world": world.model_dump(mode="json"),
        "world_state": initial["world_state"].model_dump(mode="json"),
        "history": [], "player_action": request["player_action"],
    })
    saved = client.post(f"/api/sessions/{sid}/turns", json=request)
    assert ephemeral.status_code == saved.status_code == 200, (ephemeral.text, saved.text)
    e, s = ephemeral.json(), saved.json()
    for field in ("turn", "model"):
        assert e[field] == s[field], field
    estimated_cases = {"timeout", "exception", "missing_usage", "total_only", "partial_usage", "budget"}
    if case in estimated_cases:
        for response, preflight in zip((e, s), preflights, strict=True):
            prompt, limit, decision = preflight
            assert response["cache"]["estimated_cost_usd"] == estimate_call_cost("primary", prompt, limit)
            assert response["cache"]["estimated_cost_usd"] == decision.estimated_cost_usd
        assert {k:v for k,v in e["cache"].items() if k!="estimated_cost_usd"} == {k:v for k,v in s["cache"].items() if k!="estimated_cost_usd"}
        cost_fields={"model_usage","total_estimated_cost_usd","budget_spent_usd"}
        assert {k:v for k,v in e["world_state"].items() if k not in cost_fields} == {k:v for k,v in s["world_state"].items() if k not in cost_fields}
        for response in (e,s):
            state_row=response["world_state"]
            expected=0 if case=="budget" else response["cache"]["estimated_cost_usd"]
            assert state_row["total_estimated_cost_usd"]==pytest.approx(expected)
            if case!="budget":
                assert len(state_row["model_usage"])==1
                assert state_row["model_usage"][0]["estimated_cost_usd"]==pytest.approx(expected)
        assert [{k:v for k,v in row.items() if k!="estimated_cost_usd"} for row in e["world_state"]["model_usage"]] == [{k:v for k,v in row.items() if k!="estimated_cost_usd"} for row in s["world_state"]["model_usage"]]
    else:
        assert e["cache"]==s["cache"]
        assert e["world_state"]==s["world_state"]
    assert set(s["cache"]) == set(CacheMetrics().model_dump())
    assert len(s["state_warnings"]) == len(e["state_warnings"]) + 1
    assert not jev.calls
    no_call = case in {"disabled", "budget"}
    assert len(mock.calls) == 2 * expected_calls
    final_route = "fallback" if no_call or case in FAILURE_CASES else "deepseek"
    for trace, path, end in zip(traces, ("ephemeral", "saved"), ("ephemeral_returned", "saved_committed")):
        assert_trace(trace, path, end, expected_calls, final_route)
        assert count(trace, "story_port", "attempted") == expected_calls
        if case == "budget":
            assert codes(trace, "story_fallback") == ["budget_denied"]
            assert codes(trace, "dispatch") == ["budget_denied"]
        elif case == "disabled":
            assert codes(trace, "story_fallback") == ["disabled"]
        elif case in FAILURE_CASES:
            assert codes(trace, "story_fallback") == [
                "timeout" if "timeout" in case else "error" if case == "exception" else "invalid_response"
            ] * expected_calls
        else:
            assert codes(trace, "story_port") == ["attempted", "received", "parsed"]
        assert codes(trace, "primary_acceptance") == ["accepted"]
    assert len(traces) == 2
    assert social_calls == ([] if case == "budget" else [expected_calls, expected_calls])
    state, cache = s["world_state"], s["cache"]
    assert state["model_usage_total_calls"] == expected_calls
    if not no_call:
        assert mock.calls[0].messages[:2] == mock.calls[expected_calls].messages[:2]
        if retry:
            assert mock.calls[0].messages[:2]==mock.calls[1].messages[:2]
            assert mock.calls[2].messages[:2]==mock.calls[3].messages[:2]
        assert all(call.max_tokens == (512 if case in {"budget_allowed", "budget_allowed_json"} else None) for call in mock.calls)
        assert len(state["model_usage"])==expected_calls
        entry = state["model_usage"][-1]
        if retry:
            assert all(row["cost_source"]=="reported_usage" and row["estimated_cost_usd"]==pytest.approx(cache["estimated_cost_usd"]) for row in state["model_usage"])
        assert entry["model"] == "mock-deepseek" and entry["task_type"] == "story_turn"
        assert entry["usage_reported"] == cache["usage_reported"]
        assert entry["estimated_cost_usd"] == cache["estimated_cost_usd"]
        assert entry["cached_input_tokens"] == cache["cached_input_tokens"]
        if case in {"missing_usage", "timeout", "exception", "unpriced_timeout"}:
            assert not entry["usage_reported"]
        elif case == "total_only":
            assert entry["usage_reported"] and entry["total_tokens"] == 120
        else:
            assert entry["usage_reported"]
        if case in {"missing_usage", "total_only", "partial_usage", "timeout", "exception"}:
            assert entry["cost_source"] == "preflight_estimate" and entry["estimated_cost_usd"] > 0
        elif case.startswith("unpriced"):
            assert entry["estimated_cost_usd"] is None and state["unpriced_model_calls"] == 1
            assert entry["cost_source"] == "unavailable"
        elif case == "zero_usage":
            assert entry["cost_source"] == "reported_usage"
            assert entry["estimated_cost_usd"] == 0 and cache["cache_hit_ratio"] == 0
        else:
            assert entry["cost_source"] == "reported_usage"
            cached = 100 if case == "cache_clamp" else 0 if case == "no_cache" else 50
            assert cache["cached_input_tokens"] == cached
            assert cache["cache_hit_ratio"] == cached / 100
            assert entry["estimated_cost_usd"] == pytest.approx((100 - cached + cached * .5 + 40) / 1e6)
    accepted = not no_call and case not in FAILURE_CASES | {"rejected"}
    assert state["entity_attributes"]["character:lyra"]["energy"] == (35 if accepted else 40)
    assert any(event["id"] == "turn-1-rule-practice" for event in state["events"]) == accepted
    if accepted:
        assert s["turn"]["narration"] == "练习已经完成。"
    if case == "rejected":
        assert "不能确认执行成功" in s["turn"]["narration"]
    if case in {"budget_allowed", "budget_allowed_json"}:
        assert state["budget_spent_usd"] == pytest.approx(expected_calls * cache["estimated_cost_usd"])
    if case in FAILURE_CASES or no_call:
        assert s["model"] == ("budget-fallback" if case == "budget" else "local-fallback")
        assert s["turn"]["narration"] != "练习已经完成。"
    else:
        assert s["model"] == "mock-deepseek"
    if case == "budget":
        warnings = s["state_warnings"]
        route_i = next(i for i,w in enumerate(warnings) if "JEV 决策路由不可用" in w)
        budget_i = next(i for i,w in enumerate(warnings) if "本存档预算不足" in w)
        social_i = next(i for i,w in enumerate(warnings) if "暂停后台 JEV" in w)
        assert route_i < budget_i < social_i
        assert cache["budget_blocked"]
    loaded = get_session(sid)
    assert loaded["world_state"].model_dump(mode="json") == state
    assert loaded["runtime_metadata"].total_calls == expected_calls
    assert loaded["turn_count"] == 1
    call_count = len(mock.calls)
    assert client.post(f"/api/sessions/{sid}/turns", json=request).status_code == 409
    assert_trace(traces[-1], "saved", "aborted", 0)
    assert len(mock.calls) == call_count


@pytest.mark.parametrize("case", ["valid", "json", "timeout"])
def test_real_sql_rollback_then_same_request_retry(monkeypatch, case):
    traces = capture_traces(monkeypatch)
    world, _ = fixture()
    created = create_session(world, make_opening())
    sid = created["session_id"]
    initial = get_session(sid)
    mock = MockDeepSeekClient([script(case), script(case)])
    wire_clients(monkeypatch, mock, [])
    client = TestClient(main_module.app, raise_server_exceptions=False)
    url = f"/api/sessions/{sid}/turns"
    request = {"player_action": "我想练习", "request_id": "same-id"}
    with get_connection() as connection:
        connection.execute("""CREATE TRIGGER fail_completion BEFORE INSERT ON session_turns
            BEGIN SELECT RAISE(ABORT, 'completion rollback fixture'); END""")
    assert client.post(url, json=request).status_code == 500
    assert_trace(traces[0], "saved", "aborted", 1, "deepseek" if case == "valid" else "fallback")
    assert len(mock.calls) == 1
    after = get_session(sid)
    assert after["world_state"] == initial["world_state"]
    assert after["runtime_metadata"] == initial["runtime_metadata"]
    assert after["turn_count"] == 0
    with get_connection() as connection:
        assert connection.execute("SELECT COUNT(*) FROM session_turns").fetchone()[0] == 0
        connection.execute("DROP TRIGGER fail_completion")
    response = client.post(url, json=request)
    assert response.status_code == 200, response.text
    assert len(mock.calls) == 2
    assert_trace(traces[1], "saved", "saved_committed", 1, "deepseek" if case == "valid" else "fallback")
    loaded = get_session(sid)
    assert loaded["turn_count"] == 1
    assert loaded["runtime_metadata"].total_calls == 1
    assert loaded["runtime_metadata"].usage_ledger[0].model == "mock-deepseek"
    assert client.post(url, json=request).status_code == 409
    assert_trace(traces[2], "saved", "aborted", 0)
    assert len(mock.calls) == 2


def test_f10_expanded_completion_transport_ceiling_and_timeout(monkeypatch):
    from app.services.completion_port import prepare_completion
    from app.services.llm_client import primary_timeout_seconds
    assert prepare_completion(MESSAGES,24576).max_tokens==24576
    assert prepare_completion(MESSAGES,99999).max_tokens==24576
    assert prepare_completion(MESSAGES,8192).max_tokens==8192
    for raw,expected in (("60",60),("240",240),("600",600),("0",240),("bad",240)):
        monkeypatch.setenv("LLM_TIMEOUT_SECONDS",raw)
        assert primary_timeout_seconds()==expected


def test_f10_fallback_is_grounded_in_current_world_without_inventing_plot():
    from app.services.story_director import build_fallback_turn
    world,state=fixture()
    world.title="合成校园世界"
    for action in ("询问详情","观察附近","帮助他","前往会议室"):
        turn=build_fallback_turn(GameTurnRequest(world=world,world_state=state,player_action=action))
        assert turn.chapter==world.title
        assert turn.speaker_name==world.protagonist_name
        assert turn.scene.background_location_id==state.current_location_id
        assert "未能生成" in turn.narration
        assert "档案馆苏醒" not in turn.chapter
        assert "莉雅" not in turn.narration+turn.dialogue
        assert len(turn.choices)==3


@pytest.mark.parametrize("flat", [False, True])
def test_f10_unknown_cosmetic_mood_preserves_story_and_rule_proposal(flat):
    world, state = fixture()
    request = GameTurnRequest(world=world, world_state=state, player_action="练习")
    payload = json.loads(story_payload(flat=flat))
    turn_payload = payload if flat else payload["turn"]
    turn_payload["scene"]["mood"] = "unsupported-cosmetic-mood"
    bad_delta = json.loads(json.dumps(payload))
    bad_delta["state_delta"]["time_advance_minutes"] = -1
    mock = MockDeepSeekClient([envelope(json.dumps(payload)), envelope(json.dumps(bad_delta))])
    turn, delta, model, metrics = run(direct_story_turn(request, completion_client=mock))
    assert model == "mock-deepseek"
    assert turn.narration == "练习已经完成。"
    assert turn.scene.mood == "mystery"
    assert delta.rule_actions[0].action_id == "practice"
    assert metrics.attempt.usage == USAGE
    assert run(direct_story_turn(request, completion_client=mock))[2] == "local-fallback"
