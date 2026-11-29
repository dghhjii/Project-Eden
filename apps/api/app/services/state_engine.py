from __future__ import annotations

import re

from app.schemas import (
    GameTurnRequest,
    InventoryItem,
    NPCMemoryRecord,
    NPCGoalRecord,
    WorldTaskRecord,
    RelationshipRecord,
    StateDelta,
    WorldDefinition,
    WorldEventRecord,
    WorldState,
    StoryTurn,
    NPCPresenceRecord,
)

MAX_WORLD_EVENTS = 200
MAX_NPC_MEMORIES = 500
MAX_WORLD_TASKS = 100
MAX_INVENTORY_ITEMS = 100
MAX_WORLD_FLAGS = 200
_ID_PATTERN = re.compile(r"[^a-zA-Z0-9_-]+")


def _safe_id(value: str) -> str:
    return _ID_PATTERN.sub("-", value.strip()).strip("-_")[:64]


def _character_id_by_name(world: WorldDefinition, name: str) -> str | None:
    for character in world.world_bible.characters:
        if character.name.strip() == name.strip():
            return character.id
    return None


def _format_world_time(day_index: int, minute_of_day: int) -> str:
    hour, minute = divmod(minute_of_day, 60)
    return f"第 {day_index} 天 {hour:02d}:{minute:02d}"


def resolve_npc_presence(world: WorldDefinition, day_index: int, minute_of_day: int):
    """Resolve NPC positions from schedules, never from model-authored locations."""
    weekday = (day_index - 1) % 7
    presence = []
    for character in world.world_bible.characters:
        matching = [
            entry for entry in character.daily_schedule
            if entry.start_minute <= minute_of_day < entry.end_minute
            and (not entry.weekdays or weekday in entry.weekdays)
            and any(location.id == entry.location_id for location in world.world_bible.locations)
        ]
        if matching:
            entry = sorted(matching, key=lambda item: (item.start_minute, item.id))[0]
            presence.append(NPCPresenceRecord(
                character_id=character.id,
                location_id=entry.location_id,
                activity=entry.activity,
            ))
    return presence


def _resolve_causal_event_ids(
    proposed_ids: list[str],
    source_event_ids: dict[str, str],
    events: list[WorldEventRecord],
    participant_ids: list[str],
    warnings: list[str],
) -> list[str]:
    """Keep only existing causes known by at least one participant."""
    events_by_id = {event.id: event for event in events}
    participants = set(participant_ids)
    resolved: list[str] = []
    for proposed_id in proposed_ids:
        key = proposed_id.strip()
        event_id = source_event_ids.get(key) or (key if key in events_by_id else None)
        source = events_by_id.get(event_id) if event_id else None
        if source is None:
            warnings.append("忽略了不存在的因果来源事件。")
            continue
        if not participants.intersection(source.known_by_character_ids):
            warnings.append("忽略了参与人物均不知情的因果来源事件。")
            continue
        if event_id not in resolved:
            resolved.append(event_id)
    return resolved[:8]


def _initial_npc_goal_records(world: WorldDefinition) -> list[NPCGoalRecord]:
    return [
        NPCGoalRecord(character_id=character.id, goal_id=goal.id)
        for character in world.world_bible.characters
        for goal in character.goals
    ]


