"""Private U10 composition audit storage inside the authoritative turn transaction.

A composed recipe settles at most once per accepted turn. Its evidence is ONE
bounded canonical bundle (see ``ure_composition_receipts``) carrying the single
full authoritative pre-turn baseline snapshot, the immutable world/review identity,
the replay inputs (rule/actor/activity/budget/cursors), the accepted node receipts,
the branch/skipped decisions, and -- for a current-format bundle -- the
repository-bound pre/post accepted-state commitments of the exact stored states.

This repository never trusts the coordinator. At append time it:
1. reads the *actual stored* pre-turn snapshot (never a caller-supplied JSON),
2. normalizes it through the supported runtime projection/migration,
3. re-runs the whole reviewed recipe chunk from that baseline,
4. recomputes the bundle from its own result and compares every field,
5. verifies the protected mechanical effects, cursor, clock interval and the
   reserved per-instance accepted events against the exact final accepted state,
6. binds the exact final-state commitment and returns the bundle to be stored in
   the same transaction.

If anything disagrees it raises, the transaction rolls back, and no turn/state/
event is written. F2 receipts are claims only; they are never read here.
"""
from __future__ import annotations

from app.compat.legacy_runtime import decode_runtime_snapshot
from app.domain.source_provenance import validate_world_source_spans
from app.domain.world_review import (
    WorldReviewReceipt, digest_text, validate_review_snapshot, world_digest,
)
from app.schemas import WorldDefinition, WorldState
from app.services.rule_engine import ReviewedCompositionActionRule
from app.services.state_engine import migrate_world_state
from app.services.ure_composition_receipts import (
    COMPOSITION_AUDITED_OPERATIONS, composition_parent_event_id,
    composition_child_event_id, decode_composition_audit, split_composition_event,
)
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


def _has_composition_columns(connection):
    """Whether this database was migrated far enough to own the U10 columns.

    A genuine untouched v8 backup has contest/graded columns but no composition
    columns, and must still be validated under its original contract. Querying a
    column the version never had would turn a valid legacy backup into a false
    integrity failure.
    """
    version = connection.execute("PRAGMA user_version").fetchone()[0]
    return int(version) >= 9


def _rows(connection, sid):
    if not _has_composition_columns(connection):
        return connection.execute(
            "SELECT turn_index, NULL, NULL, NULL FROM session_turns WHERE 0")
    return connection.execute(
        "SELECT turn_index,composition_audit_json,composition_audit_action_id,"
        "composition_audit_commitment FROM session_turns WHERE session_id=? AND "
        "(composition_audit_json IS NOT NULL OR composition_audit_action_id IS NOT NULL "
        "OR composition_audit_commitment IS NOT NULL) ORDER BY turn_index", (sid,))


def _decode_bundle_uncached(payload, commitment):
    """Decode one stored bundle with no memoization (used by the context)."""
    return decode_composition_audit(payload, expected_commitment=commitment)


def decoded_rows(connection, sid, world, receipt, context=None):
    """Every retained composition row, decoded through the local context.

    ``context`` is the explicit transaction-local validation context. When it is
    absent a fresh throwaway context is used, so the call is always correct; the
    caller that reads the same rows twice passes its own context to avoid repeat
    work within that one transaction.
    """
    from app.services.validation_context import new_context
    context = context if context is not None else new_context()
    result = []
    for turn_index, payload, action_id, commitment in _rows(connection, sid).fetchall():
        result.append((turn_index, payload, action_id, commitment,
                       context.decode_bundle(
                           payload, commitment,
                           world_digest=world_digest(world),
                           review_digest=digest_text(receipt.model_dump_json()) if receipt is not None else "0" * 64)))
    return result


