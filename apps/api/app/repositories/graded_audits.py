"""Private, authoritative saved-turn audit persistence boundary. No HTTP consumer.

All writers are inside sessions.append_turn's existing CAS transaction.
Only the controller's accepted F3 capture may initiate evidence creation.
The codec owns canonical replay; this repository owns storage association.
"""
from __future__ import annotations

import json

from app.compat.legacy_runtime import decode_runtime_snapshot
from app.schemas import WorldDefinition, WorldState
from app.services.ure_check_settlement import graded_event_summary

MAX_GRADED_AUDIT_BYTES = 256 * 1024
def _graded_events(world, state, turn_index=None):
    from app.services.rule_engine import GradedActionRule
    from app.services.world_profile import resolve_world_profile
    from app.services.state_transition import _safe_id
    package = resolve_world_profile(world.world_bible).rule_package
    if package is None:
        return ()
    keys = tuple(_safe_id(key) for key, rule in package.actions.items()
                 if isinstance(rule, GradedActionRule))
    return tuple(e for e in state.events if e.event_type == "rule_action"
                 and e.source_action_id == e.id
                 and any(e.id == f"turn-{e.turn_index}-rule-{key}"[:96] for key in keys)
                 and (turn_index is None or e.turn_index == turn_index))


def _check_event(event, verified, action_id, turn_index):
    identity = verified.receipt.identity
    if (event.id != action_id or event.source_action_id != action_id
            or event.turn_index != turn_index or event.event_type != "rule_action"
            or event.day_index != verified.original_day_index
            or event.minute_of_day != verified.original_minute_of_day
            or event.location_id != verified.original_location_id
            or event.actor_ref is None or event.actor_ref.storage_key != identity.actor_key
            or event.target_refs
            or not event.summary.endswith(graded_event_summary(verified.receipt, verified.minutes))):
        raise ValueError("Invalid graded audit event association")


def _verify_row(world, session_id, turn_index, payload, action_id, commitment, *, state=None):
    if (type(payload) is not str or not payload
            or len(payload.encode("utf-8")) > MAX_GRADED_AUDIT_BYTES
            or type(action_id) is not str or not action_id or len(action_id) > 96
            or type(commitment) is not str or len(commitment) != 64
            or any(c not in "0123456789abcdef" for c in commitment)):
        raise ValueError("Invalid private graded audit storage")
    from app.services.ure_check_audit import verify_graded_audit
    try:
        verified = verify_graded_audit(world, payload, session_id=session_id,
            turn_index=turn_index, action_id=action_id, expected_receipt_commitment=commitment)
    except (ValueError, TypeError, KeyError, OverflowError, RecursionError):
        raise ValueError("Invalid private graded audit replay evidence") from None
    if state is not None:
        matches = [e for e in state.events if e.id == action_id]
        if len(matches) > 1:
            raise ValueError("Duplicate graded audit event")
        if matches:
            _check_event(matches[0], verified, action_id, turn_index)
        elif state.turn_index == turn_index:
            raise ValueError("Latest committed graded event missing")
    return verified


def prepare_committed_graded_audit(session_id, turn_index, existing, projected_state, captures):
    """Called before SQL UPDATE/INSERT under the existing write transaction."""
    from app.services.state_transition import GradedAuditCapture, migrate_world_state
    from app.services.ure_check_runtime import RuntimeGradedReceipt
    if not captures and '"graded_check"' not in existing["world_json"]:
        return None, None, None
    world = WorldDefinition.model_validate_json(existing["world_json"])
    events = _graded_events(world, projected_state, turn_index)
    if type(captures) is not tuple or len(captures) > 1 or len(events) != len(captures):
        raise ValueError("Missing or duplicate accepted graded audit capture")
    if not captures:
        return None, None, None
    capture = captures[0]
    if (type(capture) is not GradedAuditCapture or type(capture.receipt) is not RuntimeGradedReceipt
            or capture.event_id != capture.request.action_id or events[0].id != capture.event_id):
        raise ValueError("Invalid accepted graded audit capture")
    old_payload, _, _ = decode_runtime_snapshot(existing["world_state_json"], existing["runtime_metadata_json"])
    original, _ = migrate_world_state(world, old_payload)
    if original.turn_index != turn_index - 1:
        raise ValueError("Invalid graded audit original revision")
    from app.services.ure_check_audit import encode_graded_audit
    try:
        payload = encode_graded_audit(world, original, capture.request, capture.proposal,
            scope=("saved", session_id), receipt=capture.receipt,
            after_attributes=capture.after_attributes, consumed_minutes=capture.minutes)
    except (ValueError, TypeError, KeyError, OverflowError, RecursionError):
        raise ValueError("Invalid or oversized private graded audit capture") from None
    commitment = capture.receipt.commitment
    verified = _verify_row(world, session_id, turn_index, payload, capture.event_id,
                           commitment, state=projected_state)
    actor_key = capture.request.actor_ref.storage_key
    original_absolute = (original.day_index - 1) * 1440 + original.minute_of_day
    accepted_absolute = (projected_state.day_index - 1) * 1440 + projected_state.minute_of_day
    if (verified.receipt != capture.receipt or verified.minutes != capture.minutes
            or events[0].location_id != original.current_location_id
            or accepted_absolute - original_absolute != verified.minutes
            or json.dumps(projected_state.entity_attributes.get(actor_key), sort_keys=True, allow_nan=False)
                != json.dumps(verified.after_attributes, sort_keys=True, allow_nan=False)):
        raise ValueError("Graded audit does not match accepted settlement")
    return payload, capture.event_id, commitment


