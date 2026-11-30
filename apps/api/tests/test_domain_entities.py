import math

import pytest
from pydantic import ValidationError

from app.compat.legacy_entities import (
    build_legacy_entity_catalog,
    build_legacy_entity_states,
)
from app.compat.legacy_runtime import (
    project_runtime_metadata_to_legacy_state,
    runtime_metadata_from_legacy_state,
)
from app.domain.entities import (
    AttributeDefinition,
    ComponentInstance,
    EntityCatalog,
    EntityDefinition,
    EntityProvenance,
    EntityRef,
    EntityState,
    materialize_entity_state,
)
from app.schemas import (
    CharacterProfile,
    FactionStateRecord,
    ModelUsageRecord,
    NPCPresenceRecord,
    Provenance,
    WorldDefinition,
    WorldFaction,
    WorldLocation,
    WorldState,
)
from app.services.action_executor import _build_mechanics_state


def make_world() -> WorldDefinition:
    return WorldDefinition(
        id="domain-test-world",
        title="领域内核测试世界",
        tagline="测试",
        premise="验证通用实体模型。",
        setting="任意题材。",
        protagonist_name="莉雅",
        protagonist_role="调查员",
        opening_narration="故事开始。",
        opening_line="你好。",
        world_bible={
            "characters": [
                CharacterProfile(
                    id="lyra",
                    name="莉雅",
                    role="调查员",
                    personality=["谨慎", "好奇"],
                    motivation="查明档案馆的秘密。",
                    faction_ids=["archive-guild"],
                    provenance=Provenance(
                        source_kind="source_fact",
                        source_excerpt="莉雅是档案馆的调查员。",
                    ),
                ),
                CharacterProfile(
                    id="worker",
                    name="雇员",
                    role="档案管理员",
                    simulation_tier="supporting",
                ),
            ],
            "factions": [
                WorldFaction(
                    id="archive-guild",
                    name="档案馆协会",
                    goal="保护重要档案。",
                    leader="馆长",
                    resources=["archives", "credits"],
                )
            ],
            "locations": [
                WorldLocation(
                    id="harbor",
                    name="港口档案馆",
                    description="临海的档案馆。",
                    atmosphere="潮湿而安静。",
                    key_features=["旧档案柜", "观景窗"],
                )
            ],
            "mechanics": {
                "version": 1,
                "attributes": {
                    "energy": {
                        "label": "精力",
                        "kind": "integer",
                        "default": 40,
                        "minimum": 0,
                        "maximum": 100,
                    },
                    "mood": {
                        "label": "情绪",
                        "kind": "label",
                        "default": "calm",
                        "allowed": ["calm", "angry"],
                    },
                },
                "actions": {},
            },
        },
    )


def make_world_state() -> WorldState:
    return WorldState(
        schema_version=11,
        current_location_id="harbor",
        npc_presence=[
            NPCPresenceRecord(
                character_id="worker",
                location_id="harbor",
                activity="整理档案",
            )
        ],
        entity_attributes={
            "character:lyra": {"energy": 35, "mood": "calm"},
            "character:worker": {"energy": 20, "mood": "angry"},
            "faction:archive-guild": {"energy": 60, "mood": "calm"},
        },
        faction_states=[
            FactionStateRecord(
                faction_id="archive-guild",
                member_character_ids=["lyra"],
                influence=70,
                cohesion=65,
                resource_levels={"credits": 120, "archives": 4},
            )
        ],
    )


def test_entity_ref_is_type_qualified_and_stable() -> None:
    character = EntityRef(kind="character", id="lyra")
    faction = EntityRef(kind="faction", id="lyra")

    assert character.storage_key == "character:lyra"
    assert faction.storage_key == "faction:lyra"
    assert character != faction

    with pytest.raises(ValidationError):
        EntityRef(kind="Character", id="lyra")
    with pytest.raises(ValidationError):
        EntityRef(kind="item", id="bad:id")


def test_attribute_definition_validates_types_bounds_and_enums() -> None:
    energy = AttributeDefinition(
        key="energy",
        label="精力",
        value_type="integer",
        default=50,
        minimum=0,
        maximum=100,
    )
    energy.validate_value(80)
    with pytest.raises(ValueError):
        energy.validate_value(True)
    with pytest.raises(ValueError):
        energy.validate_value(101)

    mood = AttributeDefinition(
        key="mood",
        label="情绪",
        value_type="enum",
        default="calm",
        allowed_values=["calm", "angry"],
    )
    mood.validate_value("angry")
    with pytest.raises(ValueError):
        mood.validate_value("unknown")

    with pytest.raises(ValidationError):
        AttributeDefinition(
            key="energy",
            label="精力",
            value_type="integer",
            default=True,
        )


