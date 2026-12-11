"""UI03/04: bounded local player action discovery and map navigation.
All authority remains in F3; no model, no new journal, no writes on discovery.
"""
import re

from app.schemas import StateDelta, StoryTurn
from app.services.oae_operations import clock


def _player(world):
    from app.services.npl3_mechanism import player
    return player(world)


def _known_locations(world,state,actor):
    from app.services.npl3_spaces import private_location_owner
    ids=set(state.explored_location_ids)
    if state.current_location_id:
        ids.add(state.current_location_id)
    ids.update(e.location_id for e in state.events if actor in e.known_by_character_ids and e.location_id)
    by={l.id:l for l in world.world_bible.locations}
    current=by.get(state.current_location_id)
    # Discover explicit nearby nodes, not the entire secret map.
    if current:
        ids.update(current.connections)
        if current.parent_location_id:
            ids.add(current.parent_location_id)
        ids.update(l.id for l in by.values() if l.parent_location_id==current.id or current.id in l.connections)
    # Show containing levels of known locations for navigation.
    for _ in range(6):
        ids.update(by[x].parent_location_id for x in list(ids) if x in by and by[x].parent_location_id)
    return {x for x in ids if x in by and private_location_owner(world,x) in (None,actor)}


def _destinations(world,state,actor):
    from app.services.npl_environment_task import location_available
    from app.services.npl3_spaces import private_location_owner
    by={l.id:l for l in world.world_bible.locations}
    current=by.get(state.current_location_id)
    if not current or private_location_owner(world,current.id) is not None:
        return set()
    direct=set(current.connections)
    if current.parent_location_id:
        direct.add(current.parent_location_id)
    direct.update(l.id for l in by.values() if l.parent_location_id==current.id or current.id in l.connections)
    # Legacy maps without hierarchy/edges support revisiting explored places.
    if not any(l.connections or l.parent_location_id for l in by.values()):
        direct.update(state.explored_location_ids)
    return {x for x in direct if x!=current.id and x in by and x in _known_locations(world,state,actor)
            and location_available(world,state,x)}


def local_turn(world,state,action):
    """Exact reserved command, never falls through to natural-language routing."""
    parts=action.strip().split()
    if len(parts)!=4 or parts[0]!="界面行动" or not parts[1].isascii() or not parts[1].isdigit() or len(parts[1])>12:
        raise ValueError("invalid interface action")
    if int(parts[1])!=state.turn_index:
        raise ValueError("stale interface action")
    actor=_player(world)
    from app.services.npl3_life import dead
    if actor is None or dead(world,state,actor):
        raise ValueError("player unavailable")
    destination=None
    if parts[2]=="等待" and re.fullmatch(r"[0-9]{1,3}",parts[3]):
        minutes=int(parts[3])
        if not 1<=minutes<=720:
            raise ValueError("invalid wait interval")
        label=f"等待 {minutes} 分钟"
    elif parts[2]=="移动" and parts[3] in _destinations(world,state,actor):
        destination=parts[3]
        label="前往"+next(l.name for l in world.world_bible.locations if l.id==destination)
        # Existing deterministic travel fallback's standard interval.
        # There is no distance/ETA field in WorldLocation.
        minutes=45
    else:
        raise ValueError("unavailable interface action")
    summary=f"玩家{label}。"
    delta=StateDelta(time_advance_minutes=minutes,current_location_id=destination,
        events=[{"id":f"ui-action-{state.turn_index+1}","summary":summary,
                 "location_id":destination or state.current_location_id,
                 "participant_character_ids":[actor],"importance":1}])
    turn=StoryTurn(chapter="时间与移动",narration=summary,speaker_name=world.protagonist_name,
        speaker_role=world.protagonist_role,dialogue="世界随行动继续演化。",choices=[])
    return turn,delta


