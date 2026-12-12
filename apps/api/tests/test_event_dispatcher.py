"""F4-E: authoritative occurrence dispatch, real social bridge and both APIs."""
import asyncio
import json
from functools import partial

import pytest
from route_trace_assertions import capture_traces, codes, count, attempts, assert_trace
from fastapi.testclient import TestClient

from app import main as main_module
from app.database import get_connection
from app.domain.runtime import SessionRuntimeMetadata
from app.repositories.sessions import create_session, get_session, append_turn
from app.schemas import CacheMetrics, StateDelta, WorldEventRecord
from app.services import jev_client
from app.services.decision_router import ActionRoute
from app.services.event_dispatcher import EventDispatcher
from app.services.jev_simulation import propose_jev_social_simulation
from app.services.mock_jev_client import MockJevClient
from app.services.social_transition import run_jev_social_simulation
from app.services.state_transition import StateTransitionService, MAX_WORLD_EVENTS
from test_jev_simulation import make_world, make_state
from test_state_engine import make_opening


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    monkeypatch.setenv("EDEN_DATABASE_PATH", str(tmp_path / "dispatch.db"))
    monkeypatch.setenv("EDEN_BUDGET_ENABLED", "false")
    for provider in ("EDEN_PRIMARY", "EDEN_JEV"):
        for suffix in ("_INPUT_USD_PER_MILLION", "_OUTPUT_USD_PER_MILLION",
                       "_CACHED_INPUT_USD_PER_MILLION"):
            monkeypatch.setenv(provider + suffix, "")
    def no_http(*args, **kwargs):
        pytest.fail("real HTTP forbidden")
    monkeypatch.setattr(jev_client.httpx, "AsyncClient", no_http)


def run(awaitable):
    return asyncio.run(awaitable)


def raw_event(key, *, known=("mira",), importance=4, **kwargs):
    return {"id": key, "summary": f"事件 {key}", "importance": importance,
            "participant_character_ids": list(known),
            "known_by_character_ids": list(known), **kwargs}


def event(key, *, turn=5, minute=530, known=("mira",), importance=4):
    return WorldEventRecord(
        id=key, turn_index=turn, day_index=2, minute_of_day=minute,
        summary=f"事件 {key}", participant_character_ids=list(known),
        known_by_character_ids=list(known), importance=importance)


def reply(option="internal_reform"):
    return {"answers": {
        "faction_guild": {"choice": option, "confidence": .95},
        "npc_mira": {"choice": "seek_information", "confidence": .95}},
        "usage": {"input_tokens": 24, "output_tokens": 2}}


def accepted(world, prior, events):
    return StateTransitionService.apply_with_outcome(
        world, prior, StateDelta(time_advance_minutes=0, events=events),
        prior.turn_index + 1,
    )


@pytest.mark.parametrize("case", ["valid", "minor", "rejected", "same_alias",
                                  "normalized_collision", "historical_alias",
                                  "unresolved_cause", "secret", "overclaim"])
def test_f3_occurrence_authority_is_used_by_real_consumer(case):
    world, prior = make_world(), make_state()
    inputs = {
        "valid": [raw_event("a"), raw_event("b")],
        "minor": [raw_event("minor", importance=3)],
        "rejected": [raw_event("bad", location_id="missing")],
        "same_alias": [raw_event("a"), raw_event("a")],
        "normalized_collision": [raw_event("a b"), raw_event("a-b")],
        "historical_alias": [raw_event("market-dispute")],
        "unresolved_cause": [raw_event("a", caused_by_event_ids=["missing"])],
        "secret": [raw_event("a", known=("hero",))],
        "overclaim": [{**raw_event("a", known=("hero",)),
                       "known_by_character_ids": ["mira"]}],
    }[case]
    before = prior.model_dump_json()
    outcome = accepted(world, prior, inputs)
    assert outcome.status == "accepted"
    state = outcome.state
    snapshot = state.model_dump_json()
    dispatcher = EventDispatcher(world, prior, state, 5,
                                 accepted_event_ids=outcome.dispatch_event_ids)
    mock = MockJevClient([reply()])
    runtime = SessionRuntimeMetadata()
    proposal = run(propose_jev_social_simulation(
        world, prior, state, 5, runtime_metadata=runtime,
        jev_client=mock, dispatcher=dispatcher,
    ))
    assert (proposal is not None) == (case == "valid")
    assert len(mock.calls) == runtime.total_calls == int(case == "valid")
    assert state.model_dump_json() == snapshot and prior.model_dump_json() == before
    if case in {"same_alias", "normalized_collision", "unresolved_cause", "overclaim"}:
        assert not outcome.dispatch_event_ids
        # A retained canonical fact is not an unambiguous dispatch source.
        assert any(e.turn_index == 5 for e in state.events)
    if case == "valid":
        assert outcome.dispatch_event_ids == {"turn-5-a", "turn-5-b"}
        assert proposal.faction_actions
        applied, warnings = StateTransitionService.apply_social_proposal(world, state, proposal)
        assert not warnings
        assert applied.faction_states[0].cohesion == 64
        assert applied.last_jev_evaluation_turn == 5
        assert len([e for e in applied.events if e.event_type == "faction_action"]) == 1