def test_component_payload_is_nested_json_and_rejects_non_json_values() -> None:
    component = ComponentInstance(
        type_id="equipment_state",
        schema_version=2,
        data={
            "durability": 90,
            "powered": True,
            "metadata": {"manufacturer": "Eden", "labels": ["rare", "portable"]},
        },
    )
    assert component.data["metadata"]["labels"] == ["rare", "portable"]

    with pytest.raises(ValidationError):
        ComponentInstance(type_id="invalid", data={"runtime_object": object()})
    with pytest.raises(ValidationError):
        ComponentInstance(type_id="invalid", data={"set_value": {"a", "b"}})
    with pytest.raises(ValidationError):
        ComponentInstance(type_id="invalid", data={"not_finite": math.nan})


def test_entity_definition_and_catalog_reject_invalid_keys_and_duplicate_refs() -> None:
    ref = EntityRef(kind="item", id="key")
    component = ComponentInstance(type_id="item_profile", data={"weight": 2})
    definition = EntityDefinition(
        ref=ref,
        name="旧铜钥匙",
        components={"item_profile": component},
    )
    assert definition.ref == ref

    with pytest.raises(ValidationError):
        EntityDefinition(
            ref=ref,
            name="错误组件",
            components={"wrong_key": component},
        )

    with pytest.raises(ValidationError):
        EntityCatalog(definitions=[definition, definition.model_copy(deep=True)])


def test_materialize_entity_state_fills_defaults_without_mutating_input() -> None:
    definition = EntityDefinition(
        ref=EntityRef(kind="device", id="reactor"),
        name="反应堆",
        attribute_schema={
            "temperature": AttributeDefinition(
                key="temperature",
                label="温度",
                value_type="number",
                default=20.0,
                minimum=0.0,
                maximum=2_000.0,
            )
        },
    )
    original = EntityState(ref=definition.ref)
    materialized = materialize_entity_state(definition, original)

    assert materialized.attributes == {"temperature": 20.0}
    assert original.attributes == {}
    assert materialized.ref == original.ref


def test_legacy_world_bible_projects_to_type_qualified_entity_catalog() -> None:
    world = make_world()
    catalog = build_legacy_entity_catalog(world)

    assert {item.ref.storage_key for item in catalog.definitions} == {
        "character:lyra",
        "character:worker",
        "faction:archive-guild",
        "location:harbor",
    }

    lyra = catalog.get(EntityRef(kind="character", id="lyra"))
    assert lyra is not None
    assert lyra.attribute_schema["energy"].value_type == "integer"
    assert lyra.attribute_schema["mood"].value_type == "enum"
    assert lyra.components["character_profile"].data["personality"] == ["谨慎", "好奇"]
    assert lyra.provenance.source_kind == "source_fact"
    assert lyra.provenance.source_excerpt == "莉雅是档案馆的调查员。"

    faction = catalog.get(EntityRef(kind="faction", id="archive-guild"))
    assert faction is not None
    assert faction.components["organization_profile"].data["resources"] == [
        "archives",
        "credits",
    ]

    location = catalog.get(EntityRef(kind="location", id="harbor"))
    assert location is not None
    assert location.components["location_profile"].data["atmosphere"] == "潮湿而安静。"


def test_legacy_world_state_projects_to_generic_states_without_mutating_input() -> None:
    world = make_world()
    state = make_world_state()
    original_world_json = world.model_dump(mode="json")
    original_state_json = state.model_dump(mode="json")

    projected = build_legacy_entity_states(world, state)
    by_key = {item.ref.storage_key: item for item in projected}

    assert by_key["character:lyra"].attributes == {"energy": 35, "mood": "calm"}
    assert by_key["character:lyra"].location_ref == EntityRef(
        kind="location", id="harbor"
    )
    assert by_key["character:worker"].location_ref == EntityRef(
        kind="location", id="harbor"
    )
    assert by_key["character:worker"].components["presence"].data == {
        "activity": "整理档案"
    }
    assert by_key["faction:archive-guild"].components["faction_state"].data[
        "influence"
    ] == 70
    assert by_key["faction:archive-guild"].components["faction_state"].data[
        "resource_levels"
    ] == {"credits": 120, "archives": 4}

    assert state.schema_version == 11
    assert world.model_dump(mode="json") == original_world_json
    assert state.model_dump(mode="json") == original_state_json


