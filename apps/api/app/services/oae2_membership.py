"""D02: repeatable social agreements, using FactionState and accepted receipts.

Invitations and responses are separate turns. Support never grants membership
or office. Alliances are bilateral, bounded in game time and confer no office.
The journal records accepted occurrences, not a second writable roster.
"""
from typing import Literal
from pydantic import Field, StrictInt, StrictStr, StrictBool
from app.domain.entities import DomainModel, EntityRef, EntityState, EntityDefinition, EntityProvenance, ComponentInstance
from app.schemas import WorldEventRecord, Choice

KIND="oae_membership"
STATE="eden_oae2_membership_receipt"
PREFIX="oae2-social-"
MAX_RECEIPTS=128
MAX_PENDING=8
Operation=Literal["invite","alliance_offer","accept","reject","leave","support","withdraw","end_alliance"]

class MembershipPolicy(DomainModel):
    autonomous: StrictBool=True
    min_trust: StrictInt=Field(default=30,ge=0,le=100)
    invite_minutes: StrictInt=Field(default=120,ge=15,le=1440)
    alliance_minutes: StrictInt=Field(default=240,ge=15,le=1440)
    interval_minutes: StrictInt=Field(default=60,ge=15,le=1440)
    allow_defection: StrictBool=True
    allow_secret_support: StrictBool=True
    allow_alliance: StrictBool=True


class Receipt(DomainModel):
    turn: StrictInt=Field(ge=1)
    minute: StrictInt=Field(ge=0)
    operation: Operation
    actor: StrictStr=Field(min_length=1,max_length=64)
    faction: StrictStr=Field(min_length=1,max_length=64)
    recipient: StrictStr|None=Field(default=None,min_length=1,max_length=64)
    other: StrictStr|None=Field(default=None,min_length=1,max_length=64)
    offer: StrictStr|None=Field(default=None,max_length=96)
    expires: StrictInt|None=Field(default=None,ge=0)
    location: StrictStr|None=Field(default=None,max_length=64)
    autonomous: StrictBool=False


def clock(state):
    return (state.day_index-1)*1440+state.minute_of_day


def identity(r):
    from app.services.npl3_mechanism import digest
    return PREFIX+digest(r.model_dump(mode="json"))[:40]


def records(state):
    if state is None:
        return []
    result=[]
    for row in state.entity_states:
        if row.ref.kind!=KIND and STATE not in row.components:
            continue
        if (row.ref.kind!=KIND or set(row.components)!={STATE} or row.attributes
                or row.location_ref is not None or row.components[STATE].schema_version!=1):
            raise ValueError("invalid organization social receipt")
        r=Receipt.model_validate(row.components[STATE].data)
        if row.ref.id!=identity(r) or r.turn>state.turn_index or r.minute>clock(state):
            raise ValueError("invalid organization social identity")
        result.append(r)
    if len(result)>MAX_RECEIPTS or len({r.turn for r in result})!=len(result):
        raise ValueError("organization social receipt capacity or repeated turn")
    return sorted(result,key=lambda r:r.turn)


def runtime_definitions(world,state):
    return [EntityDefinition(ref=EntityRef(kind=KIND,id=identity(r)),name="组织社会回执",
        provenance=EntityProvenance(note="F3 accepted organization social occurrence")) for r in records(state)]


def policy_for(world,state,faction):
    from app.services.oae2_lifecycle import configured,_replay
    roots=configured(world)
    groups,_,closed=_replay(world,state)
    if faction in closed:
        return None
    root=groups[faction]["root"] if faction in groups else faction
    return roots[root].membership if root in roots else None