def create_initial_world_state(
    world: WorldDefinition,
    opening_turn: StoryTurn | None = None,
) -> WorldState:
    first_location_id = (
        world.world_bible.locations[0].id if world.world_bible.locations else None
    )
    state = WorldState(
        schema_version=4,
        npc_goals=_initial_npc_goal_records(world),
        day_index=1,
        minute_of_day=480,
        world_time=_format_world_time(1, 480),
        npc_presence=resolve_npc_presence(world, 1, 480),
        current_location_id=first_location_id,
        explored_location_ids=[first_location_id] if first_location_id else [],
    )

    if opening_turn is None:
        return state

    speaker_id = _character_id_by_name(world, opening_turn.speaker_name)
    participant_ids = [speaker_id] if speaker_id else []
    known_by_ids = [speaker_id] if speaker_id else []
    event = WorldEventRecord(
        id="opening-scene",
        turn_index=0,
        summary=(opening_turn.narration + " " + opening_turn.speaker_name + "：" + opening_turn.dialogue)[:500],
        location_id=first_location_id,
        participant_character_ids=participant_ids,
        known_by_character_ids=known_by_ids,
        event_type="opening_scene",
        world_time=_format_world_time(1, 480),
        day_index=1,
        minute_of_day=480,
        importance=2,
    )
    state.events.append(event)
    if speaker_id:
        state.npc_memories.append(
            NPCMemoryRecord(
                id="memory-opening-" + speaker_id,
                character_id=speaker_id,
                content="我在故事开场与玩家相遇，并记得当时的场景。",
                source_event_id=event.id,
                turn_index=0,
                importance=2,
            )
        )
    return state


