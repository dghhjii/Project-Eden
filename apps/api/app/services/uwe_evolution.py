"""UWE01/02: bounded reviewed population and knowledge on the AME pool.

No extra clock, account, provider or database. The caller settles real
household consumption and research materials before this pure calculation.
Rates are per reviewed market period, not annual rates.
"""
from typing import Literal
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
    holder_faction: StrictStr | None = Field(default=None,min_length=1,max_length=64)
    labor_bp: StrictInt = Field(default=0,ge=0,le=BP)
    income_faction: StrictStr|None=Field(default=None,min_length=1,max_length=64)
    income_need_bp: StrictInt=Field(default=0,ge=0,le=BP)
    merge_target: StrictStr | None = None
    merge_below: StrictInt = Field(default=0,ge=0,le=MAX_POPULATION)


class Knowledge(DomainModel):
    material_per_period: StrictInt = Field(ge=1, le=10**9)
    materials_required: StrictInt = Field(ge=1, le=10**9)
    yield_bonus_bp: StrictInt = Field(ge=0, le=BP)
    key: StrictStr | None = Field(default=None,pattern=r"^[A-Za-z0-9_-]{1,32}$")
    source_market: StrictStr | None = Field(default=None,min_length=1,max_length=64)
    use_rights_pool: StrictStr|None=Field(default=None,min_length=1,max_length=64)
    faction: StrictStr|None=Field(default=None,min_length=1,max_length=64)
    actor: StrictStr|None=Field(default=None,min_length=1,max_length=64)
    cash_per_period: StrictInt=Field(default=0,ge=0,le=10**8)
    cash_reserve: StrictInt=Field(default=0,ge=0,le=10**9)

    @model_validator(mode="after")
    def source(self):
        if self.source_market is not None and self.key is None:
            raise ValueError("technology transfer requires reviewed knowledge identity")
        if bool(self.faction)!=bool(self.actor) or bool(self.faction)!=bool(self.cash_per_period) or self.cash_reserve and not self.faction:
            raise ValueError("research sponsorship requires reviewed representative and actual budget")
        return self


class ResearchProject(Knowledge):
    key: StrictStr = Field(pattern=r"^[A-Za-z0-9_-]{1,32}$")
    prerequisites: list[StrictStr] = Field(default_factory=list,max_length=4)
    strategic_goal: StrictStr|None=Field(default=None,min_length=1,max_length=64)
    social_cohort: StrictStr|None=Field(default=None,min_length=1,max_length=32)

    @model_validator(mode="after")
    def initiative(self):
        if (self.strategic_goal or self.social_cohort) and not self.faction:
            raise ValueError("strategic research requires reviewed organizational sponsorship")
        return self


class ResearchCursor(DomainModel):
    materials: StrictInt = Field(default=0,ge=0,le=10**9)
    mastered_turn: StrictInt|None = Field(default=None,ge=1)


class ResearchSpend(DomainModel):
    materials: StrictInt=Field(ge=1,le=10**9)
    cash: StrictInt=Field(default=0,ge=0,le=10**8)


class MigrationRoute(DomainModel):
    destination: StrictStr = Field(min_length=1, max_length=64)
    cohort: StrictStr = Field(pattern=r"^[A-Za-z0-9_-]{1,32}$")
    rate_bp: StrictInt = Field(ge=1, le=BP)


class RationPolicy(DomainModel):
    rights_pool: StrictStr = Field(min_length=1,max_length=64)
    right: Literal["ownership","revenue","use"] = "ownership"
    entitlement_bp: StrictInt = Field(ge=1,le=BP)


class NaturalResource(DomainModel):
    capacity: StrictInt = Field(ge=1,le=10**9)
    initial_stock: StrictInt = Field(ge=0,le=10**9)
    regeneration: StrictInt = Field(default=0,ge=0,le=10**9)

    @model_validator(mode="after")
    def bounds(self):
        if self.initial_stock>self.capacity or self.regeneration>self.capacity:
            raise ValueError("invalid renewable resource capacity")
        return self


class Development(DomainModel):
    """Reviewed investment in productive infrastructure, not a free capacity increase."""
    faction: StrictStr = Field(pattern=r"^[A-Za-z0-9_-]{1,54}$")
    actor: StrictStr = Field(min_length=1,max_length=64)
    cash_per_stage: StrictInt = Field(ge=1,le=10**8)
    materials_per_stage: StrictInt = Field(ge=1,le=10**9)
    stages: StrictInt = Field(ge=1,le=16)
    yield_bonus_bp: StrictInt = Field(ge=1,le=BP)
    cash_reserve: StrictInt = Field(default=0,ge=0,le=10**9)


