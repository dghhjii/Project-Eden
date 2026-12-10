"""UWE01/02: bounded reviewed population and knowledge on the AME pool.

No extra clock, account, provider or database. The caller settles real
household consumption and research materials before this pure calculation.
Rates are per reviewed market period, not annual rates.
"""
from pydantic import Field, StrictInt, StrictStr, StrictBool, model_validator
from app.domain.entities import DomainModel

MAX_POPULATION = 10**9
BP = 10000


class Cohort(DomainModel):
    id: StrictStr = Field(pattern=r"^[A-Za-z0-9_-]{1,32}$")
    initial: StrictInt = Field(ge=0, le=MAX_POPULATION)
    births_bp: StrictInt = Field(default=0, ge=0, le=BP)
    deaths_bp: StrictInt = Field(default=0, ge=0, le=BP)
    shortage_deaths_bp: StrictInt = Field(default=0, ge=0, le=BP)
    mobility_target: StrictStr | None = None
    mobility_bp: StrictInt = Field(default=0, ge=0, le=BP)


class Knowledge(DomainModel):
    material_per_period: StrictInt = Field(ge=1, le=10**9)
    materials_required: StrictInt = Field(ge=1, le=10**9)
    yield_bonus_bp: StrictInt = Field(ge=0, le=BP)
    key: StrictStr | None = Field(default=None,pattern=r"^[A-Za-z0-9_-]{1,32}$")
    source_market: StrictStr | None = Field(default=None,min_length=1,max_length=64)

    @model_validator(mode="after")
    def source(self):
        if self.source_market is not None and self.key is None:
            raise ValueError("technology transfer requires reviewed knowledge identity")
        return self


class MigrationRoute(DomainModel):
    destination: StrictStr = Field(min_length=1, max_length=64)
    cohort: StrictStr = Field(pattern=r"^[A-Za-z0-9_-]{1,32}$")
    rate_bp: StrictInt = Field(ge=1, le=BP)


class Society(DomainModel):
    region_id: StrictStr = Field(min_length=1, max_length=64)
    cohorts: list[Cohort] = Field(min_length=1, max_length=8)
    carrying_capacity: StrictInt = Field(ge=1, le=MAX_POPULATION)
    # Integer quantity of household goods per population quantum, in bp.
    household_need_bp: StrictInt = Field(ge=1, le=BP)
    knowledge: Knowledge | None = None
    migrations: list[MigrationRoute] = Field(default_factory=list, max_length=4)

    @model_validator(mode="after")
    def bounds(self):
        ids = {g.id for g in self.cohorts}
        if (len(ids) != len(self.cohorts)
                or not 0 < sum(g.initial for g in self.cohorts) <= self.carrying_capacity
                or len({(r.destination,r.cohort) for r in self.migrations})!=len(self.migrations)
                or any(r.cohort not in ids for r in self.migrations)
                or any(g.mobility_target is not None and
                       (g.mobility_target not in ids or g.mobility_target == g.id)
                       or g.mobility_bp and g.mobility_target is None for g in self.cohorts)):
            raise ValueError("invalid reviewed cohort policy")
        return self


class SocietyState(DomainModel):
    populations: dict[StrictStr, StrictInt] = Field(max_length=8)
    research_materials: StrictInt = Field(default=0, ge=0, le=10**9)


class EvolutionReceipt(DomainModel):
    opening: SocietyState
    household_need: StrictInt = Field(ge=0, le=10**9)
    research_used: StrictInt = Field(default=0, ge=0, le=10**9)
    source_ready: StrictBool = True
    births: StrictInt = Field(ge=0, le=MAX_POPULATION)
    deaths: StrictInt = Field(ge=0, le=MAX_POPULATION)
    moved: StrictInt = Field(ge=0, le=MAX_POPULATION)
    inbound: dict[StrictStr, dict[StrictStr, StrictInt]] = Field(default_factory=dict, max_length=8)
    outbound: dict[StrictStr, dict[StrictStr, StrictInt]] = Field(default_factory=dict, max_length=4)


def initial(policy):
    return SocietyState(populations={g.id: g.initial for g in policy.cohorts})


def validate(policy, cursor):
    if (cursor is None or set(cursor.populations) != {g.id for g in policy.cohorts}
            or any(not 0 <= n <= MAX_POPULATION for n in cursor.populations.values())
            or sum(cursor.populations.values()) > policy.carrying_capacity
            or cursor.research_materials > (policy.knowledge.materials_required if policy.knowledge else 0)):
        raise ValueError("invalid society cursor")


def need(policy, cursor):
    validate(policy, cursor)
    return (sum(cursor.populations.values()) * policy.household_need_bp + BP - 1) // BP


def productivity(policy, cursor):
    validate(policy, cursor)
    k = policy.knowledge
    return BP + (k.yield_bonus_bp if k and cursor.research_materials == k.materials_required else 0)


def research_budget(policy, cursor, available, *, source_ready=True):
    validate(policy, cursor)
    k = policy.knowledge
    if not source_ready and (k is None or k.source_market is None):
        raise ValueError("unbound technology source")
    return min(available, k.material_per_period, k.materials_required - cursor.research_materials) if k and source_ready else 0


