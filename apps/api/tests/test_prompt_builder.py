from app.schemas import Choice, GameTurnRequest, NPCMemoryRecord, WorldCompileRequest, WorldDefinition
from app.services.llm_client import cache_metrics_from_usage, parse_json_content
from app.services.prompt_builder import (
    STORY_DIRECTOR_SYSTEM_PROMPT,
    WORLD_COMPILER_SYSTEM_PROMPT,
    build_story_messages,
    build_world_messages,
)


def make_request(action: str) -> GameTurnRequest:
    world = WorldDefinition(
        id="world-test",
        title="星海档案馆",
        tagline="测试世界",
        premise="一个测试用世界",
        setting="固定世界设定",
        protagonist_name="莉雅",
        protagonist_role="馆员",
        opening_narration="星图亮起。",
        opening_line="你看见了吗？",
        choices=[Choice(id="a", label="观察", intent="observe")],
    )
    return GameTurnRequest(world=world, history=["走进档案室"], player_action=action)


def test_story_prompt_keeps_stable_prefix_before_dynamic_turn() -> None:
    first = build_story_messages(make_request("观察星图"))
    second = build_story_messages(make_request("询问莉雅"))
    assert first[0]["content"] == STORY_DIRECTOR_SYSTEM_PROMPT
    assert first[0] == second[0]
    assert first[1] == second[1]
    assert first[2] == second[2]
    assert first[3] == second[3]
    assert first[4] != second[4]


def test_history_is_bounded_to_six_actions() -> None:
    request = make_request("继续")
    request.history = ["action-" + str(index) for index in range(10)]
    messages = build_story_messages(request)
    assert "action-3" not in messages[4]["content"]
    assert "action-4" in messages[4]["content"]
    assert "action-9" in messages[4]["content"]


def test_world_compiler_prompt_requires_source_provenance() -> None:
    request = WorldCompileRequest(
        prompt="一个记忆可以交易的城市",
        source_text="第一章：城中所有人都要登记记忆。",
        source_name="novel.md",
    )
    first = build_world_messages(request)
    second = build_world_messages(request)
    assert first == second
    assert first[0]["content"] == WORLD_COMPILER_SYSTEM_PROMPT
    assert "source_fact" in first[0]["content"]
    assert "creative_addition" in first[0]["content"]
    assert "第一章" in first[1]["content"]


def test_cache_usage_parser_reads_common_provider_shapes() -> None:
    metrics = cache_metrics_from_usage(
        {"prompt_tokens": 1000, "prompt_tokens_details": {"cached_tokens": 650}}
    )
    assert metrics["input_tokens"] == 1000
    assert metrics["cached_input_tokens"] == 650
    assert metrics["cache_hit_ratio"] == 0.65


def test_json_parser_accepts_fenced_json() -> None:
    parsed = parse_json_content('```json\n{"chapter":"one"}\n```')
    assert parsed["chapter"] == "one"



def test_world_state_is_dynamic_after_the_stable_world_prefix() -> None:
    request = make_request("观察星图")
    first = build_story_messages(request)
    request.world_state.world_time = "第二天清晨"
    request.world_state.turn_index = 4
    second = build_story_messages(request)

    assert first[0] == second[0]
    assert first[1] == second[1]
    assert first[2] != second[2]
    assert "第二天清晨" in second[2]["content"]
    assert second[4]["role"] == "user"
    assert "观察星图" in second[4]["content"]


def test_story_prompt_separates_npc_memories_by_character_owner() -> None:
    from app.schemas import CharacterProfile, WorldEventRecord
    request = make_request("询问莉雅")
    request.world.world_bible.characters = [CharacterProfile(id="lyra", name="莉雅")]
    request.world_state.turn_index = 1
    request.world_state.events = [WorldEventRecord(id="event-1", turn_index=1,
                                                  summary="打开档案", known_by_character_ids=["lyra"])]
    request.world_state.npc_memories = [
        NPCMemoryRecord(
            id="memory-lyra-1",
            character_id="lyra",
            content="莉雅亲眼看见玩家打开了档案。",
            source_event_id="event-1",
            turn_index=1,
            importance=4,
        )
    ]
    messages = build_story_messages(request)
    state_context = messages[2]["content"]

    assert "npc_memories_by_owner" in state_context
    assert '"character_id":"lyra"' in state_context
    assert "私人记忆" in state_context