def history(state):
    """Validate offer/reply sequence and project only typed agreements."""
    offers={}
    answers={}
    support={}
    alliances={}
    for r in records(state):
        key=identity(r)
        if r.operation in {"invite","alliance_offer"}:
            if (r.recipient is None or r.recipient==r.actor or r.offer is not None
                    or r.expires is None or not r.minute<r.expires<=r.minute+1440
                    or r.other==r.faction or (r.operation=="alliance_offer" and r.other is None)):
                raise ValueError("invalid organization offer")
            if any(o.faction==r.faction and o.recipient==r.recipient and o.operation==r.operation
                   and o.other==r.other and k not in answers and o.expires>r.minute for k,o in offers.items()):
                raise ValueError("duplicate pending organization offer")
            if sum(k not in answers and o.expires>r.minute for k,o in offers.items())>=MAX_PENDING:
                raise ValueError("organization offer capacity")
            offers[key]=r
        elif r.operation in {"accept","reject"}:
            o=offers.get(r.offer)
            if (o is None or r.offer in answers or o.turn>=r.turn or o.expires<=r.minute
                    or (r.actor,r.recipient,r.faction,r.other)!=(o.recipient,o.actor,o.faction,o.other)):
                raise ValueError("invalid independent organization response")
            if r.operation=="accept" and o.operation=="alliance_offer":
                pair=tuple(sorted((o.faction,o.other)))
                if r.expires is None or not r.minute<r.expires<=r.minute+1440 or (
                    pair in alliances and alliances[pair].expires>r.minute):
                    raise ValueError("invalid active alliance")
                alliances[pair]=r
            elif r.expires is not None:
                raise ValueError("unexpected organization response expiry")
            answers[r.offer]=r
        elif r.operation in {"support","withdraw"}:
            if r.offer is not None or r.expires is not None or r.other is not None or r.recipient is None or r.recipient==r.actor:
                raise ValueError("invalid support occurrence")
            pair=(r.actor,r.faction)
            if r.operation=="support":
                if pair in support:
                    raise ValueError("duplicate support")
                support[pair]=r
            elif pair not in support or r.recipient!=support[pair].recipient:
                raise ValueError("unknown support withdrawal")
            else:
                support.pop(pair)
        elif r.operation=="end_alliance":
            pair=tuple(sorted((r.faction,r.other))) if r.other else ()
            prior=alliances.get(pair)
            if (prior is None or prior.expires<=r.minute or r.offer!=identity(prior)
                    or r.expires is not None or r.recipient is None or r.recipient==r.actor):
                raise ValueError("unknown active alliance")
            alliances.pop(pair)
        elif r.operation=="leave":
            if r.other is not None or r.offer is not None or r.expires is not None or r.recipient==r.actor:
                raise ValueError("invalid organization departure")
    return offers,answers,support,alliances


def membership_changes(state):
    offers,_,_,_=history(state)
    for r in records(state):
        if r.operation=="leave":
            yield r.turn,r.faction,r.actor,False
        elif r.operation=="accept" and offers[r.offer].operation=="invite":
            if r.other:
                yield r.turn,r.other,r.actor,False
            yield r.turn,r.faction,r.actor,True


def validate_continuation(before,after):
    old,new=records(before),records(after)
    if new[:len(old)]!=old or len(new)-len(old)>1 or any(r.turn!=after.turn_index for r in new[len(old):]):
        raise ValueError("organization social history cannot be rewritten")


def _player(world):
    from app.services.oae2_lifecycle import _player
    return _player(world)


def _location(world,state,actor):
    from app.services.oae2_lifecycle import _location
    return _location(world,state,actor)


def _live(world,state,actor):
    from app.services.npl3_life import dead
    return actor is not None and any(c.id==actor for c in world.world_bible.characters) and not dead(world,state,actor)


def _present(world,state,actor,other):
    loc=_location(world,state,actor)
    return bool(loc and _live(world,state,other) and loc==_location(world,state,other))


def _relation(state,actor,other):
    return next((r for r in state.npc_relationships if r.source_character_id==actor and r.target_character_id==other),None)


def _trust(state,actor,other):
    r=_relation(state,actor,other)
    return r.trust+r.respect//2-r.tension if r is not None else 0