def test_order_capacity_and_ambiguous_snapshot_ids():
    world, prior = make_world(), make_state()
    state = prior.model_copy(update={"turn_index": 5}, deep=True)
    state.events += [event("b"), event("a"), event("dup"), event("dup"),
                     event("future", minute=541), event("old", turn=4),
                     event("secret", known=("hero",))]
    before = state.model_dump_json()
    dispatcher = EventDispatcher(world, prior, state, 5)
    task = dispatcher.claim(state)
    assert task is not None and task.kind == "social_simulation"
    assert task.reason == "major_event"
    assert [source.event_id for source in task.sources] == ["b", "a"]
    assert task.sources[0].known_by == task.sources[0].participants == ("mira",)
    assert json.loads(task.sources[0].event_json)["summary"] == "事件 b"
    view = dispatcher.evidence_view(state, task)
    assert {e.id for e in view.events} == {"market-dispute", "b", "a", "old", "secret"}
    assert state.model_dump_json() == before
    assert dispatcher.claim(state) is None
    view.events[1].summary = "detached"
    assert state.events[1].summary == "事件 b"
    full = state.model_copy(update={"events": [event(f"e{i}") for i in range(MAX_WORLD_EVENTS)]})
    full_task = EventDispatcher(world, prior, full, 5).claim(full)
    assert full_task is not None
    assert [source.event_id for source in full_task.sources] == [f"e{i}" for i in range(MAX_WORLD_EVENTS)]
    oversized = full.model_copy(update={"events": full.events + [event("overflow")]})
    assert EventDispatcher(world, prior, oversized, 5).claim(oversized) is None


@pytest.mark.parametrize("case", ["removed", "replaced", "knowledge", "clock", "revision", "wrong_turn"])
def test_stale_dispatch_is_consumed_without_provider_call(case):
    world, prior = make_world(), make_state()
    outcome = accepted(world, prior, [raw_event("major")])
    state = outcome.state
    dispatcher = EventDispatcher(world, prior, state, 5, accepted_event_ids=outcome.dispatch_event_ids)
    changed = state.model_copy(deep=True)
    if case == "removed":
        changed.events = [e for e in changed.events if e.id != "turn-5-major"]
    if case == "replaced":
        changed.events[-1].summary = "不同事实"
    if case == "knowledge":
        changed.events[-1].known_by_character_ids = ["hero"]
    if case == "clock":
        changed.minute_of_day += 1
    if case == "revision":
        changed.turn_index += 1
    mock = MockJevClient([reply()])
    runtime = SessionRuntimeMetadata()
    assert run(propose_jev_social_simulation(
        world, prior, changed, 6 if case == "wrong_turn" else 5,
        runtime_metadata=runtime, jev_client=mock, dispatcher=dispatcher,
    )) is None
    assert dispatcher.claim(state) is None
    assert not mock.calls and runtime.total_calls == 0


@pytest.mark.parametrize("case", ["major", "daily", "both", "cooldown", "replay", "future_history",
                                  "same_id", "day_conflict", "day_no_event", "wrong_turn", "timeout", "exception"])
