"""Detached F3 preparation only; caller owns authority, CAS and persistence."""
from dataclasses import dataclass

from app.services.ure_progress import ProgressCheckpoint
from app.services.ure_progress_checkpoint import (
    MAX_RECORDS, encode_checkpoints, validate_checkpoints,
)
from app.services.ure_progress_runtime import (
    RuntimeProgressCandidate, begin_progress_runtime, prepare_progress_runtime,
    verify_progress_runtime,
)


@dataclass(frozen=True)
class DetachedProgressCommit:
    expected_revision: int
    snapshot_digest: str
    candidate_commitment: str
    checkpoints_before: tuple[ProgressCheckpoint, ...]
    checkpoints_after: tuple[ProgressCheckpoint, ...]
    writes: tuple[tuple[str, str, int, int], ...]
    elapsed_minutes: int


def prepare_progress_commit(candidate, world, state, request, proposal, binding, *,
                            scope, limits, checkpoints, expected_revision,
                            new_authorized=False):
    """Verify against trusted originals; never mutate state, advance clock or save.

    new_authorized is an explicit controller assertion of new activity authority
    and proven absence of prior activity, not an authorization decision here.
    The caller must obtain checkpoints from authoritative storage, never the
    candidate or the model. Global revision/CAS/request dedup remain with F3.
    """
    if (type(expected_revision) is not int or expected_revision < 0
            or type(state.turn_index) is not int
            or state.turn_index != expected_revision
            or type(request.expected_turn_index) is not int
            or request.expected_turn_index != expected_revision):
        raise ValueError("stale progress revision")
    if type(new_authorized) is not bool:
        raise ValueError("explicit trusted creation decision required")
    validate_checkpoints(checkpoints, world_id=world.id, scope=scope)
    prepared = prepare_progress_runtime(world, state, request, proposal, binding,
                                        scope=scope, limits=limits)
    identity = prepared.plan.identity
    existing = next((item for item in checkpoints if item.identity == identity), None)
    if existing is None:
        if not new_authorized:
            raise ValueError("missing authoritative checkpoint")
        # This is only a detached seed used to verify a newly authorized
        # attempt. Capacity is a persistence constraint: a blocked zero-time
        # attempt must remain a no-op even when the collection is full.
        checkpoint = begin_progress_runtime(world, state, request, proposal, binding,
                                            scope=scope, limits=limits)
    else:
        if new_authorized:
            raise ValueError("cannot reinitialize existing checkpoint")
        checkpoint = existing
    verified = verify_progress_runtime(candidate, world, state, request, proposal,
                                       binding, scope=scope, limits=limits,
                                       checkpoint=checkpoint)
    result = verified.result
    # The frozen solver also checks configuration, witness, carry grid and
    # interval overlap against the prepared authoritative state.
    if (result.checkpoint_before != checkpoint
            or result.checkpoint_after.identity != identity
            or result.start_minute != prepared.interval.start_minute
            or result.end_minute != result.start_minute + result.minutes):
        raise ValueError("progress interval or checkpoint mismatch")
    if result.status == "blocked":
        if (result.minutes != 0 or result.gain_ticks != 0 or verified.writes
                or result.before != result.after or result.checkpoint_after != checkpoint):
            raise ValueError("blocked progress must not mutate")
        after = checkpoints
    else:
        if existing is None and len(checkpoints) >= MAX_RECORDS:
            raise ValueError("checkpoint collection capacity")
        if (result.minutes <= 0
                or result.checkpoint_after.last_end_minute != result.end_minute
                or result.checkpoint_after.last_attempt_id != request.action_id):
            raise ValueError("invalid productive interval")
        for owner, key, before, _ in verified.writes:
            raw = state.entity_attributes.get(owner)
            if raw is None or key not in raw or type(raw[key]) is not int or raw[key] != before:
                raise ValueError("stale progress write witness")
        after = (checkpoints + (result.checkpoint_after,) if existing is None else
                 tuple(result.checkpoint_after if item.identity == identity else item
                       for item in checkpoints))
    # Capacity is checked before handing any write set to the caller.
    encode_checkpoints(after, world_id=world.id, scope=scope)
    return DetachedProgressCommit(expected_revision, prepared.snapshot_digest,
                                  verified.commitment, checkpoints, after,
                                  verified.writes, result.minutes)


def verify_progress_commit(commit, candidate: RuntimeProgressCandidate, *args, **kwargs):
    """Recompute all detached commit fields; no claim of a committed revision."""
    actual = prepare_progress_commit(candidate, *args, **kwargs)
    if type(commit) is not DetachedProgressCommit or commit != actual:
        raise ValueError("detached progress commit mismatch")
    return actual
