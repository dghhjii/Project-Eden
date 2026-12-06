"""N09: durable NPL process identity projected onto canonical F7 story threads.

This module persists identity and the last N08 wait boundary only. It does not
advance game time, execute a child node, schedule a wall-clock job or resume a
process; N10 owns those behaviors.
"""
from __future__ import annotations

from hashlib import sha256

from app.domain import narrative_dsl as dsl

from app.schemas import (
    NplCompositionObservation,
    NplProgramInstanceRecord,
    NplProgramWaitBoundaryRecord,
    WorldDefinition,
    WorldState,
)
from app.services import npl_dsl_compiler as compiler

_TERMINAL_THREAD_STATES = frozenset({"resolved", "failed", "abandoned", "merged", "split"})


def _goal_key(raw: dict) -> tuple[str, str] | None:
    goal = raw.get("thread_goal")
    if not isinstance(goal, dict):
        return None
    owner, goal_id = goal.get("character_id"), goal.get("goal_id")
    if not isinstance(owner, str) or not isinstance(goal_id, str):
        raise ValueError("N09 invalid reviewed F7 thread binding")
    return owner, goal_id


def _thread_status(thread):
    if thread.state in _TERMINAL_THREAD_STATES:
        outcome = {
            "resolved": "resolved",
            "failed": "failed",
            "abandoned": "abandoned",
            "merged": "superseded",
            "split": "superseded",
        }[thread.state]
        return "terminal", None, outcome
    if thread.state == "stalled":
        return "paused", "thread_stalled", None
    if thread.state == "dormant":
        return "paused", "thread_dormant", None
    return "active", None, None


def _instance_id(world_id: str, program_id: str, fingerprint: str, thread_id: str) -> str:
    material = "\\0".join((world_id, program_id, fingerprint, thread_id))
    return "npl-instance-" + sha256(material.encode("utf-8")).hexdigest()[:24]


def filter_started_activations(world: WorldDefinition, state: WorldState, plans):
    """Do not restart a process already represented by an F7-linked N09 instance."""
    existing = {
        (row.program_id, row.thread_id)
        for row in state.npl_program_instances
    }
    kept = []
    for plan in plans:
        if plan.player_rule is not None:
            kept.append(plan)
            continue
        raw = plan.program.normalized()
        goal = _goal_key(raw)
        if goal is None:
            kept.append(plan)
            continue
        matches = [
            thread for thread in state.story_threads
            if (goal[0], goal[1]) in {
                (item.character_id, item.goal_id) for item in thread.goal_keys
            }
        ]
        active = [thread for thread in matches if thread.state not in _TERMINAL_THREAD_STATES]
        if len(active) > 1:
            raise ValueError("N09 F7 thread binding is ambiguous")
        if not active:
            # A terminal F7 goal is not silently resurrected by a still-true N07 trigger.
            if matches:
                continue
            kept.append(plan)
            continue
        if (plan.program.program_id, active[0].id) in existing:
            continue
        kept.append(plan)
    return tuple(kept)


def _transition_for_thread(thread, definition_status: str | None = None):
    status, pause_reason, outcome = _thread_status(thread)
    if status == "terminal":
        return status, None, outcome
    if definition_status is not None:
        return "paused", definition_status, None
    return status, pause_reason, None


