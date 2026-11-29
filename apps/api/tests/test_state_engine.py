from app.schemas import (
    CharacterProfile,
    RelationshipRecord,
    StateDelta,
    StoryTurn,
    WorldDefinition,
    WorldBible,
    WorldLocation,
)
from app.services.state_engine import apply_state_delta, create_initial_world_state


def make_world() -> WorldDefinition:
    return WorldDefinition(
        id="state-test-world",
        title="记忆港",
        tagline="测试世界",
        premise="记忆可以交易。",
        setting="一座港口城市。",
        protagonist_name="莉雅",
        protagonist_role="引路人",
        opening_narration="港口的灯光亮起。",
        opening_line="你来了。",
        choices=[],
        world_bible=WorldBible(
            locations=[
                WorldLocation(id="harbor", name="港口", description="临海城市。"),
                WorldLocation(id="archive", name="档案馆", description="保存记忆的建筑。"),
            ],
            characters=[
                CharacterProfile(id="lyra", name="莉雅", role="引路人"),
                CharacterProfile(id="mira", name="米拉", role="档案员"),
            ],
        ),
    )


def make_opening() -> StoryTurn:
    return StoryTurn(
        chapter="序章",
        narration="港口的灯光亮起。",
        speaker_name="莉雅",
        speaker_role="引路人",
        dialogue="你来了。",
        choices=[],
    )


def test_invalid_ids_and_uninformed_npc_memories_are_rejected() -> None:
    world = make_world()
    initial = create_initial_world_state(world, make_opening())
    delta = StateDelta(
        current_location_id="unknown-location",
        explored_location_ids=["archive", "unknown-location"],
        events=[
            {
                "id": "bad-event",
                "summary": "不应被保存的事件",
                "location_id": "unknown-location",
                "participant_character_ids": ["lyra"],
                "known_by_character_ids": ["lyra"],
            },
            {
                "id": "archive-event",
                "summary": "莉雅在档案馆发现一封信。",
                "location_id": "archive",
                "participant_character_ids": ["lyra"],
                "known_by_character_ids": ["lyra"],
            },
        ],
        npc_memories=[
            {
                "character_id": "mira",
                "content": "米拉记得这封信。",
                "source_event_id": "archive-event",
            },
            {
                "character_id": "lyra",
                "content": "我在档案馆发现了一封信。",
                "source_event_id": "archive-event",
            },
        ],
    )

    state, warnings = apply_state_delta(world, initial, delta, turn_index=1)

    assert state.current_location_id == "harbor"
    assert "archive" in state.explored_location_ids
    assert "unknown-location" not in state.explored_location_ids
    assert all(event.id != "turn-1-bad-event" for event in state.events)
    assert any(event.id == "turn-1-archive-event" for event in state.events)
    assert any(
        memory.character_id == "lyra" and memory.content == "我在档案馆发现了一封信。"
        for memory in state.npc_memories
    )
    assert not any(
        memory.character_id == "mira" and memory.content == "米拉记得这封信。"
        for memory in state.npc_memories
    )
    assert state.turn_index == 1
    assert len(warnings) >= 3


def test_relationships_are_clamped_and_inventory_and_flags_are_applied() -> None:
    world = make_world()
    initial = create_initial_world_state(world, make_opening())
    initial.relationships = [
        RelationshipRecord(character_id="lyra", score=95, label="信任")
    ]
    delta = StateDelta(
        relationship_changes=[
            {
                "character_id": "lyra",
                "score_delta": 20,
                "label": "高度信任",
                "note": "玩家保护了她。",
            },
            {
                "character_id": "missing-character",
                "score_delta": 10,
                "label": "无效关系",
            },
        ],
        inventory_additions=[
            {
                "item_id": "archive-key",
                "name": "档案馆钥匙",
                "description": "一把旧钥匙。",
                "quantity": 1,
            }
        ],
        flags_set=[{"key": "archive.door_open", "value": "true"}],
    )

    state, warnings = apply_state_delta(world, initial, delta, turn_index=1)

    assert state.relationships[0].score == 100
    assert state.relationships[0].label == "高度信任"
    assert state.inventory[0].item_id == "archive-key"
    assert state.flags["archive.door_open"] == "true"
    assert any("未知人物" in warning for warning in warnings)


def test_initial_state_tracks_opening_scene_and_speaker_memory() -> None:
    world = make_world()
    state = create_initial_world_state(world, make_opening())

    assert state.current_location_id == "harbor"
    assert state.explored_location_ids == ["harbor"]
    assert state.events[0].id == "opening-scene"
    assert state.npc_memories[0].character_id == "lyra"
    assert state.npc_memories[0].source_event_id == "opening-scene"
