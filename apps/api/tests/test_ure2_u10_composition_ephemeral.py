"""URE 2.0 U10 ephemeral consumer: the SAME reviewed v2 recipe runs via real HTTP.

The ephemeral turn has no saved scope, so it carries progress/cursor in the client
snapshot and makes no server anti-replay claim. It uses the same pure settlement
and candidate validation as the saved path: the existing saved structured_action
selector is accepted as an optional request field, resolved through the real
option pool (so a forged selection is rejected), and dispatched through F2/F3.

A recipe that needs private per-node audit (a contest node) is refused for
ephemeral; a pure production/evolution/allocation/check recipe runs and returns
real lawful effects, clock and continuation snapshot.
"""
import json
from copy import deepcopy

import pytest
from fastapi.testclient import TestClient

from app import main as main_module
from app.schemas import WorldDefinition, WorldState
from app.services.decision_router import ActionRoute
from app.services.mock_deepseek_client import MockDeepSeekClient
from app.services.mock_jev_client import MockJevClient
from app.services.story_director import direct_story_turn
from app.services.social_transition import run_jev_social_simulation
from app.services.ure_composition_review import (
    CompositionReviewPlan, CompositionReviewRecord,
    install_composition_review_record, normalize_recipe_entry,
)
from app.services.state_engine import create_initial_world_state
from app.domain.world_review import digest_text
from test_completion_port import envelope
from test_state_engine import make_opening, make_world
from app.schemas import CharacterProfile, NPCScheduleEntry

SOURCE = "Ephemeral training source."


@pytest.fixture(autouse=True)
def isolated_db(tmp_path, monkeypatch):
    monkeypatch.setenv("EDEN_DATABASE_PATH", str(tmp_path / "u10-ephemeral.db"))
    monkeypatch.setenv("EDEN_BUDGET_ENABLED", "false")


def _world(*, with_contest=False):
    world = make_world()
    world.world_bible.characters = [
        CharacterProfile(id="lyra", name=world.protagonist_name),
        CharacterProfile(id="mira", name="Mira", daily_schedule=[
            NPCScheduleEntry(id="s", start_minute=0, end_minute=1440,
                             location_id="harbor", activity="present")]),
    ]
    world.world_bible.factions = []
    mechanics = {"attributes": {}, "actions": {}}
    world.world_bible.mechanics = mechanics
    mechanics["attributes"].update({
        "skill": {"label": "skill", "kind": "integer", "default": 10,
                  "minimum": 0, "maximum": 1000, "unit": "point"},
    })
    mechanics["actions"]["train"] = {
        "label": "Train", "minutes": 5,
        "reviewed_evolution": {
            "version": 1, "owner_key": "character:lyra", "attribute": "skill",
            "unit": "point", "lower_ticks": 0, "upper_ticks": 1000,
            "rate_ticks_per_minute": 10, "direction": "increase"}}
    mechanics["actions"]["plan"] = {
        "label": "Train plan", "minutes": 5,
        "reviewed_composition": {
            "version": 2, "recipe_id": "train-plan",
            "nodes": [{"node_id": "grow", "rule_id": "train",
                       "operation": "evolution", "minutes": 5, "writes": ["skill"]}],
            "edges": [], "max_total_minutes": 60}}
    world = WorldDefinition.model_validate(world.model_dump(mode="json"))
    entry = normalize_recipe_entry(world, "plan", source_revision="")
    plan = CompositionReviewPlan(version=1, source_revision=digest_text(SOURCE),
                                 recipes=[entry])
    install_composition_review_record(
        world, CompositionReviewRecord(version=1, plan=plan, status="optimal"))
    return WorldDefinition.model_validate(world.model_dump(mode="json"))



