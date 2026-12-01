"""F7-E02-A: finite, invocation-local joint task progress observation.

A completed exchange and a strictly increased shared task are independently
settled by F3. Their exact common occurrence is evidence of joint task
progress, not friendship, agreement, a motive, or a causal semantic claim.
No historical replay, persistence, actor disclosure or mutation.
"""
from collections import Counter
from dataclasses import dataclass
from typing import Literal

from app.schemas import StateDelta, WorldDefinition, WorldState
from app.services.accepted_effects import accepted_effect_links
from app.services.event_semantics import retained_event_semantics
from app.services.state_transition import ProposalAcceptance, _safe_id


@dataclass(frozen=True)
class JointTaskProgress:
    kind: Literal["joint_task_progress"]
    turn_index: int
    event_id: str
    evidence_event_id: str
    actor_id: str
    target_id: str
    plan_id: str
    step_id: str
    goal_key: tuple[str, str]
    task_id: str
    before_progress: int
    after_progress: int


def detect_joint_task_progress(
    world: WorldDefinition, current: WorldState, final: WorldState,
    delta: StateDelta, receipts: tuple[ProposalAcceptance, ...],
    primary_event_ids: frozenset[str],
) -> tuple[JointTaskProgress, ...]:
    """Recognize only exact current primary exchange + shared task progress.

    Intentionally no audience projection for the observation itself: knowing
    an action event does not reveal private task ownership or goal progress.
    The result is director-internal, never a character-visible claim.
    """
    if not delta.npc_actions or not delta.task_updates:
        return ()
    links = accepted_effect_links(current, final, delta, receipts, primary_event_ids)
    if not links:
        return ()
    semantics = {row.event_id: row for row in retained_event_semantics(world, final)}
    actor_counts = Counter(c.id for c in world.world_bible.characters)
    actors = {c.id: c for c in world.world_bible.characters}
    prior_tasks = Counter(t.id for t in current.tasks)
    task_proposals = Counter(_safe_id(p.id) for p in delta.task_updates)
    previous = {t.id: t for t in current.tasks}
    tasks = {t.id: t for t in final.tasks}
    plans = {p.id: p for p in final.npc_plans}
    results = []
    for action in links:
        if (action.kind != "npc_plan_action" or not action.is_final_record
                or action.goal_key is None or action.plan_id is None
                or action.event_id not in primary_event_ids):
            continue
        proposal = delta.npc_actions[action.proposal_index]
        if proposal.action_type != "exchange" or proposal.status != "completed" or proposal.progress != 100:
            continue
        event = semantics.get(action.event_id)
        plan = plans.get(action.plan_id)
        if event is None or event.event_type != "npc_action" or plan is None:
            continue
        matching_steps = [s for s in plan.steps if s.id == proposal.step_id]
        if len(matching_steps) != 1:
            continue
        step = matching_steps[0]
        actor, target = plan.character_id, step.target_character_id
        if (not target or target == actor or actor_counts[actor] != 1 or actor_counts[target] != 1
                or actors[actor].name == world.protagonist_name
                or actors[actor].psychology is None
                or actors[actor].simulation_tier not in {"core", "supporting"}
                or step.action_type != "exchange" or step.status != "completed"
                or step.progress != 100 or step.updated_turn != final.turn_index
                or step.last_event_id != action.event_id
                or event.recorded_actor_key != f"character:{actor}"
                or event.recorded_target_keys != (f"character:{target}",)
                or set(event.participant_character_ids) != {actor, target}
                or not {actor, target}.issubset(event.known_by_character_ids)
                or not any(link.source_event_id == action.evidence_event_id
                           for link in event.causal_links)):
            continue
        # A task must already exist, with stable explicit owners and goal,
        # and advance on this exact action; an unrelated task or mere mention
        # of cooperation cannot produce a pattern.
        for task_link in links:
            if (task_link.kind != "task_update" or not task_link.is_final_record
                    or task_link.event_id != action.event_id
                    or task_link.goal_key != action.goal_key or not task_link.task_id
                    or set(task_link.owner_character_ids) != {actor, target}
                    or prior_tasks[task_link.task_id] != 1):
                continue
            before, after = previous[task_link.task_id], tasks[task_link.task_id]
            if (before.updated_turn > current.turn_index or before.created_turn > current.turn_index
                    or before.status not in {"open", "in_progress", "blocked"}
                    or after.status not in {"in_progress", "completed"}
                    or set(before.owner_character_ids) != {actor, target}
                    or (before.goal_character_id, before.goal_id) != action.goal_key
                    or before.created_turn != after.created_turn
                    or before.location_id != after.location_id
                    or (after.location_id is not None and after.location_id != event.location_id)
                    or after.progress <= before.progress
                    or action.event_id not in after.related_event_ids):
                continue
            # Reject other accepted changes to this task in the same turn:
            # the observed delta must be attributable to this single receipt.
            if sum(l.kind == "task_update" and l.task_id == after.id for l in links) != 1:
                continue
            if task_proposals[after.id] != 1:
                continue
            results.append(JointTaskProgress(
                "joint_task_progress", final.turn_index, action.event_id,
                action.evidence_event_id, actor, target, plan.id, step.id,
                action.goal_key, after.id, before.progress, after.progress,
            ))
    return tuple(sorted(results, key=lambda p: (p.event_id, p.task_id)))
