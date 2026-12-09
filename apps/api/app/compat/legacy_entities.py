from __future__ import annotations

from typing import Any

from app.domain.entities import (
    AttributeDefinition,
    ComponentInstance,
    EntityCatalog,
    EntityDefinition,
    EntityProvenance,
    EntityRef,
    EntityState,
    LEGACY_ENTITY_KINDS,
)
from app.schemas import NPCPresenceRecord, WorldDefinition, WorldState
from app.services.world_profile import resolve_world_profile


def _component(type_id: str, data: dict[str, Any]) -> ComponentInstance:
    return ComponentInstance(type_id=type_id, schema_version=1, data=data)


def _legacy_attribute_schema(world: WorldDefinition) -> dict[str, AttributeDefinition]:
    """Translate the existing RulePackage attribute vocabulary into domain contracts."""
    package = resolve_world_profile(world.world_bible).rule_package
    if package is None:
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


def build_legacy_entity_catalog(world: WorldDefinition, state: WorldState | None = None) -> EntityCatalog:
    """Project legacy WorldBible categories into one type-qualified entity catalog.

    This is an anti-corruption adapter: it does not change WorldBible JSON or create
    a second persisted source of truth. Legacy character, faction, and location
    records remain authoritative until a separately versioned migration is approved.
    """
    if state is not None:
        from app.services.npl3_spawn import project_world
        world=project_world(world,state)
    attribute_schema = _legacy_attribute_schema(world)
    definitions: list[EntityDefinition] = []

    for character in world.world_bible.characters:
        if not character.id:
            continue
        definitions.append(EntityDefinition(
            ref=EntityRef(kind="character", id=character.id),
            name=character.name,
            description=character.role or character.appearance,
            provenance=EntityProvenance(
                source_kind=character.provenance.source_kind,
                source_excerpt=character.provenance.source_excerpt,
                note=character.provenance.note,
                source_span=character.provenance.source_span,
            ),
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
                        **({"psychology": character.psychology.model_dump(mode="json")}
                           if character.psychology is not None else {}),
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
            },
        ))

    for faction in world.world_bible.factions:
        if not faction.id:
            continue
        definitions.append(EntityDefinition(
            ref=EntityRef(kind="faction", id=faction.id),
            name=faction.name,
            description=faction.goal,
            provenance=EntityProvenance(
                source_kind=faction.provenance.source_kind,
                source_excerpt=faction.provenance.source_excerpt,
                note=faction.provenance.note,
                source_span=faction.provenance.source_span,
            ),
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
            },
        ))

    for location in world.world_bible.locations:
        if not location.id:
            continue
        definitions.append(EntityDefinition(
            ref=EntityRef(kind="location", id=location.id),
            name=location.name,
            description=location.description,
            provenance=EntityProvenance(
                source_kind=location.provenance.source_kind,
                source_excerpt=location.provenance.source_excerpt,
                note=location.provenance.note,
                source_span=location.provenance.source_span,
            ),
            tags=["location"],
            components={
                "location_profile": _component(
                    "location_profile",
                    {
                        "atmosphere": location.atmosphere,
                        "key_features": list(location.key_features),
                    },
                ),
            },
        ))

    for extension in world.world_bible.entities:
        if extension.ref.kind in LEGACY_ENTITY_KINDS:
            raise ValueError(
                f"extension entity kind '{extension.ref.kind}' is reserved for legacy WorldBible data"
            )
        definitions.append(extension)

    if state is not None:
        from app.services.npl3_mechanism import runtime_definitions
        from app.services.npl3_spawn import runtime_template_definitions
        definitions.extend(runtime_definitions(world, state))
        definitions.extend(runtime_template_definitions(world))
        from app.services.oae2_lifecycle import runtime_definitions as lifecycle_definitions
        definitions.extend(lifecycle_definitions(world,state))
        from app.services.oae2_membership import runtime_definitions as social_definitions
        definitions.extend(social_definitions(world,state))
        from app.services.oae2_governance import runtime_definitions as governance_definitions
        definitions.extend(governance_definitions(world,state))
        from app.services.oae2_campaign import runtime_definitions as campaign_definitions
        definitions.extend(campaign_definitions(world,state))
        from app.services.oae2_opportunity import runtime_definitions as opportunity_definitions
        definitions.extend(opportunity_definitions(world,state))
        from app.services.oae2_order_opportunity import runtime_definitions as order_opportunity_definitions
        definitions.extend(order_opportunity_definitions(world,state))
        from app.services.oae2_authority import runtime_definitions as authority_definitions
        definitions.extend(authority_definitions(world,state))
        from app.services.oae2_compaction import runtime_definitions as compacted_definitions
        definitions.extend(compacted_definitions(world,state))
        from app.services.urs_foundation import runtime_definitions as formation_definitions
        definitions.extend(formation_definitions(world,state))
        from app.services.npl3_effects import runtime_assets, runtime_attribute_checkpoints
        definitions.extend(runtime_assets(world,state))
        definitions.extend(runtime_attribute_checkpoints(world,state))
    return EntityCatalog(definitions=definitions)


