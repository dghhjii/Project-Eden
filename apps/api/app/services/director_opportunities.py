"""F7 E04-A/E08 local admission and selection over actual legal opportunities.

The only output is a proposal that the coordinator must settle through F2/F3.
No provider, secret narration, state mutation, or persistent pacing metrics.
"""
from collections import Counter

from app.domain.actions import ActionProposal, OpportunityOpenPayload
from app.domain.entities import EntityRef
from app.services.opportunity_rules import (
    MAX_DEFINITIONS, config_for, definitions, event_id, open_legal, snapshot_digest,
)
from app.services.story_graph import build_story_graph
from app.services.actor_evidence import eligible_retained_events
from app.services.story_patterns import JointTaskProgress, GoalExecutionObstruction, detect_goal_execution_obstruction


def _fresh_progress(world, previous, final, patterns, primary_event_ids):
    """Bind current detector output to the bounded, actual final graph.

    E02 already validates receipts, exact final records and actor knowledge.
    Revalidate graph membership, revision, direct causal edge and both owners'
    audience here. Invalid/missing evidence never establishes progress.
    """
    if final.turn_index != previous.turn_index + 1:
        return frozenset()
    graph = build_story_graph(world, final)
    nodes = {node.key: node for node in graph.nodes}
    if len(nodes) != len(graph.nodes):
        return frozenset()
    identities = Counter((p.kind, p.event_id, p.plan_id, p.task_id) for p in patterns)
    prior_events = {e.id: e for e in eligible_retained_events(previous)}
    prior_ids = {e.id for e in previous.events}
    roots = set()
    for p in patterns:
        if not isinstance(p, JointTaskProgress):
            continue
        if (identities[(p.kind, p.event_id, p.plan_id, p.task_id)] != 1
                or p.turn_index != final.turn_index or p.event_id in prior_ids
                or p.event_id not in primary_event_ids or p.evidence_event_id not in prior_events
                or p.goal_key[0] != p.actor_id or p.after_progress <= p.before_progress
                or p.actor_id == p.target_id
                or p.actor_id not in prior_events[p.evidence_event_id].known_by_character_ids):
            continue
        root = ("goal", *p.goal_key)
        plan = ("plan", p.plan_id)
        task = ("task", p.task_id)
        occurrence = ("event", p.event_id)
        anchor = ("event", p.evidence_event_id)
        if not all(key in nodes for key in (root, plan, task, occurrence, anchor)):
            continue
        if (nodes[root].status != "active" or nodes[plan].revision != final.turn_index
                or nodes[task].revision != final.turn_index
                or nodes[task].progress != p.after_progress
                or nodes[task].status not in {"in_progress", "completed"}
                or nodes[occurrence].revision != final.turn_index
                or not {p.actor_id, p.target_id}.issubset(nodes[occurrence].known_by or ())):
            continue
        plans = [r for r in final.npc_plans if r.id == p.plan_id]
        old_tasks = [r for r in previous.tasks if r.id == p.task_id]
        new_tasks = [r for r in final.tasks if r.id == p.task_id]
        if len(plans) != 1 or len(old_tasks) != 1 or len(new_tasks) != 1:
            continue
        plan_record = plans[0]
        steps = [r for r in plan_record.steps if r.id == p.step_id]
        old, new = old_tasks[0], new_tasks[0]
        if (len(steps) != 1 or (plan_record.character_id, plan_record.goal_id) != p.goal_key
                or plan_record.last_event_id != p.event_id
                or steps[0].action_type != "exchange" or steps[0].target_character_id != p.target_id
                or steps[0].status != "completed" or steps[0].progress != 100
                or steps[0].updated_turn != final.turn_index or steps[0].last_event_id != p.event_id
                or (old.goal_character_id, old.goal_id) != p.goal_key
                or (new.goal_character_id, new.goal_id) != p.goal_key
                or set(old.owner_character_ids) != {p.actor_id, p.target_id}
                or set(new.owner_character_ids) != {p.actor_id, p.target_id}
                or old.progress != p.before_progress or new.progress != p.after_progress):
            continue
        edges = {(e.kind, e.source, e.target) for e in graph.edges}
        if not all(x in edges for x in (
                ("belongs_to_goal", plan, root), ("belongs_to_goal", task, root),
                ("record_reference", occurrence, plan), ("record_reference", occurrence, task))):
            continue
        if not any(e.kind == "recorded_cause" and e.source == anchor and e.target == occurrence
                   and p.actor_id in (e.known_by or ()) for e in graph.edges):
            continue
        roots.add(p.goal_key)
    return frozenset(roots)


