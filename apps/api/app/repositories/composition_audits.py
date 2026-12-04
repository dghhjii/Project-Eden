"""Private U10 composition audit storage inside the authoritative turn transaction.

A composed recipe settles at most once per accepted turn. Its evidence is ONE
bounded canonical bundle (see ``ure_composition_receipts``) carrying the single
full authoritative pre-turn baseline snapshot, the immutable world/review identity,
the replay inputs (rule/actor/activity/budget/cursors), the accepted node receipts
and the branch/skipped decisions.

This repository never trusts the coordinator. At append time it:
1. reads the *actual stored* pre-turn snapshot (never a caller-supplied JSON),
2. normalizes it through the supported runtime projection/migration,
3. re-runs the whole reviewed recipe chunk from that baseline,
4. recomputes the bundle from its own result and compares every field, and
5. only then returns the encoded bundle to be stored in the same transaction.

If anything disagrees it raises, the transaction rolls back, and no turn/state/
event is written. F2 receipts are claims only; they are never read here.
"""
from __future__ import annotations

from app.compat.legacy_runtime import decode_runtime_snapshot
from app.domain.source_provenance import validate_world_source_spans
from app.domain.world_review import (
    WorldReviewReceipt, digest_text, validate_review_snapshot, world_digest,
)
from app.schemas import WorldDefinition
from app.services.rule_engine import ReviewedCompositionActionRule
from app.services.state_engine import migrate_world_state
from app.services.world_profile import resolve_world_profile

MAX_AUDIT_BYTES = 1024 * 1024


def _require(condition, reason):
    if not condition:
        raise ValueError(reason)


def _receipt(raw_world, raw_receipt, source, source_name):
    _require(type(raw_receipt) is str, "Missing authoritative composition review")
    receipt = WorldReviewReceipt.model_validate_json(raw_receipt)
    validate_review_snapshot(raw_world, receipt, source or "", source_name or "")
    validate_world_source_spans(WorldDefinition.model_validate_json(raw_world),
                                source or "")
    return receipt


def _rows(connection, sid):
    return connection.execute(
        "SELECT turn_index,composition_audit_json,composition_audit_action_id,"
        "composition_audit_commitment FROM session_turns WHERE session_id=? AND "
        "(composition_audit_json IS NOT NULL OR composition_audit_action_id IS NOT NULL "
        "OR composition_audit_commitment IS NOT NULL) ORDER BY turn_index", (sid,))


def _composition_rules(world):
    package = resolve_world_profile(world.world_bible).rule_package
    if package is None:
        return {}
    return {key: rule for key, rule in package.actions.items()
            if isinstance(rule, ReviewedCompositionActionRule)}


def _bundle_from_recomputation(world, receipt, recomputed, baseline, index,
                               capture, scope, rule):
    """Build the canonical bundle body from a fresh trusted recomputation."""
    from app.services.ure_composition_receipts import CompositionAuditBundle
    from app.services.ure_composition_review import composition_review_digest
    return CompositionAuditBundle(
        world_id=world.id,
        world_digest=world_digest(world),
        review_revision_id=digest_text(receipt.confirmed_revision_id),
        review_source_digest=receipt.history[-1].source_sha256,
        review_receipt_digest=digest_text(receipt.model_dump_json()),
        recipe_id=rule.reviewed_composition.recipe_id,
        spec_version=rule.reviewed_composition.version,
        configuration_digest=composition_review_digest(world, capture.rule_id),
        dependency_digest=composition_review_digest(world, capture.rule_id),
        rule_id=capture.rule_id,
        actor_key=capture.request.actor_ref.storage_key,
        budget_minutes=capture.budget_minutes,
        scope=scope,
        turn_index=index,
        action_id=capture.event_id,
        activity_id=capture.activity_id,
        status=recomputed.status,
        outcome=recomputed.outcome,
        baseline_minute=recomputed.baseline_minute,
        elapsed_minutes=recomputed.elapsed_minutes,
        baseline_state=baseline.model_dump(mode="json"),
        receipts=tuple(recomputed.composed.receipts),
        decisions=tuple(recomputed.composed.branch_decisions),
        skipped=tuple(recomputed.composed.skipped),
        cursor_before=tuple(capture.cursor_before),
        cursor_after=tuple(recomputed.cursor_after),
        event_id=capture.event_id,
    )