class NamedMember(DomainModel):
    """A reviewed important NPC or one reserved identity; not a new actor lifecycle."""
    actor: StrictStr = Field(min_length=1,max_length=64)
    cohort: StrictStr = Field(pattern=r"^[A-Za-z0-9_-]{1,32}$")
    origin: Literal["native","birth","reserved"]
    adult_years: StrictInt = Field(default=18,ge=1,le=10000)
    elder_years: StrictInt = Field(default=60,ge=1,le=10000)

    @model_validator(mode="after")
    def ages(self):
        if self.elder_years<=self.adult_years:
            raise ValueError("invalid named member age thresholds")
        return self


NamedStage=Literal["unobserved","unborn","reserved","child","adult","elder","dead"]


class SocialRoute(DomainModel):
    source: StrictStr=Field(min_length=1,max_length=64)
    recipient: StrictStr=Field(min_length=1,max_length=64)
    trust_minimum: StrictInt=Field(default=30,ge=0,le=100)
    distortion_bp: StrictInt=Field(default=0,ge=-2000,le=2000)


class SocialMandate(DomainModel):
    """Reviewed aggregate concerns; representatives remain independent actors."""
    cohort: StrictStr=Field(min_length=1,max_length=32)
    faction: StrictStr=Field(min_length=1,max_length=64)
    observers: dict[StrictStr,StrictInt]=Field(min_length=1,max_length=8)
    response: Literal["internal_reform","mobilization","trade","other","pause","resume","formation","research","relief","institution"]
    threshold_bp: StrictInt=Field(default=3000,ge=1,le=BP)
    memory_minutes: StrictInt=Field(default=1440,ge=15,le=5256000)
    goal_id: StrictStr|None=Field(default=None,min_length=1,max_length=64)
    influence: StrictInt=Field(default=30,ge=1,le=100)
    routes: list[SocialRoute]=Field(default_factory=list,max_length=8)
    rights_pool: StrictStr|None=Field(default=None,min_length=1,max_length=64)
    rights_term: StrictStr|None=Field(default=None,min_length=1,max_length=48)

    @model_validator(mode="after")
    def bias(self):
        if (any(not -2000<=v<=2000 for v in self.observers.values())
                or len({r.recipient for r in self.routes})!=len(self.routes)
                or any(r.source==r.recipient or r.source not in self.observers or r.recipient not in self.observers for r in self.routes)):
            raise ValueError("invalid subjective observation or communication route")
        if (self.response=="institution")!=bool(self.rights_pool and self.rights_term) or bool(self.rights_pool)!=bool(self.rights_term):
            raise ValueError("institution response requires exact reviewed rights term")
        edges={r.recipient:r.source for r in self.routes}
        for key in edges:
            seen=set()
            while key in edges:
                if key in seen:
                    raise ValueError("cyclic social relay")
                seen.add(key)
                key=edges[key]
        return self


class Society(DomainModel):
    region_id: StrictStr = Field(min_length=1, max_length=64)
    cohorts: list[Cohort] = Field(min_length=1, max_length=8)
    carrying_capacity: StrictInt = Field(ge=1, le=MAX_POPULATION)
    # Integer quantity of household goods per population quantum, in bp.
    household_need_bp: StrictInt = Field(ge=1, le=BP)
    demographic_carry: StrictBool=False
    knowledge: Knowledge | None = None
    projects: list[ResearchProject] = Field(default_factory=list,max_length=4)
    migrations: list[MigrationRoute] = Field(default_factory=list, max_length=4)
    ration: RationPolicy | None = None
    natural: NaturalResource | None = None
    development: Development | None = None
    workforce_required: StrictInt | None = Field(default=None,ge=1,le=MAX_POPULATION)
    discretionary_need_bp: StrictInt | None = Field(default=None,ge=1,le=BP)
    named_members: list[NamedMember] = Field(default_factory=list,max_length=16)
    social_mandates: list[SocialMandate]=Field(default_factory=list,max_length=8)

    @model_validator(mode="after")
    def bounds(self):
        ids = {g.id for g in self.cohorts}
        project_keys={p.key for p in self.projects}
        if len(project_keys)!=len(self.projects) or self.knowledge and self.knowledge.key in project_keys:
            raise ValueError("duplicate knowledge identity")
        resolved={self.knowledge.key} if self.knowledge and self.knowledge.key else set()
        remaining={p.key:p for p in self.projects}
        while remaining:
            ready=[key for key,p in remaining.items() if set(p.prerequisites)<=resolved]
            if not ready:
                raise ValueError("cyclic or unknown local research prerequisite")
            for key in ready:
                resolved.add(key)
                del remaining[key]
        holders=[g.holder_faction for g in self.cohorts if g.holder_faction is not None]
        merging={g.id for g in self.cohorts if g.merge_target is not None}
        incomes=[g.income_faction for g in self.cohorts if g.income_faction]
        reserved={key:sum(m.origin=="reserved" and m.cohort==key for m in self.named_members) for key in ids}
        if (len(ids) != len(self.cohorts)
                or any(m.cohort not in ids for m in self.social_mandates)
                or sum(len(m.routes) for m in self.social_mandates)>8
                or len({(m.cohort,m.faction,m.response) for m in self.social_mandates})!=len(self.social_mandates)
                or not 0 < sum(g.initial for g in self.cohorts) <= self.carrying_capacity
                or len({(r.destination,r.cohort) for r in self.migrations})!=len(self.migrations)
                or len(set(holders))!=len(holders)
                or len(set(incomes))!=len(incomes)
                or any(bool(g.income_faction)!=bool(g.income_need_bp) for g in self.cohorts)
                or len({m.actor for m in self.named_members})!=len(self.named_members)
                or any(m.cohort not in ids for m in self.named_members)
                or any(reserved[g.id]>g.initial for g in self.cohorts)
                or bool(holders)!=bool(self.ration)
                or self.workforce_required is not None and not any(g.labor_bp for g in self.cohorts)
                or any(r.cohort not in ids for r in self.migrations)
                or any((g.merge_target is None)!=(g.merge_below==0)
                       or g.merge_target is not None and (g.merge_target not in ids or g.merge_target in merging)
                       for g in self.cohorts)
                or any(g.mobility_target is not None and
                       (g.mobility_target not in ids or g.mobility_target == g.id)
                       or g.mobility_bp and g.mobility_target is None for g in self.cohorts)):
            raise ValueError("invalid reviewed cohort policy")
        return self


