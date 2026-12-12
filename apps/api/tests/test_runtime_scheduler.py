"""F4-F: real bounded scheduling, candidate arbitration and retry evidence."""
import asyncio
import json
from functools import partial

import pytest
from route_trace_assertions import capture_traces, codes, count, attempts, assert_trace
from fastapi.testclient import TestClient

from app import main as main_module
from app.database import get_connection
from app.domain.runtime import SessionRuntimeMetadata
from app.repositories.sessions import create_session, get_session
from app.schemas import (
    CacheMetrics, CharacterProfile, FactionActionProposal, FactionStateRecord,
    NPCActionProposal, NPCInteractionProposal, NPCRelationshipChangeProposal,
    StateDelta, WorldEventRecord, WorldFaction,
)
from app.services import jev_client, jev_simulation
from app.services.decision_router import ActionRoute
from app.services.event_dispatcher import EventDispatcher
from app.services.mock_jev_client import MockJevClient
from app.services.runtime_policy import SOCIAL_LIMITS
from app.services.runtime_scheduler import RuntimeScheduler, ordered_window, schedule_candidates
from app.services.social_transition import run_jev_social_simulation
from app.services.state_transition import StateTransitionService
from test_event_dispatcher import accepted, raw_event, reply, run
from test_jev_simulation import make_world, make_state
from test_state_engine import make_opening


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    monkeypatch.setenv("EDEN_DATABASE_PATH", str(tmp_path / "scheduler.db"))
    monkeypatch.setenv("EDEN_BUDGET_ENABLED", "false")
    for provider in ("EDEN_PRIMARY", "EDEN_JEV"):
        for suffix in ("_INPUT_USD_PER_MILLION", "_OUTPUT_USD_PER_MILLION",
                       "_CACHED_INPUT_USD_PER_MILLION"):
            monkeypatch.setenv(provider + suffix, "")
    def no_http(*args, **kwargs):
        pytest.fail("real HTTP forbidden")
    monkeypatch.setattr(jev_client.httpx, "AsyncClient", no_http)


def fixture():
    world, prior = make_world(), make_state()
    outcome = accepted(world, prior, [raw_event("major")])
    return world, prior, outcome


def scheduler_for(world, prior, outcome, runtime):
    return RuntimeScheduler(EventDispatcher(
        world, prior, outcome.state, outcome.state.turn_index,
        accepted_event_ids=outcome.dispatch_event_ids,
    ), outcome.state, outcome.state.turn_index, runtime)


def batch(n=60, factions=30, relationships=4):
    questions, metadata = {}, {}
    for i in range(n):
        key = f"q{i}"
        questions[key] = {"type": "choice", "instructions": "Choose", "criteria": {"a": "A", "b": "B"}}
        metadata[key] = {"entity_type": "faction" if i < factions else "npc",
                         "decision_type": "npc_relationship" if i >= n - relationships else "npc_intent"}
    return {"world": "fixture"}, questions, metadata


@pytest.mark.parametrize("case,expected", [
    ("limit", "admitted"), ("empty", "empty"), ("questions", "invalid_batch"),
    ("factions", "invalid_batch"), ("relationships", "invalid_batch"),
    ("options", "invalid_batch"), ("context", "invalid_batch"),
    ("mismatch", "invalid_batch"), ("denied", "budget_denied"),
    ("stale", "not_due_or_stale"),
])
def test_single_admission_slot_and_exact_capacity(case, expected):
    world, prior, outcome = fixture()
    runtime = SessionRuntimeMetadata()
    scheduler = scheduler_for(world, prior, outcome, runtime)
    assert scheduler.task is not None
    state = outcome.state.model_copy(deep=True)
    payload, questions, metadata = batch(
        n=0 if case == "empty" else 61 if case == "questions" else 60,
        factions=31 if case == "factions" else 30,
        relationships=5 if case == "relationships" else 4,
    )
    if case == "options":
        questions["q0"]["criteria"] = {str(i): str(i) for i in range(21)}
    if case == "context":
        payload["world"] = "x" * 24000
    if case == "mismatch":
        metadata.pop("q0")
    if case == "stale":
        state.events[-1].summary = "different"
    before = runtime.model_dump_json()
    admission = scheduler.admit_batch(state, payload, questions, metadata,
                                     budget_allowed=case != "denied")
    assert admission.reason == expected
    assert scheduler.attempts == int(case == "limit")
    assert scheduler.batches == 1
    assert scheduler.admit_batch(outcome.state, *batch(), budget_allowed=True).reason == "batch_exhausted"
    assert runtime.model_dump_json() == before  # scheduler never writes usage


