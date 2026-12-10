"""D01: accepted organization lifecycle on the existing native projection.

FactionState owns the live roster and stock; the append-only typed occurrence
records authorize its structural changes. No second organization database.
"""
from typing import Literal
from pydantic import Field, StrictInt, StrictStr, StrictBool
from app.domain.entities import DomainModel, EntityRef, EntityState, EntityDefinition, EntityProvenance, ComponentInstance
from app.schemas import WorldFaction, FactionStateRecord, WorldEventRecord
from app.services.oae_organization import CONFIG as OAE, OrganizationPolicy, Office
from app.services.oae2_membership import MembershipPolicy
from app.services.urs_foundation import FormationPolicy

CONFIG="eden_oae2_lifecycle"
KIND="oae_lifecycle"
STATE="eden_oae2_lifecycle_receipt"
PREFIX="oae2-org-"
EVENT_PREFIX="oae2-life-"
MAX_ORGS=32
MAX_RECEIPTS=64
OrganizationKind=Literal["organization","department","faction","alliance"]
Operation=Literal["create","split","merge","dissolve","inherit"]


class ViabilityPolicy(DomainModel):
    """Reviewed minimum real operating resources; never an insolvency decree."""
    account: StrictStr|None=Field(default=None,min_length=1,max_length=64)
    minimum_cash: StrictInt=Field(default=0,ge=0,le=10**9)
    resource: StrictStr|None=Field(default=None,min_length=1,max_length=64)
    minimum_stock: StrictInt=Field(default=0,ge=0,le=100)


class RootPolicy(DomainModel):
    kinds: list[OrganizationKind]=Field(default_factory=lambda:["faction"],min_length=1,max_length=4)
    autonomous: StrictBool=True
    min_trust: StrictInt=Field(default=30,ge=0,le=100)
    interval_minutes: StrictInt=Field(default=60,ge=15,le=1440)
    max_children: StrictInt=Field(default=4,ge=1,le=8)
    formal_actions: list[Literal["diplomacy","trade","intelligence","sabotage","mobilization","conflict","internal_reform","other"]]=Field(default_factory=lambda:["diplomacy","trade","internal_reform","other"],max_length=8)
    transferable_attributes: list[StrictStr]=Field(default_factory=list,max_length=8)
    membership: MembershipPolicy|None=None
    formation_rights: FormationPolicy|None=None
    viability: ViabilityPolicy|None=None


class LifecyclePolicy(DomainModel):
    version: Literal[1]=1
    roots: dict[StrictStr,RootPolicy]=Field(min_length=1,max_length=12)


class Occurrence(DomainModel):
    turn: StrictInt=Field(ge=1)
    minute: StrictInt=Field(ge=0)
    operation: Operation
    actor: StrictStr=Field(min_length=1,max_length=64)
    source: StrictStr=Field(min_length=1,max_length=64)
    target: StrictStr=Field(min_length=1,max_length=64)
    root: StrictStr=Field(min_length=1,max_length=64)
    name: StrictStr=Field(default="",max_length=80)
    kind: OrganizationKind="faction"
    members: list[StrictStr]=Field(default_factory=list,max_length=100)
    leader: StrictStr|None=None
    stock: dict[StrictStr,StrictInt]=Field(default_factory=dict,max_length=12)
    accounts: dict[StrictStr,StrictInt]=Field(default_factory=dict,max_length=8)
    location: StrictStr|None=None
    autonomous: StrictBool=False


def _hash(value):
    from app.services.npl3_mechanism import digest
    return digest(value)


def _event_id(record):
    return EVENT_PREFIX+_hash(record.model_dump(mode="json"))[:40]


def _new_id(world,turn,source,actor,name):
    return PREFIX+_hash([world.id,turn,source,actor,name])[:40]


def configured(world):
    raw=world.world_bible.mechanics.get(CONFIG)
    if raw is None:
        return {}
    from app.services.oae_organization import policies
    from app.services.world_profile import resolve_world_profile
    from app.services.npl_resource_capabilities import _protected
    roots=LifecyclePolicy.model_validate(raw).roots
    orgs=policies(world)
    package=resolve_world_profile(world.world_bible).rule_package
    if package is None:
        raise ValueError("lifecycle requires a valid rule package")
    for key,spec in roots.items():
        if (key.startswith(PREFIX) or key not in orgs or len(set(spec.kinds))!=len(spec.kinds)
                or len(set(spec.formal_actions))!=len(spec.formal_actions)
                or len(set(spec.transferable_attributes))!=len(spec.transferable_attributes)):
            raise ValueError("invalid reviewed organization lifecycle root")
        resources=next(f.resources for f in world.world_bible.factions if f.id==key)
        if len(resources)>12 or len(set(resources))!=len(resources) or any(not x or x.strip()!=x for x in resources):
            raise ValueError("invalid organization lifecycle resources")
        for attr in spec.transferable_attributes:
            a=package.attributes.get(attr) if package else None
            if (a is None or a.kind!="integer" or a.minimum!=0 or a.maximum is None
                    or attr in _protected(package)):
                raise ValueError("organization transfer requires reviewed nonnegative integer account")
        v=spec.viability
        if v and (bool(v.account)!=bool(v.minimum_cash) or bool(v.resource)!=bool(v.minimum_stock)
                or not (v.account or v.resource) or v.account and v.account not in spec.transferable_attributes
                or v.resource and v.resource not in resources):
            raise ValueError("viability requires reviewed canonical transferable resources")
        from app.services.urs_foundation import validate_policy
        validate_policy(world,key,spec,orgs[key])
    return roots


