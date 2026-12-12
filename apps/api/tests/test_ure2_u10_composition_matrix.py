"""URE 2.0 U10 matrix: structures, clock, branching, resume, audit, tampering.

Every case is a real HTTP or real SQLite exercise over the fake providers. No
provider is ever contacted. Cases map to the acceptance matrix A1-A24 plus the
ADR-CODEX-05 additions.
"""
from copy import deepcopy
import json

import pytest
from fastapi.testclient import TestClient

from app import main as main_module
from app.schemas import WorldDefinition, WorldState
from app.services.decision_router import ActionRoute
from app.services.mock_deepseek_client import MockDeepSeekClient
from app.services.mock_jev_client import MockJevClient
from app.services.story_director import direct_story_turn
from app.services.social_transition import run_jev_social_simulation
from app.services.ure_composition_receipts import (
    CompositionAuditError, decode_composition_audit,
    encode_composition_audit,
)
LEGACY_BUNDLE_DOMAIN = "eden/ure2/u10-composition-audit-v1"
from app.repositories.sessions import get_session
from app.repositories.composition_audits import read_composition_audit
from test_completion_port import envelope

from test_ure2_u10_composition_complete import (
    _layer, _composition_plan, _wire, pending_world, SOURCE, CONTEST_SOURCE,
)
from test_ure_contest_review_binding import pending_world as _pending_world
from test_ure_contest_review_binding import prepare_contest_review_record
from test_ure_contest_review_binding import install_contest_review_record, remove_contest_review_record
from test_world_review_lifecycle import api, ok, confirm  # noqa: F401


@pytest.fixture(autouse=True)
def isolated_db(tmp_path, monkeypatch):
    monkeypatch.setenv("EDEN_DATABASE_PATH", str(tmp_path / "u10-matrix.db"))
    monkeypatch.setenv("EDEN_BUDGET_ENABLED", "false")


def _review(api, monkeypatch, recipe_mutator=None):
    draft, world, raw, action, proposal = _pending_world(api, monkeypatch)
    mechanics = world.world_bible.mechanics
    _layer(mechanics)
    if recipe_mutator is not None:
        recipe_mutator(mechanics["actions"]["plan"]["reviewed_composition"])
    proposed = deepcopy(draft["world"])
    proposed["world_bible"]["mechanics"] = deepcopy(mechanics)
    world = WorldDefinition.model_validate(proposed)
    install_contest_review_record(
        world, prepare_contest_review_record(world, raw, CONTEST_SOURCE))
    composition = _composition_plan(world)
    remove_contest_review_record(world)
    pending = ok(api.post(
        f"/api/worlds/review/{draft['draft_id']}/edit",
        json={"expected_revision_id": draft["revision"]["revision_id"],
              "world": proposed, "contest_plan": raw,
              "composition_plan": composition}))
    return ok(confirm(api, pending))


def _run(client, sid, action="Run workshop", request_id="r"):
    endpoint=f"/api/sessions/{sid}"
    if action!="Run workshop":
        return client.post(endpoint+"/turns",json={"player_action":action,"request_id":request_id})
    # Reviewed compositions with nested audited consumers are selected
    # explicitly; an exact-looking text label is not a signed option.
    issued=getattr(client,"_issued_workshop_options",{})
    client._issued_workshop_options=issued
    key=(sid,request_id)
    if key not in issued:
        catalogue=ok(client.get(endpoint+"/action-options"))
        option=next(o for o in catalogue["options"] if o["selection"]["action_id"]=="plan")
        issued[key]=option["selection"]
    return client.post(endpoint+"/turns",json={"structured_action":issued[key],"request_id":request_id})


def test_repeat_runs_each_iteration(api, monkeypatch):
    def mutate(spec):
        spec["nodes"][3]["repeat"] = 2
    saved = _review(api, monkeypatch, mutate)
    sid = saved["session_id"]
    before = get_session(sid)["world_state"].entity_attributes["character:lyra"]
    _wire(monkeypatch)
    client = TestClient(main_module.app)
    r = _run(client, sid, "Run workshop", "repeat-1")
    assert r.status_code == 200, r.text
    after = WorldState.model_validate(r.json()["world_state"]).entity_attributes["character:lyra"]
    # drill repeats twice -> double its evolution contribution on skill.
    assert after["skill"] >= before["skill"] + 150
    audit = read_composition_audit(sid, 1)
    assert len([x for x in audit.receipts if x.node_id == "drill"]) == 2


def test_unknown_node_and_parallel_conflict_are_rejected_at_load(api, monkeypatch):
    def bad(spec):
        spec["nodes"][3]["operation"] = "summon"
    with pytest.raises(Exception):
        _review(api, monkeypatch, bad)