def read_graded_audit(session_id: str, turn_index: int):
    """Local internal consumer: independently replay a committed historical turn.

    No caller-supplied world, original snapshot, receipt or model input.
    Returns None for legacy/non-graded turns; never exposes evidence over HTTP.
    """
    if type(turn_index) is not int or turn_index < 1:
        raise ValueError("Invalid historical turn")
    from app.database import get_connection
    with get_connection() as connection:
        row = connection.execute(
            "SELECT t.graded_audit_json, t.graded_audit_action_id, t.graded_audit_commitment, "
            "w.world_json, s.world_state_json, s.runtime_metadata_json, s.turn_count "
            "FROM game_sessions s JOIN worlds w ON w.id=s.world_id "
            "LEFT JOIN session_turns t ON t.session_id=s.id AND t.turn_index=? WHERE s.id=?",
            (turn_index, session_id)).fetchone()
        if row is None:
            return None
        payload, action_id, commitment = row[0], row[1], row[2]
        state_payload, _, _ = decode_runtime_snapshot(row[4], row[5])
        state = WorldState.model_validate(state_payload)
        world = WorldDefinition.model_validate_json(row[3])
        if all(value is None for value in (payload, action_id, commitment)):
            if _graded_events(world, state, turn_index):
                raise ValueError("Missing retained graded audit evidence")
            return None
        if turn_index > row[6] or state.turn_index != row[6]:
            raise ValueError("Invalid historical graded audit revision")
        return _verify_row(world, session_id, turn_index, payload, action_id, commitment, state=state)


def validate_saved_graded_audits(connection):
    """Validate private rows before replacing a database from a backup.

    Stream rows; verify every stored record, not just the bounded event window.
    No arbitrary evidence retention cut-off, no rewriting or synthesizing.
    """
    for session_id, raw_world, raw_state, raw_metadata, count in connection.execute(
        "SELECT s.id,w.world_json,s.world_state_json,s.runtime_metadata_json,s.turn_count "
        "FROM game_sessions s JOIN worlds w ON w.id=s.world_id "
        "WHERE instr(w.world_json,'\"graded_check\"')>0 OR EXISTS "
        "(SELECT 1 FROM session_turns t WHERE t.session_id=s.id AND "
        "(t.graded_audit_json IS NOT NULL OR t.graded_audit_action_id IS NOT NULL "
        "OR t.graded_audit_commitment IS NOT NULL))"
    ):
        world = WorldDefinition.model_validate_json(raw_world)
        state_payload, _, _ = decode_runtime_snapshot(raw_state, raw_metadata)
        state = WorldState.model_validate(state_payload)
        if state.turn_index != count:
            raise ValueError("Invalid graded audit save revision")
        pending = {e.id for e in _graded_events(world, state)}
        for turn_index, payload, action_id, commitment in connection.execute(
            "SELECT turn_index,graded_audit_json,graded_audit_action_id,graded_audit_commitment "
            "FROM session_turns WHERE session_id=? AND (graded_audit_json IS NOT NULL "
            "OR graded_audit_action_id IS NOT NULL OR graded_audit_commitment IS NOT NULL)",
            (session_id,)):
            if type(turn_index) is not int or not 1 <= turn_index <= count:
                raise ValueError("Invalid graded audit turn association")
            _verify_row(world, session_id, turn_index, payload, action_id, commitment, state=state)
            pending.discard(action_id)
        if pending:
            raise ValueError("Missing retained graded audit evidence")
