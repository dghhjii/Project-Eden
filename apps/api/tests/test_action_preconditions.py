from __future__ import annotations

import pytest

from app.domain.actions import (
    ActionProposal,
    ActionRequest,
    GroupOperationActionPayload,
    InteractionActionPayload,
    PlanStepActionPayload,
    RuleActionPayload,
)
from app.domain.entities import EntityDefinition, EntityRef, EntityState
from app.schemas import (
    CharacterProfile,
    NPCScheduleEntry,
    NPCTravelRecord,
    WorldDefinition,
    WorldEventRecord,
    WorldFaction,
    WorldLocation,
    WorldState,
    WorldBible,
)
from app.services.action_preconditions import (
    ActionPreconditionIssue,
    ActionPreconditionResult,
    build_action_validation_context,
)


def make_world() -> WorldDefinition:
    return WorldDefinition(
        id="world-1",
        title="Test world",
        tagline="A test setting",
        premise="A genre-neutral fixture",
        setting="Anywhere",
        protagonist_name="Player",
        protagonist_role="protagonist",
        opening_narration="",
        opening_line="",
        world_bible=WorldBible(
            characters=[
                CharacterProfile(id="player", name="Player"),
                CharacterProfile(id="npc-1", name="Companion"),
            ],
            factions=[WorldFaction(id="guild", name="Guild", goal="Protect members")],
            locations=[WorldLocation(id="square", name="Square", description="Town square")],
            entities=[
                EntityDefinition(
                    ref=EntityRef(kind="artifact", id="orb"),
                    name="Orb",
                    description="A portable artifact",
                )
            ],
        ),
    )


def make_state() -> WorldState:
    return WorldState(
        turn_index=3,
        current_location_id="square",
        events=[
            WorldEventRecord(
                id="event-1",
                turn_index=2,
                summary="The party arrived",
                known_by_character_ids=["player", "npc-1"],
            )
        ],
        entity_states=[
            EntityState(
                ref=EntityRef(kind="artifact", id="orb"),
                location_ref=EntityRef(kind="location", id="square"),
            )
        ],
    )


def test_context_builder_indexes_legacy_and_extension_entities() -> None:
    context = build_action_validation_context(make_world(), make_state())

    assert context.entity_catalog.get(EntityRef(kind="character", id="player")) is not None
    assert context.entity_catalog.get(EntityRef(kind="faction", id="guild")) is not None
    assert context.entity_catalog.get(EntityRef(kind="location", id="square")) is not None
    assert context.entity_catalog.get(EntityRef(kind="artifact", id="orb")) is not None
    assert context.entities_by_key["character:player"].name == "Player"
    assert context.entities_by_key["artifact:orb"].name == "Orb"
    assert context.entity_states_by_key["artifact:orb"].location_ref == EntityRef(
        kind="location", id="square"
    )
    assert context.events_by_id["event-1"].turn_index == 2
    assert context.characters_by_id["npc-1"].name == "Companion"
    assert context.factions_by_id["guild"].name == "Guild"
    assert context.locations_by_id["square"].name == "Square"
    assert context.protagonist_character_ids == ("player",)


def test_context_builder_returns_independent_read_only_snapshots() -> None:
    world = make_world()
    state = make_state()

    context = build_action_validation_context(world, state)

    world.world_bible.characters[0].name = "Changed after build"
    state.events[0].summary = "Changed after build"
    state.entity_states[0].location_ref = None

    assert context.world.world_bible.characters[0].name == "Player"
    assert context.state.events[0].summary == "The party arrived"
    assert context.state.entity_states[0].location_ref == EntityRef(
        kind="location", id="square"
    )
    with pytest.raises(TypeError):
        context.entities_by_key["character:intruder"] = context.entities_by_key["character:player"]


def test_context_builder_rejects_duplicate_event_ids() -> None:
    state = make_state()
    state.events.append(state.events[0].model_copy(deep=True))

    with pytest.raises(ValueError, match="duplicate event IDs"):
        build_action_validation_context(make_world(), state)