def apply_state_delta(
    world: WorldDefinition,
    current_state: WorldState,
    delta: StateDelta,
    turn_index: int,
) -> tuple[WorldState, list[str]]:
    """Validate model-proposed state changes, then apply them deterministically."""
    state = current_state.model_copy(deep=True)
    warnings: list[str] = []
    location_ids = {item.id for item in world.world_bible.locations}
    character_ids = {item.id for item in world.world_bible.characters}
    goal_definitions = {
        (character.id, goal.id): goal
        for character in world.world_bible.characters
        for goal in character.goals
    }
    goal_records = {
        (record.character_id, record.goal_id): record
        for record in state.npc_goals
    }
    for goal_key in goal_definitions:
        if goal_key not in goal_records:
            record = NPCGoalRecord(character_id=goal_key[0], goal_id=goal_key[1])
            state.npc_goals.append(record)
            goal_records[goal_key] = record

    start_presence = resolve_npc_presence(
        world, current_state.day_index, current_state.minute_of_day
    )
    start_presence_by_id = {item.character_id: item for item in start_presence}
    characters_by_id = {item.id: item for item in world.world_bible.characters}
    locations_by_id = {item.id: item for item in world.world_bible.locations}
    source_event_ids: dict[str, str] = {event.id: event.id for event in state.events}
    existing_event_ids = {event.id for event in state.events}
    existing_memory_keys = {
        (memory.character_id, memory.source_event_id, memory.content)
        for memory in state.npc_memories
    }
    interaction_labels = {
        "conversation": "交谈",
        "cooperation": "合作",
        "conflict": "冲突",
        "exchange": "交换信息",
        "support": "支持",
        "other": "互动",
    }

    # NPC interactions happen at the start-of-turn world time. The model only
    # proposes them; the backend resolves presence, witnesses and private memories.
    for proposal in delta.npc_interactions:
        actor_id = proposal.actor_character_id.strip()
        target_id = proposal.target_character_id.strip()
        if actor_id not in character_ids or target_id not in character_ids:
            warnings.append("忽略了引用未知人物的 NPC 互动。")
            continue
        if actor_id == target_id:
            warnings.append("忽略了人物与自己互动的提议。")
            continue
        if proposal.location_id not in location_ids:
            warnings.append("忽略了发生地点无效的 NPC 互动。")
            continue
        actor_presence = start_presence_by_id.get(actor_id)
        target_presence = start_presence_by_id.get(target_id)
        if (
            actor_presence is None
            or target_presence is None
            or actor_presence.location_id != target_presence.location_id
            or actor_presence.location_id != proposal.location_id
        ):
            warnings.append("忽略了不在同一地点同时在场的 NPC 互动。")
            continue

        proposed_id = proposal.id.strip()
        safe_id = _safe_id(proposed_id)
        if not safe_id:
            warnings.append("忽略了缺少有效 ID 的 NPC 互动。")
            continue
        event_id = f"turn-{turn_index}-npc-interaction-{safe_id}"[:96]
        if event_id in existing_event_ids:
            warnings.append("忽略了重复的 NPC 互动事件。")
            continue

        participant_ids = [actor_id, target_id]
        cause_event_ids = _resolve_causal_event_ids(
            proposal.caused_by_event_ids,
            source_event_ids,
            state.events,
            participant_ids,
            warnings,
        )
        if proposal.caused_by_event_ids and not cause_event_ids:
            warnings.append("因缺少有效的知情前因，已拒绝该 NPC 互动。")
            continue

        location = locations_by_id[proposal.location_id]
        actor = characters_by_id[actor_id]
        target = characters_by_id[target_id]
        known_by = [actor_id, target_id]
        known_by.extend(
            item.character_id
            for item in start_presence
            if item.location_id == proposal.location_id
            and item.character_id not in known_by
        )
        known_by = list(dict.fromkeys(known_by))[:12]
        summary = proposal.summary.strip()[:500]
        if not summary:
            warnings.append("忽略了内容为空的 NPC 互动。")
            continue

        event = WorldEventRecord(
            id=event_id,
            turn_index=turn_index,
            summary=summary,
            location_id=proposal.location_id,
            participant_character_ids=participant_ids,
            known_by_character_ids=known_by,
            event_type="npc_interaction",
            world_time=current_state.world_time,
            day_index=current_state.day_index,
            minute_of_day=current_state.minute_of_day,
            caused_by_event_ids=cause_event_ids,
            importance=proposal.importance,
        )
        state.events.append(event)
        existing_event_ids.add(event_id)
        source_event_ids[proposed_id] = event_id
        source_event_ids[event_id] = event_id

        interaction_label = interaction_labels.get(proposal.interaction_type, "互动")
        for witness_id in known_by:
            if witness_id == actor_id:
                memory_text = f"我与{target.name}在{location.name}进行了{interaction_label}：{summary}"
            elif witness_id == target_id:
                memory_text = f"我与{actor.name}在{location.name}进行了{interaction_label}：{summary}"
            else:
                memory_text = f"我在{location.name}目睹了{actor.name}与{target.name}的互动：{summary}"
            memory_key = (witness_id, event_id, memory_text[:500])
            if memory_key in existing_memory_keys:
                continue
            state.npc_memories.append(NPCMemoryRecord(
                id=f"memory-{turn_index}-{_safe_id(witness_id)}-{len(state.npc_memories) + 1}"[:96],
                character_id=witness_id,
                content=memory_text[:500],
                source_event_id=event_id,
                turn_index=turn_index,
                importance=proposal.importance,
            ))
            existing_memory_keys.add(memory_key)

    previous_absolute_minutes = (state.day_index - 1) * 1440 + state.minute_of_day
    elapsed = max(0, min(delta.time_advance_minutes, 720))
    absolute_minutes = previous_absolute_minutes + elapsed
    state.day_index = absolute_minutes // 1440 + 1
    state.minute_of_day = absolute_minutes % 1440
    state.world_time = _format_world_time(state.day_index, state.minute_of_day)
    state.schema_version = 4

    # Generate small, deterministic off-screen events when NPCs begin scheduled work.
    # Witnesses are resolved at the exact event time; only they receive private memories.
    if absolute_minutes > previous_absolute_minutes:
        existing_schedule_ids = {event.id for event in state.events}
        existing_memory_keys = {
            (memory.character_id, memory.source_event_id, memory.content)
            for memory in state.npc_memories
        }
        first_day_zero = previous_absolute_minutes // 1440
        last_day_zero = absolute_minutes // 1440
        locations_by_id = {location.id: location for location in world.world_bible.locations}

        for character in world.world_bible.characters:
            for entry in character.daily_schedule:
                for day_zero in range(first_day_zero, last_day_zero + 1):
                    event_absolute = day_zero * 1440 + entry.start_minute
                    if not previous_absolute_minutes < event_absolute <= absolute_minutes:
                        continue
                    day_index = day_zero + 1
                    weekday = day_zero % 7
                    if entry.weekdays and weekday not in entry.weekdays:
                        continue

                    witnesses_at_time = resolve_npc_presence(world, day_index, entry.start_minute)
                    actor_presence = next(
                        (item for item in witnesses_at_time if item.character_id == character.id),
                        None,
                    )
                    if (
                        actor_presence is None
                        or actor_presence.location_id != entry.location_id
                        or actor_presence.activity != entry.activity
                    ):
                        continue

                    event_id = (
                        f"schedule-d{day_index}-{_safe_id(character.id)[:24]}-"
                        f"{_safe_id(entry.id)[:24]}"
                    )[:96]
                    if event_id in existing_schedule_ids:
                        continue

                    location = locations_by_id.get(entry.location_id)
                    location_name = location.name if location else entry.location_id
                    known_by = list(dict.fromkeys(
                        item.character_id for item in witnesses_at_time
                        if item.location_id == entry.location_id
                    ))
                    if character.id not in known_by:
                        known_by.insert(0, character.id)

                    summary = f"{character.name}开始{entry.activity}。"
                    hour, minute = divmod(entry.start_minute, 60)
                    timestamp = f"第 {day_index} 天 {hour:02d}:{minute:02d}"
                    event = WorldEventRecord(
                        id=event_id,
                        turn_index=turn_index,
                        summary=summary,
                        location_id=entry.location_id,
                        participant_character_ids=[character.id],
                        known_by_character_ids=known_by,
                        event_type="npc_schedule",
                        world_time=timestamp,
                        day_index=day_index,
                        minute_of_day=entry.start_minute,
                        importance=1,
                    )
                    state.events.append(event)
                    existing_schedule_ids.add(event_id)
                    for witness_id in known_by:
                        witness_memory = (
                            f"{timestamp}，我开始{entry.activity}。"
                            if witness_id == character.id
                            else f"{timestamp}，我在{location_name}看到{character.name}{entry.activity}。"
                        )
                        memory_key = (witness_id, event_id, witness_memory)
                        if memory_key in existing_memory_keys:
                            continue
                        state.npc_memories.append(NPCMemoryRecord(
                            id=f"memory-{turn_index}-{witness_id}-{len(state.npc_memories) + 1}"[:96],
                            character_id=witness_id,
                            content=witness_memory[:500],
                            source_event_id=event_id,
                            turn_index=turn_index,
                            importance=1,
                        ))
                        existing_memory_keys.add(memory_key)

    if delta.current_location_id:
        location_id = delta.current_location_id.strip()
        if location_id in location_ids:
            state.current_location_id = location_id
            if location_id not in state.explored_location_ids:
                state.explored_location_ids.append(location_id)
        else:
            warnings.append("忽略了不存在的地点 ID，当前地点未改变。")

    for location_id in delta.explored_location_ids:
        value = location_id.strip()
        if value in location_ids:
            if value not in state.explored_location_ids:
                state.explored_location_ids.append(value)
        else:
            warnings.append("忽略了不存在的已探索地点 ID。")

    existing_event_ids = {event.id for event in state.events}
    source_event_ids.update({event.id: event.id for event in state.events})
    for index, proposal in enumerate(delta.events, start=1):
        proposed_id = proposal.id.strip()
        safe_id = _safe_id(proposed_id)
        if not safe_id:
            warnings.append("忽略了缺少有效 ID 的世界事件。")
            continue
        if proposed_id in source_event_ids:
            warnings.append("忽略了重复的世界事件 ID。")
            continue
        if proposal.location_id and proposal.location_id not in location_ids:
            warnings.append("忽略了引用不存在地点的世界事件。")
            continue

        participants = list(dict.fromkeys(
            character_id
            for character_id in proposal.participant_character_ids
            if character_id in character_ids
        ))
        known_by = list(dict.fromkeys(
            character_id
            for character_id in proposal.known_by_character_ids
            if character_id in character_ids
        ))
        if len(participants) != len(set(proposal.participant_character_ids)):
            warnings.append("世界事件中的未知人物参与者已被过滤。")
        if len(known_by) != len(set(proposal.known_by_character_ids)):
            warnings.append("世界事件中的未知知情人物已被过滤。")

        cause_event_ids = _resolve_causal_event_ids(
            proposal.caused_by_event_ids,
            source_event_ids,
            state.events,
            participants,
            warnings,
        )
        record_id = f"turn-{turn_index}-{safe_id}"[:96]
        suffix = 2
        base_id = record_id
        while record_id in existing_event_ids:
            record_id = f"{base_id[:88]}-{suffix}"
            suffix += 1

        event = WorldEventRecord(
            id=record_id,
            turn_index=turn_index,
            summary=proposal.summary.strip()[:500],
            location_id=proposal.location_id,
            participant_character_ids=participants,
            known_by_character_ids=known_by,
            event_type="story_event",
            world_time=state.world_time,
            day_index=state.day_index,
            minute_of_day=state.minute_of_day,
            caused_by_event_ids=cause_event_ids,
            importance=proposal.importance,
        )
        state.events.append(event)
        existing_event_ids.add(record_id)
        source_event_ids[proposed_id] = record_id

    existing_memory_keys = {
        (memory.character_id, memory.source_event_id, memory.content)
        for memory in state.npc_memories
    }
    for proposal in delta.npc_memories:
        character_id = proposal.character_id.strip()
        if character_id not in character_ids:
            warnings.append("忽略了归属于未知人物的 NPC 记忆。")
            continue
        source_event_id = source_event_ids.get(proposal.source_event_id)
        if not source_event_id:
            warnings.append("忽略了找不到来源事件的 NPC 记忆。")
            continue
        source_event = next(
            (event for event in state.events if event.id == source_event_id),
            None,
        )
        if source_event is None or character_id not in source_event.known_by_character_ids:
            warnings.append("忽略了人物并不知情的事件记忆，避免 NPC 获得全知信息。")
            continue

        content = proposal.content.strip()[:500]
        memory_key = (character_id, source_event_id, content)
        if not content or memory_key in existing_memory_keys:
            continue
        state.npc_memories.append(
            NPCMemoryRecord(
                id=f"memory-{turn_index}-{character_id}-{len(state.npc_memories) + 1}"[:96],
                character_id=character_id,
                content=content,
                source_event_id=source_event_id,
                turn_index=turn_index,
                importance=proposal.importance,
            )
        )
        existing_memory_keys.add(memory_key)

    # Goal progress and tasks are proposals backed by events the owners know.
    events_by_id = {event.id: event for event in state.events}
    goal_status_transitions = {
        "active": {"active", "suspended", "completed", "failed"},
        "suspended": {"suspended", "active", "completed", "failed"},
        "completed": set(),
        "failed": set(),
    }
    for proposal in delta.npc_goal_updates:
        character_id = proposal.character_id.strip()
        goal_id = proposal.goal_id.strip()
        goal_key = (character_id, goal_id)
        if character_id not in character_ids or goal_key not in goal_definitions:
            warnings.append("忽略了引用未知人物或未知人物目标的进度更新。")
            continue
        proposed_event_id = proposal.source_event_id.strip()
        source_event_id = source_event_ids.get(proposed_event_id, proposed_event_id)
        source_event = events_by_id.get(source_event_id)
        if source_event is None or character_id not in source_event.known_by_character_ids:
            warnings.append("忽略了人物并不知情的目标进度证据。")
            continue
        record = goal_records[goal_key]
        if record.status in {"completed", "failed"}:
            warnings.append("已完成或已失败的人物目标不能重新开启。")
            continue
        if proposal.status not in goal_status_transitions[record.status]:
            warnings.append("忽略了不允许的人物目标状态转换。")
            continue
        if proposal.progress < record.progress:
            warnings.append("人物目标进度不能倒退。")
            continue
        if proposal.status == "completed" and proposal.progress != 100:
            warnings.append("完成的人物目标必须达到 100% 进度。")
            continue
        if proposal.progress == 100 and proposal.status != "completed":
            warnings.append("目标达到 100% 时必须标记为完成。")
            continue
        record.status = proposal.status
        record.progress = proposal.progress
        if proposal.current_step.strip():
            record.current_step = proposal.current_step.strip()[:240]
        record.last_event_id = source_event_id
        record.last_updated_turn = turn_index

    task_status_transitions = {
        "open": {"open", "in_progress", "blocked", "completed", "cancelled"},
        "in_progress": {"in_progress", "blocked", "completed", "cancelled"},
        "blocked": {"blocked", "in_progress", "completed", "cancelled"},
        "completed": set(),
        "cancelled": set(),
    }
    tasks_by_id = {task.id: task for task in state.tasks}
    for proposal in delta.task_updates:
        task_id = _safe_id(proposal.id)
        title = proposal.title.strip()
        if not task_id or not title:
            warnings.append("忽略了缺少有效 ID 或标题的任务。")
            continue
        owners = list(dict.fromkeys(proposal.owner_character_ids))
        if not owners or any(owner_id not in character_ids for owner_id in owners):
            warnings.append("忽略了包含未知人物或无有效负责人的任务。")
            continue
        if proposal.location_id and proposal.location_id not in location_ids:
            warnings.append("忽略了引用未知地点的任务。")
            continue
        if bool(proposal.goal_character_id) != bool(proposal.goal_id):
            warnings.append("忽略了目标归属信息不完整的任务。")
            continue
        if proposal.goal_character_id and (
            proposal.goal_character_id not in owners
            or (proposal.goal_character_id, proposal.goal_id) not in goal_definitions
        ):
            warnings.append("忽略了未关联到负责人有效目标的任务。")
            continue

        proposed_event_id = proposal.source_event_id.strip()
        source_event_id = source_event_ids.get(proposed_event_id, proposed_event_id)
        source_event = events_by_id.get(source_event_id)
        if source_event is None or not set(owners).issubset(source_event.known_by_character_ids):
            warnings.append("忽略了并非所有任务负责人都知情的任务证据。")
            continue
        if proposal.status == "completed" and proposal.progress != 100:
            warnings.append("完成的任务必须达到 100% 进度。")
            continue
        if proposal.progress == 100 and proposal.status != "completed":
            warnings.append("任务达到 100% 时必须标记为完成。")
            continue

        existing = tasks_by_id.get(task_id)
        if existing is None:
            if proposal.status not in {"open", "in_progress"}:
                warnings.append("新任务必须从开放或进行中状态开始。")
                continue
            record = WorldTaskRecord(
                id=task_id,
                title=title[:100],
                description=proposal.description.strip()[:400],
                owner_character_ids=owners,
                goal_character_id=proposal.goal_character_id,
                goal_id=proposal.goal_id,
                location_id=proposal.location_id,
                status=proposal.status,
                progress=proposal.progress,
                related_event_ids=[source_event_id],
                created_turn=turn_index,
                updated_turn=turn_index,
            )
            state.tasks.append(record)
            tasks_by_id[task_id] = record
            continue

        if existing.status in {"completed", "cancelled"}:
            warnings.append("已完成或已取消的任务不能重新开启。")
            continue
        if (
            owners != existing.owner_character_ids
            or proposal.goal_character_id != existing.goal_character_id
            or proposal.goal_id != existing.goal_id
            or proposal.location_id != existing.location_id
        ):
            warnings.append("任务负责人、关联目标和地点创建后不可直接改写。")
            continue
        if proposal.status not in task_status_transitions[existing.status]:
            warnings.append("忽略了不允许的任务状态转换。")
            continue
        if proposal.progress < existing.progress:
            warnings.append("任务进度不能倒退。")
            continue
        existing.status = proposal.status
        existing.progress = proposal.progress
        if source_event_id not in existing.related_event_ids:
            existing.related_event_ids.append(source_event_id)
            existing.related_event_ids = existing.related_event_ids[-12:]
        existing.updated_turn = turn_index

    relationships = {item.character_id: item for item in state.relationships}
    for change in delta.relationship_changes:
        character_id = change.character_id.strip()
        if character_id not in character_ids:
            warnings.append("忽略了归属于未知人物的关系变化。")
            continue
        existing = relationships.get(character_id)
        old_score = existing.score if existing else 0
        new_score = max(-100, min(100, old_score + change.score_delta))
        if existing:
            existing.score = new_score
            if change.label.strip():
                existing.label = change.label.strip()[:40]
            if change.note.strip():
                existing.note = change.note.strip()[:240]
            existing.last_updated_turn = turn_index
        else:
            record = RelationshipRecord(
                character_id=character_id,
                score=new_score,
                label=change.label.strip()[:40],
                note=change.note.strip()[:240],
                last_updated_turn=turn_index,
            )
            state.relationships.append(record)
            relationships[character_id] = record

    inventory_by_id = {item.item_id: item for item in state.inventory}
    for index, addition in enumerate(delta.inventory_additions, start=1):
        name = addition.name.strip()
        if not name:
            warnings.append("忽略了名称为空的物品。")
            continue
        item_id = _safe_id(addition.item_id) or f"item-{turn_index}-{index}"
        existing = inventory_by_id.get(item_id)
        if existing:
            if existing.name != name:
                warnings.append("忽略了与现有物品 ID 冲突的物品。")
                continue
            existing.quantity = min(99, existing.quantity + addition.quantity)
            if addition.description.strip():
                existing.description = addition.description.strip()[:240]
        else:
            item = InventoryItem(
                item_id=item_id,
                name=name[:80],
                description=addition.description.strip()[:240],
                quantity=addition.quantity,
                acquired_turn=turn_index,
            )
            state.inventory.append(item)
            inventory_by_id[item_id] = item

    for item_id in delta.inventory_removals:
        safe_item_id = _safe_id(item_id)
        if safe_item_id in inventory_by_id:
            state.inventory = [item for item in state.inventory if item.item_id != safe_item_id]
            inventory_by_id.pop(safe_item_id, None)

    for update in delta.flags_set:
        key = update.key.strip()
        if not re.fullmatch(r"[a-zA-Z0-9_.-]{1,64}", key):
            warnings.append("忽略了格式无效的世界标记。")
            continue
        state.flags[key] = update.value.strip()[:300]

    for key in delta.flags_remove:
        if key in state.flags:
            state.flags.pop(key, None)

    state.npc_presence = resolve_npc_presence(world, state.day_index, state.minute_of_day)
    state.turn_index = max(0, turn_index)
    state.explored_location_ids = list(dict.fromkeys(state.explored_location_ids))[-200:]
    state.events = state.events[-MAX_WORLD_EVENTS:]
    retained_event_ids = {event.id for event in state.events}
    for event in state.events:
        event.caused_by_event_ids = [
            event_id for event_id in event.caused_by_event_ids
            if event_id in retained_event_ids
        ]
    state.npc_memories = [
        memory for memory in state.npc_memories
        if memory.source_event_id in retained_event_ids
    ][-MAX_NPC_MEMORIES:]
    for goal in state.npc_goals:
        if goal.last_event_id and goal.last_event_id not in retained_event_ids:
            goal.last_event_id = ""
    for task in state.tasks:
        task.related_event_ids = [
            event_id for event_id in task.related_event_ids
            if event_id in retained_event_ids
        ]
    state.npc_goals = state.npc_goals[-100:]
    state.tasks = state.tasks[-MAX_WORLD_TASKS:]
    state.schema_version = 4
    state.inventory = state.inventory[:MAX_INVENTORY_ITEMS]
    if len(state.flags) > MAX_WORLD_FLAGS:
        state.flags = dict(list(state.flags.items())[-MAX_WORLD_FLAGS:])
    return state, warnings[:30]


