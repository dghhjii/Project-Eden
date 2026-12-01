"""F6-P03 v1: derived, bounded encouragement after an accepted journey.

Not a clinical emotion model or authority to write state. A receipt is an
invocation-local projection; replay never accumulates another effect.
"""
from collections import Counter
from dataclasses import dataclass

from app.schemas import NPCPlanRecord, NPCPlanStepRecord, WorldState
from app.services.actor_evidence import actor_known_events


@dataclass(frozen=True)
class ArrivalAppraisal:
    version: int
    source_event_id: str
    elapsed_minutes: int
    encouragement: int


def _absolute(event):
    return (event.day_index - 1) * 1440 + event.minute_of_day


def _owned_action(event, kind, actor_id):
    return (event.event_type == kind and event.actor_ref is not None
            and event.actor_ref.kind == "character" and event.actor_ref.id == actor_id
            and actor_id in event.participant_character_ids)


def arrival_appraisal(state: WorldState, actor_id: str, plan: NPCPlanRecord,
                      candidate: NPCPlanStepRecord) -> ArrivalAppraisal | None:
    """One latest valid arrival on a completed direct dependency, never summed."""
    if (plan.character_id != actor_id or plan.status != "active"
            or plan.current_step_id != candidate.id or candidate.status != "pending"
            or sum(p.id == plan.id for p in state.npc_plans) != 1
            or len({s.id for s in plan.steps}) != len(plan.steps)
            or plan.updated_turn > state.turn_index):
        return None
    events = {e.id: e for e in actor_known_events(state, actor_id)}
    steps = {s.id: s for s in plan.steps}
    arrivals = Counter(t.arrival_event_id for t in state.npc_travel if t.arrival_event_id)
    journeys = Counter((t.character_id, t.plan_id, t.step_id) for t in state.npc_travel)
    now = (state.day_index - 1) * 1440 + state.minute_of_day
    receipts = []
    for travel in state.npc_travel:
        if (travel.character_id != actor_id or travel.plan_id != plan.id
                or travel.step_id not in candidate.depends_on_step_ids
                or travel.status != "arrived" or arrivals[travel.arrival_event_id] != 1
                or journeys[(actor_id, plan.id, travel.step_id)] != 1):
            continue
        step = steps.get(travel.step_id)
        arrival = events.get(travel.arrival_event_id)
        departure = events.get(travel.departure_event_id)
        if (step is None or step.action_type != "travel" or step.status != "completed"
                or step.progress != 100 or step.last_event_id != travel.arrival_event_id
                or step.location_id != travel.to_location_id
                or arrival is None or departure is None
                or not _owned_action(arrival, "npc_arrival", actor_id)
                or not _owned_action(departure, "npc_action", actor_id)
                or departure.source_action_id != departure.id
                or arrival.source_action_id != departure.id
                or departure.id not in arrival.caused_by_event_ids
                or departure.location_id != travel.from_location_id
                or arrival.location_id != travel.to_location_id
                or departure.turn_index != travel.created_turn
                or step.updated_turn != arrival.turn_index
                or departure.turn_index > arrival.turn_index
                or _absolute(departure) != travel.departure_absolute_minute
                or _absolute(arrival) != travel.arrival_absolute_minute
                or travel.departure_absolute_minute >= travel.arrival_absolute_minute):
            continue
        elapsed = now - travel.arrival_absolute_minute
        if elapsed < 0:
            continue
        receipts.append(ArrivalAppraisal(1, arrival.id, elapsed, max(0, 30 - elapsed // 10)))
    return min(receipts, key=lambda r: (r.elapsed_minutes, r.source_event_id)) if receipts else None