def test_context_builder_rejects_extension_state_without_definition() -> None:
    state = make_state()
    state.entity_states[0].ref = EntityRef(kind="artifact", id="missing")

    with pytest.raises(ValueError, match="unknown entity"):
        build_action_validation_context(make_world(), state)


def test_context_builder_preserves_ambiguous_protagonist_matches_for_later_validation() -> None:
    world = make_world()
    world.world_bible.characters.append(CharacterProfile(id="player-2", name="Player"))

    context = build_action_validation_context(world, make_state())

    assert context.protagonist_character_ids == ("player", "player-2")


def test_precondition_issue_and_result_are_stable_and_serializable() -> None:
    issue = ActionPreconditionIssue(
        code="actor_unresolved",
        field="actor_ref",
        subject_ref=EntityRef(kind="character", id="unknown"),
        message="The actor does not exist in this world.",
    )
    blocked = ActionPreconditionResult(
        action_id="action-1",
        proposal_id="proposal-1",
        issues=[issue],
    )
    ready = ActionPreconditionResult(
        action_id="action-2",
        proposal_id="proposal-2",
    )

    assert blocked.is_valid is False
    assert blocked.ready is False
    assert ready.is_valid is True
    assert ready.ready is True
    assert blocked.model_dump(mode="json") == {
        "action_id": "action-1",
        "proposal_id": "proposal-1",
        "issues": [
            {
                "code": "actor_unresolved",
                "field": "actor_ref",
                "subject_ref": {"kind": "character", "id": "unknown"},
                "message": "The actor does not exist in this world.",
            }
        ],
        "is_valid": False,
        "ready": False,
    }



def make_request(
    *,
    actor_ref: EntityRef | None = None,
    requested_by: str = "player",
    target_refs: list[EntityRef] | None = None,
    participant_refs: list[EntityRef] | None = None,
    location_ref: EntityRef | None = None,
    evidence_event_ids: list[str] | None = None,
    expected_turn_index: int = 3,
    omit_location: bool = False,
    omit_evidence: bool = False,
) -> ActionRequest:
    return ActionRequest(
        action_id="action-1",
        intent="inspect the target",
        actor_ref=actor_ref or EntityRef(kind="character", id="player"),
        target_refs=target_refs if target_refs is not None else [
            EntityRef(kind="character", id="npc-1")
        ],
        participant_refs=participant_refs or [],
        location_ref=(None if omit_location else (location_ref or EntityRef(kind="location", id="square"))),
        requested_by=requested_by,
        evidence_event_ids=([] if omit_evidence else (evidence_event_ids or ["event-1"])),
        expected_turn_index=expected_turn_index,
    )


def make_proposal(
    *,
    action_id: str = "action-1",
    target_refs: list[EntityRef] | None = None,
    participant_refs: list[EntityRef] | None = None,
    location_ref: EntityRef | None = None,
    action_kind: str = "player.rule",
    payload=None,
    omit_location: bool = False,
) -> ActionProposal:
    return ActionProposal(
        proposal_id="proposal-1",
        action_id=action_id,
        action_kind=action_kind,
        target_refs=target_refs if target_refs is not None else [
            EntityRef(kind="character", id="npc-1")
        ],
        participant_refs=participant_refs or [],
        location_ref=(None if omit_location else (location_ref or EntityRef(kind="location", id="square"))),
        payload=payload or RuleActionPayload(rule_id="inspect"),
    )


def issue_codes(result: ActionPreconditionResult) -> set[str]:
    return {issue.code for issue in result.issues}


def test_valid_player_request_and_proposal_pass_identity_and_reference_checks() -> None:
    from app.services.action_preconditions import validate_action_preconditions

    context = build_action_validation_context(make_world(), make_state())
    result = validate_action_preconditions(
        context,
        make_request(),
        make_proposal(),
    )

    assert result.is_valid is True
    assert result.issues == []