def records(state):
    if state is None:
        return []
    result=[]
    for row in state.entity_states:
        if row.ref.kind!=KIND and STATE not in row.components:
            continue
        if (row.ref.kind!=KIND or row.attributes or row.location_ref is not None
                or set(row.components)!={STATE} or row.components[STATE].schema_version!=1):
            raise ValueError("invalid organization lifecycle occurrence")
        occurrence=Occurrence.model_validate(row.components[STATE].data)
        if row.ref.id!=_event_id(occurrence) or occurrence.turn>state.turn_index:
            raise ValueError("invalid organization lifecycle identity")
        result.append(occurrence)
    if len(result)>MAX_RECEIPTS or len({_event_id(r) for r in result})!=len(result):
        raise ValueError("organization lifecycle receipt capacity or duplicate")
    if len({r.turn for r in result})!=len(result):
        raise ValueError("one organization lifecycle per accepted turn")
    return sorted(result,key=lambda r:r.turn)


def runtime_definitions(world,state):
    return [EntityDefinition(ref=EntityRef(kind=KIND,id=_event_id(r)),name="组织演化回执",
        provenance=EntityProvenance(note="F3 accepted organization lifecycle"))
        for r in records(state)]


def _replay(world,state,*,overlay=None):
    roots=configured(world)
    groups={}
    removed={}
    added={}
    revoked={}
    office_overrides={}
    closed=set()
    from app.services.oae2_compaction import roster_bases
    bases=roster_bases(state)
    cutoff=next(iter(bases.values())).through_turn if bases else 0
    for key,base in bases.items():
        if base.group is not None:
            g=base.group.model_dump(mode="python")
            g["members"]=set(g["members"])
            groups[key]=g
        if base.closed:
            closed.add(key)
        if base.added:
            added[key]=set(base.added)
        if base.removed:
            removed[key]=set(base.removed)
        if base.revoked:
            revoked[key]=set(base.revoked)
        if base.offices:
            office_overrides[key]=dict(base.offices)
    people={c.id for c in world.world_bible.characters}
    native={f.id:f for f in world.world_bible.factions if not f.id.startswith(PREFIX)}
    from app.services.oae2_membership import membership_changes
    # One chronological replay, not two competing membership authorities.
    changes=list(membership_changes(state))
    from app.services.oae2_governance import office_changes
    timeline=([(r.turn,0,r) for r in records(state)]+[(t,1,(fid,actor,join)) for t,fid,actor,join in changes]
              +[(t,2,(fid,motion)) for t,fid,motion in office_changes(state)])
    for turn,kind,item in sorted(timeline,key=lambda x:(x[0],x[1])):
        if turn<=cutoff:
            continue
        if kind==2:
            fid,m=item
            if fid in closed:
                raise ValueError("governance on retired organization")
            if fid in groups:
                g=groups[fid]
                mandate=roots[g["root"]].formation_rights
                extended=mandate and mandate.kind==g["kind"] and (mandate.offices or mandate.delegation)
                if not extended:
                    if (m.operation!="transfer" or m.office!="leader" or g["leader"]!=m.incumbent
                            or m.candidate not in g["members"] or m.prior_office is not None):
                        raise ValueError("invalid dynamic governance succession")
                    g["leader"]=m.candidate
                else:
                    seats=g["additional_offices"]
                    delegates=g["delegates"]
                    def current(actor):
                        return "leader" if actor==g["leader"] else seats.get(actor)
                    if (m.office not in (mandate.offices or {"leader":None})
                        or m.office=="leader" and m.operation!="transfer"
                        or m.incumbent and current(m.incumbent)!=m.office
                        or m.candidate and current(m.candidate)!=m.prior_office
                        or m.candidate and m.candidate not in g["members"] and not m.sponsor
                        or m.sponsor and (not mandate.delegation or m.office in mandate.managed_offices
                            or m.sponsor not in {g["parent"],*(h.holder.id for h in mandate.coholders if h.holder.kind=="faction")})
                        or m.candidate and m.prior_office=="leader"):
                        raise ValueError("invalid reviewed multi-office transition")
                    if m.incumbent:
                        seats.pop(m.incumbent,None)
                        delegates.pop(m.incumbent,None)
                    if m.candidate:
                        if m.candidate not in people or len(g["members"]|{m.candidate})>100:
                            raise ValueError("invalid external appointment")
                        g["members"].add(m.candidate)
                        seats.pop(m.candidate,None)
                        delegates.pop(m.candidate,None)
                        if m.office=="leader":
                            g["leader"]=m.candidate
                        else:
                            seats[m.candidate]=m.office
                        if m.sponsor:
                            delegates[m.candidate]=m.sponsor
            else:
                raw=world.world_bible.mechanics.get(OAE,{}).get("organizations",{}).get(fid)
                if raw is None:
                    raise ValueError("unreviewed static governance")
                policy=OrganizationPolicy.model_validate(raw)
                if policy.governance is None or m.office not in policy.offices:
                    raise ValueError("invalid governance office")
                members=({c.id for c in world.world_bible.characters if fid in c.faction_ids}
                         |added.get(fid,set()))-removed.get(fid,set())
                overrides=office_overrides.setdefault(fid,{})
                def current(actor):
                    return overrides.get(actor, None if actor in revoked.get(fid,set()) else policy.assignments.get(actor))
                if (m.incumbent is not None and (m.incumbent not in members or current(m.incumbent)!=m.office)
                        or m.candidate is not None and (m.candidate not in members or current(m.candidate)!=m.prior_office)):
                    raise ValueError("invalid static governance transition")
                if m.incumbent is not None:
                    overrides[m.incumbent]=None
                if m.candidate is not None:
                    overrides[m.candidate]=m.office
            continue
        if kind==1:
            fid,actor,join=item
            root=groups[fid]["root"] if fid in groups else fid
            if (fid in closed or root not in roots or roots[root].membership is None or actor not in people):
                raise ValueError("unreviewed social membership change")
            if fid in groups:
                g=groups[fid]
                if (actor in g["members"])==join or not join and g["leader"]==actor:
                    raise ValueError("invalid dynamic social roster change")
                if join:
                    g["members"].add(actor)
                else:
                    g["members"].remove(actor)
                    g["additional_offices"].pop(actor,None)
                    g["delegates"].pop(actor,None)
                if len(g["members"])>100:
                    raise ValueError("organization membership capacity")
            else:
                initial={c.id for c in world.world_bible.characters if fid in c.faction_ids}
                current=(initial|added.get(fid,set()))-removed.get(fid,set())
                if (actor in current)==join:
                    raise ValueError("invalid static social roster change")
                if join:
                    removed.setdefault(fid,set()).discard(actor)
                    added.setdefault(fid,set()).add(actor)
                else:
                    removed.setdefault(fid,set()).add(actor)
                    added.setdefault(fid,set()).discard(actor)
                revoked.setdefault(fid,set()).add(actor)
                office_overrides.setdefault(fid,{}).pop(actor,None)
            continue
        r=item
        if (r.root not in roots or r.actor not in people or r.leader not in people
                and r.leader is not None or not set(r.members)<=set(people) or len(set(r.members))!=len(r.members)
                or r.source in closed or r.minute>(state.day_index-1)*1440+state.minute_of_day
                or any(v<0 or v>100 for v in r.stock.values())
                or any(v<0 for v in r.accounts.values())):
            raise ValueError("invalid organization lifecycle binding")
        if r.source not in native and r.source not in groups:
            raise ValueError("unknown lifecycle source")
        root=groups[r.source]["root"] if r.source in groups else r.source
        if root!=r.root:
            raise ValueError("lifecycle root changed")
        if r.operation in {"create","split"}:
            if (r.target!=_new_id(world,r.turn,r.source,r.actor,r.name) or r.target in groups
                    or r.kind not in roots[root].kinds or not r.name.strip() or r.leader not in r.members):
                raise ValueError("invalid runtime organization creation")
            parent=r.source if r.operation=="create" else (groups[r.source]["parent"] if r.source in groups else r.source)
            groups[r.target]={"root":root,"parent":parent,"name":r.name,"kind":r.kind,
                "leader":r.leader,"members":set(r.members),"created":r.turn,"additional_offices":{},"delegates":{}}
            mandate=roots[root].formation_rights
            if mandate and r.kind==mandate.kind:
                expected={mandate.resource_attribute:mandate.initial_amount} if mandate.resource_attribute else {}
                if r.operation!="create" or r.accounts!=expected or r.stock:
                    raise ValueError("invalid reviewed formation occurrence")
            if r.operation=="split":
                if r.source in groups:
                    src=groups[r.source]
                    if not set(r.members)<=src["members"] or src["leader"] in r.members:
                        raise ValueError("invalid split roster")
                    src["members"].difference_update(r.members)
                else:
                    removed.setdefault(r.source,set()).update(r.members)
                    added.setdefault(r.source,set()).difference_update(r.members)
                    revoked.setdefault(r.source,set()).update(r.members)
                    for member in r.members:
                        office_overrides.setdefault(r.source,{}).pop(member,None)
        elif r.operation=="inherit":
            if r.source not in groups or r.target!=r.source or r.leader not in groups[r.source]["members"]:
                raise ValueError("invalid succession")
            groups[r.source]["leader"]=r.leader
        else:
            if r.source not in groups or r.target==r.source or r.target in closed:
                raise ValueError("invalid organization retirement")
            src=groups[r.source]
            if set(r.members)!=src["members"] or any(g["parent"]==r.source and key not in closed for key,g in groups.items()):
                raise ValueError("retirement requires complete roster and no live children")
            if r.operation=="merge":
                if r.target not in groups or groups[r.target]["root"]!=root:
                    raise ValueError("invalid merger recipient")
                groups[r.target]["members"].update(src["members"])
            elif r.target!=src["parent"]:
                raise ValueError("dissolution recipient must be parent")
            elif r.target in groups:
                groups[r.target]["members"].update(src["members"])
            else:
                removed.setdefault(r.target,set()).difference_update(src["members"])
                added.setdefault(r.target,set()).update(src["members"])
            src["members"].clear()
            src["leader"]=None
            src["additional_offices"].clear()
            src["delegates"].clear()
            closed.add(r.source)
    if len(groups)>MAX_ORGS or len(native)+len(groups)>50:
        raise ValueError("runtime organization capacity")
    if overlay is not None:
        overlay.update(added=added,revoked=revoked,office_overrides=office_overrides)
    return groups,removed,closed


