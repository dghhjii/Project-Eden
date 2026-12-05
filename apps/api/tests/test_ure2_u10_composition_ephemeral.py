"""URE 2.0 U10 ephemeral consumer: the same reviewed v2 families run via real HTTP.

The ephemeral turn is stateless: it returns the candidate world snapshot to the
client and makes no server anti-replay or private-audit claim. It uses the same
pure settlement and candidate validation as the saved path. A structured action
is resolved through the real option pool, so forged selections are rejected.
All six solver families can run when their in-world F5 review bindings exist;
contest still requires a genuine contest review record, but no private audit row
is written for the ephemeral turn.
"""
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
from app.services.ure_composition_review import (
    CompositionReviewPlan, CompositionReviewRecord,
    install_composition_review_record, normalize_recipe_entry,
)
from app.services.state_engine import create_initial_world_state
from app.domain.world_review import digest_text
from test_completion_port import envelope
from test_state_engine import make_opening, make_world
from test_world_review_lifecycle import api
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


def test_contest_composition_requires_a_reviewed_contest_record():
    """F5 must bind the contest before either saved or ephemeral execution."""
    from app.services.ure_composition_review import CompositionReviewRequired

    world = _world()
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
    with pytest.raises(CompositionReviewRequired, match="contest review"):
        normalize_recipe_entry(world, "plan", source_revision="")

def test_ephemeral_reviewed_recipe_runs_all_six_solver_families(api, monkeypatch):
    from test_ure2_u10_composition_complete import _review
    from app.repositories.sessions import get_session

    reviewed = _review(api, monkeypatch)
    session = get_session(reviewed["session_id"])
    world = session["world"]
    state = session["world_state"].model_copy(deep=True)
    _wire(monkeypatch)
    client = TestClient(main_module.app)
    options = client.post("/api/game/action-options", json={
        "world": world.model_dump(mode="json"),
        "world_state": state.model_dump(mode="json")})
    assert options.status_code == 200, options.text
    selection = next(o["selection"] for o in options.json()["options"]
                     if o["label"] == "Run workshop")
    before = dict(state.entity_attributes["character:lyra"])
    before_rival = dict(state.entity_attributes["character:rival"])
    before_minute = (state.day_index - 1) * 1440 + state.minute_of_day

    response = client.post("/api/game/turn", json={
        "world": world.model_dump(mode="json"),
        "world_state": state.model_dump(mode="json"),
        "structured_action": selection})
    assert response.status_code == 200, response.text
    out = response.json()
    after = WorldState.model_validate(out["world_state"])
    lyra = after.entity_attributes["character:lyra"]
    rival = after.entity_attributes["character:rival"]
    assert lyra["ore"] == before["ore"] - 2
    assert lyra["iron"] >= before["iron"] + 10
    assert lyra["ration"] == before["ration"] - 20
    assert rival["ration"] == before_rival["ration"] + 20
    assert lyra["skill"] == before["skill"] + 100
    assert lyra["project_progress"] > 0
    assert lyra["energy"] == before["energy"] - 2
    assert lyra["progress"] == before["progress"] + 2
    after_minute = (after.day_index - 1) * 1440 + after.minute_of_day
    assert after_minute - before_minute == 31
    assert "URE Composition-v2" in out["turn"]["narration"]
    # Contest is genuinely reviewed in-world, but the ephemeral turn writes no
    # private per-node audit row to the server database.
    from app.database import get_connection
    with get_connection() as connection:
        rows = connection.execute(
            "SELECT COUNT(*) FROM session_turns WHERE composition_audit_json IS NOT NULL"
        ).fetchone()[0]
    assert rows == 0
