"""Private U05 history, inside the existing authoritative turn transaction."""
from __future__ import annotations

from dataclasses import asdict
import json

from app.compat.legacy_runtime import (
    decode_runtime_snapshot, project_runtime_metadata_to_legacy_state,
)
from app.domain.actions import RuleActionPayload
from app.domain.source_provenance import validate_world_source_spans
from app.domain.world_review import WorldReviewReceipt, validate_review_snapshot
from app.schemas import WorldDefinition, WorldState
from app.services.rule_engine import DirectedContestActionRule, directed_contest_keys, has_directed_contest
from app.services.world_profile import resolve_world_profile
from app.services.ure_contest_public_runtime import (
    contest_event_summary, validate_contest_world_binding, validate_contest_snapshot,
)

MAX_CONTEST_AUDIT_BYTES = 256 * 1024


def _exact(left, right):
    return json.dumps(left, sort_keys=True, allow_nan=False) == json.dumps(right, sort_keys=True, allow_nan=False)


def _require(condition, reason):
    if not condition:
        raise ValueError(reason)


def _receipt(raw_world, raw_receipt, source, source_name):
    _require(type(raw_receipt) is str, "Missing authoritative contest review")
    receipt = WorldReviewReceipt.model_validate_json(raw_receipt)
    validate_review_snapshot(raw_world, receipt, source or "", source_name or "")
    validate_world_source_spans(WorldDefinition.model_validate_json(raw_world), source or "")
    return receipt


def _events(world, state, turn_index=None):
    from app.services.state_transition import _safe_id
    package = resolve_world_profile(world.world_bible).rule_package
    if package is None:
        return ()
    keys = tuple(_safe_id(key) for key, rule in package.actions.items()
                 if isinstance(rule, DirectedContestActionRule))
    return tuple(e for e in state.events if e.event_type == "rule_action"
                 and e.source_action_id == e.id
                 and any(e.id == f"turn-{e.turn_index}-rule-{key}"[:96] for key in keys)
                 and (turn_index is None or e.turn_index == turn_index))


def _reserved_map(world, state=None):
    package = resolve_world_profile(world.world_bible).rule_package
    _require(package is not None, "Invalid directed contest package")
    keys = directed_contest_keys(package)
    entities = {"character:" + c.id for c in world.world_bible.characters}
    entities.update("faction:" + f.id for f in world.world_bible.factions)
    result = {}
    for entity in sorted(entities):
        result[entity] = {}
        for key in sorted(keys):
            value = package.attributes[key].default if state is None else state.entity_attributes.get(entity, {}).get(key)
            package.attributes[key].check(value)
            result[entity][key] = value
    return result


def _check_event(event, verified):
    _require(event.id == event.source_action_id == verified.action_id
             and event.turn_index == verified.turn_index
             and event.event_type == "rule_action"
             and event.day_index == verified.original_day_index
             and event.minute_of_day == verified.original_minute_of_day
             and event.location_id == verified.original_location_id
             and event.actor_ref is not None and event.actor_ref.storage_key == verified.actor_key
             and [ref.storage_key for ref in event.target_refs] == [verified.target_key]
             and event.summary.endswith(contest_event_summary(verified.candidate)),
             "Invalid contest audit event association")