def reconcile_program_instances(
    world: WorldDefinition,
    previous_state: WorldState,
    final_state: WorldState,
    observations: tuple[NplCompositionObservation, ...],
) -> tuple[tuple[NplProgramInstanceRecord, ...], tuple[str, ...]]:
    """Start waiting processes and project F7 pause/resume/terminal transitions."""
    if final_state.turn_index != previous_state.turn_index + 1:
        return tuple(previous_state.npl_program_instances), ()

    compiled = {item.program_id: item for item in compiler.compile_world_programs(world)}
    compiled_raw = {key: value.normalized() for key, value in compiled.items()}
    threads = {item.id: item for item in final_state.story_threads}
    records = {item.id: item for item in previous_state.npl_program_instances}
    warnings: list[str] = []

    # Existing identities are immutable. Their lifecycle is a projection of the
    # same F7 thread; a changed/missing reviewed definition pauses, never rebinds.
    for instance_id, old in tuple(records.items()):
        thread = threads.get(old.thread_id)
        if thread is None:
            raise ValueError("N09 persisted process lost its F7 thread")
        current = compiled.get(old.program_id)
        definition_status = (
            "definition_missing" if current is None else
            "definition_changed" if current.fingerprint != old.program_fingerprint else None
        )
        status, pause_reason, outcome = _transition_for_thread(thread, definition_status)
        if old.status == "terminal":
            continue
        transition_refs = (
            [thread.last_progress_event_id] if thread.last_progress_event_id
            else list(thread.evidence_event_ids)
        )
        changed = (
            old.status != status
            or old.pause_reason != pause_reason
            or old.terminal_outcome != outcome
            or old.last_transition_event_ids != transition_refs
            or (status == "terminal" and old.aftermath_event_ids != transition_refs)
        )
        if changed:
            records[instance_id] = old.model_copy(update={
                "status": status,
                "pause_reason": pause_reason,
                "terminal_outcome": outcome,
                "wait_boundary": None if status == "terminal" else old.wait_boundary,
                "last_transition_event_ids": transition_refs,
                "aftermath_event_ids": transition_refs if status == "terminal" else [],
                "updated_turn": final_state.turn_index,
            })

    seen_observations = set()
    for observation in observations:
        if observation.program_id in seen_observations:
            raise ValueError("N09 duplicate composition observation for one root")
        seen_observations.add(observation.program_id)
        if observation.status != "waiting":
            continue
        definition = compiled.get(observation.program_id)
        raw = compiled_raw.get(observation.program_id)
        if definition is None or raw is None:
            raise ValueError("N09 waiting root is no longer a reviewed program")
        goal = _goal_key(raw)
        if goal is None:
            # N08 supports finite response-only waits without a persistent F7 link.
            # They remain non-resumable until the reviewed definition opts into N09.
            warnings.append("N08 wait remains response-only: reviewed F7 thread binding is absent.")
            continue
        matches = [
            thread for thread in final_state.story_threads
            if (goal[0], goal[1]) in {
                (item.character_id, item.goal_id) for item in thread.goal_keys
            }
            and thread.state not in _TERMINAL_THREAD_STATES
        ]
        if len(matches) != 1:
            raise ValueError("N09 waiting process requires exactly one active F7 thread")
        thread = matches[0]
        if not thread.evidence_event_ids:
            raise ValueError("N09 process start requires retained F7 accepted parent evidence")
        start_event = (
            thread.last_progress_event_id
            if thread.last_progress_event_id in thread.evidence_event_ids
            else thread.evidence_event_ids[-1]
        )
        instance_id = _instance_id(
            world.id, definition.program_id, definition.fingerprint, thread.id,
        )
        old = records.get(instance_id)
        if old is not None:
            if old.status == "terminal":
                raise ValueError("N09 terminal process cannot be reopened")
            if (old.program_fingerprint != definition.fingerprint
                    or old.thread_id != thread.id or old.thread_goal.character_id != goal[0]
                    or old.thread_goal.goal_id != goal[1]):
                raise ValueError("N09 process identity cannot be rebound")
            records[instance_id] = old.model_copy(update={
                "wait_boundary": NplProgramWaitBoundaryRecord.model_validate(
                    observation.boundary.model_dump(mode="python", exclude={"resumable"})),
                "updated_turn": final_state.turn_index,
            })
            continue
        status, pause_reason, outcome = _thread_status(thread)
        if status == "terminal":
            raise ValueError("N09 cannot start against a terminal F7 thread")
        records[instance_id] = NplProgramInstanceRecord(
            id=instance_id,
            program_id=definition.program_id,
            program_fingerprint=definition.fingerprint,
            thread_id=thread.id,
            thread_goal={"character_id": goal[0], "goal_id": goal[1]},
            status=status,
            pause_reason=pause_reason,
            terminal_outcome=outcome,
            start_event_id=start_event,
            parent_event_ids=list(thread.evidence_event_ids),
            completed_stage_keys=[],
            remaining_effect_budget=definition.max_effects,
            last_transition_event_ids=[start_event],
            aftermath_event_ids=[],
            wait_boundary=NplProgramWaitBoundaryRecord.model_validate(
                observation.boundary.model_dump(mode="python", exclude={"resumable"})),
            created_turn=final_state.turn_index,
            updated_turn=final_state.turn_index,
        )

    ordered = tuple(sorted(records.values(), key=lambda row: (row.created_turn, row.id)))
    return ordered, tuple(dict.fromkeys(warnings))