def strip_projection(world,state):
    """Remove only this module's derived native profiles before NPL3 projects."""
    from app.services.oae2_compaction import roster_bases
    ids={r.target for r in records(state) if r.operation in {"create","split"}}|{k for k,r in roster_bases(state).items() if r.group is not None}
    b=world.world_bible
    present={f.id for f in b.factions if f.id.startswith(PREFIX)}
    affiliations={f for c in b.characters for f in c.faction_ids if f.startswith(PREFIX)}
    raw=b.mechanics.get(OAE,{}).get("organizations",{})
    projected={k for k in raw if k.startswith(PREFIX)}
    if not (present|affiliations|projected)<=ids:
        raise ValueError("unaccepted runtime organization profile")
    if not (present or affiliations or projected):
        return world
    mechanics=dict(b.mechanics)
    mechanics[OAE]={**mechanics[OAE],"organizations":{k:v for k,v in raw.items() if k not in ids}}
    return world.model_copy(update={"world_bible":b.model_copy(update={
        "factions":[f for f in b.factions if f.id not in ids],
        "characters":[c.model_copy(update={"faction_ids":[x for x in c.faction_ids if x not in ids]})
                      for c in b.characters],
        "mechanics":mechanics})})


def project(world,state):
    world=strip_projection(world,state)
    roots=configured(world)
    from app.services.oae2_compaction import roster_bases
    if not records(state) and not roster_bases(state):
        return world
    groups,_,closed=_replay(world,state)
    b=world.world_bible
    parents={f.id:f for f in b.factions}
    mechanics=dict(b.mechanics)
    raw=dict(mechanics[OAE]["organizations"])
    factions=list(b.factions)
    for key,g in groups.items():
        source=parents[g["root"]]
        spec=roots[g["root"]]
        factions.append(WorldFaction(id=key,name=g["name"],goal="组织成员共同利益",
            leader=g["leader"] or "",resources=list(source.resources),
            provenance=source.provenance.model_copy(update={"source_kind":"creative_addition","note":"F3 accepted dynamic organization"})))
        actions=list(spec.formal_actions) if g["kind"] in {"organization","department"} else [
            a for a in spec.formal_actions if a in {"diplomacy","intelligence","internal_reform","other"}]
        root_policy=OrganizationPolicy.model_validate(raw[g["root"]])
        mandate=spec.formation_rights
        template=mandate.offices if mandate and mandate.kind==g["kind"] and mandate.offices else {"leader":Office(title="负责人",actions=actions,rank=60)}
        assignments={**g["additional_offices"],**({g["leader"]:"leader"} if g["leader"] else {})}
        raw[key]=OrganizationPolicy(kind=g["kind"],parent_id=g["parent"],
            politics=root_policy.politics,
            governance=(root_policy.governance.model_copy(update={"offices":sorted(template),"operating_decisions":False}) if root_policy.governance else None),
            campaign=(root_policy.campaign.model_copy(update={"resource":None,"minimum_resource":0}) if root_policy.campaign else None),
            opportunities=root_policy.opportunities if g["kind"] in {"organization","department"} else {},
            merit=root_policy.merit if g["kind"] in {"organization","department"} else None,
            decision=root_policy.decision if root_policy.politics else OrganizationPolicy().decision,
            strength_attributes=root_policy.strength_attributes if root_policy.politics else {},
            controlled_resources=root_policy.controlled_resources if root_policy.politics else {},
            offices=template,
            assignments=assignments).model_dump(mode="json")
    chars=[c.model_copy(update={"faction_ids":[*c.faction_ids,
        *(key for key,g in groups.items() if c.id in g["members"])]}) for c in b.characters]
    mechanics[OAE]={**mechanics[OAE],"organizations":raw}
    return world.model_copy(update={"world_bible":b.model_copy(update={"factions":factions,"characters":chars,"mechanics":mechanics})})


