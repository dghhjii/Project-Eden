"""WCS-R2: compact declarative design -> existing reviewed configuration.

This is a compiler, not a simulation engine. Every numeric parameter,
appointment, holding and permission originates in the design. Native
contracts still validate shape and cross references; review remains explicit.
Advanced native features can use the legacy raw candidate path.
"""
from __future__ import annotations
from contextlib import contextmanager
from typing import Annotated, Literal
from pydantic import Field, StrictInt, StrictBool, StrictStr, model_validator
from pydantic_core import PydanticCustomError
from app.domain.entities import DomainModel, EntityDefinition, EntityRef, EntityProvenance, ComponentInstance
from app.services.rule_engine import AttributeSpec, ActionRule, Condition, Effect
from app.services.oae_organization import Action, Office, OrganizationPolicies, OrganizationPolicy
from app.services.oae2_authority import Institution
from app.services.oae2_governance import GovernancePolicy
from app.services.oae2_opportunity import OpportunityPolicy, MeritPolicy
from app.services.oae2_lifecycle import RootPolicy, LifecyclePolicy, OrganizationKind
from app.services.urs_foundation import FormationPolicy
from app.services import ame_market as ame, urs_rights as urs, uwe_evolution as uwe
from app.schemas import ReviewedInitialAccount
from app.services.urc_catalogue import TemplateSelection, MAX_SELECTIONS, apply_templates


OrdinaryAmount = Annotated[StrictInt, Field(ge=1, le=20)]


class OrdinaryDesign(DomainModel):
    label: StrictStr=Field(min_length=1,max_length=80)
    minutes: StrictInt=Field(ge=1,le=60)
    # Exact resource keys and signed additive effects, never arbitrary formulas.
    requirements: dict[StrictStr,StrictInt]=Field(default_factory=dict,max_length=8)
    costs: dict[StrictStr,OrdinaryAmount]=Field(default_factory=dict,max_length=8)
    gains: dict[StrictStr,OrdinaryAmount]=Field(default_factory=dict,max_length=8)
    max_before: dict[StrictStr,StrictInt]=Field(default_factory=dict,max_length=8)

    @model_validator(mode="after")
    def positive(self):
        if sum(self.costs.values())+sum(self.gains.values())>20:
            raise PydanticCustomError("wcs_action_effect_budget",
                                      "ordinary action effects exceed existing local execution bound")
        if not self.costs and not self.gains:
            raise PydanticCustomError("wcs_action_no_effect",
                                      "ordinary action requires an actual effect")
        return self


class OfficeDesign(DomainModel):
    title: StrictStr=Field(min_length=1,max_length=80)
    actions: list[Action]=Field(default_factory=list,max_length=8)
    rank: StrictInt=Field(default=0,ge=0,le=100)
    reports_to: StrictStr|None=None


class FormationDesign(DomainModel):
    kinds: list[OrganizationKind]=Field(min_length=1,max_length=4)
    autonomous: StrictBool=False
    interval_minutes: StrictInt=Field(default=1440,ge=15,le=1440)
    max_children: StrictInt=Field(default=4,ge=1,le=8)
    transferable_attributes: list[StrictStr]=Field(default_factory=list,max_length=8)
    representative_office: StrictStr|None=None
    formation_kind: OrganizationKind|None=None
    rights: list[urs.Right]=Field(default_factory=list,max_length=5)
    mode: Literal["share","exclusive","eligibility"]="share"
    initial_units: StrictInt=Field(default=1,ge=1,le=urs.MAX_UNITS)
    resource_attribute: StrictStr|None=None
    initial_amount: StrictInt=Field(default=0,ge=0,le=urs.MAX_UNITS)
    reserve: StrictInt=Field(default=0,ge=0,le=urs.MAX_UNITS)
    resource_action: Literal["trade","internal_reform","other"]="trade"

    @model_validator(mode="after")
    def explicit_mandate(self):
        if bool(self.rights)!=bool(self.representative_office) or bool(self.rights)!=bool(self.formation_kind):
            raise ValueError("formation entitlements require explicit kind, rights and representative office")
        if not self.rights and (self.resource_attribute or self.initial_amount or self.reserve):
            raise ValueError("formation resource mandate requires explicit rights")
        return self


class OrganizationDesign(DomainModel):
    faction_id: StrictStr
    kind: OrganizationKind="organization"
    parent_id: StrictStr|None=None
    offices: dict[StrictStr,OfficeDesign]=Field(default_factory=dict,max_length=16)
    members: dict[StrictStr,StrictStr]=Field(default_factory=dict,max_length=100)
    governance: GovernancePolicy|None=None
    opportunities: dict[StrictStr,OpportunityPolicy]=Field(default_factory=dict,max_length=8)
    merit: MeritPolicy|None=None
    formation: FormationDesign|None=None


