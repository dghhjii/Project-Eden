"""F4-B shared batch port: fake-only adapter, consumer, and API regressions."""
import asyncio
from dataclasses import replace
from functools import partial

import pytest
from fastapi.testclient import TestClient

from app import main as main_module
from app.domain.runtime import SessionRuntimeMetadata
from app.repositories.sessions import append_turn, create_session, get_session
from app.schemas import CacheMetrics, GameTurnRequest, StateDelta, StoryTurn, WorldEventRecord, WorldLocation
from app.services import jev_client, jev_simulation, social_transition
from app.services.decision_router import route_player_action
from app.services.mock_jev_client import MockJevClient
from app.services.state_transition import StateTransitionService, CURRENT_WORLD_STATE_SCHEMA_VERSION
from test_jev_simulation import make_state, make_world


def run(awaitable):
    return asyncio.run(awaitable)


def choice(selected, confidence=0.93):
    return {"type": "choice", "choice": selected, "confidence": confidence}


def reply(answers):
    return {"model": "pretend-real", "answers": answers,
            "usage": {"input_tokens": 20, "output_tokens": 3}}


def route_reply(answer=None):
    return reply({"route": choice("local_0") if answer is None else answer})


def social_reply(answer=None):
    return reply({"faction_guild": choice("internal_reform") if answer is None else answer,
                  "npc_mira": choice("seek_information")})


QUESTIONS = {"q": {"type": "choice", "instructions": " decide ",
                   "criteria": {"yes": "yes", "no": "no"}}}


@pytest.fixture(autouse=True)
def fixture_env(tmp_path, monkeypatch):
    monkeypatch.setenv("EDEN_DATABASE_PATH", str(tmp_path / "mock-jev.db"))
    monkeypatch.setenv("EDEN_BUDGET_ENABLED", "false")
    for provider in ("EDEN_PRIMARY", "EDEN_JEV"):
        for suffix in ("_INPUT_USD_PER_MILLION", "_OUTPUT_USD_PER_MILLION",
                       "_CACHED_INPUT_USD_PER_MILLION"):
            monkeypatch.setenv(provider + suffix, "")
    def no_http(*args, **kwargs):
        pytest.fail("real HTTP forbidden in port regression")
    monkeypatch.setattr(jev_client.httpx, "AsyncClient", no_http)


@pytest.mark.parametrize("state,questions", [
    ("", QUESTIONS), ("x" * 24001, QUESTIONS), ("ok", {}),
    ("ok", {str(i): {"type": "noul", "instructions": "check"} for i in range(101)}),
    ("ok", {"": {"type": "noul", "instructions": "check"}}),
    ("ok", {"q": {"type": "choice", "instructions": "check", "criteria": {"yes": "yes"}}}),
    ("ok", {"q": {"type": "score", "instructions": "check", "criteria": {}}}),
    ("ok", {"q": {"type": "noul", "instructions": "check", "criteria": {"bad": "bad"}}}),
    ("ok", {"q": {"type": "choice", "instructions": " "}}),
])
def test_both_adapters_reject_invalid_batch_before_transport(monkeypatch, state, questions):
    monkeypatch.setenv("JEV_API_KEY", "fixture-only")
    monkeypatch.setenv("JEV_ENABLED", "true")
    mock = MockJevClient()
    for client in (jev_client.JevClient(), mock):
        with pytest.raises(ValueError):
            run(client.evaluate(state, questions))
    assert mock.calls == []


@pytest.mark.parametrize("payload,valid", [
    (reply({"q": choice("yes")}), True), (reply({"q": []}), True),
    (reply({"q": choice("yes"), "extra": choice("no")}), True),
    (reply({}), False), ({"answers": []}, False), ([], False),
])
def test_real_adapter_and_mock_share_response_validation(monkeypatch, payload, valid):
    monkeypatch.setenv("JEV_API_KEY", "fixture-only")
    monkeypatch.setenv("JEV_ENABLED", "true")
    captured = []

    class FakeHTTP:
        def __init__(self, timeout):
            pass
        async def __aenter__(self):
            return self
        async def __aexit__(self, *args):
            return False
        async def post(self, url, headers, json):
            captured.append(json)
            return self
        def raise_for_status(self):
            pass
        def json(self):
            return payload

    monkeypatch.setattr(jev_client.httpx, "AsyncClient", FakeHTTP)
    mock = MockJevClient([payload])
    if valid:
        actual = run(jev_client.JevClient().evaluate({"value": 1}, QUESTIONS))
        fake = run(mock.evaluate({"value": 1}, QUESTIONS))
        assert actual.answers == fake.answers
        assert actual.usage == fake.usage
        assert fake.model == "mock-jev"
        if isinstance(payload["answers"]["q"], list):
            assert "q" not in fake.answers
    else:
        for client in (jev_client.JevClient(), mock):
            with pytest.raises(ValueError):
                run(client.evaluate({"value": 1}, QUESTIONS))
    assert len(mock.calls) == len(captured) == 1
    assert captured[0]["state"] == mock.calls[0].state == '{"value":1}'
    assert captured[0]["questions"] == mock.calls[0].questions
    assert mock.calls[0].questions["q"]["instructions"] == "decide"


