import pytest

from app.schemas import (
    CharacterProfile,
    RelationshipRecord,
    WorldFaction,
    StateDelta,
    StoryTurn,
    WorldDefinition,
    WorldBible,
    WorldLocation,
    WorldEventRecord,
    NPCScheduleEntry,
    NPCRelationshipRecord,
)
from app.services.state_engine import apply_state_delta, create_initial_world_state
from app.services.state_transition import CURRENT_WORLD_STATE_SCHEMA_VERSION, migrate_world_state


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
    initial.current_location_id = "archive"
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

    assert state.current_location_id == "archive"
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


def test_state_transition_rejects_duplicate_historical_event_ids_before_side_effects() -> None:
    world = make_world()
    initial = create_initial_world_state(world, make_opening())
    initial.current_location_id = "harbor"

    source_event = WorldEventRecord(
        id="duplicate-historical-evidence",
        turn_index=0,
        summary="莉雅发现了一份港口记录。",
        participant_character_ids=["lyra"],
        known_by_character_ids=["lyra"],
        event_type="story_event",
        day_index=initial.day_index,
        minute_of_day=initial.minute_of_day,
    )
    conflicting_event = source_event.model_copy(deep=True)
    conflicting_event.summary = "同一 ID 却指向另一条历史记录。"
    conflicting_event.known_by_character_ids = []
    initial.events.extend([source_event, conflicting_event])
    before = initial.model_dump(mode="json")

    result, warnings = apply_state_delta(
        world,
        initial,
        StateDelta(
            current_location_id="archive",
            time_advance_minutes=30,
            npc_memories=[{
                "character_id": "lyra",
                "content": "我记得这份港口记录。",
                "source_event_id": source_event.id,
            }],
        ),
        turn_index=1,
    )

    assert initial.model_dump(mode="json") == before
    assert result.model_dump(mode="json") == before
    assert warnings == ["当前 WorldState 包含重复的历史事件 ID，已拒绝本次状态转移。"]


@pytest.mark.parametrize(
    "causal_edges",
    [
        {"cycle-self": ["cycle-self"]},
        {"cycle-a": ["cycle-b"], "cycle-b": ["cycle-a"]},
        {
            "cycle-a": ["cycle-b"],
            "cycle-b": ["cycle-c"],
            "cycle-c": ["cycle-a"],
        },
    ],
    ids=["self-loop", "two-node-cycle", "three-node-cycle"],
)
def test_state_transition_rejects_historical_causal_cycles_before_side_effects(
    causal_edges: dict[str, list[str]],
) -> None:
    world = make_world()
    initial = create_initial_world_state(world, make_opening())
    initial.current_location_id = "harbor"

    for event_id, cause_ids in causal_edges.items():
        initial.events.append(WorldEventRecord(
            id=event_id,
            turn_index=0,
            summary=f"历史事件 {event_id}",
            participant_character_ids=["lyra"],
            known_by_character_ids=["lyra"],
            event_type="story_event",
            day_index=initial.day_index,
            minute_of_day=initial.minute_of_day,
            caused_by_event_ids=cause_ids,
        ))
    before = initial.model_dump(mode="json")

    result, warnings = apply_state_delta(
        world,
        initial,
        StateDelta(current_location_id="archive", time_advance_minutes=30),
        turn_index=1,
    )

    assert initial.model_dump(mode="json") == before
    assert result.model_dump(mode="json") == before
    assert warnings == ["当前 WorldState 的历史事件因果关系包含循环，已拒绝本次状态转移。"]


def test_state_transition_accepts_acyclic_historical_causal_chain() -> None:
    world = make_world()
    initial = create_initial_world_state(world, make_opening())
    initial.current_location_id = "harbor"
    initial.events.extend([
        WorldEventRecord(
            id="causal-root",
            turn_index=0,
            summary="根事件",
            participant_character_ids=["lyra"],
            known_by_character_ids=["lyra"],
            event_type="story_event",
            day_index=initial.day_index,
            minute_of_day=initial.minute_of_day,
        ),
        WorldEventRecord(
            id="causal-middle",
            turn_index=0,
            summary="中间事件",
            participant_character_ids=["lyra"],
            known_by_character_ids=["lyra"],
            event_type="story_event",
            day_index=initial.day_index,
            minute_of_day=initial.minute_of_day,
            caused_by_event_ids=["causal-root"],
        ),
        WorldEventRecord(
            id="causal-leaf",
            turn_index=0,
            summary="叶事件",
            participant_character_ids=["lyra"],
            known_by_character_ids=["lyra"],
            event_type="story_event",
            day_index=initial.day_index,
            minute_of_day=initial.minute_of_day,
            caused_by_event_ids=["causal-middle"],
        ),
    ])
    before = initial.model_dump(mode="json")

    result, warnings = apply_state_delta(
        world,
        initial,
        StateDelta(current_location_id="archive", time_advance_minutes=0),
        turn_index=1,
    )

    assert warnings == []
    assert result.current_location_id == "archive"
    assert initial.model_dump(mode="json") == before


@pytest.mark.parametrize(
    ("parent_time_offset", "should_accept"),
    [
        (-1, True),
        (0, True),
        (1, False),
        (1440, False),
    ],
    ids=[
        "earlier-parent",
        "equal-time-parent",
        "future-parent-one-minute",
        "future-parent-next-day",
    ],
)
def test_state_transition_validates_retained_historical_causal_edge_world_time(
    parent_time_offset: int,
    should_accept: bool,
) -> None:
    world = make_world()
    initial = create_initial_world_state(world, make_opening())
    initial.current_location_id = "harbor"
    initial.day_index = 2
    initial.minute_of_day = 600

    child_absolute_minute = (initial.day_index - 1) * 1440 + initial.minute_of_day
    parent_absolute_minute = child_absolute_minute + parent_time_offset
    parent_day_zero, parent_minute_of_day = divmod(parent_absolute_minute, 1440)
    initial.events.extend([
        WorldEventRecord(
            id="historical-parent",
            turn_index=0,
            summary="父事件",
            participant_character_ids=["lyra"],
            known_by_character_ids=["lyra"],
            event_type="story_event",
            day_index=parent_day_zero + 1,
            minute_of_day=parent_minute_of_day,
        ),
        WorldEventRecord(
            id="historical-child",
            turn_index=0,
            summary="子事件",
            participant_character_ids=["lyra"],
            known_by_character_ids=["lyra"],
            event_type="story_event",
            day_index=initial.day_index,
            minute_of_day=initial.minute_of_day,
            caused_by_event_ids=["historical-parent"],
        ),
    ])
    before = initial.model_dump(mode="json")

    result, warnings = apply_state_delta(
        world,
        initial,
        StateDelta(current_location_id="archive", time_advance_minutes=0),
        turn_index=1,
    )

    assert initial.model_dump(mode="json") == before
    if should_accept:
        assert warnings == []
        assert result.current_location_id == "archive"
    else:
        assert result.model_dump(mode="json") == before
        assert warnings == [
            "当前 WorldState 的历史因果边引用了晚于子事件的父事件，已拒绝本次状态转移。"
        ]