def test_stale_turn_stops_dependent_validation() -> None:
    from app.services.action_preconditions import validate_action_preconditions

    context = build_action_validation_context(make_world(), make_state())
    request = make_request(expected_turn_index=2)
    proposal = make_proposal(action_id="wrong-action")

    result = validate_action_preconditions(context, request, proposal)

    assert issue_codes(result) == {"stale_turn"}
    assert result.issues[0].field == "request.expected_turn_index"


def test_unsupported_world_state_schema_stops_validation() -> None:
    from app.services.action_preconditions import validate_action_preconditions

    state = make_state()
    state.schema_version = 11
    context = build_action_validation_context(make_world(), state)

    result = validate_action_preconditions(context, make_request(), make_proposal())

    assert issue_codes(result) == {"unsupported_state_schema"}


def test_proposal_must_match_trusted_request() -> None:
    from app.services.action_preconditions import validate_action_preconditions

    context = build_action_validation_context(make_world(), make_state())
    result = validate_action_preconditions(
        context,
        make_request(),
        make_proposal(action_id="different-action"),
    )

    assert issue_codes(result) == {"proposal_request_invalid"}


def test_unknown_requested_target_participant_location_and_evidence_are_reported() -> None:
    from app.services.action_preconditions import validate_action_preconditions

    context = build_action_validation_context(make_world(), make_state())
    target = EntityRef(kind="character", id="missing-target")
    participant = EntityRef(kind="character", id="missing-participant")
    location = EntityRef(kind="location", id="missing-location")
    request = make_request(
        target_refs=[target],
        participant_refs=[participant],
        location_ref=location,
        evidence_event_ids=["missing-event"],
    )
    proposal = make_proposal(
        target_refs=[target],
        participant_refs=[participant],
        location_ref=location,
    )

    result = validate_action_preconditions(context, request, proposal)

    assert issue_codes(result) == {
        "target_unresolved",
        "participant_unresolved",
        "location_unresolved",
        "evidence_event_unresolved",
    }


def test_player_actor_must_resolve_to_the_unique_protagonist() -> None:
    from app.services.action_preconditions import validate_action_preconditions

    world = make_world()
    world.protagonist_name = "Missing protagonist"
    context = build_action_validation_context(world, make_state())

    result = validate_action_preconditions(context, make_request(), make_proposal())

    assert "player_actor_unresolved" in issue_codes(result)


def test_ambiguous_protagonist_is_rejected_without_selecting_first_match() -> None:
    from app.services.action_preconditions import validate_action_preconditions

    world = make_world()
    world.world_bible.characters.append(CharacterProfile(id="player-2", name="Player"))
    context = build_action_validation_context(world, make_state())

    result = validate_action_preconditions(context, make_request(), make_proposal())

    assert "player_actor_ambiguous" in issue_codes(result)


def test_player_request_cannot_bind_another_character_as_actor() -> None:
    from app.services.action_preconditions import validate_action_preconditions

    context = build_action_validation_context(make_world(), make_state())
    request = make_request(
        actor_ref=EntityRef(kind="character", id="npc-1"),
        target_refs=[],
    )

    result = validate_action_preconditions(
        context, request, make_proposal(target_refs=[])
    )

    assert "actor_not_player" in issue_codes(result)


def test_npc_request_requires_a_non_player_character_actor() -> None:
    from app.services.action_preconditions import validate_action_preconditions

    context = build_action_validation_context(make_world(), make_state())
    player_request = make_request(requested_by="npc")

    result = validate_action_preconditions(context, player_request, make_proposal())

    assert "npc_actor_is_player" in issue_codes(result)


def test_group_request_requires_an_existing_faction_or_organization_actor() -> None:
    from app.services.action_preconditions import validate_action_preconditions

    context = build_action_validation_context(make_world(), make_state())
    request = make_request(
        actor_ref=EntityRef(kind="faction", id="guild"),
        requested_by="group",
        target_refs=[],
        omit_location=True,
        omit_evidence=True,
    )
    proposal = make_proposal(target_refs=[], omit_location=True)

    result = validate_action_preconditions(context, request, proposal)

    assert result.is_valid is True