def test_mock_script_is_deterministic_and_detached():
    raw = reply({"q": choice("yes")})
    mock = MockJevClient([raw, raw, TimeoutError("fixture timeout"), RuntimeError("fixture failure")])
    first = run(mock.evaluate("state", QUESTIONS))
    first.answers["q"]["choice"] = "changed"
    second = run(mock.evaluate("state", QUESTIONS))
    assert second.answers["q"]["choice"] == "yes"
    assert second.model == "mock-jev"
    assert mock.calls[0] == mock.calls[1]
    for error in (TimeoutError, RuntimeError, RuntimeError):
        with pytest.raises(error):
            run(mock.evaluate("state", QUESTIONS))
    assert len(mock.calls) == 5
    disabled = MockJevClient(configured=False)
    with pytest.raises(RuntimeError):
        run(disabled.evaluate("state", QUESTIONS))
    assert disabled.calls == []


def player_world(blocked=False):
    world = make_world()
    world.world_bible.locations = [WorldLocation(id="harbor", name="港口", description="合成港口")]
    world.opening_location_id = "harbor"
    world.opening_speaker_id = "hero"
    world.opening_present_ids = ["hero"]
    world.world_bible.characters[0].role = "玩家"
    world.world_bible.mechanics = {
        "version": 1,
        "attributes": {"energy": {"label": "精力", "kind": "integer",
                                  "default": 40, "minimum": 0, "maximum": 100}},
        "actions": {"rest": {"label": "休息", "minutes": 20,
                            "conditions": [{"attribute": "energy", "op": "gte",
                                            "value": 80 if blocked else 10}],
                            "costs": [{"attribute": "energy", "op": "add", "value": -5}]}},
    }
    return world


def player_state(day=2):
    state=make_state(day=day)
    state.schema_version=CURRENT_WORLD_STATE_SCHEMA_VERSION
    state.current_location_id="harbor"
    state.explored_location_ids=["harbor"]
    state.entity_attributes={"character:hero":{"energy":40}}
    return state


@pytest.mark.parametrize("case", ["list", "unhashable", "map", "nan", "inf", "type", "unknown", "bool"])
def test_malformed_choice_never_authorizes_local_or_social_fact(case):
    def malformed(selected):
        return {
            "list": [], "unhashable": {"choice": [selected], "confidence": 1},
            "map": {"choice": {selected: True}, "probabilities": {}},
            "nan": choice(selected, float("nan")), "inf": choice(selected, float("inf")),
            "type": {"type": "score", "choice": selected, "confidence": 1},
            "unknown": choice("not-requested"), "bool": choice(selected, True),
        }[case]
    world = player_world()
    state = player_state()
    mock = MockJevClient([route_reply(malformed("local_0")),
                          social_reply(malformed("internal_reform"))])
    request = GameTurnRequest(world=world, world_state=state, player_action="我想休息")
    control=run(route_player_action(request,jev_client=MockJevClient([route_reply()])))
    assert control.mode=="local" and control.action_id=="rest" and control.binding is not None
    route = run(route_player_action(request, jev_client=mock))
    assert route.mode == "deepseek"
    state.turn_index = 5
    runtime = SessionRuntimeMetadata()
    proposal = run(jev_simulation.propose_jev_social_simulation(
        world, make_state(day=1), state, 5, runtime_metadata=runtime, jev_client=mock,
    ))
    assert proposal is not None
    assert not proposal.faction_actions
    assert runtime.total_calls == 1
    assert len(mock.calls) == 2


def failure_reply(case):
    return {"missing": reply({}), "bad_envelope": {"answers": []},
            "timeout": TimeoutError("fixture"), "exception": RuntimeError("fixture")}[case]


FAILURES = {"missing", "bad_envelope", "timeout", "exception"}


@pytest.mark.parametrize("case", ["disabled", "budget", "not_due", "valid", "missing",
                                  "bad_envelope", "timeout", "exception", "rejected", "stale"])