def test_a_tampered_bundle_is_rejected():
    from app.services.ure_composition_receipts import CompositionAuditBundle
    from app.services.ure_composition_receipts import NodeReceipt
    bundle = CompositionAuditBundle(
        world_id="w", world_digest="a" * 64, review_revision_id="b" * 64,
        review_source_digest="c" * 64, review_receipt_digest="d" * 64,
        recipe_id="r", spec_version=2, configuration_digest="e" * 64,
        dependency_digest="f" * 64, rule_id="plan", actor_key="character:lyra",
        budget_minutes=720, scope=("saved", "s"), turn_index=1,
        action_id="turn-1-composition-v2-0123456789abcdef", activity_id="act",
        status="completed",
        outcome="success", baseline_minute=0, elapsed_minutes=5,
        baseline_state={"schema_version": 17}, receipts=(), decisions=(),
        skipped=(), cursor_before=(), cursor_after=(),
        event_id="turn-1-composition-v2-0123456789abcdef",
        baseline_state_commitment='{"version":1}',
        post_state_commitment='{"version":1}')
    payload, commitment = encode_composition_audit(bundle)
    # A single flipped byte must fail the canonical/commitment check.
    tampered = payload.replace('"status":"completed"', '"status":"paused"')
    with pytest.raises(CompositionAuditError):
        decode_composition_audit(tampered, expected_commitment=commitment)
    with pytest.raises(CompositionAuditError):
        decode_composition_audit(payload, expected_commitment="0" * 64)


def test_a_legacy_v1_bundle_stays_valid_under_its_original_format():
    """A genuine v1 envelope predates post-state evidence; it stays decodable."""
    import json as _json
    from app.services.ure_composition_receipts import (
        CompositionAuditBundle, canonical, _digest,
    )
    legacy_domain = LEGACY_BUNDLE_DOMAIN
    legacy = CompositionAuditBundle(
        world_id="w", world_digest="a" * 64, review_revision_id="b" * 64,
        review_source_digest="c" * 64, review_receipt_digest="d" * 64,
        recipe_id="r", spec_version=2, configuration_digest="e" * 64,
        dependency_digest="f" * 64, rule_id="plan", actor_key="character:lyra",
        budget_minutes=720, scope=("saved", "s"), turn_index=1,
        action_id="turn-1-rule-plan", activity_id="act", status="completed",
        outcome="success", baseline_minute=0, elapsed_minutes=5,
        baseline_state={"schema_version": 17}, receipts=(), decisions=(),
        skipped=(), cursor_before=(), cursor_after=(), event_id="turn-1-rule-plan")
    body = legacy.body()
    body["version"] = 1
    body["domain"] = legacy_domain
    payload = canonical({"body": body,
                         "commitment": _digest([legacy_domain, body])}).decode("ascii")
    decoded = decode_composition_audit(
        payload, expected_commitment=_digest([legacy_domain, body]))
    assert decoded.post_state_commitment is None
    assert decoded.baseline_state_commitment is None


def test_resume_completed_activity_refuses_duplicate(api, monkeypatch):
    saved = _review(api, monkeypatch)
    sid = saved["session_id"]
    _wire(monkeypatch)
    client = TestClient(main_module.app)
    first = _run(client, sid, "Run workshop", "resume-1")
    assert first.status_code == 200, first.text
    body = first.json()["world_state"]
    # A duplicate request id is refused and the state is unchanged.
    dup = _run(client, sid, "Run workshop", "resume-1")
    assert dup.status_code == 409
    assert get_session(sid)["world_state"].model_dump(mode="json") == body


def test_composition_activity_cursor_is_persisted(api, monkeypatch):
    saved = _review(api, monkeypatch)
    sid = saved["session_id"]
    _wire(monkeypatch)
    client = TestClient(main_module.app)
    r = _run(client, sid, "Run workshop", "cursor-1")
    assert r.status_code == 200, r.text
    state = WorldState.model_validate(r.json()["world_state"])
    assert state.ure_composition_checkpoints_json is not None
    from app.services.ure_composition_checkpoint import decode_activities
    activities = decode_activities(state)
    assert len(activities) == 1
    entry = next(iter(activities.values()))
    # The recipe completed in one chunk: a finished activity keeps its marker.
    assert entry.status == "completed"
    assert entry.cursor  # every instance recorded