class ResearchDesign(DomainModel):
    region_id: StrictStr
    carrying_capacity: StrictInt=Field(ge=1,le=10**9)
    household_need_bp: StrictInt=Field(ge=1,le=10000)
    cohorts: list[uwe.Cohort]=Field(min_length=1,max_length=8)
    knowledge: uwe.Knowledge|None=None
    projects: list[uwe.ResearchProject]=Field(default_factory=list,max_length=4)


class MarketDesign(DomainModel):
    id: StrictStr
    name: StrictStr=Field(min_length=1,max_length=160)
    resource: StrictStr
    cash_attribute: StrictStr|None=None
    period_minutes: StrictInt=Field(default=1440,ge=15,le=5256000)
    initial_cash: StrictInt=Field(ge=0,le=10**9)
    cash_capacity: StrictInt=Field(ge=0,le=10**9)
    initial_stock: StrictInt=Field(ge=0,le=10**9)
    stock_capacity: StrictInt=Field(ge=1,le=10**9)
    demand: StrictInt=Field(ge=0,le=10**9)
    base_price: StrictInt=Field(ge=1,le=10**7)
    min_price: StrictInt=Field(ge=1,le=10**7)
    max_price: StrictInt=Field(ge=1,le=10**7)
    traders: list[ame.Trader]=Field(default_factory=list,max_length=16)
    formation_traders: list[ame.Trader]=Field(default_factory=list,max_length=4)
    background: ame.Background|None=None
    research: ResearchDesign|None=None
    credit: uwe.CreditPolicy|None=None
    cash_flows: list[ame.CashFlow]=Field(default_factory=list,max_length=16)


class RightsDesign(DomainModel):
    id: StrictStr
    name: StrictStr=Field(min_length=1,max_length=160)
    target: EntityRef
    mode: Literal["share","exclusive","eligibility"]
    rights: list[urs.Right]=Field(min_length=1,max_length=5)
    holders: list[urs.Holding]=Field(min_length=1,max_length=100)
    transfer_rule: Literal["none","consent","approved"]="none"
    cash_attribute: StrictStr|None=None
    representatives: dict[StrictStr,StrictStr]=Field(default_factory=dict,max_length=32)
    terms: dict[StrictStr,urs.Term]=Field(default_factory=dict,max_length=16)
    governs_offices: list[StrictStr]=Field(default_factory=list,max_length=16)
    board_offices: list[StrictStr]=Field(default_factory=list,max_length=16)
    managed_offices: list[StrictStr]=Field(default_factory=list,max_length=16)
    investment_policy: urs.InvestmentPolicy|None=None


class WorldDesign(DomainModel):
    version: Literal[1]=1
    attributes: dict[StrictStr,AttributeSpec]=Field(default_factory=dict,max_length=64)
    actions: dict[StrictStr,OrdinaryDesign]=Field(default_factory=dict,max_length=64)
    organizations: list[OrganizationDesign]=Field(default_factory=list,max_length=24)
    markets: list[MarketDesign]=Field(default_factory=list,max_length=16)
    rights: list[RightsDesign]=Field(default_factory=list,max_length=16)
    initial_accounts: list[ReviewedInitialAccount]=Field(default_factory=list,max_length=256)
    template_selections: list[TemplateSelection]=Field(default_factory=list,max_length=MAX_SELECTIONS)



class CompactNativeValidationError(ValueError):
    """Existing native validation plus the compact document section that supplied it."""

    def __init__(self, location, error):
        super().__init__("compact design did not compile to a native contract")
        self.location=location
        self.validation=error



@contextmanager
def compact_section(*location):
    """Carry schema location across typed construction without exposing input."""
    try:
        yield
    except CompactNativeValidationError:
        raise
    except (ValueError, TypeError) as failure:
        raise CompactNativeValidationError(("design", *location),failure) from None


def _dump(value):
    return value.model_dump(mode="json",exclude_none=True,exclude_unset=True)


def _entity(kind,config,key,name,spec):
    return EntityDefinition(ref=EntityRef(kind=kind,id=key),name=name,
        provenance=EntityProvenance(source_kind="creative_addition",note="本地语义编译候选，待玩家审核"),
        components={config:ComponentInstance(type_id=config,data=_dump(spec))}).model_dump(mode="json")