def _all_rows(connection, sid):
    """Every turn row: its accepted-state commitment and composition evidence."""
    if not _has_composition_columns(connection):
        return connection.execute(
            "SELECT turn_index, NULL, NULL, NULL, NULL FROM session_turns WHERE 0")
    if accepted_state_column(connection):
        return connection.execute(
            "SELECT turn_index,composition_audit_json,composition_audit_action_id,"
            "composition_audit_commitment,accepted_state_commitment FROM session_turns "
            "WHERE session_id=? ORDER BY turn_index", (sid,)).fetchall()
    return connection.execute(
        "SELECT turn_index,composition_audit_json,composition_audit_action_id,"
        "composition_audit_commitment,NULL FROM session_turns "
        "WHERE session_id=? ORDER BY turn_index", (sid,)).fetchall()


def accepted_state_column(connection):
    """Whether schema 10's per-turn commitment column exists on this database."""
    version = int(connection.execute("PRAGMA user_version").fetchone()[0])
    return version >= 10


def _composition_rules(world):
    package = resolve_world_profile(world.world_bible).rule_package
    if package is None:
        return {}
    return {key: rule for key, rule in package.actions.items()
            if isinstance(rule, ReviewedCompositionActionRule)}


def _bundle_from_recomputation(world, receipt, recomputed, baseline, index,
                               capture, scope, rule, baseline_commitment,
                               post_commitment):
    """Build the canonical bundle body from a fresh trusted recomputation."""
    from app.services.ure_composition_receipts import CompositionAuditBundle
    from app.services.ure_composition_review import composition_review_digest
    dynamic = capture.dynamic_recipe
    return CompositionAuditBundle(
        world_id=world.id,
        world_digest=world_digest(world),
        review_revision_id=digest_text(receipt.confirmed_revision_id) if receipt else "0" * 64,
        review_source_digest=receipt.history[-1].source_sha256 if receipt else "0" * 64,
        review_receipt_digest=digest_text(receipt.model_dump_json()) if receipt else "0" * 64,
        recipe_id=rule.reviewed_composition.recipe_id,
        spec_version=rule.reviewed_composition.version,
        configuration_digest=dynamic.structure_digest if dynamic else composition_review_digest(world, capture.rule_id),
        dependency_digest=dynamic.dependency_digest if dynamic else composition_review_digest(world, capture.rule_id),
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
        baseline_state_commitment=baseline_commitment,
        post_state_commitment=post_commitment,
        dynamic_proposal=dynamic.payload if dynamic else None,
        npc_plan_id=dynamic.npc_plan_id if dynamic else None,
        integrated_npc_turn=bool(dynamic and dynamic.npc_plan_id),
    )


def _expected_child_events(world, rule_id, index, actor_key, receipts):
    parent = composition_parent_event_id(world.id, rule_id, index, actor_key)
    expected = {}
    for receipt in receipts:
        if receipt.operation not in COMPOSITION_AUDITED_OPERATIONS:
            continue
        child = composition_child_event_id(parent, receipt.node_id, receipt.instance)
        expected[child] = receipt
    return parent, expected


def _verify_child_events(state, world, rule_id, index, actor_key, receipts):
    """Exactly one correctly bound event per audited instance, and no strays."""
    from app.services.ure_composition_receipts import (
        COMPOSITION_AUDITED_OPERATIONS as AUDITED,
    )
    parent, expected = _expected_child_events(
        world, rule_id, index, actor_key, receipts)
    actual_children = {}
    for event in state.events:
        split = split_composition_event(event.id)
        if split is None:
            continue
        parent_id, child = split
        if parent_id != parent:
            continue
        if event.turn_index != index:
            raise ValueError("Composition child event turn mismatch")
        if child is None:
            continue
        actual_children[event.id] = event
    _require(set(actual_children) == set(expected),
             "Composition child event set does not match accepted audited instances")
    for child_id, receipt in expected.items():
        event = actual_children[child_id]
        expected_participants = set(event.participant_character_ids)
        expected_targets = _receipt_targets(receipt)
        if (event.source_action_id != child_id
                or event.event_type != "rule_action"
                or event.caused_by_event_ids != [parent]
                or event.actor_ref is None
                or event.target_refs != expected_targets
                or set(event.known_by_character_ids) != expected_participants
                or event.summary != (receipt.summary or "")):
            raise ValueError("Composition child event does not match its accepted receipt")
        if receipt.target_key is not None:
            target_key = receipt.target_key.split(":", 1)
            if target_key[0] == "character" and target_key[1] not in expected_participants:
                raise ValueError("Composition child audience omits its reviewed target")
        if receipt.start_minute is not None:
            expected_day = receipt.start_minute // 1440 + 1
            expected_minute = receipt.start_minute % 1440
            if (event.day_index, event.minute_of_day) != (expected_day, expected_minute):
                raise ValueError("Composition child event time mismatch")
    for event in state.events:
        split = split_composition_event(event.id)
        if split is None or split[1] is not None or split[0] != parent:
            continue
        if event.turn_index != index or event.source_action_id != parent:
            raise ValueError("Composition parent event identity mismatch")
    return parent


