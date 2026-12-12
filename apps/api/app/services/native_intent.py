"""WCR: finite, player-visible natural-language aliases for existing native actions.

No model-selected execution, no inferred parameters, no new settlement writer.
Only a unique whole-input match to a current menu entry (or an explicitly
specified creation form) may enter the existing command consumer.
"""
from __future__ import annotations
import re

PREFIXES=("组织 ","组织治理 ","组织关系 ","组织权限 ","组织演化 ","权益 ")
KINDS={"组织":"organization","部门":"department","派系":"faction","联盟":"alliance","公司":"organization","企业":"organization","社团":"organization","宗门":"organization"}
INTENT_PREFIXES=("我想","我要","我选择","我决定","请执行","执行","我想要执行","我要执行","我决定执行","请帮我执行")
UNSAFE=re.compile(r"不|别|不要|拒绝|取消|停止|撤销|撤回|如果|假如|是否|能否|怎么|为何|为什么|可否|能不能|可不可以|先.+再|然后|同时|或者|还是|[？?；;\n\r]")
# Creation parameters are literal input, never chosen by the model. Quotation
# makes the name boundary explicit; no inferred partners or capital amounts.
CREATE=re.compile(r"(?:我要|我决定|我选择)?在(.{1,80}?)(?:创建|成立|创立|组建)(组织|部门|派系|联盟|公司|企业|社团|宗门)[“「『]([^”」』\s]{1,80})[”」』](?:[，,]共同创办人[“「『]([^”」』]{1,80})[”」』])?")


def _norm(value):
    return " ".join(value.strip().rstrip("。！!").strip().split()).casefold()


def _panel(world,state,*,focus=""):
    from app.services.ui_actions import catalogue
    try:
        return catalogue(world,state,all_information=False,institutions=True,focus=focus)
    except (ValueError,TypeError,KeyError,StopIteration,AttributeError):
        return {"actions":[],"terms":[],"forms":[],"institution_targets":{}}


def rights_alias(term):
    """A complete, exact, user-readable signing request for an admitted term.

    Include the principal, pool, parties, amount and units. No bare 'buy'
    alias, no conversion of shares or cash, no inferred party.
    """
    if term.get("withdraw"):
        return None
    required=("name","operation","principal","target","units","cash")
    if any(term.get(k) is None for k in required):
        return None
    source=term.get("source") or "无转出方"
    recipient=term.get("recipient") or "无接收方"
    quote=f"，报价周期{term['quote_period']}" if term.get("quote_period") is not None else ""
    return (f"以{term['principal']}身份确认{term['name']}的{term['operation']}条款"
            f"（标的{term['target']}，{source}至{recipient}，份额{term['units']}，金额{term['cash']}{term.get('cash_unit') or '资金单位'}{quote}）")


def quoted_rights_alias(term):
    """Round-trip only the complete currently displayed reviewed terms."""
    fields=[term.get(k) for k in ("principal","name","target")]
    fields.extend((term.get("source") or "无转出方",term.get("recipient") or "无接收方"))
    if any(not isinstance(v,str) or not v or len(v)>80 or any(c in v for c in "「」“”\n\r") for v in fields):
        return None
    if term.get("operation") not in {"转让","授予","增发","继承","收益分配"}:
        return None
    if any(type(term.get(k)) is not int or not 0<=term[k]<=999999999 for k in ("units","cash")):
        return None
    unit=term.get("cash_unit")
    if not isinstance(unit,str) or not unit or len(unit)>30 or re.search(r"[，,。！？；;\s]",unit):
        return None
    period=term.get("quote_period")
    if period is not None and (type(period) is not int or not 0<=period<=999999999):
        return None
    principal,pool,target,source,recipient=fields
    verb="撤回" if term.get("withdraw") else "确认"
    value=(f"以「{principal}」身份{verb}「{pool}」的{term['operation']}条款，"
           f"标的「{target}」，转出方「{source}」，接收方「{recipient}」，"
           f"份额{term['units']}份，金额{term['cash']}{unit}")
    if period is not None:
        value+=f"，报价周期{period}"
    return value if len(value)<=180 else None