@pytest.mark.parametrize("case,importance,last,day,expected", [
    ("major", 4, 2, 2, True),
    ("cooldown", 4, 3, 2, False),
    ("minor", 3, 0, 2, False),
    ("daily", 3, 4, 3, True),
    ("both", 4, 2, 3, True),
    ("replay", 4, 5, 3, False),
])
def test_actual_dispatch_cooldown_and_day_boundary(case, importance, last, day, expected):
    world, prior = make_world(), make_state()
    prior.last_jev_evaluation_turn = last
    prior.last_jev_evaluation_day = 2
    outcome = accepted(world, prior, [raw_event("major", importance=importance)])
    state = outcome.state
    state.day_index = day
    scheduler = scheduler_for(world, prior, outcome, SessionRuntimeMetadata())
    assert (scheduler.task is not None) == expected
    if expected:
        assert scheduler.task.reason == {"daily": "daily_boundary", "both": "both", "major": "major_event"}[case]


@pytest.mark.parametrize("case", ["valid", "timeout", "exception", "malformed", "low", "threshold", "denied", "disabled"])
def test_real_consumer_attempts_cannot_be_requeued(monkeypatch, case):
    world, prior, outcome = fixture()
    runtime = SessionRuntimeMetadata()
    script = reply()
    if case in {"low", "threshold"}:
        script["answers"]["faction_guild"]["confidence"] = .7999 if case == "low" else .8
    if case == "denied":
        runtime.budget.enabled = True
        runtime.budget.limit_usd = 1
        monkeypatch.setenv("EDEN_BUDGET_ENABLED", "true")
        monkeypatch.setenv("EDEN_SESSION_BUDGET_USD", "1")
    mock = MockJevClient([{
        "timeout": TimeoutError("fixture"), "exception": RuntimeError("fixture"),
        "malformed": {"answers": {}},
    }.get(case, script), reply()], configured=case != "disabled")
    dispatcher = EventDispatcher(world, prior, outcome.state, 5,
                                 accepted_event_ids=outcome.dispatch_event_ids)
    kwargs = dict(runtime_metadata=runtime, jev_client=mock, dispatcher=dispatcher)
    state = outcome.state
    before = state.model_dump_json()
    proposal = run(jev_simulation.propose_jev_social_simulation(world, prior, state, 5, **kwargs))
    attempted = case not in {"denied", "disabled"}
    assert len(mock.calls) == runtime.total_calls == int(attempted)
    assert (proposal is not None) == (case != "disabled")
    assert state.model_dump_json() == before
    assert run(jev_simulation.propose_jev_social_simulation(world, prior, state, 5, **kwargs)) is None
    if attempted:
        # Even a newly constructed dispatcher cannot requeue an attempted call
        # in the same candidate-owned runtime ledger.
        fresh = scheduler_for(world, prior, outcome, runtime)
        assert fresh.task is None and fresh.reason == "duplicate_attempt"
        assert run(jev_simulation.propose_jev_social_simulation(
            world, prior, state, 5, runtime_metadata=runtime, jev_client=mock,
        )) is None
        assert runtime.usage_ledger[0].task_type == "social_simulation"
    if proposal is not None:
        final, warnings = StateTransitionService.apply_social_proposal(world, state, proposal)
        assert final.last_jev_evaluation_turn == 5
        assert final.faction_states[0].cohesion == (64 if case in {"valid", "threshold"} else 62)
        assert run(jev_simulation.propose_jev_social_simulation(
            world, prior, final, 5, runtime_metadata=runtime, jev_client=mock)) is None
    assert len(mock.calls) == int(attempted)