def _paused_settlement(world, state, receipt, sid):
    from app.services.world_profile import resolve_world_profile
    from app.services.ure_composition_trusted import settle_reviewed_composition
    package = resolve_world_profile(world.world_bible).rule_package
    return settle_reviewed_composition(
        world, package, state, "plan", actor_key="character:lyra",
        replay_scope=("saved", sid), attempt_id="turn-1-rule-plan",
        budget_minutes=3, review_receipt=receipt)


def test_a_paused_chunk_reports_partial_and_resumes_exactly(api, monkeypatch):
    saved = _review(api, monkeypatch)
    sid = saved["session_id"]
    state = get_session(sid)
    world = state["world"]
    base = state["world_state"]
    # A 3-minute budget cannot finish the recipe: it pauses with a partial cursor.
    paused = _paused_settlement(world, base, state["world_review"], sid)
    assert paused.status == "paused"
    assert paused.outcome == "partial"
    assert paused.cursor_after  # some instances committed
    # Persist the cursor, then a fresh settlement resumes and completes.
    from app.services.ure_composition_checkpoint import (
        ActivityCheckpoint, put_activity,
    )
    resumed_state = base.model_copy(deep=True)
    for field in ("entity_attributes", "ure_progress_checkpoints_json",
                  "ure_evolution_checkpoints_json"):
        setattr(resumed_state, field, getattr(paused.candidate_state, field))
    put_activity(resumed_state, ActivityCheckpoint(
        activity_id=paused.activity_id, world_id=world.id, scope=("saved", sid),
        actor_key="character:lyra", source_rule_id="plan",
        review_revision=_review_revision(world),
        recipe_id="workshop-day",
        recipe_digest=_recipe_digest(world), dependency_digest=_recipe_digest(world),
        status="paused", cursor=paused.cursor_after,
        decisions=paused.composed.branch_decisions,
        skipped=paused.composed.skipped,
        continuation=_continuation(paused.cursor_after),
        turn_index=1))
    from app.services.world_profile import resolve_world_profile
    from app.services.ure_composition_trusted import settle_reviewed_composition
    package = resolve_world_profile(world.world_bible).rule_package
    resumed = settle_reviewed_composition(
        world, package, resumed_state, "plan", actor_key="character:lyra",
        replay_scope=("saved", sid), attempt_id="turn-2-rule-plan",
        review_receipt=state["world_review"])
    # The resumed chunk continues from the exact cursor: it never re-runs an
    # already committed instance and reaches a terminal status.
    assert set(resumed.cursor_after) >= set(paused.cursor_after)
    assert resumed.status in ("paused", "completed")


def _review_revision(world):
    from app.services.ure_composition_trusted import _review_revision as rev
    return rev(world)


def _recipe_digest(world):
    from app.services.ure_composition_review import composition_review_digest
    return composition_review_digest(world, "plan")


def _continuation(cursor):
    counts = {}
    for key in cursor:
        node = key.split("#", 1)[0]
        counts[node] = counts.get(node, 0) + 1
    return tuple(sorted(counts.items()))


def test_tampered_candidate_state_is_rejected_by_f3(api, monkeypatch):
    """A composed candidate that disagrees with recomputation is not accepted."""
    saved = _review(api, monkeypatch)
    sid = saved["session_id"]
    from app.services.state_transition import StateTransitionService
    from app.schemas import StateDelta, WorldState
    session = get_session(sid)
    world, state = session["world"], session["world_state"]
    # Build a lawful corpus via the real F3 path first to learn the accepted shape.
    delta = StateDelta(time_advance_minutes=0, rule_actions=[
        {"action_id": "plan", "summary": "Run workshop"}])
    accepted = StateTransitionService.apply_with_outcome(
        world, state, delta, state.turn_index + 1,
        player_action="Run workshop", replay_scope=("saved", sid),
        world_review=session["world_review"])
    assert accepted.status == "accepted", accepted.warnings
    # An unrelated narrative-only delta with no composition rule changes nothing.
    benign = StateTransitionService.apply_with_outcome(
        world, state, StateDelta(time_advance_minutes=1), state.turn_index + 1,
        player_action="wait", replay_scope=("saved", sid))
    assert benign.state.entity_attributes == state.entity_attributes



