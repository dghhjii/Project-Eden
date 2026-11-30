from __future__ import annotations

from typing import Any

from pydantic import ValidationError

from app.domain.entities import (
    AttributeDefinition,
    ComponentInstance,
    EntityCatalog,
    EntityDefinition,
    EntityRef,
    EntityState,
    materialize_entity_state,
)
from app.schemas import NPCPresenceRecord, WorldDefinition, WorldState
from app.services.rule_engine import RulePackage


def _component(type_id: str, data: dict[str, Any]) -> ComponentInstance:
    return ComponentInstance(type_id=type_id, schema_version=1, data=data)


def _provenance_component(item: Any) -> ComponentInstance:
    return _component(
        "source_provenance",
        {
            "source_kind": item.source_kind,
            "source_excerpt": item.source_excerpt,
            "note": item.note,
        },
    )


def _legacy_attribute_schema(world: WorldDefinition) -> dict[str, AttributeDefinition]:
    """Translate the existing RulePackage attribute vocabulary into domain contracts."""
    try:
        package = RulePackage.model_validate(world.world_bible.mechanics or {})
    except (ValidationError, ValueError, TypeError):
        return {}

    result: dict[str, AttributeDefinition] = {}
    for key, spec in package.attributes.items():
        if spec.kind == "integer":
            value_type = "integer"
        elif spec.kind == "boolean":
            value_type = "boolean"
        elif spec.allowed:
            value_type = "enum"
        else:
            value_type = "string"

        result[key] = AttributeDefinition(
            key=key,
            label=spec.label,
            value_type=value_type,
            default=spec.default,
            minimum=spec.minimum,
            maximum=spec.maximum,
            allowed_values=list(spec.allowed),
        )
    return result


def build_legacy_entity_catalog(world: WorldDefinition) -> EntityCatalog:
    """Project legacy WorldBible categories into one type-qualified entity catalog.

    This is an anti-corruption adapter: it does not change WorldBible JSON or create
    a second persisted source of truth. Legacy character, faction, and location
    records remain authoritative until a separately versioned migration is approved.
    """
    attribute_schema = _legacy_attribute_schema(world)
    definitions: list[EntityDefinition] = []

    for character in world.world_bible.characters:
        definitions.append(EntityDefinition(
            ref=EntityRef(kind="character", id=character.id),
            name=character.name,
            description=character.role or character.appearance,
            tags=["character"],
            attribute_schema=attribute_schema,
            components={
                "character_profile": _component(
                    "character_profile",
                    {
                        "role": character.role,
                        "appearance": character.appearance,
                        "personality": list(character.personality),
                        "motivation": character.motivation,
                        "secret": character.secret,
                        "knowledge_boundaries": list(character.knowledge_boundaries),
                        "relationships": list(character.relationships),
                        "faction_ids": list(character.faction_ids),
                        "simulation_tier": character.simulation_tier,
                        "goals": [
                            goal.model_dump(mode="json")
                            for goal in character.goals
                        ],
                        "daily_schedule": [
                            entry.model_dump(mode="json")
                            for entry in character.daily_schedule
                        ],
                    },
                ),
                "source_provenance": _provenance_component(character.provenance),
            },
        ))

    for faction in world.world_bible.factions:
        definitions.append(EntityDefinition(
            ref=EntityRef(kind="faction", id=faction.id),
            name=faction.name,
            description=faction.goal,
            tags=["faction", "organization"],
            attribute_schema=attribute_schema,
            components={
                "organization_profile": _component(
                    "organization_profile",
                    {
                        "goal": faction.goal,
                        "leader": faction.leader,
                        "methods": faction.methods,
                        "resources": list(faction.resources),
                        "relations": list(faction.relations),
                    },
                ),
                "source_provenance": _provenance_component(faction.provenance),
            },
        ))

    for location in world.world_bible.locations:
        definitions.append(EntityDefinition(
            ref=EntityRef(kind="location", id=location.id),
            name=location.name,
            description=location.description,
            tags=["location"],
            components={
                "location_profile": _component(
                    "location_profile",
                    {
                        "atmosphere": location.atmosphere,
                        "key_features": list(location.key_features),
                    },
                ),
                "source_provenance": _provenance_component(location.provenance),
            },
        ))

    return EntityCatalog(definitions=definitions)


def build_legacy_entity_states(
    world: WorldDefinition,
    state: WorldState,
    presence_by_id: dict[str, NPCPresenceRecord] | None = None,
) -> list[EntityState]:
    """Project v11 dynamic fields into generic per-entity states without mutation."""
    catalog = build_legacy_entity_catalog(world)
    presence = presence_by_id or {
        item.character_id: item for item in state.npc_presence
    }
    protagonist_id = next(
        (
            character.id
            for character in world.world_bible.characters
            if character.name == world.protagonist_name
        ),
        None,
    )
    known_location_ids = {
        definition.ref.id
        for definition in catalog.definitions
        if definition.ref.kind == "location"
    }
    faction_states = {
        item.faction_id: item for item in state.faction_states
    }

    result: list[EntityState] = []
    for definition in catalog.definitions:
        ref = definition.ref
        attributes = dict(state.entity_attributes.get(ref.storage_key, {}))
        components: dict[str, ComponentInstance] = {}
        location_ref = None

        if ref.kind == "character":
            if ref.id == protagonist_id:
                location_id = state.current_location_id
            else:
                current_presence = presence.get(ref.id)
                location_id = current_presence.location_id if current_presence else None

            if location_id and location_id in known_location_ids:
                location_ref = EntityRef(kind="location", id=location_id)

            current_presence = presence.get(ref.id)
            if current_presence is not None:
                components["presence"] = _component(
                    "presence",
                    {"activity": current_presence.activity},
                )

        elif ref.kind == "faction":
            faction_state = faction_states.get(ref.id)
            if faction_state is not None:
                components["faction_state"] = _component(
                    "faction_state",
                    faction_state.model_dump(mode="json"),
                )

        entity_state = EntityState(
            ref=ref,
            attributes=attributes,
            components=components,
            location_ref=location_ref,
        )
        if definition.attribute_schema:
            entity_state = materialize_entity_state(definition, entity_state)
        result.append(entity_state)

    return result
