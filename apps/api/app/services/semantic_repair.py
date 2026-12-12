"""Minimal JEV -> DeepSeek wording clarification -> JEV rule binding."""
from __future__ import annotations

import json
from dataclasses import replace


def _replace_route(route, **changes):
    # dataclasses.replace otherwise carries derived status from the old route.
    return replace(route, disposition=None, reason_code=None, **changes)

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

# DeepSeek's reasoning and final text can share max_tokens. The former
# 256-token cap made every V3 clarification response unusable. Keep the
# output itself short; preflight charges the full bounded request allowance.
SEMANTIC_REPAIR_MAX_TOKENS = 4096
_MAX_TOKENS = SEMANTIC_REPAIR_MAX_TOKENS
SEMANTIC_REPAIR_SYSTEM = (
    "只把玩家原文改成直白的陈述句，供另一个模型理解；不回答玩家、不提问、不裁决规则。"
    "只改表达，不改原意。保留主体、对象、目标、否定、数量、时态、条件、权限和限制。"
    "通常20至60字，必要时可至180字；不要添加礼貌语、候选解释、当前系统能否执行或确认问题。"
    "例如：『先看看报价再说』改为『只查询报价，尚未授权交易』。"
    "『我希望将来成为掌门』改为『表达未来愿望，未要求立即任命』。"
    "『把他那件事办了』若上下文不能确定他是谁及何事，只输出『无法明确』。"
    "询问、假设、试探、引用、愿望不能变成行动；明确要求也不能改成待确认的反问。"
    "候选描述只是辅助，不因缺少候选而曲解原文，不选择规则或生成执行结果。"
    "最终只输出一行陈述；缺少必须由玩家提供的信息时仅输出无法明确。"
)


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
        {"role": "system", "content": SEMANTIC_REPAIR_SYSTEM},
        {"role": "user", "content": json.dumps({
            "原始输入": request.player_action, "JEV失败原因": route.reason,
            "最近玩家输入": request.history[-3:], "玩家已知事件": known,
            "当前可识别规则描述": labels,
        }, ensure_ascii=False, separators=(",", ":"))},
    ]


def _rewrite_preserves_constraints(original, rewritten):
    """Fail closed if a paraphrase changes polarity, quantity, scope or intent mode."""
    import re

    if not isinstance(original, str) or not isinstance(rewritten, str):
        return False
    original = original.strip()
    rewritten = rewritten.strip()
    numbers = lambda value: re.findall(r"\d+(?:\.\d+)?|[零〇一二两三四五六七八九十百千万亿]+", value)
    quotes = lambda value: re.findall(r"[“「『\"'](.*?)[”」』\"']", value)
    if numbers(original) != numbers(rewritten) or quotes(original) != quotes(rewritten):
        return False

    groups = (
        ("negation", ("不", "没", "未", "无", "不要", "禁止", "不能", "不可",
                      "不是", "尚未", "没有", "别", "不得", "未授权")),
        ("alternative", ("还是", "或者", "或", "要么")),
        ("sequence", ("然后", "之后", "再", "同时", "并且", "以及", "和", "跟", "先")),
        ("hypothetical", ("如果", "假如", "假设", "要是", "万一", "设想")),
        ("question", ("吗", "是否", "能否", "可以吗", "为什么", "怎么", "什么",
                      "哪一个", "是不是", "能不能", "可不可以")),
        ("desire", ("希望", "想", "想要", "打算", "准备", "计划", "愿意")),
        ("scope", ("只", "仅", "全部", "所有", "一半", "半")),
    )
    for _, markers in groups:
        before = any(marker in original for marker in markers)
        after = any(marker in rewritten for marker in markers)
        if before != after:
            return False
    def person_references(value):
        refs = set()
        if "我们" in value or "我方" in value:
            refs.add("first_plural")
        elif "我" in value or "本人" in value or "玩家" in value:
            refs.add("player_self")
        if "你们" in value:
            refs.add("second_plural")
        elif "你" in value:
            refs.add("second_singular")
        if "她们" in value:
            refs.add("third_female_plural")
        elif "她" in value:
            refs.add("third_female")
        if "他们" in value:
            refs.add("third_male_plural")
        elif "他" in value:
            refs.add("third_male")
        if "它们" in value:
            refs.add("third_neutral_plural")
        elif "它" in value:
            refs.add("third_neutral")
        if "对方" in value:
            refs.add("counterparty")
        if "自己" in value:
            refs.add("self")
        roles = ("下属", "董事会", "董事", "总经理", "经理", "掌门", "皇帝",
                 "宗主", "宗门", "同事", "员工", "学生", "老师", "股东", "NPC", "npc")
        refs.update("role:" + marker for marker in roles if marker in value)
        return refs

    if person_references(original) != person_references(rewritten):
        return False
    temporal = ("今天", "明天", "后天", "现在", "立即", "马上", "将来",
                "未来", "以后", "本周", "下周", "本月", "下个月", "今年", "明年")
    if {m for m in temporal if m in original} != {m for m in temporal if m in rewritten}:
        return False
    return True


