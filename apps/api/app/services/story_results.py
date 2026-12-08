"""F7-E03 result projection from the single authoritative F3 snapshot.

No graph store, event creation, model decision, or new state writer. A durable
terminal thread and its owner-qualified F3 goal record are the proof boundary.
Retained events are checked when present; pruned IDs remain opaque references,
not replayable event descriptions. A local result is never a global ending.
"""
from collections import Counter

from app.schemas import StoryResult, WorldDefinition, WorldState
from app.services.story_threads import _persistent_goal_summary
from app.services.state_transition import CURRENT_WORLD_STATE_SCHEMA_VERSION, STORY_THREAD_SCHEMA_VERSION
from app.services import opportunity_rules

TERMINAL = {"resolved", "failed", "abandoned"}
GOAL_THREAD_STATE = {"completed": "resolved", "failed": "failed", "abandoned": "abandoned"}


def project_story_result(world: WorldDefinition, state: WorldState) -> StoryResult | None:
    rules = world.world_bible.story_result_rules
    if (not rules or state.turn_index < 1
            or not STORY_THREAD_SCHEMA_VERSION <= state.schema_version <= CURRENT_WORLD_STATE_SCHEMA_VERSION):
        return None
    if len(rules) > 16 or len({rule.id for rule in rules}) != len(rules):
        return None
    # Never count superseded parents alongside their descendants.
    leaves = [row for row in state.story_threads if row.state not in {"merged", "split"}]
    if len({row.id for row in state.story_threads}) != len(state.story_threads):
        return None
    goal_counts = Counter((goal.character_id, goal.goal_id) for goal in state.npc_goals)
    definitions = Counter(
        (character.id, goal.id)
        for character in world.world_bible.characters for goal in character.goals
    )
    goals = {(goal.character_id, goal.goal_id): goal for goal in state.npc_goals}
    events = {event.id: event for event in state.events}
    if len(events) != len(state.events):
        return None

    def keys(row):
        return {(ref.character_id, ref.goal_id) for ref in row.goal_keys}

    def valid_leaf(row):
        if (row.state not in TERMINAL or row.child_thread_ids
                or not row.last_progress_event_id or not row.evidence_event_ids
                or not 0 < row.created_turn <= row.updated_turn <= state.turn_index
                or not 0 < row.last_progress_turn <= row.updated_turn):
            return False
        # A retained closure/progress reference must agree with its revision
        # and be known by at least one actual owner. Do not infer pruned details.
        progress = events.get(row.last_progress_event_id)
        if progress is not None and (
                progress.turn_index != row.last_progress_turn
                or not any(owner in progress.known_by_character_ids for owner, _ in keys(row))):
            return False
        statuses = set()
        for key in keys(row):
            if goal_counts[key] != 1 or definitions[key] != 1:
                return False
            goal = goals[key]
            if (goal.status not in GOAL_THREAD_STATE
                    or not 0 < goal.last_updated_turn <= row.updated_turn):
                return False
            # F3 clears goal.last_event_id when its event ages out. The immutable
            # terminal leaf and its accepted progress/evidence references remain
            # the authoritative closure; never require the pruned event body.
            evidence = events.get(goal.last_event_id)
            if evidence is not None and (
                    evidence.turn_index > goal.last_updated_turn
                    or key[0] not in evidence.known_by_character_ids):
                return False
            # Reuse the full F3 work/identity projection (not the short prompt
            # graph). Even an old terminal leaf cannot certify newly active work.
            summary = _persistent_goal_summary(world, state, key, state.story_threads, {})
            if summary is None or summary.lifecycle_state != GOAL_THREAD_STATE[goal.status]:
                return False
            statuses.add(goal.status)
        outcome = next(iter(statuses)) if len(statuses) == 1 else "mixed"
        expected_state = GOAL_THREAD_STATE.get(outcome, "resolved")
        return row.state == expected_state and row.terminal_outcome == outcome

    def global_work_clear():
        # A global result is stricter than a branch: unfinished accepted work
        # or any active/suspended goal elsewhere keeps the world open.
        if (definitions != goal_counts
                or any(sum(key in keys(row) for row in leaves) != 1 for key in goal_counts)
                or any(goal.status not in GOAL_THREAD_STATE for goal in state.npc_goals)
                or any(plan.status in {"active", "paused"} for plan in state.npc_plans)
                or any(task.status in {"open", "in_progress", "blocked"} for task in state.tasks)
                or any(travel.status == "traveling" for travel in state.npc_travel)
                or any(not valid_leaf(row) for row in leaves)):
            return False
        try:
            for entity in opportunity_rules.definitions(world):
                _, spec, _ = opportunity_rules.config_for(world, entity.ref.id)
                record = opportunity_rules.read_record(world, state, entity.ref.id, spec)
                if record is not None and opportunity_rules.is_active(record, state):
                    return False
        except (ValueError, TypeError, KeyError, AttributeError):
            return False
        return True

    matches = []
    for rule in rules:
        required = {(item.character_id, item.goal_id): item.status for item in rule.conditions}
        if not 2 <= len(required) <= 8 or len(required) != len(rule.conditions):
            continue
        selected = {}
        for key, status in required.items():
            rows = [row for row in leaves if key in keys(row)]
            if (len(rows) != 1 or goal_counts[key] != 1 or definitions[key] != 1
                    or goals[key].status != status or not valid_leaf(rows[0])):
                break
            selected[rows[0].id] = rows[0]
        else:
            # Two different current leaves, and every goal in each selected
            # leaf must participate; a single merged leaf is not two threads.
            if len(selected) < 2 or set().union(*(keys(row) for row in selected.values())) != set(required):
                continue
            if rule.scope == "global" and not global_work_clear():
                continue
            statuses = set(required.values())
            matches.append(StoryResult(
                rule_id=rule.id, title=rule.title, scope=rule.scope,
                outcome=next(iter(statuses)) if len(statuses) == 1 else "mixed",
                resolved_turn=max(row.updated_turn for row in selected.values()),
            ))
    # No ordering/priority guessing and no model override of conflicting rules.
    return matches[0] if len(matches) == 1 else None