def _fresh_obstruction(world, previous, final, patterns, primary_event_ids, delta, receipts):
    """Only exact receipt-backed current observations can prioritize a legal slot.

    Re-derive from the accepted invocation, not from the supplied observation
    alone or historical snapshot status. The graph is a separate bounded
    condition: retained membership and direct evidence must still be visible.
    """
    observed = tuple(p for p in patterns if isinstance(p, GoalExecutionObstruction))
    if not observed or delta is None or receipts is None:
        return frozenset()
    if final.turn_index != previous.turn_index + 1:
        return frozenset()
    exact = detect_goal_execution_obstruction(
        world, previous, final, delta, receipts, primary_event_ids,
    )
    counts = Counter((p.event_id, p.plan_id, p.task_id) for p in observed)
    exact_counts = Counter((p.event_id, p.plan_id, p.task_id) for p in exact)
    graph = build_story_graph(world, final)
    nodes = {n.key: n for n in graph.nodes}
    if len(nodes) != len(graph.nodes):
        return frozenset()
    edges = {(e.kind, e.source, e.target) for e in graph.edges}
    roots = set()
    for p in observed:
        identity = (p.event_id, p.plan_id, p.task_id)
        if counts[identity] != 1 or exact_counts[identity] != 1 or p not in exact:
            continue
        root = ("goal", *p.goal_key)
        plan = ("plan", p.plan_id)
        task = ("task", p.task_id)
        source = ("event", p.event_id)
        anchor = ("event", p.anchor_event_id)
        if not all(key in nodes for key in (root, plan, task, source, anchor)):
            continue
        if (nodes[root].status != "active" or nodes[plan].status != "paused"
                or nodes[task].status != "blocked"
                or nodes[task].progress != p.unchanged_progress
                or nodes[plan].revision != final.turn_index
                or nodes[task].revision != final.turn_index
                or nodes[source].revision != final.turn_index
                or nodes[anchor].revision > previous.turn_index
                or p.actor_id not in (nodes[source].known_by or ())
                or p.actor_id not in (nodes[anchor].known_by or ())):
            continue
        if not all(e in edges for e in (
                ("belongs_to_goal", plan, root),
                ("belongs_to_goal", task, root),
                ("record_reference", source, plan),
                ("record_reference", source, task),
                ("record_reference", anchor, task))):
            continue
        if not any(e.kind == "recorded_cause" and e.source == anchor
                   and e.target == source and p.actor_id in (e.known_by or ())
                   for e in graph.edges):
            continue
        roots.add(p.goal_key)
    return frozenset(roots)


def ranked_opportunity_candidates(world, previous, final, patterns, primary_event_ids, *,
                                  delta=None, receipts=None) -> tuple[ActionProposal, ...]:
    """Bounded invocation-local proposals for the actual director selection.

    Absence of evidence is not a trigger. No candidate is an accepted fact;
    F3 must revalidate whichever proposal is selected.

    Explicit opt-in, configured time/location/goal/rule and independent hard
    legality establish the candidate set. Fresh progress suppresses an
    otherwise legal intervention. Fresh verified obstruction prioritizes an
    already legal, non-suppressed matching goal; it never grants eligibility.
    Stable ID breaks ties. No-intervention remains valid.
    """
    if final.turn_index != previous.turn_index + 1:
        return ()
    entities = definitions(world)
    if not 1 <= len(entities) <= MAX_DEFINITIONS:
        return ()
    legal = []
    for entity in entities:
        key = entity.ref.id
        if not open_legal(world, final, key):
            continue
        _, spec, _ = config_for(world, key)
        legal.append((key, entity, spec))
    if not legal:
        return ()
    progress = _fresh_progress(world, previous, final, patterns, primary_event_ids)
    obstruction = _fresh_obstruction(world, previous, final, patterns, primary_event_ids,
                                     delta, receipts)
    # Progress suppression takes precedence, even if another plan on the
    # same goal is obstructed. Do not synthesize a remedy or force intervention.
    def priority(item):
        key, _, spec = item
        return ((spec.goal_character_id, spec.goal_id) not in obstruction, key)

    proposals = []
    digest = snapshot_digest(final)
    for key, entity, spec in sorted(legal, key=priority):
        if (spec.goal_character_id, spec.goal_id) in progress:
            continue
        action_id = event_id(key, final.turn_index)
        proposals.append(ActionProposal(
            action_id=action_id, proposal_id=action_id, action_kind="system.opportunity_open",
            target_refs=[entity.ref], location_ref=EntityRef(kind="location", id=spec.location_id),
            payload=OpportunityOpenPayload(opportunity_id=key, base_digest=digest),
        ))
    return tuple(proposals)


def select_opportunity(world, previous, final, patterns, primary_event_ids, *,
                       delta=None, receipts=None):
    """Choose at most one proposal from the ranked legal pool; F3 settles it."""
    candidates = ranked_opportunity_candidates(
        world, previous, final, patterns, primary_event_ids,
        delta=delta, receipts=receipts,
    )
    return candidates[0] if candidates else None
