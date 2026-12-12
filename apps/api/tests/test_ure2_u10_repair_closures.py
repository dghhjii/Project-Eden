"""P1-3 / P1-4 / P1-5 / P1-6 closures for the architect's eight-item repair list.

Each group here pins one confirmed defect from ``12-u10-review.md`` with a real
HTTP or SQLite exercise, and distinguishes the *bad* candidate that the review
reproduced (settle-then-clip, permanent completed activity, parent-only event,
unverified final state) from the repaired behaviour.
"""
import json

import pytest

from app.repositories.sessions import get_session
from app.schemas import WorldDefinition, WorldState
from app.services.ure_composition_checkpoint import (
    MAX_ACTIVITIES, ActivityCheckpoint, decode_activities, put_activity,
)
from app.services.ure_composition_trusted import settle_reviewed_composition
from app.services.world_profile import resolve_world_profile
from app.services.ure_composition_receipts import (
    composition_child_event_id, composition_parent_event_id,
    split_composition_event,
)
from test_world_review_lifecycle import api  # noqa: F401  (shared HTTP fixture)


def _mechanics_world(mutate):
    from test_ure2_review_repair import fixture
    world, _ = fixture()
    mutate(world.world_bible.mechanics)
    return WorldDefinition.model_validate(world.model_dump(mode="json"))


# ---------------------------------------------------------------------------
# P1-3: a non-resumable v1 recipe longer than 720 minutes refuses wholesale.
# ---------------------------------------------------------------------------