def migrate(policy, cursor, inbound, outbound):
    validate(policy,cursor)
    values=dict(cursor.populations)
    leaving={key:0 for key in values}
    arriving={key:0 for key in values}
    allowed={(r.destination,r.cohort) for r in policy.migrations}
    for flows, totals, outgoing in ((inbound,arriving,False),(outbound,leaving,True)):
        for market, groups in flows.items():
            if not groups or len(groups)>8:
                raise ValueError("empty or unbounded migration")
            for key,n in groups.items():
                if key not in values or type(n) is not int or not 0<n<=MAX_POPULATION or outgoing and (market,key) not in allowed:
                    raise ValueError("unreviewed population flow")
                totals[key]+=n
    for key in values:
        if leaving[key]>values[key]:
            raise ValueError("migration exceeds opening cohort")
        values[key]+=arriving[key]-leaving[key]
    out=cursor.model_copy(update={"populations":values})
    validate(policy,out)
    return out


def evolve(policy, cursor, *, consumed, research_used, inbound=None, outbound=None, source_ready=True):
    """Simultaneous bounded flows: population conserved except births/deaths."""
    inbound={} if inbound is None else inbound
    outbound={} if outbound is None else outbound
    opening=cursor
    cursor=migrate(policy,cursor,inbound,outbound)
    demand = need(policy, cursor)
    if not 0 <= consumed <= demand or not 0 <= research_used <= research_budget(policy, cursor, 10**9,source_ready=source_ready):
        raise ValueError("unfunded evolution")
    shortage = BP * (demand - consumed) // demand if demand else 0
    survivors = {}
    births = {}
    deaths = 0
    for g in sorted(policy.cohorts, key=lambda x: x.id):
        n = cursor.populations[g.id]
        d = min(n, n * min(BP, g.deaths_bp + g.shortage_deaths_bp * shortage // BP) // BP)
        deaths += d
        survivors[g.id] = n - d
        births[g.id] = (n - d) * g.births_bp * (BP - shortage) // (BP * BP)
    room = policy.carrying_capacity - sum(survivors.values())
    born = 0
    for key in sorted(births):
        add = min(room, births[key])
        room -= add
        born += add
        survivors[key] += add
    closing = dict(survivors)
    moved = 0
    for g in sorted(policy.cohorts, key=lambda x: x.id):
        if g.mobility_target:
            count = survivors[g.id] * g.mobility_bp * shortage // (BP * BP)
            closing[g.id] -= count
            closing[g.mobility_target] += count
            moved += count
    result = SocietyState(populations=closing, research_materials=cursor.research_materials + research_used)
    validate(policy, result)
    receipt = EvolutionReceipt(opening=opening, household_need=demand,
        research_used=research_used, births=born, deaths=deaths, moved=moved,
        inbound=inbound,outbound=outbound,source_ready=source_ready)
    return result, receipt


class CreditPolicy(DomainModel):
    """One explicitly reviewed standing advance; never creates market cash."""
    faction: StrictStr = Field(pattern=r"^[A-Za-z0-9_-]{1,54}$")
    actor: StrictStr = Field(min_length=1, max_length=64)
    principal: StrictInt = Field(ge=1, le=10**8)
    draw_below_cash: StrictInt = Field(ge=1, le=10**9)
    interest_bp: StrictInt = Field(default=0, ge=0, le=BP)
    delay_periods: StrictInt = Field(default=1, ge=1, le=120)
    installment: StrictInt = Field(ge=1, le=10**9)
    disclosed_sources: list[StrictStr] = Field(default_factory=list,max_length=4)
    max_disclosed_debt: StrictInt = Field(default=0,ge=0,le=8*10**8)
    max_disclosed_missed: StrictInt = Field(default=0,ge=0,le=10**12)

    @model_validator(mode="after")
    def disclosure(self):
        if len(set(self.disclosed_sources))!=len(self.disclosed_sources):
            raise ValueError("duplicate credit disclosure")
        return self

    @property
    def total(self):
        return self.principal + self.principal * self.interest_bp // BP


class CreditState(DomainModel):
    draw_period: StrictInt | None = Field(default=None, ge=1)
    balance: StrictInt = Field(default=0, ge=0, le=2*10**8)
    repaid: StrictInt = Field(default=0, ge=0, le=2*10**8)
    missed_periods: StrictInt = Field(default=0, ge=0, le=10**12)


class CreditReceipt(DomainModel):
    opening: CreditState
    draw: StrictInt = Field(default=0, ge=0, le=10**8)
    due: StrictInt = Field(default=0, ge=0, le=2*10**8)
    paid: StrictInt = Field(default=0, ge=0, le=2*10**8)


def validate_credit(policy, cursor, period):
    if cursor is None:
        raise ValueError("missing credit cursor")
    if cursor.draw_period is None:
        if cursor != CreditState():
            raise ValueError("unfunded credit")
    elif (cursor.draw_period > period or cursor.balance + cursor.repaid != policy.total
          or cursor.missed_periods > max(0, period - cursor.draw_period - policy.delay_periods + 1)):
        raise ValueError("invalid credit balance")


def credit_due(policy, cursor, period):
    if cursor.draw_period is None or period < cursor.draw_period + policy.delay_periods:
        return 0
    return min(cursor.balance, policy.installment)


def credit_result(policy, cursor, period, *, draw=0, paid=0):
    validate_credit(policy, cursor, period)
    due = credit_due(policy, cursor, period)
    if (draw not in (0, policy.principal) or draw and cursor.draw_period is not None
            or not 0 <= paid <= due or draw and paid):
        raise ValueError("invalid credit settlement")
    result = cursor.model_copy(update={
        "draw_period": period if draw else cursor.draw_period,
        "balance": policy.total if draw else cursor.balance - paid,
        "repaid": cursor.repaid + paid,
        "missed_periods": cursor.missed_periods + int(paid < due),
    })
    validate_credit(policy, result, period)
    return result, CreditReceipt(opening=cursor, draw=draw, due=due, paid=paid)