def _world_with_ephemeral_families():
    """A real F5-bound ephemeral recipe for every non-contest family."""
    world = _world()
    from app.services.ure_composition_review import remove_composition_review_record
    remove_composition_review_record(world)
    mechanics = world.world_bible.mechanics
    mechanics["attributes"].update({
        "ore": {"label": "ore", "kind": "integer", "default": 100,
                "minimum": 0, "maximum": 10 ** 6, "unit": "ore"},
        "iron": {"label": "iron", "kind": "integer", "default": 0,
                 "minimum": 0, "maximum": 10 ** 6, "unit": "iron"},
        "ration": {"label": "ration", "kind": "integer", "default": 40,
                   "minimum": 0, "maximum": 10 ** 6, "unit": "ration"},
        "project_progress": {"label": "project_progress", "kind": "integer",
                             "default": 0, "minimum": 0, "maximum": 1000,
                             "unit": "point"},
    })
    mechanics["actions"]["smelt"] = {
        "label": "Smelt", "minutes": 3,
        "reviewed_production": {
            "version": 1, "conversion_ref": "smelt",
            "input_attribute": "ore", "input_unit": "ore", "input_per_batch": 2,
            "output_attribute": "iron", "output_unit": "iron",
            "minutes_per_batch": 3, "requested_batches": 1,
            "grades": [{"grade": "standard", "weight": 10000,
                        "yield_per_batch": 5}],
        },
    }
    mechanics["actions"]["share_rations"] = {
        "label": "Share rations", "minutes": 1,
        "reviewed_allocation": {
            "version": 1, "resource_attribute": "ration",
            "resource_unit": "ration", "stock_ticks": 40, "capacity_ticks": 40,
            "policy": "max_min",
            "claimants": [{"claimant_key": "character:mira", "demand_ticks": 20,
                           "capacity_ticks": 20}],
        },
    }
    mechanics["actions"]["study"] = {
        "label": "Study", "minutes": 6,
        "objective_work": {
            "kind": "progress", "profile_version": "v1",
            "output_attribute": "project_progress", "output_unit": "point",
            "base_rate": 2, "efficiency_bp": 10000, "compatibility_bp": 10000,
            "parameter_source": "reviewed_setting", "source_note": "study",
            "public_trace": True,
        },
    }
    from test_ure_check_settlement import graded_world
    check_world = graded_world()
    check_mechanics = check_world.world_bible.mechanics
    for key in ("aptitude", "gear_slot", "lens_slot", "owned_tool", "owned_lens",
                "readiness", "focus", "permitted", "energy", "progress"):
        mechanics["attributes"][key] = deepcopy(check_mechanics["attributes"][key])
    mechanics["actions"]["practice"] = deepcopy(check_mechanics["actions"]["practice"])
    mechanics["actions"]["plan"] = {
        "label": "Workshop plan", "minutes": 60,
        "reviewed_composition": {
            "version": 2, "recipe_id": "ephemeral-workshop",
            "nodes": [
                {"node_id": "craft", "rule_id": "smelt", "operation": "production",
                 "minutes": 3, "writes": ["iron", "ore"]},
                {"node_id": "share", "rule_id": "share_rations",
                 "operation": "allocation", "minutes": 1, "writes": ["ration"]},
                {"node_id": "work", "rule_id": "study", "operation": "progress",
                 "minutes": 6, "writes": ["project_progress"]},
                {"node_id": "grow", "rule_id": "train", "operation": "evolution",
                 "minutes": 5, "writes": ["skill"]},
                {"node_id": "check", "rule_id": "practice", "operation": "check",
                 "minutes": 15, "writes": ["energy", "progress"]},
            ],
            "edges": [["craft", "share"], ["share", "work"], ["work", "grow"],
                      ["grow", "check"]],
            "max_total_minutes": 120,
        },
    }
    world = WorldDefinition.model_validate(world.model_dump(mode="json"))
    entry = normalize_recipe_entry(world, "plan", source_revision="")
    plan = CompositionReviewPlan(version=1, source_revision=digest_text(SOURCE),
                                 recipes=[entry])
    install_composition_review_record(
        world, CompositionReviewRecord(version=1, plan=plan, status="optimal"))
    return WorldDefinition.model_validate(world.model_dump(mode="json"))

def _wire(monkeypatch):
    payload = {
        "turn": {"chapter": "x", "narration": "n", "speaker_name": "Lyra",
                 "speaker_role": "Player", "dialogue": "ok", "choices": []},
        "state_delta": {"time_advance_minutes": 0},
    }
    primary = MockDeepSeekClient([envelope(json.dumps(payload, ensure_ascii=False))])
    jev = MockJevClient(configured=False)

    async def route(request, *, runtime_metadata=None):
        return ActionRoute(mode="deepseek", reason="fake")

    monkeypatch.setattr(main_module, "route_player_action", route)
    monkeypatch.setattr(main_module, "direct_story_turn",
                        lambda request, **kw: direct_story_turn(
                            request, completion_client=primary, **kw))
    monkeypatch.setattr(main_module, "run_jev_social_simulation",
                        lambda *a, **k: run_jev_social_simulation(*a, jev_client=jev, **k))