class SocietyState(DomainModel):
    populations: dict[StrictStr, StrictInt] = Field(max_length=8)
    birth_remainders: dict[StrictStr,StrictInt]=Field(default_factory=dict,max_length=8)
    social_pressure: dict[StrictStr,StrictInt]=Field(default_factory=dict,max_length=8)
    death_remainders: dict[StrictStr,StrictInt]=Field(default_factory=dict,max_length=8)
    research_materials: StrictInt = Field(default=0, ge=0, le=10**9)
    projects: dict[StrictStr,ResearchCursor]=Field(default_factory=dict,max_length=4)
    natural_stock: StrictInt | None = Field(default=None,ge=0,le=10**9)
    development_stages: StrictInt = Field(default=0,ge=0,le=16)
    mastered_turn: StrictInt | None = Field(default=None,ge=1)
    named_stages: dict[StrictStr,NamedStage] = Field(default_factory=dict,max_length=16)
    income: dict[StrictStr,StrictInt]=Field(default_factory=dict,max_length=8)


class EvolutionReceipt(DomainModel):
    opening: SocietyState
    household_need: StrictInt = Field(ge=0, le=10**9)
    social_pressure: dict[StrictStr,StrictInt]=Field(default_factory=dict,max_length=8)
    research_used: StrictInt = Field(default=0, ge=0, le=10**9)
    project_spending: dict[StrictStr,ResearchSpend]=Field(default_factory=dict,max_length=4)
    project_sources: dict[StrictStr,StrictBool]=Field(default_factory=dict,max_length=4)
    source_ready: StrictBool = True
    natural_regenerated: StrictInt = Field(default=0,ge=0,le=10**9)
    natural_extracted: StrictInt = Field(default=0,ge=0,le=10**9)
    investment_cash: StrictInt = Field(default=0,ge=0,le=10**8)
    research_cash: StrictInt = Field(default=0,ge=0,le=10**8)
    investment_materials: StrictInt = Field(default=0,ge=0,le=10**9)
    rights_units: dict[StrictStr, StrictInt] = Field(default_factory=dict,max_length=8)
    rights_issued: StrictInt = Field(default=0,ge=0,le=10**9)
    rations: dict[StrictStr, StrictInt] = Field(default_factory=dict,max_length=8)
    births: StrictInt = Field(ge=0, le=MAX_POPULATION)
    deaths: StrictInt = Field(ge=0, le=MAX_POPULATION)
    moved: StrictInt = Field(ge=0, le=MAX_POPULATION)
    activated: list[StrictStr] = Field(default_factory=list,max_length=8)
    retired: list[StrictStr] = Field(default_factory=list,max_length=8)
    merged: dict[StrictStr, StrictInt] = Field(default_factory=dict,max_length=8)
    named_stages: dict[StrictStr,NamedStage] = Field(default_factory=dict,max_length=16)
    income: dict[StrictStr,StrictInt]=Field(default_factory=dict,max_length=8)
    inbound: dict[StrictStr, dict[StrictStr, StrictInt]] = Field(default_factory=dict, max_length=8)
    outbound: dict[StrictStr, dict[StrictStr, StrictInt]] = Field(default_factory=dict, max_length=4)


