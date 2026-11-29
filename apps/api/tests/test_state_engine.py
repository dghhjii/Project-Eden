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


def test_world_clock_advances_across_midnight() -> None:
    world = make_world()
    initial = create_initial_world_state(world, make_opening())
    initial.minute_of_day = 23 * 60 + 50
    result, warnings = apply_state_delta(
        world, initial, StateDelta(time_advance_minutes=30), turn_index=1
    )
    assert result.day_index == 2
    assert result.minute_of_day == 20
    assert result.world_time == "第 2 天 00:20"
    assert result.schema_version == 2
    assert warnings == []


def test_npc_location_is_derived_from_schedule_after_time_advance() -> None:
    from app.schemas import NPCScheduleEntry

    world = make_world()
    world.world_bible.characters[0].daily_schedule = [
        NPCScheduleEntry(id="morning", start_minute=480, end_minute=600,
                         location_id="harbor", activity="整理航海日志"),
        NPCScheduleEntry(id="midday", start_minute=600, end_minute=1080,
                         location_id="archive", activity="整理档案"),
    ]
    initial = create_initial_world_state(world, make_opening())
    assert initial.npc_presence[0].location_id == "harbor"
    result, _ = apply_state_delta(
        world, initial, StateDelta(time_advance_minutes=120), turn_index=1
    )
    assert result.world_time == "第 1 天 10:00"
    assert result.npc_presence[0].location_id == "archive"
    assert result.npc_presence[0].activity == "整理档案"


def test_npc_schedule_weekday_filter_and_clock_authority() -> None:
    from app.schemas import NPCScheduleEntry

    world = make_world()
    world.world_bible.characters[0].daily_schedule = [
        NPCScheduleEntry(id="weekly", start_minute=480, end_minute=900,
                         location_id="archive", activity="每周固定工作", weekdays=[6])
    ]
    initial = create_initial_world_state(world, make_opening())
    assert initial.npc_presence == []
    day_seven = initial.model_copy(update={"day_index": 7})
    result, _ = apply_state_delta(
        world, day_seven,
        StateDelta(time_advance_minutes=0, world_time="模型伪造时间"),
        turn_index=1,
    )
    assert result.npc_presence[0].location_id == "archive"
    assert result.world_time == "第 7 天 08:00"


def test_old_world_state_receives_safe_clock_defaults() -> None:
    from app.schemas import WorldState

    legacy = WorldState.model_validate({
        "schema_version": 1,
        "turn_index": 4,
        "world_time": "旧版本时间标签",
        "current_location_id": "harbor",
        "explored_location_ids": ["harbor"],
        "events": [],
        "npc_memories": [],
        "relationships": [],
        "inventory": [],
        "flags": {},
    })
    assert legacy.day_index == 1
    assert legacy.minute_of_day == 480
    assert legacy.npc_presence == []


def test_scheduled_activity_event_is_known_only_to_witnesses() -> None:
    from app.schemas import CharacterProfile, NPCScheduleEntry

    world = make_world()
    world.world_bible.characters.append(CharacterProfile(id="noah", name="诺亚"))
    lyra, mira, noah = world.world_bible.characters
    lyra.daily_schedule = [
        NPCScheduleEntry(id="harbor-shift", start_minute=480, end_minute=720,
                         location_id="harbor", activity="整理航海日志")
    ]
    mira.daily_schedule = [
        NPCScheduleEntry(id="harbor-visit", start_minute=510, end_minute=600,
                         location_id="harbor", activity="交接档案")
    ]
    noah.daily_schedule = [
        NPCScheduleEntry(id="archive-shift", start_minute=510, end_minute=600,
                         location_id="archive", activity="校验星图")
    ]
    initial = create_initial_world_state(world, make_opening())

    result, _ = apply_state_delta(
        world, initial, StateDelta(time_advance_minutes=60), turn_index=1
    )
    mira_event = next(event for event in result.events if "交接档案" in event.summary)

    assert mira_event.location_id == "harbor"
    assert set(mira_event.participant_character_ids) == {"mira"}
    assert set(mira_event.known_by_character_ids) == {"lyra", "mira"}
    assert any(memory.character_id == "lyra" and memory.source_event_id == mira_event.id
               for memory in result.npc_memories)
    assert any(memory.character_id == "mira" and memory.source_event_id == mira_event.id
               for memory in result.npc_memories)
    assert not any(memory.character_id == "noah" and memory.source_event_id == mira_event.id
                   for memory in result.npc_memories)


def test_scheduled_events_are_deterministic_and_not_duplicated_on_retry() -> None:
    from app.schemas import NPCScheduleEntry

    world = make_world()
    world.world_bible.characters[0].daily_schedule = [
        NPCScheduleEntry(id="morning", start_minute=510, end_minute=720,
                         location_id="harbor", activity="整理航海日志")
    ]
    initial = create_initial_world_state(world, make_opening())
    delta = StateDelta(time_advance_minutes=30)
    first, _ = apply_state_delta(world, initial, delta, turn_index=1)
    retried, _ = apply_state_delta(world, initial, delta, turn_index=1)

    first_events = [event.id for event in first.events if event.id.startswith("schedule-")]
    retry_events = [event.id for event in retried.events if event.id.startswith("schedule-")]
    assert first_events == retry_events
    assert len(first_events) == 1


def test_schedule_event_is_not_created_when_boundary_was_not_crossed() -> None:
    from app.schemas import NPCScheduleEntry

    world = make_world()
    world.world_bible.characters[0].daily_schedule = [
        NPCScheduleEntry(id="morning", start_minute=510, end_minute=720,
                         location_id="harbor", activity="整理航海日志")
    ]
    initial = create_initial_world_state(world, make_opening())
    initial.minute_of_day = 520
    result, _ = apply_state_delta(
        world, initial, StateDelta(time_advance_minutes=10), turn_index=1
    )
    assert not any(event.id.startswith("schedule-") for event in result.events)