def _receipt_targets(receipt):
    if receipt.target_key is None:
        return []
    from app.domain.entities import EntityRef
    kind, identifier = receipt.target_key.split(":", 1)
    return [EntityRef(kind=kind, id=identifier)]


def _verify_committed_cursor(projected, recomputed, activity_id, *,
                             world, package, rule_id, actor_key, scope,
                             legacy_history=False, dynamic_recipe=None):
    """Rebuild the whole scheduling document, not merely its cursor strings.

    The prior state belongs to the trusted repository baseline. F3's pure
    cursor writer deterministically reconstructs the entry and the bounded
    pruning of completed entries. Compare every surviving activity, including
    the cumulative minute total, windows, branch choices, scope and review
    binding. A legacy v1 history lacked interval windows; only historical
    replay of such a document may omit that newly encoded field.
    """
    from dataclasses import replace
    import json
    from app.services.state_transition import _commit_composition_cursor
    from app.services.ure_composition_checkpoint import (
        decode_activities, LEGACY_CHECKPOINT_VERSION,
    )
    actual = decode_activities(projected)
    expected_state = recomputed.baseline_state.model_copy(deep=False)
    _commit_composition_cursor(expected_state, world, recomputed, activity_id,
                               rule_id, actor_key, scope, package, dynamic_recipe=dynamic_recipe)
    expected = decode_activities(expected_state)
    raw = projected.ure_composition_checkpoints_json
    if (legacy_history and raw is not None
            and json.loads(raw)["version"] == LEGACY_CHECKPOINT_VERSION):
        expected = {key: replace(entry, windows=())
                    for key, entry in expected.items()}
    _require(actual == expected,
             "Composition committed activity document does not match the accepted chunk")


def _verify_npc_projection(world, baseline, binding, recomputed, event_id, actual, *, integrated=True):
    from app.services.state_transition import project_npc_recipe_execution
    from app.services.ure_dynamic_recipe import RUNTIME_FIELDS
    expected, _ = project_npc_recipe_execution(world, baseline, binding, recomputed, event_id, integrated=integrated)
    expected, _ = migrate_world_state(world, expected.model_dump(mode="json"))
    for field in type(expected).model_fields:
        if field not in RUNTIME_FIELDS:
            _require(getattr(expected, field) == getattr(actual, field),
                     "NPC recipe accepted projection differs from independent F3 replay")
    return expected


