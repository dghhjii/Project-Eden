"""JSE A/B: read-only discovery of real F8 choices, not a second executor.

The player must explicitly select the returned F8 option. There is no
model-generated target, command, effect, or authority. The existing API
recomputes each selected option with the same scope and snapshot.
"""
from __future__ import annotations

import re
from app.services.jse_semantics import enabled
from app.services.world_profile import resolve_world_profile

_PREFIXES=("查找行动：","查找行动:","预览行动：","预览行动:","推荐行动：","推荐行动:")
MAX_KEYS=16


def requested(text):
    return enabled() and text.strip().startswith(_PREFIXES)


def discover(world,state,text,*,scope,contest_review=None):
    """Search only literal reviewed labels or an explicit quoted target.

    Broad discovery is bounded and refuses overflow rather than choosing
    a truncated arbitrary match. No outcome or hidden parameter is exposed.
    """
    if not requested(text) or len(text)>180:
        return ()
    from app.services.npl3_life import dead
    if dead(world,state):
        return ()
    body=text.strip()[5:].strip().rstrip("。")
    match=re.fullmatch(r"「([^「」\r\n]{1,80})」(?:[，,]对象「([^「」\r\n]{1,80})」)?",body)
    if match:
        query,target=match.groups()
    elif re.fullmatch(r"[\u4e00-\u9fffA-Za-z0-9_-]{1,40}",body):
        query,target=body,None
    else:
        return ()
    package=resolve_world_profile(world.world_bible).rule_package
    if package is None:
        return ()
    exact={key for key,rule in package.actions.items() if rule.label==query}
    keys=exact or {key for key,rule in package.actions.items() if query.casefold() in rule.label.casefold()}
    if not keys or len(keys)>MAX_KEYS or len(exact)>1:
        return ()
    if target is not None and sum(x.name==target for x in (*world.world_bible.characters,*world.world_bible.factions))!=1:
        return ()
    from app.services.structured_actions import _action_options
    # Catalogue tokens are the existing exact-key F8 selection namespace.
    options=_action_options(world,state,scope,contest_review=contest_review,
        include_cohort_promotions=False,rule_keys=keys,catalogue=True)
    result=tuple(o for o in options if
        (o.target is None if target is None else o.target is not None and o.target.name==target))
    # Do not offer a target chosen by the player neither explicitly nor via a
    # trusted UI selection. Dedicated promotions still use their own panel.
    if len({o.selection.action_id for o in result})!=len(result):
        return ()
    return result


def preview(world,options):
    from app.schemas import StoryTurn
    return StoryTurn(chapter="行动检索",narration=("找到当前可用的已审核行动，尚未执行。"
        if options else "未找到完整匹配且当前可用的行动，世界状态没有改变。"),
        speaker_name=world.protagonist_name,speaker_role=world.protagonist_role,
        dialogue="核对行动与对象后选择确认；也可修改检索词。" if options else "请指定更明确的规则名称或对象，也可查看行动目录。",
        choices=[])


def recommendation_requested(text):
    return enabled() and text.strip().startswith(("推荐行动：","推荐行动:"))


def recommendation_pool(world,state,text,*,scope,contest_review=None):
    """Optional literal scope narrows before probing; never truncate a pool."""
    if not recommendation_requested(text) or len(text)>180:
        return ()
    from app.services.npl3_life import dead
    if dead(world,state):
        return ()
    body=text.strip()[5:].strip()
    match=re.fullmatch(r"([^「」\r\n]{1,120}?)(?:[，,]范围「([^「」\r\n]{1,40})」)?(?:[，,]对象「([^「」\r\n]{1,40})」)?",body)
    if not match or not match[1].strip():
        return ()
    _,keyword,target=match.groups()
    package=resolve_world_profile(world.world_bible).rule_package
    if package is None:
        return ()
    keys={k for k,r in package.actions.items() if keyword is None or keyword.casefold() in r.label.casefold()}
    if not keys or len(keys)>MAX_KEYS:
        return ()
    if target is not None and sum(x.name==target for x in (*world.world_bible.characters,*world.world_bible.factions))!=1:
        return ()
    from app.services.structured_actions import _action_options
    options=_action_options(world,state,scope,contest_review=contest_review,
        include_cohort_promotions=False,rule_keys=keys,catalogue=True)
    options=tuple(o for o in options if o.selection.action_id in keys and
        (o.target is None if target is None else o.target is not None and o.target.name==target))
    return options if len(options)<=16 and len({o.selection.action_id for o in options})==len(options) else ()


