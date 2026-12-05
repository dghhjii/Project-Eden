"""P1-4 long-run proof: >64 fresh legal API starts never disable play.

A completed recipe activity leaves a terminal marker. The fixed
``act:<rule>:<actor>:<digest>`` identity collided with it forever, so the 65th
fresh invocation was refused. These cases drive the REAL saved HTTP turn handler
for more turns than the 64-entry cap: every turn must be accepted, the finished
markers must be pruned deterministically, an unfinished activity must never be
evicted, and a reload must agree with the committed document.
"""
import pytest
from fastapi.testclient import TestClient

from app import main as main_module
from app.database import get_connection
from app.repositories.sessions import get_session
from app.schemas import WorldDefinition, WorldState
from app.services.ure_composition_checkpoint import (
    MAX_ACTIVITIES, ActivityCheckpoint, decode_activities, put_activity,
)
from test_world_review_lifecycle import api, ok  # noqa: F401


@pytest.fixture(autouse=True)
def isolated_db(tmp_path, monkeypatch):
    monkeypatch.setenv("EDEN_BUDGET_ENABLED", "false")


def _reviewed_single_step(api, monkeypatch):
    """A reviewed v2 recipe that settles one short production node per turn."""
    from copy import deepcopy
    from app.domain.world_review import digest_text
    from app.services.ure_composition_review import (
        CompositionReviewPlan, CompositionReviewRecord,
        install_composition_review_record, normalize_recipe_entry,
    )
    from test_ure2_u10_composition_complete import pending_world

    draft, contest_world, raw, _a, _p = pending_world(api, monkeypatch)
    proposed = deepcopy(draft["world"])
    mechanics = contest_world.world_bible.mechanics
    mechanics.setdefault("attributes", {})
    mechanics.setdefault("actions", {})
    mechanics["attributes"]["ore"] = {
        "label": "ore", "kind": "integer", "default": 10 ** 6,
        "minimum": 0, "maximum": 10 ** 7, "unit": "ore"}
    mechanics["attributes"]["iron"] = {
        "label": "iron", "kind": "integer", "default": 0,
        "minimum": 0, "maximum": 10 ** 7, "unit": "iron"}
    mechanics["actions"]["smelt"] = {
        "label": "Smelt", "minutes": 1,
        "reviewed_production": {
            "version": 1, "conversion_ref": "smelt",
            "input_attribute": "ore", "input_unit": "ore", "input_per_batch": 2,
            "output_attribute": "iron", "output_unit": "iron",
            "minutes_per_batch": 1, "requested_batches": 1,
            "grades": [{"grade": "standard", "weight": 10000,
                        "yield_per_batch": 1}]}}
    mechanics["actions"]["plan"] = {
        "label": "Bench plan", "minutes": 1,
        "reviewed_composition": {
            "version": 2, "recipe_id": "long-run",
            "nodes": [{"node_id": "grow", "rule_id": "smelt",
                       "operation": "production", "minutes": 1,
                       "writes": ["iron", "ore"]}],
            "edges": [], "max_total_minutes": 60}}
    proposed["world_bible"]["mechanics"] = deepcopy(mechanics)
    world = WorldDefinition.model_validate(proposed)
    # Bind the review entry to the ACTUAL F5 source text used by the fixture, so
    # the confirmed manual receipt matches the in-world composition record.
    from test_ure2_u10_composition_complete import CONTEST_SOURCE
    revision = digest_text(CONTEST_SOURCE)
    entry = normalize_recipe_entry(world, "plan", source_revision=revision)
    composition = {
        "version": 1,
        "source_revision": revision,
        "recipes": [{
            "rule_id": entry.rule_id, "recipe_id": entry.recipe_id,
            "spec_version": entry.spec_version,
            "recipe_digest": entry.recipe_digest,
            "dependency_digest": entry.dependency_digest,
            "bindings": [b.model_dump(mode="json") for b in entry.bindings],
            "attributes": [a.model_dump(mode="json") for a in entry.attributes],
            "evidence": [{"note": "manual composition review"}],
            "initialization_revision": entry.initialization_revision,
            "contest_review_revision": entry.contest_review_revision,
        }],
    }
    from test_world_review_lifecycle import confirm
    pending = ok(api.post(
        f"/api/worlds/review/{draft['draft_id']}/edit",
        json={"expected_revision_id": draft["revision"]["revision_id"],
              "world": proposed, "contest_plan": raw,
              "composition_plan": composition}))
    return ok(confirm(api, pending))