def prepare_committed_composition_audit(connection, sid, index, existing, projected,
                                        captures, post_state_commitment=None, *, structured_action=None, player_action=None):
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
        AUTHORITATIVE_FIELDS, absolute_minute, settle_reviewed_composition,
    )

    capture = captures[0]
    _require(type(capture) is CompositionAuditCapture, "Invalid composition capture")
    _require(post_state_commitment is not None,
             "Composition turn requires a repository-bound post-state commitment")
    world = WorldDefinition.model_validate_json(existing["world_json"])
    dynamic = capture.dynamic_recipe
    if dynamic is None:
        rule = _composition_rules(world).get(capture.rule_id)
        _require(rule is not None and rule.reviewed_composition.version == 2,
                 "Composition capture names an unknown or non-v2 rule")
    else:
        if dynamic.npc_plan_id is not None:
            from app.services.ure_npc_recipe import WAIT_ACTIONS
            _require(structured_action is None and isinstance(player_action, str)
                     and player_action.strip().casefold() in WAIT_ACTIONS
                     and capture.request.requested_by == "npc",
                     "NPC recipe requires a local waiting interval")
        else:
            _require(structured_action is not None and structured_action.action_id == capture.rule_id
                     and structured_action.revision == index - 1
                     and capture.request.requested_by == "player",
                     "Dynamic recipe requires an explicit structured selection")
        rule = dynamic.rule
    receipt = (_receipt(existing["world_json"], existing["world_review_json"],
                       existing["review_source_text"], existing["review_source_name"])
               if dynamic is None or existing["world_review_json"] is not None else None)

    old_payload, metadata, _ = decode_runtime_snapshot(
        existing["world_state_json"], existing["runtime_metadata_json"])
    _require(metadata is not None, "Composition requires a typed runtime ledger")
    baseline, _ = migrate_world_state(world, old_payload)
    _require(baseline.turn_index == index - 1, "Invalid original composition save")
    _require(absolute_minute(baseline) == capture.baseline_minute,
             "Composition baseline minute does not match the stored pre-turn state")
    _require(capture.event_id == capture.request.action_id,
             "Invalid composition occurrence identity")
    actor_key = capture.request.actor_ref.storage_key
    expected_parent = composition_parent_event_id(
        world.id, capture.rule_id, index, actor_key)
    _require(capture.event_id == expected_parent,
             "Composition parent event is not the reserved backend namespace")
    _require(capture.event_id in {e.id for e in projected.events},
             "Composition parent event missing from committed state")

    package = resolve_world_profile(world.world_bible).rule_package
    scope = ("saved", sid)
    verified_npc_state = None
    if dynamic is not None:
        from app.services.ure_dynamic_recipe import bind_dynamic_recipe, settle_dynamic_recipe
        rebound = bind_dynamic_recipe(world, baseline, dynamic.payload, scope=scope, actor_key=actor_key,
                                      npc_plan_id=dynamic.npc_plan_id)
        _require(rebound == dynamic and capture.rule_id == rebound.rule_id
                 and capture.budget_minutes == 720 and not capture.cursor_before,
                 "Dynamic recipe binding differs from original save")
        recomputed = settle_dynamic_recipe(world, baseline, rebound,
            attempt_id=capture.event_id, composition_event_id=expected_parent)
        _require(recomputed.activity_id == capture.activity_id, "Dynamic activity identity mismatch")
        if dynamic.npc_plan_id is not None:
            verified_npc_state = _verify_npc_projection(world, baseline, rebound, recomputed, expected_parent, projected)
    else:
        recomputed = settle_reviewed_composition(
            world, package, baseline, capture.rule_id,
            actor_key=actor_key, replay_scope=scope,
            attempt_id=capture.event_id, activity_id=capture.activity_id,
            budget_minutes=capture.budget_minutes, review_receipt=receipt,
            composition_event_id=expected_parent)
    _require(recomputed.accepted, "Composition did not settle an accepted chunk")
    _require(recomputed.status == capture.status, "Composition status mismatch")
    _require(recomputed.outcome == capture.outcome, "Composition outcome mismatch")
    _require(recomputed.elapsed_minutes == capture.minutes,
             "Composition elapsed interval mismatch")
    # Compare the composition-authoritative surfaces only. The runtime-ledger
    # projection (budget/model-usage bookkeeping) is rewritten on each load from
    # the stored ledger and is never a composition effect, so comparing it would
    # reject a lawful turn whenever an unrelated ledger projection differs.
    from app.services.ure_composition_trusted import AUTHORITATIVE_FIELDS
    for field in (*AUTHORITATIVE_FIELDS, "schema_version", "turn_index",
                  "day_index", "minute_of_day"):
        _require(getattr(recomputed.candidate_state, field)
                 == getattr(capture.candidate_state, field),
                 "Composition candidate does not match independent recomputation")

    # 1. Protected mechanical effects, cursor and clock of the exact stored state.
    #    The composition cursor document is scheduling state written by F3 *after*
    #    the settlement, so it is verified structurally rather than by equality
    #    with the detached candidate.
    # A completed NPC interval also owns the independently replayed OAE/NPL3
    # settlement. Compare that verified complete projection, not only the
    # isolated recipe output. All other compositions retain the original gate.
    accepted_effect_state = verified_npc_state if verified_npc_state is not None else recomputed.candidate_state
    for field in ("entity_attributes", "ure_progress_checkpoints_json",
                  "ure_evolution_checkpoints_json"):
        _require(getattr(accepted_effect_state, field)
                 == getattr(projected, field),
                 "Composition accepted state does not match the recomputed effect")
    _verify_committed_cursor(
        projected, recomputed, capture.activity_id, world=world, package=package,
        rule_id=capture.rule_id, actor_key=actor_key, scope=scope, dynamic_recipe=dynamic)
    _require(absolute_minute(projected) - absolute_minute(baseline)
             == recomputed.elapsed_minutes,
             "Composition accepted clock interval mismatch")
    # 2. Reserved parent/child event ownership of every accepted audited instance.
    _verify_child_events(projected, world, capture.rule_id, index, actor_key,
                         recomputed.composed.receipts)

    # 3. Bind the exact final accepted-state commitment (caller computes it from the
    #    value it is about to write; here we only re-verify it is the same state).
    baseline_commitment = _baseline_commitment(connection, sid, index, baseline)
    bundle = _bundle_from_recomputation(
        world, receipt, recomputed, baseline, index, capture, scope, rule,
        baseline_commitment, post_state_commitment)
    payload, commitment = encode_composition_audit(bundle)
    _require(len(payload.encode("utf-8")) <= MAX_AUDIT_BYTES,
             "Composition audit exceeds its byte envelope")
    return payload, capture.event_id, commitment


