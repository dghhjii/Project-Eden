"""F7-E03-D: bounded goal-thread lifecycle, milestones and branch predicates.

All summaries are reconstructed from the existing accepted snapshot and the
bounded E03-A graph. They are director-only projections, not persisted state,
new occurrences, player preferences, thread closure or global endings.
"""
from collections import Counter
from dataclasses import dataclass
from hashlib import sha256
from typing import Literal

from app.schemas import StoryThreadGoalRef, StoryThreadRecord, StateDelta, WorldDefinition, WorldState
from app.services.story_graph import (
    GRAPH_VERSION, StoryGraphView, build_story_graph, _opportunity_graph_records,
)
from app.services.event_semantics import retained_event_semantics

Condition = Literal["goal_active", "goal_suspended", "goal_completed",
                    "goal_failed", "goal_abandoned", "evidence_unavailable"]
LifecycleState = Literal["developing", "stalled", "dormant", "resolving",
                         "resolved", "failed", "abandoned", "evidence_unavailable"]
MAX_STORY_THREAD_RECORDS = 128
OPPORTUNITY_MILESTONE_KINDS = frozenset({
    "opportunity_opened", "opportunity_claimed_by_player",
    "opportunity_claimed_by_npc", "opportunity_declined_by_player",
    "opportunity_expired",
})
MAX_MILESTONES_PER_THREAD = 8


@dataclass(frozen=True)
class StoryMilestone:
    id: str
    kind: str
    record_id: str
    revision: int
    evidence_ids: tuple[str, ...]


@dataclass(frozen=True)
class GoalThreadSummary:
    thread_id: str
    goal_key: tuple[str, str]
    observed_turn: int
    goal_revision: int
    condition: Condition
    lifecycle_state: LifecycleState
    goal_evidence_ids: tuple[str, ...]
    plan_ids: tuple[str, ...]
    task_ids: tuple[str, ...]
    opportunity_states: tuple[tuple[str, str], ...]
    milestones: tuple[StoryMilestone, ...]
    branch_predicates: tuple[str, ...]


def _stable_id(prefix: str, *parts: str) -> str:
    digest = sha256("\0".join(parts).encode("utf-8")).hexdigest()[:24]
    return f"{prefix}-{digest}"