def prepare_committed_composition_audit(connection, sid, index, existing, projected,
                                        captures):
    """Rebuild one composition bundle from actual stored state under the CAS lock.

    Returns ``(payload, action_id, commitment)`` to store, or ``(None, None, None)``
    when the turn is not a composition. Raises on any inconsistency so the whole
    turn rolls back.
    """
    _require(type(captures) is tuple and len(captures) <= 1,
             "Missing or duplicate accepted composition capture")
    if not captures:
        return None, None, None
    from app.services.state_transition import CompositionAuditCapture
    from app.services.ure_composition_receipts import encode_composition_audit
    from app.services.ure_composition_trusted import (
        absolute_minute, settle_reviewed_composition,
    )

    capture = captures[0]
    _require(type(capture) is CompositionAuditCapture, "Invalid composition capture")
    world = WorldDefinition.model_validate_json(existing["world_json"])
    rules = _composition_rules(world)
    rule = rules.get(capture.rule_id)
    _require(rule is not None, "Composition capture names an unknown rule")
    receipt = _receipt(existing["world_json"], existing["world_review_json"],
                       existing["review_source_text"], existing["review_source_name"])

    old_payload, metadata, _ = decode_runtime_snapshot(
        existing["world_state_json"], existing["runtime_metadata_json"])
    _require(metadata is not None, "Composition requires a typed runtime ledger")
    baseline, _ = migrate_world_state(world, old_payload)
    _require(baseline.turn_index == index - 1, "Invalid original composition save")
    _require(absolute_minute(baseline) == capture.baseline_minute,
             "Composition baseline minute does not match the stored pre-turn state")
    _require(capture.event_id == capture.request.action_id,
             "Invalid composition occurrence identity")
    _require(capture.event_id in {e.id for e in projected.events},
             "Composition parent event missing from committed state")

    package = resolve_world_profile(world.world_bible).rule_package
    scope = ("saved", sid)
    recomputed = settle_reviewed_composition(
        world, package, baseline, capture.rule_id,
        actor_key=capture.request.actor_ref.storage_key, replay_scope=scope,
        attempt_id=capture.event_id, activity_id=capture.activity_id,
        budget_minutes=capture.budget_minutes, review_receipt=receipt)
    _require(recomputed.accepted, "Composition did not settle an accepted chunk")
    _require(recomputed.status == capture.status, "Composition status mismatch")
    _require(recomputed.outcome == capture.outcome, "Composition outcome mismatch")
    _require(recomputed.elapsed_minutes == capture.minutes,
             "Composition elapsed interval mismatch")
    _require(recomputed.candidate_state.model_dump(mode="json")
             == capture.candidate_state.model_dump(mode="json"),
             "Composition candidate does not match independent recomputation")

    bundle = _bundle_from_recomputation(world, receipt, recomputed, baseline,
                                        index, capture, scope, rule)
    payload, commitment = encode_composition_audit(bundle)
    return payload, capture.event_id, commitment


def composition_counter_writes(connection, sid, world):
    """Verified reserved-counter writes owned by each composition turn.

    Returns ``[(turn_index, [(entity_key, attribute, before, after), ...],
    [accepted_event_ids]), ...]``. Each bundle is decoded and its contest node
    receipts are the authority for the counter deltas; the caller folds these into
    the merged contest continuity walk. A composition turn with no contest node
    contributes an empty delta but still owns its parent event id so it is not
    mistaken for missing standalone evidence.
    """
    from app.services.rule_engine import directed_contest_keys
    from app.services.ure_composition_receipts import decode_composition_audit
    package_keys = directed_contest_keys(
        resolve_world_profile(world.world_bible).rule_package)
    result = []
    for turn_index, payload, action_id, commitment in _rows(connection, sid).fetchall():
        body = decode_composition_audit(payload, expected_commitment=commitment)
        writes = []
        for receipt in body.receipts:
            if receipt.operation != "contest":
                continue
            for entity_key, attribute, before, after in receipt.writes:
                if attribute in package_keys:
                    writes.append((entity_key, attribute, before, after))
        event_ids = [body.event_id]
        result.append((turn_index, writes, event_ids))
    return result