def test_more_than_64_fresh_accepted_turns_never_disable_play(api, monkeypatch):
    from test_ure2_u10_composition_complete import _wire
    saved = _reviewed_single_step(api, monkeypatch)
    sid = saved["session_id"]
    _wire(monkeypatch)
    client = TestClient(main_module.app)
    before = get_session(sid)["world_state"].entity_attributes["character:lyra"]
    for index in range(MAX_ACTIVITIES + 6):
        response = client.post(
            f"/api/sessions/{sid}/turns",
            json={"player_action": "Bench plan",
                  "request_id": f"long-run-{index:03d}"})
        assert response.status_code == 200, (index, response.text)
        assert not response.json()["state_warnings"], (index, response.text)
    state = get_session(sid)["world_state"]
    entries = decode_activities(state)
    # The live document stays inside the hard bound, and every surviving marker
    # is terminal (a completed step), with only this turn's own entry minted.
    assert 1 <= len(entries) <= MAX_ACTIVITIES
    assert all(entry.completed for entry in entries.values())
    # Every turn settled a real production: ore fell by 2 per accepted turn.
    after = state.entity_attributes["character:lyra"]
    assert before["ore"] - after["ore"] == 2 * (MAX_ACTIVITIES + 6)
    # Reload is exactly the committed document.
    assert get_session(sid)["world_state"].model_dump(mode="json") == \
        response.json()["world_state"]


def test_an_unfinished_activity_survives_alongside_finished_markers(api, monkeypatch):
    from test_ure2_u10_composition_complete import _wire
    saved = _reviewed_single_step(api, monkeypatch)
    sid = saved["session_id"]
    _wire(monkeypatch)
    client = TestClient(main_module.app)
    # Seed a full table of terminal markers plus one unfinished authoritative
    # activity, then commit it directly through the same repository path.
    session = get_session(sid)
    state = session["world_state"].model_copy(deep=True)
    world = session["world"]
    for index in range(MAX_ACTIVITIES - 1):
        put_activity(state, ActivityCheckpoint(
            activity_id=f"act:done:{index:04d}", world_id=world.id,
            scope=("saved", sid), actor_key="character:lyra",
            source_rule_id="plan", review_revision="a" * 64,
            recipe_id="long-run", recipe_digest="b" * 64,
            dependency_digest="c" * 64, status="completed", cursor=("grow#0",),
            continuation=(("grow", 1),)))
    put_activity(state, ActivityCheckpoint(
        activity_id="act:unfinished:keep", world_id=world.id,
        scope=("saved", sid), actor_key="character:lyra",
        source_rule_id="plan", review_revision="a" * 64,
        recipe_id="long-run", recipe_digest="b" * 64,
        dependency_digest="c" * 64, status="paused", cursor=()))
    from app.repositories.sessions import append_turn
    from app.services.state_transition import StateTransitionService
    from app.schemas import StateDelta
    # Persist the seeded document as an ordinary turn so the next real turn
    # starts from it under the real transaction.
    outcome = StateTransitionService.apply_with_outcome(
        world, state, StateDelta(time_advance_minutes=1), 1,
        player_action="wait", replay_scope=("saved", sid))
    assert outcome.status == "accepted", outcome.warnings
    assert append_turn(
        sid, "wait", session["current_turn"], session["history"] + ["wait"],
        outcome.state, session["turn_count"], "seed-unfinished",
        runtime_metadata=session["runtime_metadata"],
        expected_runtime_metadata=session["runtime_metadata"],
        expected_database_generation=session["database_generation"]) == 1
    # A real fresh invocation writes its own completed marker and must prune
    # finished markers only -- the unfinished one is untouched.
    response = client.post(f"/api/sessions/{sid}/turns",
                           json={"player_action": "Bench plan",
                                 "request_id": "after-seed"})
    assert response.status_code == 200, response.text
    assert not response.json()["state_warnings"], response.text
    reloaded = decode_activities(get_session(sid)["world_state"])
    assert "act:unfinished:keep" in reloaded
    assert reloaded["act:unfinished:keep"].status == "paused"
    assert len(reloaded) <= MAX_ACTIVITIES