def summarize_goal_threads(graph: StoryGraphView) -> tuple[GoalThreadSummary, ...]:
    """Evaluate bounded goal-thread conditions from exact accepted graph records.

    Goal status still requires its own retained owner-known event. Plans/tasks
    can establish work state or milestones, never replace goal evidence. A
    terminal goal with open work is resolving; a terminal goal alone is not
    a thread closure or world ending.
    """
    if graph.version != GRAPH_VERSION or graph.state_schema_version not in {13, 14, 15}:
        return ()
    counts = Counter(n.key for n in graph.nodes)
    nodes = {n.key: n for n in graph.nodes if counts[n.key] == 1
             and n.revision <= graph.turn_index}
    edges = {(e.kind, e.source, e.target) for e in graph.edges
             if e.source in nodes and e.target in nodes}
    conditions = {"active": "goal_active", "suspended": "goal_suspended",
                  "completed": "goal_completed", "failed": "goal_failed",
                  "abandoned": "goal_abandoned"}

    def members(root, kind):
        return tuple(sorted(key[1] for key in nodes
                            if len(key) == 2 and key[0] == kind
                            and ("belongs_to_goal", key, root) in edges
                            and sum(edge_kind == "belongs_to_goal" and source == key
                                    for edge_kind, source, _ in edges) == 1))

    def evidence_for(record_key):
        return tuple(sorted(source[1] for kind, source, target in edges
                            if target == record_key and source in nodes
                            and len(source) == 2 and source[0] == "event"
                            and (kind == "record_reference"
                                 or kind in OPPORTUNITY_MILESTONE_KINDS)))

    summaries = []
    for root, goal in nodes.items():
        if len(root) != 3 or root[0] != "goal":
            continue
        owner, goal_id = root[1:]
        evidence = tuple(sorted(key[1] for key, event in nodes.items()
            if len(key) == 2 and key[0] == "event" and event.revision <= goal.revision
            and event.known_by is not None and owner in event.known_by
            and ("record_reference", key, root) in edges))
        condition = conditions.get(goal.status, "evidence_unavailable") if evidence else "evidence_unavailable"
        plan_ids = members(root, "plan")
        task_ids = members(root, "task")
        opportunity_ids = members(root, "opportunity")
        plan_nodes = [nodes[("plan", key)] for key in plan_ids]
        task_nodes = [nodes[("task", key)] for key in task_ids]
        opportunity_states = tuple(sorted(
            (key, nodes[("opportunity", key)].status or "evidence_unavailable")
            for key in opportunity_ids
        ))

        active_work = (any(node.status in {"active", "paused"} for node in plan_nodes)
                       or any(node.status in {"open", "in_progress", "blocked"} for node in task_nodes)
                       or any(status == "open" for _, status in opportunity_states))
        blocked_work = (any(node.status == "paused" for node in plan_nodes)
                        or any(node.status == "blocked" for node in task_nodes))
        if condition == "evidence_unavailable":
            lifecycle_state = "evidence_unavailable"
        elif goal.status in {"completed", "failed", "abandoned"}:
            lifecycle_state = "resolving" if active_work else {
                "completed": "resolved", "failed": "failed", "abandoned": "abandoned",
            }[goal.status]
        elif goal.status == "suspended":
            lifecycle_state = "stalled" if active_work else "dormant"
        elif blocked_work:
            lifecycle_state = "stalled"
        else:
            lifecycle_state = "developing"

        milestones = []

        def add_milestone(kind, record_id, revision, evidence_ids):
            evidence_ids = tuple(sorted(set(evidence_ids)))
            if not evidence_ids:
                return
            milestones.append(StoryMilestone(
                _stable_id("milestone", kind, record_id, *evidence_ids),
                kind, record_id, revision, evidence_ids,
            ))

        if condition in {"goal_completed", "goal_failed", "goal_abandoned"}:
            add_milestone(condition, f"{owner}:{goal_id}", goal.revision, evidence)

        for record_id, node in zip(plan_ids, plan_nodes):
            if node.status == "completed":
                add_milestone("plan_completed", record_id, node.revision,
                              evidence_for(("plan", record_id)))
        for record_id, node in zip(task_ids, task_nodes):
            if node.status == "completed":
                add_milestone("task_completed", record_id, node.revision,
                              evidence_for(("task", record_id)))

        opportunity_keys = {("opportunity", key) for key in opportunity_ids}
        for kind, source, target in edges:
            if (target in opportunity_keys and kind in OPPORTUNITY_MILESTONE_KINDS
                    and source in nodes and len(source) == 2 and source[0] == "event"):
                add_milestone(kind, target[1], nodes[source].revision, (source[1],))
        all_milestones = tuple(sorted(
            milestones, key=lambda item: (item.revision, item.kind, item.record_id, item.id)
        ))
        # The displayed milestone list is capped; branch facts remain derived
        # from every still-retained, record-validated lifecycle occurrence.
        milestones = all_milestones[-MAX_MILESTONES_PER_THREAD:]

        predicates = []
        if condition != "evidence_unavailable":
            predicates.append(condition)
            if blocked_work:
                predicates.append("work_blocked")
            if active_work:
                predicates.append("work_in_progress")
            if lifecycle_state == "resolving":
                predicates.append("terminal_goal_work_pending")
            elif lifecycle_state in {"resolved", "failed", "abandoned"}:
                predicates.append("goal_terminal_work_clear")
            elif lifecycle_state == "dormant":
                predicates.append("goal_dormant")
        for _, status in opportunity_states:
            if status == "open":
                predicates.append("opportunity_open")
        # Preserve every exact accepted lifecycle outcome in the branch facts.
        # A later NPC claim may follow a player-only waiver; it must not erase
        # the earlier decline fact, and neither fact implies player preference.
        for milestone in all_milestones:
            if milestone.kind in {
                "opportunity_claimed_by_player", "opportunity_claimed_by_npc",
                "opportunity_declined_by_player", "opportunity_expired",
            }:
                predicates.append(milestone.kind)
        if all_milestones:
            predicates.append("milestone_reached")

        summaries.append(GoalThreadSummary(
            _stable_id("goal-thread", owner, goal_id),
            (owner, goal_id), graph.turn_index, goal.revision, condition, lifecycle_state,
            evidence, plan_ids, task_ids, opportunity_states, milestones,
            tuple(dict.fromkeys(predicates)),
        ))
    return tuple(summaries)


def director_thread_context(graph: StoryGraphView) -> list[dict]:
    """Actual primary-prompt consumer of bounded lifecycle and branch evidence.

    Thread identity is stable for an owner-qualified goal within the world,
    but this projection does not invent merge/split lineage or a global ending.
    """
    return [{
        "thread_id": thread.thread_id,
        "goal_key": thread.goal_key,
        "goal_revision": thread.goal_revision,
        "condition": thread.condition,
        "lifecycle_state": thread.lifecycle_state,
        "goal_evidence_ids": thread.goal_evidence_ids,
        "plan_ids": thread.plan_ids,
        "task_ids": thread.task_ids,
        "opportunity_states": thread.opportunity_states,
        "milestones": [{
            "id": milestone.id, "kind": milestone.kind,
            "record_id": milestone.record_id, "revision": milestone.revision,
            "evidence_ids": milestone.evidence_ids,
        } for milestone in thread.milestones],
        "branch_predicates": thread.branch_predicates,
    } for thread in summarize_goal_threads(graph)]