def test_candidate_priority_and_no_refill():
    def npc(key, actor):
        return NPCActionProposal(id=key, character_id=actor, plan_id="p", step_id="s",
                                 action_type="prepare", summary="候选", source_event_id="event")
    def faction(key, group, actor, targets=()):
        return FactionActionProposal(id=key, faction_id=group, actor_character_ids=[actor],
                                     target_character_ids=list(targets), summary="候选", source_event_id="event")
    def talk(key, actor, target):
        return NPCInteractionProposal(id=key, actor_character_id=actor, target_character_id=target,
                                     location_id="port", summary="候选")
    def relation(source, target):
        return NPCRelationshipChangeProposal(source_character_id=source, target_character_id=target,
                                             change="unchanged", source_event_id="event")
    planned = [npc("a", "one"), npc("b", "one"), npc("c", "two"), npc("d", "three"), npc("e", "four")]
    groups = [faction("f1", "g1", "five", ["six"]), faction("f2", "g2", "five"), faction("f3", "g3", "seven")]
    talks = [talk("t1", "six", "eight"), talk("t2", "nine", "ten"), talk("t3", "eleven", "twelve")]
    result = schedule_candidates(planned, groups, talks, [relation("one", "two"), relation("one", "two"), relation("two", "one")])
    assert [x.id for x in result.npc_actions] == ["a", "c", "d"]
    assert [x.id for x in result.faction_actions] == ["f1"]
    assert [x.id for x in result.interactions] == ["t2"]
    assert [(x.source_character_id, x.target_character_id) for x in result.relationships] == [("one", "two"), ("two", "one")]
    state = make_state().model_copy(update={"turn_index": 5}, deep=True)
    state.events.append(WorldEventRecord(id="primary", turn_index=5, event_type="npc_interaction",
                                        summary="已接纳", participant_character_ids=["five", "nine"]))
    result = schedule_candidates(planned, groups, talks, [], accepted_state=state)
    assert not result.faction_actions
    assert [x.id for x in result.interactions] == ["t1"]
    assert ordered_window([("a",), ("b",), ("c",)], 2, 2) == [("c",), ("a",)]


def extend_factions(world, state, *, count=8, shared=True):
    # Real candidate builder sees these legitimate supporting representatives.
    for i in range(count):
        group = f"group-{i:02d}"
        actor = "mira" if shared else f"member-{i:02d}"
        if not shared:
            world.world_bible.characters.append(CharacterProfile(id=actor, name=actor,
                                                                  faction_ids=[group], simulation_tier="supporting"))
        else:
            world.world_bible.characters[1].faction_ids.append(group)
        world.world_bible.factions.append(WorldFaction(id=group, name=group, goal="fixture", resources=["资金"]))
        state.faction_states.append(FactionStateRecord(faction_id=group, member_character_ids=[actor],
                                                       resource_levels={"资金": 50}))


def test_real_batch_capacity_option_identity_and_deterministic_serialization():
    world, prior, outcome = fixture()
    state = outcome.state
    extend_factions(world, state, count=35, shared=False)
    for i in range(60):
        key = f"support-{i:02d}"
        world.world_bible.characters.append(CharacterProfile(id=key, name=key, simulation_tier="supporting"))
        state.events.append(WorldEventRecord(id=f"known-{i}", turn_index=3, day_index=2,
                                            minute_of_day=500, summary="线索",
                                            known_by_character_ids=[key]))
    # Conflicting normalized question identities are not overwritten.
    for key in ("collision_a", "collision a"):
        world.world_bible.characters.append(CharacterProfile(id=key, name=key, simulation_tier="supporting"))
        state.events.append(WorldEventRecord(id=key, turn_index=3, day_index=2, minute_of_day=500,
                                            summary="线索", known_by_character_ids=[key]))
    first = jev_simulation.build_social_decision_batch(world, state)
    second = jev_simulation.build_social_decision_batch(world, state)
    assert json.dumps(first, ensure_ascii=False) == json.dumps(second, ensure_ascii=False)
    payload, questions, metadata = first
    assert 0 < len(questions) <= SOCIAL_LIMITS.questions
    assert list(questions) == list(metadata)
    assert sum(k.startswith("faction_") for k in questions) <= SOCIAL_LIMITS.faction_questions
    assert "npc_collision_a" not in questions and all(meta["entity_id"] not in {"collision_a", "collision a"} for meta in metadata.values())
    assert all(2 <= len(q["criteria"]) <= SOCIAL_LIMITS.choice_options for q in questions.values())
    assert len(json.dumps(payload, ensure_ascii=False, separators=(",", ":"))) <= SOCIAL_LIMITS.state_characters
    for key, meta in metadata.items():
        if meta["decision_type"] == "npc_intent":
            assert "npc:" + meta["entity_id"] in payload["entities"]


