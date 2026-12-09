"""R05D: explicit formation mandate, independent from office and membership.

D01 owns creation, resources and roster; URS owns initial entitlement facts.
No entitlement is inferred from a leader title or administrative relationship.
"""
from __future__ import annotations
from typing import Literal
from pydantic import Field, model_validator
from app.domain.entities import DomainModel,EntityRef,EntityDefinition,EntityProvenance,ComponentInstance
from app.services import urs_rights as u
from app.services.oae_organization import Office


class FormationPolicy(DomainModel):
    kind: Literal["organization","department","faction","alliance"]
    rights: list[u.Right] = Field(min_length=1,max_length=5)
    representative_office: str = Field(min_length=1,max_length=64)
    mode: Literal["share","exclusive","eligibility"] = "exclusive"
    initial_units: int = Field(default=1,ge=1,le=u.MAX_UNITS)
    # Explicit reviewed initial grants; no involuntary contribution by recipients.
    coholders: list[u.Holding] = Field(default_factory=list,max_length=16)
    coholder_representatives: dict[str,str] = Field(default_factory=dict,max_length=16)
    offices: dict[str,Office] = Field(default_factory=dict,max_length=16)
    board_offices: list[str] = Field(default_factory=list,max_length=8)
    managed_offices: list[str] = Field(default_factory=list,max_length=8)
    delegation: bool = False
    responsibility_weight: int = Field(default=3,ge=0,le=10)
    resource_attribute: str | None = None
    resource_action: Literal["trade","internal_reform","other"] = "trade"
    initial_amount: int = Field(default=0,ge=0,le=u.MAX_UNITS)
    reserve: int = Field(default=0,ge=0,le=u.MAX_UNITS)

    @model_validator(mode="after")
    def check(self):
        if (len(set(self.rights))!=len(self.rights)
            or self.mode=="exclusive" and self.initial_units!=1
            or "root_authority" in self.rights and (self.rights!=["root_authority"] or self.mode!="exclusive")
            or "ownership" in self.rights and self.mode=="eligibility"
            or bool(self.resource_attribute)!=bool(self.initial_amount)
            or self.coholders and (self.mode=="exclusive" or sum(h.units for h in self.coholders)>=self.initial_units)
            or len({h.holder.storage_key for h in self.coholders})!=len(self.coholders)
            or self.mode=="eligibility" and (self.initial_units!=1+len(self.coholders) or any(h.units!=1 for h in self.coholders))
            or self.offices and ("leader" not in self.offices or not {"vote","root_authority"}&set(self.rights))
            or bool(self.board_offices)!=bool(self.managed_offices)
            or len(set(self.board_offices))!=len(self.board_offices) or len(set(self.managed_offices))!=len(self.managed_offices)
            or not set(self.board_offices+self.managed_offices)<=set(self.offices)
            or set(self.board_offices)&set(self.managed_offices) or "leader" in self.managed_offices
            or self.delegation and not {"vote","root_authority"}&set(self.rights)):
            raise ValueError("invalid explicit formation rights")
        return self


def validate_policy(world,root,spec,p):
    mandate=spec.formation_rights
    if mandate is None:
        return
    if (mandate.kind not in spec.kinds or mandate.representative_office not in p.offices
        or "internal_reform" not in p.offices[mandate.representative_office].actions
        or ("vote" in mandate.rights or "root_authority" in mandate.rights)
           and (not p.governance or p.governance.mode!="vote")
        or mandate.resource_attribute and mandate.resource_action not in p.offices[mandate.representative_office].actions):
        raise ValueError("formation mandate requires reviewed authority")
    from app.services.oae_organization import policies
    orgs=policies(world)
    people={c.id for c in world.world_bible.characters}
    for h in mandate.coholders:
        if h.holder.kind=="character" and h.holder.id in people:
            continue
        if (h.holder.kind!="faction" or h.holder.id==root or h.holder.id not in orgs
            or mandate.coholder_representatives.get(h.holder.id) not in orgs[h.holder.id].offices):
            raise ValueError("invalid reviewed founding coholder")
    for office in mandate.offices.values():
        if office.reports_to and office.reports_to not in mandate.offices:
            raise ValueError("unbound formation reporting office")
    if mandate.resource_attribute:
        from app.services.urs_transactions import _account
        _account(world,mandate.resource_attribute)


def mandates_enabled(world):
    raw=world.world_bible.mechanics.get("eden_oae2_lifecycle",{}).get("roots",{})
    return any(isinstance(p,dict) and p.get("formation_rights") for p in raw.values())