async def recommend(world,state,text,*,scope,runtime,contest_review=None,port=None):
    """One existing JEV batch, read-only; returns an accounting-compatible route."""
    from app.services.decision_router import ActionRoute,_strict_semantic_answer
    from app.services.jev_client import JevClient
    from app.services.jev_port import prepare_jev_batch
    from app.services.budget_manager import check_runtime_budget
    from app.services.jse_semantics import action_record
    import json
    pool=recommendation_pool(world,state,text,scope=scope,contest_review=contest_review)
    refusal=ActionRoute(mode="deepseek",reason="no_unambiguous_local_rule",model="local-rule-engine")
    if not pool:
        return (),refusal
    client=port if port is not None else JevClient()
    if not client.configured:
        return (),refusal
    package=resolve_world_profile(world.world_bible).rule_package
    records={}
    choices={"none":"无完全符合的候选","ambiguous":"目标不明确或无法区分"}
    for i,option in enumerate(pool):
        key=f"option_{i}"
        # Target-bearing definitions are deliberately label-only; do not
        # export private combat or relationship parameters.
        record=({"label":option.label,"target":option.target.name,"minutes":option.minutes}
                if option.target is not None else action_record(package,option.selection.action_id))
        records[key]=record
        choices[key]=json.dumps(record,ensure_ascii=False,separators=(",",":"))
    context={"player_request":text,"candidates":records,
             "authority":"建议仅供明确确认；不执行、不修改参数或世界状态"}
    questions={"match":{"type":"choice","instructions":"只推荐完整满足目标、对象及固定参数的现有规则。不存在选 none；歧义选 ambiguous。不能以近似行动替代。","criteria":choices},
        "fit":{"type":"choice","instructions":"独立检查是否确有一个完整满足请求的候选，而非最相近的候选。","criteria":{
            "exact":"存在完整匹配，目标、对象、参数均一致","missing":"缺少完整匹配","uncertain":"目标或参数无法确定"}}}
    try:
        batch=prepare_jev_batch(context,questions)
        budget=check_runtime_budget(runtime.budget,"jev",json.dumps({"state":batch.state,"questions":batch.questions},ensure_ascii=False),240)
    except (ValueError,TypeError,KeyError):
        return (),refusal
    if not budget.allowed:
        return (),refusal
    try:
        result=await client.evaluate(context,questions)
    except Exception:
        return (),ActionRoute(mode="deepseek",reason="jev_request_failed",model=client.model,
                              usage={},estimated_cost_usd=budget.estimated_cost_usd)
    route=ActionRoute(mode="deepseek",reason="jev_escalated",model=result.model,
                      usage=result.usage,estimated_cost_usd=budget.estimated_cost_usd)
    selected,confidence=_strict_semantic_answer(result.answers.get("match"),choices)
    fit,fit_confidence=_strict_semantic_answer(result.answers.get("fit"),questions["fit"]["criteria"])
    if (selected not in records or fit!="exact" or min(confidence,fit_confidence)<.85
            or recommendation_pool(world,state,text,scope=scope,contest_review=contest_review)!=pool):
        return (),route
    return (pool[int(selected.removeprefix("option_"))],),route


def rebind_recommendation(world,state,options,*,scope,contest_review=None):
    """Reissue tokens after the ephemeral accounting-only projection."""
    if not options:
        return ()
    from app.services.structured_actions import _action_options
    live=_action_options(world,state,scope,contest_review=contest_review,
        include_cohort_promotions=False,rule_keys={o.selection.action_id for o in options},catalogue=True)
    def identity(o):
        return o.selection.action_id,o.label,o.minutes,o.minutes_are_limit,o.target
    result=tuple(o for o in live if any(identity(o)==identity(old) for old in options))
    return result if len(result)==len(options) else ()
