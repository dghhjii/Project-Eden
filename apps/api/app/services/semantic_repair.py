"""Minimal JEV -> DeepSeek wording clarification -> JEV rule binding."""
from __future__ import annotations

import json
from dataclasses import replace

from app.compat.legacy_runtime import (
    project_runtime_metadata_to_legacy_state, runtime_metadata_from_legacy_state,
)
from app.services import decision_router
from app.services.budget_manager import check_runtime_budget
from app.services.completion_port import CompletionResponseError
from app.services.llm_client import OpenAICompatibleClient
from app.services.structured_actions import semantic_intent_options
from app.services.task_routing import classify_player_task
from app.services.usage_tracking import append_runtime_usage

_MAX_TOKENS = 256


def runtime_semantics_enabled():
    return decision_router.JevClient().configured or OpenAICompatibleClient().configured


def _labels(request):
    options = semantic_intent_options(request, extended=True)
    if options:
        return [option.label for option in options]
    eligibility = classify_player_task(request)
    if eligibility.route == "jev" and eligibility.candidate is not None:
        return [eligibility.candidate.label]
    return []


def _messages(request, route, labels):
    actor = next((c for c in request.world.world_bible.characters
                  if c.name == request.world.protagonist_name), None)
    known = [e.summary[:120] for e in request.world_state.events
             if actor is not None and actor.id in e.known_by_character_ids][-4:]
    return [
        {"role": "system", "content":
         "只做玩家自然语言语义澄清，不制定方案、不执行规则、不生成函数、参数、JSON或剧情结果。"
         "保持原文主体、目标、对象、否定、条件、数量、限制和授权；不得把愿望、询问、"
         "试探、多步或不确定意图改为即时执行。候选只是能力描述，不得硬匹配。"
         "只输出一行不超过180字的清晰自然语言；不能忠实澄清时，仅输出无法明确。"},
        {"role": "user", "content": json.dumps({
            "原始输入": request.player_action, "JEV失败原因": route.reason,
            "最近玩家输入": request.history[-3:], "玩家已知事件": known,
            "当前可识别规则描述": labels,
        }, ensure_ascii=False, separators=(",", ":"))},
    ]


def _wording(content, original):
    if not isinstance(content, str):
        return None
    text = content.strip()
    if (not text or text == original.strip() or text == "无法明确" or len(text) > 180
            or any(ch in text for ch in ("\n", "\r", "`", "{", "}", "[", "]"))):
        return None
    return text


async def route_with_semantic_repair(request, *, runtime_metadata=None,
                                     route_call=None, jev_client=None, completion_client=None):
    """One bounded fallback. Original request and candidate authority never change.

    Use a detached budget projection for preflight, and return each actual
    invocation for the coordinator to post exactly once.
    """
    route_call = route_call or decision_router.route_player_action
    if route_call is not decision_router.route_player_action:
        return await route_call(request, runtime_metadata=runtime_metadata)
    jev = jev_client if jev_client is not None else decision_router.JevClient()
    primary = completion_client if completion_client is not None else OpenAICompatibleClient()
    if not (jev.configured or primary.configured):
        return await route_call(request, runtime_metadata=runtime_metadata, jev_client=jev)
    first = await route_call(request, runtime_metadata=runtime_metadata,
                             jev_client=jev, extended_semantics=True)
    if (first.mode == "local" or first.recipe_planning_only or first.institution_planning_only
            or first.semantic_unresolved or first.semantic_narrative_only):
        return first
    if (not primary.configured or first.usage is None or
            first.reason not in {"jev_escalated", "jev_low_confidence"}):
        return replace(first, semantic_unresolved=True)
    labels = _labels(request)
    ledger = (runtime_metadata.model_copy(deep=True) if runtime_metadata is not None
              else runtime_metadata_from_legacy_state(request.world_state))
    attempts = []
    turn_index = request.world_state.turn_index + 1

    def account(provider, model, usage, cost):
        attempts.append((provider, model, usage, cost))
        append_runtime_usage(ledger, turn_index=turn_index, provider=provider,
                             task_type="action_routing", model=model, usage=usage,
                             estimated_cost_usd=cost)

    def unresolved():
        return replace(first, semantic_unresolved=True, semantic_attempts=tuple(attempts))

    account("jev", first.model, first.usage, first.estimated_cost_usd)
    messages = _messages(request, first, labels)
    budget = check_runtime_budget(ledger.budget, "primary",
        json.dumps(messages, ensure_ascii=False, separators=(",", ":")), _MAX_TOKENS)
    if not budget.allowed:
        return unresolved()
    try:
        result = await primary.complete(messages, max_tokens=_MAX_TOKENS)
    except CompletionResponseError as error:
        account("primary", error.model, error.usage, budget.estimated_cost_usd)
        return unresolved()
    except Exception:
        account("primary", primary.model, {}, budget.estimated_cost_usd)
        return unresolved()
    account("primary", result.model, result.usage, budget.estimated_cost_usd)
    wording = _wording(result.content, request.player_action)
    if wording is None:
        return unresolved()
    projected = project_runtime_metadata_to_legacy_state(request.world_state, ledger)
    retry_request = request.model_copy(update={"world_state": projected})
    second = await route_call(retry_request,
        runtime_metadata=ledger if runtime_metadata is not None else None,
        jev_client=jev, extended_semantics=True, semantic_rewrite=wording)
    if second.usage is not None or second.estimated_cost_usd is not None:
        account("jev", second.model, second.usage, second.estimated_cost_usd)
    return replace(second, semantic_unresolved=second.mode != "local",
                   semantic_narrative_only=False, semantic_attempts=tuple(attempts))