def entries(world,state):
    if state is None or not mandates_enabled(world):
        return {}
    from app.services import oae2_lifecycle as life
    roots=life.configured(world)
    groups,_,closed=life._replay(world,state)
    result={}
    for fid,g in sorted(groups.items()):
        p=roots[g["root"]].formation_rights
        if not p or g["kind"]!=p.kind:
            continue
        if fid in closed:
            raise ValueError("retired organization has unsettled founding rights")
        owner=g["parent"]
        key="formation-"+fid
        governs=sorted(set(p.offices or {"leader":None})-set(p.managed_offices)) if {"vote","root_authority"} & set(p.rights) else []
        if any(h.holder.storage_key=="faction:"+owner for h in p.coholders):
            raise ValueError("duplicate founding principal")
        spec=u.RightsPool(target=EntityRef(kind="faction",id=fid),mode=p.mode,
            rights=p.rights,issued_units=p.initial_units,
            holders=[u.Holding(holder=EntityRef(kind="faction",id=owner),units=p.initial_units-sum(h.units for h in p.coholders)),*p.coholders],
            representatives={**p.coholder_representatives,owner:"leader" if owner.startswith(life.PREFIX) else p.representative_office},
            governs_offices=governs,board_offices=p.board_offices,managed_offices=p.managed_offices)
        e=EntityDefinition(ref=EntityRef(kind=u.KIND,id=key),name=g["name"]+" 初始权益",
            provenance=EntityProvenance(note="F3 accepted reviewed formation mandate"),
            components={u.CONFIG:ComponentInstance(type_id=u.CONFIG,data=spec.model_dump(mode="json"))})
        result[key]=(e,spec)
    return result


def runtime_definitions(world,state):
    return [e for e,_ in entries(world,state).values()]


def requires_registration(world,state,fid):
    return "formation-"+fid in entries(world,state)


def _authorized(world,state,source,target,actor,root,policy):
    from app.services.oae_organization import organization_roster
    from app.services.oae2_authority import operation_allowed
    from app.services.oae2_lifecycle import PREFIX
    _,offices=organization_roster(world,state,source)
    office="leader" if source.startswith(PREFIX) else policy.representative_office
    if (offices.get(actor)!=office or sum(v==office for v in offices.values())!=1
        or not operation_allowed(world,state,source,actor,"internal_reform",target=target,debits={})):
        raise ValueError("formation requires unique authorized institutional representative")
    if policy.resource_attribute and not operation_allowed(world,state,source,actor,policy.resource_action,
            target=target,debits={policy.resource_attribute:policy.initial_amount}):
        raise ValueError("formation resource authorization denied")


def fund(world,state,result,source,target,actor,root,spec,op,kind):
    p=spec.formation_rights
    if p is None or kind!=p.kind:
        return {}
    if op!="create":
        raise ValueError("rights-bearing formation cannot use ordinary split")
    if len(u.configurations(world))+len(entries(world,state))>=u.MAX_POOLS:
        raise ValueError("rights pool capacity")
    _authorized(world,state,source,target,actor,root,p)
    if not p.resource_attribute:
        return {}
    from app.services.urs_transactions import _account
    from app.services.rule_engine import checked_integer_add
    k=p.resource_attribute
    a=result.entity_attributes["faction:"+source]
    b=result.entity_attributes["faction:"+target]
    if b[k]!=0 or a[k]-p.initial_amount<p.reserve:
        raise ValueError("insufficient reviewed formation resources")
    a[k]=checked_integer_add(_account(world,k),a[k],-p.initial_amount)
    b[k]=checked_integer_add(_account(world,k),b[k],p.initial_amount)
    return {k:p.initial_amount}


def register(world,before,result):
    old=entries(world,before)
    new=entries(world,result)
    for key in sorted(set(new)-set(old)):
        e,s=new[key]
        result.entity_states.append(u._initial(e,s))


def validate_continuation(world,before,after):
    if not mandates_enabled(world):
        return
    from app.services import oae2_lifecycle as life
    old,new=entries(world,before),entries(world,after)
    if not set(old)<=set(new):
        raise ValueError("formation rights cannot disappear")
    added=set(new)-set(old)
    if not added:
        return
    if len(added)!=1:
        raise ValueError("one registered formation per accepted turn")
    key=next(iter(added))
    e,s=new[key]
    r=next((r for r in life.records(after) if r.target==s.target.id and r.turn==after.turn_index
            and r.operation=="create"),None)
    if r is None or before.turn_index+1!=after.turn_index:
        raise ValueError("formation requires newly accepted D01 creation")
    p=life.configured(world)[r.root].formation_rights
    _authorized(world,before,r.source,r.target,r.actor,r.root,p)
    expected={p.resource_attribute:p.initial_amount} if p.resource_attribute else {}
    if r.accounts!=expected or r.stock:
        raise ValueError("formation receipt does not match reviewed resource mandate")
    neutral=life._neutral_accounts(world,life.configured(world)[r.root])
    if p.resource_attribute:
        neutral[p.resource_attribute]=p.initial_amount
    if after.entity_attributes.get("faction:"+r.target,{})!=neutral:
        raise ValueError("formation account contains unapproved initial resources")
    if p.resource_attribute:
        k=p.resource_attribute
        prior=before.entity_attributes["faction:"+r.source][k]
        if (prior-p.initial_amount<p.reserve
            or after.entity_attributes["faction:"+r.source][k]!=prior-p.initial_amount
            or after.entity_attributes["faction:"+r.target][k]!=p.initial_amount):
            raise ValueError("formation resources not conserved")


