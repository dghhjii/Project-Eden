"""AME E01–E04: reviewed aggregate markets, spot settlement and feedback.

One market entity represents one commodity in one economic region. It owns
only its background pool, not any organization account or inventory. All
organization effects use the existing FactionState and F2 integer accounts.
No extra clock, provider, population agents, database or arbitrary code.
"""
from __future__ import annotations

from typing import Literal
from pydantic import Field, StrictInt, StrictStr, StrictBool, model_validator
from pydantic_core import PydanticCustomError
from app.domain.entities import DomainModel, EntityState, EntityRef, ComponentInstance
from app.schemas import WorldEventRecord
from app.services.oae_operations import clock, digest, append_receipt, pause_key
from app.services.ure_allocation import AllocationClaim, AllocationRequest, resolve_allocation, FORMULA_VERSION
from app.services.ure_math import Quantity
from app.services.rule_engine import checked_integer_add
from app.services import uwe_evolution as uwe

KIND = "abstract_market"
CONFIG = "eden_ame_market"
STATE = "eden_ame_market_state"
MAX_AMOUNT = 10**9
MAX_MARKETS = 32
MAX_PARTIES = 16
OPENING_MINUTE = 480


class Trader(DomainModel):
    faction: StrictStr = Field(pattern=r"^[A-Za-z0-9_-]{1,54}$")
    actor: StrictStr = Field(min_length=1, max_length=64)
    side: Literal["sell", "buy"]
    quantity: StrictInt = Field(ge=1, le=100)
    stock_target: StrictInt = Field(default=0, ge=0, le=100)
    limit_price: StrictInt = Field(ge=1, le=10**7)
    # Optional autonomous candidate: seller's reviewed unit cost or buyer's
    # reviewed unit use value. No merit for mere offers or ordinary transfers.
    unit_value: StrictInt | None = Field(default=None, ge=0, le=10**7)
    alternates: list[StrictStr] = Field(default_factory=list, max_length=3)
    report_to: list[StrictStr] = Field(default_factory=list, max_length=4)
    location_id: StrictStr | None = Field(default=None, min_length=1, max_length=64)

    @model_validator(mode="after")
    def candidate_rules(self):
        if (len(set([self.actor,*self.alternates]))!=1+len(self.alternates)
                or len(set(self.report_to))!=len(self.report_to)
                or self.unit_value is None and (self.alternates or self.report_to or self.location_id)):
            raise ValueError("invalid autonomous market representatives")
        return self


class CashFlow(DomainModel):
    faction: StrictStr = Field(pattern=r"^[A-Za-z0-9_-]{1,54}$")
    actor: StrictStr = Field(min_length=1, max_length=64)
    direction: Literal["faction_to_market", "market_to_faction"]
    amount: StrictInt = Field(default=0, ge=0, le=MAX_AMOUNT)
    units: StrictInt = Field(default=1, ge=1, le=MAX_AMOUNT)
    rate_bp: StrictInt = Field(default=0, ge=0, le=10000)
    employment_scaled: StrictBool = False
    entitlement_pool: StrictStr|None=Field(default=None,min_length=1,max_length=64)
    entitlement_right: Literal["ownership","revenue","use"]="revenue"
    relief_cohort: StrictStr|None=Field(default=None,min_length=1,max_length=32)

    @model_validator(mode="after")
    def fixed_or_rate(self):
        if (self.amount > 0) == (self.rate_bp > 0) or self.amount*self.units > MAX_AMOUNT or (self.rate_bp and self.units != 1) or self.entitlement_pool and (self.direction!="market_to_faction" or not self.amount) or self.relief_cohort and self.direction!="market_to_faction":
            raise ValueError("cash flow requires bounded fixed or balance-proportion rule")
        return self


class Tax(DomainModel):
    faction: StrictStr = Field(pattern=r"^[A-Za-z0-9_-]{1,54}$")
    actor: StrictStr = Field(min_length=1, max_length=64)
    amount: StrictInt = Field(default=0, ge=0, le=MAX_AMOUNT)
    rate_bp: StrictInt = Field(default=0, ge=0, le=10000)
    relief_cohorts: list[StrictStr]=Field(default_factory=list,max_length=8)
    relief_bp: StrictInt=Field(default=0,ge=0,le=10000)

    @model_validator(mode="after")
    def fixed_or_rate(self):
        if ((self.amount > 0) == (self.rate_bp > 0) or bool(self.relief_cohorts)!=bool(self.relief_bp)
                or len(set(self.relief_cohorts))!=len(self.relief_cohorts)):
            raise ValueError("in-kind allocation requires fixed or harvest-proportion rule")
        return self


class Background(DomainModel):
    # Reviewed aggregate endowment/conversion, not simulated individual farms.
    # Seeds come from the previous real reserve; no automatic seed replenishment.
    production: StrictInt = Field(ge=0, le=MAX_AMOUNT)
    seed_need: StrictInt = Field(default=0, ge=0, le=MAX_AMOUNT)
    self_use: StrictInt = Field(default=0, ge=0, le=MAX_AMOUNT)
    reserve_target: StrictInt = Field(default=0, ge=0, le=MAX_AMOUNT)
    initial_reserve: StrictInt = Field(default=0, ge=0, le=MAX_AMOUNT)
    tax: Tax | None = None

    @model_validator(mode="after")
    def seed_reserve(self):
        if self.reserve_target < self.seed_need or self.initial_reserve > self.reserve_target:
            raise ValueError("reserve must hold reviewed seed requirement")
        return self


class SupplyShock(DomainModel):
    start: StrictInt = Field(ge=1)
    end: StrictInt = Field(ge=1)
    production_bp: StrictInt = Field(ge=0, le=20000)

    @model_validator(mode="after")
    def interval(self):
        if self.end<self.start:
            raise ValueError("invalid supply shock interval")
        return self


class MacroPolicy(DomainModel):
    initial_capacity_bp: StrictInt = Field(default=10000, ge=0, le=20000)
    min_capacity_bp: StrictInt = Field(default=2000, ge=0, le=20000)
    max_capacity_bp: StrictInt = Field(default=20000, ge=0, le=20000)
    step_bp: StrictInt = Field(default=2000, ge=1, le=10000)
    investment_delay: StrictInt = Field(default=2, ge=1, le=12)
    demand_floor_bp: StrictInt = Field(default=3000, ge=0, le=10000)
    employment_step_bp: StrictInt = Field(default=2000, ge=1, le=10000)
    # A prior real shortage in a configured upstream market limits current
    # productivity. This is a lagged aggregate input index, not a second stock.
    dependencies: list[StrictStr] = Field(default_factory=list, max_length=4)
    shocks: list[SupplyShock] = Field(default_factory=list, max_length=12)

    @model_validator(mode="after")
    def bounds(self):
        if (not self.min_capacity_bp<=self.initial_capacity_bp<=self.max_capacity_bp
                or len(set(self.dependencies))!=len(self.dependencies)):
            raise ValueError("invalid macro capacity or dependencies")
        ordered=sorted(self.shocks,key=lambda s:s.start)
        if any(a.end>=b.start for a,b in zip(ordered,ordered[1:])):
            raise ValueError("overlapping supply shocks")
        return self


class ImportRoute(DomainModel):
    source: StrictStr = Field(min_length=1, max_length=64)
    quantity: StrictInt = Field(ge=1, le=MAX_AMOUNT)
    target_stock: StrictInt = Field(ge=1, le=MAX_AMOUNT)
    source_reserve: StrictInt = Field(default=0, ge=0, le=MAX_AMOUNT)
    max_price: StrictInt = Field(ge=1, le=10**7)


class AdaptiveRule(DomainModel):
    """Reviewed conditional policy; no executable code or free resource grants."""
    metric: Literal["unmet","price","employment_bp","phase"]
    comparison: Literal["ge","le"]="ge"
    threshold: StrictInt=Field(ge=0,le=MAX_AMOUNT)
    production_bp: StrictInt=Field(default=10000,ge=0,le=20000)
    fiscal_bp: StrictInt=Field(default=10000,ge=0,le=10000)

    @model_validator(mode="after")
    def bounded(self):
        if (self.metric=="employment_bp" and self.threshold>10000
                or self.metric=="phase" and self.threshold>max(PHASES.values())
                or self.production_bp==self.fiscal_bp==10000):
            raise ValueError("invalid adaptive policy")
        return self


class Market(DomainModel):
    market_type: Literal["internal", "external"] = "internal"
    resource: StrictStr = Field(min_length=1, max_length=64)
    cash_attribute: StrictStr | None = Field(default=None, min_length=1, max_length=64)
    period_minutes: StrictInt = Field(default=1440, ge=15, le=5256000)
    catchup_limit: StrictInt=Field(default=1,ge=1,le=4)
    adaptive: AdaptiveRule|None=None
    initial_cash: StrictInt = Field(default=0, ge=0, le=MAX_AMOUNT)
    cash_capacity: StrictInt = Field(default=MAX_AMOUNT, ge=0, le=MAX_AMOUNT)
    initial_stock: StrictInt = Field(default=0, ge=0, le=MAX_AMOUNT)
    stock_capacity: StrictInt = Field(default=MAX_AMOUNT, ge=1, le=MAX_AMOUNT)
    demand: StrictInt = Field(default=0, ge=0, le=MAX_AMOUNT)
    base_price: StrictInt = Field(ge=1, le=10**7)
    min_price: StrictInt = Field(default=1, ge=1, le=10**7)
    max_price: StrictInt = Field(default=10**7, ge=1, le=10**7)
    external_cash: StrictInt = Field(default=0, ge=0, le=MAX_AMOUNT)
    external_stock: StrictInt = Field(default=0, ge=0, le=MAX_AMOUNT)
    traders: list[Trader] = Field(default_factory=list, max_length=MAX_PARTIES)
    # Root templates bind only reviewed rights-bearing D01 formations.
    # Actor/alternates remain named, finite and independently authorized.
    formation_traders: list[Trader] = Field(default_factory=list, max_length=4)
    cash_flows: list[CashFlow] = Field(default_factory=list, max_length=MAX_PARTIES)
    background: Background | None = None
    macro: MacroPolicy | None = None
    imports: list[ImportRoute] = Field(default_factory=list, max_length=8)
    society: uwe.Society | None = None
    credit: uwe.CreditPolicy | None = None
    obligation: uwe.ObligationPolicy | None = None
    obligations: dict[StrictStr,uwe.ObligationPolicy]=Field(default_factory=dict,max_length=4)

    @model_validator(mode="after")
    def limits(self):
        # Fixed codes expose violated native contracts without reflecting
        # any identifiers, source text or candidate values into WCS retries.
        checks=(
            (not self.min_price <= self.base_price <= self.max_price, "market_price_order"),
            (self.initial_cash > self.cash_capacity or self.initial_stock > self.stock_capacity,
             "market_opening_capacity"),
            (self.market_type=="internal" and (self.external_cash or self.external_stock),
             "market_internal_inflow"),
            ((self.traders or self.formation_traders or self.cash_flows or self.credit
              or self.obligation and self.obligation.unit=="cash"
              or any(o.unit=="cash" for o in self.obligations.values())
              or self.society and (self.society.development or self.society.knowledge and self.society.knowledge.faction
                                   or any(p.faction for p in self.society.projects))) and self.cash_attribute is None,
             "market_requires_cash_account"),
            (self.adaptive and (self.background is None
                                or self.adaptive.fiscal_bp!=10000 and self.background.tax is None),
             "market_adaptive_background"),
            (self.society is not None and (self.background is None or self.background.self_use!=0
                                         or self.society.discretionary_need_bp is not None and self.demand!=0),
             "market_society_background"),
            (len({t.faction for t in self.traders})!=len(self.traders)
             or len({t.faction for t in self.formation_traders})!=len(self.formation_traders),
             "market_duplicate_trader"),
            (any(t.unit_value is None for t in self.formation_traders),
             "market_formation_trader_value"),
            (len({f.faction for f in self.cash_flows})!=len(self.cash_flows), "market_duplicate_flow"),
            (len({x.source for x in self.imports})!=len(self.imports)
             or any(x.target_stock>self.stock_capacity for x in self.imports), "market_import_bounds"),
            (self.macro is None and any(x.employment_scaled for x in self.cash_flows),
             "market_flow_requires_macro"),
            (any(not key or len(key)>32 or o.net_credit for key,o in self.obligations.items())
             or self.obligation and self.obligation.net_credit and (not self.credit
                or self.obligation.unit!="cash" or self.obligation.direction!="market_to_faction"
                or self.credit.faction!=self.obligation.faction or self.credit.actor!=self.obligation.actor),
             "market_obligation_binding"),
        )
        for invalid,code in checks:
            if invalid:
                raise PydanticCustomError(code,"invalid reviewed market boundaries")
        return self


class Change(DomainModel):
    goods: StrictInt = Field(default=0, ge=-100, le=100)
    cash: StrictInt = Field(default=0, ge=-2*MAX_AMOUNT, le=2*MAX_AMOUNT)


class Transfer(DomainModel):
    quantity: StrictInt = Field(ge=1, le=MAX_AMOUNT)
    price: StrictInt = Field(ge=1, le=10**7)


class Trade(DomainModel):
    actor: StrictStr
    side: Literal["sell","buy"]
    quantity: StrictInt = Field(ge=1,le=100)
    net: StrictInt = Field(default=0,ge=-MAX_AMOUNT,le=MAX_AMOUNT)
    points: StrictInt = Field(default=0,ge=-100,le=100)
    audience: list[StrictStr] = Field(min_length=1,max_length=5)


class MeritTotal(DomainModel):
    faction: StrictStr
    actor: StrictStr
    points: StrictInt = Field(ge=-10**15,le=10**15)
    known: dict[StrictStr,StrictInt] = Field(default_factory=dict,max_length=5)


class MacroCursor(DomainModel):
    capacity_bp: StrictInt = Field(ge=0,le=20000)
    employment_bp: StrictInt = Field(ge=0,le=10000)
    pending_target_bp: StrictInt | None = Field(default=None,ge=0,le=20000)
    pending_period: StrictInt | None = Field(default=None,ge=1)
    phase: Literal["balanced","shortage","overproduction","recession","recovery"] = "balanced"

    @model_validator(mode="after")
    def pending(self):
        if (self.pending_target_bp is None)!=(self.pending_period is None):
            raise ValueError("incomplete capacity commitment")
        return self


class MacroPeriod(DomainModel):
    capacity_bp: StrictInt = Field(ge=0,le=20000)
    employment_bp: StrictInt = Field(ge=0,le=10000)
    demand: StrictInt = Field(ge=0,le=MAX_AMOUNT)
    shock_bp: StrictInt = Field(ge=0,le=20000)
    input_bp: StrictInt = Field(ge=0,le=10000)
    payroll_due: StrictInt = Field(default=0,ge=0,le=MAX_PARTIES*MAX_AMOUNT)
    payroll_paid: StrictInt = Field(default=0,ge=0,le=MAX_PARTIES*MAX_AMOUNT)


class EntitlementBasis(DomainModel):
    units: StrictInt=Field(ge=0,le=MAX_AMOUNT)
    issued: StrictInt=Field(ge=1,le=MAX_AMOUNT)

    @model_validator(mode="after")
    def bounds(self):
        if self.units>self.issued:
            raise ValueError("invalid entitlement fraction")
        return self