def _baseline_commitment(connection, sid, index, baseline):
    """Commitment of the actual pre-turn state, cross-checked with the prior row.

    A first turn has no prior row, so its baseline commitment is computed from the
    exact pre-turn snapshot (honest evidence, not an invented history). A later
    turn additionally requires the previous retained accepted-state commitment to
    be the same value, which is what makes the chain continuous. A migrated legacy
    tail has no invented historical digest; the comparison is only made when the
    prior row carries one.
    """
    from app.services.turn_state_commitment import build_state_commitment
    raw_world = connection.execute(
        "SELECT w.world_json FROM game_sessions s JOIN worlds w ON w.id=s.world_id "
        "WHERE s.id=?", (sid,)).fetchone()[0]
    world = WorldDefinition.model_validate_json(raw_world)
    expected = build_state_commitment(world.id, sid, index - 1, baseline)
    if index <= 1 or not accepted_state_column(connection):
        return expected
    row = connection.execute(
        "SELECT accepted_state_commitment FROM session_turns "
        "WHERE session_id=? AND turn_index=?", (sid, index - 1)).fetchone()
    if row is not None and row[0] is not None:
        from app.repositories.npl3_checkpoints import effective_commitment
        prior = effective_commitment(connection, world, sid, index - 1, row[0])
        _require(expected == prior,
                 "Composition baseline does not match the previous accepted-state commitment")
        return prior
    return expected