def test_existing_due_policy_and_no_self_trigger(case):
    world, prior = make_world(), make_state()
    state = prior.model_copy(update={"turn_index": 5}, deep=True)
    if case in {"major", "both", "cooldown", "replay", "timeout", "exception"}:
        state.events += [event("fresh")]
    if case in {"daily", "both", "day_conflict", "day_no_event"}:
        state.day_index = 3
    if case == "cooldown":
        state.last_jev_evaluation_turn = 3
    if case == "replay":
        state.last_jev_evaluation_turn = 5
    if case == "future_history":
        prior.events.append(event("preexisting-future"))
        state.events.append(event("preexisting-future"))
    if case in {"same_id", "day_conflict"}:
        state.events[0] = event("market-dispute")
    if case == "day_no_event":
        state.events = []
    dispatcher = EventDispatcher(world, prior, state, 5)
    mock = MockJevClient([TimeoutError("fixture") if case == "timeout"
                          else RuntimeError("fixture") if case == "exception" else reply()])
    runtime = SessionRuntimeMetadata()
    proposal = run(propose_jev_social_simulation(
        world, prior, state, 6 if case == "wrong_turn" else 5, runtime_metadata=runtime,
        jev_client=mock, dispatcher=dispatcher))
    no_task = case in {"cooldown", "replay", "future_history", "same_id", "wrong_turn"}
    assert (proposal is None) == no_task
    # Day boundary remains independent, even with no admissible major source.
    assert len(mock.calls) == (0 if no_task else 1)
    if proposal is None:
        return
    if case in {"timeout", "exception"}:
        assert proposal.warnings and not proposal.faction_actions
    if case == "day_conflict":
        assert not proposal.faction_actions
        assert "market-dispute" not in mock.calls[0].state
    assert runtime.total_calls == 1
    assert run(propose_jev_social_simulation(
        world, prior, state, 5, runtime_metadata=runtime,
        jev_client=mock, dispatcher=dispatcher)) is None
    final, _ = StateTransitionService.apply_social_proposal(world, state, proposal)
    assert final.last_jev_evaluation_turn == 5
    assert run(propose_jev_social_simulation(
        world, prior, final, 5, runtime_metadata=runtime, jev_client=mock)) is None
    assert len(mock.calls) == 1 and runtime.total_calls == 1


