"""F6 first concrete consumer: bounded local selection of an existing plan start.

Only called for an existing claimed social dispatch, before residual JEV.
No new facts, goal creation, completion inference, clock or provider usage.
"""
from collections import Counter
from hashlib import sha256

from app.schemas import NPCActionProposal, WorldDefinition, WorldState
from app.services.state_transition import accepted_action_actors, resolve_npc_presence
from app.services.runtime_scheduler import schedule_candidates
from app.services.actor_evidence import actor_known_events, plan_trigger_matches
from app.services.npc_appraisal import arrival_appraisal

# Version 1 fictional utility factors. No interpretation of prose, no
# measured psychological confidence, no invented values or action semantics.
_FACTORS = {
    "investigate": ("intellectual_curiosity", "self_direction"),
    "prepare": ("organization", "achievement"),
    "protect": ("compassion", "benevolence"),
    "travel": ("creative_imagination", "stimulation"),
}


def select_local_plan_starts(
    world: WorldDefinition, state: WorldState, *,
    trigger_event_ids: frozenset[str] | None = None,
) -> tuple[NPCActionProposal, ...]:
    """Select legal starts; empty is wait. None denotes a due daily evaluation."""
    from app.services.npl3_spawn import project_world
    world=project_world(world,state)
    if len(state.npc_plans) > 50:
        return ()
    characters = {c.id: c for c in world.world_bible.characters}
    character_counts = Counter(c.id for c in world.world_bible.characters)
    plan_counts = Counter(p.id for p in state.npc_plans)
    known_sources = {}
    location_counts = Counter(l.id for l in world.world_bible.locations)
    presence = {p.character_id: p.location_id for p in resolve_npc_presence(
        world, state.day_index, state.minute_of_day, state.npc_travel,life_state=state)}
    occupied = accepted_action_actors(state, "npc_action", "character", state.turn_index)
    # Do not start another plan while an active step is still running.
    occupied |= {p.character_id for p in state.npc_plans if p.status == "active"
                 and any(s.status == "in_progress" for s in p.steps)}
    candidates = []
    for plan in state.npc_plans:
        actor = characters.get(plan.character_id)
        if (actor is None or actor.psychology is None or actor.simulation_tier not in {"supporting", "core"}
                or actor.name == world.protagonist_name or character_counts[actor.id] != 1
                or actor.id in occupied or actor.id not in presence
                or plan_counts[plan.id] != 1 or plan.status != "active"
                or plan.created_turn > state.turn_index or plan.updated_turn > state.turn_index
                or len({step.id for step in plan.steps}) != len(plan.steps)):
            continue
        definitions = [g for g in actor.goals if g.id == plan.goal_id]
        goals = [g for g in state.npc_goals if g.character_id == actor.id and g.goal_id == plan.goal_id]
        if (len(definitions) != 1 or len(goals) != 1 or goals[0].status != "active"
                or goals[0].last_updated_turn > state.turn_index):
            continue
        steps = {s.id: s for s in plan.steps}
        step = steps.get(plan.current_step_id)
        if (step is None or step.status != "pending" or step.progress != 0
                or step.action_type not in _FACTORS or step.target_character_id
                or step.created_turn > state.turn_index or step.updated_turn > state.turn_index
                or any(dep not in steps or steps[dep].status != "completed"
                       for dep in step.depends_on_step_ids)):
            continue
        location = presence[actor.id]
        if location_counts[location] != 1:
            continue
        if step.action_type == "travel":
            if not step.location_id or location_counts[step.location_id] != 1 or step.location_id == location:
                continue
        elif step.location_id and step.location_id != location:
            continue
        # No fallback to unrelated events and no assumption that a new event
        # proves completion. The accepted plan itself supplies the motivation.
        if actor.id not in known_sources:
            known_sources[actor.id] = {e.id: e for e in actor_known_events(state, actor.id)}
        source = known_sources[actor.id].get(step.last_event_id or plan.last_event_id)
        if source is None or not 1 <= len(source.id) <= 96:
            continue
        # A major-event-only dispatch must be relevant to this exact plan,
        # not simply to some other actor or a different known event.
        if trigger_event_ids is not None and not any(
            event.id in trigger_event_ids and plan_trigger_matches(event, actor.id, source.id)
            for event in known_sources[actor.id].values()
        ):
            continue
        # Core NPCs may act locally when personally involved in the plan's
        # evidence or currently in the player's scene. Never wake all cores.
        if (actor.simulation_tier == "core" and location != state.current_location_id
                and actor.id not in source.participant_character_ids):
            continue
        facet, value = _FACTORS[step.action_type]
        score = 100 * definitions[0].priority + actor.psychology.facet(facet) + actor.psychology.value(value)
        appraisal = arrival_appraisal(state, actor.id, plan, step)
        if appraisal is not None:
            score += appraisal.encouragement
        key = sha256(repr((actor.id, plan.id, step.id, state.turn_index)).encode()).hexdigest()[:32]
        # This text asserts only an attempt/start, never a completed result.
        proposal = NPCActionProposal(
            id="local-pbe-" + key, character_id=actor.id, plan_id=plan.id,
            step_id=step.id, action_type=step.action_type,
            status="in_progress", progress=0, source_event_id=source.id,
            summary=f"{actor.name}开始执行计划“{plan.title}”的步骤“{step.title}”。"[:500],
            travel_minutes=60,
        )
        candidates.append((-score, plan.created_turn, actor.id, plan.id, step.id, proposal))
    # One winner per actor BEFORE the global existing F4 cap. Stable ordering.
    selected = []
    seen = set()
    for *_, proposal in sorted(candidates, key=lambda item: item[:-1]):
        if proposal.character_id not in seen:
            selected.append(proposal)
            seen.add(proposal.character_id)
    return schedule_candidates(selected, (), (), (), accepted_state=state).npc_actions