def test_shared_client_consumers_and_authority(monkeypatch, case):
    world = player_world()
    state = player_state(day=2)
    state.turn_index = 5
    previous = make_state(day=2 if case == "not_due" else 1)
    request = GameTurnRequest(world=world, world_state=state, player_action="我想休息")
    runtime = SessionRuntimeMetadata()
    if case == "budget":
        monkeypatch.setenv("EDEN_BUDGET_ENABLED", "true")
        monkeypatch.setenv("EDEN_SESSION_BUDGET_USD", "1")
        runtime.budget.enabled = True
        runtime.budget.limit_usd = 1
        runtime.budget.tracking_started_turn = 1
    route_response, social_response = route_reply(), social_reply()
    if case in FAILURES:
        route_response = social_response = failure_reply(case)
    mock = MockJevClient([route_response, social_response], configured=case != "disabled")
    before = state.model_dump(mode="json")
    route = run(route_player_action(request, runtime_metadata=runtime, jev_client=mock))
    proposal = run(jev_simulation.propose_jev_social_simulation(
        world, previous, state, 5, runtime_metadata=runtime, jev_client=mock,
    ))
    assert state.model_dump(mode="json") == before
    if case == "disabled":
        assert route.reason == "jev_unavailable" and proposal is None
        assert len(mock.calls) == runtime.total_calls == 0
        return
    if case == "budget":
        assert route.reason == "budget_skipped_jev"
        assert proposal is not None and "预算保护" in proposal.warnings[0]
        assert len(mock.calls) == runtime.total_calls == 0
        return
    if case == "not_due":
        assert route.mode == "local" and proposal is None
        assert len(mock.calls) == 1 and runtime.total_calls == 0
        return
    assert len(mock.calls) == 2 and runtime.total_calls == 1
    assert runtime.usage_ledger[0].model == "mock-jev"
    assert proposal is not None
    if case in FAILURES:
        assert route.reason == "jev_request_failed"
        assert route.usage == {}
        assert proposal.warnings and not proposal.faction_actions
        accepted, warnings = StateTransitionService.apply_social_proposal(world, state, proposal)
        assert accepted.faction_states[0].cohesion == 62
        assert warnings
        return
    assert route.mode == "local" and route.action_id == "rest"
    assert len(proposal.faction_actions) == 1
    if case == "rejected":
        invalid = proposal.faction_actions[0].model_copy(update={"source_event_id": "missing"})
        proposal = replace(proposal, faction_actions=(invalid,))
    elif case == "stale":
        proposal = replace(proposal, base_digest="stale")
    accepted, warnings = StateTransitionService.apply_social_proposal(world, state, proposal)
    assert accepted.faction_states[0].cohesion == (64 if case == "valid" else 62)
    assert bool(warnings) == (case != "valid")
    assert state.model_dump(mode="json") == before


@pytest.mark.parametrize("case", ["valid", "blocked_local", "disabled", "budget", "missing",
                                  "bad_envelope", "timeout", "exception", "stale"])
