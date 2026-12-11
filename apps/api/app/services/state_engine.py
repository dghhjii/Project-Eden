from __future__ import annotations

from app.schemas import (
    FactionStateRecord,
    GameTurnRequest,
    NPCGoalRecord,
    NPCMemoryRecord,
    StateDelta,
    StoryTurn,
    WorldDefinition,
    WorldEventRecord,
    WorldState,
)
# Preserve existing import paths for the shared state helpers and constants.
from app.services.state_transition import (
    CURRENT_WORLD_STATE_SCHEMA_VERSION,
    MAX_INVENTORY_ITEMS,
    MAX_NPC_MEMORIES,
    MAX_WORLD_EVENTS,
    MAX_WORLD_FLAGS,
    MAX_WORLD_TASKS,
    StateTransitionService,
    _character_id_by_name,
    _ensure_entity_attributes,
    _format_world_time,
    _resolve_causal_event_ids,
    _safe_id,
    _validated_rule_package,
    migrate_world_state,
    resolve_npc_presence,
)


def _initial_npc_goal_records(world: WorldDefinition) -> list[NPCGoalRecord]:
    return [
        NPCGoalRecord(character_id=character.id, goal_id=goal.id)
        for character in world.world_bible.characters
        for goal in character.goals
    ]


def _initial_faction_state_records(world: WorldDefinition) -> list[FactionStateRecord]:
    members_by_faction = {
        faction.id: [
            character.id
            for character in world.world_bible.characters
            if faction.id in character.faction_ids
        ]
        for faction in world.world_bible.factions
    }
    return [
        FactionStateRecord(
            faction_id=faction.id,
            member_character_ids=members_by_faction[faction.id],
            influence=50,
            cohesion=50,
            resource_levels={resource: 50 for resource in faction.resources},
        )
        for faction in world.world_bible.factions
    ]


def create_initial_world_state(
    world: WorldDefinition,
    opening_turn: StoryTurn | None = None,
) -> WorldState:
    from app.services.oae_organization import policies as validate_oae_policies
    validate_oae_policies(world)
    from app.services.npl3_mechanism import validate_definitions
    validate_definitions(world)
    from app.services.wcs_pipeline import validate_opening
    validate_opening(world)
    first_location_id = world.opening_location_id or (
        world.world_bible.locations[0].id if world.world_bible.locations else None
    )
    state = WorldState(
        schema_version=CURRENT_WORLD_STATE_SCHEMA_VERSION,
        npc_goals=_initial_npc_goal_records(world),
        faction_states=_initial_faction_state_records(world),
        day_index=1,
        minute_of_day=480,
        world_time=_format_world_time(1, 480),
        npc_presence=resolve_npc_presence(world, 1, 480),
        current_location_id=first_location_id,
        explored_location_ids=[first_location_id] if first_location_id else [],
    )

    package = _validated_rule_package(world)
    if package is not None:
        _ensure_entity_attributes(state, world, package)
    from app.services.wcr_construction import apply_initial_accounts
    apply_initial_accounts(world,state)

    from app.services.ame_market import initialize as initialize_markets
    initialize_markets(world,state)
    from app.services.urs_rights import initialize as initialize_rights
    initialize_rights(world, state)
    from app.services.wcs_pipeline import apply_initial_relations
    apply_initial_relations(world,state)

    if opening_turn is None:
        return state

    speaker_id = _character_id_by_name(world, opening_turn.speaker_name)
    participant_ids = list(world.opening_present_ids) if world.opening_location_id else ([speaker_id] if speaker_id else [])
    known_by_ids = list(participant_ids)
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
    allow_npc_relationship_changes: bool = False,
) -> tuple[WorldState, list[str]]:
    """Compatibility facade for the authoritative state-transition service."""
    return StateTransitionService.apply_legacy_delta(
        world, current_state, delta, turn_index,
        allow_npc_relationship_changes=allow_npc_relationship_changes,
    )


def build_fallback_state_delta(request: GameTurnRequest) -> StateDelta:
    action = request.player_action.strip()[:180]
    turn_index = request.world_state.turn_index + 1
    speaker_id = _character_id_by_name(request.world, request.world.protagonist_name)
    known_by = [speaker_id] if speaker_id else []
    participants = [speaker_id] if speaker_id else []

    # The deterministic fallback has no resolved distinct player-relation target.
    # The protagonist's speaker ID is not an NPC relationship target.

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
        relationship_changes=[],
    )