def capacity(policy):
    # Reviewed reserved identities occupy dedicated headcount slots. The
    # anonymous simulator cannot create, kill or migrate those same persons.
    return policy.carrying_capacity-sum(m.origin=="reserved" for m in policy.named_members)


def initial(policy):
    return SocietyState(populations={g.id:g.initial-sum(m.origin=="reserved" and m.cohort==g.id for m in policy.named_members) for g in policy.cohorts},
        natural_stock=policy.natural.initial_stock if policy.natural else None,
        projects={p.key:ResearchCursor() for p in policy.projects},
        social_pressure={m.cohort:0 for m in policy.social_mandates},
        birth_remainders={g.id:0 for g in policy.cohorts} if policy.demographic_carry else {},
        death_remainders={g.id:0 for g in policy.cohorts} if policy.demographic_carry else {},
        named_stages={m.actor:{"native":"unobserved","birth":"unborn","reserved":"reserved"}[m.origin] for m in policy.named_members})


def represented_population(cursor):
    return sum(cursor.populations.values())+sum(s not in {"unborn","dead"} for s in cursor.named_stages.values())


def validate(policy, cursor):
    if (cursor is None or set(cursor.populations) != {g.id for g in policy.cohorts}
            or any(not 0 <= n <= MAX_POPULATION for n in cursor.populations.values())
            or sum(cursor.populations.values()) > capacity(policy)
            or set(cursor.named_stages)!={m.actor for m in policy.named_members}
            or set(cursor.social_pressure)!={m.cohort for m in policy.social_mandates}
            or any(not 0<=n<=BP for n in cursor.social_pressure.values())
            or set(cursor.birth_remainders)!=(set(cursor.populations) if policy.demographic_carry else set())
            or set(cursor.death_remainders)!=(set(cursor.populations) if policy.demographic_carry else set())
            or any(not 0<=n<BP*BP for n in cursor.birth_remainders.values())
            or any(not 0<=n<BP for n in cursor.death_remainders.values())
            or set(cursor.projects)!={p.key for p in policy.projects}
            or any(cursor.projects[p.key].materials>p.materials_required or
                   (cursor.projects[p.key].mastered_turn is not None)!=(cursor.projects[p.key].materials==p.materials_required)
                   for p in policy.projects)
            or cursor.income and set(cursor.income)!={g.id for g in policy.cohorts if g.income_faction}
            or any(not 0<=n<=10**9 for n in cursor.income.values())
            or any(cursor.named_stages[m.actor] in {"unobserved","unborn","reserved"} and cursor.named_stages[m.actor]!={"native":"unobserved","birth":"unborn","reserved":"reserved"}[m.origin] for m in policy.named_members)
            or cursor.research_materials > (policy.knowledge.materials_required if policy.knowledge else 0)
            or (cursor.natural_stock is None)!=(policy.natural is None)
            or policy.natural and cursor.natural_stock>policy.natural.capacity
            or cursor.development_stages>(policy.development.stages if policy.development else 0)
            or cursor.mastered_turn is not None and (policy.knowledge is None or cursor.research_materials!=policy.knowledge.materials_required)):
        raise ValueError("invalid society cursor")


def need(policy, cursor):
    validate(policy, cursor)
    return (sum(cursor.populations.values()) * policy.household_need_bp + BP - 1) // BP


def workforce(policy,cursor,employment_bp=BP):
    validate(policy,cursor)
    return sum(cursor.populations[g.id]*g.labor_bp for g in policy.cohorts)*employment_bp//(BP*BP)


def discretionary_demand(policy,cursor):
    validate(policy,cursor)
    return sum(cursor.populations.values())*policy.discretionary_need_bp//BP if policy.discretionary_need_bp is not None else 0