def test_group_request_rejects_character_actor() -> None:
    from app.services.action_preconditions import validate_action_preconditions

    context = build_action_validation_context(make_world(), make_state())
    request = make_request(
        actor_ref=EntityRef(kind="character", id="npc-1"),
        requested_by="group",
        target_refs=[],
    )

    result = validate_action_preconditions(
        context, request, make_proposal(target_refs=[])
    )

    assert "actor_kind_mismatch" in issue_codes(result)


def test_system_request_accepts_only_the_reserved_synthetic_actor() -> None:
    from app.services.action_preconditions import validate_action_preconditions

    context = build_action_validation_context(make_world(), make_state())
    trusted = make_request(
        actor_ref=EntityRef(kind="system", id="runtime"),
        requested_by="system",
        target_refs=[],
        location_ref=None,
        evidence_event_ids=[],
    )
    forged = make_request(
        actor_ref=EntityRef(kind="system", id="forged"),
        requested_by="system",
        target_refs=[],
        location_ref=None,
        evidence_event_ids=[],
    )
    proposal = make_proposal(target_refs=[], location_ref=None)

    trusted_result = validate_action_preconditions(context, trusted, proposal)
    forged_result = validate_action_preconditions(context, forged, proposal)

    assert trusted_result.is_valid is True
    assert "system_actor_invalid" in issue_codes(forged_result)


def test_unknown_actor_reference_is_rejected() -> None:
    from app.services.action_preconditions import validate_action_preconditions

    context = build_action_validation_context(make_world(), make_state())
    request = make_request(
        actor_ref=EntityRef(kind="character", id="missing-actor"),
        requested_by="npc",
    )

    result = validate_action_preconditions(context, request, make_proposal())

    assert issue_codes(result) == {"actor_unresolved"}
    assert sum(issue.code == "actor_unresolved" for issue in result.issues) == 1

def test_group_request_accepts_an_extension_organization_actor() -> None:
    from app.services.action_preconditions import validate_action_preconditions

    world = make_world()
    world.world_bible.entities.append(
        EntityDefinition(
            ref=EntityRef(kind="organization", id="club"),
            name="Campus Club",
        )
    )
    context = build_action_validation_context(world, make_state())
    request = make_request(
        actor_ref=EntityRef(kind="organization", id="club"),
        requested_by="group",
        target_refs=[],
        omit_evidence=True,
    )
    proposal = make_proposal(target_refs=[])

    result = validate_action_preconditions(context, request, proposal)

    assert result.is_valid is True



def make_presence_world() -> WorldDefinition:
    world = make_world()
    world.world_bible.locations.append(
        WorldLocation(id="archive", name="Archive", description="A quiet archive")
    )
    world.world_bible.characters[1].daily_schedule = [
        NPCScheduleEntry(
            id="npc-square",
            start_minute=480,
            end_minute=720,
            location_id="square",
            activity="Reviewing records",
        )
    ]
    return world


def make_npc_interaction(
    *,
    location_id: str = "square",
    target_ref: EntityRef | None = None,
    participant_refs: list[EntityRef] | None = None,
) -> ActionProposal:
    target = target_ref or EntityRef(kind="character", id="player")
    return make_proposal(
        target_refs=[target],
        participant_refs=participant_refs or [],
        location_ref=EntityRef(kind="location", id=location_id),
        action_kind="npc.interaction",
        payload=InteractionActionPayload(
            interaction_kind="conversation",
            summary="Discuss the evidence",
        ),
    )


def make_npc_interaction_request(
    *,
    location_id: str = "square",
    target_ref: EntityRef | None = None,
    participant_refs: list[EntityRef] | None = None,
) -> ActionRequest:
    target = target_ref or EntityRef(kind="character", id="player")
    return make_request(
        actor_ref=EntityRef(kind="character", id="npc-1"),
        requested_by="npc",
        target_refs=[target],
        participant_refs=participant_refs or [],
        location_ref=EntityRef(kind="location", id=location_id),
    )


