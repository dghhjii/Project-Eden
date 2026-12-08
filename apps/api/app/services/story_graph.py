"""F7-E03: bounded derived graph over WorldState and retained accepted semantics.

The graph cannot reconstruct invocation receipts, E02 observations or pruned
history. Durable thread identities and lineage live separately in WorldState;
record-reference edges are not causal claims or new accepted occurrences.
"""
from collections import Counter
from dataclasses import dataclass, replace
from typing import Literal

from app.schemas import WorldDefinition, WorldState
from app.services.state_transition import (
    CURRENT_WORLD_STATE_SCHEMA_VERSION, STORY_THREAD_SCHEMA_VERSION,
)

# Goal/plan/task graph nodes require the v13 accepted-event reference contract;
# durable thread records begin at STORY_THREAD_SCHEMA_VERSION. Both projections
# must stay closed to snapshots newer than this build can validate.
GRAPH_SCHEMA_FLOOR = 13
from app.services.actor_evidence import eligible_retained_events
from app.services.event_semantics import retained_event_semantics

GRAPH_VERSION = 4
MAX_RECENT_EVENTS = 8
MAX_GOALS = 4
MAX_PLANS_PER_GOAL = 2
MAX_TASKS_PER_GOAL = 2
MAX_OPPORTUNITIES_PER_GOAL = 2
MAX_EVIDENCE_PER_RECORD = 2
NodeKey = tuple[str, ...]


@dataclass(frozen=True)
class GraphNode:
    key: NodeKey
    revision: int
    status: str | None = None
    progress: int | None = None
    game_clock: tuple[int, int] | None = None
    # None means director-only; empty means no known character.
    known_by: tuple[str, ...] | None = None


@dataclass(frozen=True)
class GraphEdge:
    kind: Literal["recorded_cause", "record_reference", "belongs_to_goal",
                  "opportunity_opened", "opportunity_claimed_by_player",
                  "opportunity_claimed_by_npc", "opportunity_declined_by_player",
                  "opportunity_expired", "opportunity_closed", "configured_anchor_goal"]
    source: NodeKey
    target: NodeKey
    known_by: tuple[str, ...] | None = None


@dataclass(frozen=True)
class StoryGraphView:
    version: int
    state_schema_version: int
    turn_index: int
    game_clock: tuple[int, int]
    nodes: tuple[GraphNode, ...]
    edges: tuple[GraphEdge, ...]


def recent_event_window(state: WorldState):
    """Same existing primary prompt window; no additional history fetch."""
    return tuple(reversed(sorted(eligible_retained_events(state),
        key=lambda e: (e.day_index, e.minute_of_day, e.turn_index),
        reverse=True)[:MAX_RECENT_EVENTS]))


def _valid_id(value, limit=64):
    return isinstance(value, str) and 0 < len(value) <= limit and value == value.strip()