def test_story_prompt_explains_offscreen_event_knowledge_boundaries() -> None:
    from app.schemas import GameTurnRequest, WorldDefinition, WorldState
    from app.services.prompt_builder import build_story_messages

    world = WorldDefinition(
        id="prompt-world", title="测试", tagline="测试", premise="测试", setting="测试",
        protagonist_name="莉雅", protagonist_role="引路人",
        opening_narration="开始", opening_line="你好", choices=[],
    )
    messages = build_story_messages(GameTurnRequest(
        world=world, world_state=WorldState(), player_action="等待"
    ))
    dynamic_state = messages[2]["content"]
    assert "offscreen_event_policy" in dynamic_state
    assert "known_by_character_ids" in dynamic_state


def test_story_prompt_defines_npc_interaction_and_causal_validation_contract() -> None:
    from app.schemas import NPCPresenceRecord

    request = make_request("等待并观察")
    request.world_state.npc_presence = [
        NPCPresenceRecord(character_id="lyra", location_id="archive", activity="整理档案"),
        NPCPresenceRecord(character_id="mira", location_id="archive", activity="复核记录"),
    ]
    messages = build_story_messages(request)
    assert "npc_interaction_policy" in messages[2]["content"]
    assert "caused_by_event_ids" in STORY_DIRECTOR_SYSTEM_PROMPT
    assert '"npc_interactions"' in STORY_DIRECTOR_SYSTEM_PROMPT
    assert "同一地点" in messages[2]["content"]


def test_recent_events_are_in_world_time_order_in_story_context() -> None:
    from app.schemas import WorldEventRecord

    request = make_request("继续")
    request.world_state.turn_index = 2
    request.world_state.minute_of_day = 600
    request.world_state.events = [
        WorldEventRecord(
            id="later-event", turn_index=2, summary="较晚发生的事件",
            day_index=1, minute_of_day=600,
        ),
        WorldEventRecord(
            id="earlier-event", turn_index=1, summary="较早发生的事件",
            day_index=1, minute_of_day=500,
        ),
    ]
    state_context = build_story_messages(request)[2]["content"]
    assert state_context.index("较早发生的事件") < state_context.index("较晚发生的事件")


def test_story_prompt_includes_goal_and_task_state_with_privacy_rules() -> None:
    from app.schemas import NPCGoalRecord, WorldTaskRecord

    request = make_request("继续调查")
    request.world_state.npc_goals = [
        NPCGoalRecord(character_id="lyra", goal_id="recover-map", progress=35,
                      current_step="核对索引", last_event_id="opening-scene")
    ]
    request.world_state.tasks = [
        WorldTaskRecord(id="verify-map", title="核验星图", owner_character_ids=["lyra"],
                        status="in_progress", progress=20,
                        related_event_ids=["opening-scene"])
    ]
    messages = build_story_messages(request)
    dynamic = messages[2]["content"]
    assert '"npc_goals_by_character"' in dynamic
    assert '"tasks"' in dynamic
    assert "goal_task_policy" in dynamic
    assert "所有 owner_character_ids 都必须知道" in dynamic
    assert '"npc_goal_updates"' in STORY_DIRECTOR_SYSTEM_PROMPT
    assert '"task_updates"' in STORY_DIRECTOR_SYSTEM_PROMPT


def test_world_compiler_prompt_defines_character_long_term_goals() -> None:
    assert '"goals"' in WORLD_COMPILER_SYSTEM_PROMPT
    assert "observable success condition" in WORLD_COMPILER_SYSTEM_PROMPT


