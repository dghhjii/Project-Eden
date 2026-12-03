"""U12-A: one real F5 -> U03 -> U04 reviewed graded lifecycle.

Synthetic world/source, temporary SQLite, and fake model ports only. This
reuses the accepted F5 review, U03 initialization, F8 option, F2/F3
settlement, and private U04 audit paths; it adds no production contract.
"""
from hashlib import sha256

from app.database import get_connection
from app.repositories.graded_audits import read_graded_audit
from app.repositories.sessions import get_session
from app.schemas import WorldDefinition
from app.services.rule_engine import GradedActionRule, resolve_layered_projection
from app.services.ure_initialization import read_initialization_record
from app.services.ure_math import Quantity
from app.services.world_profile import resolve_world_profile
from test_director_opportunities import configure_api
from test_ure_check_settlement import event_grade
from test_ure_initialization_review import SOURCE, api, review_fixture, edit_plan
from test_world_review_lifecycle import confirm, ok
from test_structured_actions import saved_options, choose, saved_turn


def _branch(amount):
    return {
        "costs": [{"attribute": "energy", "op": "add", "value": -amount}],
        "effects": [{"attribute": "progress", "op": "add", "value": amount}],
        "minutes": amount * 5,
    }


def _audit_rows(session_id):
    with get_connection() as connection:
        return [
            tuple(row)
            for row in connection.execute(
                "SELECT turn_index,graded_audit_json,graded_audit_action_id,"
                "graded_audit_commitment FROM session_turns "
                "WHERE session_id=? ORDER BY turn_index",
                (session_id,),
            )
        ]


def _actor(state):
    return state["entity_attributes"]["character:lyra"]


def _absolute_minutes(state):
    return (state["day_index"] - 1) * 1440 + state["minute_of_day"]


def _effective_practice_quantity(world, state):
    package = resolve_world_profile(world.world_bible).rule_package
    assert package is not None
    rule = package.actions["practice"]
    projection = resolve_layered_projection(
        package,
        rule.objective_check,
        _actor(state),
        location_id=state["current_location_id"],
    )
    return projection.effective.scaled(
        rule.objective_check.efficiency_bp,
        rule.objective_check.compatibility_bp,
    )


