"""D08/D09: reviewed jurisdiction, exclusive control and bounded approval.

Office title/rank remain roster facts. Control is per action, delegated by
the actual controller, and never grants a title or vote. A standing approval
is limited to an exact member/office/action and the reviewed per-operation
ceilings; it cannot increase them or authorize an unrelated organization.
"""
from typing import Literal
from pydantic import Field, StrictInt, StrictStr, StrictBool
from app.domain.entities import DomainModel, EntityRef, EntityDefinition, EntityState, EntityProvenance, ComponentInstance
from app.schemas import Choice, WorldEventRecord

KIND="oae_authority"
STATE="eden_oae2_authority_receipt"
PREFIX="oae2-authority-"
MAX_RECORDS=128
ACTIONS={"diplomacy","trade","intelligence","sabotage","mobilization","conflict","internal_reform","other"}


class Jurisdiction(DomainModel):
    # None means no extra restriction; an explicit empty list permits local
    # actions only. A specified target must match the exact approved list.
    targets: list[StrictStr]|None=Field(default=None,max_length=16)
    debit_limits: dict[StrictStr,StrictInt]|None=Field(default=None,max_length=16)
    # The approver is a current holder of the reviewed office in this
    # organization or its direct parent. The approval is not a delegation.
    approver_office: StrictStr|None=Field(default=None,min_length=1,max_length=64)
    parent_approval: StrictBool=False
    approval_minutes: StrictInt=Field(default=240,ge=15,le=10080)


class Control(DomainModel):
    office: StrictStr=Field(min_length=1,max_length=64)
    delegate_minutes: StrictInt=Field(default=240,ge=15,le=10080)
    delegable: StrictBool=True
    # Optional autonomous delegation: evaluated using the issuer's own trust.
    autonomous: StrictBool=False
    trust_threshold: StrictInt=Field(default=70,ge=0,le=100)


class Institution(DomainModel):
    controls: dict[StrictStr,Control]=Field(default_factory=dict,max_length=8)
    autonomous_approval: StrictBool=False
    approval_trust: StrictInt=Field(default=50,ge=-100,le=100)
    interval_minutes: StrictInt=Field(default=60,ge=15,le=1440)


class Receipt(DomainModel):
    turn: StrictInt=Field(ge=1)
    minute: StrictInt=Field(ge=0)
    faction: StrictStr
    action: StrictStr
    kind: Literal["delegate","approve","revoke"]
    issuer: StrictStr
    issuer_faction: StrictStr
    issuer_office: StrictStr
    recipient: StrictStr
    recipient_office: StrictStr
    expires: StrictInt=Field(ge=0)
    configuration: StrictStr=Field(min_length=64,max_length=64)
    previous: StrictStr|None=None
    location: StrictStr|None=None


def validate_policies(world,configs):
    factions={f.id:f for f in world.world_bible.factions}
    market_targets={e.ref.storage_key for e in world.world_bible.entities
                    if e.ref.kind=="abstract_market" and "eden_ame_market" in e.components}
    for fid,p in configs.items():
        institution=p.institution
        if institution is None:
            if any(o.jurisdictions or o.reports_to for o in p.offices.values()):
                raise ValueError("office jurisdiction requires reviewed institution")
            continue
        for action,control in institution.controls.items():
            if (action not in ACTIONS or control.office not in p.offices
                    or action not in p.offices[control.office].actions
                    or sum(x==control.office for x in p.assignments.values())>1):
                raise ValueError("control requires a unique authorized office")
        for office_id,o in p.offices.items():
            if o.reports_to is not None and (o.reports_to not in p.offices
                    or p.offices[o.reports_to].rank<=o.rank):
                raise ValueError("reporting hierarchy must ascend in rank")
            for action,rule in o.jurisdictions.items():
                if action not in o.actions:
                    raise ValueError("jurisdiction cannot grant new actions")
                if rule.targets is not None and (len(set(rule.targets))!=len(rule.targets)
                        or any(t==fid or t not in factions and not (action=="trade" and t in market_targets)
                               for t in rule.targets)):
                    raise ValueError("invalid reviewed target jurisdiction")
                if rule.debit_limits is not None and any(not 0<=v<=10**9 or not k or len(k)>64
                        for k,v in rule.debit_limits.items()):
                    raise ValueError("invalid reviewed debit ceiling")
                if rule.parent_approval and rule.approver_office is None:
                    raise ValueError("parent approval must identify its office")
                if rule.approver_office is not None:
                    source=configs.get(p.parent_id) if rule.parent_approval else p
                    approver=source.offices.get(rule.approver_office) if source else None
                    if (approver is None or "internal_reform" not in approver.actions
                            or not rule.parent_approval and approver.rank<=o.rank):
                        raise ValueError("approver must have independent supervisory authority")


