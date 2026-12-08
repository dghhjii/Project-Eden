from __future__ import annotations

from app.schemas import (
    SceneCharacterPlan,
    ScenePlan,
    StoryTurn,
    WorldDefinition,
    WorldState,
)


def normalize_scene_plan(
    world: WorldDefinition,
    world_state: WorldState,
    turn: StoryTurn,
) -> StoryTurn:
    """Restrict model-produced stage instructions to known world locations and characters."""
    valid_location_ids = {
        location.id for location in world.world_bible.locations if location.id
    }
    valid_characters = {
        character.id: character
        for character in world.world_bible.characters
        if character.id
    }

    proposed = turn.scene
    background_id = proposed.background_location_id
    if background_id not in valid_location_ids:
        background_id = (
            world_state.current_location_id
            if world_state.current_location_id in valid_location_ids
            else None
        )
    if background_id is None and world.world_bible.locations:
        background_id = world.world_bible.locations[0].id or None

    characters: list[SceneCharacterPlan] = []
    used_slots: set[str] = set()
    used_ids: set[str] = set()
    presence_by_character = {
        item.character_id: item.location_id for item in world_state.npc_presence
    }
    scheduled_character_ids = {
        character.id for character in world.world_bible.characters if character.daily_schedule
    }
    for item in proposed.characters:
        if item.character_id not in valid_characters:
            continue
        if item.character_id in scheduled_character_ids and presence_by_character.get(item.character_id) != background_id:
            continue
        if item.character_id in used_ids or item.slot in used_slots:
            continue
        characters.append(item)
        used_ids.add(item.character_id)
        used_slots.add(item.slot)

    speaker = next(
        (
            character
            for character in world.world_bible.characters
            if character.name == turn.speaker_name and character.id
        ),
        None,
    )
    speaker_is_present = bool(
        speaker and (
            not speaker.daily_schedule
            or presence_by_character.get(speaker.id) == background_id
        )
    )
    if speaker is not None and speaker_is_present:
        existing_index = next(
            (index for index, item in enumerate(characters) if item.character_id == speaker.id),
            None,
        )
        if existing_index is not None:
            current = characters[existing_index]
            characters[existing_index] = current.model_copy(update={"emphasis": True})
        else:
            if len(characters) >= 5:
                replace_index = next(
                    (
                        index for index in range(len(characters) - 1, -1, -1)
                        if not characters[index].emphasis
                    ),
                    len(characters) - 1,
                )
                used_slots.discard(characters[replace_index].slot)
                characters.pop(replace_index)
            slot = next(
                (candidate for candidate in ("center", "right", "left", "far_right", "far_left") if candidate not in used_slots),
                "center",
            )
            characters.append(
                SceneCharacterPlan(
                    character_id=speaker.id,
                    slot=slot,
                    expression="neutral",
                    emphasis=True,
                )
            )

    normalized = ScenePlan(
        background_location_id=background_id,
        mood=proposed.mood,
        transition=proposed.transition,
        characters=characters[:5],
    )
    return turn.model_copy(update={"scene": normalized})
