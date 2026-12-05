"""N10 bounded cross-turn execution of persisted N09 temporal cursors.

Uses accepted game time only. F4 remains the sole clock; N08 remains the
only capability executor; F3 remains the only state writer. This first
vertical slice resumes reviewed root Delay/Repeat nodes whose child is one
direct Effect. Complex continuation stacks are deliberately rejected rather
than silently losing sequence/nested work.
"""
from __future__ import annotations

from dataclasses import dataclass

from app.domain import narrative_dsl as dsl
from app.schemas import NplProgramWaitBoundaryRecord, WorldDefinition, WorldState
from app.services import npl_composition_executor as executor
from app.services import npl_condition_evaluator as conditions
from app.services import npl_dsl_compiler as compiler
from app.services import npl_program_lifecycle as lifecycle
from app.services import opportunity_rules as op


MAX_DUE_PROCESSES_PER_TURN = 8


@dataclass(frozen=True)
class N10ExecutionPatch:
    instance_id: str
    expected_boundary: NplProgramWaitBoundaryRecord
    next_boundary: NplProgramWaitBoundaryRecord | None
    stage_key: str
    effects_used: int


@dataclass(frozen=True)
class N10ExecutionResult:
    state: WorldState
    patches: tuple[N10ExecutionPatch, ...]
    receipt_ids: tuple[str, ...]
    warnings: tuple[str, ...]


def _program_nodes(compiled):
    raw = compiled.normalized()
    return raw, {node["id"]: node for node in raw["nodes"]}


def _repeat_stop(world, state, boundary, node):
    binding = compiler.bind_reviewed_program(
        world, state, boundary.program_id, boundary.fingerprint,
    )
    return conditions.Evaluation(world, state, binding, op.protagonist(world).id).evaluate(
        node["stop_when"],
    )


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
        if row.status == "active" and row.wait_boundary is not None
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
    working = state
    patches: list[N10ExecutionPatch] = []
    receipts: list[str] = []

    threads = {row.id: row for row in state.story_threads}
    terminal_threads = {"resolved", "failed", "abandoned", "merged", "split"}
    for instance in due[:MAX_DUE_PROCESSES_PER_TURN]:
        boundary = instance.wait_boundary
        thread = threads.get(instance.thread_id)
        if thread is None:
            raise ValueError("N10 process lost its canonical F7 thread")
        if thread.state in terminal_threads or thread.state in {"stalled", "dormant"}:
            # The final N09 projection will clear or pause this cursor.
            continue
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
        if boundary.program_id != instance.program_id:
            warnings.append("N10 nested continuation remains queued until its continuation stack is supported.")
            continue
        raw, nodes = _program_nodes(root)
        temporal = nodes.get(boundary.node_id)
        child = nodes.get(boundary.child_id)
        if (raw["root"] != boundary.node_id or temporal is None
                or temporal.get("kind") != boundary.kind
                or child is None or child.get("kind") != "effect"):
            warnings.append("N10 complex continuation remains queued; no partial stage was executed.")
            continue

        if boundary.kind == "repeat":
            prefix = f"n10-repeat:{boundary.program_id}:{boundary.node_id}:"
            iteration = sum(key.startswith(prefix) for key in instance.completed_stage_keys)
            if iteration >= temporal["maximum"]:
                raise ValueError("N10 Repeat cursor exceeds its reviewed maximum")
            stage_key = prefix + str(iteration + 1)
        else:
            stage_key = f"n10-delay:{boundary.program_id}:{boundary.node_id}"
        if stage_key in instance.completed_stage_keys:
            raise ValueError("N10 due cursor would replay a completed stage")

        result = executor.resume_waiting_stage(
            world, working, instance, observer.id, director=director,
        )
        if result.status == "waiting":
            # Same-turn owner receipt already used this program's slot. Keep
            # the due cursor; it can be reconsidered on the next game turn.
            continue
        if result.status == "blocked":
            warnings.append("N10 due stage was not eligible; its cursor remains due.")
            continue

        next_boundary = None
        if boundary.kind == "repeat" and result.status == "accepted":
            stop = _repeat_stop(world, result.state, boundary, temporal)
            if stop == conditions.U:
                warnings.append("N10 Repeat stop condition is unknown; stage was not committed.")
                continue
            if stop == conditions.F and iteration + 1 < temporal["maximum"]:
                next_boundary = NplProgramWaitBoundaryRecord(
                    root_program_id=boundary.root_program_id,
                    program_id=boundary.program_id,
                    fingerprint=boundary.fingerprint,
                    node_id=boundary.node_id,
                    child_id=boundary.child_id,
                    kind="repeat",
                    due_minute=op.clock(result.state) + temporal["interval_minutes"],
                    remaining_iterations=temporal["maximum"],
                    trial_iterations=1,
                    committed_iterations=0,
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
            stage_key=stage_key,
            effects_used=effects_used,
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
    for patch in patches:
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
        if patch.stage_key in row.completed_stage_keys:
            raise ValueError("N10 stage key replay")
        if (patch.effects_used < 0 or patch.effects_used > row.remaining_effect_budget
                or len(row.completed_stage_keys) >= 64):
            raise ValueError("N10 persisted stage/effect budget exceeded")
        records[row.id] = row.model_copy(update={
            "wait_boundary": patch.next_boundary,
            "completed_stage_keys": [*row.completed_stage_keys, patch.stage_key],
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
