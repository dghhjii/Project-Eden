"""AME E01/E02: reviewed aggregate markets, spot settlement and self-use.

One market entity represents one commodity in one economic region. It owns
only its background pool, not any organization account or inventory. All
organization effects use the existing FactionState and F2 integer accounts.
No extra clock, provider, population agents, database or arbitrary code.
"""
from __future__ import annotations

from typing import Literal
from pydantic import Field, StrictInt, StrictStr, model_validator
from app.domain.entities import DomainModel, EntityState, EntityRef, ComponentInstance
from app.schemas import WorldEventRecord
from app.services.oae_operations import clock, digest, append_receipt, pause_key
from app.services.ure_allocation import AllocationClaim, AllocationRequest, resolve_allocation, FORMULA_VERSION
from app.services.ure_math import Quantity
from app.services.rule_engine import checked_integer_add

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


class CashFlow(DomainModel):
    faction: StrictStr = Field(pattern=r"^[A-Za-z0-9_-]{1,54}$")
    actor: StrictStr = Field(min_length=1, max_length=64)
    direction: Literal["faction_to_market", "market_to_faction"]
    amount: StrictInt = Field(default=0, ge=0, le=MAX_AMOUNT)
    units: StrictInt = Field(default=1, ge=1, le=MAX_AMOUNT)
    rate_bp: StrictInt = Field(default=0, ge=0, le=10000)

    @model_validator(mode="after")
    def fixed_or_rate(self):
        if (self.amount > 0) == (self.rate_bp > 0) or self.amount*self.units > MAX_AMOUNT or (self.rate_bp and self.units != 1):
            raise ValueError("cash flow requires bounded fixed or balance-proportion rule")
        return self


class Tax(DomainModel):
    faction: StrictStr = Field(pattern=r"^[A-Za-z0-9_-]{1,54}$")
    actor: StrictStr = Field(min_length=1, max_length=64)
    amount: StrictInt = Field(default=0, ge=0, le=MAX_AMOUNT)
    rate_bp: StrictInt = Field(default=0, ge=0, le=10000)

    @model_validator(mode="after")
    def fixed_or_rate(self):
        if (self.amount > 0) == (self.rate_bp > 0):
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


class Market(DomainModel):
    market_type: Literal["internal", "external"] = "internal"
    resource: StrictStr = Field(min_length=1, max_length=64)
    cash_attribute: StrictStr | None = Field(default=None, min_length=1, max_length=64)
    period_minutes: StrictInt = Field(default=1440, ge=15, le=5256000)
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
    cash_flows: list[CashFlow] = Field(default_factory=list, max_length=MAX_PARTIES)
    background: Background | None = None

    @model_validator(mode="after")
    def limits(self):
        if (not self.min_price <= self.base_price <= self.max_price
                or self.initial_cash > self.cash_capacity or self.initial_stock > self.stock_capacity
                or self.market_type == "internal" and (self.external_cash or self.external_stock)
                or (self.traders or self.cash_flows) and self.cash_attribute is None
                or len({x.faction for x in self.traders}) != len(self.traders)
                or len({x.faction for x in self.cash_flows}) != len(self.cash_flows)):
            raise ValueError("invalid reviewed market boundaries")
        return self


class Change(DomainModel):
    goods: StrictInt = Field(default=0, ge=-100, le=100)
    cash: StrictInt = Field(default=0, ge=-2*MAX_AMOUNT, le=2*MAX_AMOUNT)


class Period(DomainModel):
    period: StrictInt = Field(ge=1)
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


class Pool(DomainModel):
    fingerprint: StrictStr = Field(pattern=r"^[0-9a-f]{64}$")
    cash: StrictInt = Field(ge=0, le=MAX_AMOUNT)
    stock: StrictInt = Field(ge=0, le=MAX_AMOUNT)
    reserve: StrictInt = Field(ge=0, le=MAX_AMOUNT)
    price: StrictInt = Field(ge=1, le=10**7)
    external_cash_total: StrictInt = Field(default=0, ge=0, le=10**18)
    external_stock_total: StrictInt = Field(default=0, ge=0, le=10**18)
    last: Period | None = None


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