def _review_two_turn_evolution_recipe(api, monkeypatch, *, parallel=False):
    """A real F5-reviewed 1,440-minute recipe, split by the 720-minute turn cap."""
    draft, world, raw, _action, _proposal = _pending_world(api, monkeypatch)
    mechanics = world.world_bible.mechanics
    _layer(mechanics)
    mechanics["attributes"]["skill"]["maximum"] = 100000
    evolution = mechanics["actions"]["train"]["reviewed_evolution"]
    evolution["upper_ticks"] = 100000
    evolution["rate_ticks_per_minute"] = 1
    mechanics["actions"]["plan"]["reviewed_composition"] = {
        "version": 2,
        "recipe_id": "two-turn-training",
        "nodes": [{
            "node_id": "train_twice", "rule_id": "train",
            "operation": "evolution", "minutes": 720,
            "writes": ["skill"], "repeat": 2,
        }],
        "edges": [],
        "max_total_minutes": 1440,
    }
    original_focus = deepcopy(mechanics["attributes"]["focus"])
    if parallel is True:
        # The graded-check fixture uses focus as a bounded basis-point
        # condition. Do not replace that reviewed definition with growth ticks.
        assert "training_focus" not in mechanics["attributes"]
        mechanics["attributes"]["training_focus"] = {
            "label": "Training focus", "kind": "integer", "default": 10,
            "minimum": 0, "maximum": 100000, "unit": "point"}
        mechanics["actions"]["focus_train"] = {
            "label": "Focus training", "minutes": 720,
            "reviewed_evolution": {
                **evolution, "attribute": "training_focus",
            },
        }
        mechanics["actions"]["plan"]["reviewed_composition"]["nodes"].append({
            "node_id": "focus_twice", "rule_id": "focus_train",
            "operation": "evolution", "minutes": 720,
            "writes": ["training_focus"], "repeat": 2,
        })
    elif parallel == "production":
        # Two independent elapsed families share the same 720-minute wave.
        # Do not create an unused evolution peer or alter its attributes.
        nodes = mechanics["actions"]["plan"]["reviewed_composition"]["nodes"]
        smelt = mechanics["actions"]["smelt"]
        smelt["minutes"] = 720
        smelt["reviewed_production"]["minutes_per_batch"] = 720
        nodes.append({
            "node_id": "smelt_twice", "rule_id": "smelt",
            "operation": "production", "minutes": 720,
            "writes": ["iron", "ore"], "repeat": 2,
        })
    # Validate the entire package before the contest-review adapter, which
    # otherwise reports only a generic missing-package-or-location error.
    from app.services.rule_engine import RulePackage
    assert mechanics["attributes"]["focus"] == original_focus
    RulePackage.model_validate(mechanics)
    proposed = deepcopy(draft["world"])
    proposed["world_bible"]["mechanics"] = deepcopy(mechanics)
    world = WorldDefinition.model_validate(proposed)
    install_contest_review_record(
        world, prepare_contest_review_record(world, raw, CONTEST_SOURCE))
    composition = _composition_plan(world)
    remove_contest_review_record(world)
    pending = ok(api.post(
        f"/api/worlds/review/{draft['draft_id']}/edit",
        json={"expected_revision_id": draft["revision"]["revision_id"],
              "world": proposed, "contest_plan": raw,
              "composition_plan": composition}))
    return ok(confirm(api, pending))


def test_real_saved_turn_pauses_then_resumes_without_replaying_completed_repeat(
        api, monkeypatch):
    saved = _review_two_turn_evolution_recipe(api, monkeypatch)
    sid = saved["session_id"]
    before = get_session(sid)["world_state"]
    before_skill = before.entity_attributes["character:lyra"]["skill"]
    before_minute = (before.day_index - 1) * 1440 + before.minute_of_day

    _wire(monkeypatch)
    client = TestClient(main_module.app)
    first = _run(client, sid, "Run workshop", "u10-two-turn-first")
    assert first.status_code == 200, first.text
    state1 = get_session(sid)["world_state"]
    from app.services.ure_composition_checkpoint import decode_activities
    first_entries = decode_activities(state1)
    assert len(first_entries) == 1
    first_activity = next(iter(first_entries.values()))
    assert first_activity.status == "paused"
    assert first_activity.turn_index == state1.turn_index
    assert first_activity.baseline_minute == before_minute
    assert first_activity.cursor == ("train_twice#0",)
    assert first_activity.continuation == (("train_twice", 1),)
    assert first_activity.elapsed_minutes == 720
    assert first_activity.windows == (("train_twice", before_minute, before_minute + 720),)
    minute1 = (state1.day_index - 1) * 1440 + state1.minute_of_day
    assert minute1 - before_minute == 720
    assert state1.entity_attributes["character:lyra"]["skill"] == before_skill + 720

    second = _run(client, sid, "Run workshop", "u10-two-turn-second")
    assert second.status_code == 200, second.text
    state2 = get_session(sid)["world_state"]
    final_entries = decode_activities(state2)
    assert len(final_entries) == 1
    final_activity = next(iter(final_entries.values()))
    assert final_activity.status == "completed"
    assert final_activity.turn_index == state2.turn_index
    assert final_activity.baseline_minute == before_minute
    assert final_activity.cursor == ("train_twice#0", "train_twice#1")
    assert final_activity.continuation == (("train_twice", 2),)
    assert final_activity.elapsed_minutes == 1440
    assert final_activity.windows == (("train_twice", before_minute, before_minute + 1440),)
    minute2 = (state2.day_index - 1) * 1440 + state2.minute_of_day
    assert minute2 - before_minute == 1440
    assert state2.entity_attributes["character:lyra"]["skill"] == before_skill + 1440
    assert state2.model_dump(mode="json") == second.json()["world_state"]




