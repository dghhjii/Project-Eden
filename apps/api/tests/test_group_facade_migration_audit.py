"""Characterize same-turn evidence and sequential faction effects after facade delegation.

These tests pin the legacy facade's valid behavior and the existing external
future-evidence gate separately. Do not loosen the public validator to make
a same-turn internal acceptance path pass.
"""
import pytest

from app.compat.legacy_actions import adapt_faction_action_proposal
from app.domain.actions import ActionRequest
from app.domain.entities import EntityRef
from app.schemas import (
    CharacterProfile, FactionActionProposal, NPCScheduleEntry, StateDelta,
    WorldBible, WorldDefinition, WorldFaction, WorldLocation,
)
from app.services.action_preconditions import (
    build_action_validation_context, validate_action_preconditions,
)
from app.services.action_executor import ActionExecutor
from app.schemas import WorldEventRecord
from app.services.state_engine import apply_state_delta, create_initial_world_state


def make_world():
    def schedule():
        return [NPCScheduleEntry(id="shift", start_minute=480, end_minute=720,
                                 location_id="square", activity="work")]

    return WorldDefinition(
        id="group-facade-audit", title="Audit", tagline="Test", premise="Test",
        setting="Any genre", protagonist_name="Player", protagonist_role="protagonist",
        opening_narration="", opening_line="",
        world_bible=WorldBible(
            characters=[
                CharacterProfile(id="player", name="Player"),
                CharacterProfile(id="a", name="A", faction_ids=["alpha"], daily_schedule=schedule()),
                CharacterProfile(id="b", name="B", faction_ids=["beta"], daily_schedule=schedule()),
            ],
            factions=[
                WorldFaction(id="alpha", name="Alpha", goal="Work", resources=["food", "tools"]),
                WorldFaction(id="beta", name="Beta", goal="Work", resources=["food", "tools"]),
            ],
            locations=[WorldLocation(id="square", name="Square", description="Square")],
        ),
    )


def test_group_facade_resolves_accepted_same_turn_aliases_and_chains_balances():
    world = make_world()
    initial = create_initial_world_state(world)
    snapshot = initial.model_dump(mode="json")
    delta = StateDelta(
        time_advance_minutes=0,
        npc_interactions=[{
            "id": "talk", "actor_character_id": "a", "target_character_id": "b",
            "location_id": "square", "summary": "Discuss an exchange",
        }],
        faction_actions=[
            {
                "id": "trade", "faction_id": "alpha", "target_faction_id": "beta",
                "action_type": "trade", "actor_character_ids": ["a"],
                "target_character_ids": ["b"], "summary": "Trade resources",
                "source_event_id": "talk", "resource_deltas": {"food": -20, "tools": 20},
                "target_resource_deltas": {"food": 20, "tools": -20},
            },
            {
                "id": "use-tools", "faction_id": "beta", "action_type": "internal_reform",
                "actor_character_ids": ["b"], "summary": "Use received information",
                "source_event_id": "trade", "resource_deltas": {"tools": -20},
            },
        ],
    )
    calls = []
    real_execute = ActionExecutor.execute

    def capture(self, context, request, proposal, precondition_result):
        before = context.state.model_dump(mode="json")
        result = real_execute(self, context, request, proposal, precondition_result)
        calls.append((
            request.action_id,
            request.evidence_event_ids,
            context.accepted_same_turn_event_ids,
            context.application_turn_index,
            result.status,
        ))
        assert context.state.model_dump(mode="json") == before
        assert result.candidate_state.events == context.state.events
        assert result.candidate_state.npc_memories == context.state.npc_memories
        assert result.candidate_state.minute_of_day == context.state.minute_of_day
        return result

    original_execute = ActionExecutor.execute
    ActionExecutor.execute = capture
    try:
        result, warnings = apply_state_delta(world, initial, delta, turn_index=1)
    finally:
        ActionExecutor.execute = original_execute
    assert warnings == []
    assert len(calls) == 3
    assert calls[0][0] == "turn-1-npc-interaction-talk"
    assert calls[0][1] == []
    assert calls[0][2] == frozenset()
    assert calls[0][3] is None and calls[0][4] == "accepted"
    assert calls[1][0] == "turn-1-faction-action-trade"
    assert calls[1][1] == ["turn-1-npc-interaction-talk"]
    assert calls[1][2] == frozenset({"turn-1-npc-interaction-talk"})
    assert calls[1][3] == 1 and calls[1][4] == "accepted"
    assert calls[2][0] == "turn-1-faction-action-use-tools"
    assert calls[2][1] == ["turn-1-faction-action-trade"]
    assert calls[2][2] == frozenset({
        "turn-1-npc-interaction-talk", "turn-1-faction-action-trade",
    })
    assert calls[2][3] == 1 and calls[2][4] == "accepted"
    factions = {item.faction_id: item for item in result.faction_states}
    assert factions["alpha"].resource_levels == {"food": 30, "tools": 70}
    assert factions["beta"].resource_levels == {"food": 70, "tools": 10}
    events = {event.id: event for event in result.events}
    interaction = events["turn-1-npc-interaction-talk"]
    trade = events["turn-1-faction-action-trade"]
    use_tools = events["turn-1-faction-action-use-tools"]
    assert trade.caused_by_event_ids == [interaction.id]
    assert use_tools.caused_by_event_ids == [trade.id]
    assert factions["beta"].last_event_id == use_tools.id
    assert factions["beta"].last_updated_turn == 1
    assert initial.model_dump(mode="json") == snapshot


