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
    assert first[2] != second[2]


def test_history_is_bounded_to_six_actions() -> None:
    request = make_request("继续")
    request.history = ["action-" + str(index) for index in range(10)]
    messages = build_story_messages(request)
    assert "action-3" not in messages[2]["content"]
    assert "action-4" in messages[2]["content"]
    assert "action-9" in messages[2]["content"]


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
