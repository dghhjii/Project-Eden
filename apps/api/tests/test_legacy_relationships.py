import pytest

from app.compat.legacy_relationships import build_legacy_relationship_catalog
from app.domain.entities import EntityRef
from app.schemas import (
    CharacterProfile,
    FactionRelationRecord,
    NPCRelationshipRecord,
    RelationshipRecord,
    WorldDefinition,
    WorldFaction,
    WorldLocation,
    WorldState,
)


def make_world() -> WorldDefinition:
    return WorldDefinition(
        id="legacy-relationship-world",
        title="关系兼容测试",
        tagline="测试",
        premise="验证旧关系结构的只读投影。",
        setting="跨题材。",
        protagonist_name="主角",
        protagonist_role="探索者",
        opening_narration="开始。",
        opening_line="你好。",
        world_bible={
            "characters": [
                CharacterProfile(id="hero", name="主角"),
                CharacterProfile(id="mira", name="米拉", simulation_tier="supporting"),
                CharacterProfile(id="worker", name="雇员", simulation_tier="supporting"),
            ],
            "factions": [
                WorldFaction(id="guild-a", name="公会甲", goal="守护档案。"),
                WorldFaction(id="guild-b", name="公会乙", goal="维护航道。"),
            ],
            "locations": [WorldLocation(id="station", name="空间站", description="跨题材测试地点。")],
        },
    )


def test_legacy_relationships_preserve_direction_dimensions_evidence_and_source() -> None:
    world = make_world()
    state = WorldState(
        relationships=[
            RelationshipRecord(
                character_id="mira",
                score=35,
                label="关系改善",
                note="主角与米拉建立合作。",
                last_updated_turn=2,
            )
        ],
        npc_relationships=[
            NPCRelationshipRecord(
                source_character_id="mira",
                target_character_id="worker",
                familiarity=12,
                affinity=-8,
                trust=25,
                respect=5,
                tension=30,
                note="共同核对了账簿。",
                last_event_id="interaction-7",
                last_updated_turn=7,
            )
        ],
        faction_relations=[
            FactionRelationRecord(
                faction_a_id="guild-b",
                faction_b_id="guild-a",
                score=-20,
                label="关系紧张",
                last_event_id="faction-event-4",
                last_updated_turn=4,
            )
        ],
    )
    original_world = world.model_dump(mode="json")
    original_state = state.model_dump(mode="json")

    catalog = build_legacy_relationship_catalog(world, state)
    by_type = {
        item.relationship_type: item
        for item in catalog.relationships
        if item.source_ref.kind == "character" and item.target_ref.kind == "character"
    }

    player_relation = by_type["legacy_player_relation_score"]
    assert player_relation.source_ref == EntityRef(kind="character", id="hero")
    assert player_relation.target_ref == EntityRef(kind="character", id="mira")
    assert player_relation.strength == 35
    assert player_relation.evidence_event_ids == []

    assert by_type["trust"].strength == 25
    assert by_type["affinity"].strength == -8
    assert by_type["familiarity"].strength == 12
    assert by_type["tension"].strength == 30
    assert by_type["trust"].directionality == "directed"
    assert by_type["trust"].evidence_event_ids == ["interaction-7"]

    faction_relation = next(
        item for item in catalog.relationships
        if item.relationship_type == "faction_stance"
    )
    assert faction_relation.directionality == "undirected"
    assert faction_relation.source_ref == EntityRef(kind="faction", id="guild-a")
    assert faction_relation.target_ref == EntityRef(kind="faction", id="guild-b")
    assert faction_relation.strength == -20
    assert faction_relation.evidence_event_ids == ["faction-event-4"]

    assert world.model_dump(mode="json") == original_world
    assert state.model_dump(mode="json") == original_state


def test_legacy_relationship_adapter_rejects_dangling_entity_references() -> None:
    world = make_world()
    state = WorldState(
        relationships=[RelationshipRecord(character_id="missing", score=10)]
    )
    with pytest.raises(ValueError, match="unknown target entity"):
        build_legacy_relationship_catalog(world, state)
