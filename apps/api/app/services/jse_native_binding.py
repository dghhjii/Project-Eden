"""JSE03 explicit entity/value bindings to existing admitted native commands.

No guessed references, fuzzy match, model-authored parameter or new writer.
All matching uses the player-visible native catalogue; consumers repeat
permission, availability, and independent consent checks.
"""
from __future__ import annotations

import re

from app.services.native_intent import _norm, UNSAFE, _panel, _integer

_PREFIX = re.compile(r"^(?:我想|我要|我准备|我打算|我决定|请帮我|请)")
_MOVE = ("前往", "去往", "移动到", "走到")
# Bare 去 can also introduce a normal action (去修炼); do not fence it.
_NAME = r"[「“]([^」”\n\r]{1,80})[」”]"
_NUM = r"([0-9]{1,9}|[零一二两三四五六七八九十]{1,3})"
_TRADE = re.compile(
    rf"以{_NAME}身份(从|向){_NAME}(购买|出售){_NAME}的{_NUM}份权益[，,]标的{_NAME}[，,](支付|收取){_NUM}([^，,。！？；;\s]{{1,30}})"
)
_MEETING = re.compile(rf"在{_NAME}召开会议")
_INVITE = re.compile(rf"邀请{_NAME}加入{_NAME}")
_APPOINT = re.compile(rf"在{_NAME}提名{_NAME}为{_NAME}")
_MECHANISM = re.compile(rf"(使用|启动|暂停|恢复|领取|查看|删除){_NAME}机制")
_MECHANISM_GIFT = re.compile(rf"将{_NAME}机制赠予{_NAME}")
_MECHANISM_COPY = re.compile(rf"将{_NAME}机制复制为{_NAME}")
# Match the complete reviewed term, not the apparent economic verb. This
# includes dynamic investment issue quotes and withdrawal of own consent.
_TERM = re.compile(rf"以{_NAME}身份(确认|撤回){_NAME}的(转让|授予|增发|继承|收益分配)条款[，,]标的{_NAME}[，,]转出方{_NAME}[，,]接收方{_NAME}[，,]份额{_NUM}份[，,]金额{_NUM}([^，,。！？；;\s]{{1,30}})(?:[，,]报价周期{_NUM})?")
_ORG_MENU = re.compile(rf"在{_NAME}执行{_NAME}")
_ORG_PERSON_MENU = re.compile(rf"在{_NAME}针对{_NAME}执行{_NAME}")
_ORG_PAIR = re.compile(rf"让{_NAME}(?:与|向){_NAME}(结盟|解盟|合并)")
_ORG_PERSON = re.compile(rf"在{_NAME}(提议罢免|提议继任){_NAME}")
_ORG_TRANSFER = re.compile(rf"在{_NAME}由{_NAME}向{_NAME}交接职位")
_ORG_SINGLE = re.compile(rf"对{_NAME}(暂停经营|恢复经营|申请退出|提供秘密支持|撤回本人支持|申请解散)")
_ORG_AUTHORITY = re.compile(rf"在{_NAME}(委托|审批){_NAME}的{_NAME}权限")


def _literal_intent(action):
    # These fully anchored grammars carry their own polarity. Quoted labels
    # are literal reviewed data; a leading refusal or appended instruction
    # cannot match them. In particular withdrawal is an affirmative command.
    return _body(action)


def resolve_reviewed_term(world,state,action):
    if len(action)>180:
        return None
    match=_TERM.fullmatch(_literal_intent(action))
    if match is None:
        return None
    principal,verb,pool_name,op,target,source,recipient,units,cash,unit,period=match.groups()
    try:
        units,cash=_integer(units),_integer(cash)
        quote_period=_integer(period) if period is not None else None
        if not _unambiguous_party(world,principal):
            return None
        for party,empty in ((source,"无转出方"),(recipient,"无接收方")):
            if party!=empty and not _unambiguous_party(world,party):
                return None
        pool=_unique(_panel(world,state).get("institution_targets",{}).get("pools",[]),pool_name)
        if pool is None:
            return None
        panel=_institution_panel(world,state,"rights:"+pool["id"])
        available=_available_commands(panel)
        matches={t["command"] for t in panel.get("terms",[])
                 if t.get("command") in available and t.get("pool")==pool["id"]
                 and t.get("name")==pool_name and t.get("operation")==op
                 and bool(t.get("withdraw"))==(verb=="撤回")
                 and t.get("principal")==principal and t.get("target")==target
                 and (t.get("source") or "无转出方")==source
                 and (t.get("recipient") or "无接收方")==recipient
                 and type(t.get("units")) is int and t["units"]==units
                 and type(t.get("cash")) is int and t["cash"]==cash
                 and t.get("cash_unit")==unit
                 and t.get("quote_period")==quote_period}
        return next(iter(matches)) if len(matches)==1 else None
    except (ValueError,TypeError,KeyError,AttributeError,StopIteration):
        return None


