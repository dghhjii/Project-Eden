"""F7-E01-B invocation-local receipt links, consumed by narrative reconciliation.

Do not persist this view, replay receipts from history, or treat knowledge of
an evidence event as disclosure of the owner's goal/plan/task. No write authority.
"""
from dataclasses import dataclass
from collections import Counter

from app.schemas import StateDelta, WorldState
from app.services.actor_evidence import eligible_retained_events
from app.services.state_transition import NPCPlanActionAcceptance, PostEventAcceptance, ProposalAcceptance

PLAN_KINDS = frozenset({"npc_plan_creation", "npc_plan_status", "npc_plan_action"})
PROPOSAL_FIELDS = {
    "npc_memory": "npc_memories",
    "npc_goal_update": "npc_goal_updates",
    "task_update": "task_updates",
    "npc_plan_creation": "npc_plan_creations",
    "npc_plan_status": "npc_plan_status_updates",
    "npc_plan_action": "npc_actions",
}


@dataclass(frozen=True)
class AcceptedEffectLink:
    kind: str
    proposal_index: int
    accepted_turn: int
    event_id: str
    evidence_event_id: str
    evidence_known_by_character_ids: tuple[str, ...]
    owner_character_ids: tuple[str, ...]
    goal_key: tuple[str, str] | None
    plan_id: str | None
    task_id: str | None
    is_final_record: bool
    final_status: str | None
    final_progress: int | None


def accepted_effect_links(
    current: WorldState, final: WorldState, delta: StateDelta,
    receipts: tuple[ProposalAcceptance, ...], primary_event_ids: frozenset[str],
) -> tuple[AcceptedEffectLink, ...]:
    """Match exact invocation ordinals and final retained snapshots.

    Historical sources can support a newly accepted effect but are never new
    occurrences. An earlier accepted update may be superseded by a later
    accepted update of the same record; only the latter describes final state.
    """
    if final.turn_index != current.turn_index + 1:
        return ()
    historical = {e.id for e in eligible_retained_events(current)}
    prior_ids = {e.id for e in current.events}
    events = {e.id: e for e in eligible_retained_events(final)}
    new = {key for key in primary_event_ids if key in events and key not in prior_ids
           and events[key].turn_index == final.turn_index}

    def exact_source(key, snapshot):
        event = events.get(key)
        return (key in historical or key in new) and event is not None and event.model_dump_json() == snapshot

    relevant = tuple(r for r in receipts if isinstance(r, PostEventAcceptance) and r.kind in PROPOSAL_FIELDS)
    identities = Counter((r.kind, r.proposal_index) for r in relevant)
    def group(r):
        return ("plan" if r.kind in PLAN_KINDS else r.kind, r.record_key)
    latest = {group(r): r for r in relevant}
    # Validate each receipt's proposal identity and source independently.
    def bound(r):
        proposals = getattr(delta, PROPOSAL_FIELDS[r.kind])
        if (identities[(r.kind, r.proposal_index)] != 1
                or not 0 <= r.proposal_index < len(proposals)
                or proposals[r.proposal_index].model_dump_json() != r.proposal_json
                or not exact_source(r.event_id, r.source_event_json)):
            return False
        if isinstance(r, NPCPlanActionAcceptance):
            if r.event_id not in new or not exact_source(r.evidence_event_id, r.evidence_event_json):
                return False
            if r.travel_json is not None:
                journeys = [j for j in final.npc_travel if j.departure_event_id == r.event_id]
                if len(journeys) != 1 or journeys[0].model_dump_json() != r.travel_json:
                    return False
        elif r.kind == "npc_plan_action":
            return False
        return True

    valid_receipt_ids = {id(r) for r in relevant if bound(r)}
    links = []
    for receipt in relevant:
        last = latest[group(receipt)]
        if id(receipt) not in valid_receipt_ids or id(last) not in valid_receipt_ids:
            continue
        kind, key = receipt.kind, receipt.record_key
        if kind == "npc_memory":
            records = [m for m in final.npc_memories if (m.character_id, m.source_event_id, m.content) == key]
        elif kind == "npc_goal_update":
            records = [g for g in final.npc_goals if (g.character_id, g.goal_id) == key]
        elif kind == "task_update":
            records = [t for t in final.tasks if (t.id,) == key]
        else:
            records = [p for p in final.npc_plans if (p.id,) == key]
        if len(records) != 1 or records[0].model_dump_json() != last.record_json:
            continue
        record = records[0]
        revision = (record.turn_index if kind == "npc_memory" else
                    record.last_updated_turn if kind == "npc_goal_update" else record.updated_turn)
        if revision != final.turn_index:
            continue
        evidence_id = (receipt.evidence_event_id if isinstance(receipt, NPCPlanActionAcceptance)
                       else receipt.event_id)
        goal_key = None
        plan_id = task_id = None
        if kind == "task_update":
            owners = tuple(record.owner_character_ids)
            task_id = record.id
            if record.goal_character_id and record.goal_id:
                goal_key = (record.goal_character_id, record.goal_id)
        else:
            owners = (record.character_id,)
            if kind != "npc_memory":
                goal_key = (record.character_id, record.goal_id)
            if kind in PLAN_KINDS:
                plan_id = record.id
        is_final = receipt is last
        links.append(AcceptedEffectLink(
            kind, receipt.proposal_index, final.turn_index, receipt.event_id, evidence_id,
            tuple(sorted(set(events[evidence_id].known_by_character_ids))),
            owners, goal_key, plan_id, task_id, is_final,
            getattr(record, "status", None) if is_final else None,
            getattr(record, "progress", None) if is_final else None,
        ))
    return tuple(links)
