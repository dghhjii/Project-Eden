"""F7-E03-G: durable global branch/ending results derived from F3-authoritative threads."""
from collections import Counter, defaultdict

from app.schemas import (
    StoryOutcomeRecord,
    StoryOutcomeThreadEvidence,
    StoryOutcomeView,
    StoryThreadGoalRef,
    WorldDefinition,
    WorldState,
)
from app.services.story_threads import persistent_goal_thread_summary


_TERMINAL_THREAD_STATES = {
    "completed": "resolved",
    "failed": "failed",
    "abandoned": "abandoned",
}
_SUPERSEDED_THREAD_STATES = {"merged", "split"}


def find_story_outcome_candidate(
    world: WorldDefinition,
    state: WorldState,
    *,
    excluded_definition_ids: set[str] | None = None,
) -> StoryOutcomeRecord | None:
    """Build one F3-eligible result record, or fail closed on missing/ambiguous evidence."""
    definitions = world.world_bible.story_outcomes
    if state.schema_version < 14 or not definitions:
        return None
    excluded = excluded_definition_ids or set()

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

    matches: list[StoryOutcomeRecord] = []
    for definition in definitions:
        if definition.id in excluded:
            continue
        requirements = definition.required_goal_outcomes
        if not definition.id or len(requirements) < 2:
            continue
        used_thread_ids: set[str] = set()
        evidence = []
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

            # Recompute current lifecycle from complete F3 state. Active plans,
            # tasks, travel or configured opportunities keep the goal resolving.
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
            matched_threads.append(thread)
            evidence.append(StoryOutcomeThreadEvidence(
                goal_ref=StoryThreadGoalRef(
                    character_id=requirement.character_id,
                    goal_id=requirement.goal_id,
                ),
                thread_id=thread.id,
                goal_event_id=goal_event_id,
                closure_event_id=closure_event_id,
            ))

        if valid:
            evidence.sort(key=lambda item: (item.goal_ref.character_id, item.goal_ref.goal_id))
            matches.append(StoryOutcomeRecord(
                definition_id=definition.id,
                kind=definition.kind,
                title=definition.title,
                description=definition.description,
                resolved_turn=max(thread.updated_turn for thread in matched_threads),
                thread_evidence=evidence,
            ))

    # Multiple simultaneous matches are ambiguous; never select by list order.
    return matches[0] if len(matches) == 1 else None


def story_outcome_history(state: WorldState) -> list[StoryOutcomeView]:
    """Player-safe view of the append-only F3 result ledger."""
    return [
        StoryOutcomeView(
            id=record.definition_id,
            kind=record.kind,
            title=record.title,
            description=record.description,
            resolved_turn=record.resolved_turn,
            goal_count=len(record.thread_evidence),
        )
        for record in state.story_results
    ]


def evaluate_story_outcome(state: WorldState) -> StoryOutcomeView | None:
    """Return the latest already-persisted outcome; never infer or write one."""
    history = story_outcome_history(state)
    return history[-1] if history else None