def configurations(world):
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
    for e in entities:
        if (e.ref.kind != KIND or set(e.components) != {CONFIG} or e.attribute_schema
                or e.components[CONFIG].schema_version != 1 or e.ref.id in result
                or e.provenance.source_kind != "creative_addition" or not e.provenance.note.strip()
                or len(e.ref.id) > 64):
            raise ValueError("market must be a reviewed native extension")
        spec = Market.model_validate(e.components[CONFIG].data)
        account = _account(world, spec)
        tax = spec.background.tax if spec.background else None
        bindings = [*spec.traders, *spec.cash_flows, *([tax] if tax else [])]
        for b in bindings:
            if b.faction not in factions or b.faction not in orgs or b.actor not in people:
                raise ValueError("unknown reviewed market participant")
            person = people[b.actor]
            if (person.name == world.protagonist_name or person.simulation_tier == "background"
                    or b.faction not in person.faction_ids):
                raise ValueError("market standing representative must be a named non-player member")
            if not isinstance(b, CashFlow) and spec.resource not in factions[b.faction].resources:
                raise ValueError("market resource not in canonical faction inventory")
        # The account schema participates in the binding, just as in NPL3 orders.
        fp = digest([e.model_dump(mode="json"), account.model_dump(mode="json") if account else None])
        result[e.ref.id] = (e, spec, account, fp)
    return result


def _initial(spec, fp):
    return Pool(fingerprint=fp, cash=spec.initial_cash, stock=spec.initial_stock,
                reserve=spec.background.initial_reserve if spec.background else 0, price=spec.base_price)


def _store(state, entity, pool):
    row = EntityState(ref=entity.ref, components={STATE:ComponentInstance(type_id=STATE,data=pool.model_dump(mode="json"))})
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
    tax=spec.background.tax if spec.background else None
    parties={x.faction for x in [*spec.traders,*spec.cash_flows,*([tax] if tax else [])]}
    if (r.period>_period(spec,state) or r.turn>state.turn_index
            or not set(r.changes)<=parties or r.external_cash>spec.external_cash or r.external_stock>spec.external_stock
            or p.external_cash_total<r.external_cash or p.external_stock_total<r.external_stock
            or spec.market_type=="internal" and (p.external_cash_total or p.external_stock_total)
            or r.cash_paid>r.cash_due or r.tax_paid>r.tax_due
            or r.bought>r.offered or r.consumed+r.unmet!=spec.demand
            or p.price!=_quote(spec,r.quote_demand,r.quote_supply)
            or p.cash!=r.opening_cash+r.external_cash-sum(c.cash for c in r.changes.values())
            or p.stock!=r.opening_stock+r.external_stock+r.surplus+r.bought-r.sold-r.consumed
            or sum(c.goods for c in r.changes.values())!=r.tax_paid+r.sold-r.bought
            or p.reserve!=r.opening_reserve-r.seed_used+r.harvest-r.household_used-r.tax_paid-r.surplus-r.overflow):
        raise ValueError("market accounting invariant")
    if spec.background:
        b=spec.background
        expected_seed=min(r.opening_reserve,b.seed_need)
        expected_harvest=b.production*expected_seed//b.seed_need if b.seed_need else b.production
        expected_tax=0 if tax is None else tax.amount or expected_harvest*tax.rate_bp//10000
        if (r.seed_used!=expected_seed or r.harvest!=expected_harvest
                or r.household_used+r.household_shortfall!=b.self_use or r.tax_due!=expected_tax):
            raise ValueError("invalid background production or distribution")
    elif any((r.opening_reserve,r.seed_used,r.harvest,r.household_used,r.household_shortfall,r.tax_due,r.tax_paid,r.surplus,r.overflow)):
        raise ValueError("unreviewed background production")
    return p