@pytest.mark.parametrize("case", [
    "valid", "multiple", "rejected", "collision", "secret", "disabled", "budget",
    "timeout", "removed", "replaced", "rollback",
])
def test_actual_both_apis_dispatch_and_transaction(monkeypatch, case):
    traces = capture_traces(monkeypatch)
    world = make_world()
    created = create_session(world, make_opening())
    sid = created["session_id"]
    prior = get_session(sid)["world_state"]
    # Keep the fixture on a single day; major events alone drive the batch.
    prior.events = [WorldEventRecord(id="historical", turn_index=0, day_index=prior.day_index,
                                     minute_of_day=prior.minute_of_day, summary="历史",
                                     known_by_character_ids=["mira"], importance=3)]
    # Seed disposable fixture, not an actual user save.
    with get_connection() as db:
        db.execute("UPDATE game_sessions SET world_state_json=? WHERE id=?",
                   (prior.model_dump_json(), sid))
    initial = get_session(sid)
    inputs = {
        "multiple": [raw_event("b"), raw_event("a")],
        "rejected": [raw_event("bad", location_id="missing")],
        "collision": [raw_event("dup"), raw_event("dup")],
        "secret": [raw_event("private", known=("hero",))],
    }.get(case, [raw_event("major")])
    delta = StateDelta(time_advance_minutes=0, events=inputs)
    draft = make_opening()
    draft.narration = "本轮重大事件已发生。"
    calls = []
    mock = MockJevClient([TimeoutError("fixture") if case == "timeout" else reply()] * 3,
                         configured=case != "disabled")
    if case == "budget":
        # Permit the primary fixture but deny the background provider.
        monkeypatch.setenv("EDEN_BUDGET_ENABLED", "true")
        monkeypatch.setenv("EDEN_SESSION_BUDGET_USD", "1")
    async def direct(request, *, runtime_metadata=None):
        return draft, delta, "local-fallback", CacheMetrics()
    async def route(request, *, runtime_metadata):
        return ActionRoute("deepseek", "no_unambiguous_local_rule", disposition="display")
    async def social(world, previous, state, turn_index, *, runtime_metadata=None, dispatcher=None):
        assert dispatcher is not None
        calls.append(turn_index)
        if case in {"removed", "replaced"}:
            state = state.model_copy(deep=True)
            if case == "removed":
                state.events = [e for e in state.events if e.id != "turn-1-major"]
            else:
                next(e for e in state.events if e.id == "turn-1-major").summary = "替换事实"
        return await run_jev_social_simulation(
            world, previous, state, turn_index, runtime_metadata=runtime_metadata,
            jev_client=mock, dispatcher=dispatcher)
    monkeypatch.setattr(main_module, "direct_story_turn", direct)
    monkeypatch.setattr(main_module, "route_player_action", route)
    monkeypatch.setattr(main_module, "run_jev_social_simulation", social)
    client = TestClient(main_module.app, raise_server_exceptions=False)
    ephemeral = client.post("/api/game/turn", json={
        "world": world.model_dump(mode="json"), "world_state": initial["world_state"].model_dump(mode="json"),
        "history": [], "player_action": "核验事件"})
    assert ephemeral.status_code == 200, ephemeral.text
    url = f"/api/sessions/{sid}/turns"
    request = {"player_action": "核验事件", "request_id": "dispatch"}
    if case == "rollback":
        with get_connection() as db:
            db.execute("CREATE TRIGGER reject_dispatch BEFORE INSERT ON session_turns "
                       "BEGIN SELECT RAISE(ABORT, 'dispatch rollback'); END")
        assert client.post(url, json=request).status_code == 500
        assert_trace(traces[-1], "saved", "aborted", 1, "fallback")
        after = get_session(sid)
        assert after["world_state"] == initial["world_state"]
        assert after["runtime_metadata"] == initial["runtime_metadata"]
        assert after["turn_count"] == 0
        with get_connection() as db:
            db.execute("DROP TRIGGER reject_dispatch")
    saved = client.post(url, json=request)
    assert saved.status_code == 200, saved.text
    a, b = ephemeral.json(), saved.json()
    for field in ("turn", "model", "cache", "world_state", "state_warnings"):
        assert a[field] == b[field], field
    should_call = case in {"valid", "multiple", "timeout", "rollback"}
    assert_trace(traces[0], "ephemeral", "ephemeral_returned", int(should_call), "fallback")
    assert_trace(traces[-1], "saved", "saved_committed", int(should_call), "fallback")
    for trace in (traces[0], traces[-1]):
        assert count(trace, "social_port", "attempted") == int(should_call)
        if case in {"collision", "secret", "rejected"}:
            assert codes(trace, "dispatch") == ["no_relevant_event"]
        elif case in {"removed", "replaced"}:
            assert codes(trace, "claim") == ["not_due_or_stale"]
        elif case == "budget":
            assert codes(trace, "schedule") == ["budget_denied"]
        elif case == "disabled":
            assert codes(trace, "schedule") == ["disabled"]
    assert len(mock.calls) == (3 if case == "rollback" else 2 if should_call else 0)
    assert len(calls) == (3 if case == "rollback" else 2)
    state = b["world_state"]
    assert state["model_usage_total_calls"] == int(should_call)
    faction_events = [e for e in state["events"] if e["event_type"] == "faction_action"]
    assert len(faction_events) == int(case in {"valid", "multiple", "rollback"})
    if faction_events:
        source = faction_events[0]["caused_by_event_ids"][0]
        assert source in {"turn-1-major", "turn-1-b", "turn-1-a"}
    if case in {"rejected", "removed", "replaced"}:
        assert b["turn"]["chapter"] == "事件待确认"
    if case == "timeout":
        assert any("背景决策暂不可用" in w for w in b["state_warnings"])
    if case == "budget":
        assert any("预算保护" in w for w in b["state_warnings"])
    loaded = get_session(sid)
    assert loaded["world_state"].model_dump(mode="json") == state
    assert loaded["runtime_metadata"].total_calls == int(should_call)
    n = len(mock.calls)
    assert client.post(url, json=request).status_code == 409
    assert_trace(traces[-1], "saved", "aborted", 0)
    assert len(mock.calls) == n
