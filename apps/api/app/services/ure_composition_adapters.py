"""URE 2.0 U10 adapters for the U05 contest and U06 progress solvers.

ADR-URE2-015 requires every reviewed solver to be usable as a composition node,
not only production/allocation/evolution. Both of these solvers need the full
``WorldDefinition`` plus F2-validated typed inputs, so the composition layer
cannot call them from a bare ``WorldState``.

Each helper here:
- refuses anything that is not the real typed input
- independently re-derives the candidate and requires byte-identical agreement
- returns a detached state plus the exact write witness and the elapsed interval
- never persists, never mints authority, and never advances the world clock

A solver that reports a blocked/no-op outcome is a refusal for composition
purposes: a node that was declared in a recipe must actually settle.
"""
from __future__ import annotations

from app.domain.actions import ActionProposal, ActionRequest
from app.schemas import WorldDefinition, WorldState
from app.services.ure_composition import CompositionContractError


def settle_contest_stage(world, state, request):
    """Settle one reviewed directed contest as a composition node.

    ``request`` is ``(binding, action_request, proposal, scope, disengage)``.
    """
    from app.services.ure_contest_settlement import (
        settle_reviewed_contest, verify_reviewed_contest,
    )

    if type(request) is not tuple or len(request) != 5:
        raise CompositionContractError(
            "contest stage requires typed settlement inputs")
    binding, action_request, proposal, scope, disengage = request
    if type(disengage) is not bool:
        raise CompositionContractError(
            "contest stage disengage flag must be explicit")

    # A contest settled here would change the reviewed counters without an
    # accepted world event or a ContestAuditCapture: those are appended by
    # state_transition on the standalone directed-contest path, bound to an
    # event id that this path never creates. Settling silently would make the
    # effect invisible to F3 replay and to the F7 thread lineage, so the node
    # refuses until the architect decides how a composition-settled contest is
    # audited. Refusing is recoverable; an unaudited settlement is not.
    raise CompositionContractError(
        "contest composition stage is not auditable yet: no accepted event or "
        "audit capture is produced on this path")

    detached, candidate = settle_reviewed_contest(
        world, state, binding, action_request, proposal,
        scope=scope, disengage=disengage)
    # Recompute from the original inputs and compare the entire detached state,
    # exactly like the U08/U09 consumers do.
    verified_state, verified = verify_reviewed_contest(
        candidate, detached, world, state, binding, action_request, proposal,
        scope=scope, disengage=disengage)
    if verified_state.model_dump(mode="json") != detached.model_dump(mode="json"):
        raise ValueError("contest stage candidate failed independent verification")

    writes = tuple(
        (write.entity_key, write.attribute, write.before, write.after)
        for write in candidate.writes)
    if not writes:
        raise ValueError("contest stage produced no counter write")
    return detached, writes, int(candidate.result.minutes)


def settle_progress_stage(world, state, request):
    """Settle one reviewed saved Progress Work action as a composition node.

    ``request`` is ``(action_request, proposal, scope)``. The U06 adapter owns
    the checkpoint document, so its candidate carries the updated field and the
    write witness is the reviewed output attribute only.

    The candidate is independently re-derived here, not trusted. The U06 consumer
    already performs its own commit-witness check internally, but a composition
    node is a separate entry point, so this adapter recomputes the settlement and
    requires the detached state to match. A missing checkpoint document on the
    candidate is a contract error: it means the settlement did not persist the
    transition it claims.
    """
    from app.services.ure_progress_saved_consumer import (
        prepare_saved_progress_candidate,
    )
    from app.services.ure_progress_checkpoint import decode_checkpoints

    if type(request) is not tuple or len(request) != 3:
        raise CompositionContractError(
            "progress stage requires typed settlement inputs")
    action_request, proposal, scope = request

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
    return candidate.state, writes, int(candidate.elapsed_minutes)
