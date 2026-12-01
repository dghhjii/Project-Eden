"""F7-E02: finite, invocation-local story pattern observations.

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
from app.services.actor_evidence import eligible_retained_events, fresh_plan_evidence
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


@dataclass(frozen=True)
class GoalExecutionObstruction:
    kind: Literal["goal_execution_obstruction"]
    turn_index: int
    event_id: str
    anchor_event_id: str
    actor_id: str
    goal_key: tuple[str, str]
    plan_id: str
    step_id: str
    task_id: str
    unchanged_progress: int


StoryPattern = JointTaskProgress | GoalExecutionObstruction


def detect_goal_execution_obstruction(
    world: WorldDefinition, current: WorldState, final: WorldState,
    delta: StateDelta, receipts: tuple[ProposalAcceptance, ...],
    primary_event_ids: frozenset[str],
) -> tuple[GoalExecutionObstruction, ...]:
    """Observe a fresh accepted pause plus a newly blocked task, not its motive.

    Require a retained, already-started non-travel F6 step; a new occurrence
    directly linked to its prior evidence; a single final pause receipt and
    a single final task receipt sharing that occurrence and owner-qualified
    active goal. Goal failure, rival identity, resource scarcity and semantic
    cause are intentionally not inferred. No new facts or history replay.
    """
    if not delta.npc_plan_status_updates or not delta.task_updates:
        return ()
    links = accepted_effect_links(current, final, delta, receipts, primary_event_ids)
    if not links:
        return ()
    prior_ids = {e.id for e in current.events}
    prior_events = {e.id: e for e in eligible_retained_events(current)}
    events = {e.id: e for e in eligible_retained_events(final)}
    semantics = {e.event_id: e for e in retained_event_semantics(world, final)}
    actor_counts = Counter(c.id for c in world.world_bible.characters)
    actors = {c.id: c for c in world.world_bible.characters}
    plan_counts = Counter(p.id for p in current.npc_plans)
    prior_plans = {p.id: p for p in current.npc_plans}
    plans = {p.id: p for p in final.npc_plans}
    task_counts = Counter(t.id for t in current.tasks)
    prior_tasks = {t.id: t for t in current.tasks}
    tasks = {t.id: t for t in final.tasks}
    task_proposals = Counter(_safe_id(p.id) for p in delta.task_updates)
    plan_updates = Counter(p.plan_id.strip() for p in delta.npc_plan_status_updates)
    results = []
    for pause in links:
        if (pause.kind != "npc_plan_status" or not pause.is_final_record
                or pause.final_status != "paused" or pause.goal_key is None
                or pause.plan_id is None or plan_counts[pause.plan_id] != 1
                or plan_updates[pause.plan_id] != 1
                or pause.event_id not in primary_event_ids
                or pause.event_id in prior_ids):
            continue
        before, after = prior_plans[pause.plan_id], plans[pause.plan_id]
        actor = before.character_id
        if (actor_counts[actor] != 1 or actors[actor].psychology is None
                or actors[actor].name == world.protagonist_name
                or actors[actor].simulation_tier not in {"core", "supporting"}
                or before.status != "active" or after.status != "paused"
                or before.created_turn > current.turn_index or before.updated_turn > current.turn_index
                or after.created_turn != before.created_turn
                or (after.character_id, after.goal_id) != (actor, before.goal_id)
                or pause.goal_key != (actor, before.goal_id)
                or after.current_step_id != before.current_step_id
                or after.steps != before.steps
                or after.last_event_id != pause.event_id
                or any(p.plan_id.strip() == before.id for p in delta.npc_actions)):
            continue
        if sum(g.id == before.goal_id for g in actors[actor].goals) != 1:
            continue
        def active_goal(state):
            records = [g for g in state.npc_goals
                       if (g.character_id, g.goal_id) == pause.goal_key]
            return (len(records) == 1 and records[0].status == "active"
                    and records[0].last_updated_turn <= state.turn_index)
        if not active_goal(current) or not active_goal(final):
            continue
        steps = [s for s in before.steps if s.id == before.current_step_id]
        if len(steps) != 1 or len({s.id for s in before.steps}) != len(before.steps):
            continue
        step = steps[0]
        if (step.status != "in_progress" or step.action_type not in {"investigate", "prepare", "protect"}
                or step.target_character_id or step.progress >= 100
                or step.created_turn > current.turn_index or step.updated_turn > current.turn_index
                or step.last_event_id != before.last_event_id):
            continue
        anchor = prior_events.get(before.last_event_id)
        retained_anchor = events.get(before.last_event_id)
        source = events.get(pause.event_id)
        source_semantics = semantics.get(pause.event_id)
        anchor_semantics = semantics.get(before.last_event_id)
        if (anchor is None or retained_anchor != anchor or anchor_semantics is None
                or anchor_semantics.event_type != "npc_action"
                or anchor_semantics.recorded_actor_key != f"character:{actor}"
                or anchor_semantics.recorded_source_action_id != anchor.id
                or anchor.target_refs or set(anchor_semantics.participant_character_ids) != {actor}
                or anchor.turn_index != step.updated_turn or step.updated_turn != before.updated_turn
                or source is None or source.turn_index != final.turn_index
                or source_semantics is None
                or actor not in source_semantics.participant_character_ids
                or not fresh_plan_evidence(source, anchor, actor, before.updated_turn)
                or not any(link.source_event_id == anchor.id and actor in link.joint_known_by_character_ids
                           for link in source_semantics.causal_links)):
            continue
        for task_link in links:
            if (task_link.kind != "task_update" or not task_link.is_final_record
                    or task_link.final_status != "blocked"
                    or task_link.event_id != pause.event_id or task_link.goal_key != pause.goal_key
                    or task_link.owner_character_ids != (actor,)
                    or task_link.task_id is None or task_counts[task_link.task_id] != 1
                    or task_proposals[task_link.task_id] != 1):
                continue
            old, new = prior_tasks[task_link.task_id], tasks[task_link.task_id]
            if (old.status != "in_progress" or new.status != "blocked"
                    or old.created_turn > current.turn_index or old.updated_turn > current.turn_index
                    or old.created_turn != new.created_turn
                    or old.owner_character_ids != [actor] or new.owner_character_ids != [actor]
                    or (old.goal_character_id, old.goal_id) != pause.goal_key
                    or old.location_id != new.location_id
                    or new.progress != old.progress or new.progress >= 100
                    or anchor.id not in old.related_event_ids
                    or source.id in old.related_event_ids
                    or source.id not in new.related_event_ids):
                continue
            results.append(GoalExecutionObstruction(
                "goal_execution_obstruction", final.turn_index, source.id, anchor.id,
                actor, pause.goal_key, before.id, step.id, new.id, old.progress,
            ))
    return tuple(sorted(results, key=lambda p: (p.event_id, p.plan_id, p.task_id)))


def detect_story_patterns(
    world: WorldDefinition, current: WorldState, final: WorldState,
    delta: StateDelta, receipts: tuple[ProposalAcceptance, ...],
    primary_event_ids: frozenset[str],
) -> tuple[StoryPattern, ...]:
    """Single candidate consumer, no added write or provider path."""
    args = (world, current, final, delta, receipts, primary_event_ids)
    return (*detect_joint_task_progress(*args), *detect_goal_execution_obstruction(*args))