def _opportunity_graph_records(world: WorldDefinition, state: WorldState, events, *, display_limit=True):
    """Return validated lifecycle occurrences attached to configured goals.

    This narrow projection may read only exact occurrences validated by the
    existing F3 opportunity record from the current WorldState.events retention
    (max 200). It does not widen generic event/cause edges or recent-event
    semantics. Pruned outcomes stay unknown.
    """
    from app.services.opportunity_rules import (
        config_for, definitions, decline_rule_id, declined_turn, event_id as opening_event_id,
        expired_turn, expiry_event_id, is_active, npc_claim_event_id, npc_claimed_turn, closed_turn,
        opening_audience, player_declined_turn, protagonist, read_record, rule_id,
    )

    player = protagonist(world)
    if player is None:
        return {}
    goal_counts = Counter((goal.character_id, goal.goal_id) for goal in state.npc_goals)
    raw_events = {event.id: event for event in state.events}
    grouped = {}
    for entity in definitions(world):
        key = entity.ref.id
        try:
            _, spec, _ = config_for(world, key)
            goal_key = (spec.goal_character_id, spec.goal_id)
            if goal_counts[goal_key] != 1:
                continue
            record = read_record(world, state, key, spec)
            if record is None:
                continue

            refs = []

            def add(kind, occurrence_id, audience, revision, *, allow_raw=False):
                semantic = events.get(occurrence_id)
                if semantic is not None:
                    if (semantic.turn_index != revision
                            or not set(audience).issubset(semantic.known_by_character_ids)):
                        return
                    refs.append((kind, occurrence_id, semantic.turn_index,
                                 semantic.known_by_character_ids))
                    return
                # Raw fallback is restricted to exact lifecycle occurrences
                # already validated by read_record. It is not a generic event
                # fallback and cannot expose the event as recent-event semantics.
                if not allow_raw:
                    return
                raw = raw_events.get(occurrence_id)
                if (raw is None or raw.turn_index != revision
                        or not set(audience).issubset(raw.known_by_character_ids)):
                    return
                if kind == "opportunity_expired" and expired_turn(record) is None:
                    return
                refs.append((kind, occurrence_id, raw.turn_index,
                             tuple(sorted(raw.known_by_character_ids))))

            audience = opening_audience(world, spec)
            add("opportunity_opened", opening_event_id(key, record.opened_turn),
                audience, record.opened_turn)
            if record.claimed_turn is not None:
                add("opportunity_claimed_by_player",
                    f"turn-{record.claimed_turn}-rule-{rule_id(key)}",
                    (player.id,), record.claimed_turn)

            declined_turns = {declined_turn(record), player_declined_turn(record)}
            for turn in sorted(t for t in declined_turns if t is not None):
                add("opportunity_declined_by_player",
                    f"turn-{turn}-rule-{decline_rule_id(key)}",
                    (player.id,), turn,
                    allow_raw=(player_declined_turn(record) == turn))

            npc_turn = npc_claimed_turn(record)
            if npc_turn is not None:
                add("opportunity_claimed_by_npc", npc_claim_event_id(key, npc_turn),
                    audience, npc_turn)
            expiry = expired_turn(record)
            if expiry is not None:
                # Only V5's accepted ExpiredOpportunityRecord is a terminal
                # expiry outcome. V1/V2 clock inactivity remains unknown.
                add("opportunity_expired", expiry_event_id(key, expiry),
                    audience, expiry, allow_raw=True)

            closure = closed_turn(record)
            if closure is not None:
                add("opportunity_closed", record.close_receipt_id, audience, closure, allow_raw=True)

            unique = {}
            for ref in refs:
                unique[(ref[0], ref[1], ref[2])] = ref
            refs = sorted(unique.values(), key=lambda ref: (ref[2], ref[0], ref[1]))
            if not refs:
                # The accepted opportunity record may outlive its event evidence.
                # Preserve only an explicit unknown marker; never infer a branch.
                revisions = [record.opened_turn]
                revisions.extend(turn for turn in (
                    record.claimed_turn, npc_turn, expiry, closure, *declined_turns
                ) if turn is not None)
                node = GraphNode(("opportunity", key), max(revisions), "evidence_unavailable")
                grouped.setdefault(goal_key, []).append((node, ()))
                continue

            if record.claimed_turn is not None:
                status = "claimed_by_player"
            elif npc_turn is not None:
                status = "claimed_by_npc"
            elif expiry is not None:
                status = "expired"
            elif closure is not None:
                status = "closed"
            elif any(turn is not None for turn in declined_turns):
                status = "declined"
            elif is_active(record, state):
                status = "open"
            else:
                status = "inactive_unsettled"

            required_edge = {
                "claimed_by_player": "opportunity_claimed_by_player",
                "claimed_by_npc": "opportunity_claimed_by_npc",
                "declined": "opportunity_declined_by_player",
                "expired": "opportunity_expired",
                "closed": "opportunity_closed",
                "open": "opportunity_opened",
            }.get(status)
            if required_edge and not any(ref[0] == required_edge for ref in refs):
                status = "evidence_unavailable"

            node = GraphNode(("opportunity", key), max(ref[2] for ref in refs), status)
            grouped.setdefault(goal_key, []).append((node, tuple(refs)))
        except (ValueError, TypeError, KeyError):
            continue

    return {
        goal_key: tuple(sorted(records, key=lambda pair: (-pair[0].revision, pair[0].key))
                        [:MAX_OPPORTUNITIES_PER_GOAL if display_limit else len(records)])
        for goal_key, records in grouped.items()
    }


