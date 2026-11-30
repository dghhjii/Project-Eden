from __future__ import annotations

from dataclasses import dataclass
from types import MappingProxyType
from typing import Mapping

from pydantic import ConfigDict, Field, StrictStr, computed_field

from app.compat.legacy_entities import build_legacy_entity_catalog
from app.domain.entities import DomainModel, EntityCatalog, EntityDefinition, EntityRef, EntityState
from app.schemas import (
    CharacterProfile,
    WorldDefinition,
    WorldEventRecord,
    WorldFaction,
    WorldLocation,
    WorldState,
)


class ActionPreconditionIssue(DomainModel):
    """Stable, serializable description of one failed action precondition."""

    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)

    code: StrictStr = Field(min_length=1, max_length=80)
    field: StrictStr = Field(min_length=1, max_length=128)
    subject_ref: EntityRef | None = None
    message: StrictStr = Field(min_length=1, max_length=240)


class ActionPreconditionResult(DomainModel):
    """Precondition outcome; validity is derived exclusively from its issues."""

    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)

    action_id: StrictStr = Field(min_length=1, max_length=96)
    proposal_id: StrictStr = Field(min_length=1, max_length=96)
    issues: list[ActionPreconditionIssue] = Field(default_factory=list, max_length=128)

    @computed_field
    @property
    def is_valid(self) -> bool:
        return not self.issues

    @computed_field
    @property
    def ready(self) -> bool:
        return self.is_valid


@dataclass(frozen=True, slots=True)
class ActionValidationContext:
    """Detached read-only snapshot and indexes used by action precondition checks.

    The contained Pydantic snapshots are deep copies of caller-owned inputs.
    Lookup maps are read-only mapping proxies. Consumers must not mutate the
    snapshots; later validation steps only inspect them.
    """

    world: WorldDefinition
    state: WorldState
    entity_catalog: EntityCatalog
    entities_by_key: Mapping[str, EntityDefinition]
    entity_states_by_key: Mapping[str, EntityState]
    events_by_id: Mapping[str, WorldEventRecord]
    characters_by_id: Mapping[str, CharacterProfile]
    factions_by_id: Mapping[str, WorldFaction]
    locations_by_id: Mapping[str, WorldLocation]
    protagonist_character_ids: tuple[str, ...]


def _index_unique(items: list[object], key_getter, label: str) -> dict[str, object]:
    indexed: dict[str, object] = {}
    for item in items:
        key = key_getter(item)
        if not key:
            continue
        if key in indexed:
            raise ValueError(f"duplicate {label}: {key}")
        indexed[key] = item
    return indexed


def build_action_validation_context(
    world: WorldDefinition,
    state: WorldState,
) -> ActionValidationContext:
    """Build detached lookup context without mutating the supplied world or state."""
    world_snapshot = world.model_copy(deep=True)
    state_snapshot = state.model_copy(deep=True)

    entity_catalog = build_legacy_entity_catalog(world_snapshot)
    validated_entity_states = entity_catalog.validate_states(state_snapshot.entity_states)

    entities_by_key = {
        definition.ref.storage_key: definition
        for definition in entity_catalog.definitions
    }
    entity_states_by_key = {
        entity_state.ref.storage_key: entity_state
        for entity_state in validated_entity_states
    }
    events_by_id = _index_unique(
        state_snapshot.events,
        lambda event: event.id,
        "event IDs",
    )
    characters_by_id = _index_unique(
        world_snapshot.world_bible.characters,
        lambda character: character.id,
        "character IDs",
    )
    factions_by_id = _index_unique(
        world_snapshot.world_bible.factions,
        lambda faction: faction.id,
        "faction IDs",
    )
    locations_by_id = _index_unique(
        world_snapshot.world_bible.locations,
        lambda location: location.id,
        "location IDs",
    )
    protagonist_name = world_snapshot.protagonist_name.strip()
    protagonist_character_ids = tuple(
        character.id
        for character in world_snapshot.world_bible.characters
        if character.id and character.name.strip() == protagonist_name
    )

    return ActionValidationContext(
        world=world_snapshot,
        state=state_snapshot,
        entity_catalog=entity_catalog,
        entities_by_key=MappingProxyType(entities_by_key),
        entity_states_by_key=MappingProxyType(entity_states_by_key),
        events_by_id=MappingProxyType(events_by_id),
        characters_by_id=MappingProxyType(characters_by_id),
        factions_by_id=MappingProxyType(factions_by_id),
        locations_by_id=MappingProxyType(locations_by_id),
        protagonist_character_ids=protagonist_character_ids,
    )