def roster_overlay(world,state,faction_id,members,offices):
    from app.services.oae2_membership import records as social_records
    from app.services.oae2_governance import records as governance_records
    from app.services.oae2_compaction import roster_bases
    if not records(state) and not social_records(state) and not governance_records(state) and not roster_bases(state):
        return members,offices
    overlay={}
    groups,removed,closed=_replay(world,state,overlay=overlay)
    if faction_id in groups:
        members=set(groups[faction_id]["members"])
        leader=groups[faction_id]["leader"]
        return members,{**groups[faction_id]["additional_offices"],**({leader:"leader"} if leader else {})}
    members=(set(members)|overlay["added"].get(faction_id,set()))-removed.get(faction_id,set())
    result={k:v for k,v in offices.items() if k in members and k not in overlay["revoked"].get(faction_id,set())}
    for actor,office in overlay["office_overrides"].get(faction_id,{}).items():
        if actor in members and office is not None:
            result[actor]=office
        else:
            result.pop(actor,None)
    return members,result


def retired(state,faction_id):
    if not faction_id.startswith(PREFIX):
        return False
    from app.services.oae2_compaction import roster_bases
    base=roster_bases(state).get(faction_id)
    return bool(base and base.closed) or any(r.source==faction_id and r.operation in {"merge","dissolve"} for r in records(state))