ThreadRelationKind = Literal["shared_occurrence", "recorded_causal_fork"]
MAX_THREAD_RELATIONS = 12


@dataclass(frozen=True)
class GoalThreadRelation:
    relation_id: str
    kind: ThreadRelationKind
    thread_ids: tuple[str, str]
    goal_keys: tuple[tuple[str, str], tuple[str, str]]
    evidence_event_ids: tuple[str, ...]
    observed_turn: int


def summarize_thread_relations(graph: StoryGraphView) -> tuple[GoalThreadRelation, ...]:
    """Derive bounded cross-thread relations from exact, jointly-known graph evidence.

    shared_occurrence requires two owner-qualified goals to reference the same
    retained event. recorded_causal_fork requires two distinct goal-evidence
    events to have the same direct, jointly-known recorded cause. No text,
    location, participant similarity, transitive path or missing-edge inference
    is used. These are director-only projections, not persisted lineage.
    """
    if graph.version != GRAPH_VERSION or graph.state_schema_version not in {13, 14, 15}:
        return ()

    counts = Counter(node.key for node in graph.nodes)
    nodes = {
        node.key: node for node in graph.nodes
        if counts[node.key] == 1 and node.revision <= graph.turn_index
    }
    event_nodes = {
        key[1]: node for key, node in nodes.items()
        if len(key) == 2 and key[0] == "event"
    }
    threads = tuple(sorted(
        (thread for thread in summarize_goal_threads(graph)
         if thread.condition != "evidence_unavailable"),
        key=lambda thread: thread.goal_key,
    ))
    if len(threads) < 2:
        return ()

    evidence_by_goal: dict[tuple[str, str], tuple[str, ...]] = {}
    event_threads: dict[str, list[GoalThreadSummary]] = {}
    for thread in threads:
        owner = thread.goal_key[0]
        evidence = tuple(sorted({
            event_id for event_id in thread.goal_evidence_ids
            if event_id in event_nodes
            and event_nodes[event_id].known_by is not None
            and owner in event_nodes[event_id].known_by
        }))
        evidence_by_goal[thread.goal_key] = evidence
        for event_id in evidence:
            event_threads.setdefault(event_id, []).append(thread)

    relations: list[GoalThreadRelation] = []
    seen: set[tuple] = set()

    def add_relation(kind: ThreadRelationKind, left: GoalThreadSummary,
                     right: GoalThreadSummary, evidence: tuple[str, ...]) -> None:
        left, right = sorted((left, right), key=lambda thread: thread.goal_key)
        key = (kind, left.goal_key, right.goal_key, evidence)
        if key in seen:
            return
        evidence_nodes = [event_nodes.get(event_id) for event_id in evidence]
        if any(node is None for node in evidence_nodes):
            return
        seen.add(key)
        relations.append(GoalThreadRelation(
            _stable_id("thread-relation", kind, left.thread_id, right.thread_id, *evidence),
            kind,
            (left.thread_id, right.thread_id),
            (left.goal_key, right.goal_key),
            evidence,
            max(node.revision for node in evidence_nodes if node is not None),
        ))

    # Convergence is an exact shared occurrence referenced by two distinct goals.
    for event_id, linked in sorted(event_threads.items()):
        node = event_nodes[event_id]
        linked = sorted(linked, key=lambda thread: thread.goal_key)
        for index, left in enumerate(linked):
            for right in linked[index + 1:]:
                owners = {left.goal_key[0], right.goal_key[0]}
                if node.known_by is None or not owners.issubset(set(node.known_by)):
                    continue
                add_relation("shared_occurrence", left, right, (event_id,))

    # Divergence is a direct causal fork: one retained source event directly
    # causes two distinct goal-evidence events, with the entire fork jointly known.
    causes_by_child: dict[str, list[tuple[str, set[str]]]] = {}
    for edge in graph.edges:
        if (edge.kind != "recorded_cause" or len(edge.source) != 2
                or len(edge.target) != 2 or edge.source[0] != "event"
                or edge.target[0] != "event" or edge.source not in nodes
                or edge.target not in nodes or edge.known_by is None):
            continue
        causes_by_child.setdefault(edge.target[1], []).append(
            (edge.source[1], set(edge.known_by))
        )

    for index, left in enumerate(threads):
        for right in threads[index + 1:]:
            owners = {left.goal_key[0], right.goal_key[0]}
            for left_event in evidence_by_goal.get(left.goal_key, ()):
                for right_event in evidence_by_goal.get(right.goal_key, ()):
                    if left_event == right_event:
                        continue
                    for left_parent, left_audience in causes_by_child.get(left_event, ()):
                        for right_parent, right_audience in causes_by_child.get(right_event, ()):
                            if (left_parent != right_parent
                                    or not owners.issubset(left_audience)
                                    or not owners.issubset(right_audience)):
                                continue
                            evidence = (left_parent, left_event, right_event)
                            evidence_nodes = [event_nodes.get(event_id) for event_id in evidence]
                            if any(node is None or node.known_by is None
                                   or not owners.issubset(set(node.known_by))
                                   for node in evidence_nodes):
                                continue
                            add_relation("recorded_causal_fork", left, right, evidence)

    return tuple(sorted(
        relations,
        key=lambda relation: (
            -relation.observed_turn, relation.kind,
            relation.goal_keys, relation.evidence_event_ids,
        ),
    )[:MAX_THREAD_RELATIONS])