def _rep(world,state,faction,*,exclude=None,near=None,prefer_npc=False):
    from app.services.oae_organization import organization_roster,permitted,policies
    members,offices=organization_roster(world,state,faction)
    p=policies(world)[faction]
    eligible=[x for x in members if x!=exclude and permitted(world,state,faction,x,"internal_reform")
              and (near is None or _present(world,state,near,x))]
    player = _player(world) if prefer_npc else None
    return min(eligible,key=lambda x:(-p.offices[offices[x]].rank,x==player,x)) if eligible else None


def _roster(world,state,faction):
    from app.services.oae_organization import organization_roster
    return organization_roster(world,state,faction)


def _permitted(world,state,faction,actor):
    from app.services.oae_organization import permitted
    return permitted(world,state,faction,actor,"internal_reform")


def _fixed_binding(world,state,faction,actor):
    """N03 fixed reviewed changes and funded contracts are not silently rebound.

    Only the affected party is fenced; unrelated actors remain recruitable.
    """
    from app.services import npl_social_information as n03
    for e in n03.definitions(world):
        _,spec,_=n03.config_for(world,e.ref.storage_key)
        if spec.faction_id==faction and spec.target_id==actor and spec.operation in {"membership_change","authority_change"}:
            return True
    from app.services.npl3_orders import contracts
    for _,spec,_ in contracts(world).values():
        if (faction,actor) in {(spec.seller_faction,spec.seller_actor),(spec.buyer_faction,spec.buyer_actor)}:
            return True
    return False


def contract_safe_office_change(world,state,faction,actor,new_office):
    """Keep a fixed contract's actor, membership and trade permission intact.

    A higher trade-capable office does not rebind the obligation. N03 reviewed
    membership/authority references remain protected without exception.
    """
    if not _fixed_binding(world,state,faction,actor):
        return True
    from app.services import npl_social_information as n03
    for e in n03.definitions(world):
        _,spec,_=n03.config_for(world,e.ref.storage_key)
        if spec.faction_id==faction and spec.target_id==actor and spec.operation in {"membership_change","authority_change"}:
            return False
    from app.services.oae_organization import policies,permitted
    policy=policies(world).get(faction)
    if not (policy and new_office in policy.offices and "trade" in policy.offices[new_office].actions
                and permitted(world,state,faction,actor,"trade")):
        return False
    if not policy.institution:
        return True
    # Role changes invalidate actor-bound grants. Do not strip an existing
    # contract representative of effective authority or contract capacity.
    if "trade" in policy.institution.controls:
        return False
    scope=policy.offices[new_office].jurisdictions.get("trade")
    if scope is None:
        return True
    if scope.approver_office is not None:
        return False
    from app.services.npl3_orders import contracts
    for _,spec,_ in contracts(world).values():
        if (faction,actor)==(spec.seller_faction,spec.seller_actor):
            target,resource,required=spec.buyer_faction,spec.goods,spec.max_quantity
        elif (faction,actor)==(spec.buyer_faction,spec.buyer_actor):
            target,resource,required=spec.seller_faction,spec.cash_attribute,spec.max_quantity*spec.unit_price
        else:
            continue
        if (scope.targets is not None and target not in scope.targets
                or scope.debit_limits is not None and scope.debit_limits.get(resource,0)<required):
            return False
    return True


def _can_leave(world,state,faction,actor):
    from app.services.oae2_lifecycle import _replay
    p=policy_for(world,state,faction)
    if p is None or actor not in _roster(world,state,faction)[0] or _fixed_binding(world,state,faction,actor):
        return False
    groups,_,_=_replay(world,state)
    # D04 owns the office-vacancy/appointment rules; don't leave a dynamic
    # group with a nonexistent leader. A static office is revoked on exit.
    return faction not in groups or groups[faction]["leader"]!=actor


def _can_join(world,state,faction,actor):
    return (policy_for(world,state,faction) is not None and actor not in _roster(world,state,faction)[0]
            and len(_roster(world,state,faction)[0])<100 and not _fixed_binding(world,state,faction,actor))


