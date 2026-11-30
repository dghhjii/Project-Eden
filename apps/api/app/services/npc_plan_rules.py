"""Shared plan-step state effects, without events or persistence.

Callers validate ownership, dependencies, progress, presence, and evidence first.
Only the caller's accepted-event layer stamps metadata.
"""
from app.schemas import NPCPlanRecord, NPCPlanStepRecord, NPCTravelRecord


def apply_plan_step_progress(
    plan: NPCPlanRecord, step: NPCPlanStepRecord, status: str, progress: int,
) -> None:
    """Apply already-validated progress to the caller's private plan."""
    step.status = status
    step.progress = progress
    if all(item.status == "completed" for item in plan.steps):
        plan.status = "completed"
        plan.current_step_id = ""
    else:
        plan.current_step_id = next(
            (item.id for item in plan.steps if item.status not in {"completed", "cancelled"}),
            "",
        )


def build_plan_departure(
    plan: NPCPlanRecord, step: NPCPlanStepRecord, origin_id: str,
    destination_id: str, now_absolute: int, travel_minutes: int,
) -> NPCTravelRecord:
    """Create an unaccepted departure record; event/turn metadata stays unset."""
    return NPCTravelRecord(
        character_id=plan.character_id,
        plan_id=plan.id,
        step_id=step.id,
        from_location_id=origin_id,
        to_location_id=destination_id,
        departure_absolute_minute=now_absolute,
        arrival_absolute_minute=now_absolute + travel_minutes,
        status="traveling",
    )


def apply_plan_departure(plan: NPCPlanRecord, step: NPCPlanStepRecord) -> None:
    """Mark departure in progress; arrival completion remains clock-driven."""
    step.status = "in_progress"
    step.progress = 0
    plan.current_step_id = step.id