def resolve_named_institution(world,state,action):
    """Resolve the reviewed public menu, including long-tail institutional ops."""
    if len(action)>180:
        return None
    body=_literal_intent(action)
    menu=_ORG_MENU.fullmatch(body)
    person_menu=_ORG_PERSON_MENU.fullmatch(body)
    pair=_ORG_PAIR.fullmatch(body)
    person_op=_ORG_PERSON.fullmatch(body)
    transfer=_ORG_TRANSFER.fullmatch(body)
    single=_ORG_SINGLE.fullmatch(body)
    authority=_ORG_AUTHORITY.fullmatch(body)
    if not any((menu,person_menu,pair,person_op,transfer,single,authority)):
        return None
    try:
        from app.services.npl3_spawn import project_world
        world=project_world(world,state)
        targets=_panel(world,state).get("institution_targets",{})
        def entity(field,name):
            row=_unique(targets.get(field,[]),name)
            return row["id"] if row and _unambiguous_party(world,name) else None
        def org(name): return entity("organizations",name)
        def person(name): return entity("people",name)
        match=next(m for m in (menu,person_menu,pair,person_op,transfer,single,authority) if m)
        fid=org(match[1])
        if fid is None:
            return None
        focus="organization:"+fid
        if menu or person_menu:
            cid=person(match[2]) if person_menu else ""
            if person_menu and cid is None:
                return None
            panel=_institution_panel(world,state,focus,cid)
            label=match[3] if person_menu else match[2]
            commands={a["command"] for a in panel.get("actions",[])
                      if a.get("label")==label and a["command"].startswith(
                          ("组织 ","组织治理 ","组织关系 ","组织权限 ","组织演化 "))}
            return next(iter(commands)) if len(commands)==1 else None
        if pair:
            other=org(pair[2])
            if other is None or other==fid:
                return None
            family="组织演化" if pair[3]=="合并" else "组织关系"
            command=f"{family} {pair[3]} {fid} {other}"
            panel=_institution_panel(world,state,focus)
        elif person_op:
            cid=person(person_op[3])
            if cid is None:
                return None
            command=(f"组织治理 罢免 {fid} {cid}" if person_op[2]=="提议罢免"
                     else f"组织演化 继承 {fid} {cid}")
            panel=_institution_panel(world,state,focus,cid)
        elif transfer:
            incumbent,successor=person(transfer[2]),person(transfer[3])
            if not incumbent or not successor or incumbent==successor:
                return None
            command=f"组织治理 交接 {fid} {incumbent} {successor}"
            panel=_institution_panel(world,state,focus,successor)
        elif authority:
            cid=person(authority[3])
            if cid is None:
                return None
            from app.services.oae_organization import policies
            from app.services.ui_institutions import ACTION_LABELS
            policy=policies(world).get(fid)
            if policy is None:
                return None
            keys={key for office in policy.offices.values() for key in office.actions
                  if authority[4] in (key,ACTION_LABELS.get(key))}
            if len(keys)!=1:
                return None
            command=f"组织权限 {authority[2]} {fid} {cid} {next(iter(keys))}"
            panel=_institution_panel(world,state,focus,cid)
        else:
            panel=_institution_panel(world,state,focus)
            op=single[2]
            commands={
                "暂停经营":(f"组织 {fid} 暂停",f"组织治理 暂停经营 {fid}"),
                "恢复经营":(f"组织 {fid} 恢复",f"组织治理 恢复经营 {fid}"),
                "申请退出":(f"组织关系 退出 {fid}",),
                "提供秘密支持":(f"组织关系 支持 {fid}",),
                "撤回本人支持":(f"组织关系 撤回 {fid}",),
                "申请解散":(f"组织演化 解散 {fid}",),
            }[op]
            found=set(commands)&_available_commands(panel)
            return next(iter(found)) if len(found)==1 else None
        return command if command in _available_commands(panel) else None
    except (ValueError,TypeError,KeyError,AttributeError,StopIteration):
        return None