def test_relationships_are_clamped_and_inventory_and_flags_are_applied() -> None:
    world = make_world()
    initial = create_initial_world_state(world, make_opening())
    initial.relationships = [
        RelationshipRecord(character_id="mira", score=95, label="信任")
    ]
    delta = StateDelta(
        events=[
            {"id": "shared-cooperation", "summary": "双方合作保护档案。",
             "participant_character_ids": ["lyra", "mira"]},
            {"id": "key-acquisition", "summary": "玩家拾取档案馆钥匙。",
             "location_id": "harbor", "participant_character_ids": ["lyra"],
             "inventory_effects": [{"item_id": "archive-key", "operation": "add", "quantity": 1}]},
            {"id": "door-open", "summary": "玩家打开档案馆门。",
             "location_id": "harbor", "participant_character_ids": ["lyra"],
             "flag_effects": [{"key": "archive.door_open", "operation": "set", "value": "true"}]},
        ],
        relationship_changes=[
            {
                "character_id": "mira",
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
    assert state.relationships[0].evidence_event_ids == ["turn-1-shared-cooperation"]
    assert state.inventory[0].item_id == "archive-key"
    assert next(e for e in state.events if e.id == "turn-1-key-acquisition").inventory_effects[0].after_quantity == 1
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
    assert result.schema_version == CURRENT_WORLD_STATE_SCHEMA_VERSION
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


def test_npc_interaction_requires_same_location_and_creates_private_causal_memories() -> None:
    from app.schemas import CharacterProfile, NPCScheduleEntry

    world = make_world()
    world.world_bible.characters.extend([
        CharacterProfile(id="noah", name="诺亚"),
        CharacterProfile(id="sora", name="空"),
    ])
    lyra, mira, noah, sora = world.world_bible.characters
    lyra.daily_schedule = [
        NPCScheduleEntry(id="lyra-morning", start_minute=480, end_minute=720,
                         location_id="harbor", activity="核对异常星图")
    ]
    mira.daily_schedule = [
        NPCScheduleEntry(id="mira-morning", start_minute=480, end_minute=720,
                         location_id="harbor", activity="复核封存档案")
    ]
    noah.daily_schedule = [
        NPCScheduleEntry(id="noah-morning", start_minute=480, end_minute=720,
                         location_id="harbor", activity="整理来访记录")
    ]
    sora.daily_schedule = [
        NPCScheduleEntry(id="sora-morning", start_minute=480, end_minute=720,
                         location_id="archive", activity="校对星图")
    ]
    initial = create_initial_world_state(world, make_opening())
    result, warnings = apply_state_delta(
        world, initial,
        StateDelta(time_advance_minutes=15, npc_interactions=[{
            "id": "lyra-asks-mira",
            "actor_character_id": "lyra",
            "target_character_id": "mira",
            "location_id": "harbor",
            "interaction_type": "exchange",
            "summary": "莉雅向米拉展示重新亮起的星图，米拉答应协助核验档案记录。",
            "caused_by_event_ids": ["opening-scene"],
            "importance": 2,
        }]),
        turn_index=1,
    )
    interaction = next(event for event in result.events if event.event_type == "npc_interaction")
    assert interaction.participant_character_ids == ["lyra", "mira"]
    assert set(interaction.known_by_character_ids) == {"lyra", "mira", "noah"}
    assert interaction.location_id == "harbor"
    assert interaction.world_time == "第 1 天 08:00"
    assert interaction.caused_by_event_ids == ["opening-scene"]
    from app.domain.entities import EntityRef
    assert interaction.actor_ref == EntityRef(kind="character", id="lyra")
    assert interaction.target_refs == [EntityRef(kind="character", id="mira")]
    assert interaction.source_action_id is None
    assert any(memory.character_id == "lyra" and memory.source_event_id == interaction.id
               for memory in result.npc_memories)
    assert any(memory.character_id == "mira" and memory.source_event_id == interaction.id
               for memory in result.npc_memories)
    assert any(memory.character_id == "noah" and memory.source_event_id == interaction.id
               for memory in result.npc_memories)
    assert not any(memory.character_id == "sora" and memory.source_event_id == interaction.id
                   for memory in result.npc_memories)
    assert result.world_time == "第 1 天 08:15"
    assert result.schema_version == CURRENT_WORLD_STATE_SCHEMA_VERSION
    assert warnings == []


def test_npc_interaction_rejects_unknown_self_and_non_copresent_participants() -> None:
    from app.schemas import NPCScheduleEntry

    world = make_world()
    lyra, mira = world.world_bible.characters
    lyra.daily_schedule = [
        NPCScheduleEntry(id="lyra-harbor", start_minute=480, end_minute=720,
                         location_id="harbor", activity="整理档案")
    ]
    mira.daily_schedule = [
        NPCScheduleEntry(id="mira-archive", start_minute=480, end_minute=720,
                         location_id="archive", activity="核对记录")
    ]
    initial = create_initial_world_state(world, make_opening())
    result, warnings = apply_state_delta(
        world, initial,
        StateDelta(npc_interactions=[
            {"id":"split-location","actor_character_id":"lyra","target_character_id":"mira",
             "location_id":"harbor","summary":"不应发生的跨地点对话"},
            {"id":"self","actor_character_id":"lyra","target_character_id":"lyra",
             "location_id":"harbor","summary":"自我互动"},
            {"id":"unknown","actor_character_id":"missing","target_character_id":"lyra",
             "location_id":"harbor","summary":"未知人物互动"},
        ]),
        turn_index=1,
    )
    assert not any(event.event_type == "npc_interaction" for event in result.events)
    assert len(warnings) >= 3


def test_npc_interaction_rejects_cause_unknown_to_all_participants() -> None:
    from app.schemas import CharacterProfile, NPCScheduleEntry, WorldEventRecord

    world = make_world()
    world.world_bible.characters.append(CharacterProfile(id="noah", name="诺亚"))
    lyra, mira = world.world_bible.characters[:2]
    lyra.daily_schedule = [
        NPCScheduleEntry(id="lyra-morning", start_minute=480, end_minute=720,
                         location_id="harbor", activity="整理档案")
    ]
    mira.daily_schedule = [
        NPCScheduleEntry(id="mira-morning", start_minute=480, end_minute=720,
                         location_id="harbor", activity="复核记录")
    ]
    initial = create_initial_world_state(world, make_opening())
    initial.events.append(WorldEventRecord(
        id="noah-private-event", turn_index=0, summary="诺亚独自发现了一份密档。",
        participant_character_ids=["noah"], known_by_character_ids=["noah"],
        location_id="archive", world_time="第 1 天 07:00",
    ))
    result, warnings = apply_state_delta(
        world, initial,
        StateDelta(npc_interactions=[{
            "id":"invalid-cause","actor_character_id":"lyra","target_character_id":"mira",
            "location_id":"harbor","summary":"引用了参与者都不知道的密档。",
            "caused_by_event_ids":["noah-private-event"],
        }]),
        turn_index=1,
    )
    assert not any(event.event_type == "npc_interaction" for event in result.events)
    assert any("不知情" in warning for warning in warnings)


def test_generic_events_keep_only_causally_known_event_references() -> None:
    world = make_world()
    world.world_bible.characters[1].daily_schedule = [
        NPCScheduleEntry(
            id="mira-archive",
            start_minute=480,
            end_minute=600,
            location_id="archive",
            activity="在档案馆核对记录",
        )
    ]
    initial = create_initial_world_state(world, make_opening())
    result, warnings = apply_state_delta(
        world, initial,
        StateDelta(events=[
            {"id":"follow-up-1","summary":"莉雅决定复核开场异常。","location_id":"harbor",
             "participant_character_ids":["lyra"],"known_by_character_ids":["lyra"],
             "caused_by_event_ids":["opening-scene"]},
            {"id":"follow-up-2","summary":"米拉突然知道了莉雅的决定。","location_id":"archive",
             "participant_character_ids":["mira"],"known_by_character_ids":["mira"],
             "caused_by_event_ids":["follow-up-1"]},
        ]),
        turn_index=1,
    )
    first = next(event for event in result.events if event.summary.startswith("莉雅决定"))
    second = next(event for event in result.events if event.summary.startswith("米拉突然"))
    assert first.caused_by_event_ids == ["opening-scene"]
    assert second.caused_by_event_ids == []
    assert any("不知情" in warning for warning in warnings)


def test_generic_story_event_knowledge_is_derived_from_present_participants_and_witnesses() -> None:
    world = make_world()
    world.world_bible.characters[1].daily_schedule = [
        NPCScheduleEntry(
            id="mira-harbor",
            start_minute=480,
            end_minute=600,
            location_id="harbor",
            activity="在港口整理档案",
        )
    ]
    world.world_bible.characters.append(CharacterProfile(id="noah", name="诺亚"))
    initial = create_initial_world_state(world, make_opening())

    result, warnings = apply_state_delta(
        world,
        initial,
        StateDelta(
            time_advance_minutes=0,
            events=[{
                "id": "harbor-secret",
                "summary": "莉雅在港口发现一条秘密线索。",
                "location_id": "harbor",
                "participant_character_ids": ["lyra", "noah"],
                # The model claims an absent character participated and knows the event.
                "known_by_character_ids": ["lyra", "mira", "noah"],
            }],
            npc_memories=[
                {
                    "character_id": "mira",
                    "content": "我在港口目睹了这条线索。",
                    "source_event_id": "harbor-secret",
                },
                {
                    "character_id": "noah",
                    "content": "我在远处也知道了这条线索。",
                    "source_event_id": "harbor-secret",
                },
            ],
        ),
        turn_index=1,
    )

    event = next(item for item in result.events if item.summary.startswith("莉雅在港口"))
    assert event.participant_character_ids == ["lyra"]
    assert event.known_by_character_ids == ["lyra", "mira"]
    assert any(
        memory.character_id == "mira" and memory.source_event_id == event.id
        for memory in result.npc_memories
    )
    assert not any(
        memory.character_id == "noah" and memory.source_event_id == event.id
        for memory in result.npc_memories
    )
    assert any("非参与者或非现场目击者" in warning for warning in warnings)
    assert not any(item.summary == event.summary for item in initial.events)


def test_npc_interaction_is_deterministic_on_retry() -> None:
    from app.schemas import NPCScheduleEntry

    world = make_world()
    for character in world.world_bible.characters:
        character.daily_schedule = [
            NPCScheduleEntry(id=f"{character.id}-morning", start_minute=480, end_minute=720,
                             location_id="harbor", activity="整理档案")
        ]
    initial = create_initial_world_state(world, make_opening())
    delta = StateDelta(npc_interactions=[{
        "id":"stable-conversation","actor_character_id":"lyra","target_character_id":"mira",
        "location_id":"harbor","summary":"莉雅与米拉讨论了档案异常。",
        "caused_by_event_ids":["opening-scene"],
    }])
    initial_snapshot = initial.model_dump(mode="json")
    first, first_warnings = apply_state_delta(world, initial, delta, turn_index=1)
    retried, retry_warnings = apply_state_delta(world, initial, delta, turn_index=1)
    first_events = [event.id for event in first.events if event.event_type == "npc_interaction"]
    retry_events = [event.id for event in retried.events if event.event_type == "npc_interaction"]
    first_memories = [(item.id, item.character_id, item.source_event_id) for item in first.npc_memories]
    retry_memories = [(item.id, item.character_id, item.source_event_id) for item in retried.npc_memories]
    assert first_events == retry_events
    assert first_memories == retry_memories
    assert first.model_dump(mode="json") == retried.model_dump(mode="json")
    assert first_warnings == retry_warnings
    assert initial.model_dump(mode="json") == initial_snapshot
    assert len(first_events) == 1


def test_local_fallback_proposes_interaction_for_co_present_npcs() -> None:
    from app.schemas import GameTurnRequest, NPCScheduleEntry
    from app.services.state_engine import build_fallback_state_delta

    world = make_world()
    for character in world.world_bible.characters:
        character.daily_schedule = [
            NPCScheduleEntry(id=f"{character.id}-morning", start_minute=480, end_minute=720,
                             location_id="harbor", activity="整理档案")
        ]
    initial = create_initial_world_state(world, make_opening())
    delta = build_fallback_state_delta(GameTurnRequest(
        world=world, world_state=initial, player_action="暂时等待并观察"
    ))
    assert len(delta.npc_interactions) == 1
    assert delta.npc_interactions[0].actor_character_id == "lyra"
    assert delta.npc_interactions[0].target_character_id == "mira"
    assert delta.npc_interactions[0].caused_by_event_ids == ["opening-scene"]


def test_old_world_event_json_gets_safe_causality_defaults() -> None:
    from app.schemas import WorldEventRecord, WorldState

    legacy = WorldState.model_validate({
        "schema_version": 2,
        "events": [{
            "id":"legacy-event","turn_index":1,"summary":"旧版本事件",
            "location_id":"harbor","participant_character_ids":["lyra"],
            "known_by_character_ids":["lyra"],"importance":2,
        }],
    })
    event = legacy.events[0]
    assert event.event_type == "story_event"
    assert event.world_time == ""
    assert event.caused_by_event_ids == []
    upgraded, _ = apply_state_delta(
        make_world(), legacy, StateDelta(time_advance_minutes=0), turn_index=2
    )
    assert upgraded.schema_version == CURRENT_WORLD_STATE_SCHEMA_VERSION


def _add_test_goals(world: WorldDefinition) -> None:
    from app.schemas import NPCGoalDefinition

    world.world_bible.characters[0].goals = [
        NPCGoalDefinition(
            id="recover-map",
            title="找回失落星图",
            description="查明被删除的星图副本存放地点。",
            success_condition="取得并核验完整星图。",
            priority=5,
        )
    ]
    world.world_bible.characters[1].goals = [
        NPCGoalDefinition(
            id="audit-records",
            title="核实档案篡改",
            description="找出访客记录被修改的时间和经手人。",
            success_condition="确认篡改时间及责任人。",
            priority=4,
        )
    ]


def test_character_goals_initialize_and_legacy_world_state_upgrades_additively() -> None:
    from app.schemas import WorldState

    world = make_world()
    _add_test_goals(world)
    initial = create_initial_world_state(world, make_opening())
    assert initial.schema_version == CURRENT_WORLD_STATE_SCHEMA_VERSION
    assert {(item.character_id, item.goal_id) for item in initial.npc_goals} == {
        ("lyra", "recover-map"),
        ("mira", "audit-records"),
    }

    legacy = WorldState.model_validate({
        "schema_version": 3,
        "events": [{
            "id": "opening-scene",
            "turn_index": 0,
            "summary": "旧存档中的开场事件",
            "participant_character_ids": ["lyra"],
            "known_by_character_ids": ["lyra"],
        }],
    })
    upgraded, warnings = apply_state_delta(
        world, legacy, StateDelta(time_advance_minutes=0), turn_index=1
    )
    assert upgraded.schema_version == CURRENT_WORLD_STATE_SCHEMA_VERSION
    assert upgraded.npc_plans == []
    assert upgraded.npc_travel == []
    assert {(item.character_id, item.goal_id) for item in upgraded.npc_goals} == {
        ("lyra", "recover-map"),
        ("mira", "audit-records"),
    }
    assert warnings == []


def test_goal_progress_and_task_lifecycle_require_known_evidence() -> None:
    world = make_world()
    world.world_bible.characters[1].daily_schedule = [
        NPCScheduleEntry(
            id="mira-harbor",
            start_minute=480,
            end_minute=600,
            location_id="harbor",
            activity="在港口核对星图",
        )
    ]
    _add_test_goals(world)
    initial = create_initial_world_state(world, make_opening())
    first, warnings = apply_state_delta(
        world,
        initial,
        StateDelta(
            time_advance_minutes=0,
            events=[{
                "id": "shared-discovery",
                "summary": "莉雅与米拉共同核验了被删除的星图记录。",
                "location_id": "harbor",
                "participant_character_ids": ["lyra", "mira"],
                "known_by_character_ids": ["lyra", "mira"],
            }],
            npc_goal_updates=[{
                "character_id": "lyra",
                "goal_id": "recover-map",
                "status": "active",
                "progress": 25,
                "current_step": "核对被删除星图的索引编号",
                "source_event_id": "shared-discovery",
            }],
            task_updates=[{
                "id": "verify-star-map",
                "title": "核验星图副本",
                "description": "比对档案索引与米拉保存的副本。",
                "owner_character_ids": ["lyra", "mira"],
                "goal_character_id": "lyra",
                "goal_id": "recover-map",
                "location_id": "harbor",
                "status": "open",
                "progress": 0,
                "source_event_id": "shared-discovery",
            }],
        ),
        turn_index=1,
    )
    lyra_goal = next(item for item in first.npc_goals if item.character_id == "lyra")
    task = next(item for item in first.tasks if item.id == "verify-star-map")
    assert lyra_goal.progress == 25
    assert lyra_goal.last_event_id.startswith("turn-1-")
    assert task.status == "open"
    assert task.owner_character_ids == ["lyra", "mira"]
    assert task.related_event_ids == [lyra_goal.last_event_id]
    assert warnings == []

    second, warnings = apply_state_delta(
        world,
        first,
        StateDelta(
            time_advance_minutes=0,
            npc_goal_updates=[{
                "character_id": "lyra",
                "goal_id": "recover-map",
                "status": "active",
                "progress": 55,
                "current_step": "开始核对副本上的时间戳",
                "source_event_id": task.related_event_ids[0],
            }],
            task_updates=[{
                "id": "verify-star-map",
                "title": "核验星图副本",
                "description": "比对档案索引与米拉保存的副本。",
                "owner_character_ids": ["lyra", "mira"],
                "goal_character_id": "lyra",
                "goal_id": "recover-map",
                "location_id": "harbor",
                "status": "in_progress",
                "progress": 40,
                "source_event_id": task.related_event_ids[0],
            }],
        ),
        turn_index=2,
    )
    assert next(item for item in second.npc_goals if item.character_id == "lyra").progress == 55
    updated_task = next(item for item in second.tasks if item.id == "verify-star-map")
    assert updated_task.status == "in_progress"
    assert updated_task.progress == 40
    assert updated_task.created_turn == 1
    assert updated_task.updated_turn == 2
    assert warnings == []


def test_goal_and_task_updates_reject_private_evidence_and_backward_progress() -> None:
    world = make_world()
    world.world_bible.characters[1].daily_schedule = [
        NPCScheduleEntry(
            id="mira-harbor",
            start_minute=480,
            end_minute=600,
            location_id="harbor",
            activity="在港口核对星图",
        )
    ]
    _add_test_goals(world)
    initial = create_initial_world_state(world, make_opening())

    rejected, warnings = apply_state_delta(
        world,
        initial,
        StateDelta(
            time_advance_minutes=0,
            npc_goal_updates=[{
                "character_id": "mira",
                "goal_id": "audit-records",
                "status": "active",
                "progress": 50,
                "source_event_id": "opening-scene",
            }],
            task_updates=[{
                "id": "shared-task",
                "title": "共同调查",
                "owner_character_ids": ["lyra", "mira"],
                "status": "open",
                "progress": 0,
                "source_event_id": "opening-scene",
            }],
        ),
        turn_index=1,
    )
    assert next(item for item in rejected.npc_goals if item.character_id == "mira").progress == 0
    assert rejected.tasks == []
    assert any("不知情" in warning for warning in warnings)

    valid, warnings = apply_state_delta(
        world,
        initial,
        StateDelta(
            time_advance_minutes=0,
            events=[{
                "id": "shared-evidence",
                "summary": "莉雅和米拉共同检查了档案。",
                "location_id": "harbor",
                "participant_character_ids": ["lyra", "mira"],
                "known_by_character_ids": ["lyra", "mira"],
            }],
            npc_goal_updates=[{
                "character_id": "lyra",
                "goal_id": "recover-map",
                "status": "active",
                "progress": 50,
                "source_event_id": "shared-evidence",
            }],
            task_updates=[{
                "id": "monotonic-task",
                "title": "检查证据",
                "owner_character_ids": ["lyra"],
                "status": "in_progress",
                "progress": 50,
                "source_event_id": "shared-evidence",
            }],
        ),
        turn_index=1,
    )
    assert warnings == []
    evidence_id = next(item for item in valid.events if item.summary.startswith("莉雅和米拉")).id
    regressed, warnings = apply_state_delta(
        world,
        valid,
        StateDelta(
            time_advance_minutes=0,
            npc_goal_updates=[{
                "character_id": "lyra",
                "goal_id": "recover-map",
                "status": "active",
                "progress": 20,
                "source_event_id": evidence_id,
            }],
            task_updates=[{
                "id": "monotonic-task",
                "title": "检查证据",
                "owner_character_ids": ["lyra"],
                "status": "in_progress",
                "progress": 10,
                "source_event_id": evidence_id,
            }],
        ),
        turn_index=2,
    )
    assert next(item for item in regressed.npc_goals if item.character_id == "lyra").progress == 50
    assert next(item for item in regressed.tasks if item.id == "monotonic-task").progress == 50
    assert len(warnings) >= 2


def test_goal_task_updates_are_deterministic_and_do_not_duplicate() -> None:
    world = make_world()
    _add_test_goals(world)
    initial = create_initial_world_state(world, make_opening())
    delta = StateDelta(
        time_advance_minutes=0,
        task_updates=[{
            "id": "stable-task",
            "title": "核对档案",
            "owner_character_ids": ["lyra"],
            "status": "open",
            "progress": 0,
            "source_event_id": "opening-scene",
        }],
    )
    first, _ = apply_state_delta(world, initial, delta, turn_index=1)
    retried, _ = apply_state_delta(world, initial, delta, turn_index=1)
    assert len(first.tasks) == 1
    assert len(retried.tasks) == 1
    assert first.tasks[0].model_dump() == retried.tasks[0].model_dump()


def test_goal_task_reject_invalid_ids_locations_and_linked_goal_ownership() -> None:
    world = make_world()
    _add_test_goals(world)
    initial = create_initial_world_state(world, make_opening())
    result, warnings = apply_state_delta(
        world,
        initial,
        StateDelta(
            time_advance_minutes=0,
            npc_goal_updates=[{
                "character_id": "lyra",
                "goal_id": "goal-that-does-not-exist",
                "status": "active",
                "progress": 20,
                "source_event_id": "opening-scene",
            }],
            task_updates=[
                {
                    "id": "unknown-owner",
                    "title": "无效负责人任务",
                    "owner_character_ids": ["ghost"],
                    "status": "open",
                    "progress": 0,
                    "source_event_id": "opening-scene",
                },
                {
                    "id": "unknown-location",
                    "title": "无效地点任务",
                    "owner_character_ids": ["lyra"],
                    "location_id": "moon-base",
                    "status": "open",
                    "progress": 0,
                    "source_event_id": "opening-scene",
                },
                {
                    "id": "wrong-goal-owner",
                    "title": "错误目标归属任务",
                    "owner_character_ids": ["lyra"],
                    "goal_character_id": "mira",
                    "goal_id": "audit-records",
                    "status": "open",
                    "progress": 0,
                    "source_event_id": "opening-scene",
                },
            ],
        ),
        turn_index=1,
    )
    assert next(item for item in result.npc_goals if item.character_id == "lyra").progress == 0
    assert result.tasks == []
    assert len(warnings) >= 4


def test_completed_goal_and_task_are_terminal() -> None:
    world = make_world()
    _add_test_goals(world)
    initial = create_initial_world_state(world, make_opening())
    completed, warnings = apply_state_delta(
        world,
        initial,
        StateDelta(
            time_advance_minutes=0,
            npc_goal_updates=[{
                "character_id": "lyra",
                "goal_id": "recover-map",
                "status": "completed",
                "progress": 100,
                "current_step": "已取得并核验完整星图。",
                "source_event_id": "opening-scene",
            }],
            task_updates=[{
                "id": "completed-task",
                "title": "核验最终星图",
                "owner_character_ids": ["lyra"],
                "status": "open",
                "progress": 0,
                "source_event_id": "opening-scene",
            }],
        ),
        turn_index=1,
    )
    assert warnings == []
    next_state, warnings = apply_state_delta(
        world,
        completed,
        StateDelta(
            time_advance_minutes=0,
            task_updates=[{
                "id": "completed-task",
                "title": "核验最终星图",
                "owner_character_ids": ["lyra"],
                "status": "completed",
                "progress": 100,
                "source_event_id": "opening-scene",
            }],
        ),
        turn_index=2,
    )
    assert next(item for item in next_state.tasks if item.id == "completed-task").status == "completed"
    final, warnings = apply_state_delta(
        world,
        next_state,
        StateDelta(
            time_advance_minutes=0,
            npc_goal_updates=[{
                "character_id": "lyra",
                "goal_id": "recover-map",
                "status": "active",
                "progress": 100,
                "source_event_id": "opening-scene",
            }],
            task_updates=[{
                "id": "completed-task",
                "title": "核验最终星图",
                "owner_character_ids": ["lyra"],
                "status": "in_progress",
                "progress": 100,
                "source_event_id": "opening-scene",
            }],
        ),
        turn_index=3,
    )
    assert next(item for item in final.npc_goals if item.character_id == "lyra").status == "completed"
    assert next(item for item in final.tasks if item.id == "completed-task").status == "completed"
    assert len(warnings) >= 2


def _make_plan(plan_id: str = "lyra-map-plan") -> dict:
    return {
        "id": plan_id,
        "character_id": "lyra",
        "goal_id": "recover-map",
        "title": "追查失落星图",
        "rationale": "先核验港口线索，再前往档案馆比对记录。",
        "steps": [
            {
                "id": "inspect-harbor-records",
                "title": "核验港口记录",
                "description": "检查星图副本的出入库登记。",
                "action_type": "investigate",
                "location_id": "harbor",
                "depends_on_step_ids": [],
            },
            {
                "id": "travel-to-archive",
                "title": "前往档案馆",
                "description": "前往档案馆核对原始记录。",
                "action_type": "travel",
                "location_id": "archive",
                "depends_on_step_ids": ["inspect-harbor-records"],
            },
            {
                "id": "question-mira",
                "title": "向米拉核实记录",
                "description": "询问米拉是否见过被删除的星图副本。",
                "action_type": "conversation",
                "location_id": "archive",
                "target_character_id": "mira",
                "depends_on_step_ids": ["travel-to-archive"],
            },
        ],
        "source_event_id": "opening-scene",
    }


def _add_plan_schedules(world: WorldDefinition) -> None:
    world.world_bible.characters[0].daily_schedule = [
        NPCScheduleEntry(
            id="lyra-harbor",
            start_minute=480,
            end_minute=540,
            location_id="harbor",
            activity="整理港口档案",
        ),
        NPCScheduleEntry(
            id="lyra-harbor-afternoon",
            start_minute=600,
            end_minute=720,
            location_id="harbor",
            activity="整理下午档案",
        )
    ]
    world.world_bible.characters[1].daily_schedule = [
        NPCScheduleEntry(
            id="mira-archive",
            start_minute=480,
            end_minute=720,
            location_id="archive",
            activity="查阅档案",
        )
    ]


def test_npc_plan_creation_requires_known_active_owned_goal_and_ordered_dependencies() -> None:
    world = make_world()
    _add_test_goals(world)
    initial = create_initial_world_state(world, make_opening())

    private_plan = _make_plan("mira-private-plan")
    private_plan["character_id"] = "mira"
    private_plan["goal_id"] = "audit-records"
    private_plan["steps"][2]["target_character_id"] = "lyra"
    rejected, warnings = apply_state_delta(
        world,
        initial,
        StateDelta(npc_plan_creations=[private_plan], time_advance_minutes=0),
        turn_index=1,
    )
    assert rejected.npc_plans == []
    assert any("并不知情" in warning for warning in warnings)

    invalid_plan = _make_plan("invalid-dependency-plan")
    invalid_plan["steps"][1]["depends_on_step_ids"] = ["question-mira"]
    invalid_plan["steps"][2]["depends_on_step_ids"] = ["travel-to-archive"]
    invalid_location_plan = _make_plan("invalid-location-plan")
    invalid_location_plan["steps"][0]["location_id"] = "unknown-place"
    rejected, warnings = apply_state_delta(
        world,
        initial,
        StateDelta(
            npc_plan_creations=[invalid_plan, invalid_location_plan],
            time_advance_minutes=0,
        ),
        turn_index=1,
    )
    assert rejected.npc_plans == []
    assert len(warnings) >= 2

    valid_plan = _make_plan()
    created, warnings = apply_state_delta(
        world,
        initial,
        StateDelta(npc_plan_creations=[valid_plan], time_advance_minutes=0),
        turn_index=1,
    )
    assert warnings == []
    assert len(created.npc_plans) == 1
    plan = created.npc_plans[0]
    assert plan.status == "active"
    assert plan.current_step_id == "inspect-harbor-records"
    assert [step.id for step in plan.steps] == [
        "inspect-harbor-records", "travel-to-archive", "question-mira"
    ]

    duplicate_plan = _make_plan("lyra-map-plan-second")
    duplicate, warnings = apply_state_delta(
        world,
        created,
        StateDelta(npc_plan_creations=[duplicate_plan], time_advance_minutes=0),
        turn_index=2,
    )
    assert len(duplicate.npc_plans) == 1
    assert any("重复创建" in warning for warning in warnings)


def test_npc_plan_actions_require_ready_steps_and_current_location() -> None:
    world = make_world()
    _add_test_goals(world)
    _add_plan_schedules(world)
    initial = create_initial_world_state(world, make_opening())
    plan = _make_plan()
    plan["steps"][0]["location_id"] = "archive"

    result, warnings = apply_state_delta(
        world,
        initial,
        StateDelta(
            time_advance_minutes=0,
            npc_plan_creations=[plan],
            npc_actions=[{
                "id": "wrong-location-action",
                "character_id": "lyra",
                "plan_id": "lyra-map-plan",
                "step_id": "inspect-harbor-records",
                "action_type": "investigate",
                "status": "completed",
                "progress": 100,
                "summary": "莉雅在档案馆核验了港口记录。",
                "source_event_id": "opening-scene",
            }],
        ),
        turn_index=1,
    )
    assert result.npc_plans[0].steps[0].status == "pending"
    assert any("必须先执行有效的移动步骤" in warning for warning in warnings)

    result, warnings = apply_state_delta(
        world,
        initial,
        StateDelta(
            time_advance_minutes=0,
            npc_plan_creations=[_make_plan()],
            npc_actions=[{
                "id": "skip-prerequisite-action",
                "character_id": "lyra",
                "plan_id": "lyra-map-plan",
                "step_id": "travel-to-archive",
                "action_type": "travel",
                "status": "in_progress",
                "progress": 0,
                "summary": "莉雅试图直接前往档案馆。",
                "source_event_id": "opening-scene",
                "travel_minutes": 60,
            }],
        ),
        turn_index=1,
    )
    assert result.npc_travel == []
    assert result.npc_plans[0].steps[1].status == "pending"
    assert any("前置步骤尚未完成" in warning for warning in warnings)


def test_npc_travel_arrival_completes_step_and_enables_cross_location_action() -> None:
    world = make_world()
    _add_test_goals(world)
    _add_plan_schedules(world)
    initial = create_initial_world_state(world, make_opening())
    plan = _make_plan()
    departure, warnings = apply_state_delta(
        world,
        initial,
        StateDelta(
            time_advance_minutes=0,
            npc_plan_creations=[plan],
            npc_actions=[{
                "id": "depart-for-archive",
                "character_id": "lyra",
                "plan_id": "lyra-map-plan",
                "step_id": "inspect-harbor-records",
                "action_type": "investigate",
                "status": "completed",
                "progress": 100,
                "summary": "莉雅核验了港口档案，发现线索指向档案馆。",
                "source_event_id": "opening-scene",
            }],
        ),
        turn_index=1,
    )
    assert warnings == []
    # The second step is now ready; start the journey on the next player turn.
    travel, warnings = apply_state_delta(
        world,
        departure,
        StateDelta(
            time_advance_minutes=0,
            npc_actions=[{
                "id": "depart-for-archive",
                "character_id": "lyra",
                "plan_id": "lyra-map-plan",
                "step_id": "travel-to-archive",
                "action_type": "travel",
                "status": "in_progress",
                "progress": 0,
                "summary": "莉雅从港口出发，前往档案馆。",
                "source_event_id": departure.npc_plans[0].steps[0].last_event_id,
                "travel_minutes": 60,
            }],
        ),
        turn_index=2,
    )
    assert warnings == []
    assert travel.npc_travel[0].status == "traveling"
    from app.domain.entities import EntityRef
    departure_event = next(
        event for event in travel.events if event.id == travel.npc_travel[0].departure_event_id
    )
    assert departure_event.actor_ref == EntityRef(kind="character", id="lyra")
    assert departure_event.target_refs == []
    assert departure_event.source_action_id is None
    assert not any(item.character_id == "lyra" for item in travel.npc_presence)
    assert travel.npc_plans[0].steps[1].status == "in_progress"

    arrived, warnings = apply_state_delta(
        world,
        travel,
        StateDelta(time_advance_minutes=60),
        turn_index=3,
    )
    assert warnings == []
    assert arrived.npc_travel[0].status == "arrived"
    lyra_presence = next(item for item in arrived.npc_presence if item.character_id == "lyra")
    assert lyra_presence.location_id == "archive"
    plan_state = arrived.npc_plans[0]
    assert plan_state.steps[1].status == "completed"
    assert plan_state.steps[1].progress == 100
    assert plan_state.current_step_id == "question-mira"
    arrival_event = next(
        event for event in arrived.events
        if event.id == arrived.npc_travel[0].arrival_event_id
    )
    assert arrival_event.event_type == "npc_arrival"
    assert arrival_event.location_id == "archive"
    assert arrival_event.actor_ref == EntityRef(kind="character", id="lyra")
    assert arrival_event.target_refs == []
    assert arrival_event.source_action_id is None

    completed, warnings = apply_state_delta(
        world,
        arrived,
        StateDelta(
            time_advance_minutes=0,
            npc_actions=[{
                "id": "ask-mira-about-map",
                "character_id": "lyra",
                "plan_id": "lyra-map-plan",
                "step_id": "question-mira",
                "action_type": "conversation",
                "status": "completed",
                "progress": 100,
                "summary": "莉雅向米拉核实星图副本的去向，米拉承认曾见过被删除的记录。",
                "source_event_id": arrival_event.id,
            }],
        ),
        turn_index=4,
    )
    assert warnings == []
    assert completed.npc_plans[0].status == "completed"
    assert completed.npc_plans[0].current_step_id == ""
    assert completed.npc_plans[0].steps[2].status == "completed"
    conversation_event = next(
        event for event in completed.events
        if event.id == completed.npc_plans[0].steps[2].last_event_id
    )
    assert set(conversation_event.known_by_character_ids) >= {"lyra", "mira"}
    from app.domain.entities import EntityRef
    assert conversation_event.actor_ref == EntityRef(kind="character", id="lyra")
    assert conversation_event.target_refs == [EntityRef(kind="character", id="mira")]
    assert conversation_event.source_action_id is None

    resumed, warnings = apply_state_delta(
        world,
        completed,
        StateDelta(time_advance_minutes=60),
        turn_index=5,
    )
    assert warnings == []
    lyra_presence = next(item for item in resumed.npc_presence if item.character_id == "lyra")
    assert lyra_presence.location_id == "harbor"
    assert lyra_presence.activity == "整理下午档案"


def test_npc_plan_action_progress_is_monotonic_and_retries_are_deterministic() -> None:
    world = make_world()
    _add_test_goals(world)
    _add_plan_schedules(world)
    initial = create_initial_world_state(world, make_opening())
    delta = StateDelta(
        time_advance_minutes=0,
        npc_plan_creations=[_make_plan()],
        npc_actions=[{
            "id": "begin-harbor-investigation",
            "character_id": "lyra",
            "plan_id": "lyra-map-plan",
            "step_id": "inspect-harbor-records",
            "action_type": "investigate",
            "status": "in_progress",
            "progress": 40,
            "summary": "莉雅已经核对了部分港口登记记录。",
            "source_event_id": "opening-scene",
        }],
    )
    initial_snapshot = initial.model_dump(mode="json")
    first, warnings = apply_state_delta(world, initial, delta, turn_index=1)
    retried, retry_warnings = apply_state_delta(world, initial, delta, turn_index=1)
    assert warnings == retry_warnings == []
    assert first.model_dump(mode="json") == retried.model_dump(mode="json")
    assert initial.model_dump(mode="json") == initial_snapshot
    assert first.npc_plans[0].steps[0].progress == 40

    regressed, warnings = apply_state_delta(
        world,
        first,
        StateDelta(
            time_advance_minutes=0,
            npc_actions=[{
                "id": "regress-harbor-investigation",
                "character_id": "lyra",
                "plan_id": "lyra-map-plan",
                "step_id": "inspect-harbor-records",
                "action_type": "investigate",
                "status": "in_progress",
                "progress": 20,
                "summary": "莉雅再次检查了部分登记记录。",
                "source_event_id": first.npc_plans[0].steps[0].last_event_id,
            }],
        ),
        turn_index=2,
    )
    assert regressed.npc_plans[0].steps[0].progress == 40
    assert any("不能倒退" in warning for warning in warnings)



def test_v13_world_state_migrates_to_v14_without_fabricating_thread_history() -> None:
    from app.services.state_transition import migrate_world_state

    world = make_world()
    state = create_initial_world_state(world, make_opening())
    legacy = state.model_dump(mode="json")
    legacy["schema_version"] = 13
    legacy.pop("story_threads", None)

    migrated, changed = migrate_world_state(world, legacy)

    assert changed is True
    assert migrated.schema_version == CURRENT_WORLD_STATE_SCHEMA_VERSION
    assert migrated.story_threads == []
    assert migrated.events == state.events
    assert migrated.npc_goals == state.npc_goals


def test_abandoned_goal_requires_owner_action_and_is_terminal() -> None:
    world = make_world()
    # Lyra must be an actual NPC, not the legacy protagonist compatibility path.
    world.protagonist_name = "米拉"
    _add_test_goals(world)
    _add_plan_schedules(world)
    initial = create_initial_world_state(world, make_opening())

    rejected, warnings = apply_state_delta(
        world,
        initial,
        StateDelta(time_advance_minutes=0, npc_goal_updates=[{
            "character_id": "lyra", "goal_id": "recover-map", "status": "abandoned",
            "progress": 20, "source_event_id": "opening-scene",
        }]),
        turn_index=1,
    )
    assert rejected.npc_goals[0].status == "active"
    assert any("本回合已接受的 NPC 行动" in warning for warning in warnings)

    plan_proposal = _make_plan()
    planned, warnings = apply_state_delta(
        world, initial,
        StateDelta(time_advance_minutes=0, npc_plan_creations=[plan_proposal]),
        turn_index=1,
    )
    assert warnings == []
    abandon_delta = StateDelta(
            time_advance_minutes=0,
            npc_actions=[{
                "id": "abandon-goal-action",
                "character_id": "lyra",
                "plan_id": "lyra-map-plan",
                "step_id": "inspect-harbor-records",
                "action_type": "investigate",
                "status": "completed",
                "progress": 100,
                "summary": "莉雅明确停止追查这条目标路线。",
                "source_event_id": "opening-scene",
            }],
            npc_goal_updates=[{
                "character_id": "lyra", "goal_id": "recover-map", "status": "abandoned",
                "progress": 20, "current_step": "明确放弃该目标。",
                "source_event_id": "abandon-goal-action",
            }],
        )
    from app.services.narrative_consistency import newly_accepted_event_ids
    from app.services.state_transition import StateTransitionService
    outcome = StateTransitionService.apply_with_outcome(
        world, planned, abandon_delta, turn_index=2,
    )
    assert outcome.status == "accepted" and not outcome.warnings
    accepted_ids = newly_accepted_event_ids(planned, outcome.state)
    abandoned, thread_warnings = StateTransitionService.apply_story_thread_reconciliation(
        world, planned, outcome.state, abandon_delta, outcome.receipts, accepted_ids, accepted_ids,
    )
    assert not thread_warnings
    goal = next(item for item in abandoned.npc_goals if item.goal_id == "recover-map")
    assert goal.status == "abandoned"
    assert goal.last_event_id.endswith("abandon-goal-action")
    root = next(item for item in abandoned.story_threads if item.lineage_kind == "goal")
    assert root.state == "resolving" and root.terminal_outcome is None
    assert next(p for p in abandoned.npc_plans if p.id == "lyra-map-plan").status == "active"

    reopened, warnings = apply_state_delta(
        world,
        abandoned,
        StateDelta(time_advance_minutes=0, npc_goal_updates=[{
            "character_id": "lyra", "goal_id": "recover-map", "status": "active",
            "progress": 30, "source_event_id": goal.last_event_id,
        }]),
        turn_index=3,
    )
    assert next(item for item in reopened.npc_goals if item.goal_id == "recover-map").status == "abandoned"
    assert any("不能重新开启" in warning for warning in warnings)
    close_delta = StateDelta(time_advance_minutes=0, events=[{
        "id": "close-abandoned-plan", "summary": "莉雅收束剩余计划。",
        "participant_character_ids": ["lyra"],
        "caused_by_event_ids": [goal.last_event_id],
    }], npc_plan_status_updates=[{
        "plan_id": "lyra-map-plan", "status": "abandoned",
        "reason": "剩余工作明确取消。", "source_event_id": "close-abandoned-plan",
    }])
    closed = StateTransitionService.apply_with_outcome(world, reopened, close_delta, turn_index=4)
    assert closed.status == "accepted" and not closed.warnings
    ids = newly_accepted_event_ids(reopened, closed.state)
    final, thread_warnings = StateTransitionService.apply_story_thread_reconciliation(
        world, reopened, closed.state, close_delta, closed.receipts, ids, ids,
    )
    assert not thread_warnings
    terminal = next(item for item in final.story_threads if item.id == root.id)
    assert terminal.state == terminal.terminal_outcome == "abandoned"
    assert next(p for p in final.npc_plans if p.id == "lyra-map-plan").status == "abandoned"
    # Even a fresh owner-known event cannot reopen the terminal goal or thread.
    retry_delta = StateDelta(time_advance_minutes=0, events=[{
        "id": "try-reopening", "summary": "新的观察",
        "participant_character_ids": ["lyra"],
    }], npc_goal_updates=[{
        "character_id": "lyra", "goal_id": "recover-map", "status": "active",
        "progress": 30, "source_event_id": "try-reopening",
    }])
    retry = StateTransitionService.apply_with_outcome(world, final, retry_delta, turn_index=5)
    assert retry.status == "accepted"
    assert any("不能重新开启" in warning for warning in retry.warnings)
    retry_ids = newly_accepted_event_ids(final, retry.state)
    preserved, thread_warnings = StateTransitionService.apply_story_thread_reconciliation(
        world, final, retry.state, retry_delta, retry.receipts, retry_ids, retry_ids,
    )
    assert not thread_warnings
    assert next(item for item in preserved.story_threads if item.id == root.id) == terminal


def test_blocked_plan_can_be_paused_abandoned_and_replaced_with_evidence() -> None:
    world = make_world()
    _add_test_goals(world)
    initial = create_initial_world_state(world, make_opening())
    original_plan = _make_plan()
    created, warnings = apply_state_delta(
        world,
        initial,
        StateDelta(npc_plan_creations=[original_plan], time_advance_minutes=0),
        turn_index=1,
    )
    assert warnings == []

    paused, warnings = apply_state_delta(
        world,
        created,
        StateDelta(
            time_advance_minutes=0,
            npc_plan_status_updates=[{
                "plan_id": "lyra-map-plan",
                "status": "paused",
                "reason": "通往档案馆的通道暂时关闭。",
                "source_event_id": "opening-scene",
            }],
        ),
        turn_index=2,
    )
    assert warnings == []
    assert paused.npc_plans[0].status == "paused"

    blocked_action, warnings = apply_state_delta(
        world,
        paused,
        StateDelta(
            time_advance_minutes=0,
            npc_actions=[{
                "id": "action-while-paused",
                "character_id": "lyra",
                "plan_id": "lyra-map-plan",
                "step_id": "inspect-harbor-records",
                "action_type": "investigate",
                "status": "completed",
                "progress": 100,
                "summary": "莉雅试图继续执行已暂停的计划。",
                "source_event_id": "opening-scene",
            }],
        ),
        turn_index=3,
    )
    assert blocked_action.npc_plans[0].steps[0].status == "pending"
    assert any("活动计划" in warning for warning in warnings)

    replacement = _make_plan("lyra-map-plan-revised")
    replacement["title"] = "改道追查失落星图"
    replanned, warnings = apply_state_delta(
        world,
        paused,
        StateDelta(
            time_advance_minutes=0,
            npc_plan_status_updates=[{
                "plan_id": "lyra-map-plan",
                "status": "abandoned",
                "reason": "原路线长期受阻，改走档案馆后门。",
                "source_event_id": "opening-scene",
            }],
            npc_plan_creations=[replacement],
        ),
        turn_index=3,
    )
    assert warnings == []
    assert len(replanned.npc_plans) == 2
    assert replanned.npc_plans[0].status == "abandoned"
    assert replanned.npc_plans[1].status == "active"
    assert replanned.npc_plans[1].id == "lyra-map-plan-revised"


def test_npc_interaction_action_requires_target_character_co_presence() -> None:
    world = make_world()
    _add_test_goals(world)
    _add_plan_schedules(world)
    initial = create_initial_world_state(world, make_opening())
    plan = _make_plan("lyra-conversation-plan")
    plan["steps"][0]["action_type"] = "conversation"
    plan["steps"][0]["target_character_id"] = "mira"
    result, warnings = apply_state_delta(
        world,
        initial,
        StateDelta(
            time_advance_minutes=0,
            npc_plan_creations=[plan],
            npc_actions=[{
                "id": "talk-to-absent-mira",
                "character_id": "lyra",
                "plan_id": "lyra-conversation-plan",
                "step_id": "inspect-harbor-records",
                "action_type": "conversation",
                "status": "completed",
                "progress": 100,
                "summary": "莉雅试图在港口联系米拉。",
                "source_event_id": "opening-scene",
            }],
        ),
        turn_index=1,
    )
    assert result.npc_plans[0].steps[0].status == "pending"
    assert any("目标人物当前不在同一地点" in warning for warning in warnings)


def test_abandoned_plan_stays_abandoned_when_in_flight_travel_arrives() -> None:
    world = make_world()
    _add_test_goals(world)
    _add_plan_schedules(world)
    initial = create_initial_world_state(world, make_opening())
    plan = {
        "id": "abandoned-travel-plan",
        "character_id": "lyra",
        "goal_id": "recover-map",
        "title": "前往档案馆",
        "steps": [
            {
                "id": "travel-to-archive",
                "title": "前往档案馆",
                "action_type": "travel",
                "location_id": "archive",
                "depends_on_step_ids": [],
            },
            {
                "id": "inspect-archive",
                "title": "检查档案馆记录",
                "action_type": "investigate",
                "location_id": "archive",
                "depends_on_step_ids": ["travel-to-archive"],
            },
        ],
        "source_event_id": "opening-scene",
    }
    departed, warnings = apply_state_delta(
        world,
        initial,
        StateDelta(
            time_advance_minutes=0,
            npc_plan_creations=[plan],
            npc_actions=[{
                "id": "start-archive-trip",
                "character_id": "lyra",
                "plan_id": "abandoned-travel-plan",
                "step_id": "travel-to-archive",
                "action_type": "travel",
                "status": "in_progress",
                "progress": 0,
                "summary": "莉雅从港口出发前往档案馆。",
                "source_event_id": "opening-scene",
                "travel_minutes": 60,
            }],
        ),
        turn_index=1,
    )
    assert warnings == []

    abandoned, warnings = apply_state_delta(
        world,
        departed,
        StateDelta(
            time_advance_minutes=0,
            npc_plan_status_updates=[{
                "plan_id": "abandoned-travel-plan",
                "status": "abandoned",
                "reason": "发现了更安全的调查路线。",
                "source_event_id": departed.npc_travel[0].departure_event_id,
            }],
        ),
        turn_index=2,
    )
    assert warnings == []
    assert abandoned.npc_plans[0].status == "abandoned"

    arrived, warnings = apply_state_delta(
        world,
        abandoned,
        StateDelta(time_advance_minutes=60),
        turn_index=3,
    )
    assert warnings == []
    assert arrived.npc_travel[0].status == "arrived"
    assert arrived.npc_plans[0].status == "abandoned"
    assert arrived.npc_plans[0].steps[0].status == "completed"


def make_faction_world() -> WorldDefinition:
    world = make_world()
    world.world_bible.factions = [
        WorldFaction(
            id="archive-guild",
            name="档案馆协会",
            goal="保护档案馆的知识与记录。",
            resources=["资金", "情报"],
        ),
        WorldFaction(
            id="harbor-union",
            name="港口商会",
            goal="维持港口贸易与航线。",
            resources=["资金", "情报", "船只"],
        ),
    ]
    world.world_bible.characters[0].faction_ids = ["archive-guild"]
    world.world_bible.characters[1].faction_ids = ["harbor-union"]
    return world


def test_faction_state_initializes_from_world_bible_and_upgrades_legacy_saves() -> None:
    from app.schemas import WorldState

    world = make_faction_world()
    initial = create_initial_world_state(world, make_opening())
    assert initial.schema_version == CURRENT_WORLD_STATE_SCHEMA_VERSION
    states = {item.faction_id: item for item in initial.faction_states}
    assert states["archive-guild"].member_character_ids == ["lyra"]
    assert states["harbor-union"].member_character_ids == ["mira"]
    assert states["archive-guild"].resource_levels == {"资金": 50, "情报": 50}

    legacy = WorldState.model_validate({
        "schema_version": 5,
        "events": [{
            "id": "opening-scene",
            "turn_index": 0,
            "summary": "旧存档中的开场事件",
            "participant_character_ids": ["lyra"],
            "known_by_character_ids": ["lyra"],
        }],
    })
    upgraded, warnings = apply_state_delta(
        world, legacy, StateDelta(time_advance_minutes=0), turn_index=1
    )
    assert upgraded.schema_version == CURRENT_WORLD_STATE_SCHEMA_VERSION
    assert {item.faction_id for item in upgraded.faction_states} == {
        "archive-guild", "harbor-union"
    }
    assert warnings == []


def test_faction_action_updates_bounded_state_relations_and_private_evidence() -> None:
    world = make_faction_world()
    initial = create_initial_world_state(world, make_opening())
    delta = StateDelta(
        time_advance_minutes=0,
        faction_actions=[{
            "id": "negotiate-harbor-access",
            "faction_id": "archive-guild",
            "target_faction_id": "harbor-union",
            "action_type": "diplomacy",
            "actor_character_ids": ["lyra"],
            "target_character_ids": ["mira"],
            "summary": "档案馆协会与港口商会达成临时资料运输协议。",
            "source_event_id": "opening-scene",
            "influence_delta": 4,
            "cohesion_delta": 1,
            "resource_deltas": {"资金": -5},
            "relation_delta": 12,
        }],
    )
    result, warnings = apply_state_delta(world, initial, delta, turn_index=1)
    retried, retry_warnings = apply_state_delta(world, initial, delta, turn_index=1)
    assert warnings == []
    archive = next(item for item in result.faction_states if item.faction_id == "archive-guild")
    assert archive.influence == 54
    assert archive.cohesion == 51
    assert archive.resource_levels["资金"] == 45
    relation = result.faction_relations[0]
    assert (relation.faction_a_id, relation.faction_b_id) == ("archive-guild", "harbor-union")
    assert relation.score == 12
    assert relation.last_event_id.startswith("turn-1-faction-action-")
    event = next(item for item in result.events if item.event_type == "faction_action")
    assert set(event.participant_character_ids) == {"lyra", "mira"}
    assert set(event.known_by_character_ids) == {"lyra", "mira"}
    assert event.caused_by_event_ids == ["opening-scene"]
    from app.domain.entities import EntityRef
    assert event.actor_ref == EntityRef(kind="faction", id="archive-guild")
    assert event.target_refs == [
        EntityRef(kind="faction", id="harbor-union"),
        EntityRef(kind="character", id="mira"),
    ]
    assert event.source_action_id == event.id
    assert any(memory.character_id == "lyra" and memory.source_event_id == event.id
               for memory in result.npc_memories)
    assert any(memory.character_id == "mira" and memory.source_event_id == event.id
               for memory in result.npc_memories)
    assert retry_warnings == warnings == []
    assert retried.model_dump() == result.model_dump()


def test_faction_action_rejects_nonmember_and_uninformed_actors() -> None:
    world = make_faction_world()
    initial = create_initial_world_state(world, make_opening())
    result, warnings = apply_state_delta(
        world,
        initial,
        StateDelta(
            time_advance_minutes=0,
            faction_actions=[
                {
                    "id": "wrong-member",
                    "faction_id": "archive-guild",
                    "action_type": "internal_reform",
                    "actor_character_ids": ["mira"],
                    "summary": "米拉试图指挥档案馆协会。",
                    "source_event_id": "opening-scene",
                },
                {
                    "id": "unknown-event",
                    "faction_id": "harbor-union",
                    "action_type": "internal_reform",
                    "actor_character_ids": ["mira"],
                    "summary": "米拉试图依据未知事件采取行动。",
                    "source_event_id": "opening-scene",
                },
            ],
        ),
        turn_index=1,
    )
    assert result.faction_states == initial.faction_states
    assert not any(event.event_type == "faction_action" for event in result.events)
    assert len(warnings) == 2
    assert any("成员" in warning for warning in warnings)
    assert any("知晓" in warning for warning in warnings)


def test_faction_action_rejects_overspending_and_only_one_action_per_faction() -> None:
    world = make_faction_world()
    initial = create_initial_world_state(world, make_opening())
    overspent, warnings = apply_state_delta(
        world,
        initial,
        StateDelta(
            time_advance_minutes=0,
            faction_actions=[{
                "id": "overspend",
                "faction_id": "archive-guild",
                "action_type": "internal_reform",
                "actor_character_ids": ["lyra"],
                "summary": "协会试图支出超过现有储备的资金。",
                "source_event_id": "opening-scene",
                "resource_deltas": {"资金": -51},
            }],
        ),
        turn_index=1,
    )
    assert not any(event.event_type == "faction_action" for event in overspent.events)
    assert any("资源名称或变化幅度无效" in warning for warning in warnings)

    result, warnings = apply_state_delta(
        world,
        initial,
        StateDelta(
            time_advance_minutes=0,
            faction_actions=[
                {
                    "id": "first-action",
                    "faction_id": "archive-guild",
                    "action_type": "internal_reform",
                    "actor_character_ids": ["lyra"],
                    "summary": "协会召开内部会议。",
                    "source_event_id": "opening-scene",
                },
                {
                    "id": "second-action",
                    "faction_id": "archive-guild",
                    "action_type": "mobilization",
                    "actor_character_ids": ["lyra"],
                    "summary": "协会又试图立即动员成员。",
                    "source_event_id": "opening-scene",
                },
            ],
        ),
        turn_index=1,
    )
    assert len([event for event in result.events if event.event_type == "faction_action"]) == 1
    assert any("每回合最多执行一个" in warning for warning in warnings)


def test_faction_action_requires_all_named_location_participants_to_be_present() -> None:
    world = make_faction_world()
    world.world_bible.characters[0].daily_schedule = [
        NPCScheduleEntry(
            id="lyra-harbor",
            start_minute=480,
            end_minute=720,
            location_id="harbor",
            activity="整理档案",
        )
    ]
    world.world_bible.characters[1].daily_schedule = [
        NPCScheduleEntry(
            id="mira-archive",
            start_minute=480,
            end_minute=720,
            location_id="archive",
            activity="查阅记录",
        )
    ]
    initial = create_initial_world_state(world, make_opening())
    result, warnings = apply_state_delta(
        world,
        initial,
        StateDelta(
            time_advance_minutes=0,
            faction_actions=[{
                "id": "impossible-negotiation",
                "faction_id": "archive-guild",
                "target_faction_id": "harbor-union",
                "action_type": "diplomacy",
                "actor_character_ids": ["lyra"],
                "target_character_ids": ["mira"],
                "location_id": "harbor",
                "summary": "双方试图在港口进行面对面谈判。",
                "source_event_id": "opening-scene",
            }],
        ),
        turn_index=1,
    )
    assert not any(event.event_type == "faction_action" for event in result.events)
    assert any("所有现场参与者必须同时位于指定地点" in warning for warning in warnings)


def test_generic_rule_action_updates_existing_world_state_and_clock() -> None:
    world = make_world()
    world.world_bible.mechanics = {
        "version": 1,
        "attributes": {
            "energy": {"label": "精力", "kind": "integer", "default": 40, "minimum": 0, "maximum": 100},
            "progress": {"label": "熟练度", "kind": "integer", "default": 0, "minimum": 0, "maximum": 100},
        },
        "actions": {
            "practice": {
                "label": "练习",
                "conditions": [{"attribute": "energy", "op": "gte", "value": 20}],
                "costs": [{"attribute": "energy", "op": "add", "value": -20}],
                "success_effects": [{"attribute": "progress", "op": "add", "value": 10}],
                "minutes": 30,
            }
        },
    }
    initial = create_initial_world_state(world, make_opening())
    assert initial.entity_attributes["character:lyra"] == {"energy": 40, "progress": 0}
    result, warnings = apply_state_delta(
        world, initial,
        StateDelta(time_advance_minutes=15, rule_actions=[{
            "action_id": "practice", "summary": "练习魔法", "importance": 3,
        }]),
        turn_index=1,
    )
    assert warnings == []
    assert result.entity_attributes["character:lyra"] == {"energy": 20, "progress": 10}
    assert result.minute_of_day == 510
    action_events = [event for event in result.events if event.event_type == "rule_action"]
    assert len(action_events) == 1
    assert "行动成功" in action_events[0].summary
    assert "lyra" in action_events[0].known_by_character_ids
    from app.domain.entities import EntityRef
    assert action_events[0].actor_ref == EntityRef(kind="character", id="lyra")
    assert action_events[0].target_refs == []
    assert action_events[0].source_action_id == action_events[0].id
    assert initial.entity_attributes["character:lyra"]["energy"] == 40
    assert result.schema_version == CURRENT_WORLD_STATE_SCHEMA_VERSION


def test_generic_rule_action_rejects_unknown_targets_and_unaffordable_actions() -> None:
    world = make_world()
    world.world_bible.mechanics = {
        "version": 1,
        "attributes": {"energy": {"label": "精力", "kind": "integer", "default": 5, "minimum": 0, "maximum": 100}},
        "actions": {"rest": {"label": "休息", "conditions": [{"attribute": "energy", "op": "gte", "value": 20}], "minutes": 30}},
    }
    initial = create_initial_world_state(world, make_opening())
    bad_target, warnings = apply_state_delta(
        world, initial,
        StateDelta(time_advance_minutes=0, rule_actions=[{
            "action_id": "rest", "target_entity_id": "character:ghost", "summary": "休息",
        }]),
        turn_index=1,
    )
    assert bad_target.entity_attributes == initial.entity_attributes
    assert not any(event.event_type == "rule_action" for event in bad_target.events)
    assert any("不存在" in warning for warning in warnings)

    blocked, warnings = apply_state_delta(
        world, initial,
        StateDelta(time_advance_minutes=0, rule_actions=[{
            "action_id": "rest", "summary": "尝试休息",
        }]),
        turn_index=1,
    )
    assert blocked.entity_attributes == initial.entity_attributes
    assert blocked.minute_of_day == initial.minute_of_day
    assert not any(event.event_type == "rule_action" for event in blocked.events)
    assert any("未执行" in warning for warning in warnings)


def test_legacy_world_state_initializes_generic_attributes_without_losing_old_state() -> None:
    from app.schemas import WorldState

    world = make_world()
    world.world_bible.mechanics = {
        "version": 1,
        "attributes": {"focus": {"label": "专注", "kind": "integer", "default": 50, "minimum": 0, "maximum": 100}},
        "actions": {},
    }
    legacy = WorldState.model_validate({"schema_version": 7, "turn_index": 4, "flags": {"clue": "known"}})
    result, warnings = apply_state_delta(world, legacy, StateDelta(time_advance_minutes=0), turn_index=5)
    assert result.turn_index == 5
    assert result.flags == {"clue": "known"}
    assert result.entity_attributes["character:lyra"] == {"focus": 50}
    assert result.schema_version == CURRENT_WORLD_STATE_SCHEMA_VERSION
    assert warnings == []


def test_duplicate_generic_action_is_rejected_before_spending_resources() -> None:
    from app.schemas import WorldEventRecord

    world = make_world()
    world.world_bible.mechanics = {
        "version": 1,
        "attributes": {"energy": {"label": "精力", "kind": "integer", "default": 40, "minimum": 0, "maximum": 100}},
        "actions": {"practice": {"label": "练习", "costs": [{"attribute": "energy", "op": "add", "value": -10}], "minutes": 20}},
    }
    initial = create_initial_world_state(world, make_opening())
    initial.events.append(WorldEventRecord(
        id="turn-1-rule-practice", turn_index=1, summary="已结算",
        event_type="rule_action", day_index=1, minute_of_day=480,
    ))
    result, warnings = apply_state_delta(
        world, initial,
        StateDelta(time_advance_minutes=0, rule_actions=[{
            "action_id": "practice", "summary": "重复练习",
        }]),
        turn_index=1,
    )
    assert result.entity_attributes["character:lyra"]["energy"] == 40
    assert result.minute_of_day == 480
    assert any("重复" in warning for warning in warnings)



def test_faction_trade_transfers_resources_atomically_between_two_factions() -> None:
    world = make_faction_world()
    initial = create_initial_world_state(world, make_opening())
    result, warnings = apply_state_delta(
        world,
        initial,
        StateDelta(
            time_advance_minutes=0,
            faction_actions=[{
                "id": "trade-funds",
                "faction_id": "archive-guild",
                "target_faction_id": "harbor-union",
                "action_type": "trade",
                "actor_character_ids": ["lyra"],
                "target_character_ids": ["mira"],
                "summary": "双方交换一单位资金。",
                "source_event_id": "opening-scene",
                "resource_deltas": {"资金": -1, "情报": 1},
                "target_resource_deltas": {"资金": 1, "情报": -1},
            }],
        ),
        turn_index=1,
    )
    assert warnings == []
    states = {item.faction_id: item for item in result.faction_states}
    assert states["archive-guild"].resource_levels["资金"] == 49
    assert states["archive-guild"].resource_levels["情报"] == 51
    assert states["harbor-union"].resource_levels["资金"] == 51
    assert states["harbor-union"].resource_levels["情报"] == 49
    assert states["harbor-union"].last_updated_turn == 1
    assert len([event for event in result.events if event.event_type == "faction_action"]) == 1


def test_faction_trade_rejects_non_conserving_or_invalid_target_transfer() -> None:
    world = make_faction_world()
    initial = create_initial_world_state(world, make_opening())
    result, warnings = apply_state_delta(
        world,
        initial,
        StateDelta(
            time_advance_minutes=0,
            faction_actions=[{
                "id": "bad-trade",
                "faction_id": "archive-guild",
                "target_faction_id": "harbor-union",
                "action_type": "trade",
                "actor_character_ids": ["lyra"],
                "summary": "无中生有的资源交易。",
                "source_event_id": "opening-scene",
                "resource_deltas": {"资金": -2, "情报": 1},
                "target_resource_deltas": {"资金": 1, "情报": -1},
            }],
        ),
        turn_index=1,
    )
    assert result.faction_states == initial.faction_states
    assert not any(event.event_type == "faction_action" for event in result.events)
    assert any("双向资源交换" in warning for warning in warnings)



def test_npc_relationship_changes_are_directional_and_evidence_bound() -> None:
    world = make_world()
    world.world_bible.characters[1].simulation_tier = "supporting"
    world.world_bible.characters.append(
        CharacterProfile(id="worker", name="雇员", simulation_tier="background")
    )
    initial = create_initial_world_state(world, make_opening())
    # The seeded historical event(s) are already accepted in this snapshot.
    initial.turn_index = 1
    initial.events.append(WorldEventRecord(
        id="mira-worker-talk",
        turn_index=1,
        summary="米拉与雇员共同核对了货物账簿。",
        participant_character_ids=["mira", "worker"],
        known_by_character_ids=["mira", "worker"],
        event_type="npc_interaction",
        importance=2,
    ))

    state, warnings = apply_state_delta(
        world,
        initial,
        StateDelta(npc_relationship_changes=[{
            "source_character_id": "mira",
            "target_character_id": "worker",
            "change": "trust_increase",
            "source_event_id": "mira-worker-talk",
        }]),
        turn_index=2,
        allow_npc_relationship_changes=True,
    )

    assert warnings == []
    assert len(state.npc_relationships) == 1
    relationship = state.npc_relationships[0]
    assert relationship.source_character_id == "mira"
    assert relationship.target_character_id == "worker"
    assert relationship.trust == 3
    assert relationship.familiarity == 0
    assert relationship.affinity == 0
    assert relationship.respect == 0
    assert relationship.tension == 0
    assert relationship.last_event_id == "mira-worker-talk"
    assert relationship.last_updated_turn == 1
    assert not any(
        item.source_character_id == "worker" and item.target_character_id == "mira"
        for item in state.npc_relationships
    )

    repeated, repeated_warnings = apply_state_delta(
        world,
        state,
        StateDelta(npc_relationship_changes=[{
            "source_character_id": "mira",
            "target_character_id": "worker",
            "change": "trust_decrease",
            "source_event_id": "mira-worker-talk",
        }]),
        turn_index=3,
        allow_npc_relationship_changes=True,
    )
    assert repeated.npc_relationships[0].trust == 3
    assert any("重复或过期" in warning for warning in repeated_warnings)


@pytest.mark.parametrize(
    ("source_time_offset", "accepted"),
    [
        (-1, True),     # Earlier evidence is valid.
        (0, True),      # Evidence at the current world time is valid.
        (1, False),     # One minute in the future is not yet evidence.
        (1440, False),  # A next-day interaction is not yet evidence.
    ],
)
@pytest.mark.parametrize("existing_trust", [None, 10])
def test_npc_relationship_changes_reject_future_world_time_evidence(
    source_time_offset: int, accepted: bool, existing_trust: int | None,
) -> None:
    world = make_world()
    world.world_bible.characters[1].simulation_tier = "supporting"
    world.world_bible.characters.append(
        CharacterProfile(id="worker", name="雇员", simulation_tier="background")
    )
    initial = create_initial_world_state(world, make_opening())
    initial.turn_index = 1
    current_absolute_minute = (
        (initial.day_index - 1) * 1440 + initial.minute_of_day
    )
    source_day_zero, source_minute = divmod(
        current_absolute_minute + source_time_offset, 1440
    )
    initial.events.append(WorldEventRecord(
        id="mira-worker-time-evidence",
        turn_index=1,  # Valid historical turn, even when the world timestamp is future.
        summary="米拉与雇员共同核对了货物账簿。",
        participant_character_ids=["mira", "worker"],
        known_by_character_ids=["mira", "worker"],
        event_type="npc_interaction",
        day_index=source_day_zero + 1,
        minute_of_day=source_minute,
    ))
    if existing_trust is not None:
        initial.npc_relationships.append(NPCRelationshipRecord(
            source_character_id="mira",
            target_character_id="worker",
            trust=existing_trust,
        ))

    before = initial.model_dump(mode="json")
    state, warnings = apply_state_delta(
        world,
        initial,
        StateDelta(
            time_advance_minutes=0,
            npc_relationship_changes=[{
                "source_character_id": "mira",
                "target_character_id": "worker",
                "change": "trust_increase",
                "source_event_id": "mira-worker-time-evidence",
            }],
        ),
        turn_index=2,
        allow_npc_relationship_changes=True,
    )

    assert initial.model_dump(mode="json") == before
    assert len(state.npc_relationships) == (1 if accepted or existing_trust is not None else 0)
    if existing_trust is None and not accepted:
        assert state.npc_relationships == []
    elif existing_trust is None:
        assert state.npc_relationships[0].trust == 3
    else:
        assert state.npc_relationships[0].trust == (
            existing_trust + (3 if accepted else 0)
        )
    if accepted:
        assert warnings == []
    else:
        assert any("尚未发生的未来互动事件" in warning for warning in warnings)


def test_npc_relationship_changes_reject_private_or_non_interaction_evidence() -> None:
    world = make_world()
    world.world_bible.characters[1].simulation_tier = "supporting"
    world.world_bible.characters.append(
        CharacterProfile(id="worker", name="雇员", simulation_tier="background")
    )
    initial = create_initial_world_state(world, make_opening())
    # The seeded historical event(s) are already accepted in this snapshot.
    initial.turn_index = 2
    initial.events.extend([
        WorldEventRecord(
            id="public-news",
            turn_index=1,
            summary="港口发生了事故。",
            participant_character_ids=["mira", "worker"],
            known_by_character_ids=["mira", "worker"],
            event_type="story_event",
        ),
        WorldEventRecord(
            id="private-talk",
            turn_index=2,
            summary="米拉单方面听说了一条消息。",
            participant_character_ids=["mira", "worker"],
            known_by_character_ids=["mira"],
            event_type="npc_interaction",
        ),
    ])
    state, warnings = apply_state_delta(
        world,
        initial,
        StateDelta(npc_relationship_changes=[
            {
                "source_character_id": "mira",
                "target_character_id": "worker",
                "change": "affinity_increase",
                "source_event_id": "public-news",
            },
            {
                "source_character_id": "mira",
                "target_character_id": "worker",
                "change": "trust_increase",
                "source_event_id": "private-talk",
            },
        ]),
        turn_index=3,
        allow_npc_relationship_changes=True,
    )
    assert state.npc_relationships == []
    assert len(warnings) == 2



def test_story_director_cannot_directly_change_npc_relationships() -> None:
    world = make_world()
    world.world_bible.characters[1].simulation_tier = "supporting"
    world.world_bible.characters.append(
        CharacterProfile(id="worker", name="雇员", simulation_tier="background")
    )
    initial = create_initial_world_state(world, make_opening())
    # The seeded historical event(s) are already accepted in this snapshot.
    initial.turn_index = 1
    initial.events.append(WorldEventRecord(
        id="mira-worker-talk",
        turn_index=1,
        summary="米拉与雇员共同核对了货物账簿。",
        participant_character_ids=["mira", "worker"],
        known_by_character_ids=["mira", "worker"],
        event_type="npc_interaction",
        importance=2,
    ))
    state, warnings = apply_state_delta(
        world,
        initial,
        StateDelta(npc_relationship_changes=[{
            "source_character_id": "mira",
            "target_character_id": "worker",
            "change": "trust_increase",
            "source_event_id": "mira-worker-talk",
        }]),
        turn_index=2,
    )
    assert state.npc_relationships == []
    assert any("只能由 JEV" in warning for warning in warnings)



def test_player_rule_facade_delegates_across_turns_and_preserves_acceptance(monkeypatch):
    from app.services.action_executor import ActionExecutor

    world = make_world()
    world.world_bible.mechanics = {
        "version": 1,
        "attributes": {
            "energy": {"label": "Energy", "kind": "integer", "default": 40, "minimum": 0, "maximum": 100},
            "progress": {"label": "Progress", "kind": "integer", "default": 0, "minimum": 0, "maximum": 100},
        },
        "actions": {
            "first": {"label": "First", "costs": [{"attribute": "energy", "op": "add", "value": -20}], "minutes": 20},
            "second": {"label": "Second", "conditions": [{"attribute": "energy", "op": "gte", "value": 20}],
                       "costs": [{"attribute": "energy", "op": "add", "value": -20}],
                       "success_percent": 0, "failure_effects": [{"attribute": "progress", "op": "add", "value": 5}],
                       "minutes": 30},
            "third": {"label": "Third", "conditions": [{"attribute": "energy", "op": "gte", "value": 1}],
                      "minutes": 60},
        },
    }
    initial = create_initial_world_state(world, make_opening())
    before = initial.model_dump(mode="json")
    calls = []
    real_execute = ActionExecutor.execute

    def capture(self, context, request, proposal, preconditions):
        original = context.state.model_dump(mode="json")
        result = real_execute(self, context, request, proposal, preconditions)
        calls.append((proposal.payload.rule_id, result.status, result.outcome, result.consumed_minutes))
        assert context.state.model_dump(mode="json") == original
        assert result.candidate_state.events == context.state.events
        assert result.candidate_state.npc_memories == context.state.npc_memories
        assert result.candidate_state.minute_of_day == context.state.minute_of_day
        return result

    monkeypatch.setattr(ActionExecutor, "execute", capture)
    # StateDelta deliberately allows at most one rule action per turn.
    state = initial
    for turn, action in enumerate(("first", "second", "third"), start=1):
        prior = state
        prior_snapshot = prior.model_dump(mode="json")
        state, warnings = apply_state_delta(
            world, prior, StateDelta(time_advance_minutes=0 if turn == 3 else 10,
                rule_actions=[{"action_id": action, "summary": action}]),
            turn_index=turn,
        )
        assert prior.model_dump(mode="json") == prior_snapshot
    assert calls == [
        ("first", "accepted", "success", 20),
        ("second", "accepted", "failure", 30),
        ("third", "blocked", None, 0),
    ]
    assert state.entity_attributes["character:lyra"] == {"energy": 0, "progress": 5}
    assert state.minute_of_day == 530
    events = [event for event in state.events if event.event_type == "rule_action"]
    assert [event.id for event in events] == ["turn-1-rule-first", "turn-2-rule-second"]
    assert "行动未达成预期" in events[1].summary
    assert any("condition_failed:energy" in warning for warning in warnings)
    assert initial.model_dump(mode="json") == before


def test_player_rule_facade_keeps_explicit_legacy_execution_turn_seed(monkeypatch):
    import hashlib
    from app.services import action_executor

    world = make_world()
    world.world_bible.mechanics = {
        "version": 1, "actions": {"practice": {"label": "Practice", "success_percent": 50}},
    }
    initial = create_initial_world_state(world, make_opening())
    initial_snapshot = initial.model_dump(mode="json")
    seen = []
    real = action_executor.execute_action

    def capture(package, current, request, *, seed):
        seen.append(seed)
        return real(package, current, request, seed=seed)

    monkeypatch.setattr(action_executor, "execute_action", capture)
    delta = StateDelta(time_advance_minutes=0, rule_actions=[
        {"action_id": "practice", "summary": "Practice"},
    ])
    first, warnings = apply_state_delta(world, initial, delta, turn_index=5)
    second, warnings2 = apply_state_delta(world, initial, delta, turn_index=5)
    expected = int.from_bytes(hashlib.sha256(f"{world.id}:5:practice".encode()).digest()[:8], "big")
    assert seen == [expected, expected]
    assert first.model_dump(mode="json") == second.model_dump(mode="json")
    assert warnings == warnings2
    assert initial.model_dump(mode="json") == initial_snapshot


def test_player_rule_facade_rejects_stale_presence_cache_for_same_location():
    from app.schemas import NPCPresenceRecord

    world = make_world()
    world.world_bible.mechanics = {
        "version": 1,
        "attributes": {"energy": {"label": "Energy", "kind": "integer", "default": 40, "minimum": 0, "maximum": 100}},
        "actions": {"talk": {"label": "Talk", "requires_target": True, "same_location": True,
                             "costs": [{"attribute": "energy", "op": "add", "value": -10}], "minutes": 20}},
    }
    initial = create_initial_world_state(world, make_opening())
    initial.npc_presence = [NPCPresenceRecord(character_id="mira", location_id="harbor", activity="cached")]
    result, warnings = apply_state_delta(world, initial, StateDelta(time_advance_minutes=0, rule_actions=[
        {"action_id": "talk", "target_entity_id": "character:mira", "summary": "Talk"},
    ]), turn_index=1)
    assert result.entity_attributes == initial.entity_attributes
    assert result.minute_of_day == initial.minute_of_day
    assert not any(event.event_type == "rule_action" for event in result.events)
    assert any("not_co_present" in warning for warning in warnings)



def test_group_facade_delegates_candidate_and_allows_valid_action_after_blocked_attempt():
    from app.services.action_executor import ActionExecutor

    world = make_faction_world()
    initial = create_initial_world_state(world, make_opening())
    before = initial.model_dump(mode="json")
    calls = []
    real_execute = ActionExecutor.execute

    def capture(self, context, request, proposal, precondition_result):
        snapshot = context.state.model_dump(mode="json")
        result = real_execute(self, context, request, proposal, precondition_result)
        calls.append((request.actor_ref.id, result.status, result.reason_code))
        assert context.state.model_dump(mode="json") == snapshot
        assert result.candidate_state.events == context.state.events
        assert result.candidate_state.npc_memories == context.state.npc_memories
        return result

    delta = StateDelta(time_advance_minutes=0, faction_actions=[
        {
            "id": "overspend-first", "faction_id": "archive-guild",
            "action_type": "internal_reform", "actor_character_ids": ["lyra"],
            "summary": "An invalid overdraw", "source_event_id": "opening-scene",
            "resource_deltas": {"资金": -51},
        },
        {
            "id": "valid-second", "faction_id": "archive-guild",
            "action_type": "internal_reform", "actor_character_ids": ["lyra"],
            "summary": "A valid reform", "source_event_id": "opening-scene",
            "resource_deltas": {"资金": -5},
        },
    ])
    original_execute = ActionExecutor.execute
    ActionExecutor.execute = capture
    try:
        state, warnings = apply_state_delta(world, initial, delta, turn_index=1)
        replayed, replay_warnings = apply_state_delta(world, initial, delta, turn_index=1)
    finally:
        ActionExecutor.execute = original_execute
    assert len(calls) == 4
    assert calls[:2] == calls[2:]
    assert calls[0][1] == "blocked"
    assert calls[1][1] == "accepted"
    assert warnings == replay_warnings
    assert state.model_dump(mode="json") == replayed.model_dump(mode="json")
    archive = next(item for item in state.faction_states if item.faction_id == "archive-guild")
    replayed_archive = next(item for item in replayed.faction_states if item.faction_id == "archive-guild")
    assert archive.resource_levels["资金"] == replayed_archive.resource_levels["资金"] == 45
    assert len([event for event in state.events if event.event_type == "faction_action"]) == 1
    assert len([event for event in replayed.events if event.event_type == "faction_action"]) == 1
    assert any("资源名称或变化幅度无效" in warning for warning in warnings)
    assert initial.model_dump(mode="json") == before



def test_group_facade_accepts_relation_only_action_when_target_state_is_outside_bounded_projection():
    world = make_faction_world()
    actor_faction, target_faction = world.world_bible.factions
    world.world_bible.factions = [actor_faction]
    initial = create_initial_world_state(world, make_opening())
    filler = [
        WorldFaction(id=f"filler-{index}", name=f"Filler {index}", goal="Bounded", resources=["资金"])
        for index in range(49)
    ]
    world.world_bible.factions.extend([*filler, target_faction])
    state, warnings = apply_state_delta(
        world, initial,
        StateDelta(time_advance_minutes=0, faction_actions=[{
            "id": "relation-only", "faction_id": "archive-guild",
            "target_faction_id": "harbor-union", "action_type": "diplomacy",
            "actor_character_ids": ["lyra"], "target_character_ids": ["mira"],
            "summary": "Agree on a diplomatic channel", "source_event_id": "opening-scene",
            "relation_delta": 5,
        }]), turn_index=1,
    )
    assert warnings == []
    assert not any(item.faction_id == "harbor-union" for item in state.faction_states)
    relation = next(item for item in state.faction_relations
                    if {item.faction_a_id, item.faction_b_id} == {"archive-guild", "harbor-union"})
    assert relation.score == 5
    assert relation.last_updated_turn == 1
    assert any(event.event_type == "faction_action" for event in state.events)


def test_group_facade_preserves_last_indexed_relation_record_when_duplicates_exist():
    from app.schemas import FactionRelationRecord

    world = make_faction_world()
    initial = create_initial_world_state(world, make_opening())
    initial.faction_relations = [
        FactionRelationRecord(faction_a_id="archive-guild", faction_b_id="harbor-union",
                              score=10, label="first"),
        FactionRelationRecord(faction_a_id="archive-guild", faction_b_id="harbor-union",
                              score=30, label="last"),
    ]
    state, warnings = apply_state_delta(
        world, initial,
        StateDelta(time_advance_minutes=0, faction_actions=[{
            "id": "relation-update", "faction_id": "archive-guild",
            "target_faction_id": "harbor-union", "action_type": "diplomacy",
            "actor_character_ids": ["lyra"], "target_character_ids": ["mira"],
            "summary": "Update the existing relation", "source_event_id": "opening-scene",
            "relation_delta": 5,
        }]), turn_index=1,
    )
    assert warnings == []
    assert [item.score for item in state.faction_relations] == [10, 35]
    assert state.faction_relations[1].last_updated_turn == 1


def test_player_rule_facade_matches_legacy_rule_engine_across_genres_and_seeded_outcomes():
    import hashlib
    from app.services.rule_engine import (
        EntityState as LegacyEntityState,
        MechanicsState,
        RuleActionRequest,
        RulePackage,
        execute_action,
    )

    genres = ("奇幻", "科幻", "现代", "校园恋爱", "生存")
    for genre in genres:
        for success_percent in (0, 50, 100):
            world = make_world()
            world.setting = genre
            world.world_bible.mechanics = {
                "version": 1,
                "attributes": {
                    "energy": {"label": "精力", "kind": "integer", "default": 40, "minimum": 0, "maximum": 100},
                    "progress": {"label": "熟练度", "kind": "integer", "default": 0, "minimum": 0, "maximum": 100},
                },
                "actions": {
                    "practice": {
                        "label": "练习",
                        "conditions": [{"attribute": "energy", "op": "gte", "value": 20}],
                        "costs": [{"attribute": "energy", "op": "add", "value": -10}],
                        "success_effects": [{"attribute": "progress", "op": "add", "value": 5}],
                        "failure_effects": [{"attribute": "progress", "op": "add", "value": 2}],
                        "success_percent": success_percent,
                        "minutes": 15,
                    }
                },
            }
            initial = create_initial_world_state(world, make_opening())
            initial_snapshot = initial.model_dump(mode="json")
            rule_package = RulePackage.model_validate(world.world_bible.mechanics)
            legacy_state = MechanicsState.model_validate({
                "entities": {
                    "character:lyra": {
                        "location_id": "harbor",
                        "attributes": initial.entity_attributes["character:lyra"],
                    }
                }
            })
            legacy_request = RuleActionRequest(rule_id="practice", actor_id="character:lyra")
            seed = int.from_bytes(
                hashlib.sha256(f"{world.id}:5:practice".encode()).digest()[:8],
                "big",
            )
            expected = execute_action(rule_package, legacy_state, legacy_request, seed=seed)
            delta = StateDelta(
                time_advance_minutes=0,
                rule_actions=[{"action_id": "practice", "summary": "练习"}],
            )

            actual, warnings = apply_state_delta(world, initial, delta, turn_index=5)
            replayed, replay_warnings = apply_state_delta(world, initial, delta, turn_index=5)

            assert warnings == replay_warnings == []
            assert actual.model_dump(mode="json") == replayed.model_dump(mode="json")
            assert initial.model_dump(mode="json") == initial_snapshot
            assert actual.entity_attributes["character:lyra"] == expected.state.entities["character:lyra"].attributes
            assert actual.minute_of_day == initial.minute_of_day + expected.minutes
            rule_events = [event for event in actual.events if event.event_type == "rule_action"]
            assert len(rule_events) == 1
            assert ("行动成功" in rule_events[0].summary) == (expected.status == "success")


@pytest.mark.parametrize(
    "source_turn,application_turn,accepted",
    [
        (1, 2, True),   # history already accepted by the input snapshot
        (2, 2, False),  # externally pre-existing event at application turn
        (3, 2, False),  # externally pre-existing later event
        (2, 3, False),  # future relative to input, even before application turn
        (None, 2, True),  # event accepted earlier in this invocation
    ],
)
def test_legacy_event_evidence_uses_authoritative_turn_boundary(
    source_turn, application_turn, accepted,
):
    world = make_world()
    _add_test_goals(world)
    world.world_bible.characters[1].simulation_tier = "supporting"
    world.world_bible.characters.append(
        CharacterProfile(id="worker", name="雇员", simulation_tier="background")
    )
    for character in world.world_bible.characters[1:]:
        character.daily_schedule = [
            NPCScheduleEntry(
                id=f"{character.id}-morning", start_minute=480, end_minute=720,
                location_id="harbor", activity="整理档案",
            )
        ]
    initial, setup_warnings = apply_state_delta(
        world, create_initial_world_state(world, make_opening()),
        StateDelta(time_advance_minutes=0, npc_plan_creations=[_make_plan()]),
        turn_index=1,
    )
    assert setup_warnings == []
    assert initial.turn_index == 1
    interactions = []
    if source_turn is None:
        evidence_id = f"turn-{application_turn}-npc-interaction-source"
        interactions = [{
            "id": "source", "actor_character_id": "mira",
            "target_character_id": "worker", "location_id": "harbor",
            "summary": "共同核对记录。",
        }]
    else:
        evidence_id = "external-evidence"
        initial.events.append(WorldEventRecord(
            id=evidence_id, turn_index=source_turn, summary="共同核对记录。",
            participant_character_ids=["mira", "worker"],
            known_by_character_ids=["mira", "worker", "lyra"],
            event_type="npc_interaction", importance=2,
        ))

    new_plan = _make_plan("mira-evidence-plan")
    new_plan.update(
        character_id="mira", goal_id="audit-records", source_event_id=evidence_id,
    )
    new_plan["steps"][2]["target_character_id"] = "lyra"
    delta = StateDelta(
        time_advance_minutes=0,
        npc_interactions=interactions,
        events=[{
            "id": "follow-up", "summary": "后续记录。",
            "participant_character_ids": ["lyra"],
            "known_by_character_ids": ["lyra"],
            "caused_by_event_ids": [evidence_id],
        }],
        npc_plan_status_updates=[{
            "plan_id": "lyra-map-plan", "status": "paused",
            "reason": "重新核对证据", "source_event_id": evidence_id,
        }],
        npc_plan_creations=[new_plan],
        npc_memories=[{
            "character_id": "lyra", "content": "我记得这条证据。",
            "source_event_id": evidence_id,
        }],
        npc_goal_updates=[{
            "character_id": "mira", "goal_id": "audit-records",
            "status": "active", "progress": 25, "source_event_id": evidence_id,
        }],
        task_updates=[{
            "id": "evidence-task", "title": "核对证据",
            "owner_character_ids": ["lyra", "mira"],
            "status": "open", "progress": 0, "source_event_id": evidence_id,
        }],
        npc_relationship_changes=[{
            "source_character_id": "mira", "target_character_id": "worker",
            "change": "trust_increase", "source_event_id": evidence_id,
        }],
    )
    original = initial.model_dump(mode="json")
    result, warnings = apply_state_delta(
        world, initial, delta, turn_index=application_turn,
        allow_npc_relationship_changes=True,
    )
    replay, replay_warnings = apply_state_delta(
        world, initial, delta, turn_index=application_turn,
        allow_npc_relationship_changes=True,
    )
    assert initial.model_dump(mode="json") == original
    assert result.model_dump(mode="json") == replay.model_dump(mode="json")
    assert warnings == replay_warnings
    assert result.minute_of_day == initial.minute_of_day
    follow_up = next(event for event in result.events if event.id == f"turn-{application_turn}-follow-up")
    assert follow_up.caused_by_event_ids == ([evidence_id] if accepted else [])
    old_plan = next(plan for plan in result.npc_plans if plan.id == "lyra-map-plan")
    assert old_plan.status == ("paused" if accepted else "active")
    assert any(plan.id == "mira-evidence-plan" for plan in result.npc_plans) == accepted
    assert any(
        memory.content == "我记得这条证据。" and memory.source_event_id == evidence_id
        for memory in result.npc_memories
    ) == accepted
    goal = next(goal for goal in result.npc_goals if goal.character_id == "mira")
    assert goal.progress == (25 if accepted else 0)
    assert any(task.id == "evidence-task" for task in result.tasks) == accepted
    assert any(
        relation.source_character_id == "mira" and relation.target_character_id == "worker"
        and relation.last_event_id == evidence_id and relation.trust == 3
        for relation in result.npc_relationships
    ) == accepted
    if accepted:
        assert warnings == []
    else:
        assert any("未来" in warning for warning in warnings)
        assert result.npc_plans == initial.npc_plans
        assert result.npc_memories == initial.npc_memories
        assert result.npc_goals == initial.npc_goals
        assert result.tasks == initial.tasks
        assert result.npc_relationships == initial.npc_relationships


@pytest.mark.parametrize(
    ("source_time_offset", "accepted"),
    [
        (-1, True),     # Earlier evidence is valid.
        (0, True),      # Evidence at the current world time is valid.
        (1, False),     # One minute in the future is not yet evidence.
        (1440, False),  # The same time on the next day is not yet evidence.
    ],
)
def test_npc_memories_reject_future_world_time_evidence(
    source_time_offset: int, accepted: bool,
) -> None:
    world = make_world()
    initial = create_initial_world_state(world, make_opening())
    initial.turn_index = 1
    current_absolute_minute = (
        (initial.day_index - 1) * 1440 + initial.minute_of_day
    )
    source_day_zero, source_minute = divmod(
        current_absolute_minute + source_time_offset, 1440
    )
    evidence_id = "npc-memory-world-time-evidence"
    initial.events.append(WorldEventRecord(
        id=evidence_id,
        turn_index=1,  # Valid historical turn even when its world timestamp is future.
        summary="莉雅核对了档案记录。",
        participant_character_ids=["lyra"],
        known_by_character_ids=["lyra"],
        event_type="story_event",
        day_index=source_day_zero + 1,
        minute_of_day=source_minute,
    ))

    before = initial.model_dump(mode="json")
    result, warnings = apply_state_delta(
        world,
        initial,
        StateDelta(
            time_advance_minutes=0,
            npc_memories=[{
                "character_id": "lyra",
                "content": "我记得这条档案记录。",
                "source_event_id": evidence_id,
            }],
        ),
        turn_index=2,
    )

    memories = [
        memory for memory in result.npc_memories
        if memory.character_id == "lyra"
        and memory.source_event_id == evidence_id
        and memory.content == "我记得这条档案记录。"
    ]
    assert initial.model_dump(mode="json") == before
    assert len(memories) == (1 if accepted else 0)
    if accepted:
        assert warnings == []
        assert memories[0].turn_index == 2
    else:
        assert result.npc_memories == initial.npc_memories
        assert any("尚未发生的未来事件" in warning for warning in warnings)


@pytest.mark.parametrize(
    ("source_time_offset", "accepted"),
    [
        (-1, True),     # Earlier evidence is valid.
        (0, True),      # Evidence at the current world time is valid.
        (1, False),     # One minute in the future is not yet evidence.
        (1440, False),  # The same time on the next day is not yet evidence.
    ],
)
def test_npc_goal_updates_reject_future_world_time_evidence(
    source_time_offset: int, accepted: bool,
) -> None:
    world = make_world()
    _add_test_goals(world)
    initial = create_initial_world_state(world, make_opening())
    initial.turn_index = 1
    current_absolute_minute = (
        (initial.day_index - 1) * 1440 + initial.minute_of_day
    )
    source_day_zero, source_minute = divmod(
        current_absolute_minute + source_time_offset, 1440
    )
    evidence_id = "npc-goal-world-time-evidence"
    initial.events.append(WorldEventRecord(
        id=evidence_id,
        turn_index=1,  # Valid historical turn even when its world timestamp is future.
        summary="莉雅核对了档案记录。",
        participant_character_ids=["lyra"],
        known_by_character_ids=["lyra"],
        event_type="story_event",
        day_index=source_day_zero + 1,
        minute_of_day=source_minute,
    ))

    before = initial.model_dump(mode="json")
    result, warnings = apply_state_delta(
        world,
        initial,
        StateDelta(
            time_advance_minutes=0,
            npc_goal_updates=[{
                "character_id": "lyra",
                "goal_id": "recover-map",
                "status": "active",
                "progress": 25,
                "current_step": "核对档案时间",
                "source_event_id": evidence_id,
            }],
        ),
        turn_index=2,
    )

    goal = next(
        item for item in result.npc_goals
        if item.character_id == "lyra" and item.goal_id == "recover-map"
    )
    assert initial.model_dump(mode="json") == before
    if accepted:
        assert warnings == []
        assert goal.progress == 25
        assert goal.current_step == "核对档案时间"
        assert goal.last_event_id == evidence_id
        assert goal.last_updated_turn == 2
    else:
        assert result.npc_goals == initial.npc_goals
        assert any("尚未发生的未来事件" in warning for warning in warnings)


@pytest.mark.parametrize("existing_task", [False, True])
@pytest.mark.parametrize(
    ("source_time_offset", "accepted"),
    [
        (-1, True),     # Earlier evidence is valid.
        (0, True),      # Evidence at the current world time is valid.
        (1, False),     # One minute in the future is not yet evidence.
        (1440, False),  # The same time on the next day is not yet evidence.
    ],
)
def test_task_updates_reject_future_world_time_evidence(
    existing_task: bool, source_time_offset: int, accepted: bool,
) -> None:
    world = make_world()
    initial = create_initial_world_state(world, make_opening())
    initial.turn_index = 1
    state = initial
    task_id = "existing-evidence-task" if existing_task else "new-evidence-task"
    if existing_task:
        state, setup_warnings = apply_state_delta(
            world,
            state,
            StateDelta(time_advance_minutes=0, task_updates=[{
                "id": task_id,
                "title": "核对档案时间",
                "owner_character_ids": ["lyra"],
                "status": "open",
                "progress": 0,
                "source_event_id": "opening-scene",
            }]),
            turn_index=1,
        )
        assert setup_warnings == []
    # The source event below is pre-existing input evidence from a valid turn.
    state.turn_index = 1
    current_absolute_minute = (
        (state.day_index - 1) * 1440 + state.minute_of_day
    )
    source_day_zero, source_minute = divmod(
        current_absolute_minute + source_time_offset, 1440
    )
    evidence_id = "npc-task-world-time-evidence"
    state.events.append(WorldEventRecord(
        id=evidence_id,
        turn_index=1,
        summary="莉雅核对了档案记录。",
        participant_character_ids=["lyra"],
        known_by_character_ids=["lyra"],
        event_type="story_event",
        day_index=source_day_zero + 1,
        minute_of_day=source_minute,
    ))

    before = state.model_dump(mode="json")
    result, warnings = apply_state_delta(
        world,
        state,
        StateDelta(time_advance_minutes=0, task_updates=[{
            "id": task_id,
            "title": "核对档案时间",
            "owner_character_ids": ["lyra"],
            "status": "in_progress" if existing_task else "open",
            "progress": 25 if existing_task else 0,
            "source_event_id": evidence_id,
        }]),
        turn_index=2,
    )

    task = next((item for item in result.tasks if item.id == task_id), None)
    assert state.model_dump(mode="json") == before
    if accepted:
        assert warnings == []
        assert task is not None
        assert task.status == ("in_progress" if existing_task else "open")
        assert task.progress == (25 if existing_task else 0)
        assert evidence_id in task.related_event_ids
        assert task.created_turn == (1 if existing_task else 2)
        assert task.updated_turn == 2
    else:
        if existing_task:
            assert task is not None
        else:
            assert task is None
        assert result.tasks == state.tasks
        assert any("尚未发生的未来事件" in warning for warning in warnings)


@pytest.mark.parametrize(
    ("source_time_offset", "accepted"),
    [
        (-1, True),     # Earlier evidence is valid.
        (0, True),      # Evidence at the current world time is valid.
        (1, False),     # One minute in the future is not yet evidence.
        (1440, False),  # The same time on the next day is not yet evidence.
    ],
)
def test_npc_plan_status_updates_reject_future_world_time_evidence(
    source_time_offset: int, accepted: bool,
) -> None:
    world = make_world()
    _add_test_goals(world)
    initial = create_initial_world_state(world, make_opening())
    initial.turn_index = 1
    created, setup_warnings = apply_state_delta(
        world,
        initial,
        StateDelta(
            time_advance_minutes=0,
            npc_plan_creations=[_make_plan()],
        ),
        turn_index=1,
    )
    assert setup_warnings == []
    created.turn_index = 1
    current_absolute_minute = (
        (created.day_index - 1) * 1440 + created.minute_of_day
    )
    source_day_zero, source_minute = divmod(
        current_absolute_minute + source_time_offset, 1440
    )
    evidence_id = "npc-plan-status-world-time-evidence"
    created.events.append(WorldEventRecord(
        id=evidence_id,
        turn_index=1,  # Valid historical turn even when the world timestamp is future.
        summary="莉雅发现通道暂时关闭。",
        participant_character_ids=["lyra"],
        known_by_character_ids=["lyra"],
        event_type="story_event",
        day_index=source_day_zero + 1,
        minute_of_day=source_minute,
    ))

    before = created.model_dump(mode="json")
    result, warnings = apply_state_delta(
        world,
        created,
        StateDelta(
            time_advance_minutes=0,
            npc_plan_status_updates=[{
                "plan_id": "lyra-map-plan",
                "status": "paused",
                "reason": "通道暂时关闭。",
                "source_event_id": evidence_id,
            }],
        ),
        turn_index=2,
    )

    plan = next(item for item in result.npc_plans if item.id == "lyra-map-plan")
    assert created.model_dump(mode="json") == before
    if accepted:
        assert warnings == []
        assert plan.status == "paused"
        assert plan.status_reason == "通道暂时关闭。"
        assert plan.last_event_id == evidence_id
        assert plan.updated_turn == 2
    else:
        assert result.npc_plans == created.npc_plans
        assert any("尚未发生的未来事件" in warning for warning in warnings)


@pytest.mark.parametrize(
    ("source_time_offset", "accepted"),
    [
        (-1, True),
        (0, True),
        (1, False),
        (1440, False),
    ],
)
def test_npc_plan_creations_reject_future_world_time_evidence(
    source_time_offset: int, accepted: bool,
) -> None:
    world = make_world()
    _add_test_goals(world)
    initial = create_initial_world_state(world, make_opening())
    initial.turn_index = 1
    assert initial.npc_plans == []
    current_absolute_minute = (
        (initial.day_index - 1) * 1440 + initial.minute_of_day
    )
    source_day_zero, source_minute = divmod(
        current_absolute_minute + source_time_offset, 1440
    )
    evidence_id = "npc-plan-creation-world-time-evidence"
    initial.events.append(WorldEventRecord(
        id=evidence_id,
        turn_index=1,
        summary="莉雅发现星图线索。",
        participant_character_ids=["lyra"],
        known_by_character_ids=["lyra"],
        event_type="story_event",
        day_index=source_day_zero + 1,
        minute_of_day=source_minute,
    ))
    proposal = _make_plan()
    proposal["source_event_id"] = evidence_id
    before = initial.model_dump(mode="json")

    result, warnings = apply_state_delta(
        world,
        initial,
        StateDelta(
            time_advance_minutes=0,
            npc_plan_creations=[proposal],
        ),
        turn_index=2,
    )

    assert initial.model_dump(mode="json") == before
    if accepted:
        assert warnings == []
        assert len(result.npc_plans) == 1
        plan = result.npc_plans[0]
        assert plan.id == proposal["id"]
        assert plan.character_id == "lyra"
        assert plan.goal_id == "recover-map"
        assert plan.status == "active"
        assert plan.last_event_id == evidence_id
        assert plan.created_turn == plan.updated_turn == 2
        assert plan.current_step_id == proposal["steps"][0]["id"]
        assert all(step.status == "pending" for step in plan.steps)
    else:
        assert result.npc_plans == initial.npc_plans
        assert any("NPC 计划创建不能引用尚未发生的未来事件" in warning for warning in warnings)


def test_state_transition_service_facade_delegates_once(monkeypatch):
    from app.services.state_transition import StateTransitionService

    world = make_world()
    initial = create_initial_world_state(world, make_opening())
    delta = StateDelta(time_advance_minutes=0)
    actual = StateTransitionService.apply_legacy_delta
    calls = []

    def capture(world_arg, current_state, delta_arg, turn_index, allow_npc_relationship_changes=False):
        calls.append((world_arg, current_state, delta_arg, turn_index, allow_npc_relationship_changes))
        return actual(world_arg, current_state, delta_arg, turn_index, allow_npc_relationship_changes)

    monkeypatch.setattr(StateTransitionService, "apply_legacy_delta", staticmethod(capture))
    result, warnings = apply_state_delta(
        world, initial, delta, turn_index=1, allow_npc_relationship_changes=True,
    )
    assert len(calls) == 1
    assert calls[0][0] is world
    assert calls[0][1] is initial
    assert calls[0][2] is delta
    assert calls[0][3:] == (1, True)
    assert result.turn_index == 1
    assert result is not initial
    assert warnings == []


@pytest.mark.parametrize("with_external_future", [False, True])
def test_state_transition_service_keeps_candidate_effects_and_causal_acceptance_single(
    with_external_future,
):
    from app.services.state_transition import StateTransitionService

    world = make_world()
    world.world_bible.mechanics = {
        "version": 1,
        "attributes": {
            "energy": {
                "label": "Energy", "kind": "integer",
                "default": 40, "minimum": 0, "maximum": 100,
            },
        },
        "actions": {
            "practice": {
                "label": "Practice",
                "costs": [{"attribute": "energy", "op": "add", "value": -10}],
                "minutes": 20,
            },
        },
    }
    initial = create_initial_world_state(world, make_opening())
    if with_external_future:
        initial.events.append(WorldEventRecord(
            id="external-future", turn_index=1, summary="Unaccepted future evidence",
            participant_character_ids=["lyra"], known_by_character_ids=["lyra"],
        ))
    delta = StateDelta(
        time_advance_minutes=0,
        rule_actions=[{"action_id": "practice", "summary": "Practice"}],
        events=[
            {
                "id": "source", "summary": "A new accepted observation",
                "participant_character_ids": ["lyra"],
                "known_by_character_ids": ["lyra"],
                "caused_by_event_ids": [
                    "external-future" if with_external_future else "opening-scene"
                ],
            },
            {
                "id": "follow-up", "summary": "An observation based on the source",
                "participant_character_ids": ["lyra"],
                "known_by_character_ids": ["lyra"],
                "caused_by_event_ids": ["source"],
            },
        ],
        npc_memories=[{
            "character_id": "lyra", "content": "Remember the accepted source",
            "source_event_id": "source",
        }],
    )
    before = initial.model_dump(mode="json")
    before_delta = delta.model_dump(mode="json")
    before_world = world.model_dump(mode="json")
    result, warnings = StateTransitionService.apply_legacy_delta(world, initial, delta, 1)
    replay, replay_warnings = apply_state_delta(world, initial, delta, 1)
    assert result.model_dump(mode="json") == replay.model_dump(mode="json")
    assert warnings == replay_warnings
    assert initial.model_dump(mode="json") == before
    assert delta.model_dump(mode="json") == before_delta
    assert world.model_dump(mode="json") == before_world
    assert result.entity_attributes["character:lyra"]["energy"] == 30
    assert result.minute_of_day == initial.minute_of_day + 20
    assert len([event for event in result.events if event.id == "turn-1-rule-practice"]) == 1
    events = {event.id: event for event in result.events}
    assert events["turn-1-source"].caused_by_event_ids == (
        [] if with_external_future else ["opening-scene"]
    )
    assert events["turn-1-follow-up"].caused_by_event_ids == ["turn-1-source"]
    assert len([
        memory for memory in result.npc_memories
        if memory.source_event_id == "turn-1-source"
        and memory.content == "Remember the accepted source"
    ]) == 1
    assert any("未来" in warning for warning in warnings) == with_external_future
    # Returned mutable records are detached from the authoritative input.
    result.entity_attributes["character:lyra"]["energy"] = 0
    result.events[0].summary = "changed only in result"
    assert initial.model_dump(mode="json") == before


@pytest.mark.parametrize(
    "source_day,source_minute,accepted",
    [
        (1, 510, True),   # Equal event time remains compatible.
        (1, 511, False),  # Same-day future evidence is rejected.
        (2, 0, False),    # Next-day evidence is rejected across midnight.
    ],
)
def test_generic_event_causes_cannot_point_forward_in_world_time(
    source_day: int, source_minute: int, accepted: bool,
) -> None:
    world = make_world()
    initial = create_initial_world_state(world, make_opening())
    initial.turn_index = 1
    initial.events.append(WorldEventRecord(
        id="clock-evidence",
        turn_index=1,  # Valid historical turn, but its world time may be future.
        summary="一条时间戳不一致的历史证据。",
        participant_character_ids=["lyra"],
        known_by_character_ids=["lyra"],
        event_type="story_event",
        day_index=source_day,
        minute_of_day=source_minute,
    ))

    before = initial.model_dump(mode="json")
    result, warnings = apply_state_delta(
        world,
        initial,
        StateDelta(
            time_advance_minutes=30,
            events=[{
                "id": "time-ordered-follow-up",
                "summary": "莉雅依据已有证据作出后续判断。",
                "participant_character_ids": ["lyra"],
                "known_by_character_ids": ["lyra"],
                "caused_by_event_ids": ["clock-evidence"],
            }],
        ),
        turn_index=2,
    )

    follow_up = next(
        event for event in result.events
        if event.id == "turn-2-time-ordered-follow-up"
    )
    assert follow_up.day_index == 1
    assert follow_up.minute_of_day == 510
    assert follow_up.caused_by_event_ids == (
        ["clock-evidence"] if accepted else []
    )
    assert any("发生时间晚于当前事件" in warning for warning in warnings) == (
        not accepted
    )
    assert initial.model_dump(mode="json") == before


def test_non_protagonist_npc_interaction_binds_only_accepted_request_roles() -> None:
    from app.domain.entities import EntityRef
    from app.schemas import NPCScheduleEntry, WorldEventRecord

    world = make_world()
    world.world_bible.characters.append(CharacterProfile(id="noah", name="诺亚"))
    for character in world.world_bible.characters:
        character.daily_schedule = [
            NPCScheduleEntry(
                id=f"{character.id}-harbor",
                start_minute=480,
                end_minute=720,
                location_id="harbor",
                activity="在港口整理资料",
            )
        ]
    initial = create_initial_world_state(world, make_opening())
    initial.events.append(WorldEventRecord(
        id="shared-clue",
        turn_index=0,
        summary="米拉和诺亚共同核实了一条线索。",
        location_id="harbor",
        participant_character_ids=["mira", "noah"],
        known_by_character_ids=["mira", "noah"],
        event_type="story_event",
        world_time=initial.world_time,
        day_index=initial.day_index,
        minute_of_day=initial.minute_of_day,
    ))

    result, warnings = apply_state_delta(
        world,
        initial,
        StateDelta(time_advance_minutes=0, npc_interactions=[{
            "id": "mira-speaks-to-lyra",
            "actor_character_id": "mira",
            "target_character_id": "noah",
            "location_id": "harbor",
            "interaction_type": "conversation",
            "summary": "米拉向诺亚说明共同发现的线索。",
            "caused_by_event_ids": ["shared-clue"],
        }]),
        turn_index=1,
    )

    event = next(item for item in result.events if item.event_type == "npc_interaction")
    assert warnings == []
    assert event.actor_ref == EntityRef(kind="character", id="mira")
    assert event.target_refs == [EntityRef(kind="character", id="noah")]
    assert event.source_action_id == event.id
    assert event.participant_refs == [
        EntityRef(kind="character", id="mira"),
        EntityRef(kind="character", id="noah"),
    ]


def test_npc_plan_travel_binds_action_and_derived_arrival_lineage() -> None:
    from app.domain.entities import EntityRef
    from app.schemas import NPCScheduleEntry, WorldEventRecord

    world = make_world()
    _add_test_goals(world)
    world.world_bible.characters[0].daily_schedule = [
        NPCScheduleEntry(
            id="lyra-archive", start_minute=480, end_minute=720,
            location_id="archive", activity="查阅档案",
        )
    ]
    world.world_bible.characters[1].daily_schedule = [
        NPCScheduleEntry(
            id="mira-harbor", start_minute=480, end_minute=540,
            location_id="harbor", activity="整理港口记录",
        ),
        NPCScheduleEntry(
            id="mira-archive", start_minute=540, end_minute=720,
            location_id="archive", activity="查阅档案",
        ),
    ]
    initial = create_initial_world_state(world, make_opening())
    # Keep the player character at the destination so the NPC's second plan
    # step can validate a co-located target after the journey completes.
    initial.current_location_id = "archive"
    initial.events.append(WorldEventRecord(
        id="mira-travel-clue",
        turn_index=0,
        summary="莉雅和米拉共同获知需要前往档案馆核实的线索。",
        location_id="harbor",
        participant_character_ids=["lyra", "mira"],
        known_by_character_ids=["lyra", "mira"],
        event_type="story_event",
        world_time=initial.world_time,
        day_index=initial.day_index,
        minute_of_day=initial.minute_of_day,
    ))
    plan = {
        "id": "mira-audit-plan",
        "character_id": "mira",
        "goal_id": "audit-records",
        "title": "前往档案馆核实记录",
        "rationale": "根据已知线索前往档案馆。",
        "steps": [
            {
                "id": "travel-to-archive",
                "title": "前往档案馆",
                "action_type": "travel",
                "location_id": "archive",
                "depends_on_step_ids": [],
            },
            {
                "id": "inspect-archive",
                "title": "核实档案",
                "action_type": "investigate",
                "location_id": "archive",
                "target_character_id": "lyra",
                "depends_on_step_ids": ["travel-to-archive"],
            },
        ],
        "source_event_id": "mira-travel-clue",
    }
    departed, warnings = apply_state_delta(
        world,
        initial,
        StateDelta(
            time_advance_minutes=0,
            npc_plan_creations=[plan],
            npc_actions=[{
                "id": "mira-starts-journey",
                "character_id": "mira",
                "plan_id": "mira-audit-plan",
                "step_id": "travel-to-archive",
                "action_type": "travel",
                "status": "in_progress",
                "progress": 0,
                "summary": "米拉从港口出发前往档案馆。",
                "source_event_id": "mira-travel-clue",
                "travel_minutes": 60,
            }],
        ),
        turn_index=1,
    )
    assert warnings == []
    departure_event = next(
        event for event in departed.events
        if event.id == departed.npc_travel[0].departure_event_id
    )
    assert departure_event.actor_ref == EntityRef(kind="character", id="mira")
    assert departure_event.target_refs == []
    assert departure_event.source_action_id == departure_event.id

    arrived, warnings = apply_state_delta(
        world, departed, StateDelta(time_advance_minutes=60), turn_index=2
    )
    assert warnings == []
    arrival_event = next(
        event for event in arrived.events
        if event.id == arrived.npc_travel[0].arrival_event_id
    )
    assert arrival_event.event_type == "npc_arrival"
    assert arrival_event.actor_ref == EntityRef(kind="character", id="mira")
    assert arrival_event.target_refs == []
    assert arrival_event.source_action_id == departure_event.source_action_id
    assert arrival_event.caused_by_event_ids == [departure_event.id]

    completed, warnings = apply_state_delta(
        world,
        arrived,
        StateDelta(time_advance_minutes=0, npc_actions=[{
            "id": "mira-inspects-archive",
            "character_id": "mira",
            "plan_id": "mira-audit-plan",
            "step_id": "inspect-archive",
            "action_type": "investigate",
            "status": "completed",
            "progress": 100,
            "summary": "米拉向莉雅核实档案记录。",
            "source_event_id": "mira-travel-clue",
        }]),
        turn_index=3,
    )
    assert warnings == []
    npc_action_event = next(
        event for event in completed.events
        if event.event_type == "npc_action" and event.id.endswith("mira-inspects-archive")
    )
    assert warnings == []
    assert npc_action_event.actor_ref == EntityRef(kind="character", id="mira")
    assert npc_action_event.target_refs == [EntityRef(kind="character", id="lyra")]
    assert npc_action_event.source_action_id == npc_action_event.id


def test_schedule_derived_event_uses_world_defined_actor_without_action_id() -> None:
    from app.domain.entities import EntityRef
    from app.schemas import NPCScheduleEntry

    world = make_world()
    world.world_bible.characters[0].daily_schedule = [
        NPCScheduleEntry(
            id="lyra-starts-work",
            start_minute=540,
            end_minute=600,
            location_id="harbor",
            activity="整理港口档案",
        )
    ]
    initial = create_initial_world_state(world, make_opening())
    result, warnings = apply_state_delta(
        world, initial, StateDelta(time_advance_minutes=60), turn_index=1
    )

    event = next(item for item in result.events if item.event_type == "npc_schedule")
    assert warnings == []
    assert event.actor_ref == EntityRef(kind="character", id="lyra")
    assert event.target_refs == []
    assert event.source_action_id is None


def test_untrusted_story_and_legacy_event_fields_never_create_action_roles() -> None:
    from app.schemas import WorldEventRecord
    from app.services.state_transition import migrate_world_state

    world = make_world()
    world.world_bible.characters[1].daily_schedule = [
        NPCScheduleEntry(
            id="mira-harbor",
            start_minute=480,
            end_minute=600,
            location_id="harbor",
            activity="在港口查阅档案",
        )
    ]
    legacy, changed = migrate_world_state(world, {
        "schema_version": 12,
        "turn_index": 0,
        "current_location_id": "harbor",
        "events": [{
            "id": "legacy-event",
            "turn_index": 0,
            "summary": "旧存档中的事件。",
            "location_id": "harbor",
            "participant_character_ids": ["lyra"],
            "known_by_character_ids": ["lyra"],
            "actor_ref": {"kind": "character", "id": "mira"},
            "target_refs": [{"kind": "character", "id": "mira"}],
            "source_action_id": "forged-legacy-action",
        }],
    })
    assert changed
    assert legacy.events[0].actor_ref is None
    assert legacy.events[0].target_refs == []
    assert legacy.events[0].source_action_id is None

    result, warnings = apply_state_delta(
        world,
        legacy,
        StateDelta(time_advance_minutes=0, events=[{
            "id": "model-authored-event",
            "summary": "模型提议的普通故事事件。",
            "location_id": "harbor",
            "participant_character_ids": ["lyra", "mira"],
            "known_by_character_ids": ["lyra", "mira"],
            "actor_ref": {"kind": "character", "id": "mira"},
            "target_refs": [{"kind": "character", "id": "lyra"}],
            "source_action_id": "forged-model-action",
        }]),
        turn_index=1,
    )
    story_event = next(
        event for event in result.events if event.event_type == "story_event"
        and event.id.startswith("turn-1-model-authored-event")
    )
    assert warnings == []
    assert story_event.actor_ref is None
    assert story_event.target_refs == []
    assert story_event.source_action_id is None
    assert legacy.events[0].actor_ref is None
    assert legacy.events[0].target_refs == []
    assert legacy.events[0].source_action_id is None


def test_player_rule_action_binds_target_from_validated_request() -> None:
    from app.domain.entities import EntityRef
    from app.schemas import NPCScheduleEntry

    world = make_world()
    world.world_bible.characters[1].daily_schedule = [
        NPCScheduleEntry(
            id="mira-harbor",
            start_minute=480,
            end_minute=720,
            location_id="harbor",
            activity="在港口查阅档案",
        )
    ]
    world.world_bible.mechanics = {
        "version": 1,
        "actions": {
            "greet": {
                "label": "问候",
                "requires_target": True,
                "same_location": True,
                "minutes": 5,
            }
        },
    }
    initial = create_initial_world_state(world, make_opening())
    result, warnings = apply_state_delta(
        world,
        initial,
        StateDelta(time_advance_minutes=0, rule_actions=[{
            "action_id": "greet",
            "target_entity_id": "character:mira",
            "summary": "向米拉问候",
        }]),
        turn_index=1,
    )

    event = next(item for item in result.events if item.event_type == "rule_action")
    assert warnings == []
    assert event.actor_ref == EntityRef(kind="character", id="lyra")
    assert event.target_refs == [EntityRef(kind="character", id="mira")]
    assert event.source_action_id == event.id


def test_current_transition_narrative_evidence_accepts_real_new_events() -> None:
    from app.schemas import NPCScheduleEntry
    from app.services.narrative_consistency import (
        AcceptedNarrativeContext, newly_accepted_event_ids, reconcile_story_turn,
    )

    world = make_faction_world()
    for character in world.world_bible.characters:
        character.daily_schedule = [
            NPCScheduleEntry(id=character.id + "-morning", start_minute=480,
                             end_minute=720, location_id="harbor", activity="值守")
        ]
    initial = create_initial_world_state(world, make_opening())
    cases = [
        ("story_event", StateDelta(time_advance_minutes=0, events=[{
            "id": "new-story", "summary": "发现新线索", "location_id": "harbor",
            "participant_character_ids": ["lyra"],
        }]), "发现新线索"),
        ("npc_interaction", StateDelta(time_advance_minutes=0, npc_interactions=[{
            "id": "new-talk", "actor_character_id": "lyra",
            "target_character_id": "mira", "location_id": "harbor",
            "interaction_type": "exchange", "summary": "双方交流新线索",
            "caused_by_event_ids": ["opening-scene"],
        }]), "双方交流新线索"),
        ("faction_action", StateDelta(time_advance_minutes=0, faction_actions=[{
            "id": "new-treaty", "faction_id": "archive-guild",
            "target_faction_id": "harbor-union", "action_type": "diplomacy",
            "actor_character_ids": ["lyra"], "target_character_ids": ["mira"],
            "summary": "双方达成新协议", "source_event_id": "opening-scene",
            "relation_delta": 2,
        }]), "双方达成新协议"),
    ]
    for kind, delta, summary in cases:
        accepted, warnings = apply_state_delta(world, initial, delta, turn_index=1)
        ids = newly_accepted_event_ids(initial, accepted)
        matches = [event for event in accepted.events
                   if event.event_type == kind and event.summary == summary]
        assert len(matches) == 1, (kind, warnings)
        assert matches[0].id in ids
        draft = make_opening().model_copy(update={
            "chapter": summary, "narration": summary, "dialogue": summary,
        })
        result = reconcile_story_turn(draft, AcceptedNarrativeContext(
            world=world, current_state=initial, proposed_delta=delta,
            accepted_state=accepted, accepted_proposal_event_ids=ids,
        ))
        assert result is draft, (kind, warnings)
        assert all(event.id not in ids for event in initial.events)


@pytest.mark.parametrize("kind,field,proposal", [
    ("story_event", "events", {
        "id": "same", "summary": "完成行动", "location_id": "harbor",
        "participant_character_ids": ["lyra"],
    }),
    ("npc_interaction", "npc_interactions", {
        "id": "same", "actor_character_id": "lyra", "target_character_id": "mira",
        "location_id": "harbor", "summary": "完成行动", "interaction_type": "exchange",
        "caused_by_event_ids": ["opening-scene"],
    }),
    ("faction_action", "faction_actions", {
        "id": "same", "faction_id": "archive-guild", "target_faction_id": "harbor-union",
        "action_type": "diplomacy", "actor_character_ids": ["lyra"],
        "target_character_ids": ["mira"], "summary": "完成行动",
        "source_event_id": "opening-scene", "relation_delta": 2,
    }),
])
@pytest.mark.parametrize("distinct_ids", [False, True])
def test_proposal_acceptance_receipts_disambiguate_identical_content(kind, field, proposal, distinct_ids):
    from app.services.state_transition import StateTransitionService
    from app.services.narrative_consistency import AcceptedNarrativeContext, reconcile_story_turn

    world = make_faction_world()
    for character in world.world_bible.characters:
        character.daily_schedule = [NPCScheduleEntry(
            id=character.id + "-morning", start_minute=480, end_minute=720,
            location_id="harbor", activity="值守",
        )]
    initial = create_initial_world_state(world, make_opening())
    before = initial.model_dump()
    second = dict(proposal)
    if distinct_ids:
        second["id"] = "different"
    delta = StateDelta.model_validate({"time_advance_minutes": 0, field: [proposal, second]})
    outcome = StateTransitionService.apply_with_outcome(world, initial, delta, 1)
    replay = StateTransitionService.apply_with_outcome(world, initial, delta, 1)
    assert outcome == replay
    assert initial.model_dump() == before
    matches = [e for e in outcome.state.events if e.event_type == kind and e.summary == "完成行动"]
    # Factions accept at most one action per turn even when proposal IDs differ.
    expected = 2 if distinct_ids and kind != "faction_action" else 1
    assert len(matches) == expected
    assert [(r.kind, r.proposal_index, r.event_id) for r in outcome.receipts] == [
        (kind, i, event.id) for i, event in enumerate(matches)
    ]
    draft = make_opening().model_copy(update={
        "chapter": "完成行动", "narration": "完成行动", "dialogue": "完成行动",
    })
    result = reconcile_story_turn(draft, AcceptedNarrativeContext(
        world=world, current_state=initial, proposed_delta=delta,
        accepted_state=outcome.state, proposal_receipts=outcome.receipts,
    ))
    if expected == 1:
        assert "尚未得到确认" in result.narration
        assert result.chapter != draft.chapter
    else:
        assert result is draft
    assert draft.narration == "完成行动"


def test_deterministic_rejected_outcome_handles_partial_acceptance_without_discarding_facts():
    from app.services.state_transition import StateTransitionService
    from app.services.narrative_consistency import AcceptedNarrativeContext, reconcile_story_turn

    world = make_world()
    initial = create_initial_world_state(world, make_opening())
    delta = StateDelta(time_advance_minutes=0, events=[
        {"id": "valid", "summary": "发现线索", "location_id": "harbor",
         "participant_character_ids": ["lyra"]},
        {"id": "partial", "summary": "不在场者见证了事件", "location_id": "harbor",
         "participant_character_ids": ["unknown-character"]},
    ])
    outcome = StateTransitionService.apply_with_outcome(world, initial, delta, 1)
    assert len(outcome.receipts) == 2
    events = {e.id: e for e in outcome.state.events}
    assert events[outcome.receipts[1].event_id].participant_character_ids == []
    draft = make_opening().model_copy(update={"narration": "所有人都亲眼看见。"})
    context = AcceptedNarrativeContext(
        world=world, current_state=initial, proposed_delta=delta,
        accepted_state=outcome.state, proposal_receipts=outcome.receipts,
    )
    result = reconcile_story_turn(draft, context)
    assert result.chapter == "事件待确认"
    assert "1 项事件尚未得到确认" in result.narration
    assert "所有人" not in result.narration
    assert events[outcome.receipts[0].event_id].summary == "发现线索"
    assert reconcile_story_turn(draft, context) == result
    # Fully confirmed input keeps its draft, not a generic fallback.
    accepted_only = StateDelta(time_advance_minutes=0, events=[delta.events[0]])
    accepted = StateTransitionService.apply_with_outcome(world, initial, accepted_only, 1)
    assert reconcile_story_turn(draft, AcceptedNarrativeContext(
        world=world, current_state=initial, proposed_delta=accepted_only,
        accepted_state=accepted.state, proposal_receipts=accepted.receipts,
    )) is draft


@pytest.mark.parametrize("case", ["historical", "future", "unrelated", "blocked", "success", "failure"])
def test_local_rule_acceptance_receipt_real_transition(case):
    from app.schemas import GameTurnRequest
    from app.services.decision_router import ActionRoute, build_local_action_turn, finalize_local_action_turn
    from app.services.narrative_consistency import AcceptedNarrativeContext, newly_accepted_event_ids
    from app.services.state_transition import RuleActionAcceptance, StateTransitionService

    world = make_world()
    world.world_bible.mechanics = {
        "version": 1,
        "attributes": {
            "energy": {"label": "Energy", "kind": "integer", "default": 5 if case == "blocked" else 40, "minimum": 0, "maximum": 100},
            "progress": {"label": "Progress", "kind": "integer", "default": 0, "minimum": 0, "maximum": 100},
        },
        "actions": {"practice": {
            "label": "练习行动成功",  # A label is not a typed success outcome.
            "conditions": [{"attribute": "energy", "op": "gte", "value": 20}],
            "costs": [{"attribute": "energy", "op": "add", "value": -20}],
            "success_effects": [{"attribute": "progress", "op": "add", "value": 10}],
            "failure_effects": [{"attribute": "progress", "op": "add", "value": 3}],
            "success_percent": 0 if case == "failure" else 100,
            "minutes": 30,
        }},
    }
    initial = create_initial_world_state(world, make_opening())
    collision = case in {"historical", "future", "unrelated"}
    historical_id = "turn-1-rule-practice" if collision else "older-evidence"
    initial.events.extend([
        WorldEventRecord(id=historical_id, turn_index=1 if case == "future" else 0,
                         summary="伪成功，行动成功", event_type="story_event" if case == "unrelated" else "rule_action",
                         participant_character_ids=["lyra"], known_by_character_ids=["lyra"],
                         day_index=initial.day_index, minute_of_day=initial.minute_of_day),
        WorldEventRecord(id="prior-dependent", turn_index=1 if case == "future" else 0,
                         summary="既有因果引用", caused_by_event_ids=[historical_id],
                         day_index=initial.day_index, minute_of_day=initial.minute_of_day),
    ])
    before = initial.model_dump(mode="json")
    route = ActionRoute(mode="local", reason="test", action_id="practice", action_label="练习行动成功")
    draft, delta = build_local_action_turn(GameTurnRequest(
        world=world, world_state=initial, player_action="练习", history=[],
    ), route)
    # A real accepted StateTransitionService result, not a manufactured receipt.
    outcome = StateTransitionService.apply_with_outcome(world, initial, delta, 1)
    assert outcome.status == "accepted"
    assert initial.model_dump(mode="json") == before
    context = AcceptedNarrativeContext(
        world=world, current_state=initial, proposed_delta=delta, accepted_state=outcome.state,
        accepted_proposal_event_ids=newly_accepted_event_ids(initial, outcome.state),
        proposal_receipts=outcome.receipts,
    )
    turn = finalize_local_action_turn(draft, route, context)
    events = {e.id: e for e in outcome.state.events}
    assert events["prior-dependent"].caused_by_event_ids == [historical_id]
    assert events[historical_id].summary == "伪成功，行动成功"
    if collision or case == "blocked":
        assert outcome.receipts == ()
        assert outcome.state.entity_attributes == initial.entity_attributes
        assert outcome.state.minute_of_day == initial.minute_of_day
        assert outcome.state.npc_memories == initial.npc_memories
        assert "不能确认执行成功" in turn.narration
        assert turn.speaker_name == "旁白"
        assert turn.choices[0].id == "observe-after-unconfirmed"
        assert "伪成功" not in turn.narration
    else:
        receipt, = outcome.receipts
        assert isinstance(receipt, RuleActionAcceptance)
        assert receipt.rule_id == "practice"
        assert receipt.action_id == receipt.event_id == events[receipt.event_id].source_action_id
        assert receipt.execution_proposal_id
        assert receipt.proposal_json == delta.rule_actions[0].model_dump_json()
        assert outcome.state.entity_attributes["character:lyra"] == {
            "energy": 20, "progress": 3 if case == "failure" else 10,
        }
        assert outcome.state.minute_of_day == initial.minute_of_day + 30
        if case == "success":
            assert receipt.outcome == "success"
            assert turn.narration == events[receipt.event_id].summary
            assert turn.choices == draft.choices
        else:
            assert receipt.outcome == "failure"
            assert "未达成预期" in turn.narration
            assert "行动成功" not in turn.narration
            assert turn.speaker_name == "旁白"
        # Later proposals may continue referencing the genuine rule event.
        later = StateTransitionService.apply_with_outcome(world, outcome.state, StateDelta(
            time_advance_minutes=0, events=[{
                "id": "after-rule", "summary": "后续事件", "location_id": "harbor",
                "participant_character_ids": ["lyra"], "caused_by_event_ids": [receipt.event_id],
            }],
        ), 2)
        assert any(e.caused_by_event_ids == [receipt.event_id] for e in later.state.events)
    assert draft.narration.startswith("你决定")


def test_local_rule_acceptance_receipt_cannot_be_reused_for_altered_proposal_or_final_event():
    from dataclasses import replace
    from app.schemas import GameTurnRequest
    from app.services.decision_router import ActionRoute, build_local_action_turn, finalize_local_action_turn
    from app.services.narrative_consistency import AcceptedNarrativeContext, newly_accepted_event_ids
    from app.services.state_transition import StateTransitionService

    world = make_world()
    world.world_bible.mechanics = {"version": 1, "actions": {"practice": {"label": "练习", "minutes": 20}}}
    initial = create_initial_world_state(world, make_opening())
    route = ActionRoute(mode="local", reason="test", action_id="practice", action_label="练习")
    draft, delta = build_local_action_turn(GameTurnRequest(
        world=world, world_state=initial, player_action="练习", history=[],
    ), route)
    outcome = StateTransitionService.apply_with_outcome(world, initial, delta, 1)
    receipt, = outcome.receipts
    context = AcceptedNarrativeContext(
        world=world, current_state=initial, proposed_delta=delta, accepted_state=outcome.state,
        accepted_proposal_event_ids=newly_accepted_event_ids(initial, outcome.state),
        proposal_receipts=outcome.receipts,
    )
    assert finalize_local_action_turn(draft, route, context).chapter.startswith("行动结算")
    altered = delta.model_copy(deep=True)
    altered.rule_actions[0].summary = "不同提议"
    modified = outcome.state.model_copy(deep=True)
    next(e for e in modified.events if e.id == receipt.event_id).source_action_id = "unrelated"
    missing = outcome.state.model_copy(deep=True)
    missing.events = [e for e in missing.events if e.id != receipt.event_id]
    for invalid in (
        replace(context, proposed_delta=altered),
        replace(context, accepted_state=modified),
        replace(context, accepted_state=missing),
        replace(context, accepted_proposal_event_ids=frozenset()),
        replace(context, proposal_receipts=()),
    ):
        result = finalize_local_action_turn(draft, route, invalid)
        assert result.speaker_name == "旁白"
        assert "不能确认执行成功" in result.narration



def test_v14_unknown_progress_checkpoint_extension_is_not_promoted():
    world = make_world()
    initial = create_initial_world_state(world)
    legacy = initial.model_dump(mode="json")
    legacy["schema_version"] = 14
    legacy["ure_progress_checkpoints_json"] = "[]"

    upgraded, migrated = migrate_world_state(world, legacy)

    assert migrated is True
    assert upgraded.schema_version == CURRENT_WORLD_STATE_SCHEMA_VERSION
    assert upgraded.ure_progress_checkpoints_json is None
