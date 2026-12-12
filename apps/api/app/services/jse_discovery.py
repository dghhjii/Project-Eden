"""JSE A/B: read-only discovery of real F8 choices, not a second executor.

The player must explicitly select the returned F8 option. There is no
model-generated target, command, effect, or authority. The existing API
recomputes each selected option with the same scope and snapshot.
"""
from __future__ import annotations

import re
from app.services.world_profile import resolve_world_profile

_PREFIXES=("查找行动：","查找行动:","预览行动：","预览行动:")
_EXECUTION_PREFIXES=("执行「","我要执行「","我想执行「","请执行「")
_EXACT=re.compile(r"「([^「」\r\n]{1,80})」(?:[，,]对象「([^「」\r\n]{1,80})」)?(?:[，,]时长([^，,。\r\n]{1,30}))?(?:[，,](成本|产出)「([^「」\r\n]{1,80})」([0-9]{1,9}|[零一二两三四五六七八九十]{1,3})([^，,。\s]{1,30}))?")
MAX_KEYS=16


def requested(text):
    return text.strip().startswith((*_PREFIXES,*_EXECUTION_PREFIXES))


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
    original=text.strip().rstrip("。")
    execution=next((p for p in _EXECUTION_PREFIXES if original.startswith(p)),None)
    body=original[len(execution)-1:] if execution else original[5:].strip()
    match=_EXACT.fullmatch(body)
    duration=None
    effect_mode=attribute=amount=unit=None
    if match:
        query,target,duration,effect_mode,attribute,amount,unit=match.groups()
    elif not execution and re.fullmatch(r"[\u4e00-\u9fffA-Za-z0-9_-]{1,40}",body):
        query,target=body,None
    else:
        return ()
    package=resolve_world_profile(world.world_bible).rule_package
    if package is None:
        return ()
    exact={key for key,rule in package.actions.items() if rule.label==query}
    # Explicit execution may not select a substring or substitute another rule.
    keys=exact if execution or duration or effect_mode else (exact or {
        key for key,rule in package.actions.items() if query.casefold() in rule.label.casefold()})
    if not keys or len(keys)>MAX_KEYS or len(exact)>1:
        return ()
    if duration is not None or effect_mode is not None:
        if len(keys)!=1 or not _parameters_match(package,package.actions[next(iter(keys))],
                duration,effect_mode,attribute,amount,unit):
            return ()
    if target is not None and sum(x.name==target for x in (*world.world_bible.characters,*world.world_bible.factions))!=1:
        return ()
    from app.services.structured_actions import _action_options
    # Catalogue tokens are the existing exact-key F8 selection namespace.
    options=_action_options(world,state,scope,contest_review=contest_review,
        include_cohort_promotions=False,rule_keys=keys,catalogue=True)
    result=tuple(o for o in options if
        (o.target is None if target is None else o.target is not None and o.target.name==target)
        and (duration is None or not o.minutes_are_limit))
    # Do not offer a target chosen by the player neither explicitly nor via a
    # trusted UI selection. Dedicated promotions still use their own panel.
    if len({o.selection.action_id for o in result})!=len(result):
        return ()
    return result


def _parameters_match(package,rule,duration,effect_mode,attribute,amount,unit):
    if duration is not None or effect_mode is not None:
        from app.services.native_intent import duration_minutes, _integer
        from app.services.rule_engine import ActionRule
        if duration is not None:
            minutes=duration_minutes(duration)
            if minutes is None or rule.minutes!=minutes:
                return False
        if effect_mode is not None:
            # A quantity is only evidence of an exact fixed reviewed effect.
            # Dynamic, probabilistic or target-dependent amounts are never
            # equated to an authored constant or made into new parameters.
            if type(rule) is not ActionRule or rule.success_percent!=100 or any((
                    rule.objective_work,rule.objective_check,rule.objective_contest,
                    rule.objective_work_gate,rule.objective_allocation_gate)):
                return False
            attrs=[(key,spec) for key,spec in package.attributes.items()
                   if spec.label==attribute and spec.unit==unit and spec.kind=="integer"]
            if len(attrs)!=1:
                return False
            try:
                value=_integer(amount)
            except ValueError:
                return False
            attr=attrs[0][0]
            effects=rule.costs if effect_mode=="成本" else rule.success_effects
            matching=[e for e in effects if e.attribute==attr]
            if (value<=0 or len(matching)!=1 or matching[0].role!="actor"
                    or matching[0].op!="add" or type(matching[0].value) is not int
                    or matching[0].value!=(-value if effect_mode=="成本" else value)):
                return False
    return True


def diagnose_request(request):
    """Explain a failed exact lookup without granting or guessing authority.

    Only current authored labels and explicit supplied values are inspected.
    Do not disclose an unknown target, hidden NPC resources or private guards.
    """
    world,state=request.world,request.world_state
    package=resolve_world_profile(world.world_bible).rule_package
    if package is None:
        return "binding_configuration_unavailable",()
    text=request.player_action.strip().rstrip("。")
    execution=next((p for p in _EXECUTION_PREFIXES if text.startswith(p)),None)
    body=text[len(execution)-1:] if execution else text[5:].strip()
    match=_EXACT.fullmatch(body)
    if match is None:
        if execution:
            return "binding_invalid_argument",("action","parameters")
        return "no_unambiguous_local_rule",("action",)
    query,target,duration,effect_mode,attribute,amount,unit=match.groups()
    keys=[k for k,r in package.actions.items() if r.label==query]
    if not keys:
        return "binding_rule_not_found",("action",)
    if len(keys)!=1:
        return "no_unambiguous_local_rule",("action",)
    key=keys[0]
    rule=package.actions[key]
    from app.services.structured_actions import registered_consumer_for_rule,diagnose_rule_binding
    if registered_consumer_for_rule(rule) is None:
        return "binding_consumer_unavailable",()
    if rule.requires_target and target is None:
        return "binding_missing_argument",("target",)
    if target is not None and sum(x.name==target for x in (*world.world_bible.characters,*world.world_bible.factions))!=1:
        return "binding_target_unavailable",("target",)
    if not _parameters_match(package,rule,duration,effect_mode,attribute,amount,unit):
        return "binding_invalid_argument",("duration",) if duration is not None and not effect_mode else ("amount","unit")
    return diagnose_rule_binding(request,key),()


def preview(world,options):
    from app.schemas import StoryTurn
    return StoryTurn(chapter="行动检索",narration=("找到当前可用的已审核行动，尚未执行。"
        if options else "未找到完整匹配且当前可用的行动，世界状态没有改变。"),
        speaker_name=world.protagonist_name,speaker_role=world.protagonist_role,
        dialogue="核对行动与对象后选择确认；也可修改检索词。" if options else "请指定更明确的规则名称或对象，也可查看行动目录。",
        choices=[])