def mandate_for(world,state,fid):
    if not mandates_enabled(world):
        return None
    from app.services import oae2_lifecycle as life
    g=life._replay(world,state)[0].get(fid)
    if not g:
        return None
    p=life.configured(world)[g["root"]].formation_rights
    return (g,p) if p and p.kind==g["kind"] else None


def nomination_source(world,state,fid,office,proposer,candidate):
    """An explicit reviewed principal may nominate a living member of its own organization."""
    bound=mandate_for(world,state,fid)
    if not bound or not candidate:
        return None
    g,p=bound
    if not p.delegation or office in p.managed_offices:
        return None
    from app.services.urs_transactions import actor_for
    from app.services.oae_organization import organization_roster
    from app.services.npl3_life import dead
    _,s=entries(world,state)["formation-"+fid]
    for h in s.holders:
        if h.holder.kind!="faction" or actor_for(world,state,s,h.holder,target=fid)!=proposer:
            continue
        members,_=organization_roster(world,state,h.holder.id)
        if candidate in members and not dead(world,state,candidate):
            return h.holder.id
    return None


def delegated_interest(world,state,fid,actor,candidate,incumbent):
    """Signed sponsor preference from actual source relationships and known merit."""
    bound=mandate_for(world,state,fid)
    if not bound:
        return 0
    g,p=bound
    sponsor=g.get("delegates",{}).get(actor)
    if not sponsor or not p.responsibility_weight:
        return 0
    from app.services.urs_transactions import actor_for
    from app.services.oae2_membership import _trust
    from app.services.oae2_opportunity import merit_bonus
    from app.services.oae_organization import organization_roster
    _,s=entries(world,state)["formation-"+fid]
    representative=actor_for(world,state,s,EntityRef(kind="faction",id=sponsor),target=fid)
    if not representative:
        return 0
    members,_=organization_roster(world,state,sponsor)
    # Positive and negative relations permit resistance; loyalty is not obedience.
    loyalty=_trust(state,actor,representative)-50 if actor!=representative else 50
    def value(person):
        if not person:
            return 0
        return (_trust(state,representative,person)-50 if person!=representative else 50)+(
            20 if person in members else 0)+merit_bonus(state,sponsor,person,representative,1)
    return max(-100,min(100,p.responsibility_weight*loyalty*(value(candidate)-value(incumbent))//100))


def delegated_utility(world,state,fid,actor,benefit,*,counterparty=None,counterparty_benefit=0):
    """Additional local expected utility, not a grant of operational power."""
    bound=mandate_for(world,state,fid)
    if not bound:
        return 0
    g,p=bound
    sponsor=g.get("delegates",{}).get(actor)
    if not sponsor or not p.responsibility_weight:
        return 0
    from app.services.urs_transactions import actor_for
    from app.services.oae2_membership import _trust
    _,s=entries(world,state)["formation-"+fid]
    principal=EntityRef(kind="faction",id=sponsor)
    representative=actor_for(world,state,s,principal,target=fid)
    if not representative:
        return 0
    loyalty=_trust(state,actor,representative)-50 if actor!=representative else 50
    # The sponsor's reviewed stake or mandate links target outcomes to its
    # interests. A direct exchange may also affect the sponsor separately.
    units=next((h.units for h in s.holders if h.holder==principal),0)
    expected=benefit*units//s.issued_units
    if sponsor==counterparty:
        expected+=counterparty_benefit
    return p.responsibility_weight*loyalty*expected//100


def responsibility_view(world,state,source,viewer):
    """Only the currently authorized source representative can inspect its mandates.

    Merit uses existing audience-scoped OAE evidence; private loyalty, unknown
    plans, and other organizations' internal accounts are not disclosed.
    """
    if not mandates_enabled(world):
        return []
    from app.services import oae2_lifecycle as life
    from app.services.urs_transactions import actor_for
    from app.services.oae2_opportunity import merit
    from app.services.oae_organization import organization_roster
    principal=EntityRef(kind="faction",id=source)
    groups,_,_=life._replay(world,state)
    out=[]
    for key,(_,s) in sorted(entries(world,state).items()):
        if not any(h.holder==principal for h in s.holders):
            continue
        if actor_for(world,state,s,principal,target=s.target.id)!=viewer:
            continue
        g=groups[s.target.id]
        _,offices=organization_roster(world,state,s.target.id)
        for actor,sponsor in sorted(g.get("delegates",{}).items()):
            if sponsor==source and actor in offices:
                out.append({"organization":s.target.id,"actor":actor,"office":offices[actor],
                    "known_merit":merit(state,s.target.id,actor,viewer=viewer)})
    return out