def director_thread_relation_context(graph: StoryGraphView) -> list[dict]:
    """JSON-safe director-only relation projection; never persisted or actor-scoped."""
    return [{
        "relation_id": relation.relation_id,
        "kind": relation.kind,
        "thread_ids": list(relation.thread_ids),
        "goal_keys": [list(key) for key in relation.goal_keys],
        "evidence_event_ids": list(relation.evidence_event_ids),
        "observed_turn": relation.observed_turn,
    } for relation in summarize_thread_relations(graph)]


def director_persistent_thread_context(state: WorldState) -> list[dict]:
    """Compact director-only view of durable identities and accepted lineage."""
    if state.schema_version != 15:
        return []
    return [{
        "thread_id": item.id,
        "lineage_kind": item.lineage_kind,
        "goal_keys": [[goal.character_id, goal.goal_id] for goal in item.goal_keys],
        "state": item.state,
        "terminal_outcome": item.terminal_outcome,
        "parent_thread_ids": list(item.parent_thread_ids),
        "child_thread_ids": list(item.child_thread_ids),
        "evidence_event_ids": list(item.evidence_event_ids),
        "last_progress_turn": item.last_progress_turn,
        "last_progress_event_id": item.last_progress_event_id,
        "created_turn": item.created_turn,
        "updated_turn": item.updated_turn,
    } for item in sorted(state.story_threads, key=lambda row: (row.created_turn, row.id))]


def _aggregate_thread_state(summaries: tuple[GoalThreadSummary, ...]) -> tuple[str | None, str | None]:
    if not summaries or any(row.condition == "evidence_unavailable" for row in summaries):
        return None, None
    conditions = {row.condition for row in summaries}
    states = {row.lifecycle_state for row in summaries}
    if "resolving" in states:
        return "resolving", None
    if "goal_active" in conditions:
        return ("stalled" if "stalled" in states else "developing"), None
    if "goal_suspended" in conditions:
        return ("stalled" if "stalled" in states else "dormant"), None
    if conditions == {"goal_abandoned"}:
        return "abandoned", "abandoned"
    if conditions == {"goal_failed"}:
        return "failed", "failed"
    if conditions == {"goal_completed"}:
        return "resolved", "completed"
    if conditions.issubset({"goal_completed", "goal_failed", "goal_abandoned"}):
        return "resolved", "mixed"
    return None, None


def _summary_evidence(row: GoalThreadSummary) -> tuple[str, ...]:
    return tuple(dict.fromkeys((
        *row.goal_evidence_ids,
        *(event_id for milestone in row.milestones for event_id in milestone.evidence_ids),
    )))