def test_legacy_adapter_rejects_duplicate_ids_within_same_entity_kind() -> None:
    world = make_world()
    world.world_bible.characters.append(
        CharacterProfile(id="lyra", name="重复人物")
    )
    with pytest.raises(ValidationError):
        build_legacy_entity_catalog(world)


def test_rule_mechanics_state_is_built_through_generic_entity_projection() -> None:
    world = make_world()
    state = make_world_state()
    presence = {item.character_id: item for item in state.npc_presence}

    mechanics = _build_mechanics_state(world, state, presence)

    assert set(mechanics.entities) == {
        "character:lyra",
        "character:worker",
        "faction:archive-guild",
    }
    assert mechanics.entities["character:lyra"].location_id == "harbor"
    assert mechanics.entities["character:lyra"].attributes == {
        "energy": 35,
        "mood": "calm",
    }
    assert mechanics.entities["faction:archive-guild"].attributes["energy"] == 60


def test_entity_catalog_validates_state_identity_and_location_references() -> None:
    location = EntityDefinition(
        ref=EntityRef(kind="location", id="station"),
        name="空间站",
    )
    actor = EntityDefinition(
        ref=EntityRef(kind="character", id="pilot"),
        name="飞行员",
    )
    catalog = EntityCatalog(definitions=[location, actor])

    valid = catalog.validate_state(EntityState(
        ref=actor.ref,
        location_ref=location.ref,
    ))
    assert valid.location_ref == location.ref

    with pytest.raises(ValueError):
        catalog.validate_state(EntityState(
            ref=EntityRef(kind="character", id="missing"),
        ))
    with pytest.raises(ValueError):
        catalog.validate_state(EntityState(
            ref=actor.ref,
            location_ref=EntityRef(kind="location", id="missing"),
        ))
    with pytest.raises(ValueError):
        catalog.validate_state(EntityState(
            ref=actor.ref,
            location_ref=EntityRef(kind="faction", id="guild"),
        ))
    with pytest.raises(ValueError):
        catalog.validate_states([
            EntityState(ref=actor.ref),
            EntityState(ref=actor.ref),
        ])


def test_component_payload_enforces_size_and_nesting_limits() -> None:
    with pytest.raises(ValidationError):
        ComponentInstance(type_id="oversized", data={"text": "x" * 20_001})
    with pytest.raises(ValidationError):
        ComponentInstance(type_id="oversized", data={"items": list(range(257))})

    nested: object = "leaf"
    for _ in range(18):
        nested = [nested]
    with pytest.raises(ValidationError):
        ComponentInstance(type_id="oversized", data={"nested": nested})


def test_world_bible_accepts_cross_genre_extension_entities_without_special_cases() -> None:
    world = make_world()
    world.world_bible.entities = [
        EntityDefinition(
            ref=EntityRef(kind="item", id="moon-key"),
            name="月钥",
            provenance=EntityProvenance(
                source_kind="source_fact",
                source_excerpt="档案中记载月钥可以开启封印。",
            ),
            attribute_schema={
                "charges": AttributeDefinition(
                    key="charges",
                    label="剩余次数",
                    value_type="integer",
                    default=3,
                    minimum=0,
                    maximum=3,
                )
            },
            components={
                "artifact": ComponentInstance(
                    type_id="artifact",
                    data={"material": "银", "origin": "古代遗迹"},
                )
            },
        ),
        EntityDefinition(
            ref=EntityRef(kind="device", id="fusion-reactor"),
            name="聚变反应堆",
            tags=["science-fiction"],
            attribute_schema={
                "temperature": AttributeDefinition(
                    key="temperature",
                    label="温度",
                    value_type="number",
                    default=20.0,
                    minimum=0.0,
                    maximum=2_000.0,
                )
            },
        ),
        EntityDefinition(
            ref=EntityRef(kind="building", id="campus-library"),
            name="校园图书馆",
            tags=["modern", "campus"],
        ),
    ]

    catalog = build_legacy_entity_catalog(world)
    assert {
        definition.ref.storage_key
        for definition in catalog.definitions
        if definition.ref.kind in {"item", "device", "building"}
    } == {
        "item:moon-key",
        "device:fusion-reactor",
        "building:campus-library",
    }
    assert catalog.get(EntityRef(kind="item", id="moon-key")).provenance.source_kind == "source_fact"


