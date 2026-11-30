"""Independent interaction handler via the existing executor registry."""
import pytest

from app.compat.legacy_actions import adapt_npc_interaction_proposal
from app.domain.action_results import ActionPreconditionResult
from app.domain.actions import ActionParameter, ActionRequest
from app.domain.entities import EntityRef
from app.schemas import (
    CharacterProfile, NPCInteractionProposal, NPCPresenceRecord, NPCScheduleEntry,
    NPCTravelRecord, WorldBible, WorldDefinition, WorldEventRecord, WorldLocation, WorldState,
)
from app.services.action_executor import ActionExecutor
from app.services.action_preconditions import build_action_validation_context, validate_action_preconditions
from app.services.npc_interaction_handler import InteractionActionHandler


def make_case(*, target_location="square", known=True, evidence=True, importance=4,
              interaction_kind="conversation", traveling=False):
    def schedule(location):
        return [NPCScheduleEntry(id="shift", start_minute=480, end_minute=720,
                                 location_id=location, activity="working")]

    world = WorldDefinition(
        id="interaction-world", title="Interaction", tagline="Test", premise="Test",
        setting="Any genre", protagonist_name="Player", protagonist_role="protagonist",
        opening_narration="", opening_line="",
        world_bible=WorldBible(
            characters=[
                CharacterProfile(id="player", name="Player"),
                CharacterProfile(id="a", name="A", daily_schedule=schedule("square")),
                CharacterProfile(id="b", name="B", daily_schedule=schedule(target_location)),
            ],
            locations=[
                WorldLocation(id="square", name="Square", description="Square"),
                WorldLocation(id="archive", name="Archive", description="Archive"),
            ],
        ),
    )
    state = WorldState(
        turn_index=3, day_index=1, minute_of_day=480, current_location_id="square",
        events=[WorldEventRecord(id="cause", turn_index=2, summary="Evidence",
                                 known_by_character_ids=["a", "b"] if known else ["a"])],
        # Deliberately false cache: current schedule / travel must be authoritative.
        npc_presence=[NPCPresenceRecord(character_id="b", location_id="square", activity="cached")],
        npc_travel=[NPCTravelRecord(
            character_id="b", plan_id="plan", step_id="step",
            from_location_id="archive", to_location_id="square",
            departure_absolute_minute=470, arrival_absolute_minute=510,
        )] if traveling else [],
    )
    evidence_ids = ["cause"] if evidence else []
    request = ActionRequest(
        action_id="attempt", intent="Interact",
        actor_ref=EntityRef(kind="character", id="a"),
        target_refs=[EntityRef(kind="character", id="b")],
        location_ref=EntityRef(kind="location", id="square"),
        requested_by="npc", evidence_event_ids=evidence_ids, expected_turn_index=3,
    )
    context = build_action_validation_context(world, state)
    proposal = adapt_npc_interaction_proposal(
        NPCInteractionProposal(
            id="conversation-1", actor_character_id="a", target_character_id="b",
            location_id="square", summary="Discuss the situation",
            caused_by_event_ids=evidence_ids, importance=importance,
            interaction_type=interaction_kind,
        ), request, context.entity_catalog,
    )
    return context, request, proposal


def execute(context, request, proposal, *, forged_green=False):
    before = context.state.model_dump(mode="json")
    world_before = context.world.model_dump(mode="json")
    checked = (
        ActionPreconditionResult(action_id=request.action_id, proposal_id=proposal.proposal_id)
        if forged_green else validate_action_preconditions(context, request, proposal)
    )
    executor = ActionExecutor(handlers={"interaction": InteractionActionHandler()})
    result = executor.execute(context, request, proposal, checked)
    assert context.state.model_dump(mode="json") == before
    assert context.world.model_dump(mode="json") == world_before
    assert result.candidate_state is not context.state
    assert result.candidate_state.model_dump(mode="json") == before
    assert result.consumed_minutes == 0
    return result


@pytest.mark.parametrize("interaction_kind", [
    "conversation", "cooperation", "conflict", "exchange", "support", "other",
])
def test_interaction_has_no_premature_authoritative_effect(interaction_kind):
    context, request, proposal = make_case(interaction_kind=interaction_kind)
    result = execute(context, request, proposal)
    assert result.status == "accepted" and result.outcome == "success"
    assert result.model_dump(mode="json") == execute(context, request, proposal).model_dump(mode="json")
    result.candidate_state.events[0].summary = "changed copy"
    assert context.state.events[0].summary == "Evidence"


def test_interaction_without_a_cause_is_allowed():
    assert execute(*make_case(evidence=False)).status == "accepted"


@pytest.mark.parametrize("kwargs", [
    {"target_location": "archive"}, {"known": False}, {"traveling": True},
])
def test_invalid_presence_or_knowledge_is_blocked_even_with_forged_green(kwargs):
    context, request, proposal = make_case(**kwargs)
    assert execute(context, request, proposal).status == "blocked"
    assert execute(context, request, proposal, forged_green=True).status == "blocked"


@pytest.mark.parametrize(("key", "value", "reason"), [
    ("importance", 0, "npc_interaction_parameters_invalid"),
    ("importance", 6, "npc_interaction_parameters_invalid"),
    ("importance", True, "npc_interaction_parameters_invalid"),
    ("legacy_proposal_id", "!!!", "npc_interaction_parameters_invalid"),
    ("relationship_delta", 10, "npc_interaction_parameters_unsupported"),
])
def test_metadata_is_bounded_and_cannot_inject_effects(key, value, reason):
    context, request, proposal = make_case()
    proposal = proposal.model_copy(update={"payload": proposal.payload.model_copy(update={
        "parameters": [item for item in proposal.payload.parameters if item.key != key]
        + [ActionParameter(key=key, value=value)]
    })})
    result = execute(context, request, proposal)
    assert result.status == "blocked" and result.reason_code == reason


def test_invalid_summary_is_rejected():
    context, request, proposal = make_case()
    proposal = proposal.model_copy(update={"payload": proposal.payload.model_copy(update={"summary": "  "})})
    result = execute(context, request, proposal)
    assert result.status == "blocked" and result.reason_code == "npc_interaction_summary_invalid"


def test_unknown_evidence_is_blocked():
    context, request, proposal = make_case()
    request = request.model_copy(update={"evidence_event_ids": ["missing"]})
    result = execute(context, request, proposal, forged_green=True)
    assert result.status == "blocked" and result.reason_code == "evidence_event_unresolved"