def _known_faction(world,state,actor,faction):
    from app.services.oae2_lifecycle import PREFIX as LIFE_PREFIX
    if not faction.startswith(LIFE_PREFIX):
        return True
    if actor in _roster(world,state,faction)[0]:
        return True
    ref=EntityRef(kind="faction",id=faction)
    return any(ref in e.target_refs and actor in e.known_by_character_ids for e in state.events)


def _summary(r,world,state):
    names={f.id:f.name for f in world.world_bible.factions}
    actors={c.id:c.name for c in world.world_bible.characters}
    name=names.get(r.faction,r.faction)
    if r.operation=="invite":
        return f"{actors[r.actor]}邀请{actors[r.recipient]}加入{name}"+("（转投）" if r.other else "")+"。"
    if r.operation=="alliance_offer":
        return f"{name}向{names[r.other]}提出临时联盟。"
    if r.operation=="accept":
        offers,_,_,_=history(state)
        o=offers[r.offer]
        return (f"{name}与{names[r.other]}达成临时联盟。" if o.operation=="alliance_offer"
                else f"{actors[r.actor]}同意加入{name}"+(f"，退出{names[r.other]}" if r.other else "")+"。")
    if r.operation=="reject":
        return f"{actors[r.actor]}拒绝{name}的提议。"
    if r.operation=="leave":
        return f"{actors[r.actor]}退出{name}。"
    if r.operation=="support":
        return f"{actors[r.actor]}私下表示支持{name}。"
    if r.operation=="withdraw":
        return f"{actors[r.actor]}撤回对{name}的私下支持。"
    return f"{name}结束与{names[r.other]}的联盟。"


def _refs(r):
    return [EntityRef(kind="faction",id=r.faction),*([EntityRef(kind="faction",id=r.other)] if r.other else []),
            *([EntityRef(kind="character",id=r.recipient)] if r.recipient else [])]


def _audience(r):
    return sorted({r.actor,*([r.recipient] if r.recipient else [])})


def validate_snapshot(world,state):
    journal=records(state)
    if not journal:
        return
    from app.services.npl3_spawn import project_world
    from app.services.oae2_lifecycle import records as life_records,configured,_replay
    world=project_world(world,state)
    roots=configured(world)
    groups,_,_=_replay(world,state)
    if not roots:
        raise ValueError("unreviewed organization social journal")
    offers,answers,_,_=history(state)
    if {r.turn for r in journal}&{r.turn for r in life_records(state)}:
        raise ValueError("multiple organization structural operations in one turn")
    people={c.id for c in world.world_bible.characters}
    factions={f.id for f in world.world_bible.factions}
    events={e.id:e for e in state.events}
    for r in journal:
        root=groups[r.faction]["root"] if r.faction in groups else r.faction
        if root not in roots or roots[root].membership is None:
            raise ValueError("unreviewed organization social history")
        if (r.actor not in people or r.recipient is not None and r.recipient not in people
                or r.faction not in factions or r.other is not None and r.other not in factions
                or r.autonomous!=(r.actor!=_player(world))):
            raise ValueError("invalid organization social participants")
        # Retired groups remain historical identities. Policy is checked at
        # settlement and replay; do not require a retired group to act.
        ev=events.get(identity(r))
        if ev is None:
            if len(state.events)<200 or r.turn>=state.turn_index:
                raise ValueError("missing accepted organization social event")
            continue
        if (ev.turn_index!=r.turn or (ev.day_index-1)*1440+ev.minute_of_day!=r.minute
                or ev.event_type!="faction_action" or ev.source_action_id!=ev.id
                or ev.location_id!=r.location or ev.actor_ref!=EntityRef(kind="character",id=r.actor) or ev.target_refs!=_refs(r)
                or ev.known_by_character_ids!=_audience(r) or ev.participant_character_ids!=_audience(r)):
            raise ValueError("invalid organization social event evidence")
    for fid in {fid for _,fid,_,_ in membership_changes(state)}:
        members,_=_roster(world,state,fid)
        rows=[r for r in state.faction_states if r.faction_id==fid]
        if len(rows)!=1 or sorted(rows[0].member_character_ids)!=sorted(members):
            raise ValueError("organization social roster differs from accepted changes")


