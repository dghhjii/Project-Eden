import json
import logging
import re
from typing import Any

from app.schemas import (
    SimulationDecisionRecord,
    WorldDefinition,
    WorldState,
)
from app.services.jev_client import JevClient

logger = logging.getLogger(__name__)

MAX_DECISIONS_PER_CYCLE = 60
MAX_FACTION_DECISIONS = 30
MAX_ENTITY_EVENTS = 2


def _safe_key(value: str) -> str:
    return re.sub(r"[^a-zA-Z0-9_-]+", "_", value).strip("_")[:48]


def _known_events(state: WorldState, character_id: str) -> list[dict[str, Any]]:
    events = [
        event for event in state.events
        if character_id in event.known_by_character_ids
    ]
    events.sort(
        key=lambda event: (event.importance, event.day_index, event.minute_of_day, event.turn_index),
        reverse=True,
    )
    return [
        {
            "id": event.id,
            "summary": event.summary[:160],
            "importance": event.importance,
            "world_time": event.world_time,
        }
        for event in events[:MAX_ENTITY_EVENTS]
    ]


def build_social_decision_batch(
    world: WorldDefinition,
    state: WorldState,
) -> tuple[dict[str, Any], dict[str, dict[str, Any]], dict[str, dict[str, Any]]]:
    """Build one compact, evidence-scoped JEV question per eligible NPC / faction."""
    characters = {item.id: item for item in world.world_bible.characters}
    faction_definitions = {item.id: item for item in world.world_bible.factions}
    faction_states = {item.faction_id: item for item in state.faction_states}
    entities: dict[str, Any] = {}
    questions: dict[str, dict[str, Any]] = {}
    metadata: dict[str, dict[str, Any]] = {}

    faction_items: list[tuple[str, dict[str, Any], dict[str, Any]]] = []
    for faction_id, faction in faction_definitions.items():
        faction_state = faction_states.get(faction_id)
        if faction_state is None or not faction_state.member_character_ids:
            continue
        member_ids = [
            character_id for character_id in faction_state.member_character_ids
            if character_id in characters
        ]
        if not member_ids:
            continue
        leader_id = next(
            (
                character_id for character_id in member_ids
                if faction.leader.strip() in {character_id, characters[character_id].name}
            ),
            None,
        )
        if leader_id:
            member_ids = [leader_id] + [item for item in member_ids if item != leader_id]
        member_knowledge = {
            character_id: _known_events(state, character_id)
            for character_id in member_ids[:2]
        }
        source_ids = list(dict.fromkeys(
            event["id"]
            for events in member_knowledge.values()
            for event in events
        ))[:8]
        entity_key = "faction:" + faction_id
        entities[entity_key] = {
            "name": faction.name,
            "goal": faction.goal[:220],
            "methods": faction.methods[:160],
            "members": [characters[item].name for item in member_ids[:6]],
            "member_knowledge": member_knowledge,
            "influence": faction_state.influence,
            "cohesion": faction_state.cohesion,
            "resources": faction_state.resource_levels,
            "relations": [
                {
                    "other_faction_id": relation.faction_b_id
                    if relation.faction_a_id == faction_id else relation.faction_a_id,
                    "score": relation.score,
                    "label": relation.label,
                }
                for relation in state.faction_relations
                if faction_id in {relation.faction_a_id, relation.faction_b_id}
            ][:4],
        }
        key = "faction_" + _safe_key(faction_id)
        faction_items.append((
            key,
            {
                "type": "choice",
                "instructions": (
                    f"只根据 state.entities['{entity_key}'] 中该势力成员实际知晓的信息，"
                    "判断其当前最可能采取的组织策略。member_knowledge 是分角色的知识，不得假定全体成员共享所有信息。"
                    "这是概率倾向，不代表行动已经发生。"
                ),
                "criteria": {
                    "maintain_status_quo": "维持现状，暂不采取新的组织行动",
                    "diplomacy": "通过谈判、结盟或改善关系处理局势",
                    "trade": "优先开展交易、资源交换或经济合作",
                    "intelligence": "优先收集情报、观察其他势力",
                    "mobilization": "动员成员、加强内部准备或防御",
                    "internal_reform": "调整组织内部制度、分工或资源配置",
                    "conflict": "采取对抗性策略，争夺利益或施加压力",
                },
            },
            {"entity_type": "faction", "entity_id": faction_id, "decision_type": "faction_strategy", "source_event_ids": source_ids},
        ))

    npc_items: list[tuple[str, int, dict[str, Any], dict[str, Any]]] = []
    for character in world.world_bible.characters:
        if character.simulation_tier != "supporting" or character.name == world.protagonist_name:
            continue
        known_events = _known_events(state, character.id)
        goals = [
            goal for goal in state.npc_goals
            if goal.character_id == character.id and goal.status in {"active", "suspended"}
        ]
        if not known_events and not goals:
            continue
        goal_definitions = {goal.id: goal for goal in character.goals}
        own_goals = [
            {
                "goal_id": goal.goal_id,
                "title": goal_definitions[goal.goal_id].title,
                "description": goal_definitions[goal.goal_id].description[:160],
                "status": goal.status,
                "progress": goal.progress,
                "current_step": goal.current_step,
            }
            for goal in goals if goal.goal_id in goal_definitions
        ][:2]
        entity_key = "npc:" + character.id
        entities[entity_key] = {
            "name": character.name,
            "role": character.role[:100],
            "personality": character.personality[:4],
            "motivation": character.motivation[:160],
            "faction_ids": character.faction_ids,
            "known_events": known_events,
            "own_goals": own_goals,
        }
        key = "npc_" + _safe_key(character.id)
        priority = max((event["importance"] for event in known_events), default=0) * 10
        priority += max((goal.priority for goal in character.goals), default=0) * 3
        npc_items.append((
            key,
            priority,
            {
                "type": "choice",
                "instructions": (
                    f"只根据 state.entities['{entity_key}'] 中该人物自己知道的事件和目标，"
                    "判断此人当前最合理的行为倾向。不要使用其他人物的私人信息；所选倾向不是已发生的行动。"
                ),
                "criteria": {
                    "continue_routine": "继续当前日常安排，不主动改变局势",
                    "advance_goal": "在现有能力和已知信息范围内推进自己的长期目标",
                    "seek_information": "针对自己已知的事件进一步调查或收集信息",
                    "strengthen_relationship": "尝试改善与已认识人物的关系",
                    "support_faction": "在自身职责和已知信息范围内支持所属势力",
                    "avoid_risk": "暂时回避风险，保护自身利益或安全",
                },
            },
            {"entity_type": "npc", "entity_id": character.id, "decision_type": "npc_intent", "source_event_ids": [event["id"] for event in known_events][:8]},
        ))

    faction_items.sort(key=lambda item: item[0])
    faction_offset = ((state.day_index - 1) * MAX_FACTION_DECISIONS) % max(1, len(faction_items))
    rotated_factions = faction_items[faction_offset:] + faction_items[:faction_offset]
    selected_factions = rotated_factions[:MAX_FACTION_DECISIONS]
    questions.update({key: question for key, question, _ in selected_factions})
    metadata.update({key: meta for key, _, meta in selected_factions})
    remaining = max(0, MAX_DECISIONS_PER_CYCLE - len(questions))
    if npc_items and remaining:
        npc_items.sort(key=lambda item: (-item[1], item[0]))
        offset = ((state.day_index - 1) * remaining) % len(npc_items)
        rotated = npc_items[offset:] + npc_items[:offset]
        for key, _, question, meta in rotated[:remaining]:
            questions[key] = question
            metadata[key] = meta

    payload = {
        "world": {
            "title": world.title,
            "genre": world.world_bible.genre,
            "era": world.world_bible.era,
            "tone": world.world_bible.tone,
        },
        "world_time": state.world_time,
        "day_index": state.day_index,
        "turn_index": state.turn_index,
        "entities": {
            entity_key: entities[entity_key]
            for entity_key in {
                ("faction:" if meta["entity_type"] == "faction" else "npc:") + meta["entity_id"]
                for meta in metadata.values()
            }
            if entity_key in entities
        },
        "decision_rules": [
            "所有答案只表示概率倾向，不是已经发生的事件。",
            "NPC 只能依据各自 known_events 和 own_goals 作判断。",
            "势力只能依据 member_knowledge 中成员各自掌握的信息作判断。",
            "没有足够依据时，优先选择维持现状或继续日常安排。",
        ],
    }
    while len(json.dumps(payload, ensure_ascii=False, separators=(",", ":"))) > 24_000 and questions:
        last_key = next(reversed(questions))
        removed_meta = metadata.pop(last_key)
        questions.pop(last_key)
        entity_prefix = "faction:" if removed_meta["entity_type"] == "faction" else "npc:"
        payload["entities"].pop(entity_prefix + removed_meta["entity_id"], None)
    return payload, questions, metadata


