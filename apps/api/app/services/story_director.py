import json
import logging
from copy import deepcopy
from dataclasses import dataclass
from typing import Any

from pydantic import PrivateAttr

from app.schemas import (
    CacheMetrics, Choice, GameTurnRequest, ScenePlan, StateDelta, StoryTurn,
    StoryDirectorOutput,
)
from app.compat.legacy_runtime import budget_metadata_from_legacy_state
from app.domain.runtime import SessionRuntimeMetadata
from app.services.budget_manager import check_runtime_budget, load_budget_config, estimate_usage_cost
from app.services.llm_client import OpenAICompatibleClient, cache_metrics_from_usage, parse_json_content
from app.services.completion_port import CompletionPort, CompletionResponseError, ModelResult
from app.services.prompt_builder import build_story_messages
from app.services.creative_pair_proposals import (
    BoundCreativePair, authorized_creative_pairs, bind_creative_pair,
    authorized_narrative_programs, bind_narrative_program,
)
from app.services.opportunity_rules import snapshot_digest
from app.services.state_engine import build_fallback_state_delta
from app.services.scene_director import normalize_scene_plan
from app.services.routing_telemetry import record, record_port_error

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class StoryCompletionAttempt:
    """Invocation evidence, not a world fact and not an API/persistence schema."""
    model: str
    usage: dict[str, Any]


class StoryCompletionMetrics(CacheMetrics):
    # Keep the existing four-tuple and public CacheMetrics wire contract.
    _attempt: StoryCompletionAttempt | None = PrivateAttr(default=None)
    _creative_pair: BoundCreativePair | None = PrivateAttr(default=None)

    @property
    def creative_pair(self) -> BoundCreativePair | None:
        return self._creative_pair

    @property
    def attempt(self) -> StoryCompletionAttempt | None:
        return self._attempt


def _attempt_metrics(
    model: str, usage: object, estimated_cost_usd: float | None,
) -> StoryCompletionMetrics:
    raw = deepcopy(usage) if isinstance(usage, dict) else {}
    cost = estimate_usage_cost("primary", raw)
    cache = StoryCompletionMetrics(
        **cache_metrics_from_usage(raw),
        estimated_cost_usd=cost if cost is not None else estimated_cost_usd,
    )
    cache._attempt = StoryCompletionAttempt(model or "unknown", raw)
    return cache


async def direct_story_turn(
    request: GameTurnRequest,
    *,
    runtime_metadata: SessionRuntimeMetadata | None = None,
    completion_client: CompletionPort | None = None,
) -> tuple[StoryTurn, StateDelta, str, CacheMetrics]:
    client = completion_client if completion_client is not None else OpenAICompatibleClient()
    fallback_cache: CacheMetrics = CacheMetrics()
    if client.configured:
        messages = build_story_messages(request)
        creative_refs = authorized_creative_pairs(request.world)
        creative_turn = request.world_state.turn_index
        narrative_refs = authorized_narrative_programs(request.world)
        creative_digest = snapshot_digest(request.world_state) if creative_refs or narrative_refs else ""
        budget_config = load_budget_config()
        budget_decision = check_runtime_budget(
            runtime_metadata.budget if runtime_metadata is not None
            else budget_metadata_from_legacy_state(request.world_state),
            "primary",
            json.dumps(messages, ensure_ascii=False, separators=(",", ":")),
            budget_config.max_primary_output_tokens,
        )
        if not budget_decision.allowed:
            record("story_port", "budget_denied")
            record("story_fallback", "budget_denied")
            logger.info("Primary story call skipped by session budget guard")
            fallback_turn = normalize_scene_plan(
                request.world, request.world_state, build_fallback_turn(request)
            )
            return (
                fallback_turn,
                build_fallback_state_delta(request),
                "budget-fallback",
                CacheMetrics(
                    budget_blocked=True,
                    estimated_cost_usd=budget_decision.estimated_cost_usd,
                ),
            )
        result: ModelResult | None = None
        record("story_port", "attempted", 1)
        try:
            if request.world_state.budget_enabled:
                result = await client.complete(
                    messages, max_tokens=budget_config.max_primary_output_tokens
                )
            else:
                result = await client.complete(messages)
            record("story_port", "received")
            payload = parse_json_content(result.content)
            # story_result is a backend projection, not a model response field.
            # Ignore even malformed claims before validation; they must not
            # discard an otherwise lawful turn or its accepted effects.
            if isinstance(payload.get("turn"), dict):
                payload["turn"].pop("story_result", None)
                output = StoryDirectorOutput.model_validate(payload)
            else:
                output = StoryDirectorOutput(
                    turn=StoryTurn.model_validate({k: v for k, v in payload.items() if k != "story_result"}),
                    state_delta=StateDelta.model_validate(payload.get("state_delta") or {}),
                )
            normalized_turn = normalize_scene_plan(
                request.world,
                request.world_state,
                output.turn,
            )
            record("story_port", "parsed")
            metrics = _attempt_metrics(result.model, result.usage, budget_decision.estimated_cost_usd)
            # Optional malformed creative output must not discard a valid primary turn.
            # Only the canonical envelope can carry this invocation-local suggestion.
            if creative_refs and isinstance(payload.get("turn"), dict):
                metrics._creative_pair = bind_creative_pair(
                    payload.get("creative_pair"), creative_turn, creative_digest, creative_refs,
                )
            if narrative_refs and isinstance(payload.get("turn"), dict):
                metrics._creative_pair = bind_narrative_program(
                    payload.get("narrative_program"), creative_turn, creative_digest, narrative_refs)
            return normalized_turn, output.state_delta, result.model, metrics
        except Exception as error:
            record_port_error("story_port", error)
            record_port_error("story_fallback", error)
            # A completion attempt remains attributable even if the transport,
            # envelope or story parser fails. The coordinator owns the ledger.
            model = getattr(client, "model", "") or "unknown"
            usage: object = {}
            if result is not None:
                model, usage = result.model, result.usage
            elif isinstance(error, CompletionResponseError):
                model, usage = error.model, error.usage
            fallback_cache = _attempt_metrics(model, usage, budget_decision.estimated_cost_usd)
            logger.warning(
                "Story direction fell back to local turn (%s): %s",
                type(error).__name__, error,
            )
    else:
        record("story_port", "disabled")
        record("story_fallback", "disabled")

    fallback_turn = normalize_scene_plan(
        request.world,
        request.world_state,
        build_fallback_turn(request),
    )
    return (
        fallback_turn,
        build_fallback_state_delta(request),
        "local-fallback",
        fallback_cache,
    )