def identity(r):
    from app.services.oae_operations import digest
    return PREFIX+digest(r.model_dump(mode="json"))[:40]


def records(state):
    if state is None:
        return []
    from app.services.oae_operations import clock
    rows=[]
    for row in state.entity_states:
        if row.ref.kind!=KIND and STATE not in row.components:
            continue
        if (row.ref.kind!=KIND or set(row.components)!={STATE} or row.attributes
                or row.location_ref is not None or row.components[STATE].schema_version!=1):
            raise ValueError("invalid authority record")
        r=Receipt.model_validate(row.components[STATE].data)
        if row.ref.id!=identity(r) or r.turn>state.turn_index or r.minute>clock(state):
            raise ValueError("invalid authority identity")
        rows.append(r)
    if len(rows)>MAX_RECORDS or len({r.turn for r in rows})!=len(rows):
        raise ValueError("authority receipt capacity")
    return sorted(rows,key=lambda r:r.turn)


def history(state):
    entries,revoked={},set()
    for r in records(state):
        if r.action not in ACTIONS or r.issuer==r.recipient:
            raise ValueError("invalid authority parties")
        if r.kind=="revoke":
            old=entries.get(r.previous)
            if (old is None or r.previous in revoked or r.turn<=old.turn or r.expires!=old.expires
                    or (r.faction,r.action,r.issuer,r.issuer_faction,r.issuer_office,r.recipient,
                        r.recipient_office,r.configuration)!=(old.faction,old.action,old.issuer,old.issuer_faction,
                        old.issuer_office,old.recipient,old.recipient_office,old.configuration)):
                raise ValueError("invalid revocation")
            revoked.add(r.previous)
        else:
            if r.previous or r.expires<=r.minute:
                raise ValueError("invalid grant term")
            entries[identity(r)]=r
    return entries,revoked


def runtime_definitions(world,state):
    return [EntityDefinition(ref=EntityRef(kind=KIND,id=identity(r)),name="组织权力回执",
        provenance=EntityProvenance(note="F3 accepted scoped organization authority")) for r in records(state)]


def validate_continuation(before,after):
    old,new=records(before),records(after)
    if new[:len(old)]!=old or len(new)-len(old)>1 or any(r.turn!=after.turn_index for r in new[len(old):]):
        raise ValueError("authority history cannot be rewritten")


def _office(world,state,fid,actor):
    from app.services.oae_organization import organization_roster,policies
    from app.services.oae2_lifecycle import retired
    from app.services.npl3_life import dead
    p=policies(world).get(fid)
    if p is None or retired(state,fid) or dead(world,state,actor):
        return None
    members,offices=organization_roster(world,state,fid)
    row=next((r for r in state.faction_states if r.faction_id==fid),None)
    if row is None or set(row.member_character_ids)!=members or actor not in members:
        return None
    return offices.get(actor)


def _commit(configs,fid,action,kind,issuer_faction,issuer_office,recipient_office):
    from app.services.oae_operations import digest
    p=configs[fid]
    if p.institution is None:
        raise ValueError("missing reviewed institution")
    recipient=p.offices[recipient_office]
    if action not in recipient.actions:
        raise ValueError("recipient has no nominal action authority")
    if kind=="delegate":
        control=p.institution.controls.get(action)
        if (control is None or not control.delegable or issuer_faction!=fid
                or control.office!=issuer_office or issuer_office==recipient_office):
            raise ValueError("invalid reviewed exclusive delegation")
        issuer=p.offices[issuer_office]
        own=issuer.jurisdictions.get(action)
        scope=recipient.jurisdictions.get(action)
        if own and (own.approver_office is not None or own.targets is not None and
                (scope is None or scope.targets is None or not set(scope.targets)<=set(own.targets))
                or own.debit_limits is not None and (scope is None or scope.debit_limits is None
                    or any(v>own.debit_limits.get(k,0) for k,v in scope.debit_limits.items()))):
            raise ValueError("delegation cannot expand authority")
        term=control.delegate_minutes
        material=[control.model_dump(mode="json"),issuer.model_dump(mode="json"),recipient.model_dump(mode="json")]
    else:
        scope=recipient.jurisdictions.get(action)
        if (scope is None or scope.approver_office!=issuer_office
                or issuer_faction!=(p.parent_id if scope.parent_approval else fid)):
            raise ValueError("invalid reviewed supervisor approval")
        term=scope.approval_minutes
        material=scope.model_dump(mode="json")
    return digest([fid,action,kind,issuer_faction,issuer_office,recipient_office,material]),term