def _validate_pinned_wait_boundary(root, boundary, compiled_by_id):
    """Prove the persisted cursor still names a reviewed Delay/Repeat AST node."""
    owner = compiled_by_id.get(boundary.program_id)
    if owner is None or owner.fingerprint != boundary.fingerprint:
        raise ValueError("N09 wait cursor owner fingerprint is stale")

    def descendant(program_id, target_id, target_digest, visited=()):
        if program_id in visited:
            return False
        program = compiled_by_id.get(program_id)
        if program is None:
            return False
        for child_id, child_digest in program.nested_dependencies:
            if child_id == target_id and child_digest == target_digest:
                return True
            if descendant(child_id, target_id, target_digest, visited + (program_id,)):
                return True
        return False

    if (boundary.program_id != root.program_id
            and not descendant(root.program_id, boundary.program_id, boundary.fingerprint)):
        raise ValueError("N09 wait cursor owner is not a reviewed nested descendant")
    nodes = {node["id"]: node for node in owner.normalized()["nodes"]}
    node = nodes.get(boundary.node_id)
    if node is None or node.get("kind") != boundary.kind or node.get("child") != boundary.child_id:
        raise ValueError("N09 wait cursor does not match its reviewed Delay/Repeat node")
    if boundary.kind == "repeat" and boundary.remaining_iterations != node.get("maximum"):
        raise ValueError("N09 Repeat cursor changed its reviewed iteration bound")

    # N10 continuation is a bounded, typed path through the already compiled
    # graph. Validate every edge and fingerprint on load/transition; never
    # trust a serialized child index or caller-selected resume node.
    frames = tuple(boundary.continuation)
    if frames:
        root_node_id = root.normalized()["root"]
        if (len(frames) > dsl.MAX_DEPTH or frames[0].program_id != root.program_id
                or frames[0].node_id != root_node_id):
            raise ValueError("N10 continuation root/depth mismatch")
        for index, frame in enumerate(frames):
            parent = compiled_by_id.get(frame.program_id)
            if parent is None or parent.fingerprint != frame.fingerprint:
                raise ValueError("N10 continuation owner fingerprint is stale")
            parent_nodes = {item["id"]: item for item in parent.normalized()["nodes"]}
            parent_node = parent_nodes.get(frame.node_id)
            if parent_node is None or parent_node.get("kind") != frame.kind:
                raise ValueError("N10 continuation frame node/kind mismatch")
            if frame.kind == "sequence":
                children = parent_node["children"]
                if (frame.child_index < 0 or frame.child_index >= len(children)
                        or children[frame.child_index] != frame.child_id):
                    raise ValueError("N10 Sequence continuation edge mismatch")
            elif frame.kind == "parallel":
                children = parent_node["required"] + parent_node["optional"]
                if (frame.child_index < 0 or frame.child_index >= len(children)
                        or children[frame.child_index] != frame.child_id):
                    raise ValueError("N10 Parallel continuation edge mismatch")
            elif frame.kind == "branch":
                if (frame.child_id not in {parent_node["then"], parent_node["otherwise"]}
                        or frame.child_index != (0 if frame.child_id == parent_node["then"] else 1)):
                    raise ValueError("N10 Branch continuation edge mismatch")
            elif frame.kind == "nested":
                if frame.child_id != parent_node["program_id"] or frame.child_index != -1:
                    raise ValueError("N10 Nested continuation edge mismatch")
                child_program = compiled_by_id.get(frame.child_id)
                if (child_program is None
                        or (frame.child_id, child_program.fingerprint) not in parent.nested_dependencies):
                    raise ValueError("N10 Nested continuation dependency mismatch")
            elif frame.kind in {"delay", "repeat"}:
                if frame.child_id != parent_node["child"] or frame.child_index != -1:
                    raise ValueError("N10 temporal parent continuation edge mismatch")

            if index:
                previous = frames[index - 1]
                if previous.kind == "nested":
                    nested_program = compiled_by_id.get(previous.child_id)
                    connected = (
                        nested_program is not None
                        and frame.program_id == previous.child_id
                        and frame.node_id == nested_program.normalized()["root"]
                    )
                else:
                    connected = (
                        frame.program_id == previous.program_id
                        and frame.node_id == previous.child_id
                    )
                if not connected:
                    raise ValueError("N10 continuation path is disconnected")

        final = frames[-1]
        if final.kind == "nested":
            nested_program = compiled_by_id.get(final.child_id)
            connected = (
                nested_program is not None
                and boundary.program_id == final.child_id
                and boundary.node_id == nested_program.normalized()["root"]
            )
        else:
            connected = (
                boundary.program_id == final.program_id
                and boundary.node_id == final.child_id
            )
        if not connected:
            raise ValueError("N10 continuation does not terminate at the wait cursor")
    elif boundary.program_id != root.program_id:
        # Legacy N09 nested cursors remain loadable, but N10 will not execute
        # them without a verifiable path.
        return


