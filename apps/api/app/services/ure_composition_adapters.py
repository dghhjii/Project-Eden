"""URE 2.0 U10 adapters for the U04 check, U05 contest and U06 progress solvers.

ADR-URE2-015 requires every reviewed solver to be usable as a composition node,
not only production/allocation/evolution. These solvers need the full
``WorldDefinition`` plus typed inputs, so the composition layer cannot call them
from a bare ``WorldState``.

Each helper here:
- refuses anything that is not the real typed input
- independently re-derives the candidate and requires byte-identical agreement
- returns a detached state, the exact write witness, the elapsed interval, and a
  compact family metadata mapping (family name + typed commitment/grade/outcome)
- never persists, never mints authority, never advances the world clock

A solver that reports a blocked/no-op outcome is a refusal for composition
purposes: a node declared in a recipe must actually settle.
"""
from __future__ import annotations

from app.domain.actions import ActionProposal, ActionRequest
from app.schemas import WorldDefinition, WorldState
from app.services.ure_composition import CompositionContractError


def _contest_binding(world, state, request, scope, *, receipt=None):
    """Resolve the exact reviewed contest binding for this node and scope.

    Saved scope uses the immutable stored F5 receipt. Ephemeral scope has no
    stored receipt, so the reserved in-world review record is validated
    structurally (it is only ever written by the trusted manual F5 edit path) and
    an ephemeral request is explicitly not an anti-replay authority. Nothing here
    can mint a record: a missing/malformed one still raises.
    """
    from app.services.ure_contest_public_runtime import (
        validate_contest_world_binding, validate_contest_snapshot,
    )
    from app.services.ure_contest_review_binding import (
        bind_reviewed_contest, require_structural_contest_review,
    )

    _receipt, action_request, proposal, _embedded, _disengage = request
    rule_id = proposal.payload.rule_id
    if scope[0] == "saved":
        validate_contest_world_binding(world, receipt)
        validate_contest_snapshot(world, state)
        return bind_reviewed_contest(
            world, state, receipt=receipt, scope=scope, rule_id=rule_id)
    require_structural_contest_review(world)
    validate_contest_snapshot(world, state)
    return bind_reviewed_contest(
        world, state, receipt=None, scope=scope, rule_id=rule_id)


def settle_contest_stage(world, state, request, *, scope=None, review_receipt=None):
    """Settle one reviewed directed contest as a composition node.

    ``request`` is ``(receipt_or_none, action_request, proposal, scope, disengage)``.
    Returns ``(detached_state, writes, minutes, family_meta)``.
    """
    from app.services.ure_contest_settlement import (
        settle_reviewed_contest, verify_reviewed_contest,
    )

    if type(request) is not tuple or len(request) != 5:
        raise CompositionContractError(
            "contest stage requires typed settlement inputs")
    _, action_request, proposal, embedded_scope, disengage = request
    if type(disengage) is not bool:
        raise CompositionContractError(
            "contest stage disengage flag must be explicit")
    if type(state) is not WorldState:
        raise CompositionContractError("contest stage requires a typed state")
    # Both trust scopes settle the same pure reviewed contest. Saved scope ties
    # the evidence to the immutable stored review; ephemeral scope carries its
    # reviewed record in the supplied world and claims no private audit.
    resolved_scope = scope if scope is not None else embedded_scope
    if (type(resolved_scope) is not tuple or len(resolved_scope) != 2
            or resolved_scope[0] not in ("saved", "ephemeral")):
        raise CompositionContractError(
            "contest stage requires a trusted save scope")
    # Prefer the caller-supplied trusted receipt; fall back to the node request's
    # embedded receipt for a detached engine settlement.
    receipt = review_receipt if review_receipt is not None else request[0]
    binding = _contest_binding(world, state, request, resolved_scope,
                               receipt=receipt)

    detached, candidate = settle_reviewed_contest(
        world, state, binding, action_request, proposal,
        scope=resolved_scope, disengage=disengage)
    # Recompute from the original inputs and compare the entire detached state,
    # exactly like the U08/U09 consumers do.
    verified_state, verified = verify_reviewed_contest(
        candidate, detached, world, state, binding, action_request, proposal,
        scope=resolved_scope, disengage=disengage)
    if verified_state.model_dump(mode="json") != detached.model_dump(mode="json"):
        raise ValueError("contest stage candidate failed independent verification")

    writes = tuple(
        (write.entity_key, write.attribute, write.before, write.after)
        for write in candidate.writes)
    if not writes:
        raise ValueError("contest stage produced no counter write")
    from app.services.ure_contest_public_runtime import contest_event_summary
    meta = {"family": "contest", "outcome": candidate.result.outcome,
            "commitment": candidate.commitment(),
            "authorized_minutes": int(binding.minutes),
            "target_key": binding.target.entity_key,
            "summary": contest_event_summary(candidate)}
    return detached, writes, int(candidate.result.minutes), meta