def test_external_future_evidence_gate_remains_strict():
    world = make_world()
    initial = create_initial_world_state(world)
    accepted, warnings = apply_state_delta(
        world, initial, StateDelta(time_advance_minutes=0, npc_interactions=[{
            "id": "talk", "actor_character_id": "a", "target_character_id": "b",
            "location_id": "square", "summary": "Talk",
        }]), turn_index=1,
    )
    assert warnings == []
    event_id = "turn-1-npc-interaction-talk"
    legacy = FactionActionProposal(
        id="reform", faction_id="alpha", actor_character_ids=["a"],
        action_type="internal_reform", summary="Reform", source_event_id=event_id,
    )
    for snapshot, valid in [
        (accepted.model_copy(update={"turn_index": 0}, deep=True), False),
        (accepted, True),
    ]:
        context = build_action_validation_context(world, snapshot)
        request = ActionRequest(
            action_id="attempt", intent="Reform", actor_ref=EntityRef(kind="faction", id="alpha"),
            participant_refs=[EntityRef(kind="character", id="a")],
            requested_by="group", expected_turn_index=snapshot.turn_index,
            evidence_event_ids=[event_id],
        )
        proposal = adapt_faction_action_proposal(legacy, request, context.entity_catalog)
        result = validate_action_preconditions(context, request, proposal)
        assert result.is_valid is valid
        if not valid:
            assert any(issue.code == "evidence_event_future" for issue in result.issues)



def test_trusted_same_turn_evidence_is_narrow_and_external_future_gate_stays_closed():
    world = make_world()
    initial = create_initial_world_state(world)
    in_progress = initial.model_copy(deep=True)
    event_id = "turn-1-npc-interaction-talk"
    in_progress.events.append(WorldEventRecord(
        id=event_id, turn_index=1, summary="Accepted in this apply call",
        participant_character_ids=["a", "b"], known_by_character_ids=["a", "b"],
        event_type="npc_interaction",
    ))
    legacy = FactionActionProposal(
        id="reform", faction_id="alpha", actor_character_ids=["a"],
        action_type="internal_reform", summary="Reform", source_event_id=event_id,
    )
    request = ActionRequest(
        action_id="attempt", intent="Reform", actor_ref=EntityRef(kind="faction", id="alpha"),
        participant_refs=[EntityRef(kind="character", id="a")],
        requested_by="group", expected_turn_index=in_progress.turn_index,
        evidence_event_ids=[event_id],
    )

    ordinary = build_action_validation_context(world, in_progress)
    ordinary_proposal = adapt_faction_action_proposal(legacy, request, ordinary.entity_catalog)
    rejected = validate_action_preconditions(ordinary, request, ordinary_proposal)
    assert any(issue.code == "evidence_event_future" for issue in rejected.issues)

    trusted = build_action_validation_context(
        world, in_progress,
        accepted_same_turn_event_ids=[event_id],
        application_turn_index=1,
    )
    trusted_proposal = adapt_faction_action_proposal(legacy, request, trusted.entity_catalog)
    assert validate_action_preconditions(trusted, request, trusted_proposal).is_valid

    in_progress.events.append(WorldEventRecord(
        id="unaccepted-future", turn_index=1, summary="Not accepted by the facade",
        participant_character_ids=["a"], known_by_character_ids=["a"],
        event_type="faction_action",
    ))
    mixed_request = request.model_copy(update={
        "evidence_event_ids": [event_id, "unaccepted-future"],
    })
    mixed_context = build_action_validation_context(
        world, in_progress,
        accepted_same_turn_event_ids=[event_id],
        application_turn_index=1,
    )
    mixed_proposal = adapt_faction_action_proposal(legacy, mixed_request, mixed_context.entity_catalog)
    mixed_result = validate_action_preconditions(mixed_context, mixed_request, mixed_proposal)
    assert any(issue.code == "evidence_event_future" for issue in mixed_result.issues)

    with pytest.raises(ValueError):
        build_action_validation_context(
            world, in_progress,
            accepted_same_turn_event_ids=["unaccepted-future"],
            application_turn_index=2,
        )