def resolve_mechanism(world,state,action):
    """Bind one uniquely named current owned mechanism; no generated powers."""
    if len(action)>180:
        return None
    body=_body(action)
    match=_MECHANISM.fullmatch(body)
    gift=_MECHANISM_GIFT.fullmatch(body)
    copy=_MECHANISM_COPY.fullmatch(body)
    if not any((match,gift,copy)):
        return None
    from app.services.world_profile import resolve_world_profile
    package=resolve_world_profile(world.world_bible).rule_package
    if package and any(_norm(r.label) in {_norm(action),_norm(body)} for r in package.actions.values()):
        return None
    from app.services.npl3_configuration import panel
    try:
        current=panel(world,state)
        name=match[2] if match else (gift or copy)[1]
        items=[item for item in current["items"] if item["name"]==name]
        if len(items)!=1:
            return None
        item=items[0]
        if gift:
            # Do not predict or expose the other party's consent. Only bind
            # a visible recipient and a transferable reviewed mechanism.
            people=[p for p in current["disclosure_recipients"] if p["name"]==gift[2]]
            if (len(people)!=1 or not _unambiguous_party(world,gift[2])
                    or item["configuration"].get("transferable") is not True):
                return None
            return f"机制 {item['key']} 赠予 {people[0]['id']}"
        if copy:
            from app.services.npl3_mechanism import copy_definition
            key=copy[2]
            if not item["editable"] or re.fullmatch(r"[A-Za-z0-9_-]{1,48}",key) is None:
                return None
            # Detached existing admission; never commit a copy during lookup.
            copy_definition(world,state.model_copy(deep=True),item["key"],key)
            return f"机制 {item['key']} 复制 {key}"
        operation="使用" if match[1]=="启动" else match[1]
        if operation!="查看" and operation not in item["commands"]:
            return None
        return f"机制 {item['key']} {operation}"
    except (ValueError,TypeError,KeyError,AttributeError,StopIteration):
        return None

def _body(action):
    return _PREFIX.sub("", action.strip().rstrip("。！!").strip(), count=1)


def reserved_input(action):
    """Prevent a failed explicit binding from becoming a nearby ordinary rule.

    WP1 uses this fence only for explicit parameter-bearing native forms.
    Exact reviewed ordinary labels retain their dedicated admission.
    """
    body=_body(action)
    return (body.startswith(_MOVE) or body.startswith(("去「","去“"))
            or (body.startswith(("将「","将“")) and "机制" in body)
            or (body.startswith(("让「","让“","对「","对“")) and any(
                word in body for word in ("结盟","解盟","合并","经营","退出","支持","解散")))
            or (body.startswith(("查看「","查询「","查看“","查询“")) and
                body.endswith(("组织","的组织信息")))
            or (body.startswith(("使用「","使用“","启动「","启动“","暂停「","暂停“",
                "恢复「","恢复“","领取「","领取“","查看「","查看“","删除「","删除“")) and body.endswith("机制"))
            or body.startswith(("以「","以“","邀请「","邀请“"))
            or (body.startswith(("在「","在“")) and any(x in body for x in ("召开会议","提名","执行","提议罢免","提议继任","交接职位","委托","审批"))))


def _unique(items, name):
    matches=[x for x in items if x.get("name")==name]
    return matches[0] if len(matches)==1 else None


def _unambiguous_party(world, name):
    # Refuse duplicate identities rather than guess a visible or hidden one.
    # The count alone is not surfaced to the player.
    return sum(x.name==name for x in (*world.world_bible.characters,*world.world_bible.factions))==1


def _available_commands(panel):
    return {row["command"] for row in panel.get("actions",[])}


def _institution_panel(world,state,focus,person=""):
    from app.services.ui_actions import catalogue
    return catalogue(world,state,all_information=False,institutions=True,
                     focus=focus,person=person)