def build_story_graph(world: WorldDefinition, state: WorldState) -> StoryGraphView:
    """Goal-rooted graph over the eight-event prompt window plus a narrow,
    record-validated opportunity lifecycle projection.

    Ordinary event nodes and recorded-cause edges use the existing eight-event
    window. Opportunity lifecycle nodes may add only exact F3 occurrences
    validated by read_record from the current WorldState.events retention
    (max 200); this is not a history fetch or generic recent-event expansion.
    Once an occurrence is pruned, its outcome is unknown. No labels, prose,
    co-location, inferred cause, or historical receipt replay.
    """
    clock = (state.day_index, state.minute_of_day)
    if not 1 <= state.schema_version <= CURRENT_WORLD_STATE_SCHEMA_VERSION:
        return StoryGraphView(GRAPH_VERSION, state.schema_version, state.turn_index, clock, (), ())
    window = recent_event_window(state)
    semantics = {e.event_id: e for e in retained_event_semantics(world, state)}
    events = {e.id: semantics[e.id] for e in window if e.id in semantics and _valid_id(e.id, 96)}
    nodes = [GraphNode(("event", e.event_id), e.turn_index,
                       game_clock=(e.day_index, e.minute_of_day),
                       known_by=e.known_by_character_ids) for e in events.values()]
    edges = [GraphEdge("recorded_cause", ("event", link.source_event_id),
                       ("event", e.event_id), link.joint_known_by_character_ids)
             for e in events.values() for link in e.causal_links if link.source_event_id in events]

    # A legacy snapshot may still have valid event/knowledge records, but
    # do not promote its goal/plan/task graph until existing migration runs.
    if GRAPH_SCHEMA_FLOOR <= state.schema_version <= CURRENT_WORLD_STATE_SCHEMA_VERSION:
        opportunities_by_goal = _opportunity_graph_records(world, state, events)
        bible = world.world_bible
        character_counts = Counter(c.id for c in bible.characters)
        character_counts.update(e.ref.id for e in bible.entities if e.ref.kind == "character")
        characters = {c.id: c for c in bible.characters
                      if character_counts[c.id] == 1 and _valid_id(c.id)}
        locations = Counter(l.id for l in bible.locations)
        locations.update(e.ref.id for e in bible.entities if e.ref.kind == "location")
        goal_counts = Counter((g.character_id, g.goal_id) for g in state.npc_goals)
        plan_counts = Counter(p.id for p in state.npc_plans)
        task_counts = Counter(t.id for t in state.tasks)

        def references(ids, owners, revision):
            eligible = {key for key in ids if key in events
                        and events[key].turn_index <= revision
                        and set(owners).issubset(events[key].known_by_character_ids)}
            return tuple(key for key in reversed(events) if key in eligible)[:MAX_EVIDENCE_PER_RECORD]

        def add_record(node, refs, root=None):
            nodes.append(node)
            if root is not None:
                edges.append(GraphEdge("belongs_to_goal", node.key, root))
            for key in refs:
                edges.append(GraphEdge("record_reference", ("event", key), node.key))

        event_node_keys = {node.key for node in nodes if node.key[0] == "event"}
        raw_events_by_id = {event.id: event for event in state.events}

        def add_opportunity(node, refs, root):
            nodes.append(node)
            edges.append(GraphEdge("belongs_to_goal", node.key, root))
            for kind, event_key, revision, audience in refs:
                event_key_tuple = ("event", event_key)
                if event_key_tuple not in event_node_keys:
                    raw = raw_events_by_id.get(event_key)
                    if (raw is not None and raw.turn_index == revision
                            and set(audience).issubset(raw.known_by_character_ids)):
                        nodes.append(GraphNode(
                            event_key_tuple, raw.turn_index, raw.event_type,
                            known_by=tuple(sorted(raw.known_by_character_ids)),
                        ))
                        event_node_keys.add(event_key_tuple)
                if event_key_tuple in event_node_keys:
                    edges.append(GraphEdge(kind, event_key_tuple, node.key, audience))

        groups = []
        for goal in state.npc_goals:
            key = (goal.character_id, goal.goal_id)
            actor = characters.get(goal.character_id)
            if (actor is None or not _valid_id(goal.goal_id) or goal_counts[key] != 1
                    or sum(g.id == goal.goal_id for g in actor.goals) != 1
                    or goal.last_updated_turn > state.turn_index):
                continue
            root = ("goal", *key)
            goal_refs = references((goal.last_event_id,), (actor.id,), goal.last_updated_turn)
            plans = []
            for plan in state.npc_plans:
                if ((plan.character_id, plan.goal_id) != key or not _valid_id(plan.id)
                        or plan_counts[plan.id] != 1
                        or not plan.created_turn <= plan.updated_turn <= state.turn_index
                        or len({s.id for s in plan.steps}) != len(plan.steps)
                        or any(s.created_turn > s.updated_turn or s.updated_turn > plan.updated_turn
                               for s in plan.steps)):
                    continue
                refs = references((plan.last_event_id,), (actor.id,), plan.updated_turn)
                if refs:
                    plans.append((GraphNode(("plan", plan.id), plan.updated_turn, plan.status), refs))
            tasks = []
            for task in state.tasks:
                if ((task.goal_character_id, task.goal_id) != key or not _valid_id(task.id)
                        or task_counts[task.id] != 1
                        or actor.id not in task.owner_character_ids
                        or len(set(task.owner_character_ids)) != len(task.owner_character_ids)
                        or any(owner not in characters for owner in task.owner_character_ids)
                        or (task.location_id is not None and locations[task.location_id] != 1)
                        or not task.created_turn <= task.updated_turn <= state.turn_index):
                    continue
                refs = references(task.related_event_ids, task.owner_character_ids, task.updated_turn)
                if refs:
                    tasks.append((GraphNode(("task", task.id), task.updated_turn,
                                             task.status, task.progress), refs))
            opportunities = list(opportunities_by_goal.get(key, ()))
            if not (goal_refs or plans or tasks or opportunities):
                continue
            sort_record = lambda pair: (-pair[0].revision, pair[0].key)
            plans = sorted(plans, key=sort_record)[:MAX_PLANS_PER_GOAL]
            tasks = sorted(tasks, key=sort_record)[:MAX_TASKS_PER_GOAL]
            latest = max([goal.last_updated_turn,
                          *(n.revision for n, _ in plans + tasks + opportunities)])
            groups.append((-latest, root, GraphNode(root, goal.last_updated_turn,
                                                   goal.status, goal.progress),
                           goal_refs, plans, tasks, opportunities))
        for _, root, goal_node, goal_refs, plans, tasks, opportunities in sorted(groups, key=lambda g: g[:2])[:MAX_GOALS]:
            add_record(goal_node, goal_refs)
            for node, refs in plans + tasks:
                add_record(node, refs, root)
            for node, refs in opportunities:
                add_opportunity(node, refs, root)

    # Static reviewed hooks/conflicts are associations, not causal evidence.
    # Attach only to existing evidence-bound goal nodes; do not create a goal
    # or replay an occurrence merely because a theme is configured.
    if GRAPH_SCHEMA_FLOOR <= state.schema_version <= CURRENT_WORLD_STATE_SCHEMA_VERSION:
        bible = world.world_bible
        goal_nodes = {n.key for n in nodes if n.key[0] == "goal"}
        counts = Counter((kind, record.id) for kind, records in (
            ("story_hook", bible.story_hooks), ("conflict", bible.conflicts)
        ) for record in records)
        seen = set()
        if len(bible.story_anchor_links) <= 32:
            for link in sorted(bible.story_anchor_links, key=lambda row: (
                row.kind, row.anchor_id, row.character_id, row.goal_id,
            )):
                anchor = (link.kind, link.anchor_id)
                goal = ("goal", link.character_id, link.goal_id)
                pair = (anchor, goal)
                if pair in seen or counts[anchor] != 1 or goal not in goal_nodes:
                    continue
                if not _valid_id(link.anchor_id):
                    continue
                if not any(n.key == anchor for n in nodes):
                    nodes.append(GraphNode(anchor, 0, "configured"))
                edges.append(GraphEdge("configured_anchor_goal", anchor, goal))
                seen.add(pair)

    return StoryGraphView(GRAPH_VERSION, state.schema_version, state.turn_index, clock,
                          tuple(nodes), tuple(edges))