def rights_trade_aliases(term):
    """Exact existing transfer; no inferred party, cash or units."""
    if term.get("withdraw") or term.get("quote_period") is not None or term.get("operation")!="转让":
        return []
    source,recipient,principal,target=(term.get(k) for k in ("source","recipient","principal","target"))
    units,cash=term.get("units"),term.get("cash")
    if (not all(isinstance(x,str) and x for x in (source,recipient,principal,target))
            or source==recipient or type(units) is not int or type(cash) is not int
            or units<=0 or cash<=0):
        return []
    unit=term.get("cash_unit") or "资金单位"
    if principal==recipient:
        return [f"以{principal}身份向{source}购买{target}的{units}份权益，支付{cash}{unit}",
                f"以{principal}身份从{source}购买{target}的{units}份权益，支付{cash}{unit}"]
    if principal==source:
        return [f"以{principal}身份向{recipient}出售{target}的{units}份权益，收取{cash}{unit}"]
    return []


def _menu_rows(panel):
    rows=[]
    terms={t["command"]:t for t in panel.get("terms",[]) if isinstance(t,dict) and "command" in t}
    for item in panel.get("actions",[]):
        command=item["command"]
        if not command.startswith(PREFIXES):
            continue
        # A raw ID-filled command remains available through its normal path.
        # For financial consent only the fully specified alias is accepted.
        term=terms.get(command,{})
        quoted=quoted_rights_alias(term)
        alias=(rights_alias(term) or quoted) if command.startswith("权益 ") else item["label"]
        if alias and len(alias)<=180 and _norm(alias)!=_norm(command):
            additional=rights_trade_aliases(term)
            if quoted and quoted!=alias:
                additional.append(quoted)
            rows.append({"command":command,"alias":alias,"group":item["group"],
                         "aliases":[a for a in additional if len(a)<=180]})
    forms=[{"organization":f["organization"],"name":f["name"],
            "kinds":[k for k in f["kinds"] if k in KINDS.values()],
            "members":f.get("members",[])}
           for f in panel.get("forms",[])][:12]
    return rows[:96],forms


def visible_intent_menu(world,state):
    return _menu_rows(_panel(world,state))


def _focused_intent_menu(world,state,action):
    """Use the existing UI2 selector to recover exact explicitly named actions.

    The global shortcut list is bounded; focused pages can expose additional
    admitted operations. Only a literally named unique visible institution
    is searched, never a guessed target, hidden principal or invented amount.
    Keep the old broad menu for existing exact aliases. Do not truncate
    ambiguous focused targets into a single guess.
    """
    base=_panel(world,state)
    rows,forms=_menu_rows(base)
    targets=base.get("institution_targets",{})
    named=[]
    text=_norm(action)
    for field,prefix in (("organizations","organization:"),("pools","rights:")):
        for item in targets.get(field,[]):
            name=_norm(item["name"])
            if name and name in text:
                named.append((name,prefix+item["id"]))
    # Names shared by two known targets cannot authorize focused lookup.
    if not named:
        return rows,forms
    if len(named)>3 or len({name for name,_ in named})!=len(named):
        return [],[]
    for _,focus in named:
        extra,extra_forms=_menu_rows(_panel(world,state,focus=focus))
        rows.extend(extra)
        forms.extend(extra_forms)
    # Unique commands/forms, not first-match selection. The caller checks
    # the complete input against the exact displayed aliases.
    return rows,forms


def resolve_native_intent(world,state,action):
    """Return only a unique explicit currently visible command, or None.

    Entire-input grammar is intentionally conservative. Questions, conditional
    requests, multiple actions, ordinary-rule label collisions and unknown
    parties stay on the original story route. Existing dedicated command
    consumers still perform the authoritative mutation and independent consent.
    """
    text=_norm(action)
    if not text or len(action)>180 or UNSAFE.search(action) or text.startswith(PREFIXES):
        return None
    if not (text.startswith((*INTENT_PREFIXES,"以","在")) or " · " in text):
        return None
    from app.services.world_profile import resolve_world_profile
    package=resolve_world_profile(world.world_bible).rule_package
    forms_of_text={text}
    for prefix in INTENT_PREFIXES:
        if text.startswith(prefix) and len(text)>len(prefix):
            forms_of_text.add(text[len(prefix):].strip())
    if package and any(_norm(rule.label) in forms_of_text for rule in package.actions.values()):
        return None
    # Avoid computing a broad institution catalogue in worlds with no native
    # institutional definitions at all.
    from app.services.oae_organization import CONFIG
    from app.services.urs_rights import CONFIG as RIGHTS
    if CONFIG not in world.world_bible.mechanics and not any(RIGHTS in e.components for e in world.world_bible.entities):
        return None
    rows,forms=_focused_intent_menu(world,state,action)
    matches={r["command"] for r in rows if any(_norm(a) in forms_of_text for a in [r["alias"],*r["aliases"]])}
    # Use original capitalization/characters for the new organization name.
    match=CREATE.fullmatch(action.strip().rstrip("。！!"))
    if match:
        name,kind,new_name,partner_names=match.groups()
        for form in forms:
            if form["name"]==name and KINDS[kind] in form["kinds"]:
                selected=[]
                if partner_names is not None:
                    names=partner_names.split("、")
                    if not 1<=len(names)<=8 or len(set(names))!=len(names):
                        continue
                    for partner in names:
                        candidates=[m["id"] for m in form["members"] if m["name"]==partner]
                        if len(candidates)!=1:
                            break
                        selected.append(candidates[0])
                    if len(selected)!=len(names) or len(set(selected))!=len(selected):
                        continue
                command=f"组织演化 创建 {form['organization']} {KINDS[kind]} {new_name}"
                if selected:
                    command+=" "+",".join(selected)
                if len(command)<=180:
                    matches.add(command)
    return next(iter(matches)) if len(matches)==1 else None


