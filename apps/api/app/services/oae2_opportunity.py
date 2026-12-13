"""D06/D07: actor-owned reviewed opportunity, actual URE output, earned merit.

Discover a viable conversion from current organizational needs, not a
prewritten future event. The start reserves no money; execution rechecks
the same authority and actual stocks. Only a replayable accepted URE batch
earns credit. No second stock ledger, new clock or model call.
"""
from typing import Literal
from pydantic import Field, StrictInt, StrictStr, StrictBool, model_serializer, model_validator
from app.domain.entities import DomainModel, EntityRef, EntityState, EntityDefinition, EntityProvenance, ComponentInstance
from app.schemas import WorldEventRecord

KIND="oae_opportunity"
STATE="eden_oae2_opportunity_receipt"
PREFIX="oae2-work-"
MAX_RECEIPTS=128
MAX_ACTIVE=16
WorkAction=Literal["other","trade","internal_reform","mobilization","intelligence","diplomacy"]


class TechnologyRequirement(DomainModel):
    market: StrictStr=Field(min_length=1,max_length=64)
    key: StrictStr=Field(pattern=r"^[A-Za-z0-9_-]{1,32}$")
    rights_pool: StrictStr|None=Field(default=None,min_length=1,max_length=64)

    @model_serializer(mode="wrap")
    def _serialize(self,handler):
        data=handler(self)
        if self.rights_pool is None:
            data.pop("rights_pool",None)
        return data


class OpportunityPolicy(DomainModel):
    title: StrictStr=Field(min_length=1,max_length=80)
    action: WorkAction="other"
    location_id: StrictStr=Field(min_length=1,max_length=64)
    minutes: StrictInt=Field(default=60,ge=15,le=720)
    cooldown: StrictInt=Field(default=60,ge=15,le=10080)
    inputs: dict[StrictStr,StrictInt]=Field(min_length=1,max_length=4)
    outputs: dict[StrictStr,StrictInt]=Field(min_length=1,max_length=4)
    demand: dict[StrictStr,StrictInt]=Field(min_length=1,max_length=4)
    values: dict[StrictStr,StrictInt]=Field(min_length=2,max_length=8)
    standard_weight: StrictInt=Field(default=100,ge=1,le=1000)
    failure_weight: StrictInt=Field(default=0,ge=0,le=1000)
    ability_attribute: StrictStr|None=Field(default=None,min_length=1,max_length=64)
    minimum_ability: StrictInt=Field(default=0,ge=0,le=100)
    technology: TechnologyRequirement|None=None
    strategic_goal: StrictStr|None=Field(default=None,min_length=1,max_length=64)
    prepares: list[StrictStr]=Field(default_factory=list,max_length=2)

    @model_serializer(mode="wrap")
    def _serialize(self,handler):
        data=handler(self)
        if self.technology is None:
            data.pop("technology",None)
        if self.strategic_goal is None:
            data.pop("strategic_goal",None)
        if not self.prepares:
            data.pop("prepares",None)
        return data


class MeritPolicy(DomainModel):
    # One unit of net reviewed value per points_per_value denominator.
    value_per_point: StrictInt=Field(default=1,ge=1,le=1000)
    vote_weight: StrictInt=Field(default=1,ge=0,le=10)
    appointment_weight: StrictInt=Field(default=1,ge=0,le=10)
    reputation_weight: StrictInt=Field(default=1,ge=0,le=10)
    nomination_minimum: StrictInt=Field(default=10,ge=1,le=1000)
    report_to_members: StrictBool=True