def test_story_prompt_includes_autonomous_plans_travel_and_guardrails() -> None:
    from app.schemas import (
        NPCPlanRecord,
        NPCPlanStepRecord,
        NPCTravelRecord,
    )

    request = make_request("观察档案馆")
    request.world_state.npc_plans = [
        NPCPlanRecord(
            id="lyra-plan",
            character_id="lyra",
            goal_id="find-record",
            title="追查档案",
            steps=[
                NPCPlanStepRecord(
                    id="step-investigate",
                    title="调查记录",
                    action_type="investigate",
                    location_id="archive",
                ),
                NPCPlanStepRecord(
                    id="step-travel",
                    title="前往港口",
                    action_type="travel",
                    location_id="harbor",
                    depends_on_step_ids=["step-investigate"],
                ),
            ],
            current_step_id="step-investigate",
        )
    ]
    request.world_state.npc_travel = [
        NPCTravelRecord(
            character_id="lyra",
            plan_id="lyra-plan",
            step_id="step-travel",
            from_location_id="archive",
            to_location_id="harbor",
            departure_absolute_minute=480,
            arrival_absolute_minute=540,
            status="traveling",
        )
    ]
    messages = build_story_messages(request)
    dynamic = messages[2]["content"]

    assert '"npc_plans"' in dynamic
    assert '"npc_travel"' in dynamic
    assert "npc_autonomy_policy" in dynamic
    assert '"npc_plan_status_updates"' in STORY_DIRECTOR_SYSTEM_PROMPT
    assert "前置步骤均已完成" in dynamic
    assert "不能提前完成移动步骤" in dynamic
    assert '"npc_plan_creations"' in STORY_DIRECTOR_SYSTEM_PROMPT
    assert '"npc_actions"' in STORY_DIRECTOR_SYSTEM_PROMPT


def test_faction_state_and_action_policy_are_included_in_story_context() -> None:
    from app.schemas import FactionRelationRecord, FactionStateRecord, WorldFaction

    request = make_request("观察港口的势力动态")
    request.world.world_bible.factions = [
        WorldFaction(
            id="archive-guild",
            name="档案馆协会",
            goal="保护档案。",
            resources=["资金"],
        ),
        WorldFaction(
            id="harbor-union",
            name="港口商会",
            goal="维持贸易。",
            resources=["资金"],
        ),
    ]
    request.world_state.faction_states = [
        FactionStateRecord(
            faction_id="archive-guild",
            member_character_ids=["lyra"],
            influence=62,
            cohesion=75,
            resource_levels={"资金": 40},
        )
    ]
    request.world_state.faction_relations = [
        FactionRelationRecord(
            faction_a_id="archive-guild",
            faction_b_id="harbor-union",
            score=25,
            label="合作倾向",
        )
    ]
    messages = build_story_messages(request)
    dynamic = messages[2]["content"]

    assert '"faction_states"' in dynamic
    assert '"faction_relations"' in dynamic
    assert '"faction_actions"' in STORY_DIRECTOR_SYSTEM_PROMPT
    assert "每名行动者都必须知道 source_event_id" in dynamic
    assert "每个势力每个玩家触发回合最多提出一个行动" in dynamic
    assert "不得引用本回合尚未被后端接受的新事件提议" in dynamic


def test_world_compiler_prompt_requires_existing_evidence_based_faction_membership() -> None:
    messages = build_world_messages(WorldCompileRequest(prompt="一个由多个组织构成的海港世界"))
    compiler_prompt = messages[0]["content"]
    assert '"faction_ids"' in compiler_prompt
    assert "never invent membership" in compiler_prompt