def compile_design(design):
    """Compile an explicitly authored compact design, with native validators.

    No default organization, monetary account, invented relationship,
    unsupported parameter repair or implied consent. A bad design raises.
    """
    if not isinstance(design,WorldDesign):
        design=WorldDesign.model_validate(design)
    if design.template_selections:
        raw=design.model_dump(mode="json",exclude_unset=True,exclude={"template_selections"})
        with compact_section("template_selections"):
            expanded=apply_templates(raw,design.template_selections)
        # Expanded design validation retains its own field locations.
        with compact_section():
            design=WorldDesign.model_validate(expanded)
    from app.services.oae_organization import CONFIG as OAE
    from app.services.oae2_lifecycle import CONFIG as LIFE
    mechanics={}
    entities=[]
    if design.attributes or design.actions:
        mechanics={"version":1,"attributes":{k:_dump(v) for k,v in design.attributes.items()},"actions":{}}
        for key,a in design.actions.items():
            with compact_section("actions",key):
                attrs=set(a.requirements)|set(a.costs)|set(a.gains)|set(a.max_before)
                if any(k not in design.attributes or design.attributes[k].kind!="integer" for k in attrs):
                    raise ValueError("ordinary design references noninteger or unknown attribute")
                conditions=[Condition(role="actor",attribute=k,op="gte",value=v) for k,v in a.requirements.items()]
                conditions.extend(Condition(role="actor",attribute=k,op="lte",value=v) for k,v in a.max_before.items())
                rule=ActionRule(label=a.label,minutes=a.minutes,success_percent=100,conditions=conditions,
                    costs=[Effect(role="actor",attribute=k,op="add",value=-v) for k,v in a.costs.items()],
                    success_effects=[Effect(role="actor",attribute=k,op="add",value=v) for k,v in a.gains.items()])
                mechanics["actions"][key]=rule.model_dump(mode="json")
    orgs={}
    roots={}
    for index,o in enumerate(design.organizations):
        with compact_section("organizations",index):
            if o.faction_id in orgs:
                raise ValueError("duplicate design organization")
            offices={k:Office.model_validate(v.model_dump(mode="python")) for k,v in o.offices.items()}
            # A reviewed reporting line needs the native institution envelope.
            # An empty envelope grants no controls, approvals or membership.
            # Native validation still checks the target office and rank.
            institution=Institution() if any(v.reports_to is not None for v in offices.values()) else None
            orgs[o.faction_id]=OrganizationPolicy(kind=o.kind,parent_id=o.parent_id,offices=offices,
                assignments=o.members,governance=o.governance,opportunities=o.opportunities,merit=o.merit,
                institution=institution)
            f=o.formation
            if f is not None:
                mandate=None
                if f.rights:
                    mandate=FormationPolicy(kind=f.formation_kind,rights=f.rights,mode=f.mode,
                        initial_units=f.initial_units,representative_office=f.representative_office,
                        resource_attribute=f.resource_attribute,initial_amount=f.initial_amount,
                        reserve=f.reserve,resource_action=f.resource_action)
                roots[o.faction_id]=RootPolicy(kinds=f.kinds,autonomous=f.autonomous,
                    interval_minutes=f.interval_minutes,max_children=f.max_children,
                    transferable_attributes=f.transferable_attributes,formation_rights=mandate)
    if orgs:
        mechanics[OAE]=_dump(OrganizationPolicies(organizations=orgs))
    if roots:
        with compact_section("organizations"):
            mechanics[LIFE]=_dump(LifecyclePolicy(roots=roots))
    for index,market in enumerate(design.markets):
        data=market.model_dump(mode="python",exclude={"id","name","research"},exclude_none=True)
        if market.research:
            data["society"]=market.research.model_dump(mode="python",exclude_none=True)
        with compact_section("markets",index):
            spec=ame.Market.model_validate(data)
            entities.append(_entity(ame.KIND,ame.CONFIG,market.id,market.name,spec))
    for index,pool in enumerate(design.rights):
        data=pool.model_dump(mode="python",exclude={"id","name"},exclude_none=True)
        # Issued units are the exact sum of the supplied explicit holdings.
        data["issued_units"]=sum(h.units for h in pool.holders)
        with compact_section("rights",index):
            spec=urs.RightsPool.model_validate(data)
            entities.append(_entity(urs.KIND,urs.CONFIG,pool.id,pool.name,spec))
    if len({(e["ref"]["kind"],e["ref"]["id"]) for e in entities})!=len(entities):
        for section,items in (("markets",design.markets),("rights",design.rights)):
            seen=set()
            for index,item in enumerate(items):
                with compact_section(section,index,"id"):
                    if item.id in seen:
                        raise ValueError("duplicate design entity")
                    seen.add(item.id)
    return mechanics,entities,[r.model_dump(mode="json") for r in design.initial_accounts]


def compile_institutions(product):
    """Keep raw and compact representations disjoint, preserving raw evidence."""
    design=product.get("design")
    if design is None:
        return product
    if any(product.get(k) for k in ("mechanics","entities","initial_accounts")):
        raise ValueError("compact design cannot mix with legacy native configuration")
    mechanics,entities,accounts=compile_design(design)
    return {**product,"mechanics":mechanics,"entities":entities,"initial_accounts":accounts,"design":None}
