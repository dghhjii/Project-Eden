"""D06/D07 real standing-order discovery and delivery through NPL3.

NPL3 owns escrow, goods and cash; this journal binds autonomous discovery,
delivery and the resulting D07 merit to the actual immutable order.
No duplicate order book or cash balance.
"""
from typing import Literal
from pydantic import Field, StrictInt, StrictStr
from app.domain.entities import DomainModel,EntityRef,EntityState,EntityDefinition,EntityProvenance,ComponentInstance
from app.schemas import WorldEventRecord

KIND="oae_order_opportunity"
STATE="eden_oae2_order_opportunity_receipt"
PREFIX="oae2-order-work-"
MAX_RECEIPTS=64
MAX_ACTIVE=8


class OrderOpportunityPolicy(DomainModel):
    location_id: StrictStr=Field(min_length=1,max_length=64)
    minutes: StrictInt=Field(default=60,ge=15,le=720)
    cooldown: StrictInt=Field(default=60,ge=15,le=10080)
    buyer_target_stock: StrictInt=Field(ge=1,le=100)
    max_quantity: StrictInt=Field(default=10,ge=1,le=100)
    unit_cost: StrictInt=Field(ge=0,le=10**7)
    buyer_unit_value: StrictInt=Field(ge=1,le=10**7)


class Receipt(DomainModel):
    turn: StrictInt=Field(ge=1)
    minute: StrictInt=Field(ge=0)
    faction: StrictStr
    actor: StrictStr
    contract: StrictStr
    order: StrictStr
    quantity: StrictInt=Field(ge=1,le=100)
    configuration: StrictStr=Field(min_length=64,max_length=64)
    stage: Literal["start","delivered","cancelled"]
    project: StrictStr|None=None
    revenue: StrictInt=Field(default=0,ge=0)
    net: StrictInt=0
    merit: StrictInt=Field(default=0,ge=0,le=100)
    audience: list[StrictStr]=Field(min_length=1,max_length=100)


def identity(r):
    from app.services.oae_operations import digest
    return PREFIX+digest(r.model_dump(mode="json"))[:40]


def records(state):
    from app.services.oae_operations import clock
    if state is None:
        return []
    rows=[]
    for row in state.entity_states:
        if row.ref.kind!=KIND and STATE not in row.components:
            continue
        if (row.ref.kind!=KIND or set(row.components)!={STATE} or row.attributes
                or row.location_ref is not None or row.components[STATE].schema_version!=1):
            raise ValueError("invalid order opportunity record")
        r=Receipt.model_validate(row.components[STATE].data)
        if row.ref.id!=identity(r) or r.turn>state.turn_index or r.minute>clock(state):
            raise ValueError("invalid order opportunity identity")
        rows.append(r)
    if len(rows)>MAX_RECEIPTS or len({(r.turn,r.faction) for r in rows})!=len(rows) or len({(r.turn,r.actor) for r in rows})!=len(rows):
        raise ValueError("order opportunity capacity")
    return sorted(rows,key=lambda r:(r.turn,r.faction,r.actor))


def history(state):
    starts,ends={},{}
    for r in records(state):
        if r.audience!=sorted(set(r.audience)) or r.actor not in r.audience:
            raise ValueError("invalid order credit audience")
        if r.stage=="start":
            if (r.project or r.revenue or r.net or r.merit or r.audience!=[r.actor]
                    or any(s.order==r.order for s in starts.values())
                    or any(k not in ends and (s.faction==r.faction or s.actor==r.actor or s.contract==r.contract)
                           for k,s in starts.items())
                    or len(starts)-len(ends)>=MAX_ACTIVE):
                raise ValueError("invalid order opportunity start")
            starts[identity(r)]=r
        else:
            s=starts.get(r.project)
            if (s is None or r.project in ends or r.turn<=s.turn or r.minute<=s.minute
                    or (r.faction,r.actor,r.contract,r.order,r.quantity,r.configuration)!=
                       (s.faction,s.actor,s.contract,s.order,s.quantity,s.configuration)):
                raise ValueError("invalid order opportunity terminal receipt")
            if r.stage=="cancelled" and (r.revenue or r.net or r.merit or r.audience!=[r.actor]):
                raise ValueError("cancelled orders cannot earn revenue or credit")
            ends[r.project]=r
    return starts,ends


