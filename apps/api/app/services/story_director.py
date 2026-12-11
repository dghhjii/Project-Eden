import json
import logging
from copy import deepcopy
from dataclasses import dataclass
from typing import Any, get_args

from pydantic import PrivateAttr

from app.schemas import (
    CacheMetrics, Choice, GameTurnRequest, SceneMood, ScenePlan, StateDelta, StoryTurn,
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
            # F11 mood is optional cosmetic metadata, not a world-state claim.
            # A provider synonym must not discard valid narration or rule
            # proposals. Omit only the invalid mood; all other fields retain
            # their existing strict validation and authoritative settlement.
            raw_turn = payload.get("turn") if isinstance(payload.get("turn"), dict) else payload
            raw_scene = raw_turn.get("scene")
            if isinstance(raw_scene, dict) and "mood" in raw_scene and raw_scene["mood"] not in get_args(SceneMood):
                raw_scene.pop("mood")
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
    """Neutral failure presentation: never invent a setting, NPC, or outcome."""
    state=request.world_state
    location=next((item.name for item in request.world.world_bible.locations
                   if item.id==state.current_location_id),None)
    position="你当前位于"+location+"。" if location else "你仍处于当前场景。"
    return StoryTurn(
        chapter=request.world.title[:100] or "当前场景",
        narration=position+"本轮模型叙事未能生成，不能据此确认新的剧情结果；本地规则仍会按实际回执结算。",
        speaker_name=request.world.protagonist_name,
        speaker_role=request.world.protagonist_role,
        dialogue="暂时没有新的可靠叙事信息。",
        choices=[
            Choice(id="fallback-observe",label="观察当前情况",intent="observe"),
            Choice(id="fallback-review",label="查看已知情况",intent="ask"),
            Choice(id="fallback-plan",label="考虑下一步行动",intent="investigate"),
        ],
        scene=ScenePlan(background_location_id=state.current_location_id,mood="serene",transition="fade"),
    )
