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
_MECHANISM = re.compile(rf"(使用|启动|暂停|恢复|领取|查看){_NAME}机制")


def resolve_mechanism(world,state,action):
    """Bind one uniquely named current owned mechanism; no generated powers."""
    if len(action)>180 or UNSAFE.search(action):
        return None
    match=_MECHANISM.fullmatch(_body(action))
    if not match:
        return None
    from app.services.world_profile import resolve_world_profile
    package=resolve_world_profile(world.world_bible).rule_package
    if package and any(_norm(r.label) in {_norm(action),_norm(_body(action))} for r in package.actions.values()):
        return None
    from app.services.npl3_configuration import panel
    try:
        items=[item for item in panel(world,state)["items"] if item["name"]==match[2]]
        if len(items)!=1:
            return None
        item=items[0]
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
            or (body.startswith(("使用「","使用“","启动「","启动“","暂停「","暂停“",
                "恢复「","恢复“","领取「","领取“","查看「","查看“")) and body.endswith("机制"))
            or body.startswith(("以「","以“","邀请「","邀请“"))
            or (body.startswith(("在「","在“")) and any(x in body for x in ("召开会议","提名"))))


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
    if len(action)>180 or UNSAFE.search(action):
        return None
    if not reserved_input(action):
        return None
    body=_body(action)
    from app.services.world_profile import resolve_world_profile
    package=resolve_world_profile(world.world_bible).rule_package
    if package and any(_norm(r.label) in {_norm(action),_norm(body)} for r in package.actions.values()):
        return None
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
                     and not t.get("withdraw") and t.get("principal")==principal
                     and t.get("source")==source and t.get("recipient")==recipient
                     and t.get("target")==target and type(t.get("units")) is int
                     and t["units"]==units and type(t.get("cash")) is int and t["cash"]==cash
                     and t.get("cash_unit")==unit}
            return next(iter(matches)) if len(matches)==1 else None
    except (ValueError,TypeError,KeyError,StopIteration,AttributeError):
        return None
    return None
