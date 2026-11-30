"""NPC candidate settlement using real adapter and shared validation."""
import pytest

from app.compat.legacy_actions import adapt_npc_action_proposal
from app.domain.actions import ActionParameter, ActionRequest
from app.domain.entities import EntityRef
from app.schemas import (
    CharacterProfile, NPCActionProposal, NPCPlanRecord, NPCPlanStepRecord,
    NPCScheduleEntry, NPCTravelRecord, WorldBible, WorldDefinition,
    WorldEventRecord, WorldLocation, WorldState,
)
from app.services.action_executor import ActionExecutor
from app.services.action_preconditions import build_action_validation_context, validate_action_preconditions


def make_case(*, travel=False, progress=50, status="in_progress", step_progress=0,
              dependency_complete=True, evidence=True, wrong_location=False):
    destination = "archive" if travel or wrong_location else "square"
    world = WorldDefinition(
        id="plan-world", title="Plan", tagline="Test", premise="Test",
        setting="Any genre", protagonist_name="Player", protagonist_role="protagonist",
        opening_narration="", opening_line="",
        world_bible=WorldBible(
            characters=[
                CharacterProfile(id="player", name="Player"),
                CharacterProfile(id="npc", name="NPC", daily_schedule=[
                    NPCScheduleEntry(id="square-shift", start_minute=480, end_minute=720,
                                     location_id="square", activity="working"),
                ]),
            ],
            locations=[
                WorldLocation(id="square", name="Square", description="Square"),
                WorldLocation(id="archive", name="Archive", description="Archive"),
            ],
        ),
    )
    state = WorldState(
        turn_index=3, day_index=1, minute_of_day=480, current_location_id="square",
        events=[WorldEventRecord(id="cause", turn_index=2, summary="Plan",
                                 known_by_character_ids=["npc"] if evidence else [])],
        npc_plans=[NPCPlanRecord(
            id="plan", character_id="npc", goal_id="goal", title="Plan",
            current_step_id="step",
            steps=[
                NPCPlanStepRecord(id="prep", title="Prep", action_type="prepare",
                                  status="completed" if dependency_complete else "pending",
                                  progress=100 if dependency_complete else 0),
                NPCPlanStepRecord(id="step", title="Step",
                                  action_type="travel" if travel else "investigate",
                                  location_id=destination, depends_on_step_ids=["prep"],
                                  progress=step_progress),
            ],
        )],
    )
    request = ActionRequest(
        action_id="attempt", intent="Advance plan", actor_ref=EntityRef(kind="character", id="npc"),
        location_ref=None if wrong_location else EntityRef(kind="location", id=destination),
        requested_by="npc", evidence_event_ids=["cause"], expected_turn_index=3,
    )
    context = build_action_validation_context(world, state)
    proposal = adapt_npc_action_proposal(
        NPCActionProposal(id="step-attempt", character_id="npc", plan_id="plan", step_id="step",
                          action_type="travel" if travel else "investigate",
                          status=status, progress=progress, summary="Advance plan",
                          source_event_id="cause", travel_minutes=75),
        request, context.entity_catalog,
    )
    return context, request, proposal


def execute(context, request, proposal):
    checked = validate_action_preconditions(context, request, proposal)
    before = context.state.model_dump(mode="json")
    result = ActionExecutor().execute(context, request, proposal, checked)
    assert context.state.model_dump(mode="json") == before
    assert result.candidate_state is not context.state
    assert result.candidate_state.events == context.state.events
    assert result.candidate_state.npc_memories == context.state.npc_memories
    assert result.candidate_state.turn_index == context.state.turn_index
    assert result.candidate_state.minute_of_day == context.state.minute_of_day
    assert result.consumed_minutes == 0
    if result.status == "blocked":
        assert result.candidate_state.model_dump(mode="json") == before
    return result


def test_plan_progress_is_private_and_deterministic():
    context, request, proposal = make_case()
    result = execute(context, request, proposal)
    assert result.status == "accepted"
    assert result.candidate_state.npc_plans[0].steps[1].progress == 50
    assert result.candidate_state.npc_plans[0].steps[1].last_event_id == ""
    assert result.candidate_state.npc_plans[0].steps[1].updated_turn == 0
    assert execute(context, request, proposal).model_dump(mode="json") == result.model_dump(mode="json")
    result.candidate_state.npc_plans[0].steps[1].progress = 80
    assert context.state.npc_plans[0].steps[1].progress == 0


def test_last_step_completes_plan_without_accepted_event():
    result = execute(*make_case(progress=100, status="completed"))
    assert result.status == "accepted"
    plan = result.candidate_state.npc_plans[0]
    assert plan.status == "completed" and plan.current_step_id == ""
    assert plan.steps[1].status == "completed"


def test_departure_creates_unaccepted_journey_not_arrival_or_clock_advance():
    context, request, proposal = make_case(travel=True, progress=0)
    result = execute(context, request, proposal)
    assert result.status == "accepted"
    candidate = result.candidate_state
    assert len(candidate.npc_travel) == 1
    journey = candidate.npc_travel[0]
    assert (journey.from_location_id, journey.to_location_id) == ("square", "archive")
    assert (journey.departure_absolute_minute, journey.arrival_absolute_minute) == (480, 555)
    assert journey.departure_event_id == journey.arrival_event_id == ""
    assert journey.created_turn == 0
    assert candidate.npc_plans[0].steps[1].status == "in_progress"
    assert candidate.npc_plans[0].steps[1].progress == 0
    assert context.state.npc_travel == []


@pytest.mark.parametrize("kwargs", [
    {"dependency_complete": False}, {"step_progress": 60},
    {"progress": 100}, {"progress": 50, "status": "completed"},
    {"evidence": False}, {"travel": True, "progress": 50},
    {"wrong_location": True},
])
def test_invalid_plan_action_returns_unchanged_snapshot(kwargs):
    result = execute(*make_case(**kwargs))
    assert result.status == "blocked"


def test_active_journey_blocks_second_departure():
    context, request, proposal = make_case(travel=True, progress=0)
    context.state.npc_travel.append(NPCTravelRecord(
        character_id="npc", plan_id="plan", step_id="step",
        from_location_id="square", to_location_id="archive",
        departure_absolute_minute=470, arrival_absolute_minute=550,
    ))
    result = execute(context, request, proposal)
    assert result.status == "blocked"


def test_unknown_selected_source_is_rejected():
    context, request, proposal = make_case()
    proposal = proposal.model_copy(update={"payload": proposal.payload.model_copy(update={
        "parameters": [item for item in proposal.payload.parameters if item.key != "source_event_id"]
        + [ActionParameter(key="source_event_id", value="invented")]
    })})
    result = execute(context, request, proposal)
    assert result.status == "blocked" and result.reason_code == "npc_plan_source_evidence_required"