def _select_train_plan(client, world, state):
    options = client.post("/api/game/action-options", json={
        "world": world.model_dump(mode="json"),
        "world_state": state.model_dump(mode="json")})
    assert options.status_code == 200, options.text
    body = options.json()
    match = [o["selection"] for o in body["options"] if o["label"] == "Train plan"]
    assert len(match) == 1
    return match[0]


def test_ephemeral_v2_composition_runs_via_real_structured_selection(monkeypatch):
    world = _world()
    state = create_initial_world_state(world, make_opening())
    _wire(monkeypatch)
    client = TestClient(main_module.app)
    selection = _select_train_plan(client, world, state)
    before_minutes = (state.day_index - 1) * 1440 + state.minute_of_day
    before_skill = state.entity_attributes["character:lyra"]["skill"]

    response = client.post("/api/game/turn", json={
        "world": world.model_dump(mode="json"),
        "world_state": state.model_dump(mode="json"),
        "structured_action": selection,
    })
    assert response.status_code == 200, response.text
    out = response.json()
    after = WorldState.model_validate(out["world_state"])
    # Real lawful effect: the reviewed evolution settled exactly.
    assert after.entity_attributes["character:lyra"]["skill"] == before_skill + 50
    # Real clock advance from the accepted interval.
    after_minutes = (after.day_index - 1) * 1440 + after.minute_of_day
    assert after_minutes - before_minutes == 5
    # No private persisted audit is produced for ephemeral scope.
    from app.database import get_connection
    with get_connection() as connection:
        rows = connection.execute(
            "SELECT COUNT(*) FROM session_turns WHERE composition_audit_json IS NOT NULL"
        ).fetchone()[0]
    assert rows == 0


def test_ephemeral_same_input_replays_deterministically(monkeypatch):
    world = _world()
    state = create_initial_world_state(world, make_opening())
    _wire(monkeypatch)
    client = TestClient(main_module.app)
    selection = _select_train_plan(client, world, state)
    payload = {
        "world": world.model_dump(mode="json"),
        "world_state": state.model_dump(mode="json"),
        "structured_action": selection,
    }
    first = client.post("/api/game/turn", json=payload)
    second = client.post("/api/game/turn", json=payload)
    assert first.status_code == second.status_code == 200
    a = WorldState.model_validate(first.json()["world_state"])
    b = WorldState.model_validate(second.json()["world_state"])
    assert a.model_dump(mode="json") == b.model_dump(mode="json")


def test_ephemeral_rejects_a_forged_selection(monkeypatch):
    world = _world()
    state = create_initial_world_state(world, make_opening())
    _wire(monkeypatch)
    client = TestClient(main_module.app)
    selection = _select_train_plan(client, world, state)
    forged = {**selection, "option_id": "0" * 64}
    response = client.post("/api/game/turn", json={
        "world": world.model_dump(mode="json"),
        "world_state": state.model_dump(mode="json"),
        "structured_action": forged,
    })
    assert response.status_code == 409


def test_ephemeral_check_family_runs_in_stateless_mode(monkeypatch):
    """An audited solver family (check) settles via real ephemeral HTTP."""
    from test_ure_check_settlement import graded_world

    world = graded_world()
    mechanics = world.world_bible.mechanics
    mechanics["actions"]["plan"] = {
        "label": "Do plan", "minutes": 15,
        "reviewed_composition": {
            "version": 2, "recipe_id": "check-plan",
            "nodes": [{"node_id": "judge", "rule_id": "practice",
                       "operation": "check", "minutes": 15,
                       "writes": ["energy", "progress"]}],
            "edges": [], "max_total_minutes": 60}}
    world = WorldDefinition.model_validate(world.model_dump(mode="json"))
    entry = normalize_recipe_entry(world, "plan", source_revision="")
    plan = CompositionReviewPlan(version=1, source_revision=digest_text(SOURCE),
                                 recipes=[entry])
    install_composition_review_record(
        world, CompositionReviewRecord(version=1, plan=plan, status="optimal"))
    world = WorldDefinition.model_validate(world.model_dump(mode="json"))
    state = create_initial_world_state(world, make_opening())

    _wire(monkeypatch)
    client = TestClient(main_module.app)
    options = client.post("/api/game/action-options", json={
        "world": world.model_dump(mode="json"),
        "world_state": state.model_dump(mode="json")})
    assert options.status_code == 200, options.text
    selection = next(o["selection"] for o in options.json()["options"]
                     if o["label"] == "Do plan")
    before = dict(state.entity_attributes["character:lyra"])
    response = client.post("/api/game/turn", json={
        "world": world.model_dump(mode="json"),
        "world_state": state.model_dump(mode="json"),
        "structured_action": selection})
    assert response.status_code == 200, response.text
    after = WorldState.model_validate(response.json()["world_state"])
    values = after.entity_attributes["character:lyra"]
    # The real graded check settled a lawful branch: energy debited, progress set.
    assert values["energy"] == before["energy"] - 2
    assert values["progress"] == 2
    # The accepted parent event carries the bounded composition aggregate.
    assert "URE Composition-v2" in response.json()["turn"]["narration"]
    # No private persisted audit for ephemeral scope.
    from app.database import get_connection
    with get_connection() as connection:
        rows = connection.execute(
            "SELECT COUNT(*) FROM session_turns WHERE composition_audit_json IS NOT NULL"
        ).fetchone()[0]
    assert rows == 0