def test_world_bible_rejects_duplicate_or_legacy_extension_entity_definitions() -> None:
    from app.schemas import WorldBible

    # Existing legacy records remain readable; the adapter detects ambiguity
    # when a generic entity projection is requested.
    legacy = WorldBible.model_validate({
        "characters": [
            {"id": "same", "name": "甲"},
            {"id": "same", "name": "乙"},
        ]
    })
    with pytest.raises(ValidationError):
        build_legacy_entity_catalog(WorldDefinition(
            id="duplicate-legacy",
            title="重复旧实体",
            tagline="测试",
            premise="测试",
            setting="测试",
            protagonist_name="甲",
            protagonist_role="角色",
            opening_narration="",
            opening_line="",
            world_bible=legacy,
        ))

    with pytest.raises(ValidationError):
        WorldBible.model_validate({
            "entities": [
                {
                    "ref": {"kind": "item", "id": "same"},
                    "name": "甲",
                },
                {
                    "ref": {"kind": "item", "id": "same"},
                    "name": "乙",
                },
            ]
        })

    with pytest.raises(ValidationError):
        WorldBible.model_validate({
            "entities": [
                {
                    "ref": {"kind": "character", "id": "hero"},
                    "name": "重复主角",
                }
            ]
        })


def test_extension_entity_state_is_persisted_separately_from_legacy_state() -> None:
    world = make_world()
    device = EntityDefinition(
        ref=EntityRef(kind="device", id="fusion-reactor"),
        name="聚变反应堆",
        attribute_schema={
            "temperature": AttributeDefinition(
                key="temperature",
                label="温度",
                value_type="number",
                default=20.0,
                minimum=0.0,
                maximum=2_000.0,
            )
        },
    )
    world.world_bible.entities = [device]
    state = make_world_state().model_copy(update={
        "schema_version": 12,
        "entity_states": [
            EntityState(
                ref=device.ref,
                attributes={"temperature": 875.5},
                location_ref=EntityRef(kind="location", id="harbor"),
            )
        ],
    }, deep=True)

    projected = build_legacy_entity_states(world, state)
    by_key = {item.ref.storage_key: item for item in projected}

    assert by_key["device:fusion-reactor"].attributes == {"temperature": 875.5}
    assert by_key["device:fusion-reactor"].location_ref == EntityRef(
        kind="location", id="harbor"
    )
    assert "device:fusion-reactor" not in state.entity_attributes
    assert state.entity_states[0].attributes == {"temperature": 875.5}


def test_legacy_runtime_metadata_round_trips_without_mutating_world_state() -> None:
    state = WorldState(
        schema_version=12,
        model_usage=[
            ModelUsageRecord(
                id="usage-1-story_turn",
                turn_index=1,
                provider="primary",
                task_type="story_turn",
                model="mock-story",
                input_tokens=100,
                output_tokens=20,
                total_tokens=120,
                cached_input_tokens=40,
                usage_reported=True,
                estimated_cost_usd=0.025,
                cost_source="reported_usage",
            )
        ],
        model_usage_total_calls=5,
        total_estimated_cost_usd=0.08,
        unpriced_model_calls=1,
        budget_enabled=True,
        budget_limit_usd=0.5,
        budget_tracking_started_turn=2,
        budget_spent_usd=0.04,
        budget_unpriced_calls=1,
    )
    original = state.model_dump(mode="json")

    metadata = runtime_metadata_from_legacy_state(state)
    projected = project_runtime_metadata_to_legacy_state(
        WorldState(schema_version=12),
        metadata,
    )

    assert metadata.total_calls == 5
    assert len(metadata.usage_ledger) == 1
    assert metadata.usage_ledger[0].cached_input_tokens == 40
    assert metadata.budget.enabled is True
    assert metadata.budget.limit_usd == 0.5
    assert projected.model_usage_total_calls == 5
    assert projected.total_estimated_cost_usd == 0.08
    assert projected.budget_spent_usd == 0.04
    assert state.model_dump(mode="json") == original


def test_world_state_rejects_legacy_kinds_in_extension_state_collection() -> None:
    with pytest.raises(ValidationError):
        WorldState.model_validate({
            "schema_version": 12,
            "entity_states": [
                {"ref": {"kind": "character", "id": "lyra"}}
            ],
        })
