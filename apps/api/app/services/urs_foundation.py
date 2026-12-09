"""R05D: explicit formation mandate, independent from office and membership.

D01 owns creation, resources and roster; URS owns initial entitlement facts.
No entitlement is inferred from a leader title or administrative relationship.
"""
from __future__ import annotations
from typing import Literal
from pydantic import Field, model_validator
from app.domain.entities import DomainModel,EntityRef,EntityDefinition,EntityProvenance,ComponentInstance
from app.services import urs_rights as u


class FormationPolicy(DomainModel):
    kind: Literal["organization","department","faction","alliance"]
    rights: list[u.Right] = Field(min_length=1,max_length=5)
    representative_office: str = Field(min_length=1,max_length=64)
    mode: Literal["share","exclusive","eligibility"] = "exclusive"
    initial_units: int = Field(default=1,ge=1,le=u.MAX_UNITS)
    resource_attribute: str | None = None
    resource_action: Literal["trade","internal_reform","other"] = "trade"
    initial_amount: int = Field(default=0,ge=0,le=u.MAX_UNITS)
    reserve: int = Field(default=0,ge=0,le=u.MAX_UNITS)

    @model_validator(mode="after")
    def check(self):
        if (len(set(self.rights))!=len(self.rights)
            or self.mode!="share" and self.initial_units!=1
            or "root_authority" in self.rights and (self.rights!=["root_authority"] or self.mode!="exclusive")
            or "ownership" in self.rights and self.mode=="eligibility"
            or bool(self.resource_attribute)!=bool(self.initial_amount)):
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
        governs=["leader"] if {"vote","root_authority"} & set(p.rights) else []
        spec=u.RightsPool(target=EntityRef(kind="faction",id=fid),mode=p.mode,
            rights=p.rights,issued_units=p.initial_units,
            holders=[u.Holding(holder=EntityRef(kind="faction",id=owner),units=p.initial_units)],
            representatives={owner:"leader" if owner.startswith(life.PREFIX) else p.representative_office},
            governs_offices=governs)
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
