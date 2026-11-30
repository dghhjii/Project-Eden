"""Real legacy adapter -> shared validation -> group candidate."""
import pytest

from app.compat.legacy_actions import adapt_faction_action_proposal
from app.domain.actions import ActionParameter, ActionRequest
from app.domain.entities import EntityRef
from app.schemas import (
    CharacterProfile, FactionActionProposal, FactionStateRecord,
    WorldBible, WorldDefinition, WorldEventRecord, WorldFaction, WorldLocation, WorldState,
)
from app.services.action_executor import ActionExecutor
from app.services.action_preconditions import build_action_validation_context, validate_action_preconditions


def make_case():
    world = WorldDefinition(
        id="group-world", title="Group", tagline="Test", premise="Test",
        setting="Any genre", protagonist_name="Player", protagonist_role="protagonist",
        opening_narration="", opening_line="",
        world_bible=WorldBible(
            characters=[
                CharacterProfile(id="player", name="Player"),
                CharacterProfile(id="member", name="Member", faction_ids=["a"]),
            ],
            factions=[
                WorldFaction(id="a", name="A", goal="Help", resources=["food", "tools"]),
                WorldFaction(id="b", name="B", goal="Help", resources=["food", "tools"]),
            ],
            locations=[WorldLocation(id="square", name="Square", description="Square")],
        ),
    )
    state = WorldState(
        turn_index=3, current_location_id="square",
        faction_states=[
            FactionStateRecord(faction_id="a", resource_levels={"food": 50, "tools": 20}),
            FactionStateRecord(faction_id="b", resource_levels={"food": 30, "tools": 50}),
        ],
        events=[
            WorldEventRecord(id="cause", turn_index=2, summary="Trade", known_by_character_ids=["member"]),
            WorldEventRecord(id="other", turn_index=2, summary="Other", known_by_character_ids=["member"]),
        ],
    )
    request = ActionRequest(
        action_id="attempt", intent="Exchange resources",
        actor_ref=EntityRef(kind="faction", id="a"),
        target_refs=[EntityRef(kind="faction", id="b")],
        participant_refs=[EntityRef(kind="character", id="member")],
        requested_by="group", evidence_event_ids=["cause", "other"],
        expected_turn_index=3,
    )
    context = build_action_validation_context(world, state)
    proposal = adapt_faction_action_proposal(
        FactionActionProposal(
            id="trade", faction_id="a", target_faction_id="b",
            action_type="trade", actor_character_ids=["member"], summary="Trade",
            source_event_id="cause", influence_delta=2, cohesion_delta=1,
            relation_delta=3, resource_deltas={"food": -10, "tools": 10},
            target_resource_deltas={"food": 10, "tools": -10},
        ), request, context.entity_catalog,
    )
    return context, request, proposal


def run(context, request, proposal):
    checked = validate_action_preconditions(context, request, proposal)
    assert checked.is_valid, checked.model_dump(mode="json")
    return ActionExecutor().execute(context, request, proposal, checked)


def test_group_trade_candidate_conserves_resources_without_accepting_event():
    context, request, proposal = make_case()
    before = context.state.model_dump(mode="json")
    result = run(context, request, proposal)
    assert result.status == "accepted" and result.outcome == "success"
    candidate = result.candidate_state
    assert candidate.faction_states[0].resource_levels == {"food": 40, "tools": 30}
    assert candidate.faction_states[1].resource_levels == {"food": 40, "tools": 40}
    assert candidate.faction_states[0].influence == 52
    assert candidate.faction_states[0].cohesion == 51
    assert candidate.faction_relations[0].score == 3
    assert candidate.faction_relations[0].last_event_id == ""
    assert candidate.faction_states[0].last_event_id == ""
    assert candidate.faction_states[0].last_updated_turn == 0
    assert candidate.events == context.state.events
    assert candidate.npc_memories == context.state.npc_memories
    assert candidate.turn_index == context.state.turn_index
    assert result.consumed_minutes == 0
    assert context.state.model_dump(mode="json") == before
    assert run(context, request, proposal).model_dump(mode="json") == result.model_dump(mode="json")
    candidate.faction_states[0].resource_levels["food"] = 0
    assert context.state.model_dump(mode="json") == before


@pytest.mark.parametrize(("key", "value", "reason"), [
    ("influence_delta", 11, "group_parameters_invalid"),
    ("cohesion_delta", True, "group_parameters_invalid"),
    ("source_event_id", "unknown", "group_source_evidence_required"),
    ("unknown", 1, "group_parameters_unsupported"),
])
def test_group_parameter_rejections_are_atomic(key, value, reason):
    context, request, proposal = make_case()
    proposal = proposal.model_copy(update={"payload": proposal.payload.model_copy(update={
        "parameters": [item for item in proposal.payload.parameters if item.key != key]
        + [ActionParameter(key=key, value=value)]
    })})
    before = context.state.model_dump(mode="json")
    result = run(context, request, proposal)
    assert result.status == "blocked" and result.reason_code == reason
    assert result.candidate_state.model_dump(mode="json") == before
    assert result.candidate_state is not context.state
    assert context.state.model_dump(mode="json") == before


def test_group_rejects_ambiguous_source_when_legacy_selection_missing():
    context, request, proposal = make_case()
    proposal = proposal.model_copy(update={"payload": proposal.payload.model_copy(update={
        "parameters": [item for item in proposal.payload.parameters if item.key != "source_event_id"]
    })})
    result = run(context, request, proposal)
    assert result.status == "blocked"
    assert result.reason_code == "group_source_evidence_required"


@pytest.mark.parametrize(("field", "reason"), [
    ("balance", "group_resource_invalid"), ("influence", "group_social_invalid"),
])
def test_group_blocks_entire_action_if_any_numeric_check_fails(field, reason):
    context, request, proposal = make_case()
    if field == "balance":
        context.state.faction_states[1].resource_levels["tools"] = 5
    else:
        context.state.faction_states[0].influence = 99
    before = context.state.model_dump(mode="json")
    result = run(context, request, proposal)
    assert result.status == "blocked" and result.reason_code == reason
    assert result.candidate_state.model_dump(mode="json") == before
    assert context.state.model_dump(mode="json") == before