class Receipt(DomainModel):
    turn: StrictInt=Field(ge=1)
    minute: StrictInt=Field(ge=0)
    faction: StrictStr=Field(min_length=1,max_length=64)
    actor: StrictStr=Field(min_length=1,max_length=64)
    opportunity: StrictStr=Field(min_length=1,max_length=64)
    location: StrictStr=Field(min_length=1,max_length=64)
    stage: Literal["start","success","failure","cancel"]
    project: StrictStr|None=None
    configuration: StrictStr=Field(min_length=64,max_length=64)
    office: StrictStr=Field(min_length=1,max_length=64)
    ability: StrictInt=Field(default=0,ge=0,le=100)
    before: dict[StrictStr,StrictInt]=Field(default_factory=dict,max_length=8)
    changes: dict[StrictStr,StrictInt]=Field(default_factory=dict,max_length=8)
    net: StrictInt=0
    merit: StrictInt=Field(default=0,ge=-100,le=100)
    scope: list[StrictStr]=Field(default_factory=list,max_length=2)
    proof: StrictStr|None=None
    audience: list[StrictStr]=Field(default_factory=list,max_length=100)


def identity(r):
    from app.services.oae_operations import digest
    return PREFIX+digest(r.model_dump(mode="json"))[:40]


def records(state):
    from app.services.oae_operations import clock
    if state is None:
        return []
    result=[]
    for row in state.entity_states:
        if row.ref.kind!=KIND and STATE not in row.components:
            continue
        if (row.ref.kind!=KIND or set(row.components)!={STATE} or row.attributes
                or row.location_ref is not None or row.components[STATE].schema_version!=1):
            raise ValueError("invalid opportunity entity")
        r=Receipt.model_validate(row.components[STATE].data)
        if row.ref.id!=identity(r) or r.turn>state.turn_index or r.minute>clock(state):
            raise ValueError("invalid opportunity identity")
        result.append(r)
    if len(result)>MAX_RECEIPTS or len({(r.turn,r.faction) for r in result})!=len(result) or len({(r.turn,r.actor) for r in result})!=len(result):
        raise ValueError("opportunity receipt capacity")
    return sorted(result,key=lambda r:(r.turn,r.faction,r.actor))


def history(state):
    starts,ends={},{}
    for r in records(state):
        if not r.audience or r.audience!=sorted(set(r.audience)) or r.actor not in r.audience:
            raise ValueError("invalid opportunity audience")
        if r.stage=="start":
            if (r.project or r.before or r.changes or r.net or r.merit or r.scope or r.proof
                    or r.audience!=[r.actor]
                    or any(k not in ends and (s.actor==r.actor or
                        (s.faction,s.opportunity)==(r.faction,r.opportunity)) for k,s in starts.items())
                    or len(starts)-len(ends)>=MAX_ACTIVE):
                raise ValueError("invalid opportunity start")
            starts[identity(r)]=r
        else:
            s=starts.get(r.project)
            if (s is None or r.project in ends or r.turn<=s.turn or r.minute<=s.minute
                    or (r.faction,r.actor,r.opportunity,r.location,r.configuration,r.office)!=
                       (s.faction,s.actor,s.opportunity,s.location,s.configuration,s.office)):
                raise ValueError("invalid opportunity settlement")
            if r.stage=="cancel" and (r.before or r.changes or r.net or r.merit or r.scope or r.proof
                                      or r.audience!=[r.actor]):
                raise ValueError("cancelled project cannot earn credit")
            ends[r.project]=r
    return starts,ends


def active_actors(state):
    starts,ends=history(state)
    from app.services.oae2_order_opportunity import active_actors as order_actors
    return {s.actor for k,s in starts.items() if k not in ends}|order_actors(state)


def runtime_definitions(world,state):
    return [EntityDefinition(ref=EntityRef(kind=KIND,id=identity(r)),name="组织发展回执",
        provenance=EntityProvenance(note="F3 accepted organization opportunity")) for r in records(state)]


def validate_continuation(before,after,*,scope=None,batch_limit=1):
    old,new=records(before),records(after)
    if new[:len(old)]!=old or len(new)-len(old)>batch_limit or any(r.turn!=after.turn_index for r in new[len(old):]):
        raise ValueError("opportunity history cannot be rewritten")
    if scope is not None and any(r.stage in {"success","failure"} and r.scope!=list(scope) for r in new[len(old):]):
        raise ValueError("opportunity replay scope mismatch")


