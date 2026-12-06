"""N11 bounded multi-event relations derived from F3-accepted shared goal effects.

Cause edges remain exact event evidence. Reinforce/inhibit records are created
only when a newly accepted, directly caused event changes the same canonical
NPC goal record. F3 recomputes and owns the durable bounded projection.
"""
from __future__ import annotations

from hashlib import sha256

from app.schemas import NplEventRelationRecord, WorldDefinition, WorldState
from app.services.accepted_effects import accepted_effect_links
from app.services.event_semantics import retained_event_semantics

MAX_NPL_EVENT_RELATIONS = 256
MAX_NPL_EVENT_RELATIONS_PER_THREAD = 16


def _direction(before, after) -> str | None:
    progress_direction = (
        1 if after.progress > before.progress else
        -1 if after.progress < before.progress else 0
    )
    positive_status = {
        ("suspended", "active"), ("active", "completed"),
        ("suspended", "completed"),
    }
    negative_status = {
        ("active", "suspended"), ("active", "failed"),
        ("active", "abandoned"), ("suspended", "failed"),
        ("suspended", "abandoned"),
    }
    pair = (before.status, after.status)
    status_direction = 1 if pair in positive_status else -1 if pair in negative_status else 0
    if progress_direction and status_direction and progress_direction != status_direction:
        return None
    direction = progress_direction or status_direction
    return "reinforce" if direction > 0 else "inhibit" if direction < 0 else None


def _relation_id(thread_id, kind, goal_key, source_id, target_id):
    material = "\\0".join((thread_id, kind, *goal_key, source_id, target_id))
    return "npl-event-relation-" + sha256(material.encode("utf-8")).hexdigest()[:24]


def reconcile_event_relations(
    world: WorldDefinition,
    previous_state: WorldState,
    candidate_state: WorldState,
    delta,
    receipts: tuple,
    primary_event_ids: frozenset[str],
    accepted_event_ids: frozenset[str],
) -> tuple[NplEventRelationRecord, ...]:
    """Build the only permitted new N11 relation records for this F3 turn.

    Existing relations survive only while both exact source events and the
    canonical F7 thread remain in their bounded ledgers. Per-thread and global
    caps evict the oldest relation deterministically; no pruned fact is rebuilt.
    """
    if candidate_state.turn_index != previous_state.turn_index + 1:
        return tuple(previous_state.npl_event_relations)

    retained_event_ids = {event.id for event in candidate_state.events}
    retained_thread_ids = {thread.id for thread in candidate_state.story_threads}
    records = {
        row.id: row for row in previous_state.npl_event_relations
        if row.source_event_id in retained_event_ids
        and row.target_event_id in retained_event_ids
        and row.thread_id in retained_thread_ids
    }
    previous_goals = {
        (row.character_id, row.goal_id): row for row in previous_state.npc_goals
    }
    final_goals = {
        (row.character_id, row.goal_id): row for row in candidate_state.npc_goals
    }
    events = {event.id: event for event in candidate_state.events}
    prior_event_ids = {event.id for event in previous_state.events}
    semantics = {row.event_id: row for row in retained_event_semantics(world, candidate_state)}
    prior_live_goals = {
        (goal.character_id, goal.goal_id)
        for thread in previous_state.story_threads
        if thread.state not in {"resolved", "failed", "abandoned", "merged", "split"}
        for goal in thread.goal_keys
    }
    threads_by_goal = {}
    for thread in candidate_state.story_threads:
        if thread.state in {"merged", "split"}:
            continue
        for goal in thread.goal_keys:
            threads_by_goal.setdefault((goal.character_id, goal.goal_id), []).append(thread)

    links = accepted_effect_links(
        previous_state, candidate_state, delta, receipts, primary_event_ids,
    )
    for link in links:
        if (link.kind != "npc_goal_update" or not link.is_final_record
                or link.goal_key is None or link.event_id not in accepted_event_ids
                or link.event_id in prior_event_ids):
            continue
        key = link.goal_key
        if key not in prior_live_goals:
            continue
        before, after = previous_goals.get(key), final_goals.get(key)
        target = events.get(link.event_id)
        if (before is None or after is None or target is None
                or target.turn_index != candidate_state.turn_index):
            continue
        kind = _direction(before, after)
        if kind is None:
            continue
        source_id = before.last_event_id
        source = events.get(source_id)
        target_semantics = semantics.get(link.event_id)
        if (not source_id or source_id not in prior_event_ids or source is None
                or source_id == link.event_id or target_semantics is None
                or source_id not in {edge.source_event_id for edge in target_semantics.causal_links}
                or key[0] not in source.known_by_character_ids
                or key[0] not in target.known_by_character_ids
                or key[0] not in target.participant_character_ids):
            continue
        thread_rows = threads_by_goal.get(key, ())
        if len(thread_rows) != 1:
            continue
        thread = thread_rows[0]
        row = NplEventRelationRecord(
            id=_relation_id(thread.id, kind, key, source_id, link.event_id),
            thread_id=thread.id,
            goal={"character_id": key[0], "goal_id": key[1]},
            kind=kind,
            source_event_id=source_id,
            target_event_id=link.event_id,
            progress_before=before.progress,
            progress_after=after.progress,
            status_before=before.status,
            status_after=after.status,
            created_turn=candidate_state.turn_index,
        )
        prior = records.get(row.id)
        if prior is not None and prior != row:
            raise ValueError("N11 deterministic relation identity collision")
        records[row.id] = row

    ordered = sorted(records.values(), key=lambda row: (row.created_turn, row.id))
    per_thread = {}
    for row in ordered:
        per_thread.setdefault(row.thread_id, []).append(row)
    bounded = [
        row for rows in per_thread.values()
        for row in rows[-MAX_NPL_EVENT_RELATIONS_PER_THREAD:]
    ]
    bounded.sort(key=lambda row: (row.created_turn, row.id))
    return tuple(bounded[-MAX_NPL_EVENT_RELATIONS:])