def _persistent_goal_summary(
    world: WorldDefinition,
    state: WorldState,
    key: tuple[str, str],
    records: list[StoryThreadRecord],
    triggered_events: dict[tuple[str, str], set[str]],
) -> GoalThreadSummary | None:
    """Reconcile durable lifecycle from full F3 state, never the graph display cap.

    The graph remains an intentionally short-window prompt projection. A
    persisted thread's accepted evidence IDs survive event pruning and are
    sufficient to keep its goal identity addressable; current changes still
    require a current F3-accepted effect supplied by the triggered event set.
    """
    owner, goal_id = key
    owners = [character for character in world.world_bible.characters if character.id == owner]
    definitions = [
        goal for character in owners for goal in character.goals if goal.id == goal_id
    ]
    goals = [
        goal for goal in state.npc_goals
        if (goal.character_id, goal.goal_id) == key
    ]
    if len(owners) != 1 or len(definitions) != 1 or len(goals) != 1:
        return None
    goal = goals[0]
    if goal.last_updated_turn > state.turn_index:
        return None

    event_by_id = {event.id: event for event in state.events}
    current_evidence = tuple(sorted({
        event_id for event_id in triggered_events.get(key, ())
        if event_id in event_by_id
        and owner in event_by_id[event_id].known_by_character_ids
        and event_by_id[event_id].turn_index <= state.turn_index
    }))
    historical_evidence = tuple(dict.fromkeys(
        event_id
        for record in records
        if key in {(ref.character_id, ref.goal_id) for ref in record.goal_keys}
        for event_id in record.evidence_event_ids
        if event_id
    ))
    if not historical_evidence and not current_evidence:
        return None

    active_work = False
    blocked_work = False
    plans = [
        plan for plan in state.npc_plans
        if (plan.character_id, plan.goal_id) == key
    ]
    plan_counts = Counter(plan.id for plan in state.npc_plans)
    for plan in plans:
        if (plan_counts[plan.id] != 1
                or plan.created_turn > plan.updated_turn
                or plan.updated_turn > state.turn_index):
            active_work = True
            blocked_work = True
        elif plan.status in {"active", "paused"}:
            active_work = True
            blocked_work = blocked_work or plan.status == "paused"

    tasks = [
        task for task in state.tasks
        if (task.goal_character_id, task.goal_id) == key
    ]
    task_counts = Counter(task.id for task in state.tasks)
    for task in tasks:
        if (task_counts[task.id] != 1
                or task.created_turn > task.updated_turn
                or task.updated_turn > state.turn_index):
            active_work = True
            blocked_work = True
        elif task.status in {"open", "in_progress", "blocked"}:
            active_work = True
            blocked_work = blocked_work or task.status == "blocked"

    # A plan can be abandoned while an already-started physical journey keeps
    # running (F3 deliberately does not cancel in-flight travel). That journey
    # remains accepted work for the plan's goal until its backend arrival event.
    travel_counts = Counter((travel.character_id, travel.plan_id) for travel in state.npc_travel)
    for travel in state.npc_travel:
        if travel.character_id != owner or travel.status != "traveling":
            continue
        matching_plans = [plan for plan in state.npc_plans if plan.id == travel.plan_id]
        if (len(matching_plans) != 1
                or matching_plans[0].character_id != owner
                or travel_counts[(owner, travel.plan_id)] != 1
                or travel.created_turn > state.turn_index
                or travel.arrival_absolute_minute <= travel.departure_absolute_minute):
            # An orphaned or contradictory in-flight journey is not proof that
            # the owner's terminal thread has no remaining work.
            active_work = True
            blocked_work = True
        elif matching_plans[0].goal_id == goal_id:
            active_work = True

    opportunity_states = []
    from app.services import opportunity_rules
    for entity in opportunity_rules.definitions(world):
        component = entity.components.get(opportunity_rules.CONFIG)
        data = component.data if component is not None else None
        if (not isinstance(data, dict)
                or data.get("goal_character_id") != owner
                or data.get("goal_id") != goal_id):
            continue
        try:
            _, spec, _ = opportunity_rules.config_for(world, entity.ref.id)
            opportunity = opportunity_rules.read_record(world, state, entity.ref.id, spec)
            is_open = opportunity is not None and opportunity_rules.is_active(opportunity, state)
        except (ValueError, TypeError, KeyError, AttributeError):
            # An ambiguous or corrupt configured opportunity is not evidence
            # that all work has finished. Fail closed for thread closure.
            active_work = True
            blocked_work = True
            opportunity_states.append((entity.ref.id, "evidence_unavailable"))
            continue
        if is_open:
            active_work = True
            opportunity_states.append((entity.ref.id, "open"))
        elif opportunity is not None:
            opportunity_states.append((entity.ref.id, "closed"))

    conditions = {
        "active": "goal_active",
        "suspended": "goal_suspended",
        "completed": "goal_completed",
        "failed": "goal_failed",
        "abandoned": "goal_abandoned",
    }
    condition = conditions[goal.status]
    if condition in {"goal_completed", "goal_failed", "goal_abandoned"}:
        if active_work:
            lifecycle_state = "resolving"
        else:
            lifecycle_state = {
                "goal_completed": "resolved",
                "goal_failed": "failed",
                "goal_abandoned": "abandoned",
            }[condition]
    elif condition == "goal_suspended":
        lifecycle_state = "stalled" if active_work else "dormant"
    else:
        lifecycle_state = "stalled" if blocked_work else "developing"

    return GoalThreadSummary(
        thread_id=_stable_id("goal-thread", owner, goal_id),
        goal_key=key,
        observed_turn=state.turn_index,
        goal_revision=goal.last_updated_turn,
        condition=condition,
        lifecycle_state=lifecycle_state,
        goal_evidence_ids=tuple(dict.fromkeys((*historical_evidence, *current_evidence))),
        plan_ids=tuple(sorted(plan.id for plan in plans)),
        task_ids=tuple(sorted(task.id for task in tasks)),
        opportunity_states=tuple(sorted(opportunity_states)),
        milestones=(),
        branch_predicates=(),
    )


