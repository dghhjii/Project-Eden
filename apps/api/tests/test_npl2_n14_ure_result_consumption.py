"""N14-07: actual URE2 contest/progress/evolution results drive NPL branches.

The same F5-reviewed six-family URE2 composition settles through the real Saved
or Ephemeral HTTP turn. N07 reads its accepted progress/evolution values and
the actual contest child event; only a fully satisfied branch may execute the
reviewed N04 consequence. No synthetic URE result fields or direct N08 calls.
"""
from copy import deepcopy

import pytest
from fastapi.testclient import TestClient

from app import main as main_module
from app.repositories.sessions import get_session
from app.schemas import WorldDefinition, WorldState
from app.services import npl_environment_task as n04
from app.services.ure_composition_receipts import (
    composition_child_event_id, composition_parent_event_id,
)
from test_npl2_n04_environment_task import contract as environment
from test_npl2_n06_typed_dsl import effect, install, ref
from test_ure2_u10_composition_complete import (
    CONTEST_SOURCE, _composition_plan, _layer, _wire, pending_world,
)
from test_world_review_lifecycle import api, confirm, ok  # noqa: F401


GATE_KEY = "ure-workshop-gate"


@pytest.fixture(autouse=True)
def isolated_database(tmp_path, monkeypatch):
    monkeypatch.setenv("EDEN_DATABASE_PATH", str(tmp_path / "n14-07-ure-npl.db"))
    monkeypatch.setenv("EDEN_BUDGET_ENABLED", "false")


def _reviewed_world_with_npl(api, monkeypatch, *, skill_threshold):
    draft, contest_world, contest_plan, _action, _proposal = pending_world(api, monkeypatch)
    mechanics = contest_world.world_bible.mechanics
    _layer(mechanics)
    proposed = deepcopy(draft["world"])
    proposed["world_bible"]["mechanics"] = deepcopy(mechanics)
    world = WorldDefinition.model_validate(proposed)

    # F5's genuine contest review is required before the v2 composition plan
    # can bind the audited "judge" node.
    from app.services.ure_contest_review_binding import (
        install_contest_review_record, prepare_contest_review_record,
        remove_contest_review_record,
    )
    record = prepare_contest_review_record(world, contest_plan, CONTEST_SOURCE)
    install_contest_review_record(world, record)
    composition_plan = _composition_plan(world)
    remove_contest_review_record(world)

    parent_id = composition_parent_event_id(
        world.id, "plan", 1, "character:lyra",
    )
    contest_event_id = composition_child_event_id(parent_id, "judge", 0)

    # The downstream N04 effect is bound to the exact URE2 parent event. That
    # event is emitted only by F3 after the reviewed six-family composition
    # has independently recomputed and accepted.
    environment(
        world, GATE_KEY, "location_state_change", parent_id,
        actor="lyra", location_id="harbor", duration_minutes=30,
    )
    program = {
        "schema_version": 2,
        "program_id": "ure-outcome-gate",
        "root": "root",
        "nodes": [
            {"kind": "branch", "id": "root", "condition": "all", "then": "close"},
            effect("close", "environment", "location_state_change",
                   n04.KIND, GATE_KEY),
        ],
        "conditions": [
            {"kind": "numeric", "id": "progress",
             "owner": ref("character", "lyra"), "attribute": "project_progress",
             "unit": "point", "comparison": "ge", "value": 1},
            {"kind": "numeric", "id": "skill",
             "owner": ref("character", "lyra"), "attribute": "skill",
             "unit": "point", "comparison": "ge", "value": skill_threshold},
            {"kind": "numeric", "id": "contest-credits",
             "owner": ref("character", "lyra"), "attribute": "contest_credits",
             "unit": "contest_credit", "comparison": "le", "value": 9},
            {"kind": "knowledge", "id": "contest",
             "actor": ref("character", "lyra"), "event_id": contest_event_id},
            {"kind": "and", "id": "all",
             "children": ["progress", "skill", "contest-credits", "contest"]},
        ],
        "scope": [
            ref(n04.KIND, GATE_KEY),
            ref("character", "lyra"),
            ref("location", "harbor"),
        ],
        "audience": [ref("character", "lyra")],
        "budget": {"effects": 1, "horizon_minutes": 60},
        "provenance": "Manually reviewed URE2 outcome consumer",
        "execution_mode": "atomic_stage",
    }
    install(world, program)
    proposed = world.model_dump(mode="json")

    pending = ok(api.post(
        f"/api/worlds/review/{draft['draft_id']}/edit",
        json={
            "expected_revision_id": draft["revision"]["revision_id"],
            "world": proposed,
            "contest_plan": contest_plan,
            "composition_plan": composition_plan,
        },
    ))
    confirmed = ok(confirm(api, pending))
    sid = confirmed["session_id"]
    saved = get_session(sid)
    return sid, saved["world"], saved["world_state"], parent_id, contest_event_id