def build_fallback_turn(request: GameTurnRequest) -> StoryTurn:
    action = request.player_action.strip()[:180]
    if any(word in action for word in ("相信", "跟随", "帮助", "一起", "保护", "陪")):
        intent = "trust"
        narration = "你选择与她并肩。原本沉寂的星图亮起一条细长的蓝色路径，通向档案馆从未开放过的第七层。"
        dialogue = "谢谢你愿意相信我。接下来看到的东西，可能会改变你对这个世界的全部认识。"
    elif any(word in action for word in ("拒绝", "离开", "质疑", "警惕", "停止")):
        intent = "cautious"
        narration = "你没有立刻靠近。警示灯在墙面上缓慢闪烁，档案封面上的符号却因此变得更加清晰。"
        dialogue = "你比我想象得谨慎。也许这是好事——这座档案馆并不总是欢迎活人。"
    elif any(word in action for word in ("观察", "检查", "星图", "记录", "查看", "研究")):
        intent = "observe"
        narration = "你仔细观察那些光点，发现它们并非随机闪烁，而是在重复一个尚未被破译的坐标。"
        dialogue = "等等……这个坐标不在任何星图上。它指向的地方，应该早就不存在了。"
    elif any(word in action for word in ("问", "询问", "为什么", "是谁", "来历", "解释")):
        intent = "ask"
        narration = "莉雅沉默片刻。她将手放在档案边缘，像是在确认某段不愿回忆的往事。"
        dialogue = "三百年前，我的导师也见过这道光。第二天，他和那颗星球一起从所有记录中消失了。"
    else:
        intent = "investigate"
        narration = "你的行动让档案产生了新的变化。纸页无风自动，一行陌生文字浮现在空白处。"
        dialogue = "我会记住你的决定：“" + action + "”。也许它会成为我们找到答案的关键。"

    if len(request.history) >= 3 and intent == "investigate":
        narration = "蓝色路径穿过层层书架，尽头是一扇从未出现在建筑图纸上的门。门后传来熟悉的声音。"
        dialogue = "门后面……有人在叫我的名字。可那个人，已经不可能还在这里了。"

    if intent == "trust":
        choices = [
            Choice(id="follow-light", label="跟随走廊尽头的蓝色微光", intent="investigate"),
            Choice(id="ask-past", label="问她是否曾见过这颗星球", intent="ask"),
            Choice(id="keep-record", label="先记录眼前发生的一切", intent="observe"),
        ]
    elif intent == "cautious":
        choices = [
            Choice(id="stand-ground", label="留在原地，等待档案回应", intent="observe"),
            Choice(id="leave-room", label="带莉雅离开档案室", intent="cautious"),
            Choice(id="open-together", label="和莉雅一起打开档案", intent="trust"),
        ]
    else:
        choices = [
            Choice(id="follow-thread", label="沿着光线寻找源头", intent="investigate"),
            Choice(id="question-record", label="追问档案中缺失的部分", intent="ask"),
            Choice(id="wait-and-see", label="暂时不行动，观察变化", intent="observe"),
        ]

    mood = {
        "trust": "warm",
        "cautious": "tension",
        "ask": "somber",
        "observe": "mystery",
        "investigate": "mystery",
    }.get(intent, "serene")
    return StoryTurn(
        chapter="第一章 · 档案馆苏醒",
        narration=narration,
        speaker_name=request.world.protagonist_name,
        speaker_role=request.world.protagonist_role,
        dialogue=dialogue,
        choices=choices,
        scene=ScenePlan(
            background_location_id=request.world_state.current_location_id,
            mood=mood,
            transition="fade",
        ),
    )