def _verify_row(world, receipt, sid, index, payload, action_id, commitment, *, state=None):
    try:
        _require(type(payload) is str and 0 < len(payload.encode("utf-8")) <= MAX_CONTEST_AUDIT_BYTES
                 and type(action_id) is str and 1 <= len(action_id) <= 96
                 and type(commitment) is str and len(commitment) == 64
                 and all(c in "0123456789abcdef" for c in commitment),
                 "Invalid private contest audit row")
        from app.services.ure_contest_audit_evidence import verify_contest_audit
        from app.services.ure_contest_review_binding import bind_reviewed_contest
        from app.services.ure_contest_settlement import settle_reviewed_contest
        verified = verify_contest_audit(world, payload, receipt=receipt, session_id=sid,
            turn_index=index, action_id=action_id, expected_commitment=commitment)
        inputs = verified.replay_inputs
        scope = ("saved", sid)
        from app.services.ure_contest_disengagement import settle_disengagement
        settle = settle_disengagement if inputs.disengage else settle_reviewed_contest
        # The encoded binding is evidence, never authority. Re-derive C's
        # reviewed binding from the immutable stored receipt and old snapshot.
        validate_contest_world_binding(world, receipt)
        actual_binding = bind_reviewed_contest(world, inputs.original_state, receipt=receipt,
                                               scope=scope, rule_id=verified.rule_id)
        _require(_exact(asdict(actual_binding), asdict(inputs.binding)), "Stale historical contest binding")
        from app.services.archival_replay import archival_replay
        with archival_replay():
            detached, candidate = settle(world, inputs.original_state, actual_binding,
                inputs.request, inputs.proposal, scope=scope)
        _require(_exact(asdict(candidate), asdict(verified.candidate))
                 and _exact({key: detached.entity_attributes[key] for key in verified.after_attributes},
                            verified.after_attributes), "Historical contest settlement mismatch")
        if state is not None:
            matches = [e for e in state.events if e.id == action_id]
            _require(len(matches) <= 1, "Duplicate contest occurrence")
            if matches:
                _check_event(matches[0], verified)
            elif state.turn_index == index:
                raise ValueError("Latest contest event missing")
        return verified
    except (ImportError, ValueError, TypeError, KeyError, AttributeError, OverflowError, RecursionError):
        raise ValueError("Invalid private contest audit replay evidence") from None


def _rows(connection, sid):
    return connection.execute(
        "SELECT turn_index,contest_audit_json,contest_audit_action_id,contest_audit_commitment "
        "FROM session_turns WHERE session_id=? AND (contest_audit_json IS NOT NULL "
        "OR contest_audit_action_id IS NOT NULL OR contest_audit_commitment IS NOT NULL) "
        "ORDER BY turn_index", (sid,))


def validate_contest_history(connection, sid, world, receipt, state, count, *, context=None):
    """Recompute every retained private row and check reserved counter continuity.

    A composition-owned contest node is settled as part of one turn and its
    accepted evidence lives in that turn's *composition* bundle, not the standalone
    one-per-turn contest row (whose contract is unchanged). Composition turns
    therefore contribute their verified reserved-counter writes to the same
    continuity walk, in turn order, rather than being treated as missing standalone
    evidence. ``validate_composition_history`` still recomputes each composition
    bundle from its trusted baseline; this function consumes only those proven
    counter deltas.
    """
    from app.services.ure_contest_disengagement import read_closure, closure_state
    from app.repositories.composition_audits import composition_counter_writes
    actual_closure = read_closure(world, state)
    if not has_directed_contest(world):
        _require(_rows(connection, sid).fetchone() is None, "Contest evidence outside reviewed world")
        return
    validate_contest_world_binding(world, receipt)
    validate_contest_snapshot(world, state)
    _require(type(count) is int and state.turn_index == count, "Invalid contest history revision")

    timeline = []
    for index, payload, action_id, commitment in _rows(connection, sid):
        _require(type(index) is int and 1 <= index <= count, "Invalid contest audit history turn")
        verified = _verify_row(world, receipt, sid, index, payload, action_id, commitment, state=state)
        timeline.append(("standalone", index, verified, action_id))
    for index, writes, action_ids in composition_counter_writes(
            connection, sid, world, receipt, context):
        _require(type(index) is int and 1 <= index <= count,
                 "Invalid composition audit history turn")
        timeline.append(("composition", index, writes, action_ids))
    timeline.sort(key=lambda row: (row[1], 0 if row[0] == "standalone" else 1))
    _require(len({row[1] for row in timeline}) == len(timeline),
             "A turn cannot own both standalone and composition contest evidence")

    expected = _reserved_map(world)
    expected_closure = None
    pending = {e.id for e in _events(world, state)}
    for kind, index, payload, action_id in timeline:
        if kind == "standalone":
            verified = payload
            _require(expected_closure is None
                     and read_closure(world, verified.replay_inputs.original_state) is None,
                     "Contest history after closure")
            if verified.replay_inputs.disengage:
                expected_closure = closure_state(verified.rule_id, verified.actor_key,
                                                 verified.target_key, index)
            _require(_exact(expected, _reserved_map(world, verified.replay_inputs.original_state)),
                     "Contest counter history is not continuous")
            for write in verified.writes:
                _require(type(write.before) is int and type(write.after) is int
                         and expected[write.entity_key][write.attribute] == write.before,
                         "Contest history write does not match previous counter")
                expected[write.entity_key][write.attribute] = write.after
            pending.discard(action_id)
        else:
            for entity_key, attribute, before, after in payload:
                _require(expected.get(entity_key, {}).get(attribute) == before,
                         "Composition contest history is not continuous")
                expected[entity_key][attribute] = after
            for event_id in action_id:
                pending.discard(event_id)
    _require(not pending and actual_closure == expected_closure
             and _exact(expected, _reserved_map(world, state)),
             "Missing contest evidence or changed protected counters/closure")