def _live(world,state,configs,r):
    from app.services.oae_operations import clock
    if r.expires<=clock(state):
        return False
    try:
        expected,_=_commit(configs,r.faction,r.action,r.kind,r.issuer_faction,r.issuer_office,r.recipient_office)
        if not (expected==r.configuration and _office(world,state,r.faction,r.recipient)==r.recipient_office
                and _office(world,state,r.issuer_faction,r.issuer)==r.issuer_office):
            return False
        # A departure or accepted office change permanently invalidates the
        # old grant, even if the person is later restored to the same title.
        from app.services.oae2_governance import office_changes
        from app.services.oae2_membership import membership_changes
        from app.services.oae2_lifecycle import records as lifecycle_records
        parties={(r.faction,r.recipient),(r.issuer_faction,r.issuer)}
        if any(t>r.turn and any((f,a) in parties for a in (m.incumbent,m.candidate) if a)
               for t,f,m in office_changes(state)):
            return False
        if any(t>r.turn and (f,a) in parties for t,f,a,_ in membership_changes(state)):
            return False
        if any(x.turn>r.turn and x.operation!="create" and
               any((f,a) in parties for f in (x.source,x.target) for a in x.members)
               for x in lifecycle_records(state)):
            return False
        from app.services import npl_social_information as n03
        for e in n03.definitions(world):
            _,spec,fp=n03.config_for(world,e.ref.storage_key)
            if ((spec.faction_id,spec.target_id) in parties
                    and spec.operation in {"membership_change","authority_change"}):
                row=n03._row(world,state,e,fp)
                if row is not None and row.components[n03.STATE].data["accepted_turn"]>r.turn:
                    return False
        return True
    except (ValueError,TypeError,KeyError):
        return False


def active_grants(world,state,configs=None):
    from app.services.oae_organization import policies
    configs=configs if configs is not None else policies(world)
    entries,revoked=history(state)
    # Last accepted grant for a given control or approval replaces earlier
    # grants, even when subsequently revoked or expired. Never resurrect one.
    latest={}
    for key,r in entries.items():
        slot=(r.faction,r.action,r.kind,r.recipient if r.kind=="approve" else "")
        latest[slot]=(key,r)
    return {key:r for key,r in latest.values() if key not in revoked and _live(world,state,configs,r)}


def controller(world,state,fid,action,*,configs=None):
    from app.services.oae_organization import policies,organization_roster
    configs=configs if configs is not None else policies(world)
    p=configs[fid]
    rule=p.institution.controls.get(action) if p.institution else None
    if rule is None:
        return None
    _,offices=organization_roster(world,state,fid)
    eligible=[actor for actor,office in offices.items() if office==rule.office
              and _office(world,state,fid,actor)==office]
    if len(eligible)!=1:
        return None
    owner=eligible[0]
    grant=next((r for r in active_grants(world,state,configs).values()
        if r.kind=="delegate" and r.faction==fid and r.action==action and r.issuer==owner),None)
    return grant.recipient if grant else owner


def _control_allows(world,state,configs,fid,actor,action):
    p=configs[fid]
    return not p.institution or action not in p.institution.controls or controller(
        world,state,fid,action,configs=configs)==actor


def authorized(world,state,configs,fid,actor,office_id,action):
    active=None
    # Each hop is either a higher-ranked office in the same organization
    # or a direct parent. A finite chain, not implicit inherited authority.
    for _ in range(8):
        p=configs[fid]
        if p.institution is None:
            return True
        if not _control_allows(world,state,configs,fid,actor,action):
            return False
        rule=p.offices[office_id].jurisdictions.get(action)
        if rule is None or rule.approver_office is None:
            return True
        if active is None:
            active=active_grants(world,state,configs)
        grant=next((r for r in active.values()
                    if r.kind=="approve" and r.faction==fid and r.recipient==actor and r.action==action),None)
        if grant is None:
            return False
        fid,actor,office_id,action=grant.issuer_faction,grant.issuer,grant.issuer_office,"internal_reform"
    return False