def parse_command(text):
    parts=text.strip().split()
    if not parts or parts[0]!="组织关系":
        return None
    op={"邀请":"invite","拉拢":"invite","结盟":"alliance_offer","接受":"accept","拒绝":"reject",
        "退出":"leave","支持":"support","撤回":"withdraw","解盟":"end_alliance"}.get(parts[1] if len(parts)>1 else "")
    args=tuple(parts[2:])
    if op is None or len(args) not in ({"invite":{2,3},"alliance_offer":{2},"end_alliance":{2}}.get(op,{1})):
        raise ValueError("invalid organization social command")
    return op,args


def settle(world,state,actor,command,*,autonomous=False):
    from app.services.npl3_spawn import project_world
    from app.services.oae2_lifecycle import records as life_records,retired
    from app.services.oae_operations import append_receipt
    from app.services.oae2_governance import records as governance_records
    world=project_world(world,state)
    if (any(e.turn_index==state.turn_index and e.id.startswith(("oae2-campaign-","oae2-authority-")) for e in state.events)
            or not _live(world,state,actor) or autonomous!=(actor!=_player(world))
            or len(records(state))>=MAX_RECEIPTS or any(r.turn==state.turn_index for r in [*records(state),*life_records(state),*governance_records(state)])):
        raise ValueError("organization social turn unavailable")
    op,args=command
    now=clock(state)
    offers,answers,support,alliances=history(state)
    faction=args[0]
    recipient=other=offer=expires=None
    changes=[]
    if op in {"accept","reject"}:
        offer=args[0]
        o=offers.get(offer)
        if (o is None or offer in answers or o.recipient!=actor or o.turn>=state.turn_index or o.expires<=now):
            raise ValueError("no valid independent response")
        faction,other,recipient=o.faction,o.other,o.actor
        p=policy_for(world,state,faction)
        if p is None or not _present(world,state,actor,recipient) or not _permitted(world,state,faction,recipient):
            raise ValueError("inviter no longer authorized or present")
        if op=="accept":
            if o.operation=="invite":
                if not _can_join(world,state,faction,actor) or other and (not p.allow_defection or not _can_leave(world,state,other,actor)):
                    raise ValueError("membership change no longer legal")
                threshold=p.min_trust
                if other:
                    threshold=max(threshold,_trust(state,actor,_rep(world,state,other,exclude=actor))+15)
                if autonomous and _trust(state,actor,recipient)<threshold:
                    raise ValueError("independent NPC declined")
                if other:
                    changes.append((other,False))
                changes.append((faction,True))
            else:
                q=policy_for(world,state,other)
                if not p.allow_alliance or q is None or not q.allow_alliance or not _permitted(world,state,other,actor):
                    raise ValueError("alliance authority no longer legal")
                if autonomous and _trust(state,actor,recipient)<q.min_trust:
                    raise ValueError("independent NPC declined")
                expires=now+min(p.alliance_minutes,q.alliance_minutes)
    else:
        p=policy_for(world,state,faction)
        if p is None:
            raise ValueError("unreviewed organization social policy")
        if op=="invite":
            recipient=args[1]
            other=args[2] if len(args)==3 else None
            if (not _permitted(world,state,faction,actor) or actor==recipient or not _present(world,state,actor,recipient)
                    or not _can_join(world,state,faction,recipient) or other and (not p.allow_defection or other==faction
                    or not _can_leave(world,state,other,recipient))):
                raise ValueError("illegal organization invitation")
            expires=now+p.invite_minutes
        elif op=="alliance_offer":
            other=args[1]
            q=policy_for(world,state,other)
            if (other==faction or not p.allow_alliance or q is None or not q.allow_alliance
                    or not _known_faction(world,state,actor,other) or not _permitted(world,state,faction,actor)):
                raise ValueError("illegal alliance offer")
            recipient=_rep(world,state,other,exclude=actor,near=actor,prefer_npc=autonomous)
            if recipient is None:
                raise ValueError("no independent alliance representative")
            pair=tuple(sorted((faction,other)))
            if pair in alliances and alliances[pair].expires>now:
                raise ValueError("alliance already active")
            expires=now+min(p.invite_minutes,q.invite_minutes)
        elif op=="leave":
            if not _can_leave(world,state,faction,actor):
                raise ValueError("departure not available")
            recipient=_rep(world,state,faction,exclude=actor,near=actor)
            changes.append((faction,False))
        elif op=="support":
            if not p.allow_secret_support or not _known_faction(world,state,actor,faction):
                raise ValueError("support disabled or organization unknown")
            recipient=_rep(world,state,faction,exclude=actor,near=actor)
            if recipient is None or (actor,faction) in support or autonomous and _trust(state,actor,recipient)<p.min_trust:
                raise ValueError("support unavailable")
        elif op=="withdraw":
            prior=support.get((actor,faction))
            if prior is None:
                raise ValueError("no personal support to withdraw")
            recipient=prior.recipient
        elif op=="end_alliance":
            other=args[1]
            pair=tuple(sorted((faction,other)))
            prior=alliances.get(pair)
            if prior is None or prior.expires<=now or not _permitted(world,state,faction,actor):
                raise ValueError("no active alliance to end")
            recipient=_rep(world,state,other,exclude=actor,near=actor,prefer_npc=autonomous)
            if recipient is None:
                raise ValueError("no independent alliance recipient")
            offer=identity(prior)
        else:
            raise ValueError("unknown organization social operation")
    if autonomous and not p.autonomous:
        raise ValueError("autonomous organization social actions disabled")
    if autonomous and op in {"invite","alliance_offer"}:
        # A refusal is meaningful: do not immediately spam the same proposal.
        if any(o.operation==op and o.actor==actor and o.recipient==recipient
               and o.faction==faction and o.other==other
               and now<max(o.expires,answers[key].minute+p.interval_minutes)
               for key,o in offers.items() if key in answers and answers[key].operation=="reject"):
            raise ValueError("recent independent refusal")
    if op in {"alliance_offer","end_alliance"}:
        from app.services.oae2_authority import operation_allowed
        if not operation_allowed(world,state,faction,actor,"internal_reform",target=other,debits={}):
            raise ValueError("alliance exceeds jurisdiction")
    if op=="accept" and o.operation=="alliance_offer":
        from app.services.oae2_authority import operation_allowed
        if (not operation_allowed(world,state,faction,recipient,"internal_reform",target=other,debits={})
                or not operation_allowed(world,state,other,actor,"internal_reform",target=faction,debits={})):
            raise ValueError("alliance exceeds current bilateral jurisdiction")
    r=Receipt(turn=state.turn_index,minute=now,operation=op,actor=actor,faction=faction,
        recipient=recipient,other=other,offer=offer,expires=expires,location=_location(world,state,actor),autonomous=autonomous)
    result=state.model_copy(deep=True)
    for fid,join in changes:
        row=next(x for x in result.faction_states if x.faction_id==fid)
        members=set(row.member_character_ids)
        if join:
            members.add(actor)
        else:
            members.remove(actor)
        row.member_character_ids=sorted(members)
    eid=identity(r)
    result.entity_states.append(EntityState(ref=EntityRef(kind=KIND,id=eid),
        components={STATE:ComponentInstance(type_id=STATE,data=r.model_dump(mode="json"))}))
    # Do not use private support or alliance as a new grant of authority.
    # Offer source is retained as causal evidence when still in the event window.
    causes=[offer] if offer and any(e.id==offer for e in result.events) else []
    event=WorldEventRecord(id=eid,turn_index=state.turn_index,event_type="faction_action",
        actor_ref=EntityRef(kind="character",id=actor),target_refs=_refs(r),source_action_id=eid,
        participant_character_ids=_audience(r),known_by_character_ids=_audience(r),
        caused_by_event_ids=causes,location_id=r.location,summary=_summary(r,world,state),
        day_index=state.day_index,minute_of_day=state.minute_of_day,world_time=state.world_time,importance=2)
    append_receipt(result,event)
    for fid,_ in changes:
        row=next(x for x in result.faction_states if x.faction_id==fid)
        row.last_event_id=eid
        row.last_updated_turn=state.turn_index
    validate_snapshot(world,result)
    return result,event


