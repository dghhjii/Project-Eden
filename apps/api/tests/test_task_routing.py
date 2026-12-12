"""F4-D: bounded classification through the actual router and both turn APIs."""
import asyncio
import json
from functools import partial

import pytest
from route_trace_assertions import capture_traces, codes, count, attempts, assert_trace
from fastapi.testclient import TestClient

from app import main as main_module
from app.repositories.sessions import create_session, get_session
from app.schemas import GameTurnRequest
from app.services.decision_router import route_player_action
from app.services.mock_deepseek_client import MockDeepSeekClient
from app.services.mock_jev_client import MockJevClient
from app.services.social_transition import run_jev_social_simulation
from app.services.story_director import direct_story_turn
from app.services.task_routing import classify_player_task
from app.services.turn_coordinator import coordinate_turn
from app.services import llm_client
from test_source_claim_integrity import fixture, story
from test_state_engine import make_opening


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    monkeypatch.setenv("EDEN_DATABASE_PATH", str(tmp_path / "routing.db"))
    monkeypatch.setenv("EDEN_BUDGET_ENABLED", "false")
    for provider in ("EDEN_PRIMARY", "EDEN_JEV"):
        for suffix in ("_INPUT_USD_PER_MILLION", "_OUTPUT_USD_PER_MILLION",
                       "_CACHED_INPUT_USD_PER_MILLION"):
            monkeypatch.setenv(provider + suffix, "")
    def no_http(*args, **kwargs):
        pytest.fail("real HTTP forbidden")
    monkeypatch.setattr(llm_client.httpx, "AsyncClient", no_http)


def choice(option="local_0", confidence=.75):
    return {"answers": {"route": {"type": "choice", "choice": option,
                                  "confidence": confidence}},
            "usage": {"input_tokens": 12, "output_tokens": 2}}


def completion(rejected=False):
    turn = make_opening().model_dump(mode="json")
    turn["narration"] = "叙事候选"
    delta = {"time_advance_minutes": 0, "events": [story("routed-story")]}
    if rejected:
        delta["rule_actions"] = [{"action_id": "not-configured", "summary": "不可信成功"}]
    return {"choices": [{"message": {"content": json.dumps(
        {"turn": turn, "state_delta": delta}, ensure_ascii=False)}}],
        "usage": {"prompt_tokens": 30, "completion_tokens": 10}}


def configure_world(world, case):
    actions = world.world_bible.mechanics["actions"]
    if case == "duplicate":
        actions["other"] = dict(actions["practice"])
    if case == "prefix_collision":
        actions["other"] = {**actions["practice"], "label": "我想练习"}
    if case == "missing_actor":
        world.protagonist_name = "不存在的主角"
    if case == "target":
        actions["practice"]["requires_target"] = True
    if case == "impact":
        actions["practice"]["minutes"] = 120
    if case == "set":
        actions["practice"]["success_effects"] = [{"attribute": "energy", "op": "set", "value": 0}]
    if case == "large":
        actions["practice"]["costs"][0]["value"] = -25
    if case == "blocked":
        actions["practice"]["conditions"] = [{"attribute": "energy", "op": "gte", "value": 80}]
    if case == "failed":
        actions["practice"]["success_percent"] = 0
    if case == "probabilistic":
        actions["practice"]["success_percent"] = 50
    if case == "invalid":
        actions["practice"]["costs"][0]["attribute"] = "undefined"