def reserved_orders(state):
    starts,ends=history(state)
    return {r.order for key,r in starts.items() if key not in ends}


def active_actors(state):
    starts,ends=history(state)
    return {r.actor for key,r in starts.items() if key not in ends}


def earned_points(state,faction,actor,viewer=None):
    return sum(r.merit for r in records(state) if r.stage=="delivered" and r.faction==faction
               and r.actor==actor and (viewer is None or viewer in r.audience))


def runtime_definitions(world,state):
    return [EntityDefinition(ref=EntityRef(kind=KIND,id=identity(r)),name="组织订单功绩回执",
        provenance=EntityProvenance(note="F3 accepted funded order opportunity")) for r in records(state)]


def validate_continuation(before,after,*,batch_limit=1):
    old,new=records(before),records(after)
    if new[:len(old)]!=old or len(new)-len(old)>batch_limit or any(r.turn!=after.turn_index for r in new[len(old):]):
        raise ValueError("order opportunity history cannot be rewritten")


def _configuration(rule,merit_rule,fp):
    from app.services.oae_operations import digest
    return digest([rule.model_dump(mode="json"),merit_rule.model_dump(mode="json") if merit_rule else None,fp])


def _occurrence(world,contract,actor,turn,minute):
    from app.services.oae_operations import digest
    return "npl3-"+digest(["oae2-standing-order",world.id,contract,actor,turn,minute])[:48]


def _configurations(world):
    from app.services.oae_organization import policies
    from app.services.npl3_orders import contracts
    orgs=policies(world)
    if not any(p.order_opportunities for p in orgs.values()):
        return {}
    available=contracts(world)
    result={}
    for fid,p in orgs.items():
        for key,rule in p.order_opportunities.items():
            if key not in available:
                raise ValueError("unknown reviewed standing purchase opportunity")
            entity,spec,fp=available[key]
            if (spec.seller_faction!=fid or rule.unit_cost>=spec.unit_price
                    or rule.buyer_unit_value<=spec.unit_price or rule.max_quantity>spec.max_quantity):
                raise ValueError("invalid standing order profit, demand or seller")
            result[key]=(entity,spec,fp,rule,p.merit,_configuration(rule,p.merit,fp))
    return result


def _event(world,state,r,rule):
    title=next(e.name for e in world.world_bible.entities if e.ref==EntityRef(kind="purchase_contract",id=r.contract))
    actor=next(c.name for c in world.world_bible.characters if c.id==r.actor)
    text={"start":"发现已审核的客户采购需求，取得真实订单并预留客户货款",
          "delivered":f"完成交付，实收货款{r.revenue}，扣除审核货物价值后的净收益{r.net}，功绩+{r.merit}",
          "cancelled":"订单取消，货款退回，未确认收入与功绩"}[r.stage]
    return WorldEventRecord(id=identity(r),turn_index=r.turn,event_type="faction_action",
        actor_ref=EntityRef(kind="character",id=r.actor),target_refs=[EntityRef(kind="faction",id=r.faction),
            EntityRef(kind="purchase_contract",id=r.contract)],source_action_id=identity(r),
        participant_character_ids=[r.actor],known_by_character_ids=r.audience,
        location_id=rule.location_id,summary=f"{actor}：{title}，{text}。"[:500],
        caused_by_event_ids=[r.order] if any(e.id==r.order for e in state.events) else [],
        day_index=state.day_index,minute_of_day=state.minute_of_day,world_time=state.world_time,importance=3)


def _append(world,state,r,rule):
    from app.services.oae_operations import append_receipt
    state.entity_states.append(EntityState(ref=EntityRef(kind=KIND,id=identity(r)),
        components={STATE:ComponentInstance(type_id=STATE,data=r.model_dump(mode="json"))}))
    event=_event(world,state,r,rule)
    append_receipt(state,event)
    if r.stage=="delivered":
        row=next(x for x in state.faction_states if x.faction_id==r.faction)
        row.last_event_id=event.id
        row.last_updated_turn=r.turn
        row.cohesion=min(100,row.cohesion+1)
    return state,event