def persistent_goal_thread_summary(
    world: WorldDefinition,
    state: WorldState,
    character_id: str,
    goal_id: str,
) -> GoalThreadSummary | None:
    """Recompute one durable goal's lifecycle from F3 state without writing it."""
    return _persistent_goal_summary(
        world, state, (character_id, goal_id), list(state.story_threads), {},
    )


def _latest_progress_event(
    goal_keys: tuple[tuple[str, str], ...],
    summaries: dict[tuple[str, str], GoalThreadSummary],
    triggered_events: dict[tuple[str, str], set[str]],
    event_turns: dict[str, int],
) -> tuple[int, str]:
    candidates = set()
    for key in goal_keys:
        row = summaries.get(key)
        if row is not None:
            candidates.update(row.goal_evidence_ids)
        candidates.update(triggered_events.get(key, ()))
    if not candidates:
        return 0, ""
    event_id = max(candidates, key=lambda key: (event_turns.get(key, -1), key))
    return event_turns.get(event_id, 0), event_id


def reconcile_persistent_story_threads(
    world: WorldDefinition,
    previous_state: WorldState,
    final_state: WorldState,
    delta: StateDelta,
    receipts: tuple,
    primary_event_ids: frozenset[str],
    accepted_event_ids: frozenset[str],
) -> tuple[tuple[StoryThreadRecord, ...], tuple[str, ...]]:
    """Persist bounded thread lifecycle and lineage from current F3-accepted facts.

    Goal identities are stable roots. A shared accepted occurrence may merge
    two active leaves; a later jointly-known direct causal fork may split only
    that exact merged parent. Closure/abandonment is reconstructed from
    authoritative goal, plan, task and opportunity state. No old relation is
    backfilled after migration or reconstructed after its source was pruned.
    """
    from app.services.accepted_effects import accepted_effect_links

    if final_state.turn_index != previous_state.turn_index + 1:
        return tuple(final_state.story_threads), ()
    links = accepted_effect_links(
        previous_state, final_state, delta, receipts, primary_event_ids,
    )
    final_graph = build_story_graph(world, final_state)
    previous_graph = build_story_graph(world, previous_state)
    previous_relation_ids = {
        row.relation_id for row in summarize_thread_relations(previous_graph)
    }
    new_relations = tuple(
        row for row in summarize_thread_relations(final_graph)
        if row.relation_id not in previous_relation_ids
    )
    event_turns = {event.id: event.turn_index for event in final_state.events}
    triggered_events: dict[tuple[str, str], set[str]] = {}
    triggered_goals: set[tuple[str, str]] = set()

    for link in links:
        if link.goal_key is not None and link.is_final_record:
            triggered_goals.add(link.goal_key)
            triggered_events.setdefault(link.goal_key, set()).add(link.event_id)

    memberships = {
        edge.source: edge.target[1:]
        for edge in final_graph.edges
        if edge.kind == "belongs_to_goal" and len(edge.target) == 3 and edge.target[0] == "goal"
    }
    lifecycle_kinds = {
        "record_reference", "opportunity_opened", "opportunity_claimed_by_player",
        "opportunity_claimed_by_npc", "opportunity_declined_by_player", "opportunity_expired",
    }
    for edge in final_graph.edges:
        if (edge.kind not in lifecycle_kinds or len(edge.source) != 2
                or edge.source[0] != "event" or edge.source[1] not in accepted_event_ids):
            continue
        if len(edge.target) == 3 and edge.target[0] == "goal":
            key = (edge.target[1], edge.target[2])
        else:
            key = memberships.get(edge.target)
        if key is not None:
            triggered_goals.add(key)
            triggered_events.setdefault(key, set()).add(edge.source[1])

    # Opportunity settlement is authoritative even when its goal or slot is
    # omitted from the director's display cap. Reuse the same record/occurrence
    # validation over the bounded retained ledger, without expanding the prompt.
    retained = {row.event_id: row for row in retained_event_semantics(world, final_state)}
    for key, opportunities in _opportunity_graph_records(
        world, final_state, retained, display_limit=False,
    ).items():
        for _, refs in opportunities:
            for _, event_id, revision, _ in refs:
                if event_id in accepted_event_ids and revision == final_state.turn_index:
                    triggered_goals.add(key)
                    triggered_events.setdefault(key, set()).add(event_id)

    records = list(final_state.story_threads)
    warnings: list[str] = []
    by_id = {item.id: item for item in records}
    previous_by_id = {item.id: item for item in previous_state.story_threads}
    terminal_states = {"resolved", "failed", "abandoned", "merged", "split"}
    accepted_goal_update_events = {
        (link.goal_key, link.event_id)
        for link in links
        if link.kind == "npc_goal_update" and link.is_final_record and link.goal_key is not None
    }

    def summaries_for(keys):
        rows = tuple(
            _persistent_goal_summary(world, final_state, key, records, triggered_events)
            for key in keys
        )
        if any(row is None for row in rows):
            return ()
        return tuple(row for row in rows if row is not None)

    def active_leaf_for_goal(key):
        rows = [item for item in records
                if key in {(goal.character_id, goal.goal_id) for goal in item.goal_keys}
                and item.state not in {"merged", "split"}]
        return rows[0] if len(rows) == 1 else None

    # Seed a root only when this turn contains a current accepted effect for
    # the exact goal; never backfill legacy event history after migration.
    for key in sorted(triggered_goals):
        row = _persistent_goal_summary(world, final_state, key, records, triggered_events)
        if row is None:
            continue
        if any(key in {(goal.character_id, goal.goal_id) for goal in item.goal_keys}
               for item in records):
            continue
        if len(records) >= MAX_STORY_THREAD_RECORDS:
            warnings.append("持久剧情线程达到容量上限，本回合未创建新的根线程。")
            continue
        progress_turn, progress_event = _latest_progress_event(
            (key,), {key: row}, triggered_events, event_turns,
        )
        record = StoryThreadRecord(
            id=row.thread_id,
            lineage_kind="goal",
            goal_keys=[StoryThreadGoalRef(character_id=key[0], goal_id=key[1])],
            state=row.lifecycle_state,
            terminal_outcome=(
                "completed" if row.condition == "goal_completed" and row.lifecycle_state == "resolved"
                else "failed" if row.lifecycle_state == "failed"
                else "abandoned" if row.lifecycle_state == "abandoned"
                else None
            ),
            evidence_event_ids=list(_summary_evidence(row)[-16:]),
            last_progress_turn=progress_turn,
            last_progress_event_id=progress_event,
            created_turn=final_state.turn_index,
            updated_turn=final_state.turn_index,
        )
        records.append(record)
        by_id[record.id] = record

    # Update active leaves only when an accepted effect changed one of their
    # member goal/work/opportunity records in this invocation.
    for index, record in enumerate(tuple(records)):
        if record.state in terminal_states:
            continue
        keys = tuple((goal.character_id, goal.goal_id) for goal in record.goal_keys)
        if not set(keys).intersection(triggered_goals):
            continue
        rows = summaries_for(keys)
        if not rows:
            continue
        state, outcome = _aggregate_thread_state(rows)
        if state is None:
            continue
        summary_map = {row.goal_key: row for row in rows}
        progress_turn, progress_event = _latest_progress_event(
            keys, summary_map, triggered_events, event_turns,
        )
        updated = record.model_copy(update={
            "state": state,
            "terminal_outcome": outcome,
            "last_progress_turn": max(record.last_progress_turn, progress_turn),
            "last_progress_event_id": progress_event or record.last_progress_event_id,
            "updated_turn": final_state.turn_index,
        })
        records[index] = updated
        by_id[updated.id] = updated

    # Merge only a newly formed shared occurrence between two one-goal active
    # leaves. Nested or ambiguous merges remain ordinary read-only relations.
    for relation in new_relations:
        if (relation.kind != "shared_occurrence" or len(relation.goal_keys) != 2
                or not set(relation.goal_keys).intersection(triggered_goals)
                or len({owner for owner, _ in relation.goal_keys}) != 2
                or len(relation.evidence_event_ids) != 1):
            continue
        shared_id = relation.evidence_event_ids[0]
        # A relation becoming visible is not enough: the shared anchor itself
        # and both owner-qualified goal references must be accepted this turn.
        if (shared_id not in accepted_event_ids
                or any((key, shared_id) not in accepted_goal_update_events
                       for key in relation.goal_keys)):
            continue
        parents = [active_leaf_for_goal(key) for key in relation.goal_keys]
        if any(parent is None or parent.state in terminal_states for parent in parents):
            continue
        if any(len(parent.goal_keys) != 1
               or (parent.goal_keys[0].character_id, parent.goal_keys[0].goal_id) != key
               for parent, key in zip(parents, relation.goal_keys)):
            continue
        parent_ids = tuple(sorted(parent.id for parent in parents if parent is not None))
        if len(parent_ids) != 2 or parent_ids[0] == parent_ids[1]:
            continue
        child_id = _stable_id("story-thread-merge", *parent_ids, *relation.evidence_event_ids)
        if child_id in by_id:
            continue
        rows = summaries_for(relation.goal_keys)
        if not rows:
            continue
        merged_state, outcome = _aggregate_thread_state(rows)
        shared_event = next((event for event in final_state.events if event.id == shared_id), None)
        if (merged_state is None or shared_id not in event_turns or shared_event is None
                or not {owner for owner, _ in relation.goal_keys}.issubset(
                    set(shared_event.known_by_character_ids))):
            continue
        if len(records) >= MAX_STORY_THREAD_RECORDS:
            warnings.append("持久剧情线程达到容量上限，本回合未记录合并谱系。")
            continue
        for parent_id in parent_ids:
            parent = by_id[parent_id]
            updated_parent = parent.model_copy(update={
                "state": "merged", "terminal_outcome": None,
                "child_thread_ids": sorted(set((*parent.child_thread_ids, child_id))),
                "updated_turn": final_state.turn_index,
            })
            records[records.index(parent)] = updated_parent
            by_id[parent_id] = updated_parent
        summary_map = {row.goal_key: row for row in rows}
        progress_turn, progress_event = _latest_progress_event(
            relation.goal_keys, summary_map, triggered_events, event_turns,
        )
        merged = StoryThreadRecord(
            id=child_id,
            lineage_kind="merge",
            goal_keys=[StoryThreadGoalRef(character_id=key[0], goal_id=key[1])
                       for key in relation.goal_keys],
            state=merged_state,
            terminal_outcome=outcome,
            parent_thread_ids=list(parent_ids),
            evidence_event_ids=list(relation.evidence_event_ids),
            last_progress_turn=max(progress_turn, relation.observed_turn),
            last_progress_event_id=progress_event or shared_id,
            created_turn=final_state.turn_index,
            updated_turn=final_state.turn_index,
        )
        records.append(merged)
        by_id[child_id] = merged

    # Split only a persisted merged leaf whose own shared anchor directly
    # causes two new, jointly-known goal-evidence events this turn.
    for relation in new_relations:
        if relation.kind != "recorded_causal_fork" or len(relation.evidence_event_ids) != 3:
            continue
        source_id, left_event_id, right_event_id = relation.evidence_event_ids
        parents = [
            item for item in records
            if item.id in previous_by_id
            and previous_by_id[item.id].lineage_kind == "merge"
            and previous_by_id[item.id].state not in terminal_states
            and item.lineage_kind == "merge" and item.state not in terminal_states
            and {(goal.character_id, goal.goal_id) for goal in item.goal_keys} == set(relation.goal_keys)
            and source_id in item.evidence_event_ids
        ]
        if len(parents) != 1:
            continue
        parent = parents[0]
        if any(active_leaf_for_goal(key) is None
               or active_leaf_for_goal(key).id != parent.id for key in relation.goal_keys):
            continue
        goal_links = {
            key: [link for link in links if link.kind == "npc_goal_update"
                  and link.goal_key == key and link.is_final_record]
            for key in relation.goal_keys
        }
        if (not any(link.event_id == left_event_id for link in goal_links[relation.goal_keys[0]])
                or not any(link.event_id == right_event_id for link in goal_links[relation.goal_keys[1]])
                or any(event_id not in accepted_event_ids for event_id in (left_event_id, right_event_id))):
            continue
        if len(records) + 2 > MAX_STORY_THREAD_RECORDS:
            warnings.append("持久剧情线程达到容量上限，本回合未记录分裂谱系。")
            continue
        child_ids = []
        for key, child_event_id in zip(relation.goal_keys, (left_event_id, right_event_id)):
            child_id = _stable_id(
                "story-thread-split", parent.id, key[0], key[1], source_id, child_event_id,
            )
            if child_id in by_id:
                child_ids.append(child_id)
                continue
            rows = summaries_for((key,))
            if not rows:
                child_ids = []
                break
            row = rows[0]
            progress_turn, progress_event = _latest_progress_event(
                (key,), {key: row}, triggered_events, event_turns,
            )
            child = StoryThreadRecord(
                id=child_id,
                lineage_kind="split",
                goal_keys=[StoryThreadGoalRef(character_id=key[0], goal_id=key[1])],
                state=row.lifecycle_state,
                terminal_outcome=(
                    "completed" if row.condition == "goal_completed" and row.lifecycle_state == "resolved"
                    else "failed" if row.lifecycle_state == "failed"
                    else "abandoned" if row.lifecycle_state == "abandoned"
                    else None
                ),
                parent_thread_ids=[parent.id],
                evidence_event_ids=[source_id, child_event_id],
                last_progress_turn=max(progress_turn, event_turns.get(child_event_id, final_state.turn_index)),
                last_progress_event_id=child_event_id or progress_event,
                created_turn=final_state.turn_index,
                updated_turn=final_state.turn_index,
            )
            records.append(child)
            by_id[child_id] = child
            child_ids.append(child_id)
        if len(child_ids) != 2:
            continue
        updated_parent = parent.model_copy(update={
            "state": "split", "terminal_outcome": None,
            "child_thread_ids": sorted(set((*parent.child_thread_ids, *child_ids))),
            "updated_turn": final_state.turn_index,
        })
        records[records.index(parent)] = updated_parent
        by_id[parent.id] = updated_parent

    return tuple(records), tuple(dict.fromkeys(warnings))
