"""JSE01/02 bounded semantic projection, no model-owned state or authority.

The experimental switch is server-owned. The independent mode fences
unmatched input; complete semantic coverage and narrative remain separate.
"""
from __future__ import annotations

import os


def enabled() -> bool:
    """Server-owned runtime mode, old boolean retained for compatibility.

    Invalid explicitly configured values fail closed rather than silently
    restoring primary-model decision authority.
    """
    mode=os.getenv("EDEN_RUNTIME_MODE")
    if mode is not None:
        mode=mode.strip().lower()
        if mode not in {"legacy","jev"}:
            raise ValueError("EDEN_RUNTIME_MODE must be legacy or jev")
        return mode=="jev"
    return os.getenv("EDEN_JSE_ENABLED", "false").strip().lower() in {"1", "true", "yes", "on"}


def action_record(package, action_id: str) -> dict:
    """Project reviewed labels and actual typed effects; never invent synonyms."""
    rule = package.actions[action_id]

    def attr(key):
        spec = package.attributes.get(key)
        return {"id": key, "label": spec.label if spec else key,
                "unit": spec.unit if spec else None}

    def effect(item):
        return {"role": item.role, "attribute": attr(item.attribute),
                "operation": item.op, "value": item.value}

    def condition(item):
        return {"role": item.role, "attribute": attr(item.attribute),
                "comparison": item.op, "value": item.value}

    record = {"id": action_id, "label": rule.label, "minutes": rule.minutes,
              "target_required": rule.requires_target, "same_location": rule.same_location,
              "conditions": [condition(x) for x in rule.conditions],
              "costs": [effect(x) for x in rule.costs],
              "success_effects": [effect(x) for x in rule.success_effects],
              "failure_effects": [effect(x) for x in rule.failure_effects],
              "success_percent": rule.success_percent,
              "parameters": "fixed reviewed action; no new quantities, targets or timing"}
    work = rule.objective_work
    if work is not None:
        record["work"] = {"kind": work.kind, "output": attr(work.output_attribute),
                          "base_rate": work.base_rate,
                          "inputs": [{"attribute": attr(x.attribute), "amount": x.amount}
                                     for x in work.inputs]}
    # Public reviewed mathematical descriptions only. Never expose predicted
    # RNG, NPC valuations, secret ballots, or arbitrary model-owned parameters.
    production=getattr(rule,"reviewed_production",None)
    if production is not None:
        record["native"]={"family":"production","batches":production.requested_batches,
                          "minutes_per_batch":production.minutes_per_batch}
        if production.version==1:
            record["native"].update(input=attr(production.input_attribute),
                input_per_batch=production.input_per_batch,
                output=attr(production.output_attribute),
                outcomes=[{"grade":g.grade,"yield_per_batch":g.yield_per_batch} for g in production.grades])
        else:
            record["native"]["outcomes"]=[{"grade":g.grade,
                "inputs":[{"attribute":attr(x.attribute),"amount":x.amount,"loss":x.loss} for x in g.inputs],
                "outputs":[{"attribute":attr(x.attribute),"amount":x.amount,"kind":x.kind} for x in g.outputs]}
                for g in production.outcomes]
    evolution=getattr(rule,"reviewed_evolution",None)
    if evolution is not None:
        record["native"]={"family":"evolution","attribute":attr(evolution.attribute),
            "direction":evolution.direction,"lower":evolution.lower_ticks,"upper":evolution.upper_ticks,
            "rate_ticks_per_minute":evolution.rate_ticks_per_minute,"rate_scale":evolution.rate_scale}
    allocation=getattr(rule,"reviewed_allocation",None)
    if allocation is not None:
        record["native"]={"family":"allocation","resource":attr(allocation.resource_attribute),
            "policy":allocation.policy,"stock_ticks":allocation.stock_ticks,
            "capacity_ticks":allocation.capacity_ticks,"claimant_count":len(allocation.claimants)}
    graded=getattr(rule,"graded_check",None)
    if graded is not None:
        record["native"]={"family":"graded_check","mode":graded.mode,
            "outcomes":{name:{"minutes":getattr(graded,name).minutes,
                "costs":[effect(x) for x in getattr(graded,name).costs],
                "effects":[effect(x) for x in getattr(graded,name).effects]}
                for name in ("executed_failure","partial","success")}}
    check=rule.objective_check
    if check is not None:
        record["check"]={"capability":attr(check.capability_attribute),"unit":check.unit}
    return record