def validate_program_instance_transition(
    world: WorldDefinition,
    previous_state: WorldState,
    candidate_state: WorldState,
    records: tuple[NplProgramInstanceRecord, ...],
    observations: tuple[NplCompositionObservation, ...],
) -> None:
    """F3 transition gate for identity, lineage, accepted evidence and monotonicity."""
    previous = {row.id: row for row in previous_state.npl_program_instances}
    current = {row.id: row for row in records}
    if len(current) != len(records) or not set(previous).issubset(current):
        raise ValueError("N09 process history cannot be duplicated or deleted")
    compiled = {item.program_id: item for item in compiler.compile_world_programs(world)}
    waiting = {row.program_id: row for row in observations if row.status == "waiting"}
    threads = {row.id: row for row in candidate_state.story_threads}

    for instance_id, row in current.items():
        thread = threads.get(row.thread_id)
        if thread is None:
            raise ValueError("N09 process references a missing F7 thread")
        if row.id != _instance_id(world.id, row.program_id, row.program_fingerprint, row.thread_id):
            raise ValueError("N09 process identity digest mismatch")
        if (row.thread_goal.character_id, row.thread_goal.goal_id) not in {
            (goal.character_id, goal.goal_id) for goal in thread.goal_keys
        }:
            raise ValueError("N09 process/F7 goal link mismatch")
        if row.wait_boundary is not None and row.program_id in compiled:
            root_definition = compiled[row.program_id]
            if root_definition.fingerprint == row.program_fingerprint:
                _validate_pinned_wait_boundary(root_definition, row.wait_boundary, compiled)
        if row.start_event_id not in row.parent_event_ids:
            raise ValueError("N09 process lacks its accepted parent event")
        if not set(row.parent_event_ids).issubset(set(thread.evidence_event_ids)):
            raise ValueError("N09 process parent events are not F7 evidence")
        thread_event_refs = set(thread.evidence_event_ids)
        if thread.last_progress_event_id:
            thread_event_refs.add(thread.last_progress_event_id)
        if not set(row.last_transition_event_ids).issubset(thread_event_refs):
            raise ValueError("N09 transition references are not F7 accepted progress")
        if (row.created_turn > row.updated_turn
                or row.updated_turn > candidate_state.turn_index):
            raise ValueError("N09 process revision outside accepted timeline")
        old = previous.get(instance_id)
        if old is not None:
            immutable = (
                "program_id", "program_fingerprint", "thread_id", "thread_goal",
                "start_event_id", "parent_event_ids", "created_turn",
            )
            if any(getattr(old, name) != getattr(row, name) for name in immutable):
                raise ValueError("N09 process identity or accepted parent evidence was rewritten")
            if (not set(old.completed_stage_keys).issubset(set(row.completed_stage_keys))
                    or row.remaining_effect_budget > old.remaining_effect_budget):
                raise ValueError("N09 process stage ledger or remaining budget cannot be replenished")
            if row.execution_receipt_ids[:len(old.execution_receipt_ids)] != old.execution_receipt_ids:
                raise ValueError("N10 accepted execution receipt history cannot be rewritten")
            if (len(row.execution_receipt_ids) - len(old.execution_receipt_ids)
                    != old.remaining_effect_budget - row.remaining_effect_budget):
                raise ValueError("N10 execution receipt ledger disagrees with effect budget")
            if old.execution_status == "completed" and row.execution_status != "completed":
                raise ValueError("N10 completed execution cannot be reactivated")
            if old.status == "terminal" and old != row:
                raise ValueError("N09 terminal process is monotonic")
            if row != old and row.updated_turn != candidate_state.turn_index:
                raise ValueError("N09 lifecycle transition must use the current F3 turn")
        else:
            observation = waiting.get(row.program_id)
            definition = compiled.get(row.program_id)
            if (observation is None or definition is None
                    or row.created_turn != candidate_state.turn_index
                    or row.program_fingerprint != definition.fingerprint
                    or row.remaining_effect_budget != definition.max_effects
                    or row.completed_stage_keys
                    or row.execution_receipt_ids
                    or row.parent_event_ids != thread.evidence_event_ids
                    or row.wait_boundary is None
                    or row.wait_boundary.model_dump(mode="python")
                       != observation.boundary.model_dump(mode="python", exclude={"resumable"})):
                raise ValueError("N09 process start lacks an actual reviewed waiting observation")
            raw = definition.normalized()
            goal = _goal_key(raw)
            if goal != (row.thread_goal.character_id, row.thread_goal.goal_id):
                raise ValueError("N09 process start does not match reviewed F7 binding")
            if row.start_event_id not in thread.evidence_event_ids:
                raise ValueError("N09 process start event is not retained F7 evidence")
        status, pause_reason, outcome = _transition_for_thread(
            thread,
            ("definition_missing" if row.program_id not in compiled else
             "definition_changed" if compiled[row.program_id].fingerprint != row.program_fingerprint else None),
        )
        if (row.status, row.pause_reason, row.terminal_outcome) != (
            status, pause_reason, outcome,
        ):
            raise ValueError("N09 process lifecycle does not match canonical F7 state")
        if row.status == "terminal":
            expected_aftermath = (
                [thread.last_progress_event_id] if thread.last_progress_event_id
                else list(thread.evidence_event_ids)
            )
            if (row.wait_boundary is not None
                    or row.aftermath_event_ids != expected_aftermath):
                raise ValueError("N09 terminal process requires exact F7 aftermath evidence")
        elif row.aftermath_event_ids:
            raise ValueError("N09 nonterminal process cannot claim aftermath")