def operation_allowed(world,state,fid,actor,action,*,target=None,debits=None):
    """Actual checked effect; caps apply per operation, not a second budget."""
    from app.services.npl3_spawn import project_world
    from app.services.oae_organization import policies,permitted,organization_roster
    try:
        world=project_world(world,state)
        if not permitted(world,state,fid,actor,action):
            return False
        p=policies(world).get(fid)
        if p is None or p.institution is None:
            return True
        office=organization_roster(world,state,fid)[1].get(actor)
        rule=p.offices[office].jurisdictions.get(action)
        if rule is None:
            return True
        if rule.targets is not None and target is not None and target not in rule.targets:
            return False
        if rule.debit_limits is not None:
            if debits is None:
                return False  # An unadapted resource writer cannot bypass a cap.
            if any(type(v)!=int or v<0 or v>rule.debit_limits.get(k,0) for k,v in debits.items()):
                return False
        return True
    except (ValueError,TypeError,KeyError,AttributeError):
        return False


def debit_map(changes):
    return {k:-v for k,v in changes.items() if v<0}


def control_profile(world,state,fid,actor,action):
    from app.services.oae_organization import policies,organization_roster,permitted
    from app.services.oae2_membership import _trust
    configs=policies(world)
    p=configs[fid]
    members,offices=organization_roster(world,state,fid)
    office=p.offices.get(offices.get(actor))
    nominal=bool(actor in members and office and action in office.actions)
    effective=permitted(world,state,fid,actor,action)
    responsible=controller(world,state,fid,action,configs=configs)
    # Count real living reporting office holders who would support this
    # person; no invented obedience or repeated count of one subordinate.
    subordinates=[]
    if office is not None and effective:
        for other,oid in offices.items():
            if other==actor or action not in p.offices[oid].actions or _office(world,state,fid,other)!=oid:
                continue
            chain=p.offices[oid].reports_to
            while chain is not None:
                if chain==offices[actor] or responsible==actor and chain==p.institution.controls.get(action,Control(office=offices[actor])).office:
                    if _trust(state,other,actor)>0:
                        subordinates.append(other)
                    break
                chain=p.offices[chain].reports_to
    rule=office.jurisdictions.get(action) if office else None
    caps=rule.debit_limits if rule else None
    return {"nominal_authority":nominal,"effective_authority":effective,
        "exclusive_controller":responsible,"subordinate_count":len(set(subordinates)),
        "debit_limits":caps,"target_scope":rule.targets if rule else None,
        "approval_required":bool(rule and rule.approver_office)}


def parse_command(text):
    p=text.strip().split()
    if len(p)==5 and p[0]=="组织权限" and p[1] in {"委托","审批"}:
        return ("delegate" if p[1]=="委托" else "approve"),tuple(p[2:])
    if len(p)==3 and p[:2]==["组织权限","撤销"]:
        return "revoke",(p[2],)
    return None


def _grant(world,state,actor,kind,args):
    from app.services.oae_organization import policies,organization_roster,permitted
    from app.services.oae2_lifecycle import _location
    from app.services.oae_operations import clock
    configs=policies(world)
    if kind=="revoke":
        key=args[0]
        grant=active_grants(world,state,configs).get(key)
        if grant is None or actor!=grant.issuer or not _location(world,state,actor):
            raise ValueError("only current issuer can revoke grant")
        return grant.model_copy(update={"kind":"revoke","turn":state.turn_index,"minute":clock(state),
            "previous":key,"location":_location(world,state,actor)})
    fid,recipient,action=args
    p=configs[fid]
    if p.institution is None or actor==recipient or action not in ACTIONS:
        raise ValueError("invalid reviewed grant")
    office_id=_office(world,state,fid,recipient)
    if office_id is None:
        raise ValueError("recipient lacks current office")
    scope=p.offices[office_id].jurisdictions.get(action)
    issuer_fid=p.parent_id if kind=="approve" and scope and scope.parent_approval else fid
    issuer_office=_office(world,state,issuer_fid,actor)
    if issuer_office is None:
        raise ValueError("issuer lacks current supervisory office")
    if kind=="delegate":
        if controller(world,state,fid,action,configs=configs)!=actor or not permitted(world,state,fid,actor,action):
            raise ValueError("only actual controller may delegate")
        # Delegation cannot enlarge the issuer's own target scope, limits,
        # or evade an approval gate on the original office.
        own=p.offices[issuer_office].jurisdictions.get(action)
        if own and (own.approver_office is not None or own.targets is not None and
                (scope is None or scope.targets is None or not set(scope.targets)<=set(own.targets))
                or own.debit_limits is not None and (scope is None or scope.debit_limits is None
                    or any(v>own.debit_limits.get(k,0) for k,v in scope.debit_limits.items()))):
            raise ValueError("delegation cannot expand authority")
    elif not permitted(world,state,issuer_fid,actor,"internal_reform"):
        raise ValueError("approval requires actual supervisory authority")
    loc=_location(world,state,actor)
    if loc is None or loc!=_location(world,state,recipient):
        raise ValueError("authorization requires actual co-presence")
    commitment,term=_commit(configs,fid,action,kind,issuer_fid,issuer_office,office_id)
    if any(r.kind==kind and r.faction==fid and r.action==action and r.recipient==recipient
           for r in active_grants(world,state,configs).values()):
        raise ValueError("equivalent grant already active")
    return Receipt(turn=state.turn_index,minute=clock(state),faction=fid,action=action,kind=kind,
        issuer=actor,issuer_faction=issuer_fid,issuer_office=issuer_office,recipient=recipient,
        recipient_office=office_id,expires=clock(state)+term,configuration=commitment,location=loc)