def test_npc_interaction_requires_actor_and_target_to_be_physically_copresent() -> None:
    from app.services.action_preconditions import validate_action_preconditions

    world = make_presence_world()
    state = make_state()
    context = build_action_validation_context(world, state)

    result = validate_action_preconditions(
        context,
        make_npc_interaction_request(),
        make_npc_interaction(),
    )

    assert result.is_valid is True


def test_npc_interaction_rejects_target_at_another_location() -> None:
    from app.services.action_preconditions import validate_action_preconditions

    world = make_presence_world()
    state = make_state()
    state.current_location_id = "archive"
    context = build_action_validation_context(world, state)

    result = validate_action_preconditions(
        context,
        make_npc_interaction_request(),
        make_npc_interaction(),
    )

    assert "target_not_present" in issue_codes(result)


def test_npc_interaction_rejects_npc_without_resolved_schedule_or_travel_presence() -> None:
    from app.services.action_preconditions import validate_action_preconditions

    world = make_world()
    context = build_action_validation_context(world, make_state())

    result = validate_action_preconditions(
        context,
        make_npc_interaction_request(),
        make_npc_interaction(),
    )

    assert "actor_not_present" in issue_codes(result)


def test_npc_interaction_uses_travel_aware_presence_not_stale_cached_presence() -> None:
    from app.schemas import NPCPresenceRecord
    from app.services.action_preconditions import validate_action_preconditions

    world = make_presence_world()
    state = make_state()
    state.npc_presence = [
        NPCPresenceRecord(
            character_id="npc-1",
            location_id="archive",
            activity="stale cached location",
        )
    ]
    context = build_action_validation_context(world, state)

    result = validate_action_preconditions(
        context,
        make_npc_interaction_request(location_id="archive"),
        make_npc_interaction(location_id="archive"),
    )

    assert "actor_not_present" in issue_codes(result)


def test_npc_interaction_rejects_actor_in_transit_even_if_schedule_has_origin_location() -> None:
    from app.services.action_preconditions import validate_action_preconditions

    world = make_presence_world()
    state = make_state()
    state.minute_of_day = 500
    state.npc_travel = [
        NPCTravelRecord(
            character_id="npc-1",
            plan_id="plan-1",
            step_id="travel-1",
            from_location_id="square",
            to_location_id="archive",
            departure_absolute_minute=480,
            arrival_absolute_minute=540,
        )
    ]
    context = build_action_validation_context(world, state)

    result = validate_action_preconditions(
        context,
        make_npc_interaction_request(),
        make_npc_interaction(),
    )

    assert "actor_not_present" in issue_codes(result)


def test_npc_plan_travel_checks_origin_presence_not_destination_presence() -> None:
    from app.services.action_preconditions import validate_action_preconditions

    world = make_presence_world()
    context = build_action_validation_context(world, make_state())
    request = make_request(
        actor_ref=EntityRef(kind="character", id="npc-1"),
        requested_by="npc",
        target_refs=[],
        evidence_event_ids=["event-1"],
        location_ref=EntityRef(kind="location", id="archive"),
    )
    proposal = make_proposal(
        target_refs=[],
        location_ref=EntityRef(kind="location", id="archive"),
        action_kind="npc.plan_step",
        payload=PlanStepActionPayload(
            plan_id="plan-1",
            step_id="travel-1",
            operation_kind="travel",
        ),
    )

    result = validate_action_preconditions(context, request, proposal)

    assert result.is_valid is True


def test_npc_plan_nontravel_step_requires_actor_at_step_location() -> None:
    from app.services.action_preconditions import validate_action_preconditions

    world = make_presence_world()
    context = build_action_validation_context(world, make_state())
    request = make_request(
        actor_ref=EntityRef(kind="character", id="npc-1"),
        requested_by="npc",
        target_refs=[],
        evidence_event_ids=["event-1"],
        location_ref=EntityRef(kind="location", id="archive"),
    )
    proposal = make_proposal(
        target_refs=[],
        location_ref=EntityRef(kind="location", id="archive"),
        action_kind="npc.plan_step",
        payload=PlanStepActionPayload(
            plan_id="plan-1",
            step_id="investigate-1",
            operation_kind="investigate",
        ),
    )

    result = validate_action_preconditions(context, request, proposal)

    assert "actor_not_present" in issue_codes(result)