def merit(state,faction,actor,*,viewer=None):
    """Read-only earned score: signed value, no mutable parallel reputation."""
    points=sum(r.merit for r in records(state) if r.faction==faction and r.actor==actor
        and r.stage in {"success","failure"} and (viewer is None or viewer in r.audience))
    from app.services.oae2_order_opportunity import earned_points
    from app.services.oae2_compaction import points as compacted_points
    from app.services.ame_market import earned_points as market_points
    return max(-1000,min(1000,points+earned_points(state,faction,actor,viewer)+compacted_points(state,faction,actor,viewer)+market_points(state,faction,actor,viewer)))


def merit_bonus(state,faction,actor,viewer,weight):
    return max(-100,min(100,merit(state,faction,actor,viewer=viewer)*weight)) if actor else 0


def validate_technology_binding(world,rule):
    """Reviewed recipe consumes a region's actual mastered knowledge."""
    requirement=rule.technology
    if requirement is None:
        return
    from app.services import ame_market as ame
    matches=[e for e in world.world_bible.entities if e.ref.kind==ame.KIND and e.ref.id==requirement.market]
    if len(matches)!=1 or ame.CONFIG not in matches[0].components:
        raise ValueError("unbound opportunity technology market")
    spec=ame.Market.model_validate(matches[0].components[ame.CONFIG].data)
    from app.services.uwe_evolution import knowledge_definition
    knowledge=knowledge_definition(spec.society,requirement.key)
    if knowledge is None or knowledge.key!=requirement.key or spec.society.region_id!=rule.location_id:
        raise ValueError("unbound opportunity technology identity or region")
    if knowledge.use_rights_pool and requirement.rights_pool!=knowledge.use_rights_pool:
        raise ValueError("opportunity must honor reviewed knowledge usage right")
    if requirement.rights_pool:
        from app.services import urs_rights as urs
        rights=[e for e in world.world_bible.entities if e.ref.kind==urs.KIND and e.ref.id==requirement.rights_pool]
        if len(rights)!=1 or urs.CONFIG not in rights[0].components:
            raise ValueError("unbound technology usage rights")
        policy=urs.RightsPool.model_validate(rights[0].components[urs.CONFIG].data)
        if (not knowledge.use_rights_pool and policy.target!=matches[0].ref) or "use" not in policy.rights:
            raise ValueError("technology requires actual reviewed use right")


def _technology_ready(state,rule,turn,cache):
    req=rule.technology
    if req is None:
        return True
    if req.market not in cache:
        from app.services import ame_market as ame
        rows=[r for r in state.entity_states if r.ref.kind==ame.KIND and r.ref.id==req.market]
        if len(rows)!=1 or ame.STATE not in rows[0].components:
            cache[req.market]=None
        else:
            p=ame.Pool.model_validate(rows[0].components[ame.STATE].data)
            cache[req.market]=p.society
    society=cache[req.market]
    mastered=(society.projects[req.key].mastered_turn if req.key in society.projects else society.mastered_turn) if society else None
    return mastered is not None and mastered<turn


def _technology_authorized(world,state,rule,faction,actor,through_turn,cache):
    req=rule.technology
    if req is None or req.rights_pool is None:
        return True
    if through_turn not in cache:
        from app.services.urs_rights import current_entries
        cache[through_turn]=current_entries(world,state,through_turn=through_turn)
    entry=cache[through_turn].get(req.rights_pool)
    return entry is not None and any(h.holder.storage_key in {"faction:"+faction,"character:"+actor}
        for h in entry[1].holders)