def composition_counter_writes(connection, sid, world, receipt, context=None):
    """Verified reserved-counter writes owned by each composition turn.

    Returns ``[(turn_index, [(entity_key, attribute, before, after), ...],
    [accepted_event_ids]), ...]``. Each bundle is decoded through the bounded
    immutable proof cache and its contest node receipts are the authority for the
    counter deltas;
    the caller folds these into the merged contest continuity walk.
    ``accepted_event_ids`` contains the parent plus every accepted audited child
    event so a composition turn is never mistaken for missing standalone evidence.
    """
    from app.services.rule_engine import directed_contest_keys
    package_keys = directed_contest_keys(
        resolve_world_profile(world.world_bible).rule_package)
    result = []
    for turn_index, _payload, _action_id, _commitment, body in decoded_rows(
            connection, sid, world, receipt, context):
        writes = []
        for receipt in body.receipts:
            if receipt.operation != "contest":
                continue
            for entity_key, attribute, before, after in receipt.writes:
                if attribute in package_keys:
                    writes.append((entity_key, attribute, before, after))
        event_ids = [body.event_id]
        event_ids.extend(receipt.event_id for receipt in body.receipts
                         if receipt.event_id is not None)
        result.append((turn_index, writes, event_ids))
    return result


def validate_composition_history(connection, sid, world, receipt, state, count,
                                 *, full=True, context=None):
    """Validate retained private composition rows against the stored world.

    ``state`` is the exact final accepted snapshot. ``full=True`` is the recovery
    path (backup/restore): every retained row is fully replayed. ``full=False`` is
    the live load path, where full replay of *all* history on every request would
    make the cost grow with the save length; it still proves the supported
    commit/recovery boundary:

    - every row's identity/scope/commitment and its per-turn post-state
      commitment are checked, and the pre/post commitments must chain;
    - the latest retained commitment must match the exact final stored snapshot;
    - the last composition turn is fully replayed and, when it is also the last
      turn, its authorized fields/cursor/clock must match the stored state.

    This proves supported commit/recovery consistency. It is NOT cryptographic
    protection against an administrator rewriting every row and re-signing the
    unkeyed hashes.
    """
    from app.services.turn_state_commitment import (
        StateCommitmentError, verify_state_commitment,
    )
    from app.services.ure_composition_trusted import (
        absolute_minute, settle_reviewed_composition,
    )
    from app.repositories.npl3_checkpoints import effective_commitment
    # Clearance detection: a genuine reserved parent/child event must always be
    # owned by a composition row. This catches evidence columns cleared while the
    # trusted events remain, and a stray composition event with no row at all.
    from app.services.validation_context import new_context
    context = context if context is not None else new_context()
    rows = decoded_rows(connection, sid, world, receipt, context)
    rows_present = {row[0] for row in rows}
    for event in state.events:
        split = split_composition_event(event.id)
        if split is None:
            continue
        _require(event.turn_index in rows_present,
                 "Reserved composition event has no composition evidence row")
    # The final stored snapshot must match the latest retained per-turn commitment
    # (ordinary or composed), whenever a supported commitment exists.
    if accepted_state_column(connection):
        latest = connection.execute(
            "SELECT accepted_state_commitment FROM session_turns "
            "WHERE session_id=? AND turn_index=?", (sid, max(1, count))).fetchone()
        if latest is not None and latest[0] is not None:
            try:
                verify_state_commitment(effective_commitment(connection, world, sid, max(1, count), latest[0]),
                                        world.id, sid, max(1, count), state)
            except StateCommitmentError:
                raise ValueError(
                    "Final stored state does not match the latest accepted-state commitment") from None
    if not rows:
        return
    package = context.world_profile(world).rule_package
    _require(package is not None, "Invalid reviewed composition package")
    scope = ("saved", sid)
    cursors = {}
    completed = set()
    last_composition_index = rows[-1][0]
    last_row = rows[-1]
    commitments = {}
    if accepted_state_column(connection):
        commitments = {int(index): value for index, value in connection.execute(
            "SELECT turn_index,accepted_state_commitment FROM session_turns "
            "WHERE session_id=?", (sid,))}
    for index, payload, action_id, commitment, body in rows:
        _require(type(index) is int and 1 <= index <= count,
                 "Invalid composition audit history turn")
        _require(body.turn_index == index and body.event_id == action_id,
                 "Composition history identity mismatch")
        _require(body.scope == scope, "Composition history scope mismatch")
        _require(body.world_id == world.id, "Composition history world mismatch")
        _require(body.world_digest == world_digest(world),
                 "Composition history world digest mismatch")
        if body.dynamic_proposal is None:
            _require(receipt is not None and body.rule_id in _composition_rules(world),
                     "Static composition lacks its reviewed world rule")
        else:
            _require(body.review_receipt_digest == (digest_text(receipt.model_dump_json()) if receipt else "0" * 64)
                     and body.event_id == composition_parent_event_id(world.id, body.rule_id, index, body.actor_key)
                     and body.budget_minutes == 720, "Dynamic recipe history identity mismatch")
        _require(body.activity_id not in completed,
                 "Composition history resumes a completed activity")
        _require(body.cursor_before == cursors.get(body.activity_id, ()),
                 "Composition history cursor is not continuous")
        if body.post_state_commitment is not None:
            _require(index in commitments
                     and commitments[index] == body.post_state_commitment,
                     "Composition post-state commitment is not the stored row")
            if index > 1:
                prior = effective_commitment(connection, world, sid, index - 1,
                                             commitments.get(index - 1))
                if prior is not None:
                    _require(body.baseline_state_commitment == prior,
                             "Composition baseline commitment is not continuous")
        else:
            # A legacy envelope honestly lacks the new evidence; it is validated
            # under its ORIGINAL format and cannot be presented as new-chain proof.
            _require(body.baseline_state_commitment is None,
                     "Legacy composition bundle claims a state commitment")
        # Fully replay the last retained row always; older rows only on the full
        # recovery path. The commitments above already chain the skipped tails.
        replay_now = full or index == last_composition_index
        if replay_now:
            baseline = body.baseline_state
            base_state, _ = migrate_world_state(world, WorldState.model_validate(baseline))
            _require(absolute_minute(base_state) == body.baseline_minute,
                     "Composition history baseline minute mismatch")
            dynamic = None
            if body.dynamic_proposal is not None:
                from app.services.ure_dynamic_recipe import bind_dynamic_recipe, settle_dynamic_recipe
                dynamic = bind_dynamic_recipe(world, base_state, body.dynamic_proposal,
                                              scope=scope, actor_key=body.actor_key, npc_plan_id=body.npc_plan_id)
                _require(dynamic.rule_id == body.rule_id
                         and dynamic.structure_digest == body.configuration_digest
                         and dynamic.dependency_digest == body.dependency_digest
                         and dynamic.rule.reviewed_composition.recipe_id == body.recipe_id,
                         "Dynamic recipe history binding mismatch")
                verify_state_commitment(body.baseline_state_commitment, world.id, sid, index - 1, base_state)
                recomputed = settle_dynamic_recipe(world, base_state, dynamic,
                    attempt_id=body.action_id, composition_event_id=body.event_id)
                _require(recomputed.activity_id == body.activity_id, "Dynamic activity history mismatch")
            else:
                recomputed = settle_reviewed_composition(
                    world, package, base_state, body.rule_id,
                    actor_key=body.actor_key, replay_scope=scope,
                    attempt_id=body.action_id, activity_id=body.activity_id,
                    budget_minutes=body.budget_minutes, review_receipt=receipt,
                    composition_event_id=body.event_id)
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
            if index == last_composition_index and index == count:
                accepted_effect_state = recomputed.candidate_state
                if dynamic is not None and dynamic.npc_plan_id is not None:
                    accepted_effect_state = _verify_npc_projection(world, base_state, dynamic, recomputed,
                        body.event_id, state, integrated=body.integrated_npc_turn)
                # The last composition turn is also the last turn: its replay must
                # match the actually stored authoritative fields, cursor and clock.
                for field in ("entity_attributes", "ure_progress_checkpoints_json",
                              "ure_evolution_checkpoints_json"):
                    _require(getattr(accepted_effect_state, field)
                             == getattr(state, field),
                             "Composition final replay does not match the stored state")
                _verify_committed_cursor(
                    state, recomputed, body.activity_id, world=world, package=package,
                    rule_id=body.rule_id, actor_key=body.actor_key, scope=scope,
                    legacy_history=True, dynamic_recipe=dynamic)
                _require(absolute_minute(state) - absolute_minute(base_state)
                         == body.elapsed_minutes,
                         "Composition final clock interval mismatch")
        cursors[body.activity_id] = body.cursor_after
        if body.status == "completed":
            completed.add(body.activity_id)

    # The final stored snapshot must match the latest retained per-turn commitment
    # (ordinary or composed), whenever a supported commitment exists.
    latest = connection.execute(
        "SELECT accepted_state_commitment FROM session_turns "
        "WHERE session_id=? AND turn_index=?", (sid, max(1, count))).fetchone()
    if latest is not None and latest[0] is not None:
        try:
            verify_state_commitment(effective_commitment(connection, world, sid, max(1, count), latest[0]),
                                        world.id, sid, max(1, count), state)
        except StateCommitmentError:
            raise ValueError(
                "Final stored state does not match the latest accepted-state commitment") from None