@pytest.mark.parametrize("case,text,category,initial", [
    ("plain", "练习", "deterministic_rule", "local"),
    ("plain", " 我想练习 ", "structured_intent", "jev"),
    ("plain", "我不想练习", "negated", "deepseek"),
    ("plain", "练习还是休息", "ambiguous", "deepseek"),
    ("plain", "先练习然后和她谈谈", "narrative", "deepseek"),
    ("plain", "练习陌生武器", "narrative", "deepseek"),
    ("plain", "陌生行动", "unknown", "deepseek"),
    ("plain", "摧毁城市后练习", "high_impact", "deepseek"),
    ("duplicate", "练习", "ambiguous", "deepseek"),
    ("prefix_collision", "我想练习", "ambiguous", "deepseek"),
    ("missing_actor", "练习", "invalid_context", "deepseek"),
    ("target", "练习", "target_required", "deepseek"),
    ("target", "我想练习不存在的人", "negated", "deepseek"),
    ("target", "我想练习幽灵", "narrative", "deepseek"),
    ("impact", "练习", "high_impact", "deepseek"),
    ("set", "练习", "high_impact", "deepseek"),
    ("large", "练习", "high_impact", "deepseek"),
    ("probabilistic", "练习", "structured_intent", "jev"),
    ("invalid", "练习", "invalid_context", "deepseek"),
])
def test_classification_and_no_unjustified_jev_candidate(case, text, category, initial):
    world, state = fixture()
    configure_world(world, case)
    request = GameTurnRequest(world=world, world_state=state, player_action=text)
    before = request.model_dump_json()
    eligibility = classify_player_task(request)
    assert (eligibility.category, eligibility.route) == (category, initial)
    mock = MockJevClient([choice()])
    route = asyncio.run(route_player_action(request, jev_client=mock))
    assert route.task_category == category and route.initial_route == initial
    assert route.eligibility_reason == eligibility.reason
    assert len(mock.calls) == (initial == "jev")
    assert route.mode == ("deepseek" if initial == "deepseek" else "local")
    if initial == "jev":
        assert set(mock.calls[0].questions["route"]["criteria"]) == {"deepseek", "local_0"}
        assert route.action_id == eligibility.candidate.action_id == "practice"
    if initial == "deepseek":
        assert route.action_id == "" and route.usage is None
    assert request.model_dump_json() == before


