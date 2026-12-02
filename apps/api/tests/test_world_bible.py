import pytest

from app.schemas import (
    Choice,
    WorldCompileRequest,
    WorldDefinition,
    WorldRule,
    WorldBible,
    WorldFaction,
    CharacterProfile,
)
from app.services.world_compiler import build_fallback_world, normalize_world


def make_legacy_world() -> dict:
    return {
        "id": "legacy-world",
        "title": "旧存档世界",
        "tagline": "旧版本保存的数据。",
        "premise": "用于验证兼容性。",
        "setting": "一个旧版本创建的世界。",
        "protagonist_name": "莉雅",
        "protagonist_role": "引路人",
        "opening_narration": "故事开始。",
        "opening_line": "你好。",
        "choices": [{"id": "go", "label": "继续", "intent": "investigate"}],
    }


def test_legacy_world_without_world_bible_remains_readable() -> None:
    world = WorldDefinition.model_validate(make_legacy_world())
    assert world.world_bible.central_premise == ""
    assert world.world_bible.characters == []
    assert world.world_bible.rules == []


def test_fallback_world_has_a_reviewable_world_bible() -> None:
    world = build_fallback_world(
        WorldCompileRequest(
            prompt="一个记忆可以被买卖的海港城市",
            source_text="",
            source_name="",
        )
    )
    bible = world.world_bible
    assert bible.central_premise == world.premise
    assert len(world.choices) == 3
    assert any(character.name == world.protagonist_name for character in bible.characters)
    assert bible.locations
    assert bible.story_hooks
    assert bible.unresolved_questions
    assert bible.locations[0].provenance.source_kind == "inference"


def test_normalizer_repairs_missing_sections_and_duplicate_ids() -> None:
    world = WorldDefinition(
        id="normalize-test",
        title="  测试世界  ",
        tagline="",
        premise="一个待构筑的世界。",
        setting="初始设定。",
        protagonist_name="莉雅",
        protagonist_role="引路人",
        opening_narration="",
        opening_line="",
        choices=[
            Choice(id="duplicate", label="选择一"),
            Choice(id="duplicate", label="选择二"),
            Choice(id="", label="选择三"),
        ],
        world_bible=WorldBible(
            rules=[
                WorldRule(id="same-rule", title="规则一", description="第一条规则。"),
                WorldRule(id="same-rule", title="规则二", description="第二条规则。"),
            ]
        ),
    )

    normalized = normalize_world(world)
    assert normalized.title == "测试世界"
    assert normalized.tagline
    assert normalized.opening_line
    assert len(normalized.choices) == 3
    assert len({choice.id for choice in normalized.choices}) == 3
    assert len({rule.id for rule in normalized.world_bible.rules}) == 2
    assert normalized.world_bible.characters[0].name == "莉雅"
    assert normalized.world_bible.locations
    assert normalized.world_bible.story_hooks
    assert not any("世界规则" in item for item in normalized.world_bible.unresolved_questions)


def test_world_bible_keeps_provenance_distinctions() -> None:
    world = build_fallback_world(
        WorldCompileRequest(prompt="一个有漂浮岛屿的世界")
    )
    protagonist = next(
        character for character in world.world_bible.characters
        if character.name == world.protagonist_name
    )
    assert protagonist.provenance.source_kind == "creative_addition"
    assert world.world_bible.locations[0].provenance.source_kind == "inference"



def test_unverifiable_source_fact_is_downgraded_to_inference() -> None:
    from app.schemas import CharacterProfile, Provenance

    world = WorldDefinition(
        id="provenance-test",
        title="来源核验测试",
        tagline="测试",
        premise="测试设定",
        setting="测试背景",
        protagonist_name="莉雅",
        protagonist_role="引路人",
        opening_narration="开始",
        opening_line="你好",
        choices=[],
        world_bible=WorldBible(
            characters=[
                CharacterProfile(
                    id="lyra",
                    name="莉雅",
                    role="引路人",
                    provenance=Provenance(
                        source_kind="source_fact",
                        source_excerpt="这段文字并不存在于原文",
                    ),
                )
            ]
        ),
    )

    normalized = normalize_world(world, source_text="原文只有另一段内容。")
    assert normalized.world_bible.characters[0].provenance.source_kind == "inference"
    assert "未能在导入原文中核验" in normalized.world_bible.characters[0].provenance.note


def test_verified_source_fact_keeps_its_excerpt() -> None:
    from app.schemas import CharacterProfile, Provenance

    source = "莉雅是星海档案馆的见习馆员。"
    world = WorldDefinition(
        id="verified-provenance-test",
        title="来源核验测试",
        tagline="测试",
        premise="测试设定",
        setting="测试背景",
        protagonist_name="莉雅",
        protagonist_role="见习馆员",
        opening_narration="开始",
        opening_line="你好",
        choices=[],
        world_bible=WorldBible(
            characters=[
                CharacterProfile(
                    id="lyra",
                    name="莉雅",
                    role="见习馆员",
                    provenance=Provenance(
                        source_kind="source_fact",
                        source_excerpt=source,
                    ),
                )
            ]
        ),
    )

    normalized = normalize_world(world, source_text=source)
    assert normalized.world_bible.characters[0].provenance.source_kind == "source_fact"