def _event(world,state,r):
    people={c.id:c.name for c in world.world_bible.characters}
    label={"delegate":"委托实际控制权","approve":"批准制度范围内行动","revoke":"撤销授权"}[r.kind]
    refs=[EntityRef(kind="faction",id=r.faction),EntityRef(kind="character",id=r.recipient)]
    if r.issuer_faction!=r.faction:
        refs.append(EntityRef(kind="faction",id=r.issuer_faction))
    audience=sorted({r.issuer,r.recipient})
    return WorldEventRecord(id=identity(r),turn_index=r.turn,summary=f"{people[r.issuer]}向{people[r.recipient]}{label}（{r.action}）。",
        event_type="faction_action",actor_ref=EntityRef(kind="character",id=r.issuer),
        target_refs=refs,source_action_id=identity(r),location_id=r.location,
        participant_character_ids=[r.issuer],known_by_character_ids=audience,
        caused_by_event_ids=[r.previous] if r.previous and any(e.id==r.previous for e in state.events) else [],
        day_index=state.day_index,minute_of_day=state.minute_of_day,world_time=state.world_time,importance=3)


def settle(world,state,actor,command):
    from app.services.npl3_spawn import project_world
    from app.services.oae_operations import append_receipt
    world=project_world(world,state)
    journal=records(state)
    if (any(e.turn_index==state.turn_index and e.id.startswith(("oae2-life-","oae2-social-","oae2-gov-","oae2-campaign-")) for e in state.events)
            or len(journal)>=MAX_RECORDS or any(r.turn==state.turn_index for r in journal)
            or len(state.entity_states)>=2000):
        raise ValueError("authority journal capacity")
    r=_grant(world,state,actor,*command)
    result=state.model_copy(deep=True)
    result.entity_states.append(EntityState(ref=EntityRef(kind=KIND,id=identity(r)),
        components={STATE:ComponentInstance(type_id=STATE,data=r.model_dump(mode="json"))}))
    event=_event(world,result,r)
    append_receipt(result,event)
    return result,event