def resolve(world,state,action):
    """Return a single native command, or no binding; never execute here."""
    # Full-input explicit grammars are evaluated before the legacy broad
    # lexical veto (which intentionally rejects words such as 撤回).
    from app.services.world_profile import resolve_world_profile
    package=resolve_world_profile(world.world_bible).rule_package
    if package and any(_norm(r.label) in {_norm(action),_norm(_body(action))} for r in package.actions.values()):
        return None
    exact=resolve_reviewed_term(world,state,action) or resolve_named_institution(world,state,action)
    if exact is not None:
        return exact
    if len(action)>180 or UNSAFE.search(action):
        return None
    if not reserved_input(action):
        return None
    body=_body(action)
    try:
        if body.startswith(_MOVE) or body.startswith(("去「","去“")):
            from app.services.ui_actions import _player,_known_locations,_destinations,local_turn
            actor=_player(world)
            if actor is None:
                return None
            known=_known_locations(world,state,actor)
            matches=[x for x in world.world_bible.locations if x.id in known and
                     (any(body==p+x.name for p in _MOVE) or
                      any(body==p+q+x.name+end for p in (*_MOVE,"去")
                          for q,end in (("「","」"),("“","”"))))]
            if (len(matches)!=1 or sum(l.name==matches[0].name for l in world.world_bible.locations)!=1
                    or matches[0].id not in _destinations(world,state,actor)):
                return None
            command=f"界面行动 {state.turn_index} 移动 {matches[0].id}"
            local_turn(world,state,command)
            return command
        base=_panel(world,state)
        targets=base.get("institution_targets",{})
        organizations=targets.get("organizations",[])
        people=targets.get("people",[])
        pools=targets.get("pools",[])
        match=_MEETING.fullmatch(body)
        if match:
            org=_unique(organizations,match[1])
            if org is None or not _unambiguous_party(world,org["name"]):
                return None
            command=f"组织 {org['id']} 会议"
            panel=_institution_panel(world,state,"organization:"+org["id"])
            return command if command in _available_commands(panel) else None
        match=_INVITE.fullmatch(body)
        if match:
            person=_unique(people,match[1])
            org=_unique(organizations,match[2])
            if (not person or not org or not _unambiguous_party(world,person["name"])
                    or not _unambiguous_party(world,org["name"])):
                return None
            command=f"组织关系 邀请 {org['id']} {person['id']}"
            panel=_institution_panel(world,state,"organization:"+org["id"],person["id"])
            return command if command in _available_commands(panel) else None
        match=_APPOINT.fullmatch(body)
        if match:
            org=_unique(organizations,match[1])
            person=_unique(people,match[2])
            if (not person or not org or not _unambiguous_party(world,person["name"])
                    or not _unambiguous_party(world,org["name"])):
                return None
            panel=_institution_panel(world,state,"organization:"+org["id"],person["id"])
            from app.services.oae_organization import policies
            policy=policies(world).get(org["id"])
            if policy is None:
                return None
            offices=[key for key,office in policy.offices.items() if office.title==match[3]]
            if len(offices)!=1:
                return None
            command=f"组织治理 任命 {org['id']} {offices[0]} {person['id']}"
            return command if command in _available_commands(panel) else None
        trade=_TRADE.fullmatch(body)
        if trade:
            principal,direction,counterparty,op,pool_name,units,target,flow,cash,unit=trade.groups()
            if (not _unambiguous_party(world,principal) or not _unambiguous_party(world,counterparty)
                    or principal==counterparty):
                return None
            if (direction,op,flow) not in {("从","购买","支付"),("向","购买","支付"),("向","出售","收取")}:
                return None
            units,cash=_integer(units),_integer(cash)
            if units<=0 or cash<=0:
                return None
            pool=_unique(pools,pool_name)
            if pool is None:
                return None
            panel=_institution_panel(world,state,"rights:"+pool["id"])
            source,recipient=(counterparty,principal) if op=="购买" else (principal,counterparty)
            available=_available_commands(panel)
            matches={t["command"] for t in panel.get("terms",[])
                     if t.get("command") in available and t.get("pool")==pool["id"]
                     and t.get("name")==pool_name and t.get("operation")=="转让"
                     and t.get("quote_period") is None and not t.get("withdraw") and t.get("principal")==principal
                     and t.get("source")==source and t.get("recipient")==recipient
                     and t.get("target")==target and type(t.get("units")) is int
                     and t["units"]==units and type(t.get("cash")) is int and t["cash"]==cash
                     and t.get("cash_unit")==unit}
            return next(iter(matches)) if len(matches)==1 else None
    except (ValueError,TypeError,KeyError,StopIteration,AttributeError):
        return None
    return None
