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
    assert result.schema_version == 4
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
    assert any(memory.character_id == "lyra" and memory.source_event_id == interaction.id
               for memory in result.npc_memories)
    assert any(memory.character_id == "mira" and memory.source_event_id == interaction.id
               for memory in result.npc_memories)
    assert any(memory.character_id == "noah" and memory.source_event_id == interaction.id
               for memory in result.npc_memories)
    assert not any(memory.character_id == "sora" and memory.source_event_id == interaction.id
                   for memory in result.npc_memories)
    assert result.world_time == "第 1 天 08:15"
    assert result.schema_version == 4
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
    first, _ = apply_state_delta(world, initial, delta, turn_index=1)
    retried, _ = apply_state_delta(world, initial, delta, turn_index=1)
    first_events = [event.id for event in first.events if event.event_type == "npc_interaction"]
    retry_events = [event.id for event in retried.events if event.event_type == "npc_interaction"]
    first_memories = [(item.id, item.character_id, item.source_event_id) for item in first.npc_memories]
    retry_memories = [(item.id, item.character_id, item.source_event_id) for item in retried.npc_memories]
    assert first_events == retry_events
    assert first_memories == retry_memories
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
    assert upgraded.schema_version == 4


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
    assert initial.schema_version == 4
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
    assert upgraded.schema_version == 4
    assert {(item.character_id, item.goal_id) for item in upgraded.npc_goals} == {
        ("lyra", "recover-map"),
        ("mira", "audit-records"),
    }
    assert warnings == []


def test_goal_progress_and_task_lifecycle_require_known_evidence() -> None:
    world = make_world()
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