def resolve_reviewed_ordinary_intent(world,state,action,*,scope=None):
    """Explicit whole-label execution, not semantic similarity.

    Covers deterministic reviewed actions including objective work,
    production and economic rules. Never authorize a target, special
    structured selection, opportunity, composition, or high-impact action
    through this alias. F2/F3 still settle the canonical label.
    """
    from app.schemas import GameTurnRequest
    from app.services.task_routing import classify_player_task
    from app.services.world_profile import resolve_world_profile
    from app.services.opportunity_rules import is_opportunity_rule
    from app.services.rule_engine import ReviewedCompositionActionRule,DirectedContestActionRule
    if (len(action)>180 or UNSAFE.search(action) or not action.strip()):
        return None
    text=_norm(action)
    labels={text}
    for prefix in INTENT_PREFIXES:
        if text.startswith(prefix) and len(text)>len(prefix):
            labels.add(text[len(prefix):].strip())
    package=resolve_world_profile(world.world_bible).rule_package
    if package is None:
        return None
    matches=[(key,rule) for key,rule in package.actions.items() if _norm(rule.label) in labels]
    if len(matches)!=1:
        return None
    key,rule=matches[0]
    # Plain desire-prefixed ordinary actions retain the original F4 route.
    # Only exact reviewed Work-v1 labels need the special canonical bridge;
    # explicit execution commands retain the existing local alias admission.
    if text.startswith("我想") and not text.startswith("我想要执行") and rule.objective_work is None:
        return None
    if (text==_norm(rule.label) and action.strip()==rule.label
            or rule.requires_target or rule.same_location
            or rule.objective_contest is not None or rule.objective_allocation_gate is not None
            or isinstance(rule,(ReviewedCompositionActionRule,DirectedContestActionRule))
            or is_opportunity_rule(world,key)):
        return None
    from app.services.npl_composition_executor import player_plan_for_rule
    try:
        if player_plan_for_rule(world,key) is not None:
            return None
        policy=classify_player_task(GameTurnRequest(world=world,world_state=state,player_action=rule.label))
    except (ValueError,TypeError,KeyError,StopIteration):
        return None
    if policy.route!="local" or policy.candidate is None or policy.candidate.action_id!=key:
        return None
    # The same existing finite catalogue probes all conditions, costs and
    # protected capabilities; no guessed label/amount is ever executed.
    from app.services.structured_actions import _action_options
    action_scope = tuple(scope or ("native-ordinary","detached"))
    try:
        options=_action_options(world,state,action_scope,rule_keys={key},
            include_cohort_promotions=False,catalogue=True)
    except (ValueError,TypeError,KeyError,StopIteration):
        return None
    return rule.label if any(o.selection.action_id==key and o.target is None and o.label==rule.label for o in options) else None


def resolve_explicit_wait(world,state,action):
    """Bound an explicit time interval to the existing local clock action.

    Do not infer a duration from 'later', 'tomorrow', 'until success', rest,
    or a multi-action instruction. Never change the clock in this parser.
    """
    if len(action)>180 or UNSAFE.search(action):
        return None
    match=re.fullmatch(r"(?:我要|我决定|请)?(?:等待|等候|等)\s*([0-9]{1,3})\s*(分钟|小时|天)[。！!]?",action.strip())
    bound = split_duration(action)
    if match is None and (bound is None or not re.fullmatch(
            r"(?:我要|我决定|我想|我打算|我准备|请)?(?:等待|等候|等)",bound[0])):
        return None
    # A reviewed rule with this exact label may have explicit costs or
    # effects. Leave it to the existing ordinary-rule path.
    from app.services.world_profile import resolve_world_profile
    package=resolve_world_profile(world.world_bible).rule_package
    text=_norm(action)
    aliases={text}
    for prefix in (*INTENT_PREFIXES,"请"):
        if text.startswith(prefix):
            aliases.add(text[len(prefix):].strip())
    if package and any(_norm(rule.label) in aliases for rule in package.actions.values()):
        return None
    minutes=(int(match.group(1))*{"分钟":1,"小时":60,"天":1440}[match.group(2)]
             if match is not None else bound[1])
    if not 1<=minutes<=720:
        return None
    command=f"界面行动 {state.turn_index} 等待 {minutes}"
    from app.services.ui_actions import local_turn
    try:
        local_turn(world,state,command)
    except (ValueError,TypeError,KeyError,StopIteration,AttributeError):
        return None
    return command