@pytest.mark.parametrize("saved_scope", [True, False], ids=["saved", "ephemeral"])
@pytest.mark.parametrize(
    "skill_threshold,expected_gate",
    [(100, True), (1000, False)],
    ids=["all-ure-evidence-satisfied", "evolution-threshold-not-met"],
)
def test_actual_ure2_contest_progress_evolution_drive_npl_branch(
    api, monkeypatch, saved_scope, skill_threshold, expected_gate,
):
    sid, world, before, parent_id, contest_event_id = _reviewed_world_with_npl(
        api, monkeypatch, skill_threshold=skill_threshold,
    )
    before_attributes = dict(before.entity_attributes["character:lyra"])
    _wire(monkeypatch)
    client = TestClient(main_module.app)

    if saved_scope:
        options = ok(client.get(f"/api/sessions/{sid}/action-options"))
        selected = next(row["selection"] for row in options["options"] if row["selection"]["action_id"]=="plan")
        response = client.post(
            f"/api/sessions/{sid}/turns",
            json={"structured_action": selected, "request_id": "n14-07-ure-six"},
        )
    else:
        options = client.post("/api/game/action-options", json={
            "world": world.model_dump(mode="json"),
            "world_state": before.model_dump(mode="json"),
        })
        assert options.status_code == 200, options.text
        selection = next(
            row["selection"] for row in options.json()["options"]
            if row["selection"]["action_id"] == "plan"
        )
        response = client.post("/api/game/turn", json={
            "world": world.model_dump(mode="json"),
            "world_state": before.model_dump(mode="json"),
            "structured_action": selection,
        })

    assert response.status_code == 200, response.text
    result = response.json()
    after = WorldState.model_validate(result["world_state"])
    current = after.entity_attributes["character:lyra"]

    # These are the real URE2 F2/F3 outcomes, not values copied from a preview.
    assert current["project_progress"] > before_attributes["project_progress"]
    assert current["skill"] == before_attributes["skill"] + 100
    assert current["contest_credits"] < before_attributes["contest_credits"]
    assert parent_id in {event.id for event in after.events}
    contest_event = next(event for event in after.events if event.id == contest_event_id)
    assert contest_event.event_type == "rule_action"
    assert contest_event.caused_by_event_ids == [parent_id]
    assert "lyra" in contest_event.known_by_character_ids

    gate = n04._row(world, after, GATE_KEY)
    assert (gate is not None) is expected_gate
    assert n04.location_available(world, after, "harbor") is (not expected_gate)
    gate_events = [
        event for event in after.events
        if any(ref_.storage_key == f"{n04.KIND}:{GATE_KEY}"
               for ref_ in event.target_refs)
    ]
    assert len(gate_events) == (1 if expected_gate else 0)
    if expected_gate:
        assert gate_events[0].caused_by_event_ids == [parent_id]
        assert "lyra" in gate_events[0].known_by_character_ids

    if saved_scope:
        persisted = get_session(sid)
        assert persisted["world_state"].model_dump(mode="json") == after.model_dump(mode="json")
        from app.repositories.composition_audits import read_composition_audit
        audit = read_composition_audit(sid, after.turn_index)
        assert audit is not None and audit.event_id == parent_id
        assert {receipt.operation for receipt in audit.receipts} >= {
            "contest", "progress", "evolution", "production", "allocation", "check",
        }
        duplicate = client.post(
            f"/api/sessions/{sid}/turns",
            json={"structured_action": selected, "request_id": "n14-07-ure-six"},
        )
        assert duplicate.status_code == 409
        assert get_session(sid)["world_state"] == persisted["world_state"]
    else:
        # Ephemeral execution returns the actual NPL/URE candidate but does not
        # append a saved turn or manufacture a private audit capture.
        assert get_session(sid)["world_state"] == before
        from app.database import get_connection
        with get_connection() as connection:
            count = connection.execute(
                "SELECT COUNT(*) FROM session_turns "
                "WHERE composition_audit_json IS NOT NULL OR contest_audit_json IS NOT NULL"
            ).fetchone()[0]
        assert count == 0