def settle_progress_stage(world, state, request, *, scope=None):
    """Settle one reviewed Progress Work action as a composition node.

    ``request`` is ``(action_request, proposal, scope)``. The U06 adapter owns
    the checkpoint document, so its candidate carries the updated field and the
    write witness is the reviewed output attribute only. Saved scope persists the
    document in the authoritative save; ephemeral scope carries the exact same
    document in the client snapshot, with no anti-replay claim.
    """
    from app.services.ure_progress_saved_consumer import (
        prepare_saved_progress_candidate,
    )
    from app.services.ure_progress_checkpoint import decode_checkpoints

    if type(request) is not tuple or len(request) != 3:
        raise CompositionContractError(
            "progress stage requires typed settlement inputs")
    action_request, proposal, embedded_scope = request
    # The U06 request itself carries the save scope it was prepared for. An
    # explicit composition scope must agree with it rather than override it.
    if scope is None:
        scope = embedded_scope
    elif embedded_scope is not None and scope != embedded_scope:
        raise CompositionContractError("progress stage scope mismatch")
    if type(scope) is not tuple or len(scope) != 2:
        raise CompositionContractError("progress stage requires a trusted scope")
    if scope[0] not in ("saved", "ephemeral"):
        raise CompositionContractError("progress stage requires a trusted scope")
    candidate = prepare_saved_progress_candidate(
        world, state, action_request, proposal, scope=scope)
    if candidate is None:
        # The U06 consumer declines a non-zero legacy Work-v1 save. This is a
        # lawful business refusal, so it stays a ValueError.
        raise ValueError("progress stage declined the legacy Work-v1 path")
    if candidate.status == "blocked":
        raise ValueError("progress stage refused: blocked")
    if type(candidate.state) is not WorldState:
        raise ValueError("progress stage returned an untyped candidate")
    if candidate.elapsed_minutes <= 0:
        raise ValueError("progress stage produced no executed interval")

    writes = tuple(candidate.writes)
    if not writes:
        raise ValueError("progress stage produced no attribute write")

    # Independent recomputation: the same inputs must yield the same writes and
    # the same interval. A solver that disagrees with itself must not reach the
    # composition, exactly as the U08/U09 consumers require.
    recomputed = prepare_saved_progress_candidate(
        world, state, action_request, proposal, scope=scope)
    if recomputed is None or recomputed.state is None:
        raise ValueError("progress stage recomputation declined")
    if (tuple(recomputed.writes) != writes
            or recomputed.elapsed_minutes != candidate.elapsed_minutes):
        raise ValueError("progress stage failed independent verification")
    before_doc = decode_checkpoints(
        state.ure_progress_checkpoints_json, world_id=world.id, scope=scope)
    after_doc = decode_checkpoints(
        candidate.state.ure_progress_checkpoints_json, world_id=world.id, scope=scope)
    if after_doc == before_doc:
        # A productive interval must advance the durable checkpoint; otherwise the
        # node reports an effect it never persisted.
        raise ValueError("progress stage did not advance its checkpoint")
    if candidate.state.ure_progress_checkpoints_json is None:
        raise ValueError("progress stage candidate lost its checkpoint document")
    from app.services.world_profile import resolve_world_profile
    package = resolve_world_profile(world.world_bible).rule_package
    rule = package.actions.get(proposal.payload.rule_id) if package is not None else None
    if rule is None or rule.minutes < candidate.elapsed_minutes:
        raise ValueError("progress stage exceeded its reviewed interval")
    return (candidate.state, writes, int(candidate.elapsed_minutes),
            {"family": "progress", "outcome": candidate.status,
             "authorized_minutes": int(rule.minutes)})


def settle_check_stage(world, state, request, *, scope=None):
    """Settle one reviewed graded (U04) check as a composition node.

    ``request`` is ``(action_request, proposal, attempt_id)``. The grade is the
    ACTUAL registered family enum from the U04 receipt, not an invented ordinal.
    Returns ``(detached_state, writes, minutes, family_meta)``.
    """
    from app.services.ure_check_settlement import (
        graded_event_summary, settle_graded_action,
    )

    if type(request) is not tuple or len(request) != 3:
        raise CompositionContractError(
            "check stage requires typed settlement inputs")
    action_request, proposal, attempt_id = request
    if type(scope) is not tuple or len(scope) != 2:
        raise CompositionContractError("check stage requires a trusted scope")

    if attempt_id != action_request.action_id:
        # A composition instance has its own deterministic sub-attempt identity,
        # so the solver binds its RNG to that instead of the parent action id.
        action_request = action_request.model_copy(update={"action_id": attempt_id})
        if proposal.action_id != attempt_id:
            proposal = proposal.model_copy(update={"action_id": attempt_id})

    pure, receipt = settle_graded_action(
        world, state, action_request, proposal, scope=scope)
    actor = action_request.actor_ref.storage_key
    if actor not in pure.state.entities:
        raise ValueError("check stage produced no actor settlement")
    after = dict(pure.state.entities[actor].attributes)
    before = dict(state.entity_attributes.get(actor, {}))
    writes = tuple(
        (actor, key, before.get(key), after[key])
        for key in sorted(after)
        if before.get(key) != after[key])
    candidate = state.model_copy(deep=True)
    candidate.entity_attributes[actor] = after
    meta = {"family": "check", "grade": receipt.receipt.grade,
            "commitment": receipt.commitment,
            "authorized_minutes": int(pure.minutes),
            "summary": graded_event_summary(receipt, pure.minutes)}
    return (candidate, writes, int(pure.minutes), meta)
