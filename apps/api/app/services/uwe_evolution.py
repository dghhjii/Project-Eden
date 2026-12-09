"""UWE01/02: bounded reviewed population and knowledge on the AME pool.

No extra clock, account, provider or database. The caller settles real
household consumption and research materials before this pure calculation.
Rates are per reviewed market period, not annual rates.
"""
from pydantic import Field, StrictInt, StrictStr, model_validator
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


class Society(DomainModel):
    region_id: StrictStr = Field(min_length=1, max_length=64)
    cohorts: list[Cohort] = Field(min_length=1, max_length=8)
    carrying_capacity: StrictInt = Field(ge=1, le=MAX_POPULATION)
    # Integer quantity of household goods per population quantum, in bp.
    household_need_bp: StrictInt = Field(ge=1, le=BP)
    knowledge: Knowledge | None = None

    @model_validator(mode="after")
    def bounds(self):
        ids = {g.id for g in self.cohorts}
        if (len(ids) != len(self.cohorts)
                or not 0 < sum(g.initial for g in self.cohorts) <= self.carrying_capacity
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
    births: StrictInt = Field(ge=0, le=MAX_POPULATION)
    deaths: StrictInt = Field(ge=0, le=MAX_POPULATION)
    moved: StrictInt = Field(ge=0, le=MAX_POPULATION)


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


def research_budget(policy, cursor, available):
    validate(policy, cursor)
    k = policy.knowledge
    return min(available, k.material_per_period, k.materials_required - cursor.research_materials) if k else 0


def evolve(policy, cursor, *, consumed, research_used):
    """Simultaneous bounded flows: population conserved except births/deaths."""
    demand = need(policy, cursor)
    if not 0 <= consumed <= demand or not 0 <= research_used <= research_budget(policy, cursor, 10**9):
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
    receipt = EvolutionReceipt(opening=cursor, household_need=demand,
        research_used=research_used, births=born, deaths=deaths, moved=moved)
    return result, receipt
