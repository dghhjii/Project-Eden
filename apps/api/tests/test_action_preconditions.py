from __future__ import annotations

import pytest

from app.domain.actions import ActionProposal, ActionRequest, RuleActionPayload
from app.domain.entities import EntityDefinition, EntityRef, EntityState
from app.schemas import (
    CharacterProfile,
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
) -> ActionRequest:
    return ActionRequest(
        action_id="action-1",
        intent="inspect the target",
        actor_ref=actor_ref or EntityRef(kind="character", id="player"),
        target_refs=target_refs if target_refs is not None else [
            EntityRef(kind="character", id="npc-1")
        ],
        participant_refs=participant_refs or [],
        location_ref=location_ref or EntityRef(kind="location", id="square"),
        requested_by=requested_by,
        evidence_event_ids=evidence_event_ids or ["event-1"],
        expected_turn_index=expected_turn_index,
    )


def make_proposal(
    *,
    action_id: str = "action-1",
    target_refs: list[EntityRef] | None = None,
    participant_refs: list[EntityRef] | None = None,
    location_ref: EntityRef | None = None,
) -> ActionProposal:
    return ActionProposal(
        proposal_id="proposal-1",
        action_id=action_id,
        action_kind="player.rule",
        target_refs=target_refs if target_refs is not None else [
            EntityRef(kind="character", id="npc-1")
        ],
        participant_refs=participant_refs or [],
        location_ref=location_ref or EntityRef(kind="location", id="square"),
        payload=RuleActionPayload(rule_id="inspect"),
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
        location_ref=None,
        evidence_event_ids=[],
    )
    proposal = make_proposal(target_refs=[], location_ref=None)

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
        evidence_event_ids=[],
    )
    proposal = make_proposal(target_refs=[])

    result = validate_action_preconditions(context, request, proposal)

    assert result.is_valid is True