def test_group_operation_requires_each_character_representative_at_declared_location() -> None:
    from app.services.action_preconditions import validate_action_preconditions

    world = make_presence_world()
    context = build_action_validation_context(world, make_state())
    representative = EntityRef(kind="character", id="npc-1")
    request = make_request(
        actor_ref=EntityRef(kind="faction", id="guild"),
        requested_by="group",
        target_refs=[],
        participant_refs=[representative],
        location_ref=EntityRef(kind="location", id="archive"),
    )
    proposal = make_proposal(
        target_refs=[],
        participant_refs=[representative],
        location_ref=EntityRef(kind="location", id="archive"),
        action_kind="group.operation",
        payload=GroupOperationActionPayload(
            operation_kind="diplomacy",
            summary="Meet at the archive",
        ),
    )

    result = validate_action_preconditions(context, request, proposal)

    assert "participant_not_present" in issue_codes(result)


def test_group_operation_without_declared_location_does_not_force_representative_copresence() -> None:
    from app.services.action_preconditions import validate_action_preconditions

    world = make_presence_world()
    context = build_action_validation_context(world, make_state())
    representative = EntityRef(kind="character", id="npc-1")
    request = make_request(
        actor_ref=EntityRef(kind="faction", id="guild"),
        requested_by="group",
        target_refs=[],
        participant_refs=[representative],
        omit_location=True,
        omit_evidence=True,
    )
    proposal = make_proposal(
        target_refs=[],
        participant_refs=[representative],
        action_kind="group.operation",
        payload=GroupOperationActionPayload(
            operation_kind="internal_reform",
            summary="Coordinate remotely",
        ),
        omit_location=True,
    )

    result = validate_action_preconditions(context, request, proposal)

    assert result.is_valid is True


def test_npc_interaction_requires_extension_entity_target_at_the_action_location() -> None:
    from app.services.action_preconditions import validate_action_preconditions

    world = make_presence_world()
    world.world_bible.characters[1].daily_schedule = [
        NPCScheduleEntry(
            id="npc-archive",
            start_minute=480,
            end_minute=720,
            location_id="archive",
            activity="Catalog artifacts",
        )
    ]
    state = make_state()
    state.entity_states[0].location_ref = EntityRef(kind="location", id="square")
    target = EntityRef(kind="artifact", id="orb")
    context = build_action_validation_context(world, state)

    result = validate_action_preconditions(
        context,
        make_npc_interaction_request(location_id="archive", target_ref=target),
        make_npc_interaction(location_id="archive", target_ref=target),
    )

    assert "target_not_present" in issue_codes(result)


def test_evidence_from_a_future_turn_is_rejected() -> None:
    from app.services.action_preconditions import validate_action_preconditions

    state = make_state()
    state.events[0].turn_index = state.turn_index + 1
    context = build_action_validation_context(make_world(), state)

    result = validate_action_preconditions(context, make_request(), make_proposal())

    assert "evidence_event_future" in issue_codes(result)


def test_npc_actor_must_know_each_evidence_event() -> None:
    from app.services.action_preconditions import validate_action_preconditions

    world = make_presence_world()
    state = make_state()
    state.events[0].known_by_character_ids = ["player"]
    context = build_action_validation_context(world, state)
    request = make_request(
        actor_ref=EntityRef(kind="character", id="npc-1"),
        requested_by="npc",
        target_refs=[],
    )

    result = validate_action_preconditions(
        context,
        request,
        make_proposal(target_refs=[]),
    )

    assert "evidence_not_known" in issue_codes(result)


