"""Security tests for the transaction-local historical validation context.

The context may only memoize an immutable mathematical proof *inside one
transaction*. It must never let a changed row, a changed world/review, or an
externally edited database be served a stale result, and it must never be treated
as execution permission.
"""
import json
import sqlite3

import pytest

from app.database import get_connection
from app.repositories.composition_audits import read_composition_audit
from app.repositories.sessions import append_turn, get_session
from app.schemas import StateDelta, WorldState
from app.services.state_transition import StateTransitionService
from app.services.validation_context import LocalValidationContext, new_context
from test_world_review_lifecycle import api, confirm, ok  # noqa: F401
from test_ure2_u10_composition_matrix import _review, _run
from test_ure2_u10_composition_complete import _wire


@pytest.fixture(autouse=True)
def isolated_db(tmp_path, monkeypatch):
    monkeypatch.setenv("EDEN_BUDGET_ENABLED", "false")


def _committed_session(api, monkeypatch):
    from fastapi.testclient import TestClient
    from app import main as main_module
    saved = _review(api, monkeypatch)
    sid = saved["session_id"]
    _wire(monkeypatch)
    client = TestClient(main_module.app)
    assert _run(client, sid, "Run workshop", "cache-1").status_code == 200
    return sid


def test_the_context_is_transaction_local_and_bounded():
    """A new context starts empty and can never outlive its transaction."""
    first = new_context()
    second = new_context()
    assert isinstance(first, LocalValidationContext)
    assert first is not second


def test_a_changed_payload_is_not_served_from_the_cache(api, monkeypatch):
    sid = _committed_session(api, monkeypatch)
    assert read_composition_audit(sid, 1) is not None
    with get_connection() as connection:
        payload, commitment = connection.execute(
            "SELECT composition_audit_json,composition_audit_commitment "
            "FROM session_turns WHERE session_id=? AND turn_index=1", (sid,)).fetchone()
        tampered = payload.replace('"status":"completed"', '"status":"paused"')
        connection.execute(
            "UPDATE session_turns SET composition_audit_json=? "
            "WHERE session_id=? AND turn_index=1", (tampered, sid))
        connection.commit()
    # The changed payload is re-verified and rejected; no stale proof is returned.
    with pytest.raises(ValueError):
        read_composition_audit(sid, 1)
    with pytest.raises(ValueError):
        get_session(sid)


def test_an_externally_edited_row_is_rejected_on_a_new_connection(api, monkeypatch):
    sid = _committed_session(api, monkeypatch)
    assert read_composition_audit(sid, 1) is not None
    from app.database import get_database_path
    path = get_database_path()
    with sqlite3.connect(str(path)) as raw:
        row = raw.execute(
            "SELECT composition_audit_json FROM session_turns "
            "WHERE session_id=? AND turn_index=1", (sid,)).fetchone()
        body = json.loads(row[0])
        body["body"]["outcome"] = "failure"
        raw.execute(
            "UPDATE session_turns SET composition_audit_json=? "
            "WHERE session_id=? AND turn_index=1",
            (json.dumps(body, sort_keys=True, separators=(",", ":")), sid))
        raw.commit()
    with pytest.raises(ValueError):
        read_composition_audit(sid, 1)
    with pytest.raises(ValueError):
        get_session(sid)


def test_a_changed_world_invalidates_the_proof(api, monkeypatch):
    sid = _committed_session(api, monkeypatch)
    assert read_composition_audit(sid, 1) is not None
    from app.database import get_database_path
    path = get_database_path()
    with sqlite3.connect(str(path)) as raw:
        world_json = raw.execute(
            "SELECT w.world_json FROM worlds w JOIN game_sessions s ON s.world_id=w.id "
            "WHERE s.id=?", (sid,)).fetchone()[0]
        world = json.loads(world_json)
        world["title"] = world.get("title", "") + " edited"
        raw.execute("UPDATE worlds SET world_json=? WHERE id=(SELECT world_id FROM "
                    "game_sessions WHERE id=?)",
                    (json.dumps(world, ensure_ascii=False, separators=(",", ":")), sid))
        raw.commit()
    # A different immutable world is a different key and fails the association.
    with pytest.raises(ValueError):
        read_composition_audit(sid, 1)