class SocialReport(DomainModel):
    cohort: StrictStr
    faction: StrictStr
    response: StrictStr
    source: StrictStr
    recipient: StrictStr
    source_event: StrictStr=Field(min_length=1,max_length=96)
    origin_minute: StrictInt=Field(ge=0)
    pressure_bp: StrictInt=Field(ge=0,le=10000)
    location: StrictStr=Field(min_length=1,max_length=64)


class AdaptiveReceipt(DomainModel):
    basis: StrictInt=Field(ge=0,le=MAX_AMOUNT)
    active: StrictBool
    production_bp: StrictInt=Field(ge=0,le=20000)
    fiscal_bp: StrictInt=Field(ge=0,le=10000)


class Period(DomainModel):
    period: StrictInt = Field(ge=1)
    catchup_from: StrictInt|None=Field(default=None,ge=1)
    adaptive: AdaptiveReceipt|None=None
    evolution_before: dict[StrictStr,StrictInt]=Field(default_factory=dict,max_length=16)
    turn: StrictInt = Field(ge=1)
    opening_cash: StrictInt = Field(ge=0, le=MAX_AMOUNT)
    opening_stock: StrictInt = Field(ge=0, le=MAX_AMOUNT)
    opening_reserve: StrictInt = Field(ge=0, le=MAX_AMOUNT)
    external_cash: StrictInt = Field(default=0, ge=0, le=MAX_AMOUNT)
    external_stock: StrictInt = Field(default=0, ge=0, le=MAX_AMOUNT)
    seed_used: StrictInt = Field(default=0, ge=0, le=MAX_AMOUNT)
    harvest: StrictInt = Field(default=0, ge=0, le=MAX_AMOUNT)
    household_used: StrictInt = Field(default=0, ge=0, le=MAX_AMOUNT)
    household_shortfall: StrictInt = Field(default=0, ge=0, le=MAX_AMOUNT)
    tax_due: StrictInt = Field(default=0, ge=0, le=MAX_AMOUNT)
    tax_paid: StrictInt = Field(default=0, ge=0, le=100)
    surplus: StrictInt = Field(default=0, ge=0, le=MAX_AMOUNT)
    overflow: StrictInt = Field(default=0, ge=0, le=2*MAX_AMOUNT)
    cash_due: StrictInt = Field(default=0, ge=0, le=MAX_PARTIES*MAX_AMOUNT)
    cash_paid: StrictInt = Field(default=0, ge=0, le=MAX_PARTIES*MAX_AMOUNT)
    quote_demand: StrictInt = Field(default=0, ge=0, le=MAX_AMOUNT+MAX_PARTIES*100)
    quote_supply: StrictInt = Field(default=0, ge=0, le=MAX_AMOUNT+MAX_PARTIES*100)
    offered: StrictInt = Field(default=0, ge=0, le=MAX_PARTIES*100)
    bought: StrictInt = Field(default=0, ge=0, le=MAX_PARTIES*100)
    sold: StrictInt = Field(default=0, ge=0, le=MAX_PARTIES*100)
    consumed: StrictInt = Field(default=0, ge=0, le=MAX_AMOUNT)
    unmet: StrictInt = Field(default=0, ge=0, le=MAX_AMOUNT)
    changes: dict[str, Change] = Field(default_factory=dict, max_length=2*MAX_PARTIES+1)
    macro: MacroPeriod | None = None
    imports: dict[str, Transfer] = Field(default_factory=dict,max_length=8)
    exports: dict[str, Transfer] = Field(default_factory=dict,max_length=MAX_MARKETS)
    trades: dict[str, Trade] = Field(default_factory=dict,max_length=MAX_PARTIES)
    prior_metrics: dict[str, StrictInt] | None = Field(default=None,max_length=4)
    evolution: uwe.EvolutionReceipt | None = None
    credit: uwe.CreditReceipt | None = None
    obligation: uwe.ObligationReceipt | None = None
    obligations: dict[StrictStr,uwe.ObligationReceipt]=Field(default_factory=dict,max_length=4)
    entitlements: dict[StrictStr,EntitlementBasis]=Field(default_factory=dict,max_length=MAX_PARTIES)
    social_reports: list[SocialReport]=Field(default_factory=list,max_length=8)


class Pool(DomainModel):
    fingerprint: StrictStr = Field(pattern=r"^[0-9a-f]{64}$")
    cash: StrictInt = Field(ge=0, le=MAX_AMOUNT)
    stock: StrictInt = Field(ge=0, le=MAX_AMOUNT)
    reserve: StrictInt = Field(ge=0, le=MAX_AMOUNT)
    price: StrictInt = Field(ge=1, le=10**7)
    external_cash_total: StrictInt = Field(default=0, ge=0, le=10**18)
    external_stock_total: StrictInt = Field(default=0, ge=0, le=10**18)
    last: Period | None = None
    macro: MacroCursor | None = None
    merit: dict[str, MeritTotal] = Field(default_factory=dict,max_length=4*MAX_PARTIES)
    society: uwe.SocietyState | None = None
    credit: uwe.CreditState | None = None
    obligation: uwe.ObligationState | None = None
    obligations: dict[StrictStr,uwe.ObligationState]=Field(default_factory=dict,max_length=4)


def _account(world, spec):
    from app.services.world_profile import resolve_world_profile
    from app.services.npl_resource_capabilities import _protected
    if spec.cash_attribute is None:
        return None
    package = resolve_world_profile(world.world_bible).rule_package
    account = package.attributes.get(spec.cash_attribute) if package else None
    if (account is None or account.kind != "integer" or account.minimum != 0
            or account.maximum is None or spec.cash_attribute in _protected(package)):
        raise ValueError("market needs an existing unprotected integer faction account")
    return account


def configurations(world,state=None):
    entities = [e for e in world.world_bible.entities if e.ref.kind == KIND or CONFIG in e.components or STATE in e.components]
    if not entities:
        return {}
    if len(entities) > MAX_MARKETS:
        raise ValueError("market capacity")
    from app.services.oae_organization import policies
    orgs = policies(world)
    factions = {f.id:f for f in world.world_bible.factions}
    people = {c.id:c for c in world.world_bible.characters}
    result = {}
    regions = set()
    cohort_count=0
    named_ids=set()
    life_entries=None
    future_actors={}
    for e in entities:
        if (e.ref.kind != KIND or set(e.components) != {CONFIG} or e.attribute_schema
                or e.components[CONFIG].schema_version != 1 or e.ref.id in result
                or e.provenance.source_kind != "creative_addition" or not e.provenance.note.strip()
                or len(e.ref.id) > 64):
            raise ValueError("market must be a reviewed native extension")
        spec = Market.model_validate(e.components[CONFIG].data)
        account = _account(world, spec)
        tax = spec.background.tax if spec.background else None
        if tax and tax.relief_cohorts and (not spec.society or not spec.society.ration
                or not set(tax.relief_cohorts)<={g.id for g in spec.society.cohorts if g.holder_faction}):
            raise ValueError("fiscal relief requires reviewed fractional resource holders")
        if any(f.relief_cohort for f in spec.cash_flows) and spec.society is None:
            raise ValueError("collective relief requires reviewed society")
        if spec.society:
            for m in spec.society.social_mandates:
                if m.faction not in orgs or any(a not in people or m.faction not in people[a].faction_ids
                        or people[a].simulation_tier=="background" or m.goal_id and not any(g.id==m.goal_id for g in people[a].goals)
                        for a in m.observers):
                    raise ValueError("unbound collective representative or strategic goal")
            for f in spec.cash_flows:
                if f.relief_cohort and (not any(g.id==f.relief_cohort and g.income_faction==f.faction for g in spec.society.cohorts)
                        or not any(m.cohort==f.relief_cohort and m.faction==f.faction and m.response=="relief" and f.actor in m.observers for m in spec.society.social_mandates)):
                    raise ValueError("relief needs reviewed group income and observed mandate")
            for p in spec.society.projects:
                if p.strategic_goal and (p.actor not in people or not any(g.id==p.strategic_goal for g in people[p.actor].goals)):
                    raise ValueError("research strategic goal is not authored for representative")
                if p.social_cohort and not any(m.cohort==p.social_cohort and m.faction==p.faction and m.response=="research" and p.actor in m.observers for m in spec.society.social_mandates):
                    raise ValueError("research initiative requires reviewed social mandate")
            income_factions={f.faction for f in spec.cash_flows if f.direction=="market_to_faction"}
            if any(g.income_faction and g.income_faction not in income_factions for g in spec.society.cohorts):
                raise ValueError("cohort income requires actual reviewed market payment")
            region=spec.society.region_id
            if region in regions or not any(l.id==region for l in world.world_bible.locations):
                raise ValueError("society requires one reviewed population market per region")
            regions.add(region)
            cohort_count+=len(spec.society.cohorts)
            if len(regions)>8 or cohort_count>64:
                raise ValueError("reviewed society capacity")
            if spec.society.named_members:
                if life_entries is None:
                    from app.services.npl3_life import policies as life_policies
                    from app.services.npl3_spawn import templates as spawn_templates
                    life_entries=life_policies(world)
                    future_actors={c.id:t for _,t,_ in spawn_templates(world).values() for c in t.characters}
                for member in spec.society.named_members:
                    template=future_actors.get(member.actor)
                    if (member.actor in named_ids or member.actor not in life_entries
                            or member.origin=="native" and member.actor not in people
                            or member.origin=="birth" and (template is None or not template.gestation_minutes or not template.parents)
                            or member.origin=="reserved" and (template is None or template.gestation_minutes or template.parents)):
                        raise ValueError("invalid reviewed named population origin")
                    named_ids.add(member.actor)
                if len(named_ids)>32:
                    raise ValueError("named population capacity")
        development=spec.society.development if spec.society else None
        sponsor=spec.society.knowledge if spec.society and spec.society.knowledge and spec.society.knowledge.faction else None
        project_sponsors=[p for p in spec.society.projects if p.faction] if spec.society else []
        bindings = [*spec.traders, *spec.formation_traders, *spec.cash_flows, *([tax] if tax else []), *([spec.credit] if spec.credit else []), *([development] if development else []),*([spec.obligation] if spec.obligation else []),*([sponsor] if sponsor else []),*project_sponsors,*spec.obligations.values()]
        for b in bindings:
            if b.faction not in factions or b.faction not in orgs or b.actor not in people:
                raise ValueError("unknown reviewed market participant")
            person = people[b.actor]
            if (person.name == world.protagonist_name or person.simulation_tier == "background"
                    or b.faction not in person.faction_ids):
                raise ValueError("market standing representative must be a named non-player member")
            if isinstance(b,Trader):
                if (any(a not in people or people[a].name==world.protagonist_name
                            or people[a].simulation_tier=="background" or b.faction not in people[a].faction_ids
                            for a in b.alternates)
                        or any(a not in people or b.faction not in people[a].faction_ids for a in b.report_to)
                        or b.location_id is not None and not any(l.id==b.location_id for l in world.world_bible.locations)):
                    raise ValueError("unbound autonomous market candidates or reports")
            if (not isinstance(b, (CashFlow, uwe.CreditPolicy, uwe.Development, uwe.ObligationPolicy, uwe.Knowledge))
                    or isinstance(b,uwe.ObligationPolicy) and b.unit=="goods") and spec.resource not in factions[b.faction].resources:
                raise ValueError("market resource not in canonical faction inventory")
        # The account schema participates in the binding, just as in NPL3 orders.
        fp = digest([e.model_dump(mode="json"), account.model_dump(mode="json") if account else None])
        if spec.formation_traders:
            from app.services import oae2_lifecycle as life
            roots=life.configured(world)
            for t in spec.formation_traders:
                policy=roots.get(t.faction)
                mandate=policy.formation_rights if policy else None
                if mandate is None or mandate.kind not in {"organization","department"}:
                    raise ValueError("market formation template requires reviewed formal rights mandate")
            if len(spec.traders)+sum(roots[t.faction].max_children for t in spec.formation_traders)>MAX_PARTIES:
                raise ValueError("reviewed formation market participant capacity")
            if state is not None:
                groups,_,closed=life._replay(world,state)
                templates={t.faction:t for t in spec.formation_traders}
                dynamic=[]
                for fid,g in sorted(groups.items()):
                    t=templates.get(g["root"])
                    if t is None or g["kind"]!=roots[g["root"]].formation_rights.kind:
                        continue
                    if fid in closed:
                        raise ValueError("retired market formation still has reviewed rights")
                    dynamic.append(t.model_copy(update={"faction":fid}))
                spec=spec.model_copy(update={"traders":[*spec.traders,*dynamic]})
                if len(spec.traders)>MAX_PARTIES:
                    raise ValueError("runtime market formation participant capacity")
        if (spec.credit or development or spec.obligation or sponsor or project_sponsors or spec.obligations) and len({x.faction for x in [*spec.traders,*spec.cash_flows,*([tax] if tax else []),*([spec.credit] if spec.credit else []),*([development] if development else []),*([spec.obligation] if spec.obligation else []),*([sponsor] if sponsor else []),*project_sponsors,*spec.obligations.values()]})>2*MAX_PARTIES+1:
            raise ValueError("credit exceeds market receipt capacity")
        result[e.ref.id] = (e, spec, account, fp)
    locations={l.id:l for l in world.world_bible.locations}
    reviewed_rights={e.ref.id:e for e in world.world_bible.entities if e.ref.kind=="rights_pool"}
    pledged_pools=set()
    knowledge_rights={}
    for key,(_,spec,_,_) in result.items():
        for flow in spec.cash_flows:
            if flow.entitlement_pool:
                from app.services.urs_rights import CONFIG as RIGHTS_CONFIG,RightsPool
                definition=reviewed_rights.get(flow.entitlement_pool)
                if definition is None or RIGHTS_CONFIG not in definition.components:
                    raise ValueError("unbound payment entitlement")
                rights=RightsPool.model_validate(definition.components[RIGHTS_CONFIG].data)
                if rights.mode=="eligibility" or flow.entitlement_right not in rights.rights:
                    raise ValueError("payment requires actual fractional entitlement")
        if spec.credit:
            pledge=spec.credit.property_pledge
            if pledge:
                from app.services.urs_rights import CONFIG as RIGHTS_CONFIG,RightsPool
                definition=reviewed_rights.get(pledge.pool)
                if definition is None or pledge.pool in pledged_pools or RIGHTS_CONFIG not in definition.components:
                    raise ValueError("unbound or multiply pledged property pool")
                rights=RightsPool.model_validate(definition.components[RIGHTS_CONFIG].data)
                term=rights.terms.get(pledge.enforcement_term)
                if (not term or term.operation!="grant" or term.source is None or term.recipient is None or term.source.storage_key!="faction:"+spec.credit.faction
                        or not {"ownership","revenue","use"}&set(rights.rights) or rights.mode=="eligibility"
                        or rights.transfer_rule=="none" or term.units>rights.issued_units):
                    raise ValueError("property security needs actual reviewed transferable rights and disposition term")
                pledged_pools.add(pledge.pool)
            for disclosed in spec.credit.disclosed_sources:
                other=result.get(disclosed)
                if (other is None or disclosed==key or other[1].credit is None
                        or other[1].credit.faction!=spec.credit.faction
                        or other[1].credit.actor!=spec.credit.actor):
                    raise ValueError("unbound credit disclosure")
        if spec.society:
            for mandate in spec.society.social_mandates:
                if mandate.response!="institution":
                    continue
                from app.services.urs_rights import CONFIG as RIGHTS_CONFIG,RightsPool
                definition=reviewed_rights.get(mandate.rights_pool)
                if definition is None or RIGHTS_CONFIG not in definition.components:
                    raise ValueError("unbound institution response")
                rights=RightsPool.model_validate(definition.components[RIGHTS_CONFIG].data)
                if mandate.rights_term not in rights.terms:
                    raise ValueError("unreviewed institution alternative")
            ration=spec.society.ration
            if ration:
                from app.services.urs_rights import CONFIG as RIGHTS_CONFIG, RightsPool
                definition=reviewed_rights.get(ration.rights_pool)
                if definition is None or RIGHTS_CONFIG not in definition.components:
                    raise ValueError("unbound society ration entitlement")
                rights=RightsPool.model_validate(definition.components[RIGHTS_CONFIG].data)
                if (ration.right not in rights.rights or rights.mode=="eligibility"
                        or any(g.holder_faction is not None and g.holder_faction not in factions
                               for g in spec.society.cohorts)):
                    raise ValueError("invalid fractional ration entitlement")
            for k in [*([spec.society.knowledge] if spec.society.knowledge else []),*spec.society.projects]:
                if k.use_rights_pool:
                    from app.services.urs_rights import CONFIG as RIGHTS_CONFIG,RightsPool
                    definition=reviewed_rights.get(k.use_rights_pool)
                    if k.key is None or definition is None or RIGHTS_CONFIG not in definition.components:
                        raise ValueError("unbound reviewed knowledge usage rights")
                    rights=RightsPool.model_validate(definition.components[RIGHTS_CONFIG].data)
                    if ("use" not in rights.rights or k.use_rights_pool in knowledge_rights and knowledge_rights[k.use_rights_pool]!=k.key):
                        raise ValueError("knowledge identity requires its own reviewed use rights")
                    knowledge_rights[k.use_rights_pool]=k.key
                if not k.source_market:
                    continue
                source=result.get(k.source_market)
                source_society=source[1].society if source else None
                source_knowledge=uwe.knowledge_definition(source_society,k.key)
                if (not source_knowledge or k.source_market==key
                        or spec.society.region_id not in locations[source_society.region_id].connections):
                    raise ValueError("unbound knowledge transfer route")
            for route in spec.society.migrations:
                dest=result.get(route.destination)
                if (dest is None or route.destination==key or dest[1].society is None
                        or route.cohort not in {g.id for g in dest[1].society.cohorts}
                        or dest[1].society.region_id not in locations[spec.society.region_id].connections):
                    raise ValueError("unbound reviewed population migration route")
        if spec.macro and any(dep not in result or dep==key for dep in spec.macro.dependencies):
            raise ValueError("unbound upstream market")
        for route in spec.imports:
            src=result.get(route.source)
            if (src is None or route.source==key or src[1].resource!=spec.resource
                    or src[1].cash_attribute!=spec.cash_attribute or route.source_reserve>src[1].stock_capacity):
                raise ValueError("incompatible physical market import")
    # Catch-up is safe only for isolated aggregate markets: no retroactive
    # individual consent, rights transfer, named lives or inter-market effects.
    catchup={key for key,(_,s,_,_) in result.items() if s.catchup_limit>1}
    if len(catchup)>8:
        raise ValueError("aggregate catch-up capacity")
    for key,(_,s,_,_) in result.items():
        society=s.society
        knowledge=([*([society.knowledge] if society.knowledge else []),*society.projects] if society else [])
        linked={x.source for x in s.imports}|(set(s.macro.dependencies) if s.macro else set())
        if society:
            linked|={x.destination for x in society.migrations}|{x.source_market for x in knowledge if x.source_market}
        if linked&catchup or key in catchup and (linked or s.traders or s.formation_traders or s.cash_flows
                or s.credit or s.obligation or s.obligations or s.background and s.background.tax
                or society and (society.ration or society.development or society.named_members or society.social_mandates
                    or any(g.income_faction for g in society.cohorts))
                or any(k.faction or k.use_rights_pool for k in knowledge)):
            raise ValueError("catch-up requires isolated aggregate-only settlement")
    # One finite dependency graph includes local and cross-region prerequisites.
    graph={}
    for key,(_,spec,_,_) in result.items():
        if not spec.society:
            continue
        for k in [*([spec.society.knowledge] if spec.society.knowledge else []),*spec.society.projects]:
            graph[(key,k.key)]={(key,p) for p in getattr(k,"prerequisites",[])}
            if k.source_market:
                graph[(key,k.key)].add((k.source_market,k.key))
    while graph:
        ready={key for key,deps in graph.items() if not deps}
        if not ready:
            raise ValueError("cyclic knowledge prerequisites")
        graph={key:deps-ready for key,deps in graph.items() if key not in ready}
    return result