@pytest.mark.parametrize("case", [
    "exact", "blocked", "failed", "threshold", "below", "explicit_escalation",
    "wrong_choice", "malformed", "missing", "jev_timeout", "jev_disabled",
    "jev_budget", "jev_invalid_request", "primary_timeout", "primary_disabled", "primary_budget",
    "narrative", "negated", "ambiguous", "target", "impact", "unknown",
    "rejected_proposal",
])
def test_real_router_coordinator_ports_and_saved_ephemeral_policy(monkeypatch, case):
    traces = capture_traces(monkeypatch)
    world, _ = fixture()
    configure_world(world, case)
    if case == "jev_invalid_request":
        world.world_bible.genre = "x" * 25000
    sid = create_session(world, make_opening())["session_id"]
    initial = get_session(sid)
    text = {
        "exact": "练习", "blocked": "练习", "failed": "练习",
        "narrative": "先练习然后聊天", "negated": "不要练习",
        "ambiguous": "练习还是休息", "target": "练习", "impact": "练习",
        "unknown": "陌生行动", "rejected_proposal": "未知行动",
    }.get(case, "我想练习")
    reply = {
        "below": choice(confidence=.7499), "explicit_escalation": choice("deepseek", .99),
        "wrong_choice": choice("local_1", 1), "malformed": choice(["local_0"], 1),
        "missing": {"answers": {}}, "jev_timeout": TimeoutError("fixture"),
        "primary_timeout": choice("deepseek"), "primary_disabled": choice("deepseek"),
    }.get(case, choice())
    if case in {"jev_budget", "primary_budget"}:
        monkeypatch.setenv("EDEN_BUDGET_ENABLED", "true")
        monkeypatch.setenv("EDEN_SESSION_BUDGET_USD", "1")
        if case == "jev_budget":
            monkeypatch.setenv("EDEN_PRIMARY_INPUT_USD_PER_MILLION", "1")
            monkeypatch.setenv("EDEN_PRIMARY_OUTPUT_USD_PER_MILLION", "1")
    jev = MockJevClient([reply], configured=case != "jev_disabled")
    social = MockJevClient(configured=False)
    primary = MockDeepSeekClient(
        [TimeoutError("fixture")] if case == "primary_timeout"
        else [completion(case == "rejected_proposal")],
        configured=case != "primary_disabled")
    monkeypatch.setattr(main_module, "route_player_action", partial(route_player_action, jev_client=jev))
    monkeypatch.setattr(main_module, "direct_story_turn", partial(direct_story_turn, completion_client=primary))
    monkeypatch.setattr(main_module, "run_jev_social_simulation",
                        partial(run_jev_social_simulation, jev_client=social))
    candidates = []
    async def capture(*args, **kwargs):
        result = await coordinate_turn(*args, **kwargs)
        candidates.append(result)
        return result
    monkeypatch.setattr(main_module, "coordinate_turn", capture)
    client = TestClient(main_module.app)
    url = f"/api/sessions/{sid}/turns"
    request = {"player_action": text, "request_id": "route-id"}
    response = client.post(url, json=request)
    assert response.status_code == 200, response.text
    data = response.json()
    state = data["world_state"]
    # An unresolved or failed gate cannot turn into an authorized story
    # commit. Any actual routing usage remains separate from game state.
    local=case in {"exact","failed","threshold"}
    jev_called=case in {"threshold","below","explicit_escalation","wrong_choice","malformed",
                        "missing","jev_timeout","primary_timeout","primary_disabled"}
    assert len(jev.calls)==int(jev_called)
    assert not primary.calls and not social.calls
    route=candidates[0].route_decision
    assert route is not None
    expected = {"exact": "deterministic_rule", "blocked": "binding_condition_failed",
                "failed": "deterministic_rule", "threshold": "jev_confirmed_simple_action",
                "below": "jev_low_confidence", "explicit_escalation": "jev_escalated",
                "wrong_choice": "jev_low_confidence", "malformed": "jev_low_confidence",
                "missing": "jev_request_failed", "jev_timeout": "jev_request_failed",
                "jev_disabled": "jev_unavailable", "jev_budget": "budget_skipped_jev",
                "jev_invalid_request": "jev_invalid_request",
                "primary_timeout": "jev_escalated", "primary_disabled": "jev_escalated",
                "primary_budget": "budget_skipped_jev", "target":"binding_missing_argument"}.get(
                    case, "no_unambiguous_local_rule")
    assert route.reason==expected
    disposition=("execute" if local else "reject" if case=="blocked" else "need_input" if case=="target"
                 else "unavailable" if case in {"missing","jev_timeout","jev_disabled","jev_budget","primary_budget"}
                 else "unresolved")
    assert data["disposition"]==disposition
    final="local" if local else "jev" if jev_called else "fallback"
    assert candidates[0].final_route==final
    assert_trace(traces[0],"saved","saved_committed" if local else "saved_read_only",int(jev_called),final)
    assert codes(traces[0],"route_decision")==[expected]
    assert count(traces[0],"route_port","attempted")==len(jev.calls)
    assert count(traces[0],"story_port","attempted")==0
    if case=="jev_invalid_request":
        assert codes(traces[0],"route_port")==["invalid_request"]
    if local:
        assert data["execution_status"]=="accepted" and state["turn_index"]==1
        assert state["model_usage_total_calls"]==int(jev_called)
        assert [e["task_type"] for e in state["model_usage"]]==(["action_routing"] if jev_called else [])
        assert state["entity_attributes"]["character:lyra"]["energy"]==35
        assert any(e["id"]=="turn-1-rule-practice" for e in state["events"])
        if case=="failed":
            assert "未达成预期" in data["turn"]["narration"]
        if case=="exact":
            assert data["model"]=="local-rule-engine"
    else:
        assert data["execution_status"]=="read_only"
        assert state==initial["world_state"].model_dump(mode="json")
        assert data["recipe_usage"]["pending_calls"]==int(jev_called)
        assert get_session(sid)["history"]==initial["history"]
    assert not any(e["id"]=="turn-1-routed-story" for e in state["events"])
    assert get_session(sid)["runtime_metadata"].total_calls==state["model_usage_total_calls"]
    assert get_session(sid)["world_state"].model_dump(mode="json")==state
    assert client.post(url,json=request).status_code==409
    assert_trace(traces[1],"saved","aborted",0)
    assert not codes(traces[1],"candidate")
    assert len(jev.calls)==int(jev_called) and not primary.calls
    # The stateless API deliberately keeps direct StoryDirector, even for exact labels.
    ephemeral_primary = MockDeepSeekClient([completion()])
    monkeypatch.setattr(main_module, "direct_story_turn",
                        partial(direct_story_turn, completion_client=ephemeral_primary))
    monkeypatch.setenv("EDEN_BUDGET_ENABLED", "false")
    ephemeral = client.post("/api/game/turn", json={
        "world": world.model_dump(mode="json"),
        "world_state": initial["world_state"].model_dump(mode="json"),
        "history": [], "player_action": text})
    assert ephemeral.status_code == 200, ephemeral.text
    assert candidates[1].route_decision is None and candidates[1].final_route == "deepseek"
    assert_trace(traces[2], "ephemeral", "ephemeral_returned", 1, "deepseek")
    assert codes(traces[2], "initial_route") == ["direct_story"]
    assert not codes(traces[2], "route_port")
    assert len(ephemeral_primary.calls) == 1 and len(jev.calls) == int(jev_called)
    assert ephemeral.json()["world_state"]["model_usage_total_calls"] == 1
    assert not any(e["id"] == "turn-1-rule-practice" for e in ephemeral.json()["world_state"]["events"])