def test_api_shared_mock_keeps_facts_and_usage_separate(monkeypatch, case):
    world = player_world(blocked=case == "blocked_local")
    draft = StoryTurn(chapter="草稿", narration="不可信草稿", speaker_name="主角",
                      speaker_role="玩家", dialogue="继续")
    created = create_session(world, draft)
    sid = created["session_id"]
    prior = created["world_state"].model_copy(deep=True)
    prior.turn_index = 1
    prior.day_index = 1
    prior.minute_of_day = 1430
    prior.world_time = "第 1 天 23:50"
    prior.events = [WorldEventRecord(
        id="market-dispute", turn_index=1, day_index=1, minute_of_day=1300,
        summary="货运受阻。", known_by_character_ids=["mira"], importance=3,
    )]
    prior.faction_states = make_state().faction_states
    assert append_turn(sid, "历史", draft, ["历史"], prior, 0, "prior") == 1
    prior = get_session(sid)["world_state"]
    if case == "budget":
        monkeypatch.setenv("EDEN_BUDGET_ENABLED", "true")
        monkeypatch.setenv("EDEN_SESSION_BUDGET_USD", "1")
    route_response, social_response = route_reply(), social_reply()
    if case in FAILURES:
        route_response = social_response = failure_reply(case)
    mock = MockJevClient([route_response, social_response], configured=case != "disabled")
    ephemeral_mock = MockJevClient([social_response], configured=case != "disabled")
    story_calls = []

    async def direct(request, *, runtime_metadata=None):
        story_calls.append(request.player_action)
        return draft, StateDelta(time_advance_minutes=20), "local-fallback", CacheMetrics()

    original_propose = social_transition.propose_jev_social_simulation
    async def propose(*args, **kwargs):
        proposal = await original_propose(*args, **kwargs)
        if case == "stale" and proposal is not None:
            proposal = replace(proposal, base_digest="stale")
        return proposal

    monkeypatch.setattr(main_module, "route_player_action", partial(route_player_action, jev_client=mock))
    monkeypatch.setattr(main_module, "direct_story_turn", direct)
    monkeypatch.setattr(social_transition, "propose_jev_social_simulation", propose)
    monkeypatch.setattr(main_module, "run_jev_social_simulation",
                        partial(social_transition.run_jev_social_simulation, jev_client=mock))
    client = TestClient(main_module.app)
    url = f"/api/sessions/{sid}/turns"
    request = {"player_action": "我想休息", "request_id": "mock-turn"}
    response = client.post(url, json=request)
    assert response.status_code == 200, response.text
    data = response.json()
    state = data["world_state"]
    assert not story_calls
    if case not in {"valid", "stale"}:
        assert data["execution_status"]=="read_only"
        assert state==prior.model_dump(mode="json")
        assert get_session(sid)["world_state"]==prior
        assert get_session(sid)["runtime_metadata"].total_calls==0
        expected_calls=0 if case in {"disabled","budget"} else 1
        assert len(mock.calls)==expected_calls
        assert data["recipe_usage"]["pending_calls"]==expected_calls
        replay=client.post(url,json=request)
        assert replay.status_code==409
        assert len(mock.calls)==expected_calls
        assert get_session(sid)["world_state"]==prior
    else:
        assert data["execution_status"]=="accepted"
        assert len(mock.calls)==2
        assert state["model_usage_total_calls"]==2
        assert all(entry["model"]=="mock-jev" for entry in state["model_usage"])
        assert len({entry["id"] for entry in state["model_usage"]})==2
        assert state["unpriced_model_calls"]==2
        assert state["entity_attributes"]["character:hero"]["energy"]==35
        assert state["faction_states"][0]["cohesion"]==(64 if case=="valid" else 62)
        assert any(e["event_type"]=="rule_action" for e in state["events"])
        assert any(e["event_type"]=="faction_action" for e in state["events"])==(case=="valid")
        assert get_session(sid)["world_state"].model_dump(mode="json")==state
        assert get_session(sid)["runtime_metadata"].total_calls==2
        assert client.post(url,json=request).status_code==409 and len(mock.calls)==2
    if case == "stale":
        assert any("过期或重复" in warning for warning in data["state_warnings"])
    monkeypatch.setattr(main_module, "run_jev_social_simulation",
                        partial(social_transition.run_jev_social_simulation, jev_client=ephemeral_mock))
    ephemeral = client.post("/api/game/turn", json={
        "world": world.model_dump(mode="json"), "world_state": prior.model_dump(mode="json"),
        "history": ["历史"], "player_action": "界面行动 1 等待 20",
    })
    assert ephemeral.status_code == 200, ephemeral.text
    e = ephemeral.json()["world_state"]
    assert len(ephemeral_mock.calls) == (0 if case in {"budget", "disabled"} else 1)
    assert e["model_usage_total_calls"] == len(ephemeral_mock.calls)
    assert e["faction_states"][0]["cohesion"] == (64 if case in {"valid", "blocked_local"} else 62)
    assert not [event for event in e["events"] if event["event_type"] == "rule_action"]



def test_exact_batch_limits_and_partial_missing_answers():
    questions = {f"q{i}": {"type": "noul", "instructions": "check"}
                 for i in range(100)}
    answers = {key: {"type": "noul", "value": True} for key in questions}
    incomplete = dict(answers)
    del incomplete["q99"]
    mock = MockJevClient([reply(answers), reply(incomplete)])
    result = run(mock.evaluate("x" * 24000, questions))
    assert set(result.answers) == set(questions)
    assert len(mock.calls[0].state) == 24000
    assert len(mock.calls[0].questions) == 100
    with pytest.raises(ValueError, match="omitted"):
        run(mock.evaluate("x" * 24000, questions))
    assert len(mock.calls) == 2


def test_legacy_probability_fallback_and_no_candidate_no_call():
    world = player_world()
    state = player_state(day=2)
    state.turn_index = 5
    request = GameTurnRequest(world=world, world_state=state, player_action="我想休息")
    mock = MockJevClient([
        route_reply({"choice": "local_0", "probabilities": {"local_0": 0.95}}),
        social_reply({"choice": "internal_reform", "probabilities": {"internal_reform": 0.95}}),
    ])
    runtime = SessionRuntimeMetadata()
    unavailable = run(route_player_action(request.model_copy(update={"player_action": "不休息"}),
                                           runtime_metadata=runtime, jev_client=mock))
    assert unavailable.reason == "no_unambiguous_local_rule"
    assert not mock.calls
    route = run(route_player_action(request, runtime_metadata=runtime, jev_client=mock))
    assert route.mode == "local" and route.confidence == 0.95
    proposal = run(jev_simulation.propose_jev_social_simulation(
        world, make_state(day=1), state, 5, runtime_metadata=runtime, jev_client=mock,
    ))
    assert proposal is not None and len(proposal.faction_actions) == 1
    accepted, warnings = StateTransitionService.apply_social_proposal(world, state, proposal)
    assert not warnings and accepted.faction_states[0].cohesion == 64
    assert len(mock.calls) == 2 and runtime.total_calls == 1