def template_record(template) -> dict:
    """Existing finite URC dimension, including the native field identity."""
    return {"template_id": template.id, "family": template.family,
            "scope": template.scope, "field_path": ".".join(template.path),
            "description": template.description,
            "options": [{"id": k, "label": label, "value": value}
                        for k, label, value in template.options]}


# Classification must independently authorize the *intent*, not execution.
INTENT_CRITERIA = {
    "execute": "玩家当前明确要求实际执行一个自身的单步行动；不是询问、计划、假设或叙述",
    "nonexecution": "询问、考虑、计划、条件、否定、叙述、引述他人或不要求当前实际行动",
    "uncertain": "意图不明确或超出单步行动，不能确认执行",
}


def clarification_turn(request, route):
    """Truthful non-executing feedback, derived from server route status."""
    from app.schemas import StoryTurn
    reason = getattr(route, "reason", None)
    messages = {
        "jev_unavailable": "JEV 暂不可用，未执行行动。",
        "budget_skipped_jev": "当前预算不足以判断这个行动，未执行行动。",
        "jev_request_failed": "JEV 请求未成功，未执行行动。",
        "jev_invalid_request": "当前候选规则超出可安全判断的范围，未执行行动。",
        "jev_low_confidence": "尚不能确认行动与可用规则完全一致，未执行行动。",
        "jev_escalated": "无法确认完整匹配的行动，未执行行动。",
    }
    if route is not None and route.semantic_confirmation:
        return StoryTurn(chapter="行动待确认",narration="找到可能符合要求的已审核行动，尚未执行，世界状态没有改变。",
                         speaker_name=request.world.protagonist_name,speaker_role=request.world.protagonist_role,
                         dialogue="请核对具体行动及固定参数，选择确认后才会执行。",choices=[])
    return StoryTurn(chapter="行动待明确",
                     narration=messages.get(reason,"未找到可确认的匹配行动，世界状态没有改变。"),
                     speaker_name=request.world.protagonist_name,
                     speaker_role=request.world.protagonist_role,
                     dialogue="请明确行动、对象和必要参数，或输入“查找行动：规则名称”“推荐行动：目标”再确认。",
                     choices=[])


# Exact bounded input evidence, never inferred by a model.
import re

_NUMBER = r"(?:[0-9]{1,3}|[零一二两三四五六七八九十]{1,3})"
_DURATION = re.compile(rf"(?P<action>.+?)(?P<duration>{_NUMBER}\s*(?:个)?小时半|半(?:个)?小时|{_NUMBER}\s*(?:个)?小时(?:\s*{_NUMBER}\s*分钟)?|{_NUMBER}\s*分钟)\s*[。！!]?")


def _integer(text):
    if text.isascii() and text.isdigit():
        return int(text)
    digits=dict(zip("零一二三四五六七八九",range(10)))
    digits["两"]=2
    if text in digits:
        return digits[text]
    if text.count("十")==1:
        left,right=text.split("十")
        if left in ("","一","二","三","四","五","六","七","八","九") and right in ("","一","二","三","四","五","六","七","八","九"):
            return (digits[left] if left else 1)*10+(digits[right] if right else 0)
    raise ValueError("not an exact supported integer")


def duration_minutes(value):
    """Recognize a complete duration expression; no rounding or guessing."""
    text=re.sub(r"\s+","",value)
    if text in {"半小时","半个小时"}:
        return 30
    match=re.fullmatch(rf"({_NUMBER})(?:个)?小时(?:(半)|({_NUMBER})分钟)?",text)
    try:
        if match:
            hours,half,minutes=match.groups()
            amount=_integer(minutes) if minutes is not None else 0
            if amount>=60:
                return None
            total=_integer(hours)*60+(30 if half else amount)
        else:
            match=re.fullmatch(rf"({_NUMBER})分钟",text)
            if match is None:
                return None
            total=_integer(match[1])
    except ValueError:
        return None
    return total if 1<=total<=720 else None


def split_duration(text):
    """Single exact trailing duration, preserving the original action text."""
    match=_DURATION.fullmatch(text.strip())
    if not match:
        return None
    action=match["action"].strip()
    # The action part must not contain another duration or quantity.
    if (not action or re.search(r"[0-9０-９]|分钟|小时|时辰|半天|[一二两三四五六七八九十百千万]+(?:次|份|个|天|年|月|秒)",action)):
        return None
    minutes=duration_minutes(match["duration"])
    return (action,minutes) if minutes is not None else None


