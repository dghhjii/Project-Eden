from __future__ import annotations

import json

import pytest

from app.domain.actions import (
    ActionParameter,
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
    NPCPlanRecord,
    NPCPlanStepRecord,
    NPCScheduleEntry,
    NPCTravelRecord,
    FactionStateRecord,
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
            mechanics={
                "version": 1,
                "actions": {
                    "inspect": {
                        "label": "Inspect",
                        "requires_target": True,
                    }
                },
            },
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
    rule_version: int | None = 1,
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
        rule_version=rule_version,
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


def test_group_request_requires_an_existing_faction_actor_and_a_real_representative() -> None:
    from app.services.action_preconditions import validate_action_preconditions

    world = make_world()
    world.world_bible.characters[1].faction_ids = ["guild"]
    context = build_action_validation_context(world, _make_group_state("guild"))
    representative = EntityRef(kind="character", id="npc-1")
    request = make_request(
        actor_ref=EntityRef(kind="faction", id="guild"),
        requested_by="group",
        target_refs=[],
        participant_refs=[representative],
        omit_location=True,
        omit_evidence=True,
        rule_version=None,
    )
    proposal = make_proposal(
        target_refs=[],
        participant_refs=[representative],
        action_kind="group.operation",
        payload=GroupOperationActionPayload(
            operation_kind="internal_reform",
            summary="Reorganize the guild",
        ),
        omit_location=True,
    )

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

    assert "system_actor_invalid" not in issue_codes(trusted_result)
    assert "system_actor_invalid" in issue_codes(forged_result)


def test_unknown_actor_reference_is_rejected() -> None:
    from app.services.action_preconditions import validate_action_preconditions

    context = build_action_validation_context(make_world(), make_state())
    request = make_request(
        actor_ref=EntityRef(kind="character", id="missing-actor"),
        requested_by="npc",
    )

    result = validate_action_preconditions(context, request, make_proposal())

    assert "actor_unresolved" in issue_codes(result)
    assert sum(issue.code == "actor_unresolved" for issue in result.issues) == 1

def test_group_request_fails_closed_for_extension_organization_without_membership_contract() -> None:
    from app.services.action_preconditions import validate_action_preconditions

    world = make_world()
    world.world_bible.entities.append(
        EntityDefinition(
            ref=EntityRef(kind="organization", id="club"),
            name="Campus Club",
        )
    )
    context = build_action_validation_context(world, make_state())
    representative = EntityRef(kind="character", id="npc-1")
    request = make_request(
        actor_ref=EntityRef(kind="organization", id="club"),
        requested_by="group",
        target_refs=[],
        participant_refs=[representative],
        omit_evidence=True,
        rule_version=None,
    )
    proposal = make_proposal(
        target_refs=[],
        participant_refs=[representative],
        action_kind="group.operation",
        payload=GroupOperationActionPayload(
            operation_kind="internal_reform",
            summary="Coordinate the club",
        ),
    )

    result = validate_action_preconditions(context, request, proposal)

    assert "group_membership_unavailable" in issue_codes(result)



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
        rule_version=None,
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
    state = make_state()
    state.npc_plans = [
        NPCPlanRecord(
            id="plan-1",
            character_id="npc-1",
            goal_id="goal-1",
            title="Travel to the archive",
            steps=[
                NPCPlanStepRecord(
                    id="prep-1",
                    title="Prepare",
                    action_type="prepare",
                    status="completed",
                    progress=100,
                ),
                NPCPlanStepRecord(
                    id="travel-1",
                    title="Travel",
                    action_type="travel",
                    location_id="archive",
                    depends_on_step_ids=["prep-1"],
                ),
            ],
        )
    ]
    context = build_action_validation_context(world, state)
    request = make_request(
        actor_ref=EntityRef(kind="character", id="npc-1"),
        requested_by="npc",
        target_refs=[],
        evidence_event_ids=["event-1"],
        location_ref=EntityRef(kind="location", id="archive"),
        rule_version=None,
    )
    proposal = make_proposal(
        target_refs=[],
        location_ref=EntityRef(kind="location", id="archive"),
        action_kind="npc.plan_step",
        payload=PlanStepActionPayload(
            plan_id="plan-1",
            step_id="travel-1",
            operation_kind="travel",
            parameters=[
                ActionParameter(key="status", value="in_progress"),
                ActionParameter(key="progress", value=0),
                ActionParameter(key="travel_minutes", value=60),
            ],
        ),
    )

    result = validate_action_preconditions(context, request, proposal)

    assert result.is_valid is True


def test_npc_plan_nontravel_step_requires_actor_at_step_location() -> None:
    from app.services.action_preconditions import validate_action_preconditions

    world = make_presence_world()
    state = _make_npc_plan_state(step_location_id="archive")
    context = build_action_validation_context(world, state)
    request = _make_npc_plan_request(location_id="archive")
    proposal = _make_npc_plan_proposal(location_id="archive")

    result = validate_action_preconditions(context, request, proposal)

    assert "actor_not_present" in issue_codes(result)


def test_group_operation_requires_each_character_representative_at_declared_location() -> None:
    from app.services.action_preconditions import validate_action_preconditions

    world = make_presence_world()
    world.world_bible.characters[1].faction_ids = ["guild"]
    context = build_action_validation_context(world, _make_group_state("guild"))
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
    world.world_bible.characters[1].faction_ids = ["guild"]
    context = build_action_validation_context(world, _make_group_state("guild"))
    representative = EntityRef(kind="character", id="npc-1")
    request = make_request(
        actor_ref=EntityRef(kind="faction", id="guild"),
        requested_by="group",
        target_refs=[],
        participant_refs=[representative],
        omit_location=True,
        omit_evidence=True,
        rule_version=None,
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

    assert "evidence_event_future" in issue_codes(result)
    assert "action_source_mismatch" in issue_codes(result)


def test_group_evidence_requires_an_actual_representative_member() -> None:
    from app.services.action_preconditions import validate_action_preconditions

    context = build_action_validation_context(make_world(), _make_group_state("guild"))
    request = make_request(
        actor_ref=EntityRef(kind="faction", id="guild"),
        requested_by="group",
        target_refs=[],
        rule_version=None,
    )

    result = validate_action_preconditions(
        context,
        request,
        make_proposal(
            target_refs=[],
            action_kind="group.operation",
            payload=GroupOperationActionPayload(
                operation_kind="internal_reform",
                summary="Coordinate the guild",
            ),
        ),
    )

    assert "group_evidence_representative_missing" in issue_codes(result)
    assert "group_representative_missing" in issue_codes(result)

def _make_npc_plan_state(
    *,
    step_action_type: str = "investigate",
    step_location_id: str | None = "square",
    step_target_character_id: str | None = "player",
    dependency_status: str = "completed",
    step_status: str = "pending",
    step_progress: int = 0,
    plan_status: str = "active",
) -> WorldState:
    state = make_state()
    state.npc_plans = [
        NPCPlanRecord(
            id="plan-1",
            character_id="npc-1",
            goal_id="goal-1",
            title="Investigate the archive",
            status=plan_status,
            current_step_id="step-1",
            steps=[
                NPCPlanStepRecord(
                    id="prep-1",
                    title="Prepare",
                    action_type="prepare",
                    status=dependency_status,
                    progress=100 if dependency_status == "completed" else 0,
                ),
                NPCPlanStepRecord(
                    id="step-1",
                    title="Current step",
                    action_type=step_action_type,
                    location_id=step_location_id,
                    target_character_id=step_target_character_id,
                    depends_on_step_ids=["prep-1"],
                    status=step_status,
                    progress=step_progress,
                ),
            ],
        )
    ]
    return state


def _make_npc_plan_request(
    *,
    location_id: str | None = "square",
    target_refs: list[EntityRef] | None = None,
) -> ActionRequest:
    return make_request(
        actor_ref=EntityRef(kind="character", id="npc-1"),
        requested_by="npc",
        target_refs=target_refs if target_refs is not None else [
            EntityRef(kind="character", id="player")
        ],
        location_ref=(
            EntityRef(kind="location", id=location_id) if location_id else None
        ),
        omit_location=location_id is None,
        rule_version=None,
    )


def _make_npc_plan_proposal(
    *,
    operation_kind: str = "investigate",
    location_id: str | None = "square",
    target_refs: list[EntityRef] | None = None,
    status: str = "in_progress",
    progress: int = 0,
    travel_minutes: int = 60,
) -> ActionProposal:
    return make_proposal(
        target_refs=target_refs if target_refs is not None else [
            EntityRef(kind="character", id="player")
        ],
        location_ref=(
            EntityRef(kind="location", id=location_id) if location_id else None
        ),
        omit_location=location_id is None,
        action_kind="npc.plan_step",
        payload=PlanStepActionPayload(
            plan_id="plan-1",
            step_id="step-1",
            operation_kind=operation_kind,
            parameters=[
                ActionParameter(key="status", value=status),
                ActionParameter(key="progress", value=progress),
                ActionParameter(key="travel_minutes", value=travel_minutes),
            ],
        ),
    )


def _make_group_world() -> WorldDefinition:
    world = make_presence_world()
    world.world_bible.characters[1].faction_ids = ["guild"]
    world.world_bible.factions.append(
        WorldFaction(id="rival", name="Rival Guild", goal="Compete")
    )
    world.world_bible.characters.append(
        CharacterProfile(id="rival-member", name="Rival Member", faction_ids=["rival"])
    )
    return world


def _make_group_state(*faction_ids: str) -> WorldState:
    state = make_state()
    state.faction_states = [
        FactionStateRecord(faction_id=faction_id)
        for faction_id in faction_ids
    ]
    return state


def _make_group_request(
    *,
    target_refs: list[EntityRef] | None = None,
    participant_refs: list[EntityRef] | None = None,
    location_id: str | None = None,
    evidence_event_ids: list[str] | None = None,
    actor_ref: EntityRef | None = None,
) -> ActionRequest:
    return make_request(
        actor_ref=actor_ref or EntityRef(kind="faction", id="guild"),
        requested_by="group",
        target_refs=target_refs or [],
        participant_refs=(participant_refs if participant_refs is not None else [EntityRef(kind="character", id="npc-1")]),
        location_ref=EntityRef(kind="location", id=location_id) if location_id else None,
        omit_location=location_id is None,
        evidence_event_ids=evidence_event_ids,
        omit_evidence=evidence_event_ids == [],
        rule_version=None,
    )


def _make_group_proposal(
    *,
    target_refs: list[EntityRef] | None = None,
    participant_refs: list[EntityRef] | None = None,
    location_id: str | None = None,
    operation_kind: str = "diplomacy",
) -> ActionProposal:
    return make_proposal(
        target_refs=target_refs or [],
        participant_refs=(participant_refs if participant_refs is not None else [EntityRef(kind="character", id="npc-1")]),
        location_ref=EntityRef(kind="location", id=location_id) if location_id else None,
        omit_location=location_id is None,
        action_kind="group.operation",
        payload=GroupOperationActionPayload(
            operation_kind=operation_kind,
            summary="Coordinate a group action",
        ),
    )


def test_rule_action_accepts_self_target_only_when_the_versioned_rule_allows_it() -> None:
    from app.services.action_preconditions import validate_action_preconditions

    world = make_world()
    world.world_bible.mechanics = {
        "version": 1,
        "actions": {
            "self_check": {
                "label": "Self check",
                "requires_target": True,
                "distinct_target": False,
            }
        },
    }
    context = build_action_validation_context(world, make_state())
    actor = EntityRef(kind="character", id="player")
    request = make_request(actor_ref=actor, target_refs=[actor], participant_refs=[])
    proposal = make_proposal(
        target_refs=[actor],
        participant_refs=[],
        action_kind="player.rule",
        payload=RuleActionPayload(rule_id="self_check"),
    )

    result = validate_action_preconditions(context, request, proposal)

    assert result.is_valid is True
    assert result.issues == []


def test_rule_action_rejects_self_target_when_rule_requires_distinct_target() -> None:
    from app.services.action_preconditions import validate_action_preconditions

    context = build_action_validation_context(make_world(), make_state())
    actor = EntityRef(kind="character", id="player")
    request = make_request(actor_ref=actor, target_refs=[actor], participant_refs=[])
    proposal = make_proposal(
        target_refs=[actor],
        participant_refs=[],
        action_kind="player.rule",
        payload=RuleActionPayload(rule_id="inspect"),
    )

    result = validate_action_preconditions(context, request, proposal)

    assert "rule_target_must_be_distinct" in issue_codes(result)
    assert "proposal_request_invalid" in issue_codes(result)


def test_rule_action_requires_the_current_rule_package_version() -> None:
    from app.services.action_preconditions import validate_action_preconditions

    context = build_action_validation_context(make_world(), make_state())
    request = make_request(rule_version=2)
    result = validate_action_preconditions(context, request, make_proposal())

    assert "rule_version_mismatch" in issue_codes(result)


def test_rule_action_rejects_unknown_rule_and_invalid_rule_package() -> None:
    from app.services.action_preconditions import validate_action_preconditions

    context = build_action_validation_context(make_world(), make_state())
    unknown = validate_action_preconditions(
        context,
        make_request(),
        make_proposal(payload=RuleActionPayload(rule_id="missing_rule")),
    )
    assert "rule_not_found" in issue_codes(unknown)

    world = make_world()
    world.world_bible.mechanics = {"version": 2, "actions": {}}
    invalid_context = build_action_validation_context(world, make_state())
    invalid = validate_action_preconditions(invalid_context, make_request(), make_proposal())
    assert "rule_package_invalid" in issue_codes(invalid)


def test_rule_action_enforces_target_cardinality_and_supported_entity_kinds() -> None:
    from app.services.action_preconditions import validate_action_preconditions

    world = make_world()
    world.world_bible.mechanics["actions"]["self_only"] = {
        "label": "Self only",
        "requires_target": False,
    }
    context = build_action_validation_context(world, make_state())
    actor = EntityRef(kind="character", id="player")
    unexpected = validate_action_preconditions(
        context,
        make_request(target_refs=[actor]),
        make_proposal(
            target_refs=[actor],
            action_kind="player.rule",
            payload=RuleActionPayload(rule_id="self_only"),
        ),
    )
    assert "rule_target_unexpected" in issue_codes(unexpected)

    unsupported_target = EntityRef(kind="artifact", id="orb")
    unsupported = validate_action_preconditions(
        context,
        make_request(target_refs=[unsupported_target]),
        make_proposal(
            target_refs=[unsupported_target],
            action_kind="player.rule",
            payload=RuleActionPayload(rule_id="inspect"),
        ),
    )
    assert "rule_target_kind_unsupported" in issue_codes(unsupported)


def test_rule_action_same_location_is_rule_specific_not_a_global_player_constraint() -> None:
    from app.services.action_preconditions import validate_action_preconditions

    world = make_presence_world()
    world.world_bible.mechanics["actions"]["inspect"]["same_location"] = True
    world.world_bible.characters[1].daily_schedule[0].location_id = "archive"
    context = build_action_validation_context(world, make_state())
    request = make_request(location_ref=None, omit_location=True)
    proposal = make_proposal(location_ref=None, omit_location=True)

    result = validate_action_preconditions(context, request, proposal)

    assert "rule_same_location_required" in issue_codes(result)


def test_npc_plan_step_validates_plan_ownership_status_and_action_type() -> None:
    from app.services.action_preconditions import validate_action_preconditions

    world = make_presence_world()
    context = build_action_validation_context(world, _make_npc_plan_state())
    wrong_owner_state = _make_npc_plan_state()
    wrong_owner_state.npc_plans[0].character_id = "player"
    wrong_owner = validate_action_preconditions(
        build_action_validation_context(world, wrong_owner_state),
        _make_npc_plan_request(),
        _make_npc_plan_proposal(),
    )
    assert "npc_plan_actor_mismatch" in issue_codes(wrong_owner)

    valid = validate_action_preconditions(
        context,
        _make_npc_plan_request(),
        _make_npc_plan_proposal(),
    )
    assert valid.is_valid is True

    state = _make_npc_plan_state(plan_status="paused")
    paused = validate_action_preconditions(
        build_action_validation_context(world, state),
        _make_npc_plan_request(),
        _make_npc_plan_proposal(),
    )
    assert "npc_plan_not_active" in issue_codes(paused)

    wrong_action = validate_action_preconditions(
        build_action_validation_context(world, _make_npc_plan_state()),
        _make_npc_plan_request(),
        _make_npc_plan_proposal(operation_kind="conversation"),
    )
    assert "npc_plan_action_type_mismatch" in issue_codes(wrong_action)


def test_npc_plan_step_requires_completed_dependencies_and_monotonic_progress() -> None:
    from app.services.action_preconditions import validate_action_preconditions

    world = make_presence_world()
    pending_dependency = validate_action_preconditions(
        build_action_validation_context(
            world,
            _make_npc_plan_state(dependency_status="pending"),
        ),
        _make_npc_plan_request(),
        _make_npc_plan_proposal(),
    )
    assert "npc_plan_dependency_incomplete" in issue_codes(pending_dependency)

    progressed_state = _make_npc_plan_state(step_progress=40)
    rollback = validate_action_preconditions(
        build_action_validation_context(world, progressed_state),
        _make_npc_plan_request(),
        _make_npc_plan_proposal(progress=20),
    )
    assert "npc_plan_progress_regression" in issue_codes(rollback)


def test_npc_plan_step_travel_checks_destination_status_time_and_active_journey() -> None:
    from app.services.action_preconditions import validate_action_preconditions

    world = make_presence_world()
    travel_state = _make_npc_plan_state(
        step_action_type="travel",
        step_location_id="archive",
        step_target_character_id=None,
    )
    valid_request = _make_npc_plan_request(location_id="archive", target_refs=[])
    valid_proposal = _make_npc_plan_proposal(
        operation_kind="travel",
        location_id="archive",
        target_refs=[],
        status="in_progress",
        progress=0,
        travel_minutes=90,
    )
    valid = validate_action_preconditions(
        build_action_validation_context(world, travel_state),
        valid_request,
        valid_proposal,
    )
    assert valid.is_valid is True

    invalid_status = validate_action_preconditions(
        build_action_validation_context(world, travel_state),
        valid_request,
        _make_npc_plan_proposal(
            operation_kind="travel",
            location_id="archive",
            target_refs=[],
            status="completed",
            progress=100,
        ),
    )
    assert "npc_travel_status_invalid" in issue_codes(invalid_status)

    invalid_minutes = validate_action_preconditions(
        build_action_validation_context(world, travel_state),
        valid_request,
        _make_npc_plan_proposal(
            operation_kind="travel",
            location_id="archive",
            target_refs=[],
            travel_minutes=500,
        ),
    )
    assert "npc_travel_duration_invalid" in issue_codes(invalid_minutes)

    active = travel_state.model_copy(deep=True)
    active.npc_travel = [
        NPCTravelRecord(
            character_id="npc-1",
            plan_id="plan-1",
            step_id="step-1",
            from_location_id="square",
            to_location_id="archive",
            departure_absolute_minute=480,
            arrival_absolute_minute=600,
        )
    ]
    already_traveling = validate_action_preconditions(
        build_action_validation_context(world, active),
        valid_request,
        valid_proposal,
    )
    assert "npc_already_traveling" in issue_codes(already_traveling)


def test_npc_plan_step_requires_target_and_action_location_to_match_the_plan() -> None:
    from app.services.action_preconditions import validate_action_preconditions

    world = make_presence_world()
    world.world_bible.characters.append(CharacterProfile(id="npc-2", name="Second NPC"))
    state = _make_npc_plan_state()
    wrong_target = EntityRef(kind="character", id="npc-2")
    target_result = validate_action_preconditions(
        build_action_validation_context(world, state),
        _make_npc_plan_request(target_refs=[wrong_target]),
        _make_npc_plan_proposal(target_refs=[wrong_target]),
    )
    assert "npc_plan_target_mismatch" in issue_codes(target_result)

    wrong_location = validate_action_preconditions(
        build_action_validation_context(world, state),
        _make_npc_plan_request(location_id="archive"),
        _make_npc_plan_proposal(location_id="archive"),
    )
    assert "npc_plan_location_mismatch" in issue_codes(wrong_location)


def test_npc_interaction_is_limited_to_one_distinct_character_target_and_known_kinds() -> None:
    from app.services.action_preconditions import validate_action_preconditions

    world = make_presence_world()
    valid = validate_action_preconditions(
        build_action_validation_context(world, make_state()),
        make_npc_interaction_request(),
        make_npc_interaction(),
    )
    assert valid.is_valid is True

    no_target_request = make_request(
        actor_ref=EntityRef(kind="character", id="npc-1"),
        requested_by="npc",
        target_refs=[],
        location_ref=EntityRef(kind="location", id="square"),
        rule_version=None,
    )
    no_target_proposal = make_proposal(
        target_refs=[],
        location_ref=EntityRef(kind="location", id="square"),
        action_kind="npc.interaction",
        payload=InteractionActionPayload(
            interaction_kind="conversation",
            summary="Try to start a conversation",
        ),
    )
    no_target = validate_action_preconditions(
        build_action_validation_context(world, make_state()),
        no_target_request,
        no_target_proposal,
    )
    assert "npc_interaction_target_count" in issue_codes(no_target)

    self_target = validate_action_preconditions(
        build_action_validation_context(world, make_state()),
        make_npc_interaction_request(),
        make_npc_interaction(target_ref=EntityRef(kind="character", id="npc-1")),
    )
    assert "npc_interaction_self_target" in issue_codes(self_target)

    unsupported_kind = validate_action_preconditions(
        build_action_validation_context(world, make_state()),
        make_npc_interaction_request(),
        make_proposal(
            target_refs=[EntityRef(kind="character", id="player")],
            location_ref=EntityRef(kind="location", id="square"),
            action_kind="npc.interaction",
            payload=InteractionActionPayload(
                interaction_kind="teleport",
                summary="Teleport the target",
            ),
        ),
    )
    assert "npc_interaction_kind_unsupported" in issue_codes(unsupported_kind)


def test_npc_interaction_rejects_extra_participants_and_non_character_targets() -> None:
    from app.services.action_preconditions import validate_action_preconditions

    world = make_presence_world()
    world.world_bible.characters.append(CharacterProfile(id="npc-2", name="Second NPC"))
    participant = EntityRef(kind="character", id="npc-2")
    extra = validate_action_preconditions(
        build_action_validation_context(world, make_state()),
        make_npc_interaction_request(participant_refs=[participant]),
        make_npc_interaction(participant_refs=[participant]),
    )
    assert "npc_interaction_participants_unsupported" in issue_codes(extra)

    artifact = EntityRef(kind="artifact", id="orb")
    invalid_target = validate_action_preconditions(
        build_action_validation_context(world, make_state()),
        make_npc_interaction_request(target_ref=artifact),
        make_npc_interaction(target_ref=artifact),
    )
    assert "npc_interaction_target_kind_invalid" in issue_codes(invalid_target)


def test_group_operation_validates_real_members_targets_and_operation_kind() -> None:
    from app.services.action_preconditions import validate_action_preconditions

    world = _make_group_world()
    representative = EntityRef(kind="character", id="npc-1")
    rival = EntityRef(kind="faction", id="rival")
    rival_member = EntityRef(kind="character", id="rival-member")
    valid = validate_action_preconditions(
        build_action_validation_context(world, _make_group_state("guild", "rival")),
        _make_group_request(target_refs=[rival, rival_member]),
        _make_group_proposal(target_refs=[rival, rival_member]),
    )
    assert valid.is_valid is True

    non_member = EntityRef(kind="character", id="player")
    invalid_target = validate_action_preconditions(
        build_action_validation_context(world, _make_group_state("guild", "rival")),
        _make_group_request(target_refs=[rival, non_member]),
        _make_group_proposal(target_refs=[rival, non_member]),
    )
    assert "group_target_member_not_in_target_faction" in issue_codes(invalid_target)

    missing_target = validate_action_preconditions(
        build_action_validation_context(world, _make_group_state("guild", "rival")),
        _make_group_request(target_refs=[]),
        _make_group_proposal(target_refs=[], operation_kind="diplomacy"),
    )
    assert "group_target_faction_required" in issue_codes(missing_target)

    invalid_kind = validate_action_preconditions(
        build_action_validation_context(world, _make_group_state("guild", "rival")),
        _make_group_request(target_refs=[]),
        _make_group_proposal(target_refs=[], operation_kind="teleport"),
    )
    assert "group_operation_kind_unsupported" in issue_codes(invalid_kind)


def test_group_operation_rejects_unqualified_representatives_and_memberless_targets() -> None:
    from app.services.action_preconditions import validate_action_preconditions

    world = _make_group_world()
    non_member = EntityRef(kind="character", id="rival-member")
    invalid_representative = validate_action_preconditions(
        build_action_validation_context(world, _make_group_state("guild", "rival")),
        _make_group_request(participant_refs=[non_member]),
        _make_group_proposal(participant_refs=[non_member], operation_kind="internal_reform"),
    )
    assert "group_representative_not_member" in issue_codes(invalid_representative)

    character_without_faction = EntityRef(kind="character", id="player")
    missing_target_faction = validate_action_preconditions(
        build_action_validation_context(world, _make_group_state("guild", "rival")),
        _make_group_request(target_refs=[character_without_faction]),
        _make_group_proposal(target_refs=[character_without_faction]),
    )
    assert "group_target_member_requires_target_faction" in issue_codes(missing_target_faction)


def test_payload_action_kind_and_source_are_bound_to_the_trusted_request() -> None:
    from app.services.action_preconditions import validate_action_preconditions

    context = build_action_validation_context(make_world(), make_state())
    npc_request = make_npc_interaction_request()
    wrong_kind = make_proposal(
        target_refs=[EntityRef(kind="character", id="player")],
        location_ref=EntityRef(kind="location", id="square"),
        action_kind="player.rule",
        payload=InteractionActionPayload(
            interaction_kind="conversation",
            summary="A mismatched action",
        ),
    )
    result = validate_action_preconditions(context, npc_request, wrong_kind)

    assert "action_kind_payload_mismatch" in issue_codes(result)
    assert "action_source_mismatch" not in issue_codes(result)

    group_request = make_request(
        actor_ref=EntityRef(kind="faction", id="guild"),
        requested_by="group",
        target_refs=[],
        participant_refs=[EntityRef(kind="character", id="npc-1")],
        omit_location=True,
        omit_evidence=True,
        rule_version=None,
    )
    wrong_source = make_proposal(
        target_refs=[],
        participant_refs=[EntityRef(kind="character", id="npc-1")],
        omit_location=True,
        action_kind="npc.interaction",
        payload=InteractionActionPayload(
            interaction_kind="conversation",
            summary="A source-mismatched interaction",
        ),
    )
    source_result = validate_action_preconditions(
        build_action_validation_context(make_world(), make_state()),
        group_request,
        wrong_source,
    )
    assert "action_source_mismatch" in issue_codes(source_result)

def test_rule_action_rejects_missing_rule_package_version() -> None:
    from app.services.action_preconditions import validate_action_preconditions

    context = build_action_validation_context(make_world(), make_state())
    request = make_request(rule_version=None)
    result = validate_action_preconditions(context, request, make_proposal())

    assert "rule_version_missing" in issue_codes(result)

def test_group_operation_requires_initialized_faction_state() -> None:
    from app.services.action_preconditions import validate_action_preconditions

    world = make_world()
    world.world_bible.characters[1].faction_ids = ["guild"]
    request = _make_group_request(
        participant_refs=[EntityRef(kind="character", id="npc-1")],
        evidence_event_ids=[],
    )
    proposal = _make_group_proposal(
        participant_refs=[EntityRef(kind="character", id="npc-1")],
        operation_kind="internal_reform",
    )

    result = validate_action_preconditions(
        build_action_validation_context(world, make_state()),
        request,
        proposal,
    )

    assert "group_actor_state_missing" in issue_codes(result)


# F2.3-E: cross-genre parity matrix. Genre-specific presentation metadata and
# names must not alter the shared action-validation contract.
GENRE_CASES = (
    ("fantasy", "The Shattered Crown", "A kingdom shaped by old magic", "High-fantasy frontier"),
    ("science_fiction", "Station Meridian", "A remote orbital settlement", "Orbital science-fiction colony"),
    ("modern", "City Stories", "A contemporary metropolitan setting", "Modern city"),
    ("campus_romance", "Spring Semester", "A university campus and its relationships", "University campus"),
    ("survival", "After the Storm", "A small group survives in a harsh environment", "Post-collapse wilderness"),
)


def _make_genre_world(genre: str) -> WorldDefinition:
    labels = {key: (title, premise, setting) for key, title, premise, setting in GENRE_CASES}
    title, premise, setting = labels[genre]
    world = make_world()
    world.title = title
    world.tagline = f"{genre} validation fixture"
    world.premise = premise
    world.setting = setting
    world.world_bible.locations[0].name = f"{genre} central location"
    world.world_bible.factions[0].name = f"{genre} primary group"
    return world


def _make_genre_presence_world(genre: str) -> WorldDefinition:
    world = _make_genre_world(genre)
    world.world_bible.locations.append(
        WorldLocation(id="archive", name=f"{genre} secondary location", description="A secondary test location")
    )
    world.world_bible.characters[1].daily_schedule = [
        NPCScheduleEntry(
            id="npc-square",
            start_minute=480,
            end_minute=720,
            location_id="square",
            activity="A genre-neutral scheduled activity",
        )
    ]
    return world


def _make_genre_action_case(genre: str, payload_kind: str):
    from app.services.action_preconditions import validate_action_preconditions

    if payload_kind == "rule":
        world = _make_genre_world(genre)
        state = make_state()
        request = make_request()
        proposal = make_proposal()
    elif payload_kind == "plan_step":
        world = _make_genre_presence_world(genre)
        state = _make_npc_plan_state()
        request = _make_npc_plan_request()
        proposal = _make_npc_plan_proposal()
    elif payload_kind == "interaction":
        world = _make_genre_presence_world(genre)
        state = make_state()
        request = make_npc_interaction_request()
        proposal = make_npc_interaction()
    elif payload_kind == "group_operation":
        world = _make_genre_world(genre)
        world.world_bible.characters[1].faction_ids = ["guild"]
        world.world_bible.factions.append(
            WorldFaction(id="rival", name=f"{genre} rival group", goal="Compete")
        )
        world.world_bible.characters.append(
            CharacterProfile(id="rival-member", name="Rival representative", faction_ids=["rival"])
        )
        state = _make_group_state("guild", "rival")
        target_refs = [
            EntityRef(kind="faction", id="rival"),
            EntityRef(kind="character", id="rival-member"),
        ]
        request = _make_group_request(target_refs=target_refs)
        proposal = _make_group_proposal(target_refs=target_refs)
    else:
        raise AssertionError(f"Unknown payload kind: {payload_kind}")

    context = build_action_validation_context(world, state)
    return validate_action_preconditions, world, state, context, request, proposal


@pytest.mark.parametrize("genre", [item[0] for item in GENRE_CASES])
@pytest.mark.parametrize("payload_kind", ["rule", "plan_step", "interaction", "group_operation"])
def test_five_genre_matrix_accepts_equivalent_valid_payloads_without_rule_bias(
    genre: str,
    payload_kind: str,
) -> None:
    validate, world, state, context, request, proposal = _make_genre_action_case(
        genre, payload_kind
    )
    world_before = world.model_dump(mode="json")
    state_before = state.model_dump(mode="json")
    context_state_before = context.state.model_dump(mode="json")

    first = validate(context, request, proposal)
    second = validate(context, request, proposal)

    assert first.is_valid is True, (genre, payload_kind, first.model_dump(mode="json"))
    assert first.issues == []
    assert first.model_dump(mode="json") == second.model_dump(mode="json")
    assert json.dumps(first.model_dump(mode="json"), sort_keys=True) == json.dumps(
        second.model_dump(mode="json"), sort_keys=True
    )
    assert world.model_dump(mode="json") == world_before
    assert state.model_dump(mode="json") == state_before
    assert context.state.model_dump(mode="json") == context_state_before


@pytest.mark.parametrize("genre", [item[0] for item in GENRE_CASES])
@pytest.mark.parametrize("payload_kind", ["rule", "plan_step", "interaction", "group_operation"])
def test_five_genre_matrix_rejects_unknown_actor_with_stable_issue_codes(
    genre: str,
    payload_kind: str,
) -> None:
    validate, world, state, context, request, proposal = _make_genre_action_case(
        genre, payload_kind
    )
    world_before = world.model_dump(mode="json")
    state_before = state.model_dump(mode="json")
    unknown_kind = "faction" if request.requested_by == "group" else "character"
    invalid_request = request.model_copy(
        update={"actor_ref": EntityRef(kind=unknown_kind, id="missing-actor")}
    )

    first = validate(context, invalid_request, proposal)
    second = validate(context, invalid_request, proposal)
    first_codes = [issue.code for issue in first.issues]
    second_codes = [issue.code for issue in second.issues]

    assert first.is_valid is False, (genre, payload_kind)
    assert "actor_unresolved" in first_codes
    assert first_codes == second_codes
    assert first.model_dump(mode="json") == second.model_dump(mode="json")
    assert world.model_dump(mode="json") == world_before
    assert state.model_dump(mode="json") == state_before


@pytest.mark.parametrize("genre", [item[0] for item in GENRE_CASES])
def test_five_genre_matrix_rejects_unknown_evidence_and_unknown_rule_version(
    genre: str,
) -> None:
    from app.services.action_preconditions import validate_action_preconditions

    world = _make_genre_world(genre)
    state = make_state()
    context = build_action_validation_context(world, state)
    request = make_request(evidence_event_ids=["event-does-not-exist"])
    proposal = make_proposal()

    missing_evidence = validate_action_preconditions(context, request, proposal)
    assert "evidence_event_unresolved" in issue_codes(missing_evidence)

    wrong_version = validate_action_preconditions(
        context,
        make_request(rule_version=999),
        proposal,
    )
    assert "rule_version_mismatch" in issue_codes(wrong_version)


@pytest.mark.parametrize("genre", [item[0] for item in GENRE_CASES])
@pytest.mark.parametrize(
    ("boundary", "expected_code"),
    [
        ("source", "action_source_mismatch"),
        ("target", "target_unresolved"),
        ("participant", "participant_unresolved"),
        ("location", "location_unresolved"),
        ("knowledge", "evidence_not_known"),
        ("evidence", "evidence_event_unresolved"),
        ("rule_version", "rule_version_mismatch"),
    ],
)
def test_five_genre_shared_boundary_negative_matrix(
    genre: str,
    boundary: str,
    expected_code: str,
) -> None:
    from app.services.action_preconditions import validate_action_preconditions

    _, world, state, context, request, proposal = _make_genre_action_case(genre, "rule")
    if boundary == "source":
        request = request.model_copy(
            update={
                "actor_ref": EntityRef(kind="character", id="npc-1"),
                "requested_by": "npc",
            }
        )
    elif boundary == "target":
        missing = EntityRef(kind="character", id="missing-target")
        request = request.model_copy(update={"target_refs": [missing]})
        proposal = proposal.model_copy(update={"target_refs": [missing]})
    elif boundary == "participant":
        missing = EntityRef(kind="character", id="missing-participant")
        request = request.model_copy(update={"participant_refs": [missing]})
        proposal = proposal.model_copy(update={"participant_refs": [missing]})
    elif boundary == "location":
        missing = EntityRef(kind="location", id="missing-location")
        request = request.model_copy(update={"location_ref": missing})
        proposal = proposal.model_copy(update={"location_ref": missing})
    elif boundary == "knowledge":
        state.events[0].known_by_character_ids = []
        context = build_action_validation_context(world, state)
    elif boundary == "evidence":
        request = request.model_copy(update={"evidence_event_ids": ["missing-evidence"]})
    elif boundary == "rule_version":
        request = request.model_copy(update={"rule_version": 999})
    else:
        raise AssertionError(f"Unknown boundary: {boundary}")

    result = validate_action_preconditions(context, request, proposal)

    assert result.is_valid is False, (genre, boundary, result.model_dump(mode="json"))
    assert expected_code in issue_codes(result)