def _validate_extension_states_against_catalog(
    catalog: EntityCatalog,
    state: WorldState,
) -> list[EntityState]:
    extension_keys = {
        definition.ref.storage_key
        for definition in catalog.definitions
        if definition.ref.kind not in LEGACY_ENTITY_KINDS
    }
    stored_keys = [item.ref.storage_key for item in state.entity_states]
    if len(stored_keys) != len(set(stored_keys)):
        raise ValueError("WorldState contains duplicate extension entity states")

    unknown = set(stored_keys) - extension_keys
    if unknown:
        raise ValueError(
            f"WorldState contains states for undefined extension entities: {sorted(unknown)}"
        )
    return catalog.validate_states(state.entity_states)


def validate_extension_entity_states(
    world: WorldDefinition,
    state: WorldState,
) -> list[EntityState]:
    """Validate only extension state records; legacy state remains in legacy fields."""
    from app.services.oae2_lifecycle import validate_snapshot as validate_lifecycle
    validate_lifecycle(world,state)
    from app.services.oae2_membership import validate_snapshot as validate_membership
    validate_membership(world,state)
    from app.services.oae2_governance import validate_snapshot as validate_governance
    validate_governance(world,state)
    from app.services.oae2_campaign import validate_snapshot as validate_campaign
    validate_campaign(world,state)
    from app.services.oae2_opportunity import validate_snapshot as validate_opportunity
    validate_opportunity(world,state)
    from app.services.oae2_order_opportunity import validate_snapshot as validate_order_opportunity
    validate_order_opportunity(world,state)
    from app.services.oae2_batch import validate_snapshot as validate_economic_batch
    validate_economic_batch(world,state)
    from app.services.oae2_authority import validate_snapshot as validate_authority
    validate_authority(world,state)
    from app.services.oae2_compaction import validate_snapshot as validate_compacted
    validate_compacted(world,state)
    from app.services.ame_market import validate_snapshot as validate_markets
    validate_markets(world,state)
    from app.services.urs_rights import validate_snapshot as validate_rights
    validate_rights(world, state)
    if not world.world_bible.entities and not state.entity_states:
        return []
    from app.services.ure_cohort_initialization import validate_cohort_snapshot
    validate_cohort_snapshot(world, state)
    return _validate_extension_states_against_catalog(
        build_legacy_entity_catalog(world, state),
        state,
    )


def build_legacy_entity_states(
    world: WorldDefinition,
    state: WorldState,
    presence_by_id: dict[str, NPCPresenceRecord] | None = None,
) -> list[EntityState]:
    """Project legacy and extension dynamic fields into generic entity states.

    Legacy character / faction state remains sourced from its existing WorldState
    fields. Extension entity state is sourced only from WorldState.entity_states.
    """
    catalog = build_legacy_entity_catalog(world, state)
    validated_extension_states = _validate_extension_states_against_catalog(catalog, state)
    extension_state_by_key = {
        item.ref.storage_key: item for item in validated_extension_states
    }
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
        if ref.kind not in LEGACY_ENTITY_KINDS:
            stored = extension_state_by_key.get(ref.storage_key)
            result.append(
                stored.model_copy(deep=True) if stored is not None else EntityState(ref=ref)
            )
            continue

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
        result.append(entity_state)

    return catalog.validate_states(result)