def _long_v1_world(minutes=1200, nodes=2):
    """A v1 recipe whose nodes total more than the 720-minute turn budget.

    ``rule.minutes`` itself stays within the reviewed action ceiling; the *recipe*
    (many chronological nodes) is what exceeds one turn.
    """
    per_node = max(1, minutes // nodes)

    def mutate(mechanics):
        mechanics["attributes"]["craft"] = {
            "label": "craft", "kind": "integer", "default": 10,
            "minimum": 0, "maximum": 100000, "unit": "tick"}
        for i in range(nodes):
            node_id = "practice_node" if i == 0 else f"practice_node{i}"
            mechanics["actions"][node_id] = {
                "label": f"Practice node {i}", "minutes": per_node,
                "reviewed_evolution": {
                    "version": 1, "owner_key": "character:lyra",
                    "attribute": "craft", "unit": "tick", "lower_ticks": 0,
                    "upper_ticks": 100000, "rate_ticks_per_minute": 1,
                    "direction": "increase"}}
        recipe_nodes = [
            {"node_id": "practice_node" if i == 0 else f"practice_node{i}",
             "operation": "evolution", "minutes": per_node, "writes": ["craft"]}
            for i in range(nodes)]
        edges = [["practice_node" if i == 0 else f"practice_node{i}",
                  f"practice_node{i + 1}"] for i in range(nodes - 1)]
        mechanics["actions"]["practice"] = {
            "label": "Practice", "minutes": per_node,
            "reviewed_composition": {
                "version": 1, "recipe_id": "long-v1", "nodes": recipe_nodes,
                "edges": edges, "max_total_minutes": 1000000}}
    return _mechanics_world(mutate)


def test_v1_recipe_longer_than_720_refuses_without_clipping():
    world = _long_v1_world(nodes=2)
    state = WorldState(schema_version=17, turn_index=0,
                       entity_attributes={"character:lyra": {"craft": 10}})
    from app.services.ure_composition import CompositionContractError
    with pytest.raises(CompositionContractError):
        settle_reviewed_composition(
            world, resolve_world_profile(world.world_bible).rule_package, state,
            "practice", actor_key="character:lyra",
            replay_scope=("saved", "s1"), attempt_id="turn-1-rule-practice",
            budget_minutes=720)


def test_v1_recipe_that_fits_still_settles_normally():
    world = _long_v1_world(minutes=600, nodes=1)
    state = WorldState(schema_version=17, turn_index=0,
                       entity_attributes={"character:lyra": {"craft": 10}})
    settled = settle_reviewed_composition(
        world, resolve_world_profile(world.world_bible).rule_package, state,
        "practice", actor_key="character:lyra",
        replay_scope=("saved", "s1"), attempt_id="turn-1-rule-practice",
        budget_minutes=720)
    assert settled.accepted is True
    assert settled.elapsed_minutes == 600
    assert settled.candidate_state.entity_attributes["character:lyra"]["craft"] == 610


def test_a_saved_v1_1200_minute_http_attempt_does_not_commit_effects(monkeypatch):
    """The exact review repro, over real HTTP: no 1200-minute effect against 720."""
    from fastapi.testclient import TestClient
    from app import main as main_module
    from test_ure2_u10_composition_complete import _wire
    from app.repositories.sessions import create_session
    from test_objective_contest import make_opening

    world = _long_v1_world(nodes=2)
    sid = create_session(world, make_opening(), source_name="s.txt",
                         source_text="第一章 港口\n\n灯火闪烁。")["session_id"]
    original = get_session(sid)["world_state"].model_copy(deep=True)
    _wire(monkeypatch)
    client = TestClient(main_module.app)
    response = client.post(f"/api/sessions/{sid}/turns",
                           json={"player_action": "Practice",
                                 "request_id": "long-v1"})
    assert response.status_code == 200, response.text
    stored = get_session(sid)["world_state"]
    # The refused action committed no effect and no clock time; only the ordinary
    # narrative turn advanced. The original 1200-minute settlement never ran.
    assert stored.entity_attributes["character:lyra"]["craft"] == \
        original.entity_attributes["character:lyra"]["craft"]
    assert (stored.day_index, stored.minute_of_day) == (
        original.day_index, original.minute_of_day)
    assert not any(split_composition_event(e.id) for e in stored.events)
    assert stored.ure_composition_checkpoints_json is None


# ---------------------------------------------------------------------------
# P1-4: a completed activity no longer blocks a fresh authorized invocation.
# ---------------------------------------------------------------------------

def _small_v2_world():
    def mutate(mechanics):
        mechanics["attributes"]["ore"] = {
            "label": "ore", "kind": "integer", "default": 1000,
            "minimum": 0, "maximum": 10 ** 6, "unit": "ore"}
        mechanics["attributes"]["iron"] = {
            "label": "iron", "kind": "integer", "default": 0,
            "minimum": 0, "maximum": 10 ** 6, "unit": "iron"}
        mechanics["actions"]["smelt"] = {
            "label": "Smelt", "minutes": 3,
            "reviewed_production": {
                "version": 1, "conversion_ref": "smelt",
                "input_attribute": "ore", "input_unit": "ore",
                "input_per_batch": 2, "output_attribute": "iron",
                "output_unit": "iron", "minutes_per_batch": 3,
                "requested_batches": 1,
                "grades": [{"grade": "standard", "weight": 10000,
                            "yield_per_batch": 10}]}}
        mechanics["actions"]["practice"] = {
            "label": "Practice", "minutes": 3,
            "reviewed_composition": {
                "version": 2, "recipe_id": "repeat-plan",
                "nodes": [{"node_id": "grow", "rule_id": "smelt",
                           "operation": "production", "minutes": 3,
                           "writes": ["iron", "ore"]}],
                "edges": [], "max_total_minutes": 60}}
    world = _mechanics_world(mutate)
    from app.services.ure_composition_review import (
        CompositionReviewPlan, CompositionReviewRecord,
        install_composition_review_record, normalize_recipe_entry,
    )
    from app.domain.world_review import digest_text
    entry = normalize_recipe_entry(world, "practice", source_revision="")
    install_composition_review_record(world, CompositionReviewRecord(
        version=1, plan=CompositionReviewPlan(
            version=1, source_revision=digest_text("src"), recipes=[entry]),
        status="optimal"))
    return WorldDefinition.model_validate(world.model_dump(mode="json"))


def _apply_cursor(state, settlement, world):
    from app.services.state_transition import _commit_composition_cursor
    package = resolve_world_profile(world.world_bible).rule_package
    candidate = state.model_copy(deep=True)
    for field in ("entity_attributes", "ure_progress_checkpoints_json",
                  "ure_evolution_checkpoints_json"):
        setattr(candidate, field, getattr(settlement.candidate_state, field))
    _commit_composition_cursor(
        candidate, world, settlement, settlement.activity_id,
        "practice", "character:lyra", ("saved", "s1"), package)
    return candidate


def test_a_completed_activity_does_not_block_a_fresh_invocation():
    world = _small_v2_world()
    package = resolve_world_profile(world.world_bible).rule_package
    state = WorldState(schema_version=17, turn_index=0,
                       entity_attributes={
                           "character:lyra": {"ore": 1000, "iron": 0}})
    first = settle_reviewed_composition(
        world, package, state, "practice", actor_key="character:lyra",
        replay_scope=("saved", "s1"), attempt_id="turn-1-rule-practice")
    assert first.status == "completed" and first.accepted
    after = _apply_cursor(state, first, world)
    assert decode_activities(after)[first.activity_id].completed
    second = settle_reviewed_composition(
        world, package, after, "practice", actor_key="character:lyra",
        replay_scope=("saved", "s1"), attempt_id="turn-2-rule-practice")
    assert second.accepted is True
    assert second.activity_id != first.activity_id
    assert second.cursor_after == first.cursor_after


def test_a_paused_activity_is_resumed_not_restarted():
    def mutate(mechanics):
        mechanics["attributes"]["craft"] = {
            "label": "craft", "kind": "integer", "default": 10,
            "minimum": 0, "maximum": 1000, "unit": "point"}
        mechanics["actions"]["practice_node"] = {
            "label": "Practice node", "minutes": 5,
            "reviewed_evolution": {
                "version": 1, "owner_key": "character:lyra",
                "attribute": "craft", "unit": "point", "lower_ticks": 0,
                "upper_ticks": 1000, "rate_ticks_per_minute": 1,
                "direction": "increase"}}
        mechanics["actions"]["practice"] = {
            "label": "Practice", "minutes": 10,
            "reviewed_composition": {
                "version": 2, "recipe_id": "resume-plan",
                "nodes": [
                    {"node_id": "grow", "rule_id": "practice_node",
                     "operation": "evolution", "minutes": 5,
                     "writes": ["craft"]},
                    {"node_id": "grow2", "rule_id": "practice_node",
                     "operation": "evolution", "minutes": 5,
                     "writes": ["craft"]}],
                "edges": [["grow", "grow2"]], "max_total_minutes": 60}}
    world = _mechanics_world(mutate)
    from app.services.ure_composition_review import (
        CompositionReviewPlan, CompositionReviewRecord,
        install_composition_review_record, normalize_recipe_entry,
    )
    from app.domain.world_review import digest_text
    entry = normalize_recipe_entry(world, "practice", source_revision="")
    install_composition_review_record(world, CompositionReviewRecord(
        version=1, plan=CompositionReviewPlan(
            version=1, source_revision=digest_text("src"), recipes=[entry]),
        status="optimal"))
    world = WorldDefinition.model_validate(world.model_dump(mode="json"))
    state = WorldState(schema_version=17, turn_index=0,
                       entity_attributes={"character:lyra": {"craft": 10}})
    package = resolve_world_profile(world.world_bible).rule_package
    paused = settle_reviewed_composition(
        world, package, state, "practice", actor_key="character:lyra",
        replay_scope=("saved", "s1"), attempt_id="turn-1-rule-practice",
        budget_minutes=4)
    assert paused.status == "paused"
    after = _apply_cursor(state, paused, world)
    resumed = settle_reviewed_composition(
        world, package, after, "practice", actor_key="character:lyra",
        replay_scope=("saved", "s1"), attempt_id="turn-2-rule-practice")
    assert resumed.activity_id == paused.activity_id
    assert set(resumed.cursor_after) >= set(paused.cursor_after)


def test_only_complete_markers_are_pruned_and_the_table_never_locks_play():
    world = _small_v2_world()
    state = WorldState(schema_version=17, turn_index=0)
    for index in range(MAX_ACTIVITIES):
        put_activity(state, ActivityCheckpoint(
            activity_id=f"act:done:{index:04d}", world_id=world.id,
            scope=("saved", "s1"), actor_key="character:lyra",
            source_rule_id="practice", review_revision="a" * 64,
            recipe_id="repeat-plan", recipe_digest="b" * 64,
            dependency_digest="c" * 64, status="completed", cursor=("grow#0",),
            continuation=(("grow", 1),)))
    assert len(decode_activities(state)) == MAX_ACTIVITIES
    put_activity(state, ActivityCheckpoint(
        activity_id="act:fresh:9999", world_id=world.id, scope=("saved", "s1"),
        actor_key="character:lyra", source_rule_id="practice",
        review_revision="a" * 64, recipe_id="repeat-plan",
        recipe_digest="b" * 64, dependency_digest="c" * 64,
        status="ongoing", cursor=()))
    entries = decode_activities(state)
    assert "act:fresh:9999" in entries
    assert len(entries) == MAX_ACTIVITIES
    # A second wave of finished markers cannot evict the unfinished activity.
    for index in range(MAX_ACTIVITIES):
        put_activity(state, ActivityCheckpoint(
            activity_id=f"act:more:{index:04d}", world_id=world.id,
            scope=("saved", "s1"), actor_key="character:lyra",
            source_rule_id="practice", review_revision="a" * 64,
            recipe_id="repeat-plan", recipe_digest="b" * 64,
            dependency_digest="c" * 64, status="completed", cursor=("grow#0",),
            continuation=(("grow", 1),)))
        assert "act:fresh:9999" in decode_activities(state)


# ---------------------------------------------------------------------------
# P1-5: reserved parent + exactly one audited child event per instance.
# ---------------------------------------------------------------------------

def test_reserved_parent_and_child_events_are_bound_in_a_saved_turn(api, monkeypatch):
    from test_ure2_u10_composition_matrix import _review
    from app.repositories.composition_audits import read_composition_audit
    from test_ure2_u10_composition_matrix import _run
    from test_ure2_u10_composition_complete import _wire
    from fastapi.testclient import TestClient
    from app import main as main_module

    saved = _review(api, monkeypatch)
    sid = saved["session_id"]
    _wire(monkeypatch)
    client = TestClient(main_module.app)
    response = _run(client, sid, "Run workshop", "evidence-1")
    assert response.status_code == 200, response.text
    state = WorldState.model_validate(response.json()["world_state"])
    audit = read_composition_audit(sid, 1)
    parent = audit.event_id
    assert split_composition_event(parent) == (parent, None)
    audited = [r for r in audit.receipts if r.operation in ("check", "contest")]
    assert audited, "the workshop recipe contains an audited contest node"
    children = {}
    for event in state.events:
        split = split_composition_event(event.id)
        if split is not None and split[1] is not None:
            children[event.id] = event
    assert set(children) == {r.event_id for r in audited}
    for receipt in audited:
        event = children[receipt.event_id]
        assert event.caused_by_event_ids == [parent]
        assert event.source_action_id == receipt.event_id
        assert event.actor_ref.storage_key == "character:lyra"
        if receipt.operation == "contest":
            assert [r.storage_key for r in event.target_refs] == [receipt.target_key]
        assert set(event.known_by_character_ids) == set(
            event.participant_character_ids)
        assert event.summary == receipt.summary


def _saved_candidate(api, monkeypatch):
    """Build a real saved composition candidate (turn/audits) for one session."""
    import asyncio
    from test_ure2_u10_composition_matrix import _review
    from test_ure2_u10_composition_complete import _wire
    from app.schemas import GameTurnRequest
    from app.services.turn_coordinator import coordinate_turn
    from app.services.story_director import direct_story_turn
    from app.services.social_transition import run_jev_social_simulation
    from app.services.mock_jev_client import MockJevClient
    from app.services.mock_deepseek_client import MockDeepSeekClient
    from app.services.decision_router import route_player_action
    from test_completion_port import envelope

    saved = _review(api, monkeypatch)
    sid = saved["session_id"]
    session = get_session(sid)
    _wire(monkeypatch)
    payload = {"turn": {"chapter": "x", "narration": "n", "speaker_name": "Lyra",
                        "speaker_role": "Player", "dialogue": "ok", "choices": []},
               "state_delta": {"time_advance_minutes": 0}}
    primary = MockDeepSeekClient([envelope(json.dumps(payload, ensure_ascii=False))])
    jev = MockJevClient(configured=False)

    from app.main import _saved_option_scope
    from app.services.structured_actions import catalogue_page, resolve_selection
    scope=_saved_option_scope(sid,session)
    options,_,_=catalogue_page(session["world"],session["world_state"],scope,contest_review=session["world_review"])
    issued=next(o for o in options if o.selection.action_id=="plan")
    structured=resolve_selection(session["world"],session["world_state"],issued.selection,scope,
                                 contest_review=session["world_review"])
    assert structured is not None
    async def run():
        request = GameTurnRequest(world=session["world"],
                                  world_state=session["world_state"],
                                  history=session["history"],
                                  player_action=structured.action_label)
        request._action_scope=scope
        return await coordinate_turn(
            request,
            direct_story=lambda r, **kw: direct_story_turn(
                r, completion_client=primary, **kw),
            run_social=lambda *a, **k: run_jev_social_simulation(
                *a, jev_client=jev, **k),
            route_player=route_player_action,
            runtime_metadata=session["runtime_metadata"],
            replay_scope=("saved", sid), world_review=session["world_review"],
            structured_route=structured)

    candidate = asyncio.run(run())
    assert candidate.composition_audits
    return sid, session, candidate


def test_missing_or_extra_child_evidence_fails_closed(api, monkeypatch):
    from app.repositories.sessions import append_turn
    sid, session, candidate = _saved_candidate(api, monkeypatch)

    def attempt(state):
        return append_turn(
            sid, "Run workshop", candidate.turn,
            session["history"] + ["Run workshop"], state, session["turn_count"],
            "evidence-forge",
            runtime_metadata=candidate.runtime_metadata,
            expected_runtime_metadata=session["runtime_metadata"],
            expected_database_generation=session["database_generation"],
            composition_audits=candidate.composition_audits)

    from app.services.ure_composition_receipts import split_composition_event
    baseline_children = [e for e in candidate.world_state.events
                         if (split := split_composition_event(e.id))
                         and split[1] is not None]
    assert baseline_children
    missing = candidate.world_state.model_copy(deep=True)
    missing.events = [e for e in missing.events if e.id != baseline_children[0].id]
    with pytest.raises(ValueError):
        attempt(missing)
    extra = candidate.world_state.model_copy(deep=True)
    extra.events.append(baseline_children[0].model_copy(
        deep=True, update={"id": baseline_children[0].id + "-swapped"}))
    with pytest.raises(ValueError):
        attempt(extra)
    # A swapped audience (target dropped) is refused.
    swapped = candidate.world_state.model_copy(deep=True)
    for event in swapped.events:
        if event.id == baseline_children[0].id:
            event.known_by_character_ids = []
            event.participant_character_ids = ["nonexistent"]
    with pytest.raises(ValueError):
        attempt(swapped)
    assert get_session(sid)["turn_count"] == session["turn_count"]
    assert attempt(candidate.world_state) == session["turn_count"] + 1


def test_a_genuine_reserved_event_with_cleared_evidence_columns_is_detected(api, monkeypatch):
    from test_ure2_u10_composition_matrix import _review
    from test_ure2_u10_composition_matrix import _run
    from test_ure2_u10_composition_complete import _wire
    from app.database import get_connection
    from fastapi.testclient import TestClient
    from app import main as main_module

    saved = _review(api, monkeypatch)
    sid = saved["session_id"]
    _wire(monkeypatch)
    client = TestClient(main_module.app)
    assert _run(client, sid, "Run workshop", "clear-evidence").status_code == 200
    with get_connection() as connection:
        connection.execute(
            "UPDATE session_turns SET composition_audit_json=NULL, "
            "composition_audit_action_id=NULL, composition_audit_commitment=NULL "
            "WHERE session_id=?", (sid,))
        connection.commit()
    with pytest.raises(ValueError):
        get_session(sid)


def test_story_text_mentioning_the_reserved_namespace_stays_ordinary(api, monkeypatch):
    from test_ure2_u10_composition_matrix import _review
    from app.services.state_transition import StateTransitionService
    from app.schemas import StateDelta
    saved = _review(api, monkeypatch)
    sid = saved["session_id"]
    session = get_session(sid)
    parent = composition_parent_event_id(
        session["world"].id, "practice", 1, "character:lyra")
    outcome = StateTransitionService.apply_with_outcome(
        session["world"], session["world_state"],
        StateDelta(time_advance_minutes=1, events=[{
            "id": composition_child_event_id(parent, "judge", 0),
            "summary": "ordinary story text mentioning the namespace"}]),
        session["turn_count"] + 1, player_action="wait",
        replay_scope=("saved", sid))
    assert outcome.status == "accepted", outcome.warnings
    assert not any(split_composition_event(e.id)
                   for e in outcome.state.events if e.turn_index == 1)


# ---------------------------------------------------------------------------
# P1-6: per-turn accepted-state commitments chain the final state.
# ---------------------------------------------------------------------------

def test_per_turn_state_commitments_are_recorded_and_verified(api, monkeypatch):
    from test_ure2_u10_composition_matrix import _review
    from test_ure2_u10_composition_matrix import _run
    from test_ure2_u10_composition_complete import _wire
    from app.database import get_connection
    from app.services.turn_state_commitment import (
        build_state_commitment, parse_state_commitment,
    )
    from fastapi.testclient import TestClient
    from app import main as main_module

    saved = _review(api, monkeypatch)
    sid = saved["session_id"]
    _wire(monkeypatch)
    client = TestClient(main_module.app)
    assert _run(client, sid, "Run workshop", "commit-1").status_code == 200
    with get_connection() as connection:
        row = connection.execute(
            "SELECT accepted_state_commitment FROM session_turns "
            "WHERE session_id=? AND turn_index=1", (sid,)).fetchone()
    assert row[0] is not None
    record = parse_state_commitment(row[0])
    from app.services.state_transition import CURRENT_WORLD_STATE_SCHEMA_VERSION
    assert record["state_schema"] == CURRENT_WORLD_STATE_SCHEMA_VERSION
    state = get_session(sid)["world_state"]
    expected = parse_state_commitment(
        build_state_commitment(get_session(sid)["world"].id, sid, 1, state))
    assert expected == record
    with get_connection() as connection:
        connection.execute(
            "UPDATE game_sessions SET world_state_json=? WHERE id=?",
            (json.dumps({**state.model_dump(mode="json"),
                         "minute_of_day": (state.minute_of_day + 7) % 1440}),
             sid))
        connection.commit()
    with pytest.raises(ValueError):
        get_session(sid)


def test_a_later_ordinary_turn_keeps_the_chain_valid(api, monkeypatch):
    from test_ure2_u10_composition_matrix import _review
    from test_ure2_u10_composition_matrix import _run
    from test_ure2_u10_composition_complete import _wire
    from fastapi.testclient import TestClient
    from app import main as main_module

    saved = _review(api, monkeypatch)
    sid = saved["session_id"]
    _wire(monkeypatch)
    client = TestClient(main_module.app)
    assert _run(client, sid, "Run workshop", "chain-1").status_code == 200
    session = get_session(sid)
    from app.services.state_transition import StateTransitionService
    from app.schemas import StateDelta
    from app.repositories.sessions import append_turn
    label = session["world"].world_bible.mechanics["actions"]["stow"]["label"]
    outcome = StateTransitionService.apply_with_outcome(
        session["world"], session["world_state"],
        StateDelta(time_advance_minutes=0, rule_actions=[
            {"action_id": "stow", "summary": label}]),
        session["turn_count"] + 1, player_action=label,
        replay_scope=("saved", sid))
    assert outcome.status == "accepted", outcome.warnings
    assert append_turn(
        sid, label, session["current_turn"], session["history"] + [label],
        outcome.state, session["turn_count"], "chain-2",
        runtime_metadata=session["runtime_metadata"],
        expected_runtime_metadata=session["runtime_metadata"],
        expected_database_generation=session["database_generation"]) == 2
    assert get_session(sid)["turn_count"] == 2



def test_repository_verifies_entire_committed_activity_document():
    from dataclasses import replace
    from app.repositories.composition_audits import _verify_committed_cursor
    from app.services.ure_composition_checkpoint import encode_activities

    world = _small_v2_world()
    package = resolve_world_profile(world.world_bible).rule_package
    state = WorldState(schema_version=17, turn_index=0, day_index=1, minute_of_day=0,
                       entity_attributes={"character:lyra": {"ore": 1000, "iron": 0}})
    scope = ("saved", "s1")
    settlement = settle_reviewed_composition(
        world, package, state, "practice", actor_key="character:lyra",
        replay_scope=scope, attempt_id="turn-1-rule-practice")
    assert settlement.accepted
    committed = _apply_cursor(state, settlement, world)
    params = dict(world=world, package=package, rule_id="practice",
                  actor_key="character:lyra", scope=scope)
    _verify_committed_cursor(committed, settlement, settlement.activity_id, **params)
    entry = decode_activities(committed)[settlement.activity_id]
    assert entry.baseline_minute == 0
    assert entry.turn_index == 1
    assert entry.elapsed_minutes == settlement.elapsed_minutes

    # The old verifier checked only cursor strings and status. Each of these
    # still has those same values but would poison the next continuation.
    for altered in (
        replace(entry, elapsed_minutes=entry.elapsed_minutes + 1),
        replace(entry, baseline_minute=1),
        replace(entry, windows=()),
        replace(entry, actor_key="character:rival"),
        replace(entry, turn_index=2),
    ):
        tampered = committed.model_copy(deep=True)
        encode_activities({entry.activity_id: altered}, tampered)
        with pytest.raises(ValueError, match="activity document"):
            _verify_committed_cursor(tampered, settlement, settlement.activity_id, **params)
    unrelated = replace(entry, activity_id="act:unrelated")
    tampered = committed.model_copy(deep=True)
    encode_activities({entry.activity_id: entry, unrelated.activity_id: unrelated}, tampered)
    with pytest.raises(ValueError, match="activity document"):
        _verify_committed_cursor(tampered, settlement, settlement.activity_id, **params)