def _receipt_nodes(receipts):
    return tuple(r.body() for r in receipts)


def validate_saved_composition_audits(connection):
    """Backup/restore validator: every composition row must decode and replay."""
    for row in _session_rows(connection):
        sid, raw_world, raw_state, raw_metadata, count, raw_review, source, source_name = row
        world = WorldDefinition.model_validate_json(raw_world)
        has_rows = _rows(connection, sid).fetchone() is not None
        state_payload, _, _ = decode_runtime_snapshot(raw_state, raw_metadata)
        state = WorldState.model_validate(state_payload)
        if not has_rows:
            # Clearance: a genuine reserved composition event with no row at all is
            # a stray/forged composition occurrence, not a legitimate ordinary row.
            for event in state.events:
                _require(split_composition_event(event.id) is None,
                         "Reserved composition event lacks its evidence row")
            continue
        receipt = _receipt(raw_world, raw_review, source, source_name) if raw_review is not None else None
        state, _ = migrate_world_state(world, WorldState.model_validate(state_payload))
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
    from app.services.validation_context import new_context
    from app.services.ure_composition_receipts import decode_composition_audit
    with get_connection() as connection:
        connection.execute("BEGIN")
        raw = connection.execute(
            "SELECT composition_audit_json,composition_audit_action_id,"
            "composition_audit_commitment FROM session_turns "
            "WHERE session_id=? AND turn_index=?", (session_id, turn_index)).fetchone()
        if raw is None or all(v is None for v in raw):
            return None
        # Validate the association with the immutable stored world/review before
        # returning the historical proof; a changed world or review fails closed.
        world_row = connection.execute(
            "SELECT w.world_json,r.receipt_json FROM game_sessions s "
            "JOIN worlds w ON w.id=s.world_id "
            "LEFT JOIN world_reviews r ON r.world_id=w.id WHERE s.id=?",
            (session_id,)).fetchone()
        _require(world_row is not None, "Invalid historical composition session")
        world = WorldDefinition.model_validate_json(world_row[0])
        receipt_json = world_row[1] or "{}"
        body = new_context().decode_bundle(
            raw[0], raw[2], world_digest=world_digest(world),
            review_digest=digest_text(receipt_json))
        _require(body.event_id == raw[1], "Composition audit action mismatch")
        _require(body.world_id == world.id
                 and body.world_digest == world_digest(world),
                 "Composition audit world association mismatch")
        _require(body.scope == ("saved", session_id),
                 "Composition audit scope mismatch")
        return body