def catalogue(world,state,*,all_information=False,include_opportunities=False,institutions=False,focus="",person=""):
    from app.services.npl3_spawn import project_world
    from app.services.npl3_life import dead
    from app.services.oae_organization import policies,organization_roster,permitted
    from app.services import oae_management as mg,oae2_governance as gov,oae2_membership as social,oae2_authority as authority,urs_transactions as rights,oae2_lifecycle as lifecycle
    world=project_world(world,state)
    actor=_player(world)
    out={"revision":state.turn_index,"all_information":all_information,"actions":[],"locations":[],"forms":[],"opportunities":[],"institution_targets":{"organizations":[],"pools":[],"people":[]},"terms":[]}
    if actor is None:
        return out
    known=_known_locations(world,state,actor)
    moves=_destinations(world,state,actor) if not dead(world,state,actor) else set()
    ids={l.id for l in world.world_bible.locations if all_information or l.id in known}
    for l in world.world_bible.locations:
        if l.id not in ids:
            continue
        out["locations"].append({"id":l.id,"name":l.name,"level":l.location_level,
            "parent":l.parent_location_id if l.parent_location_id in ids else None,
            "connections":[x for x in l.connections if x in ids],
            "current":l.id==state.current_location_id,"explored":l.id in state.explored_location_ids,
            "description":l.description if all_information or l.id in state.explored_location_ids or l.id==state.current_location_id else "",
            "move":f"界面行动 {state.turn_index} 移动 {l.id}" if l.id in moves else None,
            "minutes":45 if l.id in moves else None,
            "reason":None if l.id in moves or l.id==state.current_location_id else "当前没有已确认的直接通路或进入权限"})
    if include_opportunities:
        from app.services.ui_opportunities import project as opportunities
        out["opportunities"]=opportunities(world,state,actor,all_information)
    if dead(world,state,actor):
        return out
    org_focus=None
    pool_focus=None
    if institutions:
        from app.services.ui_institutions import selector,term_details
        out["institution_targets"]=selector(world,state,actor)
        targets=out["institution_targets"]
        if focus.startswith("organization:") and focus[13:] in {x["id"] for x in targets["organizations"]}:
            org_focus=focus[13:]
        elif focus.startswith("rights:") and focus[7:] in {x["id"] for x in targets["pools"]}:
            pool_focus=focus[7:]
        elif focus:
            return out
        if person and person not in {x["id"] for x in targets["people"]}:
            return out
    seen=set()
    def add(group,label,command,minutes=0):
        if len(out["actions"])>=96 or command in seen or len(command)>180:
            return
        seen.add(command)
        out["actions"].append({"group":group,"label":label,"command":command,"minutes":minutes})
    names={c.id:c.name for c in world.world_bible.characters}
    factions={f.id:f.name for f in world.world_bible.factions}
    def friendly(command):
        return " ".join(names.get(token,factions.get(token,token)) for token in command.split())
    if pool_focus:
        for choice in rights.player_choices(world,state,limit=64,pool_id=pool_focus):
            if choice.label!="权益 查看":
                add("权益交易",friendly(choice.label),choice.label)
        out["terms"]=term_details(world,state,actor,[a["command"] for a in out["actions"]])
        return out
    for service,group in ((gov,"治理与表决"),(social,"组织关系"),(authority,"授权审批"),(rights,"权益交易")):
        if org_focus and service in (rights,social):
            continue
        kwargs={"limit":64 if org_focus else 24 if service is rights or service is authority else 18}
        if org_focus and service in (gov,authority):
            kwargs["faction_id"]=org_focus
        if org_focus and person and service is authority:
            kwargs["recipient_id"]=person
        for choice in service.player_choices(world,state,**kwargs):
            if choice.label!="权益 查看":
                add(group,friendly(choice.label),choice.label)
    if institutions:
        out["terms"]=term_details(world,state,actor,[a["command"] for a in out["actions"] if a["group"]=="权益交易"])
    # Reuse the exact existing management and governance gates. Do not call
    # settle on unknown NPC willingness or reveal predicted ballot outcomes.
    configs=policies(world)
    roots=lifecycle.configured(world)
    from app.services.oae2_lifecycle import _replay
    groups,_,closed=_replay(world,state) if roots else ({},{},set())
    known_people={actor}
    known_people.update(p.character_id for p in state.npc_presence if state.current_location_id and p.location_id==state.current_location_id)
    known_people.update(r.character_id for r in state.relationships)
    for e in state.events:
        if actor in e.known_by_character_ids:
            known_people.update(e.participant_character_ids)
            known_people.update(ref.id for ref in [e.actor_ref,*e.target_refs] if ref and ref.kind=="character")
    # Governance can be exercised by external shareholders / sovereigns /
    # authorized representatives without membership or management privileges.
    # Bound expensive motion probes across the whole menu.
    from app.services import urs_governance as ug
    remaining=128
    def motion(fid,op,args,label,command):
        nonlocal remaining
        if remaining<=0 or len(out["actions"])>=96:
            return
        remaining-=1
        try:
            gov.admissible_motion(world,state,actor,op,args)
        except (ValueError,TypeError,KeyError,AttributeError,StopIteration):
            return
        add("治理与表决",label,command)
    for fid,policy in sorted(configs.items()):
        if org_focus and fid!=org_focus:
            continue
        view=mg.organization_view(world,state,fid)
        if policy.governance and remaining>0:
            members,offices=organization_roster(world,state,fid)
            bound=ug.binding(world,fid,state)
            if view is not None or bound is not None:
                eligible=set(policy.offices)
                if bound is not None and policy.governance.mode=="vote":
                    eligible={office for office in eligible
                              if actor in (ug.electorate(world,state,fid,office,members,offices,policy.governance) or {})}
                # For formation mandates, the reviewed motion gate may
                # admit a representative's known candidate outside this roster.
                candidates=known_people if bound is not None else members&known_people
                title=factions.get(fid,fid)
                incumbents=sorted(set(offices)&known_people)
                if person and person in incumbents:
                    incumbents=[person,*[x for x in incumbents if x!=person]]
                for incumbent in incumbents if person else incumbents[:16]:
                    if offices[incumbent] not in eligible:
                        continue
                    if not person or person==incumbent:
                        motion(fid,"revoke",(fid,incumbent),f"{title} · 提议罢免 {names.get(incumbent,incumbent)}",
                           f"组织治理 罢免 {fid} {incumbent}")
                    for cid in sorted((candidates-{incumbent})&{person} if person else candidates-{incumbent})[:8]:
                        motion(fid,"transfer",(fid,incumbent,cid),f"{title} · {names.get(incumbent,incumbent)} 交接职位给 {names.get(cid,cid)}",
                               f"组织治理 交接 {fid} {incumbent} {cid}")
                for office in sorted(eligible):
                    for cid in sorted(candidates&{person} if person else candidates)[:16]:
                        motion(fid,"appoint",(fid,office,cid),f"{title} · 提名 {names.get(cid,cid)} 为 {policy.offices[office].title}",
                               f"组织治理 任命 {fid} {office} {cid}")
        if view is None:
            continue
        if org_focus:
            from app.services.npl_social_information import definitions
            for definition in definitions(world):
                approval="审批 "+definition.ref.id
                if mg.approval_proposal(world,state,(fid,approval)) is not None:
                    add("组织管理",f"{factions.get(fid,fid)} · "+approval,f"组织 {fid} {approval}")
        for choice in mg.command_choices(world,state,faction_id=fid):
            if choice.label!=f"组织 {fid} 查看" and choice.label.startswith((f"组织 {fid} ",f"组织治理 暂停经营 {fid}",f"组织治理 恢复经营 {fid}")):
                add("组织管理",friendly(choice.label),choice.label)
        members,offices=organization_roster(world,state,fid)
        if view["can_manage"]:
            # command_choices is intentionally truncated for Galgame dialogue.
            # The panel exposes additional supported management commands.
            from app.services.state_transition import resolve_npc_presence
            present={p.character_id for p in resolve_npc_presence(world,state.day_index,state.minute_of_day,state.npc_travel)
                     if p.location_id==state.current_location_id}
            if state.current_location_id and any(cid!=actor and cid in offices and permitted(world,state,fid,cid,"other") for cid in members & present):
                add("组织管理",f"{factions.get(fid,fid)} · 召开会议",f"组织 {fid} 会议")
            if policy.operating_shift:
                op="恢复" if view["paused"] else "暂停"
                if policy.governance and policy.governance.operating_decisions:
                    try:
                        gov.admissible_motion(world,state,actor,"resume" if view["paused"] else "pause",(fid,))
                    except (ValueError,TypeError,KeyError,AttributeError,StopIteration):
                        pass
                    else:
                        add("治理与表决",f"{factions.get(fid,fid)} · 提案{op}经营",f"组织治理 {op}经营 {fid}")
                else:
                    add("组织管理",f"{factions.get(fid,fid)} · {op}经营",f"组织 {fid} {op}")
        root=roots.get(groups.get(fid,{}).get("root",fid))
        if root and fid not in closed and actor in members:
            kinds=[k for k in root.kinds if k not in ("organization","department") or view["can_manage"]]
            if kinds:
                out["forms"].append({"organization":fid,"name":factions.get(fid,fid),"kinds":kinds,
                    "members":[{"id":cid,"name":names.get(cid,cid)} for cid in sorted((members&known_people)-{actor})],
                    "can_split":view["can_manage"]})
        if root and fid in groups and fid not in closed and groups[fid]["leader"]==actor and view["can_manage"]:
            # These commands are explicit proposals; do not query other
            # members' independent willingness on a read-only UI call.
            if policy.governance is None:
                for cid in sorted((members & known_people)-{actor})[:12]:
                    add("组织演化",f"{factions.get(fid,fid)} · 提议由 {names.get(cid,cid)} 继任",f"组织演化 继承 {fid} {cid}")
            if not lifecycle._referenced(world,state,fid) and not any(g["parent"]==fid and key not in closed for key,g in groups.items()):
                add("组织演化",f"{factions.get(fid,fid)} · 申请解散",f"组织演化 解散 {fid}")
                for other,g in sorted(groups.items()):
                    if other!=fid and other not in closed and g["root"]==groups[fid]["root"] and social._known_faction(world,state,actor,other):
                        add("组织演化",f"{factions.get(fid,fid)} · 申请合并至 {factions.get(other,other)}",f"组织演化 合并 {fid} {other}")
        social_policy=social.policy_for(world,state,fid)
        if social_policy:
            if social._permitted(world,state,fid,actor):
                for cid in sorted((known_people-members)&{person} if person else known_people-members)[:12]:
                    if social._present(world,state,actor,cid) and social._can_join(world,state,fid,cid):
                        add("组织关系",f"{factions.get(fid,fid)} · 邀请 {names.get(cid,cid)}",f"组织关系 邀请 {fid} {cid}")
                if social_policy.allow_alliance:
                    for other in sorted(configs):
                        if other==fid or not social._known_faction(world,state,actor,other):
                            continue
                        target_policy=social.policy_for(world,state,other)
                        if target_policy and target_policy.allow_alliance:
                            add("组织关系",f"{factions.get(fid,fid)} · 向 {factions.get(other,other)} 提出结盟",f"组织关系 结盟 {fid} {other}")
            if actor in members and social._can_leave(world,state,fid,actor):
                add("组织关系",f"{factions.get(fid,fid)} · 申请退出",f"组织关系 退出 {fid}")
    _,_,supports,alliances=social.history(state)
    for fid in sorted(configs):
        if org_focus and fid!=org_focus:
            continue
        p=social.policy_for(world,state,fid)
        if not p or not social._known_faction(world,state,actor,fid):
            continue
        if (actor,fid) in supports:
            add("组织关系",f"{factions.get(fid,fid)} · 撤回本人支持",f"组织关系 撤回 {fid}")
        elif p.allow_secret_support and social._rep(world,state,fid,exclude=actor,near=actor) is not None:
            add("组织关系",f"{factions.get(fid,fid)} · 提供秘密支持",f"组织关系 支持 {fid}")
    for pair,prior in alliances.items():
        if prior.expires<=clock(state):
            continue
        for fid,other in (pair,tuple(reversed(pair))):
            if org_focus and fid!=org_focus:
                continue
            if social._permitted(world,state,fid,actor) and social._known_faction(world,state,actor,other):
                add("组织关系",f"{factions.get(fid,fid)} · 提议与 {factions.get(other,other)} 解盟",f"组织关系 解盟 {fid} {other}")
    return out