def productivity(policy, cursor, employment_bp=BP):
    validate(policy, cursor)
    k = policy.knowledge
    bonus=(k.yield_bonus_bp if k and cursor.research_materials == k.materials_required else 0)
    bonus+=min(BP,sum(p.yield_bonus_bp for p in policy.projects if cursor.projects[p.key].mastered_turn is not None))
    d=policy.development
    if d:
        bonus+=d.yield_bonus_bp*cursor.development_stages//d.stages
    efficiency=BP if policy.workforce_required is None else min(BP,workforce(policy,cursor,employment_bp)*BP//policy.workforce_required)
    return (BP+bonus)*efficiency//BP


def extraction(policy,cursor,potential):
    validate(policy,cursor)
    if not policy.natural:
        return potential,0,0
    n=policy.natural
    regenerated=min(n.regeneration,n.capacity-cursor.natural_stock)
    extracted=min(potential,cursor.natural_stock+regenerated)
    return extracted,regenerated,extracted


def investment_budget(policy,cursor,available):
    d=policy.development
    return d.materials_per_stage if d and cursor.development_stages<d.stages and available>=d.materials_per_stage else 0


def research_budget(policy, cursor, available, *, source_ready=True):
    validate(policy, cursor)
    k = policy.knowledge
    if not source_ready and (k is None or k.source_market is None):
        raise ValueError("unbound technology source")
    return min(available, k.material_per_period, k.materials_required - cursor.research_materials) if k and source_ready else 0


def knowledge_definition(policy,key):
    if policy is None:
        return None
    if policy.knowledge and policy.knowledge.key==key:
        return policy.knowledge
    return next((p for p in policy.projects if p.key==key),None)


def mastery_turn(policy,cursor,key):
    if cursor is None or knowledge_definition(policy,key) is None:
        return None
    return cursor.projects[key].mastered_turn if key in cursor.projects else cursor.mastered_turn


def project_budget(policy,cursor,project,available,*,source_ready=True):
    validate(policy,cursor)
    mastered={key for key,p in cursor.projects.items() if p.mastered_turn is not None}
    if policy.knowledge and cursor.mastered_turn is not None:
        mastered.add(policy.knowledge.key)
    if not source_ready or not set(project.prerequisites)<=mastered:
        return 0
    return min(available,project.material_per_period,project.materials_required-cursor.projects[project.key].materials)


def apply_projects(policy,cursor,spending,turn,sources):
    if set(sources)!={p.key for p in policy.projects if p.source_market}:
        raise ValueError("unbound project source readiness")
    if not set(spending)<={p.key for p in policy.projects}:
        raise ValueError("unreviewed research project")
    result=dict(cursor.projects)
    for p in policy.projects:
        if p.key not in spending:
            continue
        v=spending[p.key]
        if (v.materials>project_budget(policy,cursor,p,10**9,source_ready=sources.get(p.key,True)) or v.cash!=p.cash_per_period
                or turn is None or turn<1):
            raise ValueError("invalid research expenditure")
        amount=result[p.key].materials+v.materials
        result[p.key]=ResearchCursor(materials=amount,mastered_turn=turn if amount==p.materials_required else None)
    return result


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


def _weighted(total, caps, weights):
    """Integer weighted shares, bounded by caps, with deterministic remainders."""
    out={key:0 for key in caps}
    left=min(total,sum(caps.values()))
    while left:
        keys=[key for key in sorted(caps) if out[key]<caps[key] and weights.get(key,0)>0]
        if not keys:
            break
        denom=sum(weights[key] for key in keys)
        start=left
        rem={}
        for key in keys:
            q,r=divmod(start*weights[key],denom)
            grant=min(q,caps[key]-out[key])
            out[key]+=grant
            left-=grant
            rem[key]=r
        for key in sorted(keys,key=lambda k:(-rem[k],k)):
            if left and out[key]<caps[key]:
                out[key]+=1
                left-=1
        if left==start:
            break
    return out


def ration_distribution(policy,cursor,consumed,units,issued):
    """Split actual consumed stock, not a second inventory or ownership ledger."""
    if not policy.ration:
        if units or issued:
            raise ValueError("unreviewed ration rights")
        return {},{}
    ids=set(cursor.populations)
    if (set(units)!=ids or type(issued) is not int or not 0<issued<=10**9
            or any(type(n) is not int or n<0 for n in units.values())
            or sum(units.values())>issued
            or any(units[g.id] and g.holder_faction is None for g in policy.cohorts)):
        raise ValueError("invalid ration entitlement receipt")
    # Allocate ceil(total need) by exact population remainders.
    caps={key:n for key,n in cursor.populations.items()}
    demand=_weighted(need(policy,cursor),caps,caps)
    shared=consumed*(BP-policy.ration.entitlement_bp)//BP
    basic=_weighted(shared,demand,demand)
    remaining={key:demand[key]-basic[key] for key in demand}
    entitlement=(consumed-sum(basic.values()))*sum(units.values())//issued
    ent=_weighted(entitlement,remaining,units)
    remaining={key:remaining[key]-ent[key] for key in demand}
    # Unused entitlements go back into the common pool, never vanish.
    rest=_weighted(consumed-sum(basic.values())-sum(ent.values()),remaining,remaining)
    rations={key:basic[key]+ent[key]+rest[key] for key in demand}
    if sum(rations.values())!=consumed:
        raise ValueError("ration conservation")
    return demand,rations


def evolve(policy, cursor, *, consumed, research_used, inbound=None, outbound=None, source_ready=True,
           rights_units=None,rights_issued=0,harvest_potential=0,investment_cash=0,investment_materials=0,
           turn_index=None,named_stages=None,research_cash=0,income=None,project_spending=None,project_sources=None):
    """Simultaneous bounded flows: population conserved except births/deaths."""
    inbound={} if inbound is None else inbound
    outbound={} if outbound is None else outbound
    opening=cursor
    project_spending={} if project_spending is None else project_spending
    project_sources={} if project_sources is None else project_sources
    projects=apply_projects(policy,cursor,project_spending,turn_index,project_sources)
    _,regenerated,extracted=extraction(policy,cursor,harvest_potential)
    d=policy.development
    if (investment_cash or investment_materials) and (not d or cursor.development_stages>=d.stages
            or investment_cash!=d.cash_per_stage or investment_materials!=d.materials_per_stage):
        raise ValueError("unreviewed infrastructure stage")
    cursor=migrate(policy,cursor,inbound,outbound)
    demand = need(policy, cursor)
    if not 0 <= consumed <= demand or not 0 <= research_used <= research_budget(policy, cursor, 10**9,source_ready=source_ready):
        raise ValueError("unfunded evolution")
    shortage = BP * (demand - consumed) // demand if demand else 0
    rights_units={} if rights_units is None else rights_units
    group_need,rations=ration_distribution(policy,cursor,consumed,rights_units,rights_issued)
    pressure={key:(BP*(group_need[key]-rations[key])//group_need[key] if group_need[key] else 0)
              for key in group_need} if policy.ration else {key:shortage for key in cursor.populations}
    social={}
    for g in policy.cohorts:
        if g.id not in opening.social_pressure:
            continue
        target=(opening.populations[g.id]*g.income_need_bp+BP-1)//BP
        financial=BP*max(0,target-opening.income[g.id])//target if target and g.id in opening.income else 0
        current=max(pressure[g.id],financial) if cursor.populations[g.id] else 0
        social[g.id]=(opening.social_pressure[g.id]+current)//2
    survivors = {}
    births = {}
    deaths = 0
    br={}
    dr={}
    for g in sorted(policy.cohorts, key=lambda x: x.id):
        n = cursor.populations[g.id]
        mortality=n*min(BP,g.deaths_bp+g.shortage_deaths_bp*pressure[g.id]//BP)
        d,death_rem=divmod(mortality+(cursor.death_remainders.get(g.id,0) if n else 0),BP)
        d=min(n,d)
        deaths += d
        survivors[g.id] = n-d
        birth_num=(n-d)*g.births_bp*(BP-pressure[g.id])
        births[g.id],birth_rem=divmod(birth_num+(cursor.birth_remainders.get(g.id,0) if n>d else 0),BP*BP)
        if policy.demographic_carry:
            dr[g.id]=death_rem if n>d else 0
            br[g.id]=birth_rem if n>d else 0
    room = capacity(policy) - sum(survivors.values())
    born = 0
    for key in sorted(births):
        add = min(room, births[key])
        room -= add
        if policy.demographic_carry and (add<births[key] or room==0):
            br[key]=0
        born += add
        survivors[key] += add
    closing = dict(survivors)
    moved = 0
    for g in sorted(policy.cohorts, key=lambda x: x.id):
        if g.mobility_target:
            financial=0
            if g.income_faction and g.id in opening.income:
                target=(opening.populations[g.id]*g.income_need_bp+BP-1)//BP
                financial=BP*max(0,target-opening.income[g.id])//target if target else 0
            count = survivors[g.id] * g.mobility_bp * max(pressure[g.id],financial) // (BP * BP)
            closing[g.id] -= count
            closing[g.mobility_target] += count
            moved += count
    # Reviewed dormant slots may become active; a tiny cohort can merge
    # into a stable target. Never allocate unbounded new group identities.
    merged={}
    for g in sorted(policy.cohorts,key=lambda g:g.id):
        n=closing[g.id]
        if g.merge_target is not None and 0<n<=g.merge_below:
            closing[g.id]=0
            closing[g.merge_target]+=n
            merged[g.id]=n
    activated=sorted(key for key,n in closing.items() if n and not opening.populations[key])
    retired=sorted(key for key,n in closing.items() if not n and opening.populations[key])
    named_stages=cursor.named_stages if named_stages is None else named_stages
    if set(named_stages)!=set(cursor.named_stages) or any(
            cursor.named_stages[key] not in {"unobserved","unborn","reserved"} and value in {"unobserved","unborn","reserved"}
            for key,value in named_stages.items()):
        raise ValueError("named population cannot erase accepted actor lifecycle")
    k=policy.knowledge
    if research_cash!=(k.cash_per_period if k and research_used else 0):
        raise ValueError("research must use actual reviewed cash budget")
    income=cursor.income if income is None else income
    if policy.demographic_carry:
        for key,n in closing.items():
            if not n:
                br[key]=dr[key]=0
    progress=cursor.research_materials+research_used
    mastered=cursor.mastered_turn
    if turn_index is not None:
        if mastered is not None and mastered>turn_index:
            raise ValueError("future knowledge mastery")
        if policy.knowledge and progress==policy.knowledge.materials_required and mastered is None:
            mastered=turn_index
    result = SocietyState(populations=closing, research_materials=progress,projects=projects,
        birth_remainders=br,death_remainders=dr,social_pressure=social,
        natural_stock=cursor.natural_stock+regenerated-extracted if policy.natural else None,
        development_stages=cursor.development_stages+int(bool(investment_cash)),mastered_turn=mastered,named_stages=named_stages,income=income)
    validate(policy, result)
    receipt = EvolutionReceipt(opening=opening, household_need=demand,social_pressure=social,
        research_used=research_used, births=born, deaths=deaths, moved=moved,
        inbound=inbound,outbound=outbound,source_ready=source_ready,
        rights_units=rights_units,rights_issued=rights_issued,rations=rations,
        natural_regenerated=regenerated,natural_extracted=extracted,
        investment_cash=investment_cash,investment_materials=investment_materials,
        activated=activated,retired=retired,merged=merged,named_stages=named_stages,research_cash=research_cash,income=income,project_spending=project_spending,project_sources=project_sources)
    return result, receipt


class PropertyPledge(DomainModel):
    """Existing URS units reserved for one reviewed loan, not a new ownership ledger."""
    pool: StrictStr=Field(min_length=1,max_length=64)
    enforcement_term: StrictStr=Field(min_length=1,max_length=48)
    value: StrictInt=Field(ge=1,le=10**8)


class CreditPolicy(DomainModel):
    """One explicitly reviewed standing advance; never creates market cash."""
    faction: StrictStr = Field(pattern=r"^[A-Za-z0-9_-]{1,54}$")
    actor: StrictStr = Field(min_length=1, max_length=64)
    principal: StrictInt = Field(ge=1, le=10**8)
    draw_below_cash: StrictInt = Field(ge=1, le=10**9)
    interest_bp: StrictInt = Field(default=0, ge=0, le=BP)
    delay_periods: StrictInt = Field(default=1, ge=1, le=120)
    installment: StrictInt = Field(ge=1, le=10**9)
    cash_pledge: StrictInt = Field(default=0,ge=0,le=10**8)
    property_pledge: PropertyPledge|None=None
    enforce_after_misses: StrictInt = Field(default=1,ge=1,le=120)
    disclosed_sources: list[StrictStr] = Field(default_factory=list,max_length=4)
    max_disclosed_debt: StrictInt = Field(default=0,ge=0,le=8*10**8)
    max_disclosed_missed: StrictInt = Field(default=0,ge=0,le=10**12)

    @model_validator(mode="after")
    def disclosure(self):
        if len(set(self.disclosed_sources))!=len(self.disclosed_sources) or self.cash_pledge>=self.principal or self.property_pledge and self.property_pledge.value>self.total:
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
    escrow: StrictInt = Field(default=0,ge=0,le=10**8)
    property_realized: StrictBool=False


class CreditReceipt(DomainModel):
    opening: CreditState
    draw: StrictInt = Field(default=0, ge=0, le=10**8)
    due: StrictInt = Field(default=0, ge=0, le=2*10**8)
    paid: StrictInt = Field(default=0, ge=0, le=2*10**8)
    pledged: StrictInt = Field(default=0,ge=0,le=10**8)
    setoff: StrictInt = Field(default=0,ge=0,le=10**8)
    mutual_offset: StrictInt=Field(default=0,ge=0,le=2*10**8)
    property_offset: StrictInt=Field(default=0,ge=0,le=10**8)
    released: StrictInt = Field(default=0,ge=0,le=10**8)


def validate_credit(policy, cursor, period):
    if cursor is None:
        raise ValueError("missing credit cursor")
    if cursor.draw_period is None:
        if cursor != CreditState():
            raise ValueError("unfunded credit")
    elif (cursor.draw_period > period or cursor.balance + cursor.repaid != policy.total
          or cursor.escrow>policy.cash_pledge
          or cursor.property_realized and policy.property_pledge is None
          or cursor.missed_periods > max(0, period - cursor.draw_period - policy.delay_periods + 1)):
        raise ValueError("invalid credit balance")


def credit_due(policy, cursor, period):
    if cursor.draw_period is None or period < cursor.draw_period + policy.delay_periods:
        return 0
    return min(cursor.balance, policy.installment)


def credit_result(policy, cursor, period, *, draw=0, paid=0,setoff=0,released=0,mutual_offset=0,property_offset=0):
    validate_credit(policy, cursor, period)
    due = credit_due(policy, cursor, period)
    if property_offset and (not policy.property_pledge or cursor.property_realized
            or property_offset!=policy.property_pledge.value or property_offset>cursor.balance
            or not due or cursor.missed_periods<policy.enforce_after_misses):
        raise ValueError("invalid property realization")
    due_after=max(0,due-property_offset)
    if (draw not in (0, policy.principal) or draw and cursor.draw_period is not None
            or not 0<=paid<=due_after or not 0<=mutual_offset<=due_after-paid or draw and (paid or mutual_offset)):
        raise ValueError("invalid credit settlement")
    missed=cursor.missed_periods+int(paid+mutual_offset<due_after)
    pledged=policy.cash_pledge if draw else 0
    if (not 0<=setoff<=min(cursor.escrow,cursor.balance-paid-mutual_offset-property_offset)
            or setoff and (not due or missed<policy.enforce_after_misses)
            or not 0<=released<=cursor.escrow-setoff
            or released and cursor.balance-paid-setoff-mutual_offset-property_offset!=0):
        raise ValueError("invalid pledged cash disposition")
    result = cursor.model_copy(update={
        "draw_period": period if draw else cursor.draw_period,
        "balance": policy.total if draw else cursor.balance - paid-setoff-mutual_offset-property_offset,
        "repaid": cursor.repaid + paid+setoff+mutual_offset+property_offset,
        "property_realized":cursor.property_realized or bool(property_offset),
        "missed_periods": missed,
        "escrow":cursor.escrow+pledged-setoff-released,
    })
    validate_credit(policy, result, period)
    return result, CreditReceipt(opening=cursor, draw=draw, due=due, paid=paid,
        pledged=pledged,setoff=setoff,released=released,mutual_offset=mutual_offset,property_offset=property_offset)


class ObligationPolicy(DomainModel):
    """Finite reviewed standing payment contract. No automatic asset seizure."""
    faction: StrictStr = Field(pattern=r"^[A-Za-z0-9_-]{1,54}$")
    actor: StrictStr = Field(min_length=1,max_length=64)
    direction: Literal["faction_to_market","market_to_faction"]
    unit: Literal["cash","goods"]="cash"
    net_credit: StrictBool=False
    amount: StrictInt = Field(ge=1,le=10**7)
    start_period: StrictInt = Field(default=1,ge=1,le=10**12)
    periods: StrictInt = Field(ge=1,le=120)
    payment_limit: StrictInt = Field(ge=1,le=10**9)
    cash_reserve: StrictInt = Field(default=0,ge=0,le=10**9)


class ObligationState(DomainModel):
    billed_periods: StrictInt = Field(default=0,ge=0,le=120)
    paid: StrictInt = Field(default=0,ge=0,le=12*10**8)
    arrears: StrictInt = Field(default=0,ge=0,le=12*10**8)
    missed_settlements: StrictInt = Field(default=0,ge=0,le=10**12)


class ObligationReceipt(DomainModel):
    opening: ObligationState
    accrued: StrictInt = Field(ge=0,le=12*10**8)
    due: StrictInt = Field(ge=0,le=12*10**8)
    paid: StrictInt = Field(ge=0,le=10**9)
    mutual_offset: StrictInt=Field(default=0,ge=0,le=2*10**8)


def obligation_count(policy,period):
    return max(0,min(policy.periods,period-policy.start_period+1))


def validate_obligation(policy,cursor,period):
    if (cursor is None or cursor.billed_periods>obligation_count(policy,period)
            or cursor.paid+cursor.arrears!=cursor.billed_periods*policy.amount
            or cursor.missed_settlements>period
            or (cursor.billed_periods==0 and cursor!=ObligationState())):
        raise ValueError("invalid standing obligation cursor")


def obligation_due(policy,cursor,period):
    validate_obligation(policy,cursor,period)
    n=obligation_count(policy,period)
    accrued=(n-cursor.billed_periods)*policy.amount
    return accrued,cursor.arrears+accrued


def obligation_result(policy,cursor,period,*,paid,mutual_offset=0):
    accrued,due=obligation_due(policy,cursor,period)
    if (not 0<=paid<=min(due,policy.payment_limit) or not 0<=mutual_offset<=min(due,policy.payment_limit)-paid
            or mutual_offset and not policy.net_credit):
        raise ValueError("invalid obligation payment")
    closing=ObligationState(billed_periods=obligation_count(policy,period),
        paid=cursor.paid+paid+mutual_offset,arrears=due-paid-mutual_offset,
        missed_settlements=cursor.missed_settlements+int(paid+mutual_offset<due))
    validate_obligation(policy,closing,period)
    return closing,ObligationReceipt(opening=cursor,accrued=accrued,due=due,paid=paid,mutual_offset=mutual_offset)