def build_fallback_state_delta(request: GameTurnRequest) -> StateDelta:
    action = request.player_action.strip()[:180]
    turn_index = request.world_state.turn_index + 1
    speaker_id = _character_id_by_name(request.world, request.world.protagonist_name)
    known_by = [speaker_id] if speaker_id else []
    participants = [speaker_id] if speaker_id else []

    score_delta = 0
    label = "关系尚未明确"
    if any(word in action for word in ("相信", "帮助", "保护", "陪伴", "支持")):
        score_delta = 2
        label = "信任有所增加"
    elif any(word in action for word in ("拒绝", "威胁", "欺骗", "攻击")):
        score_delta = -2
        label = "关系出现裂痕"

    event_id = f"player-action-{turn_index}"
    elapsed = 60 if any(word in action for word in ("等待", "休息", "睡觉", "睡眠", "过夜")) else (
        45 if any(word in action for word in ("前往", "赶往", "离开", "旅行", "出发")) else 15
    )
    npc_interactions: list[dict] = []
    if any(word in action for word in ("等待", "观察", "旁听", "偷听")):
        presence_by_location: dict[str, list] = {}
        for presence in request.world_state.npc_presence:
            presence_by_location.setdefault(presence.location_id, []).append(presence)
        co_present = [
            (location_id, members)
            for location_id, members in sorted(presence_by_location.items())
            if len(members) >= 2
        ]
        if co_present:
            location_id, members = co_present[0]
            actor_presence, target_presence = members[0], members[1]
            characters_by_id = {
                character.id: character for character in request.world.world_bible.characters
            }
            actor = characters_by_id.get(actor_presence.character_id)
            target = characters_by_id.get(target_presence.character_id)
            if actor and target:
                known_event = next(
                    (
                        event for event in reversed(request.world_state.events)
                        if actor.id in event.known_by_character_ids
                        or target.id in event.known_by_character_ids
                    ),
                    None,
                )
                summary = (
                    f"{actor.name}向{target.name}提起此前的事件，两人开始交换看法。"
                    if known_event
                    else f"{actor.name}与{target.name}就当前工作交换了意见。"
                )
                npc_interactions.append({
                    "id": f"fallback-interaction-{turn_index}",
                    "actor_character_id": actor.id,
                    "target_character_id": target.id,
                    "location_id": location_id,
                    "interaction_type": "conversation",
                    "summary": summary,
                    "caused_by_event_ids": [known_event.id] if known_event else [],
                    "importance": 1,
                })

    return StateDelta(
        time_advance_minutes=elapsed,
        npc_interactions=npc_interactions,
        events=[
            {
                "id": event_id,
                "summary": f"玩家行动：{action}",
                "location_id": request.world_state.current_location_id,
                "participant_character_ids": participants,
                "known_by_character_ids": known_by,
                "importance": 2,
            }
        ],
        npc_memories=[
            {
                "character_id": speaker_id,
                "content": f"我记得玩家在第 {turn_index} 回合的行动：{action}",
                "source_event_id": event_id,
                "importance": 2,
            }
        ] if speaker_id else [],
        relationship_changes=[
            {
                "character_id": speaker_id,
                "score_delta": score_delta,
                "label": label,
                "note": "根据玩家本轮行动更新的演示关系状态。",
            }
        ] if speaker_id and score_delta else [],
    )