def validate_composition_history(connection, sid, world, receipt, state, count):
    """Recompute every retained private composition row against the stored world."""
    rows = _rows(connection, sid).fetchall()
    if not rows:
        return
    from app.services.ure_composition_receipts import decode_composition_audit
    from app.services.ure_composition_trusted import (
        absolute_minute, settle_reviewed_composition,
    )
    package = resolve_world_profile(world.world_bible).rule_package
    _require(package is not None, "Invalid reviewed composition package")
    scope = ("saved", sid)
    previous_cursor = ()
    for index, payload, action_id, commitment in rows:
        body = decode_composition_audit(payload, expected_commitment=commitment)
        _require(type(index) is int and 1 <= index <= count,
                 "Invalid composition audit history turn")
        _require(body.turn_index == index and body.event_id == action_id,
                 "Composition history identity mismatch")
        _require(body.scope == scope, "Composition history scope mismatch")
        _require(body.world_id == world.id, "Composition history world mismatch")
        _require(body.world_digest == world_digest(world),
                 "Composition history world digest mismatch")
        # cursor_before links this chunk to the prior retained chunk.
        _require(body.cursor_before == previous_cursor,
                 "Composition history cursor is not continuous")
        baseline = body.baseline_state
        from app.schemas import WorldState
        base_state, _ = migrate_world_state(world, WorldState.model_validate(baseline))
        _require(absolute_minute(base_state) == body.baseline_minute,
                 "Composition history baseline minute mismatch")
        recomputed = settle_reviewed_composition(
            world, package, base_state, body.rule_id,
            actor_key=body.actor_key, replay_scope=scope,
            attempt_id=body.action_id, activity_id=body.activity_id,
            budget_minutes=body.budget_minutes, review_receipt=receipt)
        _require(recomputed.accepted
                 and recomputed.status == body.status
                 and recomputed.outcome == body.outcome
                 and recomputed.elapsed_minutes == body.elapsed_minutes,
                 "Composition history settlement mismatch")
        _require(_receipt_nodes(recomputed.composed.receipts)
                 == _receipt_nodes(body.receipts),
                 "Composition history receipts mismatch")
        _require(tuple(recomputed.cursor_after) == body.cursor_after,
                 "Composition history cursor mismatch")
        previous_cursor = body.cursor_after


def _receipt_nodes(receipts):
    return tuple(r.body() for r in receipts)


def validate_saved_composition_audits(connection):
    """Backup/restore validator: every composition row must decode and replay."""
    for row in _session_rows(connection):
        sid, raw_world, raw_state, raw_metadata, count, raw_review, source, source_name = row
        if _rows(connection, sid).fetchone() is None:
            continue
        world = WorldDefinition.model_validate_json(raw_world)
        rules = _composition_rules(world)
        _require(bool(rules), "Composition evidence outside a composition world")
        receipt = _receipt(raw_world, raw_review, source, source_name)
        payload, _, _ = decode_runtime_snapshot(raw_state, raw_metadata)
        from app.schemas import WorldState
        state, _ = migrate_world_state(world, WorldState.model_validate(payload))
        validate_composition_history(connection, sid, world, receipt, state, int(count))


def _session_rows(connection, session_id=None):
    sql = ("SELECT s.id,w.world_json,s.world_state_json,s.runtime_metadata_json,"
           "s.turn_count,r.receipt_json,d.source_text,d.source_name FROM game_sessions s "
           "JOIN worlds w ON w.id=s.world_id LEFT JOIN world_reviews r ON r.world_id=w.id "
           "LEFT JOIN source_documents d ON d.session_id=s.id")
    if session_id is not None:
        return connection.execute(sql + " WHERE s.id=?", (session_id,))
    return connection.execute(
        sql + " WHERE EXISTS (SELECT 1 FROM session_turns t WHERE t.session_id=s.id AND "
        "(t.composition_audit_json IS NOT NULL OR t.composition_audit_action_id IS NOT NULL "
        "OR t.composition_audit_commitment IS NOT NULL))")


def read_composition_audit(session_id, turn_index):
    """Private local historical consumer. No HTTP or narrative exposure."""
    _require(type(turn_index) is int and turn_index >= 1,
             "Invalid historical composition turn")
    from app.database import get_connection
    from app.services.ure_composition_receipts import decode_composition_audit
    with get_connection() as connection:
        connection.execute("BEGIN")
        raw = connection.execute(
            "SELECT composition_audit_json,composition_audit_action_id,"
            "composition_audit_commitment FROM session_turns "
            "WHERE session_id=? AND turn_index=?", (session_id, turn_index)).fetchone()
        if raw is None or all(v is None for v in raw):
            return None
        body = decode_composition_audit(raw[0], expected_commitment=raw[2])
        _require(body.event_id == raw[1], "Composition audit action mismatch")
        return body