def _wording(content, original):
    if not isinstance(content, str) or not isinstance(original, str):
        return None
    original = original.strip()
    # Do not use paraphrase repair to convert speculation, a question, a
    # hypothetical, a negation, an alternative or a compound sequence into
    # an executable imperative.
    if (decision_router.explicit_nonexecution_intent(original)
            or any(marker in original for marker in (
                "吗", "是否", "能否", "可以吗", "为什么", "怎么", "是不是",
                "能不能", "可不可以", "?", "？",
                "如果", "假如", "假设", "要是", "万一", "设想",
                "不", "没", "未", "无", "不要", "禁止", "不能", "不可",
                "不是", "尚未", "没有", "别", "不得",
                "还是", "或者", "或", "要么",
                "然后", "之后", "再", "同时", "并且", "以及", "先",
            ))):
        return None
    text = content.strip()
    if (not text or text.rstrip("。.!！") == original.strip().rstrip("。.!！")
            or text.rstrip("。.!！") == "无法明确" or len(text) > 180
            or any(ch in text for ch in ("\n", "\r", "`", "{", "}", "[", "]", "？", "?"))
            or text.startswith(("请澄清", "请确认", "请明确", "请补充", "请选择"))
            or text.rstrip("。.!！").endswith(("对吗", "是吗", "可以吗", "是否正确"))):
        return None
    if not _rewrite_preserves_constraints(original, text):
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
    if (first.recipe_planning_only or first.institution_planning_only
            or first.semantic_narrative_only or first.semantic_story_interaction):
        return first
    # A recognized observation still gets the read-only literary lane.
    if (primary.configured and first.usage is not None
            and decision_router.explicit_scene_observation(request.player_action)):
        return _replace_route(first, semantic_narrative_only=True, semantic_unresolved=False)
    if decision_router.explicit_nonexecution_intent(request.player_action):
        return _replace_route(
            first, mode="deepseek", reason="semantic_non_execution_intent",
            action_id="", action_label="", binding=None,
            npl_player_program=None, npl_player_target=None,
            semantic_unresolved=True, semantic_confirmation_required=False,
            semantic_candidate_id=None, semantic_candidate_label=None,
            semantic_candidate_confidence=None,
        )
    if first.mode == "local" or first.semantic_unresolved:
        return first
    # A safe, exact local candidate below the execution threshold should be
    # shown for explicit confirmation, not trigger a second paid interpretation.
    if (first.semantic_candidate_id is not None
            and first.confidence >= decision_router.semantic_choice_threshold(no_execution=True)
            and first.reason == "jev_low_confidence"):
        return _replace_route(first, semantic_unresolved=True,
                       semantic_confirmation_required=True)
    if (not primary.configured or first.usage is None or
            first.reason not in {"jev_escalated", "jev_low_confidence"}):
        return _replace_route(first, semantic_unresolved=True)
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
        return _replace_route(first, semantic_unresolved=True, semantic_attempts=tuple(attempts))

    account("jev", first.model, first.usage, first.estimated_cost_usd)
    messages = _messages(request, first, labels)
    budget = check_runtime_budget(ledger.budget, "primary",
        json.dumps(messages, ensure_ascii=False, separators=(",", ":")), _MAX_TOKENS, purpose="semantic_repair")
    if not budget.allowed:
        return _replace_route(first, reason="budget_skipped_semantic_repair",
            semantic_unresolved=True,semantic_attempts=tuple(attempts))
    try:
        result = await primary.complete(messages, max_tokens=_MAX_TOKENS)
    except CompletionResponseError as error:
        decision_router.logger.warning("Semantic clarification response rejected: %s", error.code)
        account("primary", error.model, error.usage, budget.estimated_cost_usd)
        return unresolved()
    except Exception as error:
        from app.services.model_attempts import AttemptAdmissionError
        if isinstance(error, AttemptAdmissionError):
            return _replace_route(first, reason="budget_skipped_semantic_repair",
                semantic_unresolved=True, semantic_attempts=tuple(attempts))
        decision_router.logger.warning("Semantic clarification transport failed: %s", type(error).__name__)
        account("primary", primary.model, getattr(error, "eden_attempt_usage", {}), budget.estimated_cost_usd)
        return unresolved()
    account("primary", result.model, result.usage, budget.estimated_cost_usd)
    wording = _wording(result.content, request.player_action)
    if wording is None:
        return unresolved()
    projected = project_runtime_metadata_to_legacy_state(request.world_state, ledger)
    retry_request = request.model_copy(update={"world_state": projected})
    retry_request._action_scope = getattr(request, "_action_scope", None)
    second = await route_call(retry_request,
        runtime_metadata=ledger if runtime_metadata is not None else None,
        jev_client=jev, extended_semantics=True, semantic_rewrite=wording)
    if second.usage is not None or second.estimated_cost_usd is not None:
        account("jev", second.model, second.usage, second.estimated_cost_usd)
    decisions=first.semantic_decisions+second.semantic_decisions
    # A rewrite may clarify wording, but it may not switch the player to a
    # different mechanical action than the first JEV candidate.
    if first.semantic_candidate_id is not None:
        if second.mode == "local" and second.action_id == first.semantic_candidate_id:
            pass
        elif (second.semantic_candidate_id == first.semantic_candidate_id
              and second.confidence >= decision_router.semantic_choice_threshold(no_execution=True)
              and second.reason in {"jev_low_confidence","binding_confirmation_required"}):
            return _replace_route(second, semantic_unresolved=True,
                           semantic_confirmation_required=True,
                           semantic_first_candidate_id=first.semantic_candidate_id,
                           semantic_decisions=decisions,semantic_attempts=tuple(attempts))
        else:
            return _replace_route(first, semantic_unresolved=True,
                           semantic_confirmation_required=False,
                           semantic_attempts=tuple(attempts),semantic_decisions=decisions,
                           semantic_first_candidate_id=first.semantic_candidate_id)
    # The coordinator separately validates literary-only output, discarding
    # every model-authored state proposal.
    return _replace_route(second, semantic_unresolved=(second.mode != "local"
                   and not second.semantic_narrative_only and not second.semantic_story_interaction),
                   semantic_first_candidate_id=first.semantic_candidate_id,
                   semantic_decisions=decisions,semantic_attempts=tuple(attempts))