def _initial(spec, fp):
    return Pool(fingerprint=fp, cash=spec.initial_cash, stock=spec.initial_stock,
                reserve=spec.background.initial_reserve if spec.background else 0, price=spec.base_price,
                macro=MacroCursor(capacity_bp=spec.macro.initial_capacity_bp,
                    employment_bp=min(10000,spec.macro.initial_capacity_bp)) if spec.macro else None,
                society=uwe.initial(spec.society) if spec.society else None,
                credit=uwe.CreditState() if spec.credit else None,
                obligation=uwe.ObligationState() if spec.obligation else None,
                obligations={key:uwe.ObligationState() for key in spec.obligations})


def _store(state, entity, pool):
    data=pool.model_dump(mode="json")
    # Preserve exact legacy serialization when an extension is disabled.
    for key in ("society","credit","obligation"):
        if data[key] is None:
            del data[key]
    if not data["obligations"]:
        del data["obligations"]
    if data["last"] is not None:
        for key in ("obligations","entitlements","social_reports","evolution_before"):
            if not data["last"][key]:
                del data["last"][key]
        for key in ("evolution","credit","obligation","catchup_from","adaptive"):
            if data["last"][key] is None:
                del data["last"][key]
    row = EntityState(ref=entity.ref, components={STATE:ComponentInstance(type_id=STATE,data=data)})
    state.entity_states = [r for r in state.entity_states if r.ref != entity.ref] + [row]


def initialize(world, state):
    for e, spec, _, fp in configurations(world).values():
        _store(state,e,_initial(spec,fp))


