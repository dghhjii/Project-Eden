from app.schemas import (
    CharacterProfile,
    SceneCharacterPlan,
    ScenePlan,
    StoryTurn,
    WorldDefinition,
    WorldLocation,
    WorldState,
    WorldBible,
)
from app.services.scene_director import normalize_scene_plan


def make_world() -> WorldDefinition:
    return WorldDefinition(
        id="scene-world",
        title="星海档案馆",
        tagline="场景导演测试",
        premise="测试世界",
        setting="夜晚的档案馆。",
        protagonist_name="莉雅",
        protagonist_role="引路人",
        opening_narration="灯光亮起。",
        opening_line="你来了。",
        choices=[],
        world_bible=WorldBible(
            locations=[
                WorldLocation(id="harbor", name="港口", description="海边。"),
                WorldLocation(id="archive", name="档案馆", description="藏书之地。"),
            ],
            characters=[
                CharacterProfile(id="lyra", name="莉雅", role="引路人"),
                CharacterProfile(id="mira", name="米拉", role="档案员"),
            ],
        ),
    )


def make_turn(scene: ScenePlan) -> StoryTurn:
    return StoryTurn(
        chapter="第一章",
        narration="档案室里传来脚步声。",
        speaker_name="莉雅",
        speaker_role="引路人",
        dialogue="有人来了。",
        choices=[],
        scene=scene,
    )


def test_scene_director_rejects_unknown_ids_and_keeps_speaker_visible() -> None:
    world = make_world()
    state = WorldState(current_location_id="harbor")
    turn = make_turn(
        ScenePlan(
            background_location_id="unknown-place",
            mood="tension",
            transition="dissolve",
            characters=[
                SceneCharacterPlan(character_id="unknown-person", slot="left"),
                SceneCharacterPlan(character_id="mira", slot="center"),
                SceneCharacterPlan(character_id="lyra", slot="center"),
            ],
        )
    )

    normalized = normalize_scene_plan(world, state, turn)

    assert normalized.scene.background_location_id == "harbor"
    assert normalized.scene.mood == "tension"
    assert normalized.scene.transition == "dissolve"
    assert {item.character_id for item in normalized.scene.characters} == {"mira", "lyra"}
    assert len({item.slot for item in normalized.scene.characters}) == 2
    speaker = next(item for item in normalized.scene.characters if item.character_id == "lyra")
    assert speaker.emphasis is True


def test_scene_director_uses_first_location_and_adds_speaker_when_missing() -> None:
    world = make_world()
    turn = make_turn(ScenePlan(characters=[]))

    normalized = normalize_scene_plan(world, WorldState(), turn)

    assert normalized.scene.background_location_id == "harbor"
    assert len(normalized.scene.characters) == 1
    assert normalized.scene.characters[0].character_id == "lyra"
    assert normalized.scene.characters[0].slot == "center"
    assert normalized.scene.characters[0].emphasis is True


def test_scene_director_keeps_only_three_valid_stage_characters() -> None:
    world = make_world()
    world.world_bible.characters.extend([
        CharacterProfile(id="noah", name="诺亚"),
        CharacterProfile(id="sora", name="空"),
    ])
    scene = ScenePlan(
        characters=[
            SceneCharacterPlan(character_id="lyra", slot="left"),
            SceneCharacterPlan(character_id="mira", slot="center"),
            SceneCharacterPlan(character_id="noah", slot="right"),
        ]
    )

    normalized = normalize_scene_plan(world, WorldState(), make_turn(scene))

    assert len(normalized.scene.characters) == 3
    assert all(item.character_id in {"lyra", "mira", "noah"} for item in normalized.scene.characters)


def test_scene_director_excludes_scheduled_npc_at_another_location() -> None:
    from app.schemas import NPCScheduleEntry, NPCPresenceRecord

    world = make_world()
    lyra = next(item for item in world.world_bible.characters if item.id == "lyra")
    lyra.daily_schedule = [
        NPCScheduleEntry(id="archive-shift", start_minute=480, end_minute=1080,
                         location_id="archive", activity="整理档案")
    ]
    state = WorldState(
        current_location_id="harbor",
        npc_presence=[
            NPCPresenceRecord(character_id="lyra", location_id="archive", activity="整理档案")
        ],
    )
    turn = make_turn(ScenePlan(
        background_location_id="harbor",
        characters=[SceneCharacterPlan(character_id="lyra", slot="center", emphasis=True)],
    ))
    normalized = normalize_scene_plan(world, state, turn)
    assert all(item.character_id != "lyra" for item in normalized.scene.characters)


def test_scene_director_supports_five_distinct_visible_roles_and_prioritizes_speaker():
    world = make_world()
    world.world_bible.characters.extend([
        CharacterProfile(id=f"npc_{i}", name=f"角色{i}") for i in range(4)
    ])
    slots = ("far_left", "left", "center", "right", "far_right")
    proposed = ScenePlan(characters=[
        SceneCharacterPlan(character_id=key, slot=slot)
        for key, slot in zip(("mira", "npc_0", "npc_1", "npc_2", "npc_3"), slots)
    ])
    normalized = normalize_scene_plan(world, WorldState(), make_turn(proposed))
    assert len(normalized.scene.characters) == 5
    assert len({p.slot for p in normalized.scene.characters}) == 5
    assert len({p.character_id for p in normalized.scene.characters}) == 5
    assert next(p for p in normalized.scene.characters if p.character_id == "lyra").emphasis
    assert len(proposed.characters) == 5
    assert all(p.character_id != "lyra" for p in proposed.characters)
