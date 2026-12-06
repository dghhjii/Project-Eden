"""N10 bounded cross-turn execution of persisted N09 temporal cursors.

Uses accepted game time only. F4 remains the sole clock; N08 remains the
reviewed capability executor; F3 remains the only state writer. Continuation
frames are validated against pinned N06 AST fingerprints before resuming
Sequence, Branch, Nested, Delay, Repeat or supported atomic Parallel paths.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass

from app.schemas import NplProgramWaitBoundaryRecord, WorldDefinition, WorldState
from app.services import npl_composition_executor as executor
from app.services import npl_dsl_compiler as compiler
from app.services import npl_program_lifecycle as lifecycle
from app.services import opportunity_rules as op


MAX_DUE_PROCESSES_PER_TURN = 8


@dataclass(frozen=True)
class N10ExecutionPatch:
    instance_id: str
    expected_boundary: NplProgramWaitBoundaryRecord
    next_boundary: NplProgramWaitBoundaryRecord | None
    stage_keys: tuple[str, ...]
    effects_used: int
    receipt_ids: tuple[str, ...] = ()


@dataclass(frozen=True)
class N10ExecutionResult:
    state: WorldState
    patches: tuple[N10ExecutionPatch, ...]
    receipt_ids: tuple[str, ...]
    warnings: tuple[str, ...]


def _program_nodes(compiled):
    raw = compiled.normalized()
    return raw, {node["id"]: node for node in raw["nodes"]}


def resume_due_processes(world: WorldDefinition, state: WorldState, *, director=None) -> N10ExecutionResult:
    """Execute due persisted cursors in deterministic order, at most once each.

    Blocked/unknown owner effects remain due for a later accepted turn. A
    stale or forged cursor is a hard rejection at the caller; no partial state
    is returned. No wall-clock timer or additional time advancement exists.
    """
    compiled = {row.program_id: row for row in compiler.compile_world_programs(world)}
    plans = {row.program.program_id: row for row in compiler.activation_plans(world)}
    observer = op.protagonist(world)
    if observer is None:
        return N10ExecutionResult(state, (), (), ())
    due = [
        row for row in state.npl_program_instances
        if row.status == "active" and row.execution_status == "active"
        and row.wait_boundary is not None
        and row.wait_boundary.due_minute <= op.clock(state)
    ]
    due.sort(key=lambda row: (
        row.wait_boundary.due_minute, row.created_turn, row.id,
    ))
    warnings: list[str] = []
    if len(due) > MAX_DUE_PROCESSES_PER_TURN:
        warnings.append(
            f"N10 due queue capped at {MAX_DUE_PROCESSES_PER_TURN}; remaining cursors stay due."
        )
        earliest_due = due[0].wait_boundary.due_minute
        earliest = [row for row in due if row.wait_boundary.due_minute == earliest_due]
        later = [row for row in due if row.wait_boundary.due_minute != earliest_due]
        if len(earliest) > MAX_DUE_PROCESSES_PER_TURN:
            offset = (state.turn_index * MAX_DUE_PROCESSES_PER_TURN) % len(earliest)
            earliest = earliest[offset:] + earliest[:offset]
        due = earliest + later
    working = state
    patches: list[N10ExecutionPatch] = []
    receipts: list[str] = []

    threads = {row.id: row for row in state.story_threads}
    terminal_threads = {"resolved", "failed", "abandoned", "merged", "split"}
    processed_thread_ids: set[str] = set()
    for instance in due[:MAX_DUE_PROCESSES_PER_TURN]:
        boundary = instance.wait_boundary
        if instance.thread_id in processed_thread_ids:
            warnings.append("N10 defers a second process on the same F7 thread to the next accepted turn.")
            continue
        thread = threads.get(instance.thread_id)
        if thread is None:
            raise ValueError("N10 process lost its canonical F7 thread")
        if thread.state in terminal_threads or thread.state in {"stalled", "dormant"}:
            # The final N09 projection will clear or pause this cursor.
            continue
        # One canonical F7 thread gets at most one N10 attempt per accepted
        # turn, even when its first process is blocked or lacks a director
        # slot. This prevents a sibling process from consuming the same
        # thread's shared evidence/capacity in the same coordinator pass.
        processed_thread_ids.add(instance.thread_id)
        root = compiled.get(instance.program_id)
        plan = plans.get(instance.program_id)
        if (root is None or root.fingerprint != instance.program_fingerprint
                or plan is None or plan.player_rule is not None):
            # N09 normally pauses changed/missing definitions before this point.
            raise ValueError("N10 due process lost its reviewed active root")
        if plan.needs_director and director is None:
            warnings.append("N10 due process awaits an available local director slot.")
            continue
        lifecycle._validate_pinned_wait_boundary(root, boundary, compiled)
        if boundary.program_id != instance.program_id and not boundary.continuation:
            warnings.append("N10 legacy nested cursor lacks a verified continuation path.")
            continue
        owner = compiled.get(boundary.program_id)
        if owner is None or owner.fingerprint != boundary.fingerprint:
            raise ValueError("N10 wait cursor owner is stale")
        raw, nodes = _program_nodes(owner)
        temporal = nodes.get(boundary.node_id)
        child = nodes.get(boundary.child_id)
        if (temporal is None or temporal.get("kind") != boundary.kind
                or child is None):
            raise ValueError("N10 temporal cursor does not match its reviewed owner")
        if boundary.kind == "repeat":
            prefix = f"n10-repeat:{boundary.program_id}:{boundary.node_id}:"
            iteration = sum(key.startswith(prefix) for key in instance.completed_stage_keys)
            if iteration >= temporal["maximum"]:
                raise ValueError("N10 Repeat cursor exceeds its reviewed maximum")

        result = executor.resume_waiting_stage(
            world, working, instance, observer.id, director=director,
        )
        if result.status == "blocked":
            warnings.append("N10 due stage was not eligible; its cursor remains due.")
            continue
        if (result.status == "waiting" and result.boundary == boundary
                and not result.stage_keys and not result.receipt_ids):
            # Same-turn owner receipt or a fail-closed unsupported continuation.
            continue
        if not result.stage_keys:
            warnings.append("N10 continuation made no verifiable cursor progress.")
            continue

        next_boundary = (
            NplProgramWaitBoundaryRecord.model_validate(asdict(result.boundary))
            if result.boundary is not None else None
        )
        effects_used = len(result.receipt_ids)
        if effects_used > instance.remaining_effect_budget:
            raise ValueError("N10 execution exceeds the persisted effect budget")
        working = result.state
        receipts.extend(result.receipt_ids)
        patches.append(N10ExecutionPatch(
            instance_id=instance.id,
            expected_boundary=boundary,
            next_boundary=next_boundary,
            stage_keys=tuple(result.stage_keys),
            effects_used=effects_used,
            receipt_ids=tuple(result.receipt_ids),
        ))

    return N10ExecutionResult(
        state=working, patches=tuple(patches),
        receipt_ids=tuple(receipts), warnings=tuple(dict.fromkeys(warnings)),
    )


def apply_execution_patches(
    world: WorldDefinition,
    previous_state: WorldState,
    candidate_state: WorldState,
    patches: tuple[N10ExecutionPatch, ...],
) -> WorldState:
    """F3-owned cursor consumption, monotone stage ledger and effect budget."""
    if not patches:
        return WorldState.model_validate(candidate_state.model_dump(mode="python"))
    records = {row.id: row for row in candidate_state.npl_program_instances}
    seen: set[str] = set()
    seen_receipts: set[str] = set()
    previous_ids = {event.id for event in previous_state.events}
    candidate_events = {event.id: event for event in candidate_state.events}
    for patch in patches:
        if (len(patch.receipt_ids) != patch.effects_used
                or len(set(patch.receipt_ids)) != len(patch.receipt_ids)
                or seen_receipts.intersection(patch.receipt_ids)
                or any(receipt_id in previous_ids
                       or receipt_id not in candidate_events
                       or candidate_events[receipt_id].turn_index != candidate_state.turn_index
                       or candidate_events[receipt_id].source_action_id != receipt_id
                       for receipt_id in patch.receipt_ids)):
            raise ValueError("N10 execution patch lacks exact newly accepted effect receipts")
        seen_receipts.update(patch.receipt_ids)
        if patch.instance_id in seen:
            raise ValueError("N10 duplicate execution patch")
        seen.add(patch.instance_id)
        row = records.get(patch.instance_id)
        if row is None:
            raise ValueError("N10 process disappeared before cursor commit")
        if row.status == "terminal":
            # F7 may have terminally resolved/superseded the process using
            # the very receipts produced by this resumed stage.
            if row.wait_boundary is None:
                continue
            raise ValueError("N10 terminal process retained a wait cursor")
        if row.status not in {"active", "paused"}:
            raise ValueError("N10 cannot consume an invalid process status")
        if row.wait_boundary != patch.expected_boundary:
            raise ValueError("N10 wait cursor changed before consumption")
        if (not patch.stage_keys or len(patch.stage_keys) != len(set(patch.stage_keys))
                or set(patch.stage_keys).intersection(row.completed_stage_keys)):
            raise ValueError("N10 stage ledger replay or empty commit")
        if (patch.effects_used < 0 or patch.effects_used > row.remaining_effect_budget
                or len(row.completed_stage_keys) + len(patch.stage_keys) > 64):
            raise ValueError("N10 persisted stage/effect budget exceeded")
        records[row.id] = row.model_copy(update={
            "wait_boundary": patch.next_boundary,
            "execution_status": ("completed" if patch.next_boundary is None
                                 else row.execution_status),
            "completed_stage_keys": [*row.completed_stage_keys, *patch.stage_keys],
            "execution_receipt_ids": [*row.execution_receipt_ids, *patch.receipt_ids],
            "remaining_effect_budget": row.remaining_effect_budget - patch.effects_used,
            "updated_turn": candidate_state.turn_index,
        })

    from app.services.npl_program_lifecycle import validate_program_instance_transition
    ordered = tuple(sorted(records.values(), key=lambda row: (row.created_turn, row.id)))
    validate_program_instance_transition(world, previous_state, candidate_state, ordered, ())
    updated = candidate_state.model_copy(
        update={"npl_program_instances": list(ordered)}, deep=True,
    )
    return WorldState.model_validate(updated.model_dump(mode="python"))