def validate_strategy(world,faction,opportunities):
    """Finite acyclic composition of existing reviewed recipes, not new actions."""
    goals={g.id for c in world.world_bible.characters if faction in c.faction_ids for g in c.goals}
    for key,rule in opportunities.items():
        if rule.strategic_goal and rule.strategic_goal not in goals:
            raise ValueError("unbound opportunity goal")
        if len(set(rule.prepares))!=len(rule.prepares) or any(
                target not in opportunities or target==key for target in rule.prepares):
            raise ValueError("unbound opportunity composition")
        for target in rule.prepares:
            downstream=opportunities[target]
            if (not rule.strategic_goal or downstream.strategic_goal!=rule.strategic_goal
                    or not set(rule.outputs)&set(downstream.inputs)):
                raise ValueError("strategy composition needs common goal and actual material dependency")
    graph={key:set(rule.prepares) for key,rule in opportunities.items()}
    while graph:
        leaves={k for k,v in graph.items() if not v}
        if not leaves:
            raise ValueError("cyclic opportunity composition")
        graph={k:v-leaves for k,v in graph.items() if k not in leaves}


def _strategy_goal(state,actor,rule):
    if rule.strategic_goal is None:
        return True
    return any(g.character_id==actor and g.goal_id==rule.strategic_goal and g.status=="active"
               for g in state.npc_goals)


def _strategy_need(state,fid,rule,opportunities):
    """A precursor is useful only for a currently needed downstream conversion.

    Bounded by the existing eight recipes. No speculative inventory or credit.
    """
    if not rule.prepares:
        return True
    levels=next(r.resource_levels for r in state.faction_states if r.faction_id==fid)
    memo={}
    def needed(key):
        if key in memo:
            return memo[key]
        downstream=opportunities[key]
        useful=_demand(downstream,levels)
        if useful and downstream.prepares:
            useful=any(needed(child) and any(levels[resource]<quantity
                for resource,quantity in opportunities[child].inputs.items() if resource in downstream.outputs)
                for child in downstream.prepares)
        memo[key]=useful
        return useful
    return any(needed(key) and any(levels[resource]<quantity
        for resource,quantity in opportunities[key].inputs.items() if resource in rule.outputs)
        for key in rule.prepares)


def _configuration(rule,merit_rule):
    from app.services.oae_operations import digest
    return digest([rule.model_dump(mode="json"),merit_rule.model_dump(mode="json") if merit_rule else None])


def _ability(state,actor,rule):
    if rule.ability_attribute is None:
        return 0
    raw=state.entity_attributes.get("character:"+actor,{}).get(rule.ability_attribute)
    if type(raw)!=int:
        return None
    return max(0,min(100,raw))


def _request(rule,stocks,actor,faction,ability):
    from app.services.ure_math import Quantity
    from app.services.ure_production_batches import (InventorySlot,InputDebit,OutputYield,
        BatchOutcome,ProductionRecipe,ProductionRequest)
    from app.services.oae_operations import digest
    names=sorted(set(rule.inputs)|set(rule.outputs))
    if set(stocks)!=set(names) or any(type(v)!=int or not 0<=v<=100 for v in stocks.values()):
        raise ValueError("invalid opportunity stock snapshot")
    keys={name:f"stock{i}" for i,name in enumerate(names)}
    q=lambda v:Quantity(v,1,"stock")
    inputs=tuple(InputDebit(keys[k],q(v),q(0)) for k,v in sorted(rule.inputs.items()))
    outputs=tuple(OutputYield(keys[k],q(v),"primary") for k,v in sorted(rule.outputs.items()))
    fail=max(0,rule.failure_weight-ability)
    outcomes=[BatchOutcome("standard",rule.standard_weight,inputs,outputs)]
    if fail:
        outcomes.append(BatchOutcome("executed_failure",fail,
            tuple(InputDebit(x.key,x.consumed,x.consumed) for x in inputs),()))
    actor_key="faction:"+digest([faction,actor])[:32]
    req=ProductionRequest(actor_key,ProductionRecipe("organization-opportunity","reviewed-conversion",
        rule.minutes,tuple(outcomes),failure_authorized=bool(fail)),
        tuple(InventorySlot(keys[k],q(stocks[k]),q(100)) for k in names),
        1,1,rule.minutes,True)
    return req,keys