def test_actual_f5_reviewed_initialization_to_graded_success_stow_partial_and_history(
    api, monkeypatch
):
    draft, candidate_world, plan, model_mock = review_fixture(api, monkeypatch)

    # The existing initial-state adapter uses the first reviewed location.
    # Pin the synthetic source's stated harbor so its existing 12500bp
    # environment mapping is the exercised input, not an inferred rule.
    locations = candidate_world["world_bible"]["locations"]
    assert {item["id"] for item in locations} == {"harbor", "archive"}
    harbor = next(item for item in locations if item["id"] == "harbor")
    candidate_world["world_bible"]["locations"] = [
        harbor, *(item for item in locations if item["id"] != "harbor")
    ]

    practice = candidate_world["world_bible"]["mechanics"]["actions"]["practice"]
    practice["objective_check"]["difficulty"] = 75
    practice.update(costs=[], success_effects=[], failure_effects=[], minutes=15)
    practice["graded_check"] = {
        "version": 1,
        "mode": "deterministic",
        "probability_policy": "correlated-bottleneck-candidate-v1",
        "channels": [
            {"source_rule_id": "practice", "partial_difficulty_ticks": 50}
        ],
        "executed_failure": _branch(1),
        "partial": _branch(2),
        "success": _branch(3),
    }

    pending = ok(edit_plan(api, draft, candidate_world, plan))
    assert pending["revision"]["origin"] == "manual_edit"
    assert pending["candidates"]["calibration"]["status"] == "review_required"
    assert confirm(api, draft).status_code == 409

    saved = ok(confirm(api, pending))
    session_id = saved["session_id"]
    review = ok(api.get(f"/api/sessions/{session_id}/world-review"))
    assert review["status"] == "user_confirmed"
    assert review["review"]["confirmed_revision_id"] == pending["revision"]["revision_id"]

    world = WorldDefinition.model_validate(saved["world"])
    initialization = read_initialization_record(world)
    assert initialization is not None
    assert initialization.source_revision == sha256(SOURCE.encode("utf-8")).hexdigest()
    assert {item.key: item.tick for item in initialization.values} == {
        "character:lyra": 60,
        "character:mira": 45,
    }

    initial = saved["world_state"]
    assert initial["turn_index"] == 0
    assert initial["current_location_id"] == "harbor"
    initial_attributes = _actor(initial)
    assert initial_attributes["aptitude"] == 60
    assert initial_attributes["energy"] == 40
    assert initial_attributes["progress"] == 0
    assert initial_attributes["gear_slot"] == "tool"
    assert initial_attributes["lens_slot"] == "lens"

    package = resolve_world_profile(world.world_bible).rule_package
    assert package is not None
    graded_rule = package.actions["practice"]
    assert isinstance(graded_rule, GradedActionRule)
    assert graded_rule.objective_check.difficulty == 75
    assert graded_rule.graded_check.channels[0].partial_difficulty_ticks == 50
    assert _effective_practice_quantity(world, initial) == Quantity(
        81, 10, "skill-point"
    )

    fake, social_calls = configure_api(monkeypatch, {"time_advance_minutes": 0})

    # First actual F8 option -> saved HTTP turn -> F2/F3 success.
    first_option = choose(saved_options(api, session_id), "practice")
    first_response = saved_turn(
        api, session_id, first_option, "u12-reviewed-first-success"
    )
    assert first_response.status_code == 200, first_response.text
    first_state = first_response.json()["world_state"]
    first_attributes = _actor(first_state)
    assert first_state["turn_index"] == 1
    assert first_attributes["aptitude"] == 60
    assert first_attributes["energy"] == 37
    assert first_attributes["progress"] == 3
    assert first_attributes["gear_slot"] == "tool"
    assert first_attributes["lens_slot"] == "lens"
    assert _absolute_minutes(first_state) == _absolute_minutes(initial) + 15
    assert "minutes=15；" in event_grade(first_state, "success")["summary"]
    assert _effective_practice_quantity(world, first_state) == Quantity(
        81, 10, "skill-point"
    )

    first_audit = read_graded_audit(session_id, 1)
    assert first_audit is not None
    assert first_audit.grade == "success"
    assert first_audit.outcome == "success"
    assert first_audit.minutes == 15
    assert first_audit.before_attributes == initial_attributes
    assert first_audit.after_attributes == first_attributes
    first_row, = _audit_rows(session_id)
    assert first_row[0] == 1 and all(value is not None for value in first_row[1:])

    committed_after_first = get_session(session_id)["world_state"].model_dump(
        mode="json"
    )
    duplicate = saved_turn(
        api, session_id, first_option, "u12-reviewed-first-success"
    )
    assert duplicate.status_code == 409
    assert duplicate.json()["detail"]["code"] == "request_already_committed"
    assert get_session(session_id)["world_state"].model_dump(mode="json") == (
        committed_after_first
    )
    assert _audit_rows(session_id) == [first_row]

    # A genuine ordinary F8 action changes only the equipment slot. It must
    # not create a graded audit row or rewrite the first check's old evidence.
    stow_option = choose(saved_options(api, session_id), "stow")
    stow_response = saved_turn(api, session_id, stow_option, "u12-ordinary-stow")
    assert stow_response.status_code == 200, stow_response.text
    stowed_state = stow_response.json()["world_state"]
    stowed_attributes = _actor(stowed_state)
    assert stowed_state["turn_index"] == 2
    assert stowed_attributes["aptitude"] == 60
    assert stowed_attributes["energy"] == 37
    assert stowed_attributes["progress"] == 3
    assert stowed_attributes["gear_slot"] == "none"
    assert stowed_attributes["lens_slot"] == "lens"
    assert _absolute_minutes(stowed_state) == _absolute_minutes(initial) + 16
    assert _effective_practice_quantity(world, stowed_state) == Quantity(
        63, 10, "skill-point"
    )
    assert read_graded_audit(session_id, 2) is None
    assert read_graded_audit(session_id, 1) == first_audit

    rows_after_stow = _audit_rows(session_id)
    assert rows_after_stow[0] == first_row
    assert rows_after_stow[1] == (2, None, None, None)

    # The pre-stow F8 option is now stale and cannot settle against the new
    # equipment snapshot or create another audit row.
    before_stale = get_session(session_id)["world_state"].model_dump(mode="json")
    stale_rows = _audit_rows(session_id)
    stale = saved_turn(
        api, session_id, first_option, "u12-stale-pre-stow-option"
    )
    assert stale.status_code == 409
    assert stale.json()["detail"]["code"] == "invalid_action_option"
    assert get_session(session_id)["world_state"].model_dump(mode="json") == (
        before_stale
    )
    assert _audit_rows(session_id) == stale_rows

    # A fresh option is recomputed from the changed gear: 63 ticks is above
    # partial 50 and below success 75, so only the existing partial branch
    # is selected and independently committed by F3.
    second_option = choose(saved_options(api, session_id), "practice")
    second_response = saved_turn(
        api, session_id, second_option, "u12-reviewed-second-partial"
    )
    assert second_response.status_code == 200, second_response.text
    second_state = second_response.json()["world_state"]
    second_attributes = _actor(second_state)
    assert second_state["turn_index"] == 3
    assert second_attributes["aptitude"] == 60
    assert second_attributes["energy"] == 35
    assert second_attributes["progress"] == 5
    assert second_attributes["gear_slot"] == "none"
    assert second_attributes["lens_slot"] == "lens"
    assert _absolute_minutes(second_state) == _absolute_minutes(initial) + 26
    assert "minutes=10；" in event_grade(second_state, "partial")["summary"]

    second_audit = read_graded_audit(session_id, 3)
    assert second_audit is not None
    assert second_audit.grade == "partial"
    assert second_audit.outcome == "partial"
    assert second_audit.minutes == 10
    assert second_audit.before_attributes == stowed_attributes
    assert second_audit.after_attributes == second_attributes
    assert second_audit.receipt.identity.snapshot_digest != (
        first_audit.receipt.identity.snapshot_digest
    )

    # The original success proof still recomputes byte-for-byte from its own
    # retained snapshot after the ordinary equipment change and later partial.
    assert read_graded_audit(session_id, 1) == first_audit
    final_rows = _audit_rows(session_id)
    assert final_rows[0] == first_row
    assert final_rows[1] == (2, None, None, None)
    assert len(final_rows) == 3
    assert final_rows[2][0] == 3
    assert all(value is not None for value in final_rows[2][1:])
    assert get_session(session_id)["world_state"].model_dump(mode="json") == (
        second_state
    )
    assert len(model_mock.calls) == 1
    assert not fake.calls
    assert not social_calls
