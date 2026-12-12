"""NPL2 N15-15: URE2 result + NPL consumer share one Saved Turn commit.

A real F5-reviewed six-family URE2 composition feeds a reviewed NPL condition
and N04 consequence in the same Saved Turn. A SQLite failure at the authoritative
session_turns insert must roll back both systems together; the exact request then
retries once, and replay is refused. Fake providers and disposable SQLite only.
"""

from app.database import get_connection
from app.repositories.composition_audits import read_composition_audit
from app.repositories.sessions import get_session
from app.schemas import WorldState
from app.services import npl_environment_task as n04
from test_npl2_n14_ure_result_consumption import (
    GATE_KEY,
    _reviewed_world_with_npl,
)
from test_ure2_u10_composition_complete import _wire
from test_world_review_lifecycle import api  # noqa: F401 - pytest fixture


def _session_projection(session):
    return {
        key: session[key]
        for key in ("world_state", "history", "turn_count", "runtime_metadata")
    }


def test_ure2_and_npl_joint_effects_rollback_retry_once_and_reject_replay(
    api, monkeypatch,
):
    # This fixture contains actual URE2 production, allocation, progress,
    # evolution, check and contest nodes. Its NPL branch requires the real
    # accepted URE2 progress/evolution values and contest child event.
    session_id, world, initial, parent_id, contest_event_id = (
        _reviewed_world_with_npl(api, monkeypatch, skill_threshold=100)
    )
    before = get_session(session_id)
    assert before is not None
    assert before["turn_count"] == 0
    assert n04._row(world, initial, GATE_KEY) is None
    options=api.get(f"/api/sessions/{session_id}/action-options")
    assert options.status_code==200,options.text
    selection=next(row["selection"] for row in options.json()["options"] if row["selection"]["action_id"]=="plan")
    request = {
        "structured_action": selection,
        "request_id": "n15-15-ure2-npl-joint-retry",
    }
    url = f"/api/sessions/{session_id}/turns"

    # Fail only at the durable Saved Turn append, after the actual URE2 and
    # NPL candidate has been computed. The database transaction must roll back
    # every state, history, runtime-metadata and composition-audit write.
    with get_connection() as connection:
        connection.execute(
            "CREATE TRIGGER n15_15_abort BEFORE INSERT ON session_turns "
            "BEGIN SELECT RAISE(ABORT, 'n15-15 joint URE2/NPL rollback'); END"
        )

    try:
        _wire(monkeypatch)
        failed = api.post(url, json=request)
        assert failed.status_code == 500, failed.text
        after_failure = get_session(session_id)
        assert after_failure is not None
        assert _session_projection(after_failure) == _session_projection(before)
        assert read_composition_audit(session_id, 1) is None
        assert n04._row(world, after_failure["world_state"], GATE_KEY) is None
        assert parent_id not in {
            event.id for event in after_failure["world_state"].events
        }
        assert contest_event_id not in {
            event.id for event in after_failure["world_state"].events
        }
    finally:
        with get_connection() as connection:
            connection.execute("DROP TRIGGER IF EXISTS n15_15_abort")

    # The identical request identity is still eligible because the failed
    # transaction committed neither a turn nor either subsystem's effects.
    _wire(monkeypatch)
    retried = api.post(url, json=request)
    assert retried.status_code == 200, retried.text
    accepted = WorldState.model_validate(retried.json()["world_state"])
    persisted = get_session(session_id)
    assert persisted is not None
    assert persisted["turn_count"] == 1
    assert persisted["world_state"].model_dump(mode="json") == accepted.model_dump(
        mode="json"
    )

    audit = read_composition_audit(session_id, accepted.turn_index)
    assert audit is not None
    assert audit.event_id == parent_id
    assert audit.status == "completed"
    assert {receipt.operation for receipt in audit.receipts} >= {
        "contest", "progress", "evolution", "production", "allocation", "check",
    }

    # The URE2 accepted result is consumed by the real NPL branch only after
    # the shared candidate is committed: its N04 effect is linked to the exact
    # accepted URE2 parent event, not to a preview or model-authored claim.
    assert parent_id in {event.id for event in accepted.events}
    contest_event = next(
        event for event in accepted.events if event.id == contest_event_id
    )
    assert contest_event.caused_by_event_ids == [parent_id]
    gate = n04._row(world, accepted, GATE_KEY)
    assert gate is not None
    assert n04.location_available(world, accepted, "harbor") is False
    gate_events = [
        event for event in accepted.events
        if any(
            ref.storage_key == f"{n04.KIND}:{GATE_KEY}"
            for ref in event.target_refs
        )
    ]
    assert len(gate_events) == 1
    assert gate_events[0].caused_by_event_ids == [parent_id]

    # The committed request cannot repeat either URE2 settlement or its NPL
    # consequence; exact state, audit and single gate event remain unchanged.
    replay = api.post(url, json=request)
    assert replay.status_code == 409
    after_replay = get_session(session_id)
    assert after_replay is not None
    assert after_replay["turn_count"] == 1
    assert after_replay["world_state"].model_dump(mode="json") == (
        accepted.model_dump(mode="json")
    )
    assert read_composition_audit(session_id, accepted.turn_index) == audit
    assert len([
        event for event in after_replay["world_state"].events
        if any(
            ref.storage_key == f"{n04.KIND}:{GATE_KEY}"
            for ref in event.target_refs
        )
    ]) == 1