# WP1: exact duration evidence, selectively ported from JSE; no model-authored values.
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


def resolve_local_view(world,state,action):
    """Exact public/self queries reuse existing read-only native consumers."""
    from app.services.world_profile import resolve_world_profile
    text=_norm(action)
    package=resolve_world_profile(world.world_bible).rule_package
    if package and any(_norm(rule.label)==text for rule in package.actions.values()):
        return None
    if text in {"查看我的权益","查询我的权益","查看权益","查询权益"}:
        return "权益 查看"
    match=re.fullmatch(r"(?:查看|查询)「([^「」\r\n]{1,80})」(?:组织|的组织信息)",action.strip().rstrip("。！!"))
    if not match:
        return None
    from app.services.oae_management import organization_view
    matches=[f.id for f in world.world_bible.factions if f.name==match[1]]
    if len(matches)!=1:
        return None
    try:
        if organization_view(world,state,matches[0]) is not None:
            return f"组织 {matches[0]} 查看"
    except (ValueError,TypeError,KeyError,StopIteration,AttributeError):
        pass
    return None


def duration_form_requested(world,action):
    """Recognize malformed explicit intervals without guessing their value."""
    text=action.strip().rstrip("。！!")
    text=re.sub(r"^(?:我要|我决定|我想|我打算|我准备|请)","",text,count=1)
    if re.match(r"^(?:等待|等候|等)(?:\s*[0-9０-９零一二两三四五六七八九十百千万半]+)",text):
        return True
    from app.services.world_profile import resolve_world_profile
    package=resolve_world_profile(world.world_bible).rule_package
    if package:
        return any(text.startswith(rule.label) and re.fullmatch(
            r"\s*[0-9０-９零一二两三四五六七八九十百千万半个小时分钟天时辰秒.]+",
            text[len(rule.label):] or "-") is not None for rule in package.actions.values())
    return False


def resolve_bound_native_intent(world,state,action):
    """One deterministic native binding interface shared by initial and final checks."""
    from app.services.jse_native_binding import resolve, resolve_mechanism
    return (resolve_explicit_wait(world,state,action)
            or resolve_local_view(world,state,action)
            or resolve_mechanism(world,state,action)
            or resolve(world,state,action)
            or resolve_native_intent(world,state,action))


def resolve_exact_reviewed_duration(world,state,action,*,scope):
    """Exact existing deterministic rule + matching fixed duration, no new rule."""
    bound=split_duration(action)
    if bound is None or UNSAFE.search(action):
        return None
    from app.schemas import GameTurnRequest
    from app.services.task_routing import classify_player_task
    from app.services.world_profile import resolve_world_profile
    from app.services.structured_actions import _action_options
    package=resolve_world_profile(world.world_bible).rule_package
    if package is None:
        return None
    text=_norm(bound[0])
    labels={text}
    for prefix in (*INTENT_PREFIXES,"我准备","我打算","请"):
        if text.startswith(prefix):
            labels.add(text[len(prefix):].strip())
    matches=[(key,rule) for key,rule in package.actions.items() if _norm(rule.label) in labels]
    if len(matches)!=1:
        return None
    key,rule=matches[0]
    if rule.minutes!=bound[1] or rule.requires_target or rule.same_location:
        return None
    from app.services.opportunity_rules import is_opportunity_rule
    from app.services.npl_composition_executor import player_plan_for_rule
    if is_opportunity_rule(world,key) or player_plan_for_rule(world,key) is not None:
        return None
    policy=classify_player_task(GameTurnRequest(world=world,world_state=state,player_action=rule.label))
    if policy.route!="local" or policy.candidate is None or policy.candidate.action_id!=key:
        return None
    options=_action_options(world,state,scope,rule_keys={key},include_cohort_promotions=False,catalogue=True)
    return rule.label if any(o.selection.action_id==key and o.target is None and o.label==rule.label
                             for o in options) else None