def test_normalizer_drops_invalid_npc_schedule_entries_and_sorts_valid_entries() -> None:
    from app.schemas import NPCScheduleEntry

    world = build_fallback_world(WorldCompileRequest(prompt="一座海港城市"))
    character = world.world_bible.characters[0]
    location_id = world.world_bible.locations[0].id
    character.daily_schedule = [
        NPCScheduleEntry(id="late", start_minute=900, end_minute=1100,
                         location_id=location_id, activity="夜间巡逻"),
        NPCScheduleEntry(id="bad-location", start_minute=300, end_minute=400,
                         location_id="not-a-place", activity="无效活动"),
        NPCScheduleEntry(id="bad-window", start_minute=600, end_minute=500,
                         location_id=location_id, activity="无效时间"),
        NPCScheduleEntry(id="morning", start_minute=300, end_minute=500,
                         location_id=location_id, activity="整理资料"),
    ]
    normalized = normalize_world(world)
    entries = normalized.world_bible.characters[0].daily_schedule
    assert [entry.id for entry in entries] == ["morning", "late"]


def test_normalizer_keeps_only_valid_unique_character_faction_affiliations() -> None:
    world = WorldDefinition(
        id="faction-normalize-test",
        title="势力归属测试",
        tagline="测试",
        premise="测试设定",
        setting="测试背景",
        protagonist_name="莉雅",
        protagonist_role="引路人",
        opening_narration="开始",
        opening_line="你好",
        choices=[],
        world_bible=WorldBible(
            factions=[
                WorldFaction(id="archive-guild", name="档案馆协会", goal="保护档案。")
            ],
            characters=[
                CharacterProfile(
                    id="lyra",
                    name="莉雅",
                    faction_ids=["archive-guild", "missing-faction", "archive-guild"],
                )
            ],
        ),
    )
    normalized = normalize_world(world)
    assert normalized.world_bible.characters[0].faction_ids == ["archive-guild"]


def test_world_mechanics_are_validated_and_invalid_rules_are_disabled() -> None:
    world = build_fallback_world(WorldCompileRequest(prompt="一个校园恋爱世界"))
    world.world_bible.mechanics = {
        "version": 1,
        "attributes": {"affinity": {"label": "好感", "kind": "integer", "default": 0, "minimum": -100, "maximum": 100}},
        "actions": {"talk": {"label": "交谈", "success_percent": 100, "minutes": 10}},
    }
    normalized = normalize_world(world)
    assert normalized.world_bible.mechanics["actions"]["talk"]["label"] == "交谈"

    world.world_bible.mechanics = {
        "version": 1,
        "attributes": {"affinity": {"label": "好感", "kind": "integer", "default": 0, "minimum": -100, "maximum": 100}},
        "actions": {"talk": {"label": "交谈", "costs": [{"attribute": "missing", "op": "add", "value": -1}]}},
    }
    normalized = normalize_world(world)
    assert normalized.world_bible.mechanics == {}
    assert any("通用行动规则" in item for item in normalized.world_bible.unresolved_questions)


def test_story_outcomes_require_two_distinct_existing_owner_qualified_goals() -> None:
    from pydantic import ValidationError
    from app.schemas import NPCGoalDefinition, StoryOutcomeDefinition, StoryOutcomeGoalRequirement

    characters = [
        CharacterProfile(
            id="mira", name="米拉",
            goals=[NPCGoalDefinition(id="g1", title="找回档案", description="找回失落档案")],
        ),
        CharacterProfile(
            id="ivy", name="艾薇",
            goals=[NPCGoalDefinition(id="g3", title="保护证人", description="保护关键证人")],
        ),
    ]
    outcome = StoryOutcomeDefinition(
        id="ending-mixed", kind="ending", title="两线交汇",
        description="两条独立目标线形成最终结果。",
        required_goal_outcomes=[
            StoryOutcomeGoalRequirement(character_id="mira", goal_id="g1", outcome="completed"),
            StoryOutcomeGoalRequirement(character_id="ivy", goal_id="g3", outcome="abandoned"),
        ],
    )
    bible = WorldBible(characters=characters, story_outcomes=[outcome])
    assert bible.story_outcomes[0].required_goal_outcomes[1].outcome == "abandoned"

    with pytest.raises(ValidationError):
        StoryOutcomeDefinition(
            id="single-goal", kind="ending", title="单目标结局",
            description="不能由一个局部目标决定世界结局。",
            required_goal_outcomes=[
                StoryOutcomeGoalRequirement(character_id="mira", goal_id="g1", outcome="completed")
            ],
        )
    with pytest.raises(ValidationError):
        WorldBible(characters=characters, story_outcomes=[
            StoryOutcomeDefinition(
                id="unknown-goal", kind="ending", title="无效引用",
                description="引用不存在的目标。",
                required_goal_outcomes=[
                    StoryOutcomeGoalRequirement(character_id="mira", goal_id="missing", outcome="completed"),
                    StoryOutcomeGoalRequirement(character_id="ivy", goal_id="g3", outcome="abandoned"),
                ],
            )
        ])
