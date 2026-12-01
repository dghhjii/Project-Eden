"""F7-E03-B: bounded, reconstructible director goal-thread summaries.

Only E03-A graph records are consumed. No invocation-local observations,
historical receipts, independent lifecycle, or state mutation authority.
"""
from collections import Counter
from dataclasses import dataclass
from typing import Literal

from app.services.story_graph import GRAPH_VERSION, StoryGraphView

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


def summarize_goal_threads(graph: StoryGraphView) -> tuple[GoalThreadSummary, ...]:
    """Group current evidence and records by explicit E03-A goal membership.

    Goal condition requires the goal's own retained owner-known reference.
    A plan or task cannot substitute for it. This is not a closure, ending,
    fresh occurrence, or historical E02 pattern; missing evidence is unknown.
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
        summaries.append(GoalThreadSummary(
            (owner, goal_id), graph.turn_index, goal.revision, condition,
            evidence, members(root, "plan"), members(root, "task"),
        ))
    return tuple(summaries)


def director_thread_context(graph: StoryGraphView) -> list[dict]:
    """Actual primary prompt consumer; grouped explicit associations only.

    IDs refer to the same bounded graph in the prompt, not new facts.
    No persisted or restored E02 pattern is passed to a model.
    """
    return [{"goal_key": t.goal_key, "goal_revision": t.goal_revision,
             "condition": t.condition, "goal_evidence_ids": t.goal_evidence_ids,
             "plan_ids": t.plan_ids, "task_ids": t.task_ids}
            for t in summarize_goal_threads(graph)]