def prepare_committed_contest_audit(connection, sid, index, existing, projected, captures, *,
                                     structured_action, player_action, composition_present=False):
    """Rebuild from actual saved state under the existing CAS write lock."""
    try:
        world = WorldDefinition.model_validate_json(existing["world_json"])
        if composition_present:
            # A composition-owned contest node produces its accepted evidence in
            # the composition bundle, not the standalone one-per-turn contract.
            # This turn must therefore carry no standalone capture.
            _require(type(captures) is tuple and not captures,
                     "Composition contest must not also emit a standalone capture")
            return None, None, None
        if not has_directed_contest(world):
            _require(type(captures) is tuple and not captures and _rows(connection, sid).fetchone() is None,
                     "Contest evidence outside reviewed world")
            return None, None, None
        from app.services.state_transition import ContestAuditCapture, migrate_world_state
        receipt = _receipt(existing["world_json"], existing["world_review_json"],
                           existing["review_source_text"], existing["review_source_name"])
        record = validate_contest_world_binding(world, receipt)
        _require(record is not None, "Missing reviewed contest")
        old_payload, metadata, _ = decode_runtime_snapshot(existing["world_state_json"], existing["runtime_metadata_json"])
        original, _ = migrate_world_state(world, old_payload)
        _require(original.turn_index == index - 1 and metadata is not None, "Invalid original contest save")
        validate_contest_history(connection, sid, world, receipt, original, index - 1)
        validate_contest_snapshot(world, projected)
        from app.services.ure_contest_disengagement import read_closure, verify_disengagement, withdrawal_identity
        withdrawal_id, _ = withdrawal_identity(resolve_world_profile(world.world_bible).rule_package)
        events = _events(world, projected, index)
        _require(type(captures) is tuple and len(captures) <= 1 and len(captures) == len(events),
                 "Missing or duplicate accepted contest capture")
        if not captures:
            _require(_exact(_reserved_map(world, original), _reserved_map(world, projected))
                     and read_closure(world, original) == read_closure(world, projected),
                     "Unapproved protected contest counter or closure change")
            return None, None, None
        capture = captures[0]
        _require(type(capture) is ContestAuditCapture and capture.event_id == capture.request.action_id == events[0].id
                 and structured_action is not None
                 and structured_action.action_id in (record.plan.config.rule_id, withdrawal_id)
                 and structured_action.revision == original.turn_index,
                 "Invalid accepted contest occurrence")
        from app.database import get_database_generation
        from app.services.structured_actions import resolve_selection
        route = resolve_selection(world, original, structured_action, ("saved", sid, get_database_generation()),
                                  contest_review=receipt)
        _require(route is not None and route.contest_target_key and route.action_label == player_action
                 and route.action_id == record.plan.config.rule_id
                 and route.contest_disengage == (structured_action.action_id == withdrawal_id),
                 "Invalid original reviewed contest selection")
        from app.services.ure_contest_public_runtime import bind_public_contest
        from app.services.ure_contest_settlement import verify_reviewed_contest
        from app.services.ure_contest_audit_evidence import encode_contest_audit
        scope = ("saved", sid)
        binding = bind_public_contest(world, original, receipt, scope, record.plan.config.rule_id)
        # F3 used the prepared budget projection. Strip only the redundant
        # runtime projection using the actual old SQL ledger, never rewrite
        # any mechanical/hidden world fact to make a candidate fit.
        captured_state = project_runtime_metadata_to_legacy_state(capture.candidate_state, metadata)
        verify = verify_disengagement if route.contest_disengage else verify_reviewed_contest
        detached, candidate = verify(capture.candidate, captured_state, world,
            original, binding, capture.request, capture.proposal, scope=scope)
        normalized = capture.proposal.model_copy(update={"payload": RuleActionPayload(rule_id=binding.rule_id)})
        _require(type(capture.minutes) is int and capture.minutes == candidate.result.minutes,
                 "Invalid contest elapsed interval")
        payload = encode_contest_audit(world, original, binding, capture.request, normalized,
            receipt=receipt, scope=scope, candidate=candidate, candidate_state=detached,
            consumed_minutes=capture.minutes, disengage=route.contest_disengage)
        commitment = candidate.commitment()
        verified = _verify_row(world, receipt, sid, index, payload, capture.event_id, commitment, state=projected)
        actual_elapsed = (projected.day_index - original.day_index)*1440 + projected.minute_of_day - original.minute_of_day
        expected_closure = read_closure(world, detached.model_copy(update={"turn_index": index}))
        _require(actual_elapsed == verified.minutes
                 and read_closure(world, projected) == expected_closure
                 and _exact(_reserved_map(world, detached), _reserved_map(world, projected))
                 and _exact({key: projected.entity_attributes.get(key) for key in verified.after_attributes},
                            verified.after_attributes), "Final accepted contest state/time mismatch")
        return payload, capture.event_id, commitment
    except (ImportError, ValueError, TypeError, KeyError, AttributeError, OverflowError, RecursionError):
        raise ValueError("Invalid or oversized private contest audit capture") from None