def test_npc_interaction_requires_shared_knowledge_for_every_character_participant() -> None:
    from app.services.action_preconditions import validate_action_preconditions

    world = make_presence_world()
    state = make_state()
    state.events[0].known_by_character_ids = ["npc-1"]
    context = build_action_validation_context(world, state)

    result = validate_action_preconditions(
        context,
        make_npc_interaction_request(),
        make_npc_interaction(),
    )

    assert "evidence_not_known" in issue_codes(result)


def test_group_evidence_must_be_known_by_each_actual_representative() -> None:
    from app.services.action_preconditions import validate_action_preconditions

    world = make_presence_world()
    state = make_state()
    state.events[0].known_by_character_ids = ["player"]
    context = build_action_validation_context(world, state)
    representative = EntityRef(kind="character", id="npc-1")
    request = make_request(
        actor_ref=EntityRef(kind="faction", id="guild"),
        requested_by="group",
        target_refs=[],
        participant_refs=[representative],
    )
    proposal = make_proposal(
        target_refs=[],
        participant_refs=[representative],
        action_kind="group.operation",
        payload=GroupOperationActionPayload(
            operation_kind="diplomacy",
            summary="Act on a known event",
        ),
    )

    result = validate_action_preconditions(context, request, proposal)

    assert "evidence_not_known" in issue_codes(result)


def test_extension_entity_without_a_formal_knowledge_component_cannot_claim_event_knowledge() -> None:
    from app.services.action_preconditions import validate_action_preconditions

    world = make_presence_world()
    context = build_action_validation_context(world, make_state())
    target = EntityRef(kind="artifact", id="orb")

    result = validate_action_preconditions(
        context,
        make_npc_interaction_request(target_ref=target),
        make_npc_interaction(target_ref=target),
    )

    assert "evidence_knowledge_unavailable" in issue_codes(result)


def test_player_rule_does_not_receive_a_blanket_same_location_requirement_in_f2_3_c() -> None:
    from app.services.action_preconditions import validate_action_preconditions

    world = make_presence_world()
    context = build_action_validation_context(world, make_state())
    request = make_request(
        target_refs=[EntityRef(kind="character", id="npc-1")],
        location_ref=EntityRef(kind="location", id="archive"),
    )
    proposal = make_proposal(
        target_refs=[EntityRef(kind="character", id="npc-1")],
        location_ref=EntityRef(kind="location", id="archive"),
    )

    result = validate_action_preconditions(context, request, proposal)

    assert result.is_valid is True


def test_precondition_validation_does_not_mutate_world_or_state() -> None:
    from app.services.action_preconditions import validate_action_preconditions

    world = make_presence_world()
    state = make_state()
    world_before = world.model_dump(mode="json")
    state_before = state.model_dump(mode="json")
    context = build_action_validation_context(world, state)

    validate_action_preconditions(context, make_request(), make_proposal())

    assert world.model_dump(mode="json") == world_before
    assert state.model_dump(mode="json") == state_before



def test_system_action_still_rejects_future_evidence_without_character_ownership() -> None:
    from app.services.action_preconditions import validate_action_preconditions

    state = make_state()
    state.events[0].turn_index = state.turn_index + 1
    context = build_action_validation_context(make_world(), state)
    request = make_request(
        actor_ref=EntityRef(kind="system", id="runtime"),
        requested_by="system",
        target_refs=[],
    )

    result = validate_action_preconditions(
        context,
        request,
        make_proposal(target_refs=[]),
    )

    assert issue_codes(result) == {"evidence_event_future"}


def test_group_evidence_requires_an_actual_representative_member() -> None:
    from app.services.action_preconditions import validate_action_preconditions

    context = build_action_validation_context(make_world(), make_state())
    request = make_request(
        actor_ref=EntityRef(kind="faction", id="guild"),
        requested_by="group",
        target_refs=[],
    )

    result = validate_action_preconditions(
        context,
        request,
        make_proposal(target_refs=[]),
    )

    assert issue_codes(result) == {"group_evidence_representative_missing"}