def validate_snapshot(world,state):
    from app.services.oae2_compaction import roster_bases
    bases=roster_bases(state)
    if not records(state) and not bases:
        if (any(r.faction_id.startswith(PREFIX) for r in state.faction_states)
                or any(k.startswith("faction:"+PREFIX) for k in state.entity_attributes)):
            raise ValueError("unaccepted organization account")
        return
    groups,removed,closed=_replay(world,state)
    projected=project(world,state)
    from app.services.oae_organization import organization_roster
    rows={r.faction_id:r for r in state.faction_states}
    if len(rows)!=len(state.faction_states) or {k for k in rows if k.startswith(PREFIX)}!=set(groups):
        raise ValueError("runtime organization account identity mismatch")
    for key in set(groups)|set(removed)|set(bases):
        row=rows.get(key)
        members,_=organization_roster(projected,state,key)
        if row is None or set(row.member_character_ids)!=members or len(row.member_character_ids)!=len(members):
            raise ValueError("organization lifecycle roster differs from accepted occurrences")
        allowed=next(f.resources for f in projected.world_bible.factions if f.id==key)
        if set(row.resource_levels)!=set(allowed) or any(type(v)!=int or not 0<=v<=100 for v in row.resource_levels.values()):
            raise ValueError("invalid lifecycle stock")
        if key in closed and any(row.resource_levels.values()):
            raise ValueError("retired organization holds stock")
    from app.services.world_profile import resolve_world_profile
    package=resolve_world_profile(projected.world_bible).rule_package
    if {k.partition(":")[2] for k in state.entity_attributes if k.startswith("faction:"+PREFIX)} != (set(groups) if package and package.attributes else set()):
        raise ValueError("unaccepted organization mechanics account")
    for key,g in groups.items():
        values=state.entity_attributes.get("faction:"+key,{})
        if package:
            if set(values)!=set(package.attributes):
                raise ValueError("missing dynamic organization attributes")
            for attr,definition in package.attributes.items():
                definition.check(values[attr])
        if key in closed and values!=_neutral_accounts(projected,configured(projected)[g["root"]]):
            raise ValueError("retired organization retains unsettled accounts")
    events={e.id:e for e in state.events}
    for r in records(state):
        ev=events.get(_event_id(r))
        if ev is None:
            if len(state.events)<200 or r.turn>=state.turn_index:
                raise ValueError("missing organization lifecycle receipt")
            continue
        if (ev.turn_index!=r.turn or ev.event_type!="faction_action"
                or ev.actor_ref!=EntityRef(kind="character",id=r.actor)
                or ev.target_refs!=[EntityRef(kind="faction",id=r.source),EntityRef(kind="faction",id=r.target)]
                or ev.source_action_id!=ev.id or set(ev.known_by_character_ids)!={r.actor,*r.members,*([r.leader] if r.leader else [])}):
            raise ValueError("invalid accepted organization occurrence")


def validate_continuation(before,after):
    old=records(before)
    new=records(after)
    if new[:len(old)]!=old or len(new)-len(old)>1 or any(r.turn!=after.turn_index for r in new[len(old):]):
        raise ValueError("organization lifecycle history cannot be rewritten")


def _player(world):
    return next((c.id for c in world.world_bible.characters if c.name==world.protagonist_name),None)


def _location(world,state,actor):
    from app.services.state_transition import resolve_npc_presence
    if actor==_player(world):
        return state.current_location_id
    return next((r.location_id for r in resolve_npc_presence(world,state.day_index,state.minute_of_day,
        state.npc_travel,life_state=state) if r.character_id==actor),None)


def _willing(world,state,actor,leader,root,*,explicit_actor):
    from app.services.npl3_life import dead
    if dead(world,state,actor) or _location(world,state,actor)!=_location(world,state,leader) or not _location(world,state,actor):
        return False
    if actor==_player(world):
        return actor==explicit_actor
    if actor==leader:
        return True
    relation=next((r for r in state.npc_relationships if r.source_character_id==actor and r.target_character_id==leader),None)
    return relation is not None and relation.trust>=root.min_trust and relation.trust+relation.respect-relation.tension>=root.min_trust


def _referenced(world,state,ident):
    # Reviewed fixed-party contracts and other immutable capabilities cannot
    # silently be rebound. Keep the old identity until such obligations settle.
    def contains(v):
        if isinstance(v,str): return v in {ident,"faction:"+ident}
        if isinstance(v,list): return any(contains(x) for x in v)
        if isinstance(v,dict): return any(contains(x) for x in v.values())
        return False
    from app.services.urs_foundation import requires_registration
    if requires_registration(world,state,ident):
        return True
    if any(contains(e.model_dump(mode="json")) for e in world.world_bible.entities):
        return True
    from app.services.oae2_membership import KIND as SOCIAL_KIND
    from app.services.oae2_compaction import KINDS as COMPACTED_KINDS
    return any(r.ref.kind not in {KIND,SOCIAL_KIND,*COMPACTED_KINDS} and contains(r.model_dump(mode="json")) for r in state.entity_states)


def _row(state,fid):
    return next(r for r in state.faction_states if r.faction_id==fid)


def _neutral_accounts(world,root):
    from app.services.world_profile import resolve_world_profile
    package=resolve_world_profile(world.world_bible).rule_package
    if package is None:
        return {}
    from app.services.npl_resource_capabilities import _protected
    protected=_protected(package)
    return {key:(0 if a.kind=="integer" and key not in protected and (a.minimum is None or a.minimum<=0)
                   and (a.maximum is None or a.maximum>=0) else a.default)
            for key,a in package.attributes.items()}