def _session_rows(connection, session_id=None):
    sql = ("SELECT s.id,w.world_json,s.world_state_json,s.runtime_metadata_json,s.turn_count,"
           "r.receipt_json,d.source_text,d.source_name FROM game_sessions s "
           "JOIN worlds w ON w.id=s.world_id LEFT JOIN world_reviews r ON r.world_id=w.id "
           "LEFT JOIN source_documents d ON d.session_id=s.id")
    if session_id is not None:
        return connection.execute(sql + " WHERE s.id=?", (session_id,))
    return connection.execute(sql + " WHERE instr(w.world_json,'\"directed_contest\"')>0 "
        "OR instr(w.world_json,'eden_ure_contest_review_binding')>0 "
        "OR instr(w.world_json,'ure-contest-review-binding')>0 "
        "OR EXISTS (SELECT 1 FROM session_turns t WHERE t.session_id=s.id AND "
        "(t.contest_audit_json IS NOT NULL OR t.contest_audit_action_id IS NOT NULL OR t.contest_audit_commitment IS NOT NULL))")


def validate_saved_contest_audits(connection):
    for sid, raw_world, raw_state, raw_metadata, count, raw_review, source, source_name in _session_rows(connection):
        world = WorldDefinition.model_validate_json(raw_world)
        # SQL marker text is only a candidate-discovery filter. An ordinary
        # legacy world may mention the marker in a title or narrative, without
        # possessing the reserved rule or system component.
        if not has_directed_contest(world):
            _require(_rows(connection, sid).fetchone() is None,
                     "Contest evidence outside reviewed world")
            continue
        receipt = _receipt(raw_world, raw_review, source, source_name)
        state, _, _ = decode_runtime_snapshot(raw_state, raw_metadata)
        validate_contest_history(connection, sid, world, receipt, WorldState.model_validate(state), count)


def read_contest_audit(session_id, turn_index):
    """Private local historical consumer. No HTTP or narrative exposure."""
    _require(type(turn_index) is int and turn_index >= 1, "Invalid historical contest turn")
    from app.database import get_connection
    with get_connection() as connection:
        # Correlate the immutable world, current state and all history rows
        # in one SQLite read snapshot, including against external writers.
        connection.execute("BEGIN")
        row = _session_rows(connection, session_id).fetchone()
        if row is None:
            return None
        sid, raw_world, raw_state, raw_metadata, count, raw_review, source, source_name = row
        world = WorldDefinition.model_validate_json(raw_world)
        if not has_directed_contest(world):
            _require(_rows(connection, sid).fetchone() is None, "Unexpected private contest row")
            return None
        receipt = _receipt(raw_world, raw_review, source, source_name)
        state_payload, _, _ = decode_runtime_snapshot(raw_state, raw_metadata)
        state = WorldState.model_validate(state_payload)
        validate_contest_history(connection, sid, world, receipt, state, count)
        raw = connection.execute("SELECT contest_audit_json,contest_audit_action_id,contest_audit_commitment "
            "FROM session_turns WHERE session_id=? AND turn_index=?", (sid, turn_index)).fetchone()
        if raw is None or all(v is None for v in raw):
            return None
        return _verify_row(world, receipt, sid, turn_index, *raw, state=state)