def test_story_prompt_exposes_validated_player_actions_and_mechanics_state() -> None:
    from app.schemas import CharacterProfile, WorldLocation
    import json

    request = make_request("尝试练习")
    request.world.world_bible.characters = [CharacterProfile(id="lyra", name="莉雅")]
    protagonist = request.world.world_bible.characters[0]
    protagonist.id = "lyra"
    request.world.world_bible.mechanics = {
        "version": 1,
        "attributes": {"energy": {"label": "精力", "kind": "integer", "default": 50, "minimum": 0, "maximum": 100}},
        "actions": {"practice": {"label": "练习", "minutes": 30}},
    }
    request.world.world_bible.locations = [WorldLocation(id="archive", name="档案室", description="练习场所")]
    request.world_state.current_location_id = "archive"
    request.world_state.entity_attributes = {"character:lyra": {"energy": 35}}
    messages = build_story_messages(request)
    dynamic = messages[2]["content"]
    projected = json.loads(dynamic.split("\n", 1)[1])
    assert [a["action_id"] for a in projected["available_rule_actions"]] == ["practice"]
    request.world_state.current_location_id = None
    unavailable = json.loads(build_story_messages(request)[2]["content"].split("\n", 1)[1])
    assert unavailable["available_rule_actions"] == []
    assert '"player_entity_attributes":{"energy":35}' in dynamic
    assert '"rule_actions"' in STORY_DIRECTOR_SYSTEM_PROMPT


def test_world_compiler_prompt_includes_safe_generic_mechanics_schema() -> None:
    assert '"mechanics"' in WORLD_COMPILER_SYSTEM_PROMPT
    assert '"success_effects"' in WORLD_COMPILER_SYSTEM_PROMPT
    assert "Never write code" in WORLD_COMPILER_SYSTEM_PROMPT


def test_world_compiler_prompt_includes_safe_generic_mechanics_schema() -> None:
    assert '"mechanics"' in WORLD_COMPILER_SYSTEM_PROMPT
    assert '"success_effects"' in WORLD_COMPILER_SYSTEM_PROMPT
    assert "Never write code" in WORLD_COMPILER_SYSTEM_PROMPT

def test_event_reference_migration_keeps_legacy_story_prompt_unchanged():
    from app.domain.entities import EntityRef
    from app.schemas import EVENT_REFERENCE_FIELDS, WorldEventRecord

    request = make_request("继续")
    event = WorldEventRecord(
        id="event", turn_index=0, summary="An observation",
        participant_character_ids=["hero"], known_by_character_ids=["hero"],
    )
    request.world_state.events = [event]
    before = build_story_messages(request)
    event.actor_ref = EntityRef(kind="device", id="scanner")
    event.target_refs = [EntityRef(kind="item", id="sample")]
    event.source_action_id = "scan-action"
    assert build_story_messages(request) == before
    assert all(f'"{field}"' not in before[2]["content"] for field in EVENT_REFERENCE_FIELDS)

def test_player_relationship_prompt_requires_current_accepted_source_and_stable_prefix():
    first = build_story_messages(make_request("帮助米拉"))
    second = build_story_messages(make_request("询问米拉"))
    assert first[:4] == second[:4]
    assert "Every player relationship change must name a source_event_id" in first[0]["content"]
    assert "Never cite historical events" in first[0]["content"]
    assert "current-turn event or interaction proposal ID" in first[0]["content"]

def test_inventory_prompt_requires_atomic_current_source_and_stable_prefix():
    first = build_story_messages(make_request("取得钥匙"))
    second = build_story_messages(make_request("放下钥匙"))
    assert first[:4] == second[:4]
    assert "Every inventory addition or removal must reference a current-turn story event proposal ID" in first[0]["content"]
    assert "complete inventory_effects list" in first[0]["content"]
    assert "accepts or rejects each declared inventory group atomically" in first[0]["content"]

def test_world_flag_prompt_requires_atomic_current_source_and_stable_prefix():
    first = build_story_messages(make_request("开门"))
    second = build_story_messages(make_request("关门"))
    assert first[:4] == second[:4]
    assert "Every world flag set or removal must reference a current-turn story event proposal ID" in first[0]["content"]
    assert "complete flag_effects list" in first[0]["content"]
    assert "Inventory and flag effects declared by the same event settle together" in first[0]["content"]

