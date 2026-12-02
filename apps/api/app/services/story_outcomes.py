"""F7-E03-G: read-only global branch/ending projection over F3-accepted goal threads.

No world-ending state is written here. A result exists only when exactly one
explicit World Bible rule matches multiple independent, player-known, terminal
thread leaves and their retained F3 evidence.
"""
from collections import Counter, defaultdict

from app.schemas import StoryOutcomeView, WorldDefinition, WorldState
from app.services.story_threads import persistent_goal_thread_summary


_TERMINAL_THREAD_STATES = {
    "completed": "resolved",
    "failed": "failed",
    "abandoned": "abandoned",
}
_SUPERSEDED_THREAD_STATES = {"merged", "split"}


def evaluate_story_outcome(
    world: WorldDefinition,
    state: WorldState,
) -> StoryOutcomeView | None:
    """Return one unambiguous result, or None when any evidence is missing.

    A single goal is never a global outcome. Each configured requirement must
    resolve to its own active leaf, with a matching F3 goal record, terminal
    persistent thread, no remaining plan/task/travel/opportunity work, and
    retained terminal/closure events known to both the goal owner and player.
    """
    definitions = world.world_bible.story_outcomes
    if state.schema_version < 14 or not definitions:
        return None

    protagonists = [
        character for character in world.world_bible.characters
        if character.name.strip() == world.protagonist_name.strip() and character.id
    ]
    if len(protagonists) != 1:
        return None
    protagonist_id = protagonists[0].id

    definition_ids = [item.id for item in definitions]
    if any(not item_id for item_id in definition_ids) or len(definition_ids) != len(set(definition_ids)):
        return None

    goal_definitions: dict[tuple[str, str], int] = {}
    for character in world.world_bible.characters:
        for goal in character.goals:
            key = (character.id, goal.id)
            goal_definitions[key] = goal_definitions.get(key, 0) + 1

    goals_by_key: dict[tuple[str, str], list] = defaultdict(list)
    for goal in state.npc_goals:
        goals_by_key[(goal.character_id, goal.goal_id)].append(goal)

    active_leaves = [
        thread for thread in state.story_threads
        if thread.state not in _SUPERSEDED_THREAD_STATES
        and thread.updated_turn <= state.turn_index
    ]
    threads_by_goal: dict[tuple[str, str], list] = defaultdict(list)
    for thread in active_leaves:
        for goal_ref in thread.goal_keys:
            threads_by_goal[(goal_ref.character_id, goal_ref.goal_id)].append(thread)

    event_counts = Counter(event.id for event in state.events if event.id)
    events_by_id = {
        event.id: event for event in state.events
        if event.id and event_counts[event.id] == 1
    }

    matches: list[tuple[object, list, list]] = []
    for definition in definitions:
        requirements = definition.required_goal_outcomes
        if not definition.id or len(requirements) < 2:
            continue
        used_thread_ids: set[str] = set()
        matched_goals = []
        matched_threads = []
        valid = True

        for requirement in requirements:
            key = (requirement.character_id, requirement.goal_id)
            if goal_definitions.get(key, 0) != 1:
                valid = False
                break
            goals = goals_by_key.get(key, [])
            threads = threads_by_goal.get(key, [])
            if len(goals) != 1 or len(threads) != 1:
                valid = False
                break

            goal = goals[0]
            thread = threads[0]
            expected_thread_state = _TERMINAL_THREAD_STATES[requirement.outcome]
            if (
                goal.status != requirement.outcome
                or thread.state != expected_thread_state
                or thread.terminal_outcome != requirement.outcome
                or thread.id in used_thread_ids
            ):
                valid = False
                break

            # Recompute current lifecycle from the complete F3 state. This
            # independently blocks a terminal goal with active plans, tasks,
            # journeys, or configured opportunities.
            summary = persistent_goal_thread_summary(
                world, state, requirement.character_id, requirement.goal_id,
            )
            if summary is None or summary.lifecycle_state != expected_thread_state:
                valid = False
                break

            goal_event_id = goal.last_event_id
            closure_event_id = thread.last_progress_event_id
            if (
                not goal_event_id
                or not closure_event_id
                or goal_event_id not in thread.evidence_event_ids
                or closure_event_id not in thread.evidence_event_ids
                or goal_event_id not in summary.goal_evidence_ids
            ):
                valid = False
                break
            goal_event = events_by_id.get(goal_event_id)
            closure_event = events_by_id.get(closure_event_id)
            if goal_event is None or closure_event is None:
                valid = False
                break
            if (
                goal.last_updated_turn < 1
                or goal.last_updated_turn > state.turn_index
                or goal_event.turn_index != goal.last_updated_turn
                or closure_event.turn_index < goal_event.turn_index
                or closure_event.turn_index != thread.last_progress_turn
                or closure_event.turn_index > thread.updated_turn
                or thread.updated_turn > state.turn_index
            ):
                valid = False
                break

            goal_audience = set(goal_event.known_by_character_ids)
            closure_audience = set(closure_event.known_by_character_ids)
            owner_id = requirement.character_id
            if (
                owner_id not in goal_audience
                or protagonist_id not in goal_audience
                or owner_id not in closure_audience
                or protagonist_id not in closure_audience
            ):
                valid = False
                break

            used_thread_ids.add(thread.id)
            matched_goals.append(goal)
            matched_threads.append(thread)

        if valid:
            matches.append((definition, matched_goals, matched_threads))

    # Never choose arbitrarily when two authored result rules overlap.
    if len(matches) != 1:
        return None

    definition, matched_goals, matched_threads = matches[0]
    return StoryOutcomeView(
        id=definition.id,
        kind=definition.kind,
        title=definition.title,
        description=definition.description,
        resolved_turn=max(thread.updated_turn for thread in matched_threads),
        goal_count=len(matched_goals),
    )