def validate_snapshot(world,state):
    entries=configurations(world)
    rows=[r for r in state.entity_states if r.ref.kind==KIND or CONFIG in r.components or STATE in r.components]
    if len(rows)!=len(entries) or any(r.ref.kind!=KIND or r.ref.id not in entries for r in rows):
        raise ValueError("unbound market pool")
    for e,spec,_,fp in entries.values():
        p=_pool(state,e,spec,fp)
        if p.last is not None:
            eid=_event_id(world,e,p.last.period)
            hits=[ev for ev in state.events if ev.id==eid]
            if (hits and (len(hits)!=1 or hits[0].actor_ref!=e.ref or hits[0].turn_index!=p.last.turn
                          or hits[0].source_action_id!=eid or hits[0].event_type!="story_event")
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
    people={c.id:c for c in world.world_bible.characters}
    person=people.get(binding.actor)
    return (person is not None and person.name!=world.protagonist_name
            and person.simulation_tier!="background" and binding.faction in policies(world)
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


def _settle(world,previous,state,e,spec,account,fp,*,emit):
    p=_pool(state,e,spec,fp)
    period=_period(spec,state)
    if period<=_period(spec,previous) or p.last is not None and period<=p.last.period:
        return
    r=Period(period=period,turn=state.turn_index,opening_cash=p.cash,opening_stock=p.stock,opening_reserve=p.reserve)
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
        r.harvest=b.production*r.seed_used//b.seed_need if b.seed_need else b.production
        available=p.reserve-r.seed_used+r.harvest
        # Preserve next planting stock first, then self-use, then reviewed
        # in-kind fiscal obligations, reserve target, and finally market supply.
        seed_hold=min(available,b.seed_need)
        r.household_used=min(b.self_use,available-seed_hold)
        r.household_shortfall=b.self_use-r.household_used
        available-=r.household_used
        if b.tax:
            t=b.tax
            r.tax_due=t.amount or r.harvest*t.rate_bp//10000
            if _eligible(world,previous,state,e,t,{}):
                r.tax_paid=min(r.tax_due,available-seed_hold,100-_goods(state,t.faction,spec))
                if r.tax_paid:
                    _change(state,spec,account,r,t.faction,goods=r.tax_paid)
            available-=r.tax_paid
        p.reserve=min(b.reserve_target,available)
        excess=available-p.reserve
        r.surplus=min(excess,spec.stock_capacity-p.stock)
        # Explicit recorded overflow; never silently create a second stock.
        r.overflow=excess-r.surplus
        p.stock+=r.surplus

    # Fixed/aggregate or balance-proportional standing transfers (payroll,
    # rent, levy, subsidy). Partial payment is explicit in the period summary.
    for f in sorted(spec.cash_flows,key=lambda x:x.faction):
        if not _eligible(world,previous,state,e,f,{}):
            continue
        balance=_cash(state,f.faction,spec,account)
        outward=f.direction=="faction_to_market"
        source=balance if outward else p.cash
        due=f.amount*f.units if f.amount else min(MAX_AMOUNT,source*f.rate_bp//10000)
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

    # Determine offers and bids from the actual remaining accounts and stock.
    # All quantities are small canonical inventory quanta, not NPC count.
    eligible=[t for t in spec.traders if _eligible(world,previous,state,e,t,{})]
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
    owned=min(spec.demand,p.stock)
    funded=min(spec.demand-owned,p.cash//spec.base_price)
    r.quote_demand=owned+funded+sum(min(n,_cash(state,fid,spec,account)//spec.base_price)
                                    for fid,n in wanted.items())
    r.quote_supply=p.stock+sum(offers.values())
    p.price=_quote(spec,r.quote_demand,r.quote_supply)
    sellers={}
    buyers={}
    for t in eligible:
        balance=_cash(state,t.faction,spec,account)
        if t.side=="sell" and p.price>=t.limit_price:
            n=min(offers[t.faction],(account.maximum-balance)//p.price)
            sellers[t.faction]=_permitted_quantity(world,previous,state,e,t,n,spec.resource)
        elif t.side=="buy" and p.price<=t.limit_price:
            n=min(wanted[t.faction],balance//p.price)
            buyers[t.faction]=_permitted_quantity(world,previous,state,e,t,n,spec.cash_attribute,p.price)
    r.offered=sum(sellers.values())
    # Batch purchase: pay only for actual goods; shared finite cash and demand
    # are allocated once, not independently promised to every seller.
    capacity=min(max(0,spec.demand+sum(buyers.values())-p.stock),
                 p.cash//p.price,spec.stock_capacity-p.stock)
    for fid,n in _shares(capacity,sellers).items():
        _change(state,spec,account,r,fid,goods=-n,cash=n*p.price)
        p.cash-=n*p.price
        p.stock+=n
        r.bought+=n
    # A background consumer uses actual stock first. Remaining goods can be
    # bought by real organizations; unmet demand never becomes a free sale.
    r.consumed=min(spec.demand,p.stock)
    r.unmet=spec.demand-r.consumed
    p.stock-=r.consumed
    capacity=min(p.stock,(spec.cash_capacity-p.cash)//p.price)
    for fid,n in _shares(capacity,buyers).items():
        _change(state,spec,account,r,fid,goods=n,cash=-n*p.price)
        p.stock-=n
        p.cash+=n*p.price
        r.sold+=n
    p.last=r
    _store(state,e,p)
    if emit:
        eid=_event_id(world,e,period)
        if any(ev.id==eid for ev in state.events):
            raise ValueError("duplicate market period")
        actors=sorted({b.actor for b in [*spec.traders,*spec.cash_flows,*([spec.background.tax] if spec.background and spec.background.tax else [])]
                       if b.faction in r.changes})
        append_receipt(state,WorldEventRecord(id=eid,turn_index=state.turn_index,event_type="story_event",
            summary=(f"{e.name}：参考价{p.price}，市场购入{r.bought}、售出{r.sold}、消费缺口{r.unmet}，"
                     f"自用缺口{r.household_shortfall}。")[:500],
            actor_ref=e.ref,source_action_id=eid,known_by_character_ids=actors,
            day_index=state.day_index,minute_of_day=state.minute_of_day,world_time=state.world_time))


def candidate_state(world,previous,state,*,emit=True):
    # Exactly the accepted game interval. No catch-up loop proportional to
    # elapsed years: if multiple boundaries were crossed settle the latest once.
    if state.turn_index!=previous.turn_index+1 or clock(state)<=clock(previous):
        return state
    entries=configurations(world)
    if not entries or not any(_period(s,state)>_period(s,previous) for _,s,_,_ in entries.values()):
        return state
    result=state.model_copy(deep=True)
    for e,s,account,fp in sorted(entries.values(),key=lambda x:x[0].ref.id):
        _settle(world,previous,result,e,s,account,fp,emit=emit)
    return result


def validate_continuation(world,before,after):
    """CAS replay from prior pools plus the final canonical party balances.

    AME runs after the other world-state consumers. Reverse its exact latest
    party changes to recover the pre-market candidate; recompute all due
    markets in stable order and compare actual pool and account effects.
    """
    entries=configurations(world)
    if not entries:
        return
    old={k:_pool(before,e,s,fp) for k,(e,s,_,fp) in entries.items()}
    new={k:_pool(after,e,s,fp) for k,(e,s,_,fp) in entries.items()}
    changed=[k for k in sorted(entries) if old[k]!=new[k]]
    if not changed:
        return
    reconstructed=after.model_copy(deep=True)
    for k in reversed(changed):
        e,s,account,fp=entries[k]
        r=new[k].last
        if (r is None or r.turn!=after.turn_index or r.period!=_period(s,after)
                or r.period<=_period(s,before)):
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
    replay=candidate_state(world,before,reconstructed,emit=False)
    if (any(_pool(replay,e,s,fp)!=new[k] for k,(e,s,_,fp) in entries.items())
            or replay.entity_attributes!=after.entity_attributes
            or {r.faction_id:r.resource_levels for r in replay.faction_states}
                !={r.faction_id:r.resource_levels for r in after.faction_states}):
        raise ValueError("market continuation fails exact settlement replay")
