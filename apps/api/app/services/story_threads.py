"""F7-E03-D: bounded goal-thread lifecycle, milestones and branch predicates.

All summaries are reconstructed from the existing accepted snapshot and the
bounded E03-A graph. They are director-only projections, not persisted state,
new occurrences, player preferences, thread closure or global endings.
"""
from collections import Counter
from dataclasses import dataclass
from hashlib import sha256
from typing import Literal

from app.services.story_graph import GRAPH_VERSION, StoryGraphView

Condition = Literal["goal_active", "goal_suspended", "goal_completed",
                    "goal_failed", "evidence_unavailable"]
LifecycleState = Literal["developing", "stalled", "dormant", "resolving",
                         "goal_terminal", "evidence_unavailable"]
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
    if graph.version != GRAPH_VERSION or graph.state_schema_version != 13:
        return ()
    counts = Counter(n.key for n in graph.nodes)
    nodes = {n.key: n for n in graph.nodes if counts[n.key] == 1
             and n.revision <= graph.turn_index}
    edges = {(e.kind, e.source, e.target) for e in graph.edges
             if e.source in nodes and e.target in nodes}
    conditions = {"active": "goal_active", "suspended": "goal_suspended",
                  "completed": "goal_completed", "failed": "goal_failed"}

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
                       or any(node.status in {"open", "in_progress", "blocked"} for node in task_nodes))
        blocked_work = (any(node.status == "paused" for node in plan_nodes)
                        or any(node.status == "blocked" for node in task_nodes))
        if condition == "evidence_unavailable":
            lifecycle_state = "evidence_unavailable"
        elif goal.status in {"completed", "failed"}:
            lifecycle_state = "resolving" if active_work else "goal_terminal"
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

        if condition in {"goal_completed", "goal_failed"}:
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
            elif lifecycle_state == "goal_terminal":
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