# R1: reuse the existing F4 effect bound, adding a relative cap for
# automatic execution. Unknown/unbounded or probabilistic effects require
# a normal F8 confirmation, not a model's assertion of low risk.
MIN_CONFIRMATION_CONFIDENCE = 0.50


def automatic_ordinary(package, action_id):
    from app.services.rule_engine import ActionRule
    from app.services.task_routing import _high_impact
    rule=package.actions[action_id]
    if (type(rule) is not ActionRule or rule.success_percent!=100
            or not 1<=rule.minutes<=60 or _high_impact(rule,rule.label.casefold())):
        return False
    amounts={}
    for e in (*rule.costs,*rule.success_effects,*rule.failure_effects):
        if e.role!="actor" or e.op!="add" or type(e.value) is not int:
            return False
        amounts[e.attribute]=amounts.get(e.attribute,0)+abs(e.value)
    work=rule.objective_work
    if work is not None:
        # A conservative per-attribute bound, never an outcome estimate.
        bound=work.effect_bound(rule.minutes)
        for key in (work.output_attribute,*(x.attribute for x in work.inputs)):
            amounts[key]=amounts.get(key,0)+bound
    if not amounts:
        return False
    for key,amount in amounts.items():
        spec=package.attributes.get(key)
        if (spec is None or spec.kind!="integer" or spec.minimum is None
                or spec.maximum is None or 5*amount>spec.maximum-spec.minimum):
            return False
    return True


def interactive_criteria(records):
    import json
    return {
        "none":"当前没有完全满足玩家所提交要求的规则；不得用近似规则代替",
        "ambiguous":"无法区分多个可能的行动，或要求的对象、数量、效果不清楚",
        "nonexecution":"玩家在询问、否定、转述、假设、回顾、未来计划，或者明确表示不在本回合实施",
        **{key:json.dumps(record,ensure_ascii=False,separators=(",",":")) for key,record in records.items()},
    }


def confirmation_options(world,state,route,*,scope,contest_review=None):
    """Translate only a previously admitted suggestion into current F8 tokens."""
    if route is None or not route.semantic_confirmation:
        return None
    from app.services.jse_discovery import rebind_recommendation
    return list(rebind_recommendation(world,state,route.semantic_confirmation,
        scope=scope,contest_review=contest_review))


# P2: lexical fences must distinguish words from individual characters.
# These are bounded grammatical exceptions, not scenario-specific aliases.
_NEUTRAL_BIE=("识别","辨别","鉴别","区别","分别","类别","性别","个别","特别","级别","差别","辨识")
_CHECK_COMPLEMENT=re.compile(r"^(?:我想|我要|我准备|我打算|我希望|我决定|我选择)?(?:检验|检查|核验|测试|验证|核对|测定|检测|评估)[\u4e00-\u9fff]{1,20}是否[\u4e00-\u9fff]{1,12}$")
_OBSERVATION=re.compile(r"^(?:我想|我要|我准备|我打算|我希望|我决定|我选择)?(?:查看|观察|了解|核查|查询|检验|检查|核验|测试|验证|核对|测定|检测|评估)")


def lexical_text(text):
    """Only neutral occurrences of the negation character 别 are masked."""
    for word in _NEUTRAL_BIE:
        text=text.replace(word,word.replace("别","辨"))
    return text


def embedded_check(text):
    """A single check action can contain an indirect yes/no complement."""
    return bool(_CHECK_COMPLEMENT.fullmatch(text.strip().rstrip("。！!")))


def cautious_input(text):
    """Broaden retrieval, not automatic permission, for newly admitted forms."""
    text=text.strip().rstrip("。！!")
    return bool(embedded_check(text) or _OBSERVATION.match(text)
                or re.match(r"^(?:我想|我要|我准备|我打算|我希望|我决定|我选择)?先",text))


def action_rank(text, record):
    """Stable lexical evidence only; all candidates remain available.

    Common characters get no credit on their own; typed effect labels
    contribute less than the reviewed action name. No invented synonyms.
    """
    def grams(s):
        s=re.sub(r"[^\w\u4e00-\u9fff]","",s.casefold())
        return {s[i:i+2] for i in range(len(s)-1)}
    q=grams(text)
    label=record["label"]
    score=4*len(q & grams(label))
    for e in (*record.get("success_effects",[]),*record.get("costs",[])):
        score+=len(q & grams(e["attribute"]["label"]))
    return score