def active_support(world,state,faction,*,viewer=None):
    """Internal actual support or owner-scoped perception; no office grant."""
    from app.services.oae2_lifecycle import retired
    if retired(state,faction):
        return ()
    _,_,support,_=history(state)
    if not support:
        return ()
    from app.services.npl3_spawn import project_world
    world=project_world(world,state)
    return tuple(sorted(actor for (actor,fid),r in support.items()
        if fid==faction and _live(world,state,actor) and (viewer is None or viewer in _audience(r))))


def active_alliances(world,state,*,viewer=None):
    from app.services.oae2_lifecycle import retired
    _,_,_,alliances=history(state)
    return tuple(sorted(pair for pair,r in alliances.items()
        if r.expires>clock(state) and not any(retired(state,f) for f in pair)
        and (viewer is None or viewer in _audience(r))))


def player_choices(world,state,*,limit=4):
    player=_player(world)
    offers,answers,_,_=history(state)
    return [Choice(id="oae-command-"+key[-32:]+"-"+suffix,
        label=f"组织关系 {label} {key}",intent="organization")
        for key,r in offers.items() if key not in answers and r.recipient==player and r.expires>clock(state)
        for label,suffix in (("接受","yes"),("拒绝","no"))][:limit]


def visible_notices(world,state):
    player=_player(world)
    return [e.summary for e in state.events if e.id.startswith(PREFIX)
            and e.turn_index==state.turn_index and player in e.known_by_character_ids]