async def run_jev_social_simulation(
    world: WorldDefinition,
    previous_state: WorldState,
    next_state: WorldState,
    turn_index: int,
) -> tuple[WorldState, list[str]]:
    client = JevClient()
    if not client.configured:
        return next_state, []

    new_major_event = any(
        event.turn_index == turn_index and event.importance >= 4
        for event in next_state.events
    )
    daily_due = (
        next_state.day_index > previous_state.day_index
        and next_state.last_jev_evaluation_day < next_state.day_index
    )
    major_due = (
        new_major_event
        and (
            next_state.last_jev_evaluation_turn == 0
            or turn_index - next_state.last_jev_evaluation_turn >= 3
        )
    )
    if not daily_due and not major_due:
        return next_state, []

    state = next_state.model_copy(deep=True)
    payload, questions, metadata = build_social_decision_batch(world, state)
    state.last_jev_evaluation_day = state.day_index
    state.last_jev_evaluation_turn = turn_index
    if not questions:
        state.schema_version = 8
        return state, []

    try:
        result = await client.evaluate(payload, questions)
    except Exception as error:
        logger.warning("JEV social simulation skipped (%s)", type(error).__name__)
        state.schema_version = 8
        return state, ["JEV 背景决策暂不可用，本回合剧情和存档不受影响。"]

    decisions: list[SimulationDecisionRecord] = []
    for key, meta in metadata.items():
        answer = result.answers.get(key, {})
        selected = answer.get("choice")
        if not isinstance(selected, str) or not selected:
            continue
        raw_probabilities = answer.get("probabilities") or {}
        probabilities: dict[str, float] = {}
        if isinstance(raw_probabilities, dict):
            for option, value in raw_probabilities.items():
                if isinstance(value, (int, float)) and not isinstance(value, bool):
                    probabilities[str(option)[:64]] = min(1.0, max(0.0, float(value)))
        confidence = answer.get("confidence")
        if not isinstance(confidence, (int, float)) or isinstance(confidence, bool):
            confidence = probabilities.get(selected, 0.0)
        confidence = min(1.0, max(0.0, float(confidence)))
        entity_id = meta["entity_id"]
        decisions.append(SimulationDecisionRecord(
            id=f"jev-{turn_index}-{meta['entity_type']}-{_safe_key(entity_id)}"[:96],
            entity_type=meta["entity_type"],
            entity_id=entity_id,
            decision_type=meta["decision_type"],
            selected_option=selected[:64],
            confidence=confidence,
            probabilities=probabilities,
            source_event_ids=meta["source_event_ids"],
            evaluated_day=state.day_index,
            evaluated_turn=turn_index,
        ))

    state.simulation_decisions.extend(decisions)
    state.simulation_decisions = state.simulation_decisions[-300:]
    state.schema_version = 8
    return state, []