def validate_event_relation_transition(
    world: WorldDefinition,
    previous_state: WorldState,
    candidate_state: WorldState,
    delta,
    receipts: tuple,
    primary_event_ids: frozenset[str],
    accepted_event_ids: frozenset[str],
) -> None:
    """F3 compares the submitted ledger with a deterministic recomputation."""
    expected = reconcile_event_relations(
        world, previous_state, candidate_state, delta, receipts,
        primary_event_ids, accepted_event_ids,
    )
    if candidate_state.npl_event_relations != list(expected):
        raise ValueError("N11 event relation ledger differs from F3 accepted shared-state evidence")


def director_event_relation_context(graph, state: WorldState) -> list[dict]:
    """Bounded director-only view of cause/effect and verified F7 lineage."""
    rows = []
    nodes = {node.key[1]: node for node in graph.nodes
             if len(node.key) == 2 and node.key[0] == "event"}
    for edge in graph.edges:
        if (edge.kind != "recorded_cause" or len(edge.source) != 2
                or len(edge.target) != 2 or edge.source[1] not in nodes
                or edge.target[1] not in nodes or not edge.known_by):
            continue
        rows.append({
            "relation_id": f"cause:{edge.source[1]}:{edge.target[1]}",
            "kind": "cause",
            "source_event_id": edge.source[1],
            "target_event_id": edge.target[1],
            "known_by_character_ids": list(edge.known_by),
            "observed_turn": nodes[edge.target[1]].revision,
        })
    event_ids = {event.id for event in state.events}
    thread_ids = {thread.id for thread in state.story_threads}
    goals = {(goal.character_id, goal.goal_id): goal for goal in state.npc_goals}
    for relation in state.npl_event_relations:
        goal = goals.get((relation.goal.character_id, relation.goal.goal_id))
        if (relation.thread_id not in thread_ids
                or relation.source_event_id not in event_ids
                or relation.target_event_id not in event_ids
                or goal is None or goal.last_event_id != relation.target_event_id
                or goal.progress != relation.progress_after
                or goal.status != relation.status_after):
            continue
        rows.append({
            "relation_id": relation.id,
            "kind": relation.kind,
            "thread_id": relation.thread_id,
            "goal_key": [relation.goal.character_id, relation.goal.goal_id],
            "source_event_id": relation.source_event_id,
            "target_event_id": relation.target_event_id,
            "progress_before": relation.progress_before,
            "progress_after": relation.progress_after,
            "status_before": relation.status_before,
            "status_after": relation.status_after,
            "observed_turn": relation.created_turn,
        })
    by_id = {thread.id: thread for thread in state.story_threads}
    for thread in state.story_threads:
        if thread.lineage_kind not in {"merge", "split"}:
            continue
        for parent_id in thread.parent_thread_ids:
            if parent_id in by_id:
                rows.append({
                    "relation_id": f"lineage:{parent_id}:{thread.id}",
                    "kind": thread.lineage_kind,
                    "source_thread_id": parent_id,
                    "target_thread_id": thread.id,
                    "goal_keys": [[goal.character_id, goal.goal_id] for goal in thread.goal_keys],
                    "evidence_event_ids": list(thread.evidence_event_ids),
                    "observed_turn": thread.created_turn,
                })
    return sorted(rows, key=lambda row: (row["observed_turn"], row["kind"], row["relation_id"]))[-32:]
