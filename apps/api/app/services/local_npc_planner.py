"""F6-P06: finite evidence-bound task planning, not goal or action authority."""
from collections import Counter
from hashlib import sha256

from app.schemas import NPCPlanProposal, NPCPlanStepDefinition, WorldDefinition, WorldState
from app.services.actor_evidence import actor_known_events, plan_trigger_matches
from app.services.state_transition import resolve_npc_presence

# Reuse the existing StateDelta creation limit and plan store ceiling.
MAX_CREATIONS = 4
MAX_PLANS = 50


def propose_local_task_plans(
    world: WorldDefinition, state: WorldState, *,
    trigger_event_ids: frozenset[str] | None = None,
) -> tuple[NPCPlanProposal, ...]:
    """Search the two supported routes to a known task location.

    Local evidence must bind an existing active goal to an existing open task.
    Same location: investigate -> prepare. Remote: travel -> investigate.
    Forecast only; neither route promises success or completes the task.
    No new goals, arbitrary location discovery, or repeated terminal plan.
    """
    from app.services.npl3_spawn import project_world
    world=project_world(world,state)
    if len(state.npc_plans) >= MAX_PLANS:
        return ()
    capacity = min(MAX_CREATIONS, MAX_PLANS - len(state.npc_plans))
    characters = {c.id: c for c in world.world_bible.characters}
    character_counts = Counter(c.id for c in world.world_bible.characters)
    location_counts = Counter(l.id for l in world.world_bible.locations)
    goal_counts = Counter((g.character_id, g.goal_id) for g in state.npc_goals)
    task_counts = Counter(t.id for t in state.tasks)
    presence = {p.character_id: p.location_id for p in resolve_npc_presence(
        world, state.day_index, state.minute_of_day, state.npc_travel,life_state=state)}
    committed = {p.character_id for p in state.npc_plans if p.status in {"active", "paused"}}
    prior_goals = {(p.character_id, p.goal_id) for p in state.npc_plans}
    known = {}
    ranked = []
    for goal in state.npc_goals:
        actor = characters.get(goal.character_id)
        if (actor is None or actor.psychology is None or actor.simulation_tier != "supporting"
                or actor.name == world.protagonist_name or character_counts[actor.id] != 1
                or actor.id in committed or actor.id not in presence
                or goal_counts[(actor.id, goal.goal_id)] != 1
                or goal.status != "active" or goal.progress >= 100
                or goal.last_updated_turn > state.turn_index
                or (actor.id, goal.goal_id) in prior_goals):
            continue
        definitions = [g for g in actor.goals if g.id == goal.goal_id]
        if len(definitions) != 1 or location_counts[presence[actor.id]] != 1:
            continue
        if actor.id not in known:
            known[actor.id] = {e.id: e for e in actor_known_events(state, actor.id)}
        source = known[actor.id].get(goal.last_event_id)
        if source is None or not 1 <= len(source.id) <= 96:
            continue
        if trigger_event_ids is not None and not any(
            e.id in trigger_event_ids and plan_trigger_matches(e, actor.id, source.id)
            for e in known[actor.id].values()
        ):
            continue
        # The location must be explicitly linked by both the accepted task
        # and the actor-known source; never derive access from hidden state.
        tasks = [t for t in state.tasks
                 if t.id and task_counts[t.id] == 1 and t.status in {"open", "in_progress"}
                 and t.progress < 100 and t.goal_character_id == actor.id
                 and t.goal_id == goal.goal_id and actor.id in t.owner_character_ids
                 and t.created_turn <= state.turn_index and t.updated_turn <= state.turn_index
                 and source.id in t.related_event_ids and t.location_id
                 and source.location_id == t.location_id and location_counts[t.location_id] == 1]
        for task in tasks:
            destination = task.location_id
            if presence[actor.id] == destination:
                steps = [
                    NPCPlanStepDefinition(id="inspect", title="核查任务线索", action_type="investigate",
                                          location_id=destination),
                    NPCPlanStepDefinition(id="prepare", title="整理核查材料", action_type="prepare",
                                          location_id=destination, depends_on_step_ids=["inspect"]),
                ]
            else:
                steps = [
                    NPCPlanStepDefinition(id="travel", title="前往任务地点", action_type="travel",
                                          location_id=destination),
                    NPCPlanStepDefinition(id="inspect", title="核查任务线索", action_type="investigate",
                                          location_id=destination, depends_on_step_ids=["travel"]),
                ]
            key = sha256(repr((actor.id, goal.goal_id, task.id, source.id)).encode()).hexdigest()[:32]
            proposal = NPCPlanProposal(
                id="local-plan-" + key, character_id=actor.id, goal_id=goal.goal_id,
                title=("核查：" + task.title)[:100], rationale="依据本人已知的目标及任务地点证据安排待验证步骤。",
                steps=steps, source_event_id=source.id,
            )
            ranked.append((-definitions[0].priority, actor.id, goal.goal_id, task.id, proposal))
    selected = []
    seen = set()
    for *_, proposal in sorted(ranked, key=lambda row: row[:-1]):
        if proposal.character_id in seen:
            continue
        selected.append(proposal)
        seen.add(proposal.character_id)
        if len(selected) >= capacity:
            break
    return tuple(selected)