def autonomous_candidate(world,previous,state):
    from app.services.npl3_spawn import project_world
    from app.services.oae_organization import policies,organization_roster
    from app.services.oae2_lifecycle import _player
    from app.services.oae2_membership import _trust
    from app.services.oae_operations import clock
    raw=world.world_bible.mechanics.get("eden_oae_organizations",{}).get("organizations",{})
    if (not any(isinstance(p,dict) and p.get("institution") for p in raw.values())
            or clock(state)<=clock(previous)):
        return None
    if any(e.turn_index==state.turn_index and e.id.startswith(("oae2-life-","oae2-social-","oae2-gov-","oae2-campaign-",PREFIX)) for e in state.events):
        return None
    world=project_world(world,state)
    configs=policies(world)
    player=_player(world)
    people={c.id:c for c in world.world_bible.characters}
    busy={x for e in state.events if e.turn_index==state.turn_index for x in e.participant_character_ids}
    active=active_grants(world,state,configs)
    for key,r in active.items():
        if (r.issuer!=player and r.issuer not in busy and people[r.issuer].simulation_tier!="background"
                and _trust(state,r.issuer,r.recipient)<-20):
            return r.issuer,("revoke",(key,))
    ids=sorted(fid for fid,p in configs.items() if p.institution)
    offset=state.turn_index%max(1,len(ids))
    for fid in (ids[offset:]+ids[:offset])[:4]:
        p=configs[fid]
        rule=p.institution
        if clock(state)//rule.interval_minutes==clock(previous)//rule.interval_minutes:
            continue
        _,offices=organization_roster(world,state,fid)
        options=[]
        for action,c in sorted(rule.controls.items()):
            if not c.autonomous:
                continue
            owner=controller(world,state,fid,action,configs=configs)
            if owner is None or offices.get(owner)!=c.office:
                continue
            for recipient,oid in sorted(offices.items())[:16]:
                if recipient==owner or action not in p.offices[oid].actions:
                    continue
                trust=_trust(state,owner,recipient)
                if trust>=c.trust_threshold:
                    options.append((-trust,owner,"delegate",(fid,recipient,action)))
        if rule.autonomous_approval:
            for recipient,oid in sorted(offices.items())[:16]:
                for action,scope in sorted(p.offices[oid].jurisdictions.items()):
                    if not scope.approver_office:
                        continue
                    source=p.parent_id if scope.parent_approval else fid
                    _,supervisors=organization_roster(world,state,source)
                    for issuer,office in sorted(supervisors.items())[:8]:
                        trust=_trust(state,issuer,recipient)
                        if office==scope.approver_office and trust>=rule.approval_trust:
                            options.append((-trust,issuer,"approve",(fid,recipient,action)))
        for _,actor,kind,args in sorted(options):
            if actor==player or actor in busy or people[actor].simulation_tier=="background":
                continue
            try:
                _grant(world,state,actor,kind,args)
                return actor,(kind,args)
            except (ValueError,TypeError,KeyError,StopIteration):
                continue
    return None


def player_choices(world,state,*,limit=8,faction_id=None,recipient_id=None):
    from app.services.npl3_spawn import project_world
    from app.services.oae2_lifecycle import _player
    from app.services.oae_organization import policies,organization_roster
    world=project_world(world,state)
    configs=policies(world)
    actor=_player(world)
    if actor is None or not any(p.institution for p in configs.values()):
        return []
    options=[]
    for key,r in active_grants(world,state,configs).items():
        if r.issuer==actor and (faction_id is None or r.faction==faction_id) and (recipient_id is None or r.recipient==recipient_id):
            options.append(("revoke",(key,),f"组织权限 撤销 {key}"))
    for fid,p in sorted(configs.items()):
        if p.institution is None or faction_id is not None and fid!=faction_id:
            continue
        _,offices=organization_roster(world,state,fid)
        candidates=[(recipient,oid) for recipient,oid in sorted(offices.items()) if recipient_id is None or recipient==recipient_id]
        for recipient,oid in candidates[:16]:
            for action in p.offices[oid].actions:
                for kind,label in (("delegate","委托"),("approve","审批")):
                    args=(fid,recipient,action)
                    try:
                        _grant(world,state,actor,kind,args)
                    except (ValueError,TypeError,KeyError,StopIteration):
                        continue
                    options.append((kind,args,f"组织权限 {label} {fid} {recipient} {action}"))
    from app.services.oae_operations import digest
    return [Choice(id=PREFIX+digest(label)[:32],label=label,intent="organization") for _,_,label in options[:limit]]


def validate_snapshot(world,state):
    from app.services.npl3_spawn import project_world
    from app.services.oae_organization import policies
    entries,revoked=history(state)
    if not entries:
        return
    world=project_world(world,state)
    configs=policies(world)
    people={c.id for c in world.world_bible.characters}
    events={e.id:e for e in state.events}
    for r in records(state):
        base=entries[r.previous] if r.kind=="revoke" else r
        commitment,term=_commit(configs,base.faction,base.action,base.kind,base.issuer_faction,base.issuer_office,base.recipient_office)
        if (base.configuration!=commitment or base.expires!=base.minute+term
                or not {r.issuer,r.recipient}<=people):
            raise ValueError("invalid reviewed authority binding")
        event=events.get(identity(r))
        if event is None:
            if len(state.events)<200 or r.turn>=state.turn_index:
                raise ValueError("missing authority event")
            continue
        expected=_event(world,state,r)
        if (event.turn_index!=r.turn or (event.day_index-1)*1440+event.minute_of_day!=r.minute
                or event.event_type!=expected.event_type or event.actor_ref!=expected.actor_ref
                or event.target_refs!=expected.target_refs or event.source_action_id!=event.id
                or event.known_by_character_ids!=expected.known_by_character_ids
                or event.participant_character_ids!=expected.participant_character_ids
                or event.location_id!=r.location or event.summary!=expected.summary):
            raise ValueError("invalid authority evidence")