def _transfer(world,state,source,target,root,*,numerator,denominator):
    from app.services.world_profile import resolve_world_profile
    src,dst=_row(state,source),_row(state,target)
    if set(src.resource_levels)!=set(dst.resource_levels):
        raise ValueError("incompatible resource accounts")
    stock={k:v*numerator//denominator for k,v in src.resource_levels.items()}
    if any(dst.resource_levels[k]+v>100 for k,v in stock.items()):
        raise ValueError("organization stock capacity")
    accounts={}
    a=state.entity_attributes.get("faction:"+source,{})
    b=state.entity_attributes.get("faction:"+target,{})
    package=resolve_world_profile(world.world_bible).rule_package
    neutral=_neutral_accounts(world,root)
    for key in root.transferable_attributes:
        value=a[key]*numerator//denominator
        package.attributes[key].check(b[key]+value)
        package.attributes[key].check(a[key]-value)
        accounts[key]=value
    if numerator==denominator and any(a.get(k)!=v for k,v in neutral.items() if k not in root.transferable_attributes):
        raise ValueError("nontransferable live account must be settled first")
    for k,v in stock.items():
        src.resource_levels[k]-=v
        dst.resource_levels[k]+=v
    for k,v in accounts.items():
        a[k]-=v
        b[k]+=v
    return stock,accounts


def parse_command(text):
    if not text.strip().startswith("组织演化 "):
        return None
    parts=text.strip().split()
    if len(parts)<3:
        raise ValueError("invalid lifecycle command")
    op={"创建":"create","分裂":"split","合并":"merge","解散":"dissolve","继承":"inherit"}.get(parts[1])
    if op=="create" and len(parts) in {5,6}:
        return op,parts[2],parts[3],parts[4],tuple(parts[5].split(",")) if len(parts)==6 else ()
    if op=="split" and len(parts)==6:
        return op,parts[2],parts[3],parts[4],tuple(parts[5].split(","))
    if op in {"merge","inherit"} and len(parts)==4:
        return op,parts[2],parts[3],"",()
    if op=="dissolve" and len(parts)==3:
        return op,parts[2],"","",()
    raise ValueError("invalid lifecycle command")


def settle(world,state,actor,command,*,autonomous=False):
    """Detached operation; called by trusted F3, never from a model delta."""
    from app.services.npl3_spawn import project_world
    from app.services.oae_organization import organization_roster,permitted
    from app.services.npl3_life import dead
    from app.services.oae_operations import append_receipt
    world=project_world(world,state)
    groups,removed,closed=_replay(world,state)
    roots=configured(world)
    op,source,arg,name,selected=command
    rootid=groups[source]["root"] if source in groups else source
    spec=roots.get(rootid)
    from app.services.oae2_membership import records as social_records
    from app.services.oae2_governance import records as governance_records
    if (any(e.turn_index==state.turn_index and e.id.startswith(("oae2-campaign-","oae2-authority-")) for e in state.events)
            or spec is None or source in closed or actor is None or dead(world,state,actor)
            or len(records(state))>=MAX_RECEIPTS or any(r.turn==state.turn_index for r in [*records(state),*social_records(state),*governance_records(state)])
            or autonomous and (actor==_player(world) or not spec.autonomous)
            or not autonomous and actor!=_player(world)):
        raise ValueError("unavailable organization lifecycle")
    members,offices=organization_roster(world,state,source)
    if actor not in members or not _location(world,state,actor):
        raise ValueError("organization membership or presence required")
    result=state.model_copy(deep=True)
    leader=actor
    moved=[]
    stock={}
    accounts={}
    kind="faction"
    target=source
    if op in {"create","split"}:
        kind=arg
        if (kind not in spec.kinds or not name.strip() or len(name)>80
                or len(groups)>=MAX_ORGS or len(world.world_bible.factions)>=50
                or any(f.name==name for f in world.world_bible.factions)
                or sum(g["root"]==rootid and k not in closed for k,g in groups.items())>=spec.max_children):
            raise ValueError("invalid organization creation or capacity")
        if (op=="split" or kind in {"organization","department"}) and not permitted(world,state,source,actor,"internal_reform"):
            raise ValueError("formal organization changes require current authority")
        target=_new_id(world,state.turn_index,source,actor,name)
        moved=[actor,*selected] if op=="create" else list(selected)
        if op=="create" and (len(set(moved))!=len(moved) or not set(moved)<=members
                or any(not _willing(world,state,x,actor,spec,explicit_actor=actor) for x in moved)):
            raise ValueError("founding partner refused or absent")
        if autonomous and op=="create":
            moved.extend(x for x in sorted(members) if x!=actor and x!=_player(world)
                         and _willing(world,state,x,actor,spec,explicit_actor=None))
            moved=moved[:4]
            if len(moved)<2: raise ValueError("no independent founding partner")
        if op=="split":
            if (not moved or actor in moved or len(set(moved))!=len(moved) or not set(moved)<members
                    or _referenced(world,state,source)):
                raise ValueError("split requires consenting nonleader members and no immutable obligation")
            leader=moved[0]
            if any(not _willing(world,state,x,actor,spec,explicit_actor=actor) for x in moved):
                raise ValueError("split member refused")
        result.faction_states.append(FactionStateRecord(faction_id=target,member_character_ids=sorted(moved),
            resource_levels={k:0 for k in _row(state,source).resource_levels},influence=0,cohesion=50))
        neutral=_neutral_accounts(world,spec)
        if neutral:
            result.entity_attributes["faction:"+target]=neutral
        from app.services.urs_foundation import fund
        accounts=fund(world,state,result,source,target,actor,rootid,spec,op,kind)
        if op=="split":
            stock,accounts=_transfer(world,result,source,target,spec,numerator=len(moved),denominator=len(members))
            _row(result,source).member_character_ids=sorted(members-set(moved))
    elif op=="inherit":
        from app.services.oae_organization import policies
        if policies(world)[source].governance is not None:
            raise ValueError("reviewed governance required for succession")
        if source not in groups or arg not in members or "internal_reform" not in spec.formal_actions:
            raise ValueError("succession requires a reviewed living member")
        current=groups[source]["leader"]
        if current!=actor and current and dead(world,state,current):
            if arg!=actor or any(not _willing(world,state,x,actor,spec,explicit_actor=actor)
                     for x in members if x!=actor and not dead(world,state,x)):
                raise ValueError("vacant office lacks independent member support")
        elif current!=actor or arg==actor or not permitted(world,state,source,actor,"internal_reform") or not _willing(world,state,arg,actor,spec,explicit_actor=actor):
            raise ValueError("succession requires current leader and consenting successor")
        leader=arg
        moved=[arg]
    elif op in {"merge","dissolve"}:
        if (source not in groups or groups[source]["leader"]!=actor or not permitted(world,state,source,actor,"internal_reform")
                or _referenced(world,state,source)
                or any(g["parent"]==source and key not in closed for key,g in groups.items())):
            raise ValueError("retirement requires leader and settled obligations/children")
        target=arg if op=="merge" else groups[source]["parent"]
        if target in closed or target==source or target not in {f.id for f in world.world_bible.factions}:
            raise ValueError("invalid recipient")
        dest,_=organization_roster(world,state,target)
        if op=="merge":
            if target not in groups or groups[target]["root"]!=rootid:
                raise ValueError("merger requires same reviewed root")
            leader=groups[target]["leader"]
            if not _willing(world,state,leader,actor,spec,explicit_actor=actor):
                raise ValueError("recipient leader refused")
        else:
            leader=actor
            if not members<=dest:
                # Return former members only, with the recipient's independently
                # consenting manager. Never force a third-party organization to join.
                if target in groups:
                    eligible=groups[target]["leader"]
                else:
                    _,dest_offices=organization_roster(world,state,target)
                    eligible=next((x for x in sorted(dest_offices)
                        if permitted(world,state,target,x,"internal_reform")),None)
                    if not members-dest<=removed.get(target,set()):
                        raise ValueError("cannot create new parent memberships on dissolution")
                if eligible is None or not _willing(world,state,eligible,actor,spec,explicit_actor=actor):
                    raise ValueError("recipient manager refused")
                leader=eligible
        if any(not _willing(world,state,x,leader,spec,explicit_actor=actor) for x in members):
            raise ValueError("member refused")
        moved=sorted(members)
        stock,accounts=_transfer(world,result,source,target,spec,numerator=1,denominator=1)
        if op in {"merge","dissolve"}:
            _row(result,target).member_character_ids=sorted(dest|members)
        _row(result,source).member_character_ids=[]
        _row(result,source).influence=0
        _row(result,source).cohesion=0
    else:
        raise ValueError("unsupported lifecycle operation")
    if op in {"split","merge","dissolve"}:
        from app.services.oae2_authority import operation_allowed
        debits=dict(stock)
        for key,amount in accounts.items():
            debits[key]=debits.get(key,0)+amount
        if not operation_allowed(world,state,source,actor,"internal_reform",
                target=target if op!="split" else None,debits=debits):
            raise ValueError("organization reorganization exceeds jurisdiction or debit ceiling")
    r=Occurrence(turn=state.turn_index,minute=(state.day_index-1)*1440+state.minute_of_day,
        operation=op,actor=actor,source=source,target=target,root=rootid,name=name,kind=kind,
        members=moved,leader=leader,stock=stock,accounts=accounts,location=_location(world,state,actor),autonomous=autonomous)
    eid=_event_id(r)
    result.entity_states.append(EntityState(ref=EntityRef(kind=KIND,id=eid),
        components={STATE:ComponentInstance(type_id=STATE,data=r.model_dump(mode="json"))}))
    audience=sorted({actor,*moved,*([leader] if leader else [])})
    event=WorldEventRecord(id=eid,turn_index=state.turn_index,event_type="faction_action",
        actor_ref=EntityRef(kind="character",id=actor),target_refs=[EntityRef(kind="faction",id=source),EntityRef(kind="faction",id=target)],
        source_action_id=eid,participant_character_ids=audience,known_by_character_ids=audience,
        summary={"create":"成立组织：","split":"组织分立：","merge":"组织合并：","dissolve":"组织解散：","inherit":"组织负责人继任："}[op]+(name or source),
        location_id=r.location,day_index=state.day_index,minute_of_day=state.minute_of_day,world_time=state.world_time,importance=3)
    append_receipt(result,event)
    for fid in {source,target}:
        row=_row(result,fid)
        row.last_event_id=eid
        row.last_updated_turn=state.turn_index
    from app.services.urs_foundation import register
    register(world,state,result)
    validate_snapshot(world,result)
    return result,event


def _distressed(state,fid,policy):
    v=policy.viability
    if v is None:
        return False
    row=_row(state,fid)
    return (v.account is not None and state.entity_attributes["faction:"+fid][v.account]<v.minimum_cash
            or v.resource is not None and row.resource_levels[v.resource]<v.minimum_stock)


def autonomous_candidate(world,previous,state):
    """At most one candidate, on accepted clock crossing; no player impersonation."""
    if CONFIG not in world.world_bible.mechanics or state.turn_index!=previous.turn_index+1:
        return None
    from app.services.npl3_spawn import project_world
    from app.services.oae_organization import organization_roster
    from app.services.oae_local_decision import _personal
    from app.services.npl3_life import dead
    world=project_world(world,state)
    groups,_,closed=_replay(world,state)
    if len(records(state))>=MAX_RECEIPTS or any(r.turn==state.turn_index for r in records(state)):
        return None
    now=(state.day_index-1)*1440+state.minute_of_day
    before=(previous.day_index-1)*1440+previous.minute_of_day
    people={c.id:c for c in world.world_bible.characters}
    candidates=[]
    for root,spec in sorted(configured(world).items()):
        kind=spec.formation_rights.kind if spec.formation_rights else "faction"
        if not spec.autonomous or kind not in spec.kinds or len(groups)>=MAX_ORGS or now//spec.interval_minutes==before//spec.interval_minutes or _distressed(state,root,spec):
            continue
        if sum(g["root"]==root and k not in closed for k,g in groups.items())>=spec.max_children:
            continue
        members,_=organization_roster(world,state,root)
        for actor in sorted(members):
            c=people[actor]
            if (actor==_player(world) or c.simulation_tier=="background" or dead(world,state,actor)
                    or any(g["root"]==root and actor in g["members"] and k not in closed for k,g in groups.items())):
                continue
            support=[x for x in members if x not in {actor,_player(world)}
                     and _willing(world,state,x,actor,spec,explicit_actor=None)]
            # Positive support, personal goal/personality and current social
            # opportunity, not a preauthored NPC or future occurrence ID.
            from app.services.ame_market import social_benefit,social_configured
            pressure=social_benefit(world,state,actor,root,"formation")
            if social_configured(world,actor,root,"formation") and not pressure:
                continue
            score=len(support)*10+_personal(c,state,"internal_reform")+pressure
            if support and score>0:
                name=c.name+("的新组织-" if spec.formation_rights else "的派系-")+str(state.turn_index)
                candidates.append((-score,root,actor,name,kind))
    # Structural changes use accepted cohesion, current authority and voluntary
    # participation. D03/D04 will add political utility and constitutional votes.
    structural=[]
    for fid,g in sorted(groups.items()):
        spec=configured(world)[g["root"]]
        if fid in closed or not spec.autonomous or now//spec.interval_minutes==before//spec.interval_minutes:
            continue
        row=_row(state,fid)
        leader=g["leader"]
        living=sorted(x for x in g["members"] if not dead(world,state,x))
        if leader and dead(world,state,leader):
            for actor in living:
                if actor!=_player(world) and all(_willing(world,state,x,actor,spec,explicit_actor=None) for x in living):
                    structural.append((-100,fid,actor,("inherit",fid,actor,"",())))
            continue
        if not leader or leader==_player(world) or leader not in living:
            continue
        distress=_distressed(state,fid,spec)
        if (row.cohesion<=15 or distress) and not _referenced(world,state,fid):
            structural.append((-80,fid,leader,("dissolve",fid,"","",())))
        if row.cohesion<=35 or distress:
            for other,recipient in sorted(groups.items()):
                if (other==fid or other in closed or recipient["root"]!=g["root"]
                        or recipient["leader"]==_player(world) or _distressed(state,other,spec)
                        or not distress and _row(state,other).cohesion<=row.cohesion):
                    continue
                structural.append((-60,fid,leader,("merge",fid,other,"",())))
            for member in living:
                if member!=leader and member!=_player(world) and _willing(world,state,member,leader,spec,explicit_actor=None):
                    structural.append((-40,fid,leader,("inherit",fid,member,"",())))
                    if len(groups)<MAX_ORGS:
                        structural.append((-30,fid,leader,("split",fid,g["kind"],people[member].name+"的组织-"+str(state.turn_index),(member,))))
    for _,_,actor,cmd in sorted(structural)[:8]:
        try:
            settle(world,state,actor,cmd,autonomous=True)
            return actor,cmd
        except (ValueError,TypeError,KeyError,AttributeError,StopIteration):
            continue
    for _,root,actor,name,kind in sorted(candidates)[:8]:
        cmd=("create",root,kind,name,())
        if configured(world)[root].formation_rights:
            try:
                settle(world,state,actor,cmd,autonomous=True)
            except (ValueError,TypeError,KeyError,AttributeError,StopIteration):
                continue
        return actor,cmd
    return None


def visible_notices(world,state):
    player=_player(world)
    return [e.summary for e in state.events if e.id.startswith(EVENT_PREFIX)
            and e.turn_index==state.turn_index and player in e.known_by_character_ids]
