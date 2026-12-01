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
from app.services.story_patterns import JointTaskProgress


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


def select_opportunity(world, previous, final, patterns, primary_event_ids):
    """At most one local opening. Absence of evidence is not a trigger.

    Explicit opt-in, configured time/location/goal/rule and independent hard
    legality establish the candidate set. Fresh progress only suppresses an
    otherwise legal external intervention. No-intervention is always valid.
    """
    if final.turn_index != previous.turn_index + 1:
        return None
    entities = definitions(world)
    if not 1 <= len(entities) <= MAX_DEFINITIONS:
        return None
    legal = []
    for entity in entities:
        key = entity.ref.id
        if not open_legal(world, final, key):
            continue
        _, spec, _ = config_for(world, key)
        legal.append((key, entity, spec))
    if not legal:
        return None
    progress = _fresh_progress(world, previous, final, patterns, primary_event_ids)
    for key, entity, spec in sorted(legal, key=lambda item: item[0]):
        if (spec.goal_character_id, spec.goal_id) in progress:
            continue
        action_id = event_id(key, final.turn_index)
        return ActionProposal(
            action_id=action_id, proposal_id=action_id, action_kind="system.opportunity_open",
            target_refs=[entity.ref], location_ref=EntityRef(kind="location", id=spec.location_id),
            payload=OpportunityOpenPayload(opportunity_id=key, base_digest=snapshot_digest(final)),
        )
    return None
