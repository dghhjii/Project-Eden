"""F7-E03-B: bounded goal-thread summaries, not an independent lifecycle.

The snapshot summary is reconstructible. Fresh E02 observations are attached
only by the current invocation, never inferred from a restored snapshot.
All data here is director-internal and has no state mutation authority.
"""
from collections import Counter
from dataclasses import dataclass
from typing import Literal

from app.services.story_graph import GRAPH_VERSION, StoryGraphView
from app.services.story_patterns import GoalExecutionObstruction, JointTaskProgress, StoryPattern

Condition = Literal["goal_active", "goal_suspended", "goal_completed",
                    "goal_failed", "evidence_unavailable"]


@dataclass(frozen=True)
class GoalThreadSummary:
    goal_key: tuple[str, str]
    observed_turn: int
    goal_revision: int
    condition: Condition
    goal_evidence_ids: tuple[str, ...]
    plan_ids: tuple[str, ...]
    task_ids: tuple[str, ...]
    current_patterns: tuple[StoryPattern, ...] = ()


def summarize_goal_threads(
    graph: StoryGraphView, patterns: tuple[StoryPattern, ...] = (),
) -> tuple[GoalThreadSummary, ...]:
    """Consume the trusted E03-A graph and same-invocation E02 observations.

    A condition denotes the evidenced current goal record, not an ending,
    a persistent thread transition, or a fresh occurrence. Missing graph
    endpoints/edges fail closed; do not expand the window or guess history.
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
    # Duplicate observations of the same event/record identity are ambiguous.
    identities = Counter((p.kind, p.event_id, p.goal_key, p.plan_id, p.task_id)
                         for p in patterns)
    summaries = []
    for root, goal in nodes.items():
        if root[0] != "goal" or len(root) != 3:
            continue
        owner, goal_id = root[1:]
        evidence = tuple(sorted(key[1] for key, event in nodes.items()
            if key[0] == "event" and event.revision <= goal.revision
            and event.known_by is not None and owner in event.known_by
            and ("record_reference", key, root) in edges))
        condition = conditions.get(goal.status, "evidence_unavailable") if evidence else "evidence_unavailable"
        plan_ids = tuple(sorted(key[1] for key in nodes if key[0] == "plan"
                                and ("belongs_to_goal", key, root) in edges))
        task_ids = tuple(sorted(key[1] for key in nodes if key[0] == "task"
                                and ("belongs_to_goal", key, root) in edges))
        attached = []
        for pattern in patterns:
            identity = (pattern.kind, pattern.event_id, pattern.goal_key,
                        pattern.plan_id, pattern.task_id)
            if (identities[identity] != 1 or pattern.turn_index != graph.turn_index
                    or pattern.goal_key != (owner, goal_id) or pattern.actor_id != owner
                    or pattern.plan_id not in plan_ids or pattern.task_id not in task_ids):
                continue
            event_key = ("event", pattern.event_id)
            plan_key = ("plan", pattern.plan_id)
            task_key = ("task", pattern.task_id)
            event = nodes.get(event_key)
            if (event is None or event.revision != graph.turn_index
                    or event.known_by is None or owner not in event.known_by
                    or nodes[plan_key].revision != graph.turn_index
                    or nodes[task_key].revision != graph.turn_index
                    or ("record_reference", event_key, plan_key) not in edges
                    or ("record_reference", event_key, task_key) not in edges):
                continue
            if isinstance(pattern, JointTaskProgress):
                anchor = ("event", pattern.evidence_event_id)
                if (pattern.kind != "joint_task_progress" or pattern.target_id == owner
                        or pattern.target_id not in event.known_by
                        or nodes[task_key].status not in {"in_progress", "completed"}
                        or nodes[task_key].progress != pattern.after_progress
                        or not 0 <= pattern.before_progress < pattern.after_progress <= 100):
                    continue
            elif isinstance(pattern, GoalExecutionObstruction):
                anchor = ("event", pattern.anchor_event_id)
                if (pattern.kind != "goal_execution_obstruction" or goal.status != "active"
                        or nodes[plan_key].status != "paused" or nodes[task_key].status != "blocked"
                        or nodes[task_key].progress != pattern.unchanged_progress):
                    continue
            else:
                continue
            if not any(e.kind == "recorded_cause" and e.source == anchor
                       and e.target == event_key and e.known_by is not None
                       and owner in e.known_by for e in graph.edges):
                continue
            if anchor not in nodes:
                continue
            attached.append(pattern)
        summaries.append(GoalThreadSummary(
            (owner, goal_id), graph.turn_index, goal.revision, condition,
            evidence, plan_ids, task_ids,
            tuple(sorted(attached, key=lambda p: (p.kind, p.event_id, p.plan_id, p.task_id))),
        ))
    return tuple(summaries)


def director_thread_context(graph: StoryGraphView) -> list[dict]:
    """Snapshot-only prompt consumer. No prior E02 observation is replayed."""
    return [{"goal_key": t.goal_key, "goal_revision": t.goal_revision,
             "condition": t.condition, "goal_evidence_ids": t.goal_evidence_ids}
            for t in summarize_goal_threads(graph)]