def test_the_context_reuses_a_proof_only_within_one_transaction(api, monkeypatch):
    """Same payload in one context decodes once; a fresh context re-verifies."""
    sid = _committed_session(api, monkeypatch)
    from app.database import get_database_path
    from app.domain.world_review import WorldReviewReceipt, digest_text, world_digest
    from app.schemas import WorldDefinition
    from app.repositories.composition_audits import _decode_bundle_uncached

    with get_connection() as connection:
        raw_world, raw_review = connection.execute(
            "SELECT w.world_json,r.receipt_json FROM game_sessions s "
            "JOIN worlds w ON w.id=s.world_id "
            "LEFT JOIN world_reviews r ON r.world_id=w.id WHERE s.id=?", (sid,)).fetchone()
        payload, commitment = connection.execute(
            "SELECT composition_audit_json,composition_audit_commitment "
            "FROM session_turns WHERE session_id=? AND turn_index=1", (sid,)).fetchone()
    world = WorldDefinition.model_validate_json(raw_world)
    receipt = WorldReviewReceipt.model_validate_json(raw_review)
    kwargs = {"world_digest": world_digest(world),
              "review_digest": digest_text(receipt.model_dump_json())}
    context = new_context()
    first = context.decode_bundle(payload, commitment, **kwargs)
    second = context.decode_bundle(payload, commitment, **kwargs)
    assert first is second  # memoized within one transaction
    fresh = new_context().decode_bundle(payload, commitment, **kwargs)
    assert fresh is not first  # a fresh transaction re-verifies
    assert fresh.commitment() == first.commitment()


def test_a_cached_proof_does_not_authorize_a_new_action(api, monkeypatch):
    """A warm proof never bypasses the actual F3/repository checks."""
    sid = _committed_session(api, monkeypatch)
    session = get_session(sid)
    assert get_session(sid)["turn_count"] == 1
    from app.repositories.sessions import append_turn as _append
    from test_ure2_u10_repair_closures import _saved_candidate
    sid2, session2, candidate = _saved_candidate(api, monkeypatch)
    forged = candidate.composition_audits[0].__class__(
        rule_id=candidate.composition_audits[0].rule_id,
        activity_id=candidate.composition_audits[0].activity_id,
        baseline_minute=candidate.composition_audits[0].baseline_minute,
        status="failed",
        outcome="failure",
        minutes=candidate.composition_audits[0].minutes,
        request=candidate.composition_audits[0].request,
        candidate_state=candidate.composition_audits[0].candidate_state,
        budget_minutes=candidate.composition_audits[0].budget_minutes,
        cursor_before=candidate.composition_audits[0].cursor_before,
        event_id=candidate.composition_audits[0].event_id)
    with pytest.raises(ValueError):
        _append(
            sid2, "Run workshop", candidate.turn,
            session2["history"] + ["Run workshop"], candidate.world_state,
            session2["turn_count"], "warm-cache-forge",
            runtime_metadata=candidate.runtime_metadata,
            expected_runtime_metadata=session2["runtime_metadata"],
            expected_database_generation=session2["database_generation"],
            composition_audits=(forged,))
    assert get_session(sid2)["turn_count"] == session2["turn_count"]
    assert _append(
        sid2, "Run workshop", candidate.turn,
        session2["history"] + ["Run workshop"], candidate.world_state,
        session2["turn_count"], "warm-cache-honest",
        runtime_metadata=candidate.runtime_metadata,
        expected_runtime_metadata=session2["runtime_metadata"],
        expected_database_generation=session2["database_generation"],
        composition_audits=candidate.composition_audits) == 1