def _solve(world,rule,merit_rule,start,r):
    from app.services.ure_math import ReplayIdentity
    from app.services.ure_production_batches import compute_production,PRODUCTION_NODE,PRODUCTION_FORMULA_VERSION
    from app.services.oae_operations import digest
    req,keys=_request(rule,r.before,r.actor,r.faction,r.ability)
    if len(r.scope)!=2:
        raise ValueError("missing opportunity replay scope")
    replay=ReplayIdentity(world.id,r.scope[0],r.scope[1],identity(start),req.actor_key,
        PRODUCTION_NODE,PRODUCTION_FORMULA_VERSION,
        digest([r.before,r.ability]),r.configuration)
    result=compute_production(req,replay)
    if len(result.batches)!=1:
        raise ValueError("opportunity could not settle")
    after={s.key:s.balance.mantissa for s in result.after}
    changes={k:after[keys[k]]-r.before[k] for k in sorted(keys)}
    net=sum(changes[k]*rule.values[k] for k in changes)
    points=0
    if merit_rule:
        points=min(100,abs(net)//merit_rule.value_per_point)*(1 if net>=0 else -1)
    return ("success" if result.outcome=="success" else "failure",changes,net,points,result.commitment())


def _stocks(state,fid,rule):
    row=next(r for r in state.faction_states if r.faction_id==fid)
    return {k:row.resource_levels[k] for k in sorted(set(rule.inputs)|set(rule.outputs))}


def _demand(rule,stocks):
    return any(stocks[k]<target and stocks[k]+rule.outputs[k]<=target for k,target in rule.demand.items()) and all(
        stocks[k]+rule.outputs[k]<=rule.demand[k] for k in rule.outputs)


def _score(rule,stocks,ability):
    debit=sum(rule.inputs[k]*rule.values[k] for k in rule.inputs)
    output=sum(rule.outputs[k]*rule.values[k] for k in rule.outputs)
    fail=max(0,rule.failure_weight-ability)
    # Real cost/benefit first; need and skill only rank positive opportunities.
    expected=(rule.standard_weight*output)//(rule.standard_weight+fail)-debit
    need=sum(max(0,rule.demand[k]-stocks[k]) for k in rule.outputs)
    return expected,need


def _event(world,state,r):
    people={c.id:c.name for c in world.world_bible.characters}
    factions={f.id:f.name for f in world.world_bible.factions}
    from app.services.oae_organization import policies
    title=policies(world)[r.faction].opportunities[r.opportunity].title
    text={"start":"发现发展机会并开始筹备","success":"完成发展任务","failure":"发展任务执行失败","cancel":"发展任务因条件变化取消"}[r.stage]
    if r.stage in {"success","failure"}:
        text+="；"+ "、".join(f"{k}{v:+d}" for k,v in r.changes.items() if v)
        text+=f"；净收益评价{r.net:+d}，个人功绩{r.merit:+d}"
    event=WorldEventRecord(id=identity(r),turn_index=r.turn,event_type="faction_action",
        actor_ref=EntityRef(kind="character",id=r.actor),target_refs=[EntityRef(kind="faction",id=r.faction)],
        source_action_id=identity(r),participant_character_ids=[r.actor],known_by_character_ids=r.audience,
        location_id=r.location,summary=f"{people[r.actor]}为{factions[r.faction]}{text}（{title}）。"[:500],
        caused_by_event_ids=[r.project] if r.project and any(e.id==r.project for e in state.events) else [],
        day_index=state.day_index,minute_of_day=state.minute_of_day,world_time=state.world_time,importance=3)
    return event


def _append(world,state,r):
    from app.services.oae_operations import append_receipt
    result=state.model_copy(deep=True)
    result.entity_states.append(EntityState(ref=EntityRef(kind=KIND,id=identity(r)),
        components={STATE:ComponentInstance(type_id=STATE,data=r.model_dump(mode="json"))}))
    event=_event(world,result,r)
    if r.stage in {"success","failure"}:
        row=next(x for x in result.faction_states if x.faction_id==r.faction)
        for k,v in r.changes.items():
            row.resource_levels[k]+=v
        row.last_event_id=event.id
        row.last_updated_turn=r.turn
        row.cohesion=max(0,min(100,row.cohesion+(1 if r.stage=="success" else -1)))
    append_receipt(result,event)
    return result,event


def candidate_state(world,previous,state,*,scope):
    from app.services.npl3_spawn import project_world
    from app.services.npl3_life import dead
    from app.services.oae2_lifecycle import _location,_player,retired
    from app.services.oae_organization import policies,organization_roster,permitted
    from app.services.oae_local_decision import _utility
    from app.services.oae_operations import clock,pause_key
    from app.services.oae2_authority import operation_allowed
    from app.services.ure_production_batches import probe_production
    if state.turn_index!=previous.turn_index+1 or not 0<clock(state)-clock(previous)<=720:
        return state,None
    raw=world.world_bible.mechanics.get("eden_oae_organizations",{}).get("organizations",{})
    from app.services.oae2_order_opportunity import records as order_records,history as order_history
    journal=records(state)
    if not journal and not any(isinstance(p,dict) and p.get("opportunities") for p in raw.values()):
        return state,None
    world=project_world(world,state)
    from app.services.oae2_batch import batch_limit, used_this_turn, active_limit
    limit=batch_limit(world)
    used,used_factions,used_actors=used_this_turn(world,state)
    if used>=limit:
        return state,None
    configs=policies(world)
    technology_cache={}
    rights_cache={}
    starts,ends=history(state)
    active={k:s for k,s in starts.items() if k not in ends}
    now=clock(state)
    player=_player(world)
    people={c.id:c for c in world.world_bible.characters}
    busy={a for e in state.events if e.turn_index==state.turn_index and e.event_type in {
        "npc_action","npc_interaction","rule_action","faction_action"} for a in e.participant_character_ids}
    def row_for(s,stage,**kw):
        return Receipt(turn=state.turn_index,minute=now,faction=s.faction,actor=s.actor,
            opportunity=s.opportunity,location=s.location,stage=stage,project=identity(s),
            configuration=s.configuration,office=s.office,**kw)
    for key,s in sorted(active.items(),key=lambda item:(item[1].turn,item[0])):
        if s.faction in used_factions or s.actor in used_actors:
            continue
        p=configs.get(s.faction)
        rule=p.opportunities.get(s.opportunity) if p else None
        office=organization_roster(world,state,s.faction)[1].get(s.actor) if p and not retired(state,s.faction) else None
        ability=_ability(state,s.actor,rule) if rule else None
        if (rule is None or s.configuration!=_configuration(rule,p.merit) or retired(state,s.faction)
                or dead(world,state,s.actor) or office!=s.office
                or not _strategy_goal(state,s.actor,rule) or not _strategy_need(state,s.faction,rule,p.opportunities)
                or not _technology_ready(state,rule,s.turn,technology_cache)
                or not _technology_authorized(world,state,rule,s.faction,s.actor,state.turn_index,rights_cache)
                or not operation_allowed(world,state,s.faction,s.actor,rule.action,debits=rule.inputs)
                or ability is None or ability<rule.minimum_ability
                or state.flags.get(pause_key(s.faction))=="paused"
                or now>s.minute+rule.minutes+720):
            return _append(world,state,row_for(s,"cancel",audience=[s.actor]))
        if now<s.minute+rule.minutes:
            continue
        if s.actor in busy or _location(world,state,s.actor)!=s.location:
            continue
        stocks=_stocks(state,s.faction,rule)
        if not _demand(rule,stocks) or probe_production(_request(rule,stocks,s.actor,s.faction,ability)[0]).batches!=1:
            return _append(world,state,row_for(s,"cancel",audience=[s.actor]))
        audience=[s.actor]
        if p.merit and p.merit.report_to_members:
            members,_=organization_roster(world,state,s.faction)
            audience=sorted(x for x in members if not dead(world,state,x))
        r=row_for(s,"success",ability=ability,before=stocks,scope=list(scope),audience=audience)
        stage,changes,net,points,proof=_solve(world,rule,p.merit,s,r)
        r.stage=stage
        r.changes=changes
        r.net=net
        r.merit=points
        r.proof=proof
        return _append(world,state,r)
    if (len(active)>=active_limit(world,MAX_ACTIVE,8) or len(journal)+len(active)+2>MAX_RECEIPTS
            or len(state.entity_states)+len(active)+2>2000):
        return state,None
    fids=sorted(fid for fid,p in configs.items() if p.opportunities and not retired(state,fid))
    if not fids:
        return state,None
    offset=state.turn_index%len(fids)
    candidates=[]
    order_starts,order_ends=order_history(state)
    active_orders=[s for key,s in order_starts.items() if key not in order_ends]
    committed={p.character_id for p in state.npc_plans if p.status in {"active","paused"}}|{s.actor for s in [*active.values(),*active_orders]}
    rotated=fids[offset:]+fids[:offset]
    # One settlement per organization per turn still applies. Independent
    # projects may overlap in time, but never share a worker or stock lane.
    occupied=used_factions|{s.faction for s in active_orders}
    reserved={}
    for pending in active.values():
        other=configs[pending.faction].opportunities[pending.opportunity]
        reserved.setdefault(pending.faction,set()).update(other.inputs,other.outputs)
    def eligible(fid):
        return fid not in occupied and state.flags.get(pause_key(fid))!="paused"
    # Keep the old small-world scan exactly as before. In scaled worlds,
    # occupied slots do not consume the bounded candidate scan budget.
    scan=rotated[:4] if limit==1 else [fid for fid in rotated if eligible(fid)][:12]
    for fid in scan:
        p=configs[fid]
        if not eligible(fid):
            continue
        members,offices=organization_roster(world,state,fid)
        for key,rule in sorted(p.opportunities.items()):
            if reserved.get(fid,set()).intersection(rule.inputs.keys() | rule.outputs.keys()):
                continue
            if not _strategy_need(state,fid,rule,p.opportunities) or not _technology_ready(state,rule,state.turn_index,technology_cache):
                continue
            if any(s.faction==fid and s.opportunity==key and now-ends[k].minute<rule.cooldown
                   for k,s in starts.items() if k in ends):
                continue
            stocks=_stocks(state,fid,rule)
            if not _demand(rule,stocks):
                continue
            for actor in sorted(members)[:32]:
                person=people[actor]
                if (actor==player or actor in used_actors or actor in busy or actor in committed or person.simulation_tier=="background"
                        or dead(world,state,actor) or _location(world,state,actor)!=rule.location_id
                        or not operation_allowed(world,state,fid,actor,rule.action,debits=rule.inputs)):
                    continue
                if not _strategy_goal(state,actor,rule) or not _technology_authorized(world,state,rule,fid,actor,state.turn_index-1,rights_cache) or not _technology_authorized(world,state,rule,fid,actor,state.turn_index,rights_cache):
                    continue
                ability=_ability(state,actor,rule)
                if ability is None or ability<rule.minimum_ability:
                    continue
                expected,need=_score(rule,stocks,ability)
                if expected<=0 or probe_production(_request(rule,stocks,actor,fid,ability)[0]).batches!=1:
                    continue
                from app.services.npl31_incentives import scaled
                perceived=scaled(world,state,actor,fid,"system.organization.opportunity_gain_bp",expected)
                from app.services.ame_market import social_benefit
                perceived+=social_benefit(world,state,actor,fid,rule.action)
                score=_utility(person,state,p.decision,rule.action,perceived, risk=max(0,rule.failure_weight-ability)//10)
                from app.services.urs_foundation import delegated_utility
                score+=delegated_utility(world,state,fid,actor,expected)
                if score>0:
                    candidates.append((-score,-ability,-need,fid,key,actor,offices[actor],ability))
    if not candidates:
        return state,None
    _,_,_,fid,key,actor,office,ability=min(candidates)
    p=configs[fid]
    rule=p.opportunities[key]
    r=Receipt(turn=state.turn_index,minute=now,faction=fid,actor=actor,opportunity=key,
        location=rule.location_id,stage="start",configuration=_configuration(rule,p.merit),
        office=office,ability=ability,audience=[actor])
    return _append(world,state,r)


def validate_snapshot(world,state):
    starts,ends=history(state)
    if not starts:
        return
    from app.services.npl3_spawn import project_world
    from app.services.oae_organization import policies
    world=project_world(world,state)
    configs=policies(world)
    people={c.id:c for c in world.world_bible.characters}
    events={e.id:e for e in state.events}
    technology_cache={}
    rights_cache={}
    # Validate overlap on replay as well as during selection. The end turn
    # itself is protected by the per-faction journal uniqueness constraint.
    lanes = {}
    for key,s in starts.items():
        p=configs.get(s.faction)
        rule=p.opportunities.get(s.opportunity) if p else None
        if (rule is None or s.configuration!=_configuration(rule,p.merit)
                or s.actor not in people or s.location!=rule.location_id
                or s.office not in p.offices or rule.action not in p.offices[s.office].actions
                or s.ability<rule.minimum_ability
                or rule.strategic_goal and not any(g.id==rule.strategic_goal for g in people[s.actor].goals)
                or not _technology_ready(state,rule,s.turn,technology_cache)
                or not _technology_authorized(world,state,rule,s.faction,s.actor,s.turn-1,rights_cache)):
            raise ValueError("invalid opportunity policy binding")
        r=ends.get(key)
        for resource in rule.inputs.keys() | rule.outputs.keys():
            lane=(s.faction,resource)
            if lanes.get(lane,0)>=s.turn:
                raise ValueError("concurrent work shares a resource")
            lanes[lane]=r.turn if r else state.turn_index
        if r and r.stage in {"success","failure"}:
            if (r.minute<s.minute+rule.minutes or r.minute>s.minute+rule.minutes+720
                    or r.ability<rule.minimum_ability or not _demand(rule,r.before)
                    or not _technology_authorized(world,state,rule,s.faction,s.actor,r.turn,rights_cache)
                    or (r.stage,r.changes,r.net,r.merit,r.proof)!=_solve(world,rule,p.merit,s,r)):
                raise ValueError("invalid URE opportunity proof or merit")
        for entry in ([s,r] if r else [s]):
            if not set(entry.audience)<=set(people) or (entry.stage in {"success","failure"}
                    and (not p.merit or not p.merit.report_to_members) and entry.audience!=[entry.actor]):
                raise ValueError("invalid opportunity report audience")
            e=events.get(identity(entry))
            if e is None:
                if len(state.events)<200 or entry.turn>=state.turn_index:
                    raise ValueError("missing opportunity event")
                continue
            if (e.turn_index!=entry.turn or (e.day_index-1)*1440+e.minute_of_day!=entry.minute
                    or e.event_type!="faction_action" or e.actor_ref!=EntityRef(kind="character",id=entry.actor)
                    or e.target_refs!=[EntityRef(kind="faction",id=entry.faction)]
                    or e.source_action_id!=e.id or e.location_id!=entry.location
                    or e.participant_character_ids!=[entry.actor] or e.known_by_character_ids!=entry.audience):
                raise ValueError("invalid accepted opportunity evidence")