def autonomous_candidate(world,previous,state):
    from app.services.npl3_spawn import project_world
    from app.services.oae2_lifecycle import configured,records as life_records
    from app.services.oae_organization import policies
    from app.services.oae_local_decision import _personal
    if (not any(p.membership and p.membership.autonomous for p in configured(world).values())
            or state.turn_index!=previous.turn_index+1 or clock(state)<=clock(previous)
            or len(records(state))>=MAX_RECEIPTS or any(r.turn==state.turn_index for r in [*records(state),*life_records(state)])):
        return None
    world=project_world(world,state)
    player=_player(world)
    offers,answers,support,alliances=history(state)
    # Independent target decision, not a simultaneous invitation+acceptance.
    for key,o in offers.items():
        if key in answers or o.recipient==player or o.expires<=clock(state) or not _live(world,state,o.recipient):
            continue
        p=policy_for(world,state,o.faction)
        if p is None or not p.autonomous:
            continue
        trust=_trust(state,o.recipient,o.actor)
        if o.operation=="alliance_offer":
            q=policy_for(world,state,o.other)
            if q is None or not q.autonomous:
                continue
            threshold=q.min_trust
        else:
            threshold=p.min_trust
            if o.other:
                old=_rep(world,state,o.other,exclude=o.recipient)
                threshold=max(threshold,_trust(state,o.recipient,old)+15)
        actor=o.recipient
        op="accept" if trust>=threshold else "reject"
        for candidate in (op,"reject") if op=="accept" else ("reject",):
            try:
                settle(world,state,actor,(candidate,(key,)),autonomous=True)
                return actor,(candidate,(key,))
            except (ValueError,TypeError,KeyError,AttributeError,StopIteration):
                continue
    # Back off across both forms of solicitation. An unanswered invitation
    # cannot be bypassed by offering an alliance to the same recipient.
    now=clock(state)
    blocked=set()
    misses={}
    for key,o in sorted(offers.items(),key=lambda item:item[1].turn):
        if not o.autonomous:
            continue
        pair=(o.faction,o.recipient)
        answer=answers.get(key)
        if answer and answer.operation=="accept":
            misses.pop(pair,None)
            continue
        since=answer.minute if answer else o.expires
        misses[pair]=min(3,misses.get(pair,0)+1)
        if now < since + 360 * 2**(misses[pair]-1):
            blocked.add(pair)
    candidates=[]
    people={c.id:c for c in world.world_bible.characters}
    fids=sorted(policies(world))
    # Bounded round-robin over reviewed organizations, at most four per turn.
    if fids:
        offset=state.turn_index%len(fids)
        fids=(fids[offset:]+fids[:offset])[:4]
    for fid in fids:
        p=policy_for(world,state,fid)
        if p is None or not p.autonomous or clock(state)//p.interval_minutes==clock(previous)//p.interval_minutes:
            continue
        members,_=_roster(world,state,fid)
        rep=_rep(world,state,fid)
        if rep is None:
            continue
        for actor in sorted(members)[:8]:
            if actor==player or not _live(world,state,actor) or people[actor].simulation_tier=="background":
                continue
            if actor!=rep and _trust(state,actor,rep)<-p.min_trust and _can_leave(world,state,fid,actor):
                candidates.append((100,actor,("leave",(fid,))))
        for (actor,f),r in support.items():
            if f==fid and actor!=player and _live(world,state,actor) and _trust(state,actor,r.recipient)<0:
                candidates.append((80,actor,("withdraw",(fid,))))
        for actor in sorted(people)[:32]:
            if (actor!=rep and actor!=player and actor not in members and (actor,fid) not in support
                    and p.allow_secret_support and _live(world,state,actor) and _known_faction(world,state,actor,fid)
                    and _present(world,state,actor,rep) and _trust(state,actor,rep)>=p.min_trust):
                candidates.append((p.min_trust-1,actor,("support",(fid,))))
        if rep==player or not _live(world,state,rep):
            continue
        # Only own relationships and shared physical presence guide invitations.
        contacts=sorted((x for x in people if x!=rep and x not in members and (fid,x) not in blocked and _relation(state,rep,x) is not None
                         and _present(world,state,rep,x)),key=lambda x:(-_trust(state,rep,x),x))[:8]
        for actor in contacts:
            score=_trust(state,rep,actor)+_personal(people[rep],state,"internal_reform")
            if score<p.min_trust or not _can_join(world,state,fid,actor):
                continue
            # A public authored affiliation is an invitation option, not
            # knowledge of the target's secret loyalty. Target chooses later.
            old=next((f for f in people[actor].faction_ids if f!=fid and not f.startswith("oae2-org-")
                      and p.allow_defection and _can_leave(world,state,f,actor)),None)
            candidates.append((score,rep,("invite",(fid,actor,*([old] if old else [])))))
            if actor!=player and p.allow_secret_support and (actor,fid) not in support and _trust(state,actor,rep)>=p.min_trust:
                candidates.append((p.min_trust-1,actor,("support",(fid,))))
        if p.allow_alliance:
            for other in fids:
                if other==fid:
                    continue
                q=policy_for(world,state,other)
                if q is None or not q.allow_alliance:
                    continue
                partner=_rep(world,state,other,exclude=rep,near=rep,prefer_npc=True)
                if partner and (fid,partner) not in blocked and _trust(state,rep,partner)>=p.min_trust:
                    candidates.append((_trust(state,rep,partner),rep,("alliance_offer",(fid,other))))
    for _,actor,cmd in sorted(candidates,key=lambda x:(-x[0],x[1],x[2]))[:12]:
        try:
            settle(world,state,actor,cmd,autonomous=True)
            return actor,cmd
        except (ValueError,TypeError,KeyError,AttributeError,StopIteration):
            continue
    return None