@pytest.mark.parametrize("case", ["valid", "shared", "timeout", "denied", "rollback"])
def test_both_apis_real_schedule_order_accounting_and_retry(monkeypatch, case):
    traces = capture_traces(monkeypatch)
    world, _ = make_world(), make_state()
    if case == "shared":
        # Same actor in two legitimate groups; only first scheduled action
        # survives, although both diagnostic decisions remain.
        world.world_bible.characters[1].faction_ids.append("alpha")
        world.world_bible.factions.append(WorldFaction(id="alpha", name="alpha", goal="fixture", resources=["资金"]))
    created = create_session(world, make_opening())
    sid = created["session_id"]
    initial = get_session(sid)
    draft = make_opening()
    delta = StateDelta(time_advance_minutes=0, events=[raw_event("major")])
    if case == "denied":
        monkeypatch.setenv("EDEN_BUDGET_ENABLED", "true")
        monkeypatch.setenv("EDEN_SESSION_BUDGET_USD", "1")
    response = reply()
    if case == "shared":
        response["answers"]["faction_alpha"] = {"choice": "internal_reform", "confidence": .95}
    mock = MockJevClient([TimeoutError("fixture") if case == "timeout" else response] * 3)
    calls = []
    async def direct(request, *, runtime_metadata=None):
        return draft, delta, "local-fallback", CacheMetrics()
    async def route(request, *, runtime_metadata):
        return ActionRoute("deepseek", "no_unambiguous_local_rule", disposition="display")
    async def social(world, previous, state, turn_index, *, runtime_metadata=None, dispatcher=None):
        calls.append(turn_index)
        result = await run_jev_social_simulation(world, previous, state, turn_index,
                         runtime_metadata=runtime_metadata, dispatcher=dispatcher, jev_client=mock)
        # Retry the very same dispatcher against the original candidate:
        # no new attempt even when provider failed or budget denied.
        if runtime_metadata is not None:
            duplicate = await run_jev_social_simulation(world, previous, state, turn_index,
                        runtime_metadata=runtime_metadata, dispatcher=dispatcher, jev_client=mock)
            assert duplicate == (state, [])
        return result
    monkeypatch.setattr(main_module, "direct_story_turn", direct)
    monkeypatch.setattr(main_module, "route_player_action", route)
    monkeypatch.setattr(main_module, "run_jev_social_simulation", social)
    client = TestClient(main_module.app, raise_server_exceptions=False)
    ep = client.post("/api/game/turn", json={
        "world": world.model_dump(mode="json"), "world_state": initial["world_state"].model_dump(mode="json"),
        "history": [], "player_action": "核验"})
    assert ep.status_code == 200, ep.text
    assert_trace(traces[0], "ephemeral", "ephemeral_returned", int(case != "denied"), "fallback")
    url = f"/api/sessions/{sid}/turns"
    req = {"player_action": "核验", "request_id": "scheduler"}
    if case == "rollback":
        with get_connection() as db:
            db.execute("CREATE TRIGGER fail_schedule BEFORE INSERT ON session_turns "
                       "BEGIN SELECT RAISE(ABORT, 'rollback'); END")
        assert client.post(url, json=req).status_code == 500
        assert_trace(traces[-1], "saved", "aborted", 1, "fallback")
        after = get_session(sid)
        assert after["world_state"] == initial["world_state"]
        assert after["runtime_metadata"] == initial["runtime_metadata"]
        with get_connection() as db:
            db.execute("DROP TRIGGER fail_schedule")
    saved = client.post(url, json=req)
    assert saved.status_code == 200, saved.text
    assert_trace(traces[-1], "saved", "saved_committed", int(case != "denied"), "fallback")
    assert "duplicate_claim" in codes(traces[-1], "claim")
    assert codes(traces[0], "schedule") == ["budget_denied" if case == "denied" else "admitted"]
    assert count(traces[0], "social_port", "attempted") == int(case != "denied")
    for field in ("turn", "world_state", "model", "cache", "state_warnings"):
        assert ep.json()[field] == saved.json()[field], field
    state = saved.json()["world_state"]
    assert state["model_usage_total_calls"] == int(case != "denied")
    assert len(mock.calls) == (0 if case == "denied" else 3 if case == "rollback" else 2)
    actions = [e for e in state["events"] if e["event_type"] == "faction_action"]
    assert len(actions) == int(case in {"valid", "shared", "rollback"})
    assert count(traces[-1], "background_events", "retained") == len(actions)
    assert count(traces[-1], "scheduled_candidates", "faction_action") == len(actions)
    if case == "shared":
        assert actions[0]["actor_ref"]["id"] == "alpha"
        assert len([d for d in state["simulation_decisions"] if d["entity_type"] == "faction"]) == 2
    if mock.calls:
        assert all(call.state == mock.calls[0].state and call.questions == mock.calls[0].questions for call in mock.calls)
    loaded = get_session(sid)
    assert loaded["world_state"].model_dump(mode="json") == state
    assert loaded["runtime_metadata"].total_calls == int(case != "denied")
    n = len(mock.calls)
    assert client.post(url, json=req).status_code == 409
    assert_trace(traces[-1], "saved", "aborted", 0)
    assert len(mock.calls) == n