def test_ephemeral_contest_recipe_is_refused(monkeypatch):
    """A contest without a reviewed record cannot run in a stateless turn."""
    from app.services.ure_composition_trusted import settle_reviewed_composition
    from app.services.world_profile import resolve_world_profile

    world = _world()
    # Add a contest node to the recipe without a reviewed contest binding.
    mechanics = world.world_bible.mechanics
    mechanics["actions"]["plan"]["reviewed_composition"]["nodes"].append({
        "node_id": "duel", "rule_id": "duel", "operation": "contest",
        "minutes": 1, "writes": ["contest_credits"]})
    mechanics["actions"]["duel"] = {
        "label": "Duel", "minutes": 1, "requires_target": True,
        "directed_contest": {"version": 1, "counter_keys": ["contest_credits"]}}
    mechanics["attributes"]["contest_credits"] = {
        "label": "contest_credits", "kind": "integer", "default": 10,
        "minimum": 0, "maximum": 100, "unit": "contest_credit"}
    world = WorldDefinition.model_validate(world.model_dump(mode="json"))
    state = create_initial_world_state(world, make_opening())
    package = resolve_world_profile(world.world_bible).rule_package
    from app.services.ure_composition import CompositionContractError
    with pytest.raises((CompositionContractError, ValueError)):
        settle_reviewed_composition(
            world, package, state, "plan", actor_key="character:lyra",
            replay_scope=("ephemeral", "ephemeral"), attempt_id="eph")


def test_ephemeral_recipe_runs_all_non_contest_solver_families(monkeypatch):
    world = _world_with_ephemeral_families()
    state = create_initial_world_state(world, make_opening())
    _wire(monkeypatch)
    client = TestClient(main_module.app)
    options = client.post("/api/game/action-options", json={
        "world": world.model_dump(mode="json"),
        "world_state": state.model_dump(mode="json")})
    assert options.status_code == 200, options.text
    selection = next(o["selection"] for o in options.json()["options"]
                     if o["label"] == "Workshop plan")
    before = state.entity_attributes["character:lyra"]
    before_mira = state.entity_attributes["character:mira"]
    before_minute = (state.day_index - 1) * 1440 + state.minute_of_day

    response = client.post("/api/game/turn", json={
        "world": world.model_dump(mode="json"),
        "world_state": state.model_dump(mode="json"),
        "structured_action": selection})
    assert response.status_code == 200, response.text
    out = response.json()
    after = WorldState.model_validate(out["world_state"])
    lyra = after.entity_attributes["character:lyra"]
    mira = after.entity_attributes["character:mira"]
    assert lyra["ore"] == before["ore"] - 2
    assert lyra["iron"] == before["iron"] + 5
    assert lyra["ration"] == before["ration"] - 20
    assert mira["ration"] == before_mira["ration"] + 20
    assert lyra["project_progress"] > 0
    assert lyra["skill"] == before["skill"] + 50
    assert lyra["energy"] == before["energy"] - 2
    assert lyra["progress"] == before["progress"] + 2
    after_minute = (after.day_index - 1) * 1440 + after.minute_of_day
    assert after_minute - before_minute == 24
    assert "URE Composition-v2" in out["turn"]["narration"]
    from app.database import get_connection
    with get_connection() as connection:
        rows = connection.execute(
            "SELECT COUNT(*) FROM session_turns WHERE composition_audit_json IS NOT NULL"
        ).fetchone()[0]
    assert rows == 0
