from __future__ import annotations

import pytest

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