def _period(spec,state):
    return max(0,(clock(state)-OPENING_MINUTE)//spec.period_minutes)


def _event_id(world, entity, period):
    return "ame-period-"+digest([world.id,entity.ref.storage_key,period])[:40]


def _pool(state,e,spec,fp):
    rows = [r for r in state.entity_states if r.ref == e.ref]
    if (len(rows)!=1 or rows[0].attributes or rows[0].location_ref is not None
            or set(rows[0].components)!={STATE} or rows[0].components[STATE].schema_version!=1):
        raise ValueError("missing or invalid market pool")
    p=Pool.model_validate(rows[0].components[STATE].data)
    if (p.fingerprint!=fp or p.cash>spec.cash_capacity or p.stock>spec.stock_capacity
            or p.reserve>(spec.background.reserve_target if spec.background else 0)
            or not spec.min_price<=p.price<=spec.max_price):
        raise ValueError("market pool exceeds reviewed bounds")
    if p.last is None:
        if p != _initial(spec,fp):
            raise ValueError("unsettled market must equal initial endowment")
        return p
    r=p.last
    if (spec.catchup_limit==1 and r.catchup_from is not None or spec.catchup_limit>1 and
            (r.catchup_from is None or not 0<=r.period-r.catchup_from<spec.catchup_limit)):
        raise ValueError("invalid aggregate catch-up receipt")
    if ((p.society is None)!=(spec.society is None) or (r.evolution is None)!=(spec.society is None)
            or (p.credit is None)!=(spec.credit is None) or (r.credit is None)!=(spec.credit is None)
            or (p.obligation is None)!=(spec.obligation is None) or (r.obligation is None)!=(spec.obligation is None)):
        raise ValueError("unbound evolution or credit cursor")
    reviewed={(m.cohort,m.faction,m.response,route.source,route.recipient)
              for m in spec.society.social_mandates for route in m.routes} if spec.society else set()
    actual=[(x.cohort,x.faction,x.response,x.source,x.recipient) for x in r.social_reports]
    if len(set(actual))!=len(actual) or not set(actual)<=reviewed:
        raise ValueError("unreviewed social relay")
    if r.evolution_before and (set(r.evolution_before)!=set(_evolution_metrics(spec,p)) or any(not 0<=v<=(12*10**8 if key=="arrears" else MAX_AMOUNT) for key,v in r.evolution_before.items())):
        raise ValueError("invalid prior evolution facts")
    if (r.adaptive is None)!=(spec.adaptive is None):
        raise ValueError("unbound adaptive policy receipt")
    if spec.adaptive:
        if (r.adaptive!=_adaptive(spec,r.adaptive.basis) or r.prior_metrics is None
                or (r.catchup_from is None or r.catchup_from==r.period) and r.adaptive.basis!=r.prior_metrics[spec.adaptive.metric]):
            raise ValueError("adaptive policy receipt mismatch")
    research=investment=0
    productivity=10000
    if spec.society:
        v=r.evolution
        productivity=uwe.productivity(spec.society,v.opening,r.macro.employment_bp if r.macro else 10000)
        available=r.opening_reserve-r.seed_used+r.harvest-r.household_used-r.tax_paid
        excess=max(0,available-spec.background.reserve_target)
        research=uwe.research_budget(spec.society,v.opening,excess,source_ready=v.source_ready)
        if spec.society.knowledge and spec.society.knowledge.faction and not v.research_cash:
            research=0
        extra=0
        for project in sorted(spec.society.projects,key=lambda p:p.key):
            budget=uwe.project_budget(spec.society,v.opening,project,excess-research-extra,source_ready=v.project_sources.get(project.key,True))
            spend=v.project_spending.get(project.key)
            if spend and spend.materials!=budget or not spend and budget and not project.faction:
                raise ValueError("invalid shared research budget")
            if spend:
                extra+=spend.materials
        investment=v.investment_materials
        if investment>uwe.investment_budget(spec.society,v.opening,excess-research-extra):
            raise ValueError("investment exceeds available surplus")
        potential=_harvest(spec.background,min(r.opening_reserve,spec.background.seed_need),r.macro,productivity,r.adaptive.production_bp if r.adaptive else 10000)
        expected,receipt=uwe.evolve(spec.society,v.opening,consumed=r.household_used,research_used=research,
            inbound=v.inbound,outbound=v.outbound,source_ready=v.source_ready,
            rights_units=v.rights_units,rights_issued=v.rights_issued,
             harvest_potential=potential,investment_cash=v.investment_cash,investment_materials=investment,turn_index=r.turn,
             named_stages=v.named_stages,research_cash=v.research_cash,income=v.income,project_spending=v.project_spending,project_sources=v.project_sources)
        if (expected!=p.society or receipt!=v or set(v.income)!={g.id for g in spec.society.cohorts if g.income_faction}
                or sum(v.income.values())>r.cash_paid):
            raise ValueError("invalid society settlement")
        research+=extra
    if spec.credit:
        v=r.credit
        expected,receipt=uwe.credit_result(spec.credit,v.opening,r.period,draw=v.draw,paid=v.paid,
            setoff=v.setoff,released=v.released,mutual_offset=v.mutual_offset,property_offset=v.property_offset)
        if expected!=p.credit or receipt!=v:
            raise ValueError("invalid credit settlement")
    if spec.obligation:
        v=r.obligation
        expected,receipt=uwe.obligation_result(spec.obligation,v.opening,r.period,paid=v.paid,mutual_offset=v.mutual_offset)
        if expected!=p.obligation or receipt!=v:
            raise ValueError("invalid standing obligation settlement")
    if set(r.entitlements)!={f.faction for f in spec.cash_flows if f.entitlement_pool}:
        raise ValueError("unbound entitlement payment receipt")
    if set(p.obligations)!=set(spec.obligations) or set(r.obligations)!=set(spec.obligations):
        raise ValueError("unbound standing contract")
    for key,o in spec.obligations.items():
        v=r.obligations[key]
        expected,receipt=uwe.obligation_result(o,v.opening,r.period,paid=v.paid)
        if expected!=p.obligations[key] or receipt!=v:
            raise ValueError("invalid named standing contract")
    if (r.credit and r.credit.mutual_offset or r.obligation and r.obligation.mutual_offset) and (
            not r.credit or not r.obligation or not spec.obligation.net_credit
            or r.credit.mutual_offset!=r.obligation.mutual_offset):
        raise ValueError("unpaired reciprocal debt offset")
    if (p.macro is None)!=(spec.macro is None) or (r.macro is None)!=(spec.macro is None):
        raise ValueError("macro binding mismatch")
    if spec.macro:
        m=spec.macro
        if (not m.min_capacity_bp<=p.macro.capacity_bp<=m.max_capacity_bp
                or p.macro.capacity_bp!=r.macro.capacity_bp or p.macro.employment_bp!=r.macro.employment_bp
                or p.macro.pending_target_bp is not None and not m.min_capacity_bp<=p.macro.pending_target_bp<=m.max_capacity_bp
                or p.macro.pending_period is not None and p.macro.pending_period<=r.period
                or r.macro.payroll_paid>r.macro.payroll_due or r.macro.demand!=_macro_demand(spec,r.macro.employment_bp,r.evolution.opening if r.evolution else None)
                or r.macro.shock_bp!=_shock(spec,r.period)):
            raise ValueError("invalid macro cursor")
    _validate_merit(spec,p)
    if r.prior_metrics is not None and (set(r.prior_metrics)!=METRICS or any(not 0<=v<=MAX_AMOUNT for v in r.prior_metrics.values())):
        raise ValueError("invalid prior market metrics")
    if not set(r.imports)<={x.source for x in spec.imports}:
        raise ValueError("unreviewed import")
    imported=sum(t.quantity for t in r.imports.values())
    exported=sum(t.quantity for t in r.exports.values())
    import_cost=sum(t.quantity*t.price for t in r.imports.values())
    export_income=sum(t.quantity*t.price for t in r.exports.values())
    tax=spec.background.tax if spec.background else None
    development=spec.society.development if spec.society else None
    sponsor=spec.society.knowledge if spec.society and spec.society.knowledge and spec.society.knowledge.faction else None
    project_sponsors=[p for p in spec.society.projects if p.faction] if spec.society else []
    parties={x.faction for x in [*spec.traders,*spec.cash_flows,*([tax] if tax else []),*([spec.credit] if spec.credit else []),*([development] if development else []),*([spec.obligation] if spec.obligation else []),*([sponsor] if sponsor else []),*project_sponsors,*spec.obligations.values()]}
    escrow_delta=(p.credit.escrow-r.credit.opening.escrow) if r.credit else 0
    contract_goods=(r.obligation.paid*(1 if spec.obligation.direction=="market_to_faction" else -1)
                    if r.obligation and spec.obligation.unit=="goods" else 0)
    contract_goods+=sum(v.paid*(1 if spec.obligations[key].direction=="market_to_faction" else -1)
        for key,v in r.obligations.items() if spec.obligations[key].unit=="goods")
    if (r.period>_period(spec,state) or r.turn>state.turn_index
            or not set(r.changes)<=parties or r.external_cash>spec.external_cash or r.external_stock>spec.external_stock
            or p.external_cash_total<r.external_cash or p.external_stock_total<r.external_stock
            or spec.market_type=="internal" and (p.external_cash_total or p.external_stock_total)
            or r.cash_paid>r.cash_due or r.tax_paid>r.tax_due
            or r.bought>r.offered or r.consumed+r.unmet!=(r.macro.demand if r.macro else _base_demand(spec,r.evolution.opening if r.evolution else None))
            or p.price!=_quote(spec,r.quote_demand,r.quote_supply)
            or p.cash!=r.opening_cash+r.external_cash+export_income-import_cost-sum(c.cash for c in r.changes.values())-escrow_delta
            or p.stock!=r.opening_stock+r.external_stock+imported-exported+r.surplus+r.bought-r.sold-r.consumed-contract_goods
            or sum(c.goods for c in r.changes.values())!=r.tax_paid+r.sold-r.bought+contract_goods
            or p.reserve!=r.opening_reserve-r.seed_used+r.harvest-r.household_used-r.tax_paid-r.surplus-r.overflow-research-investment):
        raise ValueError("market accounting invariant")
    if spec.background:
        b=spec.background
        expected_seed=min(r.opening_reserve,b.seed_need)
        expected_harvest=_harvest(b,expected_seed,r.macro,productivity,r.adaptive.production_bp if r.adaptive else 10000)
        if spec.society:
            expected_harvest,_,_=uwe.extraction(spec.society,r.evolution.opening,expected_harvest)
        expected_tax=_tax_due(tax,expected_harvest,r.evolution.rights_units if r.evolution else {},
            r.evolution.rights_issued if r.evolution else 0,r.adaptive.fiscal_bp if r.adaptive else 10000)
        if (r.seed_used!=expected_seed or r.harvest!=expected_harvest
                or r.household_used+r.household_shortfall!=(r.evolution.household_need if r.evolution else b.self_use) or r.tax_due!=expected_tax):
            raise ValueError("invalid background production or distribution")
    elif any((r.opening_reserve,r.seed_used,r.harvest,r.household_used,r.household_shortfall,r.tax_due,r.tax_paid,r.surplus,r.overflow)):
        raise ValueError("unreviewed background production")
    return p


def validate_snapshot(world,state):
    entries=configurations(world,state)
    rows=[r for r in state.entity_states if r.ref.kind==KIND or CONFIG in r.components or STATE in r.components]
    if len(rows)!=len(entries) or any(r.ref.kind!=KIND or r.ref.id not in entries for r in rows):
        raise ValueError("unbound market pool")
    pools={key:_pool(state,e,spec,fp) for key,(e,spec,_,fp) in entries.items()}
    from app.services.oae_organization import policies
    from app.services.npl3_spawn import project_world
    orgs=policies(project_world(world,state)) if any(s.formation_traders for _,s,_,_ in entries.values()) else (policies(world) if entries else {})
    life_entries={}
    if any(s.society and s.society.named_members for _,s,_,_ in entries.values()):
        from app.services.npl3_life import policies as life_policies
        life_entries=life_policies(world)
    for key,(e,spec,_,fp) in entries.items():
        p=pools[key]
        if p.last is not None:
            if p.last.entitlements:
                from app.services.urs_rights import current_entries
                rights=current_entries(world,state,through_turn=p.last.turn)
                for flow in spec.cash_flows:
                    if flow.entitlement_pool:
                        policy=rights[flow.entitlement_pool][1]
                        units=sum(h.units for h in policy.holders if h.holder.storage_key=="faction:"+flow.faction)
                        if p.last.entitlements[flow.faction]!=EntitlementBasis(units=units,issued=policy.issued_units):
                            raise ValueError("distribution fraction differs from accepted rights")
            if spec.credit and spec.credit.property_pledge:
                from app.services.urs_transactions import _read
                pledge=spec.credit.property_pledge
                journal=_read(world,state)[2][pledge.pool]
                settled=next((x for x in journal if x.term==pledge.enforcement_term and x.settled),None)
                if p.credit.property_realized and (settled is None or settled.turn>p.last.turn):
                    raise ValueError("property debt offset lacks actual URS disposition")
            for fid,t in p.last.trades.items():
                binding=next(x for x in spec.traders if x.faction==fid)
                rule=orgs[fid].merit
                points=min(100,max(0,t.net)//rule.value_per_point) if rule and binding.unit_value is not None else 0
                if t.points!=points or (not rule or not rule.report_to_members) and t.audience!=[t.actor]:
                    raise ValueError("market merit disagrees with reviewed policy")
                if points:
                    total=p.merit.get(_merit_key(fid,t.actor))
                    if total is None or total.points<points or any(total.known.get(a,0)<points for a in t.audience):
                        raise ValueError("market credit missing from cumulative total")
            if p.last.evolution:
                v=p.last.evolution
                if (spec.society.named_members and p.last.turn==state.turn_index
                        and v.named_stages!=_named_stages(world,state,spec.society,life_entries)):
                    raise ValueError("named population does not match authoritative life state")
                k=spec.society.knowledge
                if k and k.source_market and v.source_ready:
                    source=entries[k.source_market][1].society
                    mastered=uwe.mastery_turn(source,pools[k.source_market].society,k.key)
                    if mastered is None or mastered>=p.last.turn:
                        raise ValueError("knowledge source not mastered")
                for project in spec.society.projects:
                    if project.source_market and v.project_sources.get(project.key):
                        source=entries[project.source_market][1].society
                        mastered=uwe.mastery_turn(source,pools[project.source_market].society,project.key)
                        if mastered is None or mastered>=p.last.turn:
                            raise ValueError("project source not mastered")
                for source,groups in v.inbound.items():
                    source_spec=entries.get(source)
                    if (source_spec is None or source_spec[1].society is None
                            or not set(groups)<={r.cohort for r in source_spec[1].society.migrations if r.destination==key}):
                        raise ValueError("unreviewed inbound population flow")
                    other=pools[source].last
                    if other is None or other.evolution is None or other.turn<p.last.turn or (
                            other.turn==p.last.turn and other.evolution.outbound.get(key)!=groups):
                        raise ValueError("unpaired incoming population flow")
                for dest,groups in v.outbound.items():
                    if dest not in pools:
                        raise ValueError("unreviewed outbound population flow")
                    other=pools[dest].last
                    if other is None or other.evolution is None or other.turn<p.last.turn or (
                            other.turn==p.last.turn and other.evolution.inbound.get(key)!=groups):
                        raise ValueError("unpaired outgoing population flow")
            for source,t in p.last.imports.items():
                route=next(x for x in spec.imports if x.source==source)
                if t.quantity>route.quantity or t.price>route.max_price:
                    raise ValueError("import exceeds reviewed route")
                other=pools[source].last
                if other is None or other.turn<p.last.turn or other.turn==p.last.turn and other.exports.get(key)!=t:
                    raise ValueError("unpaired market import")
            for dest,t in p.last.exports.items():
                if dest not in pools or not any(x.source==key and t.quantity<=x.quantity and t.price<=x.max_price
                        for x in entries[dest][1].imports):
                    raise ValueError("unreviewed market export")
                other=pools[dest].last
                if other is None or other.turn<p.last.turn or other.turn==p.last.turn and other.imports.get(key)!=t:
                    raise ValueError("unpaired market export")
            for report in p.last.social_reports:
                rid=_relay_id(world,e,p.last.period,report)
                hits_relay=[ev for ev in state.events if ev.id==rid]
                if len(hits_relay)>1 or not hits_relay and p.last.turn==state.turn_index:
                    raise ValueError("missing or repeated social report event")
                if hits_relay:
                    ev=hits_relay[0]
                    expected=_relay_event(world,state,e,p.last.period,report)
                    if (ev.turn_index!=p.last.turn or ev.source_action_id!=rid or ev.actor_ref!=expected.actor_ref
                            or ev.target_refs!=expected.target_refs or ev.known_by_character_ids!=expected.known_by_character_ids
                            or ev.summary!=expected.summary or ev.location_id!=report.location
                            or report.origin_minute>(ev.day_index-1)*1440+ev.minute_of_day
                            or ev.caused_by_event_ids not in ([report.source_event],[]) or
                            not ev.caused_by_event_ids and any(x.id==report.source_event for x in state.events)):
                        raise ValueError("social relay receipt mismatch")
            eid=_event_id(world,e,p.last.period)
            hits=[ev for ev in state.events if ev.id==eid]
            if (hits and (len(hits)!=1 or hits[0].actor_ref!=e.ref or hits[0].turn_index!=p.last.turn
                          or hits[0].source_action_id!=eid or hits[0].event_type!="story_event"
                          or p.last.prior_metrics is not None and hits[0].known_by_character_ids!=_audience(spec,p))
                    or not hits and p.last.turn==state.turn_index):
                raise ValueError("market period receipt mismatch")


def _row(state,faction):
    return next((r for r in state.faction_states if r.faction_id==faction),None)


def _eligible(world,previous,state,entity,binding,debits):
    from app.services.oae2_authority import operation_allowed
    from app.services.oae_organization import policies
    from app.services.npl3_life import dead
    from app.services.oae2_lifecycle import retired
    # D09 may name the exact reviewed market identity as a trade target.
    # Never bypass an explicit counterparty restriction by omitting it.
    target=entity.ref.storage_key
    from app.services.npl3_spawn import project_world
    from app.services.oae2_lifecycle import PREFIX as FORMATION_PREFIX
    # Check prior existence before projecting authority for newly formed parties.
    if _row(previous,binding.faction) is None or _row(state,binding.faction) is None:
        return False
    projected=project_world(world,state) if binding.faction.startswith(FORMATION_PREFIX) else world
    people={c.id:c for c in projected.world_bible.characters}
    person=people.get(binding.actor)
    return (person is not None and person.name!=world.protagonist_name
            and person.simulation_tier!="background" and binding.faction in policies(projected)
            and not retired(state,binding.faction) and not dead(world,state,binding.actor)
            and state.flags.get(pause_key(binding.faction))!="paused"
            and _row(previous,binding.faction) is not None and _row(state,binding.faction) is not None
            and operation_allowed(world,previous,binding.faction,binding.actor,"trade",target=target,debits=debits)
            and operation_allowed(world,state,binding.faction,binding.actor,"trade",target=target,debits=debits))


def _cash(state,faction,spec,account):
    n=state.entity_attributes.get("faction:"+faction,{}).get(spec.cash_attribute)
    if type(n)!=int or not 0<=n<=account.maximum:
        raise ValueError("invalid canonical faction cash")
    return n


def _goods(state,faction,spec):
    row=_row(state,faction)
    n=row.resource_levels.get(spec.resource) if row else None
    if type(n)!=int or not 0<=n<=100:
        raise ValueError("invalid canonical faction inventory")
    return n


def _change(state,spec,account,receipt,faction,*,goods=0,cash=0):
    if goods:
        row=_row(state,faction)
        n=_goods(state,faction,spec)+goods
        if not 0<=n<=100:
            raise ValueError("market goods capacity")
        row.resource_levels[spec.resource]=n
        row.last_updated_turn=state.turn_index
    if cash:
        state.entity_attributes["faction:"+faction][spec.cash_attribute]=checked_integer_add(
            account,_cash(state,faction,spec,account),cash)
    old=receipt.changes.get(faction,Change())
    receipt.changes[faction]=Change(goods=old.goods+goods,cash=old.cash+cash)


def _standing_order_reservations(world,state,faction,goods):
    # An existing funded order is senior to a new spot sale; protect its
    # promised quantity, including ordinary NPL3 orders.
    from app.services.npl3_orders import contracts, _book
    reserved=0
    for e,spec,fp in contracts(world).values():
        if spec.seller_faction==faction and spec.goods==goods:
            reserved+=sum(r.quantity for r in _book(state,e,fp).records if r.status=="open")
    return reserved


def _quote(spec,demand,supply):
    return max(spec.min_price,min(spec.max_price,spec.base_price*(demand+1)//(supply+1)))


def _permitted_quantity(world,previous,state,entity,binding,maximum,key,unit=1):
    # Current jurisdiction's per-operation debit cap is monotone. Reuse the
    # actual authorization gate instead of scanning up to 100 quantities.
    lo,hi=0,maximum
    while lo<hi:
        mid=(lo+hi+1)//2
        if _eligible(world,previous,state,entity,binding,{key:mid*unit}):
            lo=mid
        else:
            hi=mid-1
    return lo


def _shares(amount,limits):
    q=lambda n:Quantity(n,1,"stock")
    claims=tuple(AllocationClaim("faction:"+k,n,n,0,True,0) for k,n in sorted(limits.items()) if n)
    result=resolve_allocation(AllocationRequest("market",q(amount),q(amount),claims,"max_min",FORMULA_VERSION))
    return {x.claimant_key.split(":",1)[1]:x.granted_ticks for x in result.shares if x.granted_ticks}


METRICS={"price","unmet","employment_bp","phase"}
PHASES={"balanced":0,"shortage":1,"overproduction":2,"recession":3,"recovery":4}


def _metrics(p):
    return {"price":p.price,"unmet":p.last.unmet if p.last else 0,
            "employment_bp":p.macro.employment_bp if p.macro else 10000,
            "phase":PHASES[p.macro.phase] if p.macro else 0}


def evolution_keys(spec):
    keys=set()
    if spec.society:
        keys.update(("population","household_shortfall"))
        keys.update("pressure:"+m.cohort for m in spec.society.social_mandates)
    if spec.credit:
        keys.add("credit_balance")
    if spec.obligation:
        keys.add("arrears")
    if spec.adaptive:
        keys.add("policy_active")
    return keys


def evolution_changed(spec,p):
    return bool(p.last and p.last.evolution_before and _evolution_metrics(spec,p)!=p.last.evolution_before)


def metric_keys(spec):
    keys=METRICS|evolution_keys(spec)
    if spec.society:
        keys|={"knowledge:"+k.key for k in [*([spec.society.knowledge] if spec.society.knowledge else []),*spec.society.projects] if k.key}
    return keys


def _evolution_metrics(spec,p):
    facts={}
    if spec.society:
        facts["population"]=sum(p.society.populations.values())
        facts["household_shortfall"]=p.last.household_shortfall if p.last else 0
        facts.update(("pressure:"+key,value) for key,value in p.society.social_pressure.items())
    if spec.credit:
        facts["credit_balance"]=p.credit.balance
    if spec.obligation:
        facts["arrears"]=p.obligation.arrears
    if spec.adaptive:
        facts["policy_active"]=int(bool(p.last and p.last.adaptive and p.last.adaptive.active))
    return facts


def metric(world,state,owner,market,key,*,before=False):
    """Reviewed NPL3 read of aggregates only, never a pool balance or rival's data."""
    entry=configurations(world,state).get(market)
    if entry is None:
        raise ValueError("unknown market")
    return _metric(world,state,owner,entry,key,before=before)


def _metric(world,state,owner,entry,key,*,before=False,pool=None):
    from app.services.oae_organization import permitted,organization_roster
    e,s,_,fp=entry
    project=key.removeprefix("knowledge:") if key.startswith("knowledge:") else None
    if key not in metric_keys(s):
        raise ValueError("unknown market metric")
    fids={x.faction for x in [*s.traders,*s.cash_flows,
                *([s.background.tax] if s.background and s.background.tax else [])]}
    if key=="credit_balance":
        fids={s.credit.faction}
    elif key=="arrears":
        fids={s.obligation.faction}
    elif key.startswith("pressure:"):
        fids={m.faction for m in s.society.social_mandates if m.cohort==key.removeprefix("pressure:")
              and owner in m.observers and owner not in {route.recipient for route in m.routes}}
    elif key in evolution_keys(s) and s.society:
        fids.update(m.faction for m in s.society.social_mandates if owner in m.observers
                    and owner not in {route.recipient for route in m.routes})
    if project is not None and s.society:
        fids.update(k.faction for k in [*([s.society.knowledge] if s.society.knowledge else []),*s.society.projects] if k.faction)
    if not any(owner in organization_roster(world,state,fid)[0]
            and permitted(world,state,fid,owner,"internal_reform") for fid in fids):
        raise ValueError("market metric requires actual connected organization management authority")
    p=_pool(state,e,s,fp) if pool is None else pool
    if key.startswith("pressure:") and p.last and not any(ev.id==_event_id(world,e,p.last.period) and owner in ev.known_by_character_ids for ev in state.events):
        raise ValueError("social pressure requires personally known accepted evidence")
    if project is not None:
        # Knowledge is a binary accepted fact, not an attribute grant.
        # The prior edge is meaningful only at the actual mastery turn.
        mastered=uwe.mastery_turn(s.society,p.society,project)
        if mastered is None:
            return 0
        knowledge=uwe.knowledge_definition(s.society,project)
        if knowledge.use_rights_pool:
            from app.services.urs_rights import current_entries
            rights=current_entries(world,state)[knowledge.use_rights_pool][1]
            eligible={"character:"+owner}|{"faction:"+fid for fid in fids if owner in organization_roster(world,state,fid)[0]
                and permitted(world,state,fid,owner,"internal_reform")}
            if not any(h.holder.storage_key in eligible for h in rights.holders):
                return 0
        if before is True and mastered==state.turn_index:
            return 0
        if isinstance(before,tuple) and len(before)==2 and p.last and mastered==p.last.turn and mastered>before[0]:
            source=next((ev for ev in state.events if ev.id==_event_id(world,e,p.last.period)),None)
            if source and (source.day_index-1)*1440+source.minute_of_day==clock(state) and clock(state)>before[1]:
                return 0
        return 1
    extended=key in evolution_keys(s)
    facts=_evolution_metrics(s,p) if extended else _metrics(p)
    prior=(p.last.evolution_before if extended else p.last.prior_metrics) if p.last else None
    if prior and key in prior:
        if before is True and p.last.turn==state.turn_index:
            return prior[key]
        if isinstance(before,tuple) and len(before)==2:
            # NPL3 supplies its own consumed-turn and creation boundary.
            # Preserve the latest edge over zero-time commands, not over
            # an arbitrary later interval. No duplicate payout or old edge.
            consumed_turn,created_minute=before
            eid=_event_id(world,e,p.last.period)
            source=next((ev for ev in state.events if ev.id==eid),None)
            if (source is not None and source.turn_index==p.last.turn
                    and source.source_action_id==eid and source.actor_ref==e.ref
                    and p.last.turn>consumed_turn
                    and (source.day_index-1)*1440+source.minute_of_day==clock(state)
                    and clock(state)>created_minute):
                return prior[key]
    return facts[key]


def _audience(spec,p):
    r=p.last
    people={a for t in r.trades.values() for a in t.audience}
    for b in spec.cash_flows:
        change=r.changes.get(b.faction)
        t=r.trades.get(b.faction)
        traded=(t.quantity*p.price*(1 if t.side=="sell" else -1)) if t else 0
        credit_net=(r.credit.draw-r.credit.paid-r.credit.pledged+r.credit.released if r.credit and spec.credit.faction==b.faction else 0)
        investment_net=(-r.evolution.investment_cash if r.evolution and spec.society.development
                        and spec.society.development.faction==b.faction else 0)
        obligation_net=(r.obligation.paid*(1 if spec.obligation.direction=="market_to_faction" else -1)
                        if r.obligation and spec.obligation.unit=="cash" and spec.obligation.faction==b.faction else 0)
        obligation_net+=sum(v.paid*(1 if spec.obligations[key].direction=="market_to_faction" else -1)
            for key,v in r.obligations.items() if spec.obligations[key].unit=="cash" and spec.obligations[key].faction==b.faction)
        research_net=(-r.evolution.research_cash if r.evolution and spec.society.knowledge
                    and spec.society.knowledge.faction==b.faction else 0)
        if r.evolution:
            research_net-=sum(r.evolution.project_spending[p.key].cash for p in spec.society.projects
                if p.faction==b.faction and p.key in r.evolution.project_spending)
        if change and change.cash!=traded+credit_net+investment_net+obligation_net+research_net:
            people.add(b.actor)
    if r.credit and (r.credit.draw or r.credit.paid or r.credit.setoff or r.credit.released or r.credit.mutual_offset or r.credit.property_offset):
        people.add(spec.credit.actor)
    people.update(spec.obligations[key].actor for key,v in r.obligations.items() if v.paid)
    if r.obligation and (r.obligation.paid or r.obligation.mutual_offset):
        people.add(spec.obligation.actor)
    if r.evolution:
        people.update(p.actor for p in spec.society.projects if p.key in r.evolution.project_spending and r.evolution.project_spending[p.key].cash)
    if r.evolution:
        people.update(a for m in spec.society.social_mandates for a in m.observers
                      if a not in {route.recipient for route in m.routes})
    if r.evolution and r.evolution.research_cash:
        people.add(spec.society.knowledge.actor)
    if r.evolution and r.evolution.investment_cash:
        people.add(spec.society.development.actor)
    if spec.background and spec.background.tax and r.tax_paid:
        people.add(spec.background.tax.actor)
    return sorted(people)


def _base_demand(spec,society_state=None):
    if spec.society and spec.society.discretionary_need_bp is not None:
        return uwe.discretionary_demand(spec.society,society_state)
    return spec.demand


def _macro_demand(spec,employment,society_state=None):
    floor=spec.macro.demand_floor_bp
    return _base_demand(spec,society_state)*(floor+(10000-floor)*employment//10000)//10000


def _shock(spec,period):
    return next((s.production_bp for s in spec.macro.shocks if s.start<=period<=s.end),10000)


def _adaptive(spec,basis):
    rule=spec.adaptive
    active=basis>=rule.threshold if rule.comparison=="ge" else basis<=rule.threshold
    return AdaptiveReceipt(basis=basis,active=active,production_bp=rule.production_bp if active else 10000,
                           fiscal_bp=rule.fiscal_bp if active else 10000)


def _tax_due(tax,harvest,units,issued,fiscal_bp=10000):
    if tax is None:
        return 0
    gross=(tax.amount or harvest*tax.rate_bp//10000)*fiscal_bp//10000
    if not tax.relief_cohorts:
        return gross
    if issued<=0 or not set(tax.relief_cohorts)<=set(units):
        raise ValueError("missing actual resource entitlement for fiscal relief")
    exempt=sum(units[key] for key in tax.relief_cohorts)
    if not 0<=exempt<=issued:
        raise ValueError("invalid fiscal relief shares")
    return gross-gross*exempt*tax.relief_bp//(issued*10000)


def _harvest(b,seed,macro,productivity=10000,adaptive_bp=10000):
    raw=b.production*seed//b.seed_need if b.seed_need else b.production
    raw=min(MAX_AMOUNT,raw*productivity*adaptive_bp//100000000)
    return min(MAX_AMOUNT,raw*macro.capacity_bp*macro.shock_bp*macro.input_bp//10**12) if macro else raw


def _begin_macro(spec,p,period,prior):
    m=spec.macro
    if m is None:
        return None
    c=p.macro
    if c.pending_period is not None and c.pending_period<=period:
        c.capacity_bp=c.pending_target_bp
        c.pending_period=c.pending_target_bp=None
    # Aggregate employment reacts to the last real cash/payroll shortfall
    # and inventory pressure; no person-level hiring or cash minting.
    target=min(10000,c.capacity_bp)
    old=p.last
    if old and old.macro:
        if old.macro.payroll_due:
            target=min(target,10000*old.macro.payroll_paid//old.macro.payroll_due)
        if c.phase in ("overproduction","recession"):
            target=min(target,max(0,c.employment_bp-m.employment_step_bp))
    c.employment_bp=max(c.employment_bp-m.employment_step_bp,min(c.employment_bp+m.employment_step_bp,target))
    input_bp=10000
    for dep in m.dependencies:
        last=prior[dep].last
        if last and last.consumed+last.unmet:
            input_bp=min(input_bp,10000*last.consumed//(last.consumed+last.unmet))
    return MacroPeriod(capacity_bp=c.capacity_bp,employment_bp=c.employment_bp,
        demand=_macro_demand(spec,c.employment_bp,p.society),shock_bp=_shock(spec,period),input_bp=input_bp)


def _end_macro(spec,p,r):
    if r.macro is None:
        return
    m,c=spec.macro,p.macro
    old_phase=c.phase
    excess=(r.offered>r.bought or p.stock>max(1,r.macro.demand)
            or r.overflow>0)
    wage_gap=r.macro.payroll_paid<r.macro.payroll_due
    shortage=r.unmet>0 or r.household_shortfall>0
    if wage_gap or (c.employment_bp<5000 and (excess or r.macro.demand<_base_demand(spec,r.evolution.opening if r.evolution else None))):
        c.phase="recession"
    elif excess:
        c.phase="overproduction"
    elif shortage:
        c.phase="shortage"
    elif old_phase in ("recession","overproduction"):
        c.phase="recovery"
    else:
        c.phase="balanced"
    if c.pending_period is None:
        # Don't cancel in-flight capacity decisions on a new price signal.
        # A supply shock is not automatically treated as profitable expansion.
        delta=(-m.step_bp if excess or wage_gap else
               m.step_bp if shortage and not r.household_shortfall and r.macro.shock_bp>=10000
               and r.macro.input_bp==10000 and r.quote_demand>r.quote_supply else 0)
        target=max(m.min_capacity_bp,min(m.max_capacity_bp,c.capacity_bp+delta))
        if target!=c.capacity_bp:
            c.pending_target_bp=target
            c.pending_period=r.period+m.investment_delay


def _route_plan(entries,prior,due):
    # One sorted pass with finite actual pool balances; both endpoint
    # clocks must be due. No implicit transport or cross-currency conversion.
    stock={k:p.stock for k,p in prior.items()}
    cash={k:p.cash for k,p in prior.items()}
    inbound={k:{} for k in entries}
    outbound={k:{} for k in entries}
    for dest in sorted(due):
        spec=entries[dest][1]
        for route in sorted(spec.imports,key=lambda x:x.source):
            src=route.source
            if src not in due:
                continue
            source=entries[src][1]
            price=prior[src].price
            if price>route.max_price:
                continue
            n=min(route.quantity,max(0,stock[src]-route.source_reserve),
                  max(0,route.target_stock-stock[dest]),spec.stock_capacity-stock[dest],
                  cash[dest]//price,(source.cash_capacity-cash[src])//price)
            if n<=0:
                continue
            t=Transfer(quantity=n,price=price)
            inbound[dest][src]=t
            outbound[src][dest]=t
            stock[src]-=n
            stock[dest]+=n
            cash[dest]-=n*price
            cash[src]+=n*price
    return inbound,outbound


def _merit_key(faction,actor):
    return digest([faction,actor])[:40]


def _validate_merit(spec,p):
    traders={t.faction:t for t in spec.traders}
    for fid,trade in p.last.trades.items():
        t=traders.get(fid)
        if (t is None or trade.actor not in {t.actor,*t.alternates} or trade.side!=t.side
                or trade.quantity>t.quantity or trade.audience!=sorted(set(trade.audience))
                or trade.actor not in trade.audience or not set(trade.audience)<={trade.actor,*t.report_to}
                or trade.net!=(trade.quantity*((p.price-t.unit_value) if t.side=="sell" else (t.unit_value-p.price))
                    if t.unit_value is not None else 0)
                or trade.points and (t.unit_value is None or trade.net<=0)):
            raise ValueError("invalid accepted market trade")
    if p.last.trades and (sum(t.quantity for t in p.last.trades.values() if t.side=="sell")!=p.last.bought
            or sum(t.quantity for t in p.last.trades.values() if t.side=="buy")!=p.last.sold):
        raise ValueError("market trade quantity mismatch")
    for key,record in p.merit.items():
        t=traders.get(record.faction)
        if (t is None or t.unit_value is None or record.actor not in {t.actor,*t.alternates}
                or key!=_merit_key(record.faction,record.actor) or record.known.get(record.actor)!=record.points
                or record.points<0 or not set(record.known)<={record.actor,*t.report_to}
                or any(not 0<=x<=record.points for x in record.known.values())):
            raise ValueError("invalid market earned merit base")


def earned_points(state,faction,actor,viewer=None):
    # Latest cumulative signed credit, not an unbounded journal or a new
    # mutable reputation attribute. OAE merit remains the sole score consumer.
    key=_merit_key(faction,actor)
    points=0
    for row in state.entity_states:
        if row.ref.kind!=KIND or STATE not in row.components:
            continue
        raw=row.components[STATE].data.get("merit",{}).get(key)
        if raw is not None:
            m=MeritTotal.model_validate(raw)
            if (m.faction,m.actor)==(faction,actor):
                points+=m.points if viewer is None else m.known.get(viewer,0)
    return points


def _representatives(world,previous,state,e,t,committed):
    candidates=[]
    for a in [t.actor,*t.alternates]:
        b=t.model_copy(update={"actor":a})
        if t.unit_value is not None:
            if a in committed:
                continue
            if t.location_id is not None:
                from app.services.oae2_lifecycle import _location
                if _location(world,state,a)!=t.location_id:
                    continue
        if _eligible(world,previous,state,e,b,{}):
            candidates.append(b)
    return candidates


def _choose(world,previous,state,e,candidates,maximum,key,price,side,*,legacy=False):
    from app.services.oae_local_decision import _utility
    from app.services.oae_organization import policies
    options=[]
    for b in candidates:
        qty=_permitted_quantity(world,previous,state,e,b,maximum,key,price if side=="buy" else 1)
        if not qty:
            continue
        if b.unit_value is None:
            return b,qty
        if not legacy:
            from app.services.npl31_incentives import scaled
            qty=scaled(world,state,b.actor,e.ref.id,"system.market.quantity_bp",qty)
        if not qty:
            continue
        net=qty*(price-b.unit_value if side=="sell" else b.unit_value-price)
        if net<=0:
            continue
        person=next(c for c in world.world_bible.characters if c.id==b.actor)
        from app.services.oae2_lifecycle import PREFIX as FORMATION_PREFIX
        from app.services.npl3_spawn import project_world
        projected=project_world(world,state) if b.faction.startswith(FORMATION_PREFIX) else world
        perceived=net
        if not legacy:
            perceived=scaled(world,state,b.actor,e.ref.id,"system.market.gain_bp",net)
        score=_utility(person,state,policies(projected)[b.faction].decision,"trade",perceived)
        if not legacy:
            from app.services.urs_foundation import delegated_utility
            score+=delegated_utility(world,state,b.faction,b.actor,net)
        if score>0:
            options.append((-score,-qty,b.actor,b))
    if not options:
        return None,0
    _,negative,_,b=min(options,key=lambda x:x[:3])
    return b,-negative


def _credit_trade(world,state,p,r,t,quantity):
    from app.services.oae_organization import policies, organization_roster
    from app.services.npl3_life import dead
    net=quantity*(p.price-t.unit_value if t.side=="sell" else t.unit_value-p.price) if t.unit_value is not None else 0
    from app.services.oae2_lifecycle import PREFIX as FORMATION_PREFIX
    from app.services.npl3_spawn import project_world
    projected=project_world(world,state) if t.faction.startswith(FORMATION_PREFIX) else world
    rule=policies(projected)[t.faction].merit
    audience={t.actor}
    if t.unit_value is not None and rule and rule.report_to_members:
        members,_=organization_roster(world,state,t.faction)
        audience.update(a for a in t.report_to if a in members and not dead(world,state,a))
    points=min(100,max(0,net)//rule.value_per_point) if rule and t.unit_value is not None else 0
    r.trades[t.faction]=Trade(actor=t.actor,side=t.side,quantity=quantity,net=net,points=points,audience=sorted(audience))
    if points:
        key=_merit_key(t.faction,t.actor)
        total=p.merit.get(key) or MeritTotal(faction=t.faction,actor=t.actor,points=0)
        total.points+=points
        for a in audience:
            total.known[a]=total.known.get(a,0)+points
        p.merit[key]=total


def _migration_plan(entries,prior,due):
    """One bounded, simultaneous move per reviewed route, using prior facts."""
    inbound={key:{} for key in due}
    outbound={key:{} for key in due}
    active={key for key in due if entries[key][1].society is not None}
    room={key:uwe.capacity(entries[key][1].society)-sum(prior[key].society.populations.values()) for key in active}
    available={key:dict(prior[key].society.populations) for key in active}
    def shortage(key):
        last=prior[key].last
        if last is None or last.evolution is None:
            return None
        need=last.evolution.household_need
        return 10000*last.household_shortfall//need if need else 0
    for key in sorted(active):
        source_pressure=shortage(key)
        if source_pressure is None:
            continue
        policy=entries[key][1].society
        for route in sorted(policy.migrations,key=lambda r:(r.destination,r.cohort)):
            dest=route.destination
            if dest not in active:
                continue
            dest_pressure=shortage(dest)
            if dest_pressure is None or dest_pressure>=source_pressure:
                continue
            original=prior[key].society.populations[route.cohort]
            quantity=min(available[key][route.cohort],room[dest],
                original*route.rate_bp*(source_pressure-dest_pressure)//10**8)
            if quantity:
                available[key][route.cohort]-=quantity
                room[dest]-=quantity
                outbound[key].setdefault(dest,{})[route.cohort]=quantity
                inbound[dest].setdefault(key,{})[route.cohort]=quantity
    return inbound,outbound


def _named_stages(world,state,policy,life_entries):
    """Project the existing authoritative life/spawn state without creating NPCs."""
    from app.services.npl3_life import _status,YEAR
    result={}
    for member in policy.named_members:
        life=_status(world,state,life_entries[member.actor])
        if life is None:
            if member.origin=="native":
                raise ValueError("missing reviewed native actor life")
            result[member.actor]="unborn" if member.origin=="birth" else "reserved"
        elif life["dead"]:
            result[member.actor]="dead"
        elif life["age_minutes"]<member.adult_years*YEAR:
            result[member.actor]="child"
        elif life["age_minutes"]<member.elder_years*YEAR:
            result[member.actor]="adult"
        else:
            result[member.actor]="elder"
    return result


def _report_key(m,actor):
    return (m.cohort,m.faction,m.response,actor)


def _relay_id(world,e,period,r):
    return "ame-relay-"+digest([world.id,e.ref.id,period,r.cohort,r.faction,r.response,r.recipient])[:48]


def _observed_report(world,state,e,spec,p,mandate,actor,events):
    r=p.last
    if not r or not r.evolution:
        return None
    if actor in {route.recipient for route in mandate.routes}:
        report=next((x for x in r.social_reports if
            (x.cohort,x.faction,x.response,x.recipient)==_report_key(mandate,actor)),None)
        if report is None:
            return None
        event=events.get(_relay_id(world,e,r.period,report))
        if event is None or event.turn_index!=r.turn or event.source_action_id!=event.id:
            return None
        return event,report.origin_minute,report.pressure_bp
    event=events.get(_event_id(world,e,r.period))
    if event is None or event.turn_index!=r.turn or event.actor_ref!=e.ref:
        return None
    return event,(event.day_index-1)*1440+event.minute_of_day,r.evolution.social_pressure[mandate.cohort]


def _relay_reports(world,previous,e,spec,opening):
    """At most eight reviewed messages per market crossing; previous evidence only."""
    if not spec.society or not any(m.routes for m in spec.society.social_mandates) or opening.last is None:
        return []
    from app.services.actor_evidence import actor_known_events
    from app.services.oae2_membership import _trust
    from app.services.oae2_lifecycle import _location,_player
    from app.services.oae_organization import organization_roster
    from app.services.npl3_life import dead
    result=[]
    for m in spec.society.social_mandates:
        if not m.routes:
            continue
        members,_=organization_roster(world,previous,m.faction)
        for route in sorted(m.routes,key=lambda r:r.recipient):
            a,b=route.source,route.recipient
            if a==_player(world) or not {a,b}<=members or dead(world,previous,a) or dead(world,previous,b):
                continue
            location=_location(world,previous,a)
            if not location or location!=_location(world,previous,b) or _trust(previous,b,a)<route.trust_minimum:
                continue
            events={ev.id:ev for ev in actor_known_events(previous,a)}
            known=_observed_report(world,previous,e,spec,opening,m,a,events)
            if known is None:
                continue
            event,origin,pressure=known
            if not 0<=clock(previous)-origin<m.memory_minutes:
                continue
            value=max(0,min(10000,pressure+m.observers[a]+route.distortion_bp))
            result.append(SocialReport(cohort=m.cohort,faction=m.faction,response=m.response,
                source=a,recipient=b,source_event=event.id,origin_minute=origin,pressure_bp=value,location=location))
    return result


def _relay_event(world,state,e,period,report):
    eid=_relay_id(world,e,period,report)
    audience=sorted([report.source,report.recipient])
    return WorldEventRecord(id=eid,turn_index=state.turn_index,event_type="story_event",
        summary=f"转述此前群体状况：主观压力估计 {report.pressure_bp/100:.0f}%，并非新核实事实。",
        actor_ref=EntityRef(kind="character",id=report.source),
        target_refs=[EntityRef(kind="character",id=report.recipient)],source_action_id=eid,
        participant_character_ids=audience,known_by_character_ids=audience,
        caused_by_event_ids=[report.source_event],location_id=report.location,
        day_index=state.day_index,minute_of_day=state.minute_of_day,world_time=state.world_time)


def social_observations(world,state,actor,faction,response=None):
    """Latest personally known accepted aggregate, never unseen world truth.

    No extra journal. Stale observations decay, absent evidence is unknown.
    An authored bias changes perception, not pressure or accepted outcomes.
    """
    from app.services.actor_evidence import actor_known_events
    from app.services.oae_organization import organization_roster
    raw=[e for e in world.world_bible.entities if e.ref.kind==KIND and CONFIG in e.components
         and any(m.get("faction")==faction and actor in m.get("observers",{})
                 and (response is None or m.get("response")==response)
                 for m in (e.components[CONFIG].data.get("society") or {}).get("social_mandates",[]))]
    if not raw or actor not in organization_roster(world,state,faction)[0]:
        return []
    events={e.id:e for e in actor_known_events(state,actor)}
    active={g.goal_id for g in state.npc_goals if g.character_id==actor and g.status=="active"}
    result=[]
    for e in sorted(raw,key=lambda e:e.ref.id):
        spec=Market.model_validate(e.components[CONFIG].data)
        rows=[r for r in state.entity_states if r.ref==e.ref and STATE in r.components]
        if len(rows)!=1:
            continue
        p=Pool.model_validate(rows[0].components[STATE].data)
        r=p.last
        if not r or not r.evolution:
            continue
        for mandate in spec.society.social_mandates:
            if (mandate.faction!=faction or actor not in mandate.observers
                    or response is not None and mandate.response!=response
                    or mandate.goal_id and mandate.goal_id not in active):
                continue
            known=_observed_report(world,state,e,spec,p,mandate,actor,events)
            if known is None:
                continue
            event,origin,pressure=known
            elapsed=clock(state)-origin
            if not 0<=elapsed<mandate.memory_minutes:
                continue
            confidence=10000*(mandate.memory_minutes-elapsed)//mandate.memory_minutes
            perceived=max(0,min(10000,pressure+mandate.observers[actor]))
            perceived=perceived*confidence//10000
            result.append({"market":e.ref.id,"cohort":mandate.cohort,"response":mandate.response,
                "event_id":event.id,"confidence_bp":confidence,"perceived_bp":perceived,
                "threshold_bp":mandate.threshold_bp,"rights_pool":mandate.rights_pool,"rights_term":mandate.rights_term,
                "benefit":mandate.influence*perceived//10000
                    if perceived>=mandate.threshold_bp else 0})
    return result


def social_benefit(world,state,actor,faction,response):
    return min(100,sum(o["benefit"] for o in social_observations(world,state,actor,faction,response)))


def institution_interest(world,state,actor,pool,term):
    """None for legacy terms; otherwise bounded subjective payoff from known demand."""
    factions={m["faction"] for e in world.world_bible.entities if e.ref.kind==KIND and CONFIG in e.components
        for m in (e.components[CONFIG].data.get("society") or {}).get("social_mandates",[])
        if m.get("response")=="institution" and m.get("rights_pool")==pool and m.get("rights_term")==term
        and actor in m.get("observers",{})}
    if not factions:
        return None
    return min(100,sum(o["benefit"] for fid in sorted(factions)
        for o in social_observations(world,state,actor,fid,"institution")
        if o["rights_pool"]==pool and o["rights_term"]==term))


def social_configured(world,actor,faction,response):
    return any(m.get("faction")==faction and actor in m.get("observers",{}) and m.get("response")==response
        for e in world.world_bible.entities if e.ref.kind==KIND and CONFIG in e.components
        for m in (e.components[CONFIG].data.get("society") or {}).get("social_mandates",[]))


def regional_population(world,state):
    """Read-only actual regional presence; no extra population or residence ledger.

    Anonymous residents use the last accepted society cursor. Registered living
    actors count once at their actual location (nearest reviewed region ancestor).
    Unmaterialized reserved actors remain in their reviewed home cohort; a living
    traveler without a resolved region is counted outside, not duplicated.
    This is presence, not a permanent domicile or migration policy.
    """
    from app.services.npl3_life import policies as life_policies, _status
    from app.services.npl3_spawn import project_world
    from app.services.npl3_mechanism import player
    from app.services.state_transition import resolve_npc_presence
    entries=configurations(world,state)
    societies=[(e,s,fp) for e,s,_,fp in entries.values() if s.society]
    if not societies:
        return {"regions":{},"outside":0,"total":0}
    regions={}
    for e,s,fp in societies:
        p=_pool(state,e,s,fp)
        regions[s.society.region_id]={"anonymous":sum(p.society.populations.values()),"named":0,"reserved":0,"total":0}
    outside=0
    if any(s.society.named_members for _,s,_ in societies):
        life=life_policies(world)
        projected=project_world(world,state)
        presence={r.character_id:r.location_id for r in resolve_npc_presence(
            projected,state.day_index,state.minute_of_day,state.npc_travel,life_state=state)}
        presence[player(world)]=state.current_location_id
        parents={loc.id:loc.parent_location_id for loc in projected.world_bible.locations}
        def region_for(location):
            seen=set()
            while location and location not in seen:
                if location in regions:
                    return location
                seen.add(location)
                location=parents.get(location)
            return None
        for _,s,_ in societies:
            for member in s.society.named_members:
                actual=_status(world,state,life[member.actor])
                if actual is None:
                    if member.origin=="reserved":
                        regions[s.society.region_id]["reserved"]+=1
                    continue
                if actual["dead"]:
                    continue
                destination=region_for(presence.get(member.actor))
                if destination is None:
                    outside+=1
                else:
                    regions[destination]["named"]+=1
    for values in regions.values():
        values["total"]=values["anonymous"]+values["named"]+values["reserved"]
    return {"regions":regions,"outside":outside,"total":sum(v["total"] for v in regions.values())+outside}


def _settle(world,previous,state,e,spec,account,fp,*,emit,prior,imports,exports,committed,legacy=False,
            migration_in=None,migration_out=None,knowledge_ready=True,credit_drawn=None,
            rights_units=None,rights_issued=0,named_stages=None,project_sources=None,property_entries=None,
            period_override=None,catchup_from=None):
    project_sources={} if project_sources is None else project_sources
    p=_pool(state,e,spec,fp)
    period=_period(spec,state) if period_override is None else period_override
    if (period_override is None and period<=_period(spec,previous) or p.last is not None and period<=p.last.period):
        return
    r=Period(period=period,catchup_from=catchup_from,turn=state.turn_index,opening_cash=p.cash,opening_stock=p.stock,opening_reserve=p.reserve,
             imports=imports,exports=exports,prior_metrics=_metrics(prior[e.ref.id]) if period_override is not None else _metrics(p))
    r.evolution_before=_evolution_metrics(spec,prior[e.ref.id] if period_override is not None else p)
    if spec.adaptive:
        r.adaptive=_adaptive(spec,_metrics(p)[spec.adaptive.metric])
    r.social_reports=_relay_reports(world,previous,e,spec,prior[e.ref.id])
    r.macro=_begin_macro(spec,p,period,prior)
    demand=r.macro.demand if r.macro else _base_demand(spec,p.society)
    p.stock+=sum(t.quantity for t in imports.values())-sum(t.quantity for t in exports.values())
    p.cash+=sum(t.quantity*t.price for t in exports.values())-sum(t.quantity*t.price for t in imports.values())
    # External flows are explicit finite sources; internal markets never mint cash.
    r.external_cash=min(spec.external_cash,spec.cash_capacity-p.cash)
    r.external_stock=min(spec.external_stock,spec.stock_capacity-p.stock)
    p.cash+=r.external_cash
    p.stock+=r.external_stock
    p.external_cash_total+=r.external_cash
    p.external_stock_total+=r.external_stock
    if spec.background:
        b=spec.background
        r.seed_used=min(p.reserve,b.seed_need)
        potential=_harvest(b,r.seed_used,r.macro,uwe.productivity(spec.society,p.society,r.macro.employment_bp if r.macro else 10000) if spec.society else 10000,r.adaptive.production_bp if r.adaptive else 10000)
        r.harvest=uwe.extraction(spec.society,p.society,potential)[0] if spec.society else potential
        available=p.reserve-r.seed_used+r.harvest
        # Preserve next planting stock first, then self-use, then reviewed
        # in-kind fiscal obligations, reserve target, and finally market supply.
        seed_hold=min(available,b.seed_need)
        people=uwe.migrate(spec.society,p.society,migration_in or {},migration_out or {}) if spec.society else None
        need=uwe.need(spec.society,people) if spec.society else b.self_use
        r.household_used=min(need,available-seed_hold)
        r.household_shortfall=need-r.household_used
        available-=r.household_used
        if b.tax:
            t=b.tax
            r.tax_due=_tax_due(t,r.harvest,rights_units or {},rights_issued,r.adaptive.fiscal_bp if r.adaptive else 10000)
            if _eligible(world,previous,state,e,t,{}):
                r.tax_paid=min(r.tax_due,available-seed_hold,100-_goods(state,t.faction,spec))
                if r.tax_paid:
                    _change(state,spec,account,r,t.faction,goods=r.tax_paid)
            available-=r.tax_paid
        p.reserve=min(b.reserve_target,available)
        excess=available-p.reserve
        if spec.society:
            research=uwe.research_budget(spec.society,p.society,excess,source_ready=knowledge_ready)
            k=spec.society.knowledge
            research_cash=0
            if research and k.faction:
                balance=_cash(state,k.faction,spec,account)
                if (balance-k.cash_reserve>=k.cash_per_period and spec.cash_capacity-p.cash>=k.cash_per_period
                        and _permitted_quantity(world,previous,state,e,k,k.cash_per_period,spec.cash_attribute)==k.cash_per_period):
                    research_cash=k.cash_per_period
                    _change(state,spec,account,r,k.faction,cash=-research_cash)
                    p.cash+=research_cash
                else:
                    research=0
            project_spending={}
            extra=0
            for project in sorted(spec.society.projects,key=lambda p:p.key):
                amount=uwe.project_budget(spec.society,p.society,project,excess-research-extra,source_ready=project_sources.get(project.key,True))
                if not amount:
                    continue
                paid_project=0
                if project.faction:
                    if project.strategic_goal and not any(g.character_id==project.actor and g.goal_id==project.strategic_goal and g.status=="active" for g in state.npc_goals):
                        continue
                    if project.social_cohort and not any(o["market"]==e.ref.id and o["cohort"]==project.social_cohort and o["benefit"] for o in social_observations(world,previous,project.actor,project.faction,"research")):
                        continue
                    balance=_cash(state,project.faction,spec,account)
                    if not (balance-project.cash_reserve>=project.cash_per_period
                            and spec.cash_capacity-p.cash>=project.cash_per_period
                            and _permitted_quantity(world,previous,state,e,project,project.cash_per_period,spec.cash_attribute)==project.cash_per_period):
                        continue
                    paid_project=project.cash_per_period
                    _change(state,spec,account,r,project.faction,cash=-paid_project)
                    p.cash+=paid_project
                project_spending[project.key]=uwe.ResearchSpend(materials=amount,cash=paid_project)
                extra+=amount
            investment=uwe.investment_budget(spec.society,p.society,excess-research-extra)
            d=spec.society.development
            paid=0
            if investment and _eligible(world,previous,state,e,d,{}):
                balance=_cash(state,d.faction,spec,account)
                if (balance-d.cash_reserve>=d.cash_per_stage and spec.cash_capacity-p.cash>=d.cash_per_stage
                        and _permitted_quantity(world,previous,state,e,d,d.cash_per_stage,spec.cash_attribute)==d.cash_per_stage):
                    paid=d.cash_per_stage
                    _change(state,spec,account,r,d.faction,cash=-paid)
                    p.cash+=paid
            if not paid:
                investment=0
            p.society,r.evolution=uwe.evolve(spec.society,p.society,consumed=r.household_used,research_used=research,
                inbound=migration_in,outbound=migration_out,source_ready=knowledge_ready,
                rights_units=rights_units,rights_issued=rights_issued,harvest_potential=potential,
                investment_cash=paid,investment_materials=investment,turn_index=state.turn_index,
                named_stages=named_stages,research_cash=research_cash,project_spending=project_spending,project_sources=project_sources)
            excess-=research+extra+investment
        r.surplus=min(excess,spec.stock_capacity-p.stock)
        # Explicit recorded overflow; never silently create a second stock.
        r.overflow=excess-r.surplus
        p.stock+=r.surplus

    # Reviewed one-off credit draw and due installments. Use the same real
    # accounts, permission gates and exact reversible change receipt as trade.
    if spec.credit:
        loan=spec.credit
        credit_drawn=set() if credit_drawn is None else credit_drawn
        disclosed=[prior[key].credit for key in loan.disclosed_sources]
        approved=(sum(c.balance for c in disclosed)<=loan.max_disclosed_debt
                  and sum(c.missed_periods for c in disclosed)<=loan.max_disclosed_missed
                  and loan.faction not in credit_drawn)
        due=uwe.credit_due(loan,p.credit,period)
        property_offset=0
        property_ready=True
        if loan.property_pledge:
            from app.services.urs_transactions import _read
            pledge=loan.property_pledge
            rights=property_entries[pledge.pool][1]
            term=rights.terms[pledge.enforcement_term]
            journal=_read(world,state)[2][pledge.pool]
            settled=any(x.term==pledge.enforcement_term and x.settled for x in journal)
            property_ready=not settled and sum(h.units for h in rights.holders if h.holder==term.source)>=term.units
            if settled and not p.credit.property_realized:
                property_offset=pledge.value
                due=max(0,due-property_offset)
        draw=paid=setoff=released=offset=0
        if _eligible(world,previous,state,e,loan,{}):
            balance=_cash(state,loan.faction,spec,account)
            if due:
                if spec.obligation and spec.obligation.net_credit:
                    _,reciprocal=uwe.obligation_due(spec.obligation,p.obligation,period)
                    offset=min(due,reciprocal,spec.obligation.payment_limit)
                paid=min(due-offset,balance,spec.cash_capacity-p.cash)
                paid=_permitted_quantity(world,previous,state,e,loan,paid,spec.cash_attribute) if paid else 0
            elif (approved and property_ready and p.credit.draw_period is None and balance<loan.draw_below_cash
                    and p.cash>=loan.principal and balance>=loan.cash_pledge
                    and account.maximum-balance>=loan.principal-loan.cash_pledge
                    and (not loan.cash_pledge or _permitted_quantity(world,previous,state,e,loan,loan.cash_pledge,spec.cash_attribute)==loan.cash_pledge)):
                draw=loan.principal
                credit_drawn.add(loan.faction)
        pledged=loan.cash_pledge if draw else 0
        if draw or paid:
            _change(state,spec,account,r,loan.faction,cash=draw-paid-pledged)
            p.cash+=paid-draw
        # Only pre-deposited cash is available under the reviewed disposition mandate.
        # No debit of a borrower's other assets after a missed payment.
        if due and p.credit.missed_periods+int(paid+offset<due)>=loan.enforce_after_misses:
            setoff=min(p.credit.escrow,p.credit.balance-paid-offset-property_offset,spec.cash_capacity-p.cash)
            p.cash+=setoff
        if not draw and p.credit.balance-paid-setoff-offset-property_offset==0 and p.credit.escrow>setoff:
            released=min(p.credit.escrow-setoff,account.maximum-_cash(state,loan.faction,spec,account))
            if released:
                _change(state,spec,account,r,loan.faction,cash=released)
        p.credit,r.credit=uwe.credit_result(loan,p.credit,period,draw=draw,paid=paid,setoff=setoff,released=released,mutual_offset=offset,property_offset=property_offset)

    # Reviewed fixed-term obligations accrue even across skipped boundaries.
    # Only a real, authorized transfer reduces the outstanding balance.
    def settle_contract(o,cursor):
        _,due=uwe.obligation_due(o,cursor,period)
        offset=r.credit.mutual_offset if o.net_credit else 0
        paid=0
        if due>offset and _eligible(world,previous,state,e,o,{}):
            outward=o.direction=="faction_to_market"
            cash_unit=o.unit=="cash"
            balance=_cash(state,o.faction,spec,account) if cash_unit else _goods(state,o.faction,spec)
            pool_amount=p.cash if cash_unit else p.stock
            pool_capacity=spec.cash_capacity if cash_unit else spec.stock_capacity
            party_capacity=account.maximum if cash_unit else 100
            source=balance if outward else pool_amount
            capacity=pool_capacity-pool_amount if outward else party_capacity-balance
            reserve=o.cash_reserve
            if outward and not cash_unit:
                reserve=max(reserve,_standing_order_reservations(world,state,o.faction,spec.resource))
            paid=min(due-offset,o.payment_limit-offset,max(0,source-reserve),capacity)
            if paid and outward:
                paid=_permitted_quantity(world,previous,state,e,o,paid,spec.cash_attribute if cash_unit else spec.resource)
            if paid:
                delta=-paid if outward else paid
                if cash_unit:
                    _change(state,spec,account,r,o.faction,cash=delta)
                    p.cash-=delta
                else:
                    _change(state,spec,account,r,o.faction,goods=delta)
                    p.stock-=delta
        return uwe.obligation_result(o,cursor,period,paid=paid,mutual_offset=offset)
    if spec.obligation:
        p.obligation,r.obligation=settle_contract(spec.obligation,p.obligation)
    for key,o in sorted(spec.obligations.items()):
        p.obligations[key],r.obligations[key]=settle_contract(o,p.obligations[key])

    # Fixed/aggregate or balance-proportional standing transfers (payroll,
    # rent, levy, subsidy). Partial payment is explicit in the period summary.
    income_ids={g.income_faction:g.id for g in spec.society.cohorts if g.income_faction} if spec.society else {}
    income={key:0 for key in income_ids.values()}
    for f in sorted(spec.cash_flows,key=lambda x:x.faction):
        if f.entitlement_pool:
            policy=property_entries[f.entitlement_pool][1]
            units=sum(h.units for h in policy.holders if h.holder.storage_key=="faction:"+f.faction)
            r.entitlements[f.faction]=EntitlementBasis(units=units,issued=policy.issued_units)
        if f.relief_cohort and not any(o["market"]==e.ref.id and o["cohort"]==f.relief_cohort and o["benefit"] for o in social_observations(world,previous,f.actor,f.faction,"relief")):
            continue
        if not _eligible(world,previous,state,e,f,{}):
            continue
        balance=_cash(state,f.faction,spec,account)
        outward=f.direction=="faction_to_market"
        source=balance if outward else p.cash
        due=f.amount*f.units if f.amount else min(MAX_AMOUNT,source*f.rate_bp//10000)
        if f.entitlement_pool:
            fraction=r.entitlements[f.faction]
            due=due*fraction.units//fraction.issued
        if f.employment_scaled:
            due=due*r.macro.employment_bp//10000
            r.macro.payroll_due+=due
        r.cash_due+=due
        n=min(due,source,spec.cash_capacity-p.cash if outward else account.maximum-balance)
        if not n:
            continue
        if outward:
            n=_permitted_quantity(world,previous,state,e,f,n,spec.cash_attribute)
            if not n:
                continue
        delta=-n if outward else n
        _change(state,spec,account,r,f.faction,cash=delta)
        p.cash-=delta
        r.cash_paid+=n
        if not outward and f.faction in income_ids:
            income[income_ids[f.faction]]=n
        if f.employment_scaled:
            r.macro.payroll_paid+=n

    if r.evolution and income:
        p.society=p.society.model_copy(update={"income":income})
        r.evolution=r.evolution.model_copy(update={"income":income})
        uwe.validate(spec.society,p.society)

    # Determine offers and bids from the actual remaining accounts and stock.
    # All quantities are small canonical inventory quanta, not NPC count.
    candidates={t.faction:_representatives(world,previous,state,e,t,committed) for t in spec.traders}
    eligible=[t for t in spec.traders if candidates[t.faction]]
    offers={}
    wanted={}
    for t in eligible:
        stock=_goods(state,t.faction,spec)
        if t.side=="sell":
            offers[t.faction]=min(t.quantity,max(0,stock-max(t.stock_target,
                    _standing_order_reservations(world,state,t.faction,spec.resource))))
        else:
            wanted[t.faction]=min(t.quantity,max(0,t.stock_target-stock))
    # Exact integer, bounded supply/demand reference quote (not arbitrary floats).
    # Reference-price effective demand uses actual existing cash and stock.
    # The clearing pass below rechecks affordability at the new quote.
    owned=min(demand,p.stock)
    funded=min(demand-owned,p.cash//spec.base_price)
    r.quote_demand=owned+funded+sum(min(n,_cash(state,fid,spec,account)//spec.base_price)
                                    for fid,n in wanted.items())
    r.quote_supply=p.stock+sum(offers.values())
    p.price=_quote(spec,r.quote_demand,r.quote_supply)
    sellers={}
    buyers={}
    chosen={}
    selected=set(committed)
    for t in sorted(eligible,key=lambda x:x.faction):
        choices=[b for b in candidates[t.faction] if b.unit_value is None or b.actor not in selected]
        balance=_cash(state,t.faction,spec,account)
        if t.side=="sell" and p.price>=t.limit_price:
            n=min(offers[t.faction],(account.maximum-balance)//p.price)
            b,n=_choose(world,previous,state,e,choices,n,spec.resource,p.price,"sell",legacy=legacy)
            if n:
                sellers[t.faction]=n
                chosen[t.faction]=b
                if b.unit_value is not None:
                    selected.add(b.actor)
        elif t.side=="buy" and p.price<=t.limit_price:
            n=min(wanted[t.faction],balance//p.price)
            b,n=_choose(world,previous,state,e,choices,n,spec.cash_attribute,p.price,"buy",legacy=legacy)
            if n:
                buyers[t.faction]=n
                chosen[t.faction]=b
                if b.unit_value is not None:
                    selected.add(b.actor)
    r.offered=sum(sellers.values())
    # Batch purchase: pay only for actual goods; shared finite cash and demand
    # are allocated once, not independently promised to every seller.
    capacity=min(max(0,demand+sum(buyers.values())-p.stock),
                 p.cash//p.price,spec.stock_capacity-p.stock)
    for fid,n in _shares(capacity,sellers).items():
        _change(state,spec,account,r,fid,goods=-n,cash=n*p.price)
        p.cash-=n*p.price
        p.stock+=n
        r.bought+=n
        _credit_trade(world,state,p,r,chosen[fid],n)
    # A background consumer uses actual stock first. Remaining goods can be
    # bought by real organizations; unmet demand never becomes a free sale.
    r.consumed=min(demand,p.stock)
    r.unmet=demand-r.consumed
    p.stock-=r.consumed
    capacity=min(p.stock,(spec.cash_capacity-p.cash)//p.price)
    for fid,n in _shares(capacity,buyers).items():
        _change(state,spec,account,r,fid,goods=n,cash=-n*p.price)
        p.stock-=n
        p.cash+=n*p.price
        r.sold+=n
        _credit_trade(world,state,p,r,chosen[fid],n)
    committed.update(r.trades[t.faction].actor for t in spec.traders if t.unit_value is not None and t.faction in r.trades)
    _end_macro(spec,p,r)
    p.last=r
    _store(state,e,p)
    if emit:
        eid=_event_id(world,e,period)
        if any(ev.id==eid for ev in state.events):
            raise ValueError("duplicate market period")
        actors=_audience(spec,p)
        append_receipt(state,WorldEventRecord(id=eid,turn_index=state.turn_index,event_type="story_event",
            summary=(f"{e.name}：参考价{p.price}，市场购入{r.bought}、售出{r.sold}、消费缺口{r.unmet}，"
                     f"自用缺口{r.household_shortfall}。" + (f"条件政策：{'启用' if r.adaptive.active else '常态'}，生产系数{r.adaptive.production_bp/100:.0f}%，税费系数{r.adaptive.fiscal_bp/100:.0f}%。" if r.adaptive else "") + (f"本次补算周期{r.catchup_from}–{r.period}，待结算{_period(spec,state)-r.period}期。" if r.catchup_from is not None else "") + (f"经济状态：{p.macro.phase}，就业指数{p.macro.employment_bp/100:.0f}%。" if p.macro else ""))[:500],
            actor_ref=e.ref,source_action_id=eid,known_by_character_ids=actors,
            day_index=state.day_index,minute_of_day=state.minute_of_day,world_time=state.world_time))
        for report in r.social_reports:
            append_receipt(state,_relay_event(world,state,e,period,report))


def _due_periods(spec,previous,state,p):
    latest=_period(spec,state)
    if spec.catchup_limit>1:
        if p.last and p.last.turn==state.turn_index:
            return range(0)
        first=(p.last.period if p.last else 0)+1
        return range(first,min(latest,first+spec.catchup_limit-1)+1)
    if latest>_period(spec,previous) and (p.last is None or p.last.period<latest):
        return range(latest,latest+1)
    return range(0)


def candidate_state(world,previous,state,*,emit=True,legacy=False):
    # Legacy markets settle the latest crossing once. Isolated aggregate
    # markets may process at most four oldest pending periods per turn.
    if state.turn_index!=previous.turn_index+1 or clock(state)<=clock(previous):
        return state
    entries=configurations(world,state)
    if not entries:
        return state
    prior={key:_pool(state,e,s,fp) for key,(e,s,_,fp) in entries.items()}
    schedules={key:_due_periods(s,previous,state,prior[key]) for key,(_,s,_,_) in entries.items()}
    due={key for key,periods in schedules.items() if periods}
    if not due:
        return state
    inbound,outbound=_route_plan(entries,prior,due)
    migration_in,migration_out=_migration_plan(entries,prior,due)
    result=state.model_copy(deep=True)
    from app.services.oae2_opportunity import active_actors
    committed=active_actors(state)|{p.character_id for p in state.npc_plans if p.status in {"active","paused"}}
    committed.update(a for ev in state.events if ev.turn_index==state.turn_index
        and ev.event_type in {"npc_action","npc_interaction","rule_action","faction_action"}
        for a in ev.participant_character_ids)
    credit_drawn=set()
    life_entries={}
    if any(entries[key][1].society and entries[key][1].society.named_members for key in due):
        from app.services.npl3_life import policies as life_policies
        life_entries=life_policies(world)
    rights_entries={}
    if any((entries[key][1].society and entries[key][1].society.ration) or
           (entries[key][1].credit and entries[key][1].credit.property_pledge) or
           any(f.entitlement_pool for f in entries[key][1].cash_flows) for key in due):
        from app.services.urs_rights import current_entries
        rights_entries=current_entries(world,state)
    # Also avoid double attribution to the same autonomous representative
    # within a market. Non-autonomous standing agreements retain E01 behavior.
    for key in sorted(due):
        e,s,account,fp=entries[key]
        if s.catchup_limit>1:
            periods=schedules[key]
            for period in periods:
                final=period==periods[-1]
                _settle(world,previous,result,e,s,account,fp,emit=emit and final,prior=prior,
                        imports={},exports={},committed=committed,legacy=legacy,
                        credit_drawn=credit_drawn,period_override=period,catchup_from=periods[0])
            continue
        k=s.society.knowledge if s.society else None
        def source_ready(project):
            if not project or not project.source_market:
                return True
            return uwe.mastery_turn(entries[project.source_market][1].society,
                                    prior[project.source_market].society,project.key) is not None
        knowledge_ready=source_ready(k)
        project_sources={project.key:source_ready(project) for project in s.society.projects if project.source_market} if s.society else {}
        units={}
        issued=0
        if s.society and s.society.ration:
            rights=rights_entries[s.society.ration.rights_pool][1]
            issued=rights.issued_units
            holders={h.holder.id:h.units for h in rights.holders if h.holder.kind=="faction"}
            units={g.id:holders.get(g.holder_faction,0) for g in s.society.cohorts}
        _settle(world,previous,result,e,s,account,fp,emit=emit,prior=prior,
                imports=inbound[key],exports=outbound[key],committed=committed,legacy=legacy,
                migration_in=migration_in[key],migration_out=migration_out[key],knowledge_ready=knowledge_ready,
                credit_drawn=credit_drawn,rights_units=units,rights_issued=issued,
                named_stages=_named_stages(world,state,s.society,life_entries) if s.society and s.society.named_members else None,
                project_sources=project_sources,property_entries=rights_entries)
    return result


def _reverse_settlement(world,before,after):
    """Recover the detached pre-market accounts and pools from exact receipts."""

    entries=configurations(world,after)
    if not entries:
        return after, {}, {}, []
    old={k:_pool(before,e,s,fp) for k,(e,s,_,fp) in entries.items()}
    new={k:_pool(after,e,s,fp) for k,(e,s,_,fp) in entries.items()}
    changed=[k for k in sorted(entries) if old[k]!=new[k]]
    if not changed:
        return after, entries, new, []
    reconstructed=after.model_copy(deep=True)
    for k in reversed(changed):
        e,s,account,fp=entries[k]
        r=new[k].last
        periods=_due_periods(s,before,after,old[k])
        if (r is None or r.turn!=after.turn_index or not periods or r.period!=periods[-1]
                or s.catchup_limit>1 and r.catchup_from!=periods[0]):
            raise ValueError("market cursor cannot be rewritten")
        for fid,delta in r.changes.items():
            if delta.goods:
                row=_row(reconstructed,fid)
                n=_goods(reconstructed,fid,s)-delta.goods
                if not 0<=n<=100:
                    raise ValueError("market replay inventory")
                row.resource_levels[s.resource]=n
            if delta.cash:
                reconstructed.entity_attributes["faction:"+fid][s.cash_attribute]=checked_integer_add(
                    account,_cash(reconstructed,fid,s,account),-delta.cash)
        _store(reconstructed,e,old[k])
    return reconstructed, entries, new, changed


def validate_continuation(world,before,after,*,legacy=False):
    """Recompute every changed market against its actual pre-market accounts."""
    reconstructed,entries,new,changed=_reverse_settlement(world,before,after)
    if not changed:
        return
    replay=candidate_state(world,before,reconstructed,emit=False,legacy=legacy)
    if (any(_pool(replay,e,s,fp)!=new[k] for k,(e,s,_,fp) in entries.items())
            or replay.entity_attributes!=after.entity_attributes
            or {r.faction_id:r.resource_levels for r in replay.faction_states}
                !={r.faction_id:r.resource_levels for r in after.faction_states}):
        raise ValueError("market continuation fails exact settlement replay")


def before_market_for_rights(world,before,after):
    """WSI01: URS may settle before AME on a normal accepted turn.

    The caller must independently validate AME continuation. Remove only its
    verified current receipts. Restore genuine prior events for detached
    replay only; the scheduler requires equality with the actual intermediate.
    """
    from app.services.urs_foundation import entries as formations
    has_rights_event=any(e.turn_index==after.turn_index and e.id.startswith("urs-")
                         for e in after.events)
    # A founding transfer is also an institutional cash writer, even if
    # its actual receipt belongs to D01 rather than the URS namespace.
    has_formation=set(formations(world,before))!=set(formations(world,after))
    if not has_rights_event and not has_formation:
        return after
    reconstructed,entries,new,changed=_reverse_settlement(world,before,after)
    if not changed:
        return after
    from app.services.state_transition import MAX_WORLD_EVENTS
    ids={_event_id(world,entries[k][0],new[k].last.period) for k in changed}
    ids.update(_relay_id(world,entries[k][0],new[k].last.period,r) for k in changed for r in new[k].last.social_reports)
    present={e.id for e in reconstructed.events if e.turn_index==after.turn_index}
    if not ids<=present:
        raise ValueError("joint settlement lacks current market receipts")
    reconstructed.events=[e for e in reconstructed.events if e.id not in ids]
    if len(after.events)==MAX_WORLD_EVENTS:
        retained={e.id for e in reconstructed.events}
        missing=[e for e in before.events if e.id not in retained]
        restored=missing[-min(len(ids),len(missing)):] if missing else []
        order={e.id:i for i,e in enumerate(before.events)}
        old=[e for e in reconstructed.events if e.id in order]
        current=[e for e in reconstructed.events if e.id not in order]
        reconstructed.events=sorted(old+[e.model_copy(deep=True) for e in restored],
                                    key=lambda e:order[e.id])+current
        if len(reconstructed.events)>MAX_WORLD_EVENTS:
            raise ValueError("invalid reconstructed evidence capacity")
        check=candidate_state(world,before,reconstructed,emit=True)
        if check.events!=after.events:
            raise ValueError("joint market receipt retention does not replay")
    return reconstructed


class MarketTradeReadback(DomainModel):
    """Read-only facts of a retained, native, individually known fill."""

    event_id: StrictStr
    turn: StrictInt
    market_id: StrictStr
    market_name: StrictStr
    faction_id: StrictStr
    actor_id: StrictStr
    side: Literal["sell","buy"]
    quantity: StrictInt = Field(ge=1,le=100)
    unit_price: StrictInt = Field(ge=1,le=10**7)
    settled_gross_cash: StrictInt = Field(ge=1,le=MAX_AMOUNT)
    faction_trade_cash_delta: StrictInt
    cash_attribute: StrictStr
    cash_unit: StrictStr | None
    net_evaluation: StrictInt | None
    points: StrictInt
    known_by_character_ids: list[StrictStr]


def _trade_readback(world,e,s,p,event,fid,trade,viewer):
    if (event is None or event.actor_ref!=e.ref or event.turn_index!=p.last.turn
            or event.source_action_id!=event.id or event.event_type!="story_event"):
        return None
    audience=sorted(set(trade.audience)&set(event.known_by_character_ids))
    if not audience or (viewer is not None and viewer not in audience):
        return None
    binding=next((t for t in s.traders if t.faction==fid and t.side==trade.side
                  and trade.actor in {t.actor,*t.alternates}),None)
    if binding is None or s.cash_attribute is None:
        return None
    # In the exact native clearing loop, each faction receives or pays
    # quantity * the retained period price. Do not use the full period cash
    # delta: it can also contain credit, tax, and research/other spending.
    cash=trade.quantity*p.price
    account=_account(world,s)
    return MarketTradeReadback(event_id=event.id,turn=event.turn_index,market_id=e.ref.id,
        market_name=e.name,faction_id=fid,actor_id=trade.actor,side=trade.side,
        quantity=trade.quantity,unit_price=p.price,settled_gross_cash=cash,
        faction_trade_cash_delta=cash if trade.side=="sell" else -cash,
        cash_attribute=s.cash_attribute,cash_unit=account.unit if account is not None else None,
        net_evaluation=trade.net if binding.unit_value is not None else None,points=trade.points,
        known_by_character_ids=audience)


def known_market_trades(world,state,viewer=None):
    """Director-only aggregate or per-viewer settlement facts, never an authority grant."""
    from app.services.actor_evidence import eligible_retained_events
    retained={e.id:e for e in eligible_retained_events(state)}
    rows=[]
    for key,(e,s,_,fp) in sorted(configurations(world,state).items()):
        try:
            p=_pool(state,e,s,fp)
        except (ValueError,TypeError,KeyError,AttributeError):
            continue
        if p.last is None:
            continue
        event=retained.get(_event_id(world,e,p.last.period))
        for fid,trade in sorted(p.last.trades.items()):
            row=_trade_readback(world,e,s,p,event,fid,trade,viewer)
            if row is not None:
                rows.append(row)
    return sorted(rows,key=lambda row:(-row.turn,row.market_id,row.faction_id))[:16]


def known_trade_reports(world,state,viewer=None):
    """Existing report consumers receive a nullable evaluation, never zero for unknown."""
    return [{**r.model_dump(mode="json"),"net":r.net_evaluation}
            for r in known_market_trades(world,state,viewer)]


def organization_markets(world,state,faction,viewer):
    from app.services.oae_organization import organization_roster, permitted
    members,_=organization_roster(world,state,faction)
    if viewer not in members or not permitted(world,state,faction,viewer,"internal_reform"):
        return []
    from app.services.actor_evidence import eligible_retained_events
    retained={event.id:event for event in eligible_retained_events(state)}
    out=[]
    for e,s,_,fp in configurations(world,state).values():
        if faction not in {t.faction for t in s.traders}|{f.faction for f in s.cash_flows}|(
                {s.background.tax.faction} if s.background and s.background.tax else set()):
            continue
        p=_pool(state,e,s,fp)
        trade=p.last.trades.get(faction) if p.last else None
        report=(_trade_readback(world,e,s,p,retained.get(_event_id(world,e,p.last.period)),faction,trade,viewer)
                if trade is not None else None)
        # A manager sees public market quote for its own reviewed connection.
        # Individual credit and trade details still require their known report.
        out.append({"id":e.ref.id,"name":e.name,"resource":s.resource,"price":p.price,
            "unmet":p.last.unmet if p.last else 0,"employment_bp":p.macro.employment_bp if p.macro else 10000,
            "phase":p.macro.phase if p.macro else None,
            "own_trade":{**report.model_dump(mode="json"),"actor":trade.actor,"net":report.net_evaluation,
                         "audience":report.known_by_character_ids} if report is not None else None})
    return out


def uses_evolution(spec):
    return bool(spec.society or spec.credit or spec.obligation or spec.obligations
                or spec.adaptive or spec.catchup_limit>1)


def evolution_panel(world,state,viewer):
    """Bounded player projection, derived only from the same authorized metric reads.

    No private balance, hidden individual report, or unreviewed configuration.
    A known relay remains a subjective event, never a numerical truth grant.
    """
    if not viewer:
        return []
    rows=[]
    for key,entry in sorted(configurations(world,state).items()):
        e,s,_,fp=entry
        if not uses_evolution(s):
            continue
        p=_pool(state,e,s,fp)
        facts={}
        for name in sorted(metric_keys(s)):
            try:
                facts[name]=_metric(world,state,viewer,entry,name,pool=p)
            except (ValueError,KeyError,StopIteration):
                continue
        if not facts:
            continue
        rows.append({"id":key,"name":e.name,"resource":s.resource,"facts":facts,
                     "period":p.last.period if p.last else 0,
                     "pending_periods":max(0,_period(s,state)-(p.last.period if p.last else 0))
                         if s.catchup_limit>1 else 0})
    return rows


def visible_notices(world,state):
    from app.services.oae2_lifecycle import _player
    player=_player(world)
    return [e.summary for e in state.events if e.id.startswith("ame-period-")
            and e.turn_index==state.turn_index and player in e.known_by_character_ids]