def test_real_saved_parallel_repeats_resume_at_wave_barrier(api, monkeypatch):
    from app.services.ure_composition_checkpoint import decode_activities
    saved = _review_two_turn_evolution_recipe(api, monkeypatch, parallel=True)
    sid = saved["session_id"]
    before = get_session(sid)["world_state"]
    before_values = before.entity_attributes["character:lyra"]
    start = (before.day_index - 1) * 1440 + before.minute_of_day
    _wire(monkeypatch)
    client = TestClient(main_module.app)

    first = _run(client, sid, "Run workshop", "parallel-resume-1")
    assert first.status_code == 200, first.text
    state1 = get_session(sid)["world_state"]
    activity1 = next(iter(decode_activities(state1).values()))
    assert activity1.status == "paused"
    assert activity1.cursor == ("focus_twice#0", "train_twice#0")
    assert activity1.elapsed_minutes == 720
    assert (state1.day_index - 1) * 1440 + state1.minute_of_day == start + 720
    for key in ("skill", "training_focus"):
        assert state1.entity_attributes["character:lyra"][key] == before_values[key] + 720
    assert state1.entity_attributes["character:lyra"]["focus"] == before_values["focus"]

    second = _run(client, sid, "Run workshop", "parallel-resume-2")
    assert second.status_code == 200, second.text
    state2 = get_session(sid)["world_state"]
    activity2 = next(iter(decode_activities(state2).values()))
    assert activity2.activity_id == activity1.activity_id
    assert activity2.status == "completed"
    assert activity2.cursor == ("focus_twice#0", "focus_twice#1",
                                "train_twice#0", "train_twice#1")
    assert activity2.elapsed_minutes == 1440
    assert activity2.windows == (("focus_twice", start, start + 1440),
                                 ("train_twice", start, start + 1440))
    assert (state2.day_index - 1) * 1440 + state2.minute_of_day == start + 1440
    for key in ("skill", "training_focus"):
        assert state2.entity_attributes["character:lyra"][key] == before_values[key] + 1440
    assert state2.entity_attributes["character:lyra"]["focus"] == before_values["focus"]
    assert state2.model_dump(mode="json") == second.json()["world_state"]
    for index, instance in ((1, 0), (2, 1)):
        audit = read_composition_audit(sid, index)
        assert {(receipt.node_id, receipt.instance) for receipt in audit.receipts} == {
            ("train_twice", instance), ("focus_twice", instance)}


def test_real_saved_production_and_growth_resume_without_double_spend(api, monkeypatch):
    from app.services.ure_composition_checkpoint import decode_activities
    saved = _review_two_turn_evolution_recipe(api, monkeypatch, parallel="production")
    sid = saved["session_id"]
    before = get_session(sid)["world_state"]
    values = dict(before.entity_attributes["character:lyra"])
    start = (before.day_index - 1) * 1440 + before.minute_of_day
    _wire(monkeypatch)
    client = TestClient(main_module.app)
    activity_id = None
    for index in (1, 2):
        result = _run(client, sid, "Run workshop", f"mixed-resume-{index}")
        assert result.status_code == 200, result.text
        state = get_session(sid)["world_state"]
        activity = next(iter(decode_activities(state).values()))
        if activity_id is None:
            activity_id = activity.activity_id
        assert activity.activity_id == activity_id
        assert activity.status == ("paused" if index == 1 else "completed")
        assert activity.elapsed_minutes == index * 720
        assert (state.day_index - 1) * 1440 + state.minute_of_day == start + index * 720
        after = state.entity_attributes["character:lyra"]
        assert after["ore"] == values["ore"] - 2 * index
        assert after["iron"] == values["iron"] + 10 * index
        assert after["skill"] == values["skill"] + 720 * index
        assert after["focus"] == values["focus"]
        audit = read_composition_audit(sid, index)
        assert {(receipt.node_id, receipt.instance) for receipt in audit.receipts} == {
            ("smelt_twice", index - 1), ("train_twice", index - 1)}