def character_event_graph(graph: StoryGraphView, actor_id: str) -> StoryGraphView:
    """Conservative event-only visibility; no private goal/plan/task disclosure.

    Not a claim that the entire existing director prompt is actor-isolated.
    """
    nodes = tuple(replace(n, known_by=(actor_id,)) for n in graph.nodes if n.key[0] == "event"
                  and n.known_by is not None and actor_id in n.known_by)
    keys = {n.key for n in nodes}
    edges = tuple(replace(e, known_by=(actor_id,)) for e in graph.edges if e.kind == "recorded_cause"
                  and e.source in keys and e.target in keys
                  and e.known_by is not None and actor_id in e.known_by)
    return StoryGraphView(graph.version, graph.state_schema_version, graph.turn_index,
                          graph.game_clock, nodes, edges)


def director_graph_context(graph: StoryGraphView) -> dict:
    """Compact director-only index; E01 already supplies event audiences/clock."""
    return {"version": graph.version, "state_schema_version": graph.state_schema_version,
            "turn_index": graph.turn_index, "game_clock": graph.game_clock,
            "nodes": [{"key": n.key, "revision": n.revision, "status": n.status,
                       "progress": n.progress} for n in graph.nodes],
            "edges": [{"kind": e.kind, "source": e.source, "target": e.target}
                      for e in graph.edges]}