def _apply_order(world,state,contract,actor,kind,*,occurrence,quantity=None,order_id=None,auto_cancel=False):
    from app.services.npl3_mechanism import EffectStep,Expression
    from app.services.npl3_orders import apply_step
    step=EffectStep(kind=kind,template_id=contract,
        amount=Expression(op="const",value=quantity) if quantity is not None else None)
    result=state.model_copy(deep=True)
    apply_step(world,state,result,None,actor,step,occurrence,0,None,
        order_id=order_id,automatic_cancel=auto_cancel)
    return result


def candidate_state(world,previous,state):
    from app.services.npl3_spawn import project_world
    from app.services.npl3_life import dead
    from app.services.oae2_lifecycle import _player,_location,retired
    from app.services.oae_organization import policies,permitted,organization_roster
    from app.services.oae_local_decision import _utility
    from app.services.oae_operations import clock,pause_key
    from app.services.oae2_authority import operation_allowed
    from app.services.npl3_orders import _book,_id
    from app.services.world_profile import resolve_world_profile
    from app.services.oae2_opportunity import history as work_history,records as work_records
    if state.turn_index!=previous.turn_index+1 or not 0<clock(state)-clock(previous)<=720:
        return state,None
    raw=world.world_bible.mechanics.get("eden_oae_organizations",{}).get("organizations",{})
    journal=records(state)
    if not journal and not any(isinstance(p,dict) and p.get("order_opportunities") for p in raw.values()):
        return state,None
    world=project_world(world,state)
    from app.services.oae2_batch import batch_limit, used_this_turn, active_limit
    limit=batch_limit(world)
    used,used_factions,used_actors=used_this_turn(world,state)
    if used>=limit:
        return state,None
    configs=_configurations(world)
    orgs=policies(world)
    starts,ends=history(state)
    active={k:s for k,s in starts.items() if k not in ends}
    now=clock(state)
    player=_player(world)
    people={c.id:c for c in world.world_bible.characters}
    busy={a for e in state.events if e.turn_index==state.turn_index and e.event_type in {
        "npc_action","npc_interaction","rule_action","faction_action"} for a in e.participant_character_ids}
    for key,s in sorted(active.items(),key=lambda x:(x[1].turn,x[0])):
        entity,spec,fp,rule,merit_rule,commitment=configs[s.contract]
        if {s.faction,spec.buyer_faction}&used_factions or {s.actor,spec.buyer_actor}&used_actors:
            continue
        if s.configuration!=commitment:
            raise ValueError("standing order review changed")
        book=_book(state,entity,fp)
        order=next(r for r in book.records if r.id==s.order and r.status=="open")
        invalid=(dead(world,state,s.actor) or dead(world,state,spec.buyer_actor)
                 or retired(state,s.faction) or retired(state,spec.buyer_faction)
                 or not permitted(world,state,s.faction,s.actor,"trade")
                 or state.flags.get(pause_key(s.faction))=="paused"
                 or state.flags.get(pause_key(spec.buyer_faction))=="paused"
                 or now>s.minute+rule.minutes+720)
        if not invalid and now<s.minute+rule.minutes:
            continue
        if not invalid and (s.actor in busy or _location(world,state,s.actor)!=rule.location_id):
            continue
        result=None
        stage="cancelled" if invalid else "delivered"
        if not invalid:
            # No credit until the real NPL3 delivery transfers stock and money.
            try:
                result=_apply_order(world,state,s.contract,s.actor,"order_deliver",
                    occurrence=order.occurrence,order_id=order.id)
            except (ValueError,TypeError,KeyError,StopIteration):
                stage="cancelled"
        if stage=="cancelled":
            try:
                result=_apply_order(world,state,s.contract,s.actor,"order_cancel",
                    occurrence=order.occurrence,order_id=order.id,auto_cancel=True)
            except (ValueError,TypeError,KeyError,StopIteration):
                continue  # Escrow remains intact; retry if refund capacity returns.
        audience=[s.actor]
        revenue=net=points=0
        if stage=="delivered":
            revenue=s.quantity*spec.unit_price
            net=s.quantity*(spec.unit_price-rule.unit_cost)
            if merit_rule:
                points=min(100,net//merit_rule.value_per_point)
                if merit_rule.report_to_members:
                    members,_=organization_roster(world,state,s.faction)
                    audience=sorted(x for x in members if not dead(world,state,x))
        r=Receipt(turn=state.turn_index,minute=now,faction=s.faction,actor=s.actor,contract=s.contract,
            order=s.order,quantity=s.quantity,configuration=s.configuration,stage=stage,
            project=key,revenue=revenue,net=net,merit=points,audience=audience)
        return _append(world,result,r,rule)
    if (len(active)>=active_limit(world,MAX_ACTIVE,4) or len(journal)+len(active)+2>MAX_RECEIPTS
            or len(state.entity_states)+len(active)+3>2000):
        return state,None
    wstarts,wends=work_history(state)
    wactive=[s for k,s in wstarts.items() if k not in wends]
    committed={p.character_id for p in state.npc_plans if p.status in {"active","paused"}}
    committed|={s.actor for s in [*active.values(),*wactive]}
    candidates=[]
    account_defs=resolve_world_profile(world.world_bible).rule_package
    for key,(entity,spec,fp,rule,merit_rule,commitment) in sorted(configs.items()):
        fid,actor,buyer,buyer_actor=spec.seller_faction,spec.seller_actor,spec.buyer_faction,spec.buyer_actor
        if ({fid,buyer}&used_factions or {actor,buyer_actor}&used_actors
                or actor==player or buyer_actor==player or actor in committed or actor in busy or buyer_actor in busy
                or people[actor].simulation_tier=="background" or people[buyer_actor].simulation_tier=="background"
                or dead(world,state,actor) or dead(world,state,buyer_actor)
                or retired(state,fid) or retired(state,buyer)
                or state.flags.get(pause_key(fid))=="paused"
                or state.flags.get(pause_key(buyer))=="paused"
                or any(s.faction==fid or s.contract==key for s in active.values())
                or any(s.faction==fid for s in wactive)
                or _location(world,state,actor)!=rule.location_id or _location(world,state,buyer_actor)!=rule.location_id
                or not permitted(world,state,fid,actor,"trade") or not permitted(world,state,buyer,buyer_actor,"trade")
                or any(s.contract==key and now-ends[k].minute<rule.cooldown for k,s in starts.items() if k in ends)):
            continue
        book=_book(state,entity,fp)
        if len(book.records)>=64 or any(r.status=="open" for r in book.records):
            continue
        rows={r.faction_id:r for r in state.faction_states}
        src,dst=rows[fid].resource_levels[spec.goods],rows[buyer].resource_levels[spec.goods]
        attribute=account_defs.attributes[spec.cash_attribute]
        available=state.entity_attributes["faction:"+buyer][spec.cash_attribute]
        capacity=attribute.maximum-state.entity_attributes["faction:"+fid][spec.cash_attribute]
        quantity=min(rule.max_quantity,src,rule.buyer_target_stock-dst,available//spec.unit_price,capacity//spec.unit_price)
        if quantity<=0:
            continue
        # Do not discard a profitable small order simply because the
        # initially available quantity exceeds a junior officer's ceiling.
        while quantity>0 and (not operation_allowed(world,state,fid,actor,"trade",
                target=buyer,debits={spec.goods:quantity})
                or not operation_allowed(world,state,buyer,buyer_actor,"trade",
                    target=fid,debits={spec.cash_attribute:quantity*spec.unit_price})):
            quantity-=1
        if quantity<=0:
            continue
        seller_gain=quantity*(spec.unit_price-rule.unit_cost)
        buyer_gain=quantity*(rule.buyer_unit_value-spec.unit_price)
        from app.services.npl31_incentives import scaled
        seller_perceived=scaled(world,state,actor,fid,"system.organization.order_gain_bp",seller_gain)
        buyer_perceived=scaled(world,state,buyer_actor,buyer,"system.organization.order_gain_bp",buyer_gain)
        score=min(_utility(people[actor],state,orgs[fid].decision,"trade",seller_perceived),
                  _utility(people[buyer_actor],state,orgs[buyer].decision,"trade",buyer_perceived))
        if score>0:
            candidates.append((-score,key,quantity))
    if not candidates:
        return state,None
    _,key,quantity=min(candidates)
    entity,spec,fp,rule,merit_rule,commitment=configs[key]
    occurrence=_occurrence(world,key,spec.seller_actor,state.turn_index,now)
    order=_id(world,entity,occurrence,0)
    result=_apply_order(world,state,key,spec.seller_actor,"order_open",
        occurrence=occurrence,quantity=quantity)
    r=Receipt(turn=state.turn_index,minute=now,faction=spec.seller_faction,actor=spec.seller_actor,
        contract=key,order=order,quantity=quantity,configuration=commitment,stage="start",audience=[spec.seller_actor])
    return _append(world,result,r,rule)


def validate_snapshot(world,state):
    from app.services.npl3_spawn import project_world
    from app.services.npl3_orders import _book,_id
    raw=world.world_bible.mechanics.get("eden_oae_organizations",{}).get("organizations",{})
    starts,ends=history(state)
    if not starts and not any(isinstance(p,dict) and p.get("order_opportunities") for p in raw.values()):
        return
    world=project_world(world,state)
    configs=_configurations(world)
    people={c.id for c in world.world_bible.characters}
    events={e.id:e for e in state.events}
    for key,s in starts.items():
        entity,spec,fp,rule,merit_rule,commitment=configs[s.contract]
        occurrence=_occurrence(world,s.contract,s.actor,s.turn,s.minute)
        if (s.configuration!=commitment or s.faction!=spec.seller_faction or s.actor!=spec.seller_actor
                or s.quantity>rule.max_quantity or s.order!=_id(world,entity,occurrence,0)):
            raise ValueError("invalid order opportunity contract binding")
        order=next((r for r in _book(state,entity,fp).records if r.id==s.order),None)
        r=ends.get(key)
        if (order is None or order.occurrence!=occurrence or order.quantity!=s.quantity or order.opened_turn!=s.turn
                or order.status!=(r.stage if r else "open") or order.settled_turn!=(r.turn if r else None)):
            raise ValueError("opportunity must bind exact actual NPL3 order lifecycle")
        if r and r.stage=="delivered":
            revenue=s.quantity*spec.unit_price
            net=s.quantity*(spec.unit_price-rule.unit_cost)
            points=min(100,net//merit_rule.value_per_point) if merit_rule else 0
            if (r.minute<s.minute+rule.minutes or r.minute>s.minute+rule.minutes+720
                    or (r.revenue,r.net,r.merit)!=(revenue,net,points)
                    or (not merit_rule or not merit_rule.report_to_members) and r.audience!=[r.actor]):
                raise ValueError("invalid order-derived revenue or merit")
        for entry in ([s,r] if r else [s]):
            if not set(entry.audience)<=people:
                raise ValueError("invalid order report audience")
            e=events.get(identity(entry))
            if e is None:
                if len(state.events)<200 or entry.turn>=state.turn_index:
                    raise ValueError("missing order opportunity report")
                continue
            if (e.turn_index!=entry.turn or (e.day_index-1)*1440+e.minute_of_day!=entry.minute
                    or e.event_type!="faction_action" or e.actor_ref!=EntityRef(kind="character",id=entry.actor)
                    or e.target_refs!=[EntityRef(kind="faction",id=entry.faction),entity.ref]
                    or e.source_action_id!=e.id or e.location_id!=rule.location_id
                    or e.participant_character_ids!=[entry.actor] or e.known_by_character_ids!=entry.audience):
                raise ValueError("invalid accepted order report")
