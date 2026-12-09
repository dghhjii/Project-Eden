"""Reviewed standing purchase contracts with actual escrow, stock and delivery.

FactionState owns goods; F2 integer faction accounts own cash. The contract
component owns only outstanding escrow obligations and bounded receipt history.
NPL3/F3 independently recompute the whole detached bundle before acceptance.
"""
from typing import Literal
from pydantic import Field, StrictInt, StrictStr
from app.domain.entities import DomainModel, EntityState, EntityRef, ComponentInstance
from app.schemas import WorldEventRecord
from app.services.oae_organization import policies, permitted
from app.services.npl_resource_capabilities import _protected
from app.services.rule_engine import checked_integer_add
from app.services.world_profile import resolve_world_profile

KIND = "purchase_contract"
CONFIG = "eden_npl3_purchase_contract"
STATE = "eden_npl3_order_state"
ORDER_STEPS = frozenset({"order_open", "order_deliver", "order_cancel"})
MAX_RECORDS = 64


class Contract(DomainModel):
    seller_faction: StrictStr = Field(min_length=1, max_length=64)
    buyer_faction: StrictStr = Field(min_length=1, max_length=64)
    seller_actor: StrictStr = Field(min_length=1, max_length=64)
    buyer_actor: StrictStr = Field(min_length=1, max_length=64)
    goods: StrictStr = Field(min_length=1, max_length=64)
    cash_attribute: StrictStr = Field(min_length=1, max_length=64)
    unit_price: StrictInt = Field(ge=1, le=10**7)
    max_quantity: StrictInt = Field(ge=1, le=100)


class Order(DomainModel):
    id: StrictStr = Field(pattern=r"^npl3-order-[0-9a-f]{40}$")
    occurrence: StrictStr = Field(pattern=r"^npl3-[0-9a-f]{48}$")
    index: StrictInt = Field(ge=0, le=255)
    quantity: StrictInt = Field(ge=1, le=100)
    opened_turn: StrictInt = Field(ge=1)
    status: Literal["open", "delivered", "cancelled"] = "open"
    settled_turn: StrictInt | None = Field(default=None, ge=1)
    settlement: StrictStr | None = Field(default=None, max_length=96)


class Book(DomainModel):
    fingerprint: StrictStr = Field(pattern=r"^[0-9a-f]{64}$")
    records: list[Order] = Field(default_factory=list, max_length=MAX_RECORDS)


def contracts(world):
    from app.services.npl3_mechanism import digest
    entities = [e for e in world.world_bible.entities if e.ref.kind == KIND or CONFIG in e.components]
    if not entities:
        return {}
    if len(entities) > 16:
        raise ValueError("purchase contract capacity")
    orgs = policies(world)
    package = resolve_world_profile(world.world_bible).rule_package
    factions = {f.id:f for f in world.world_bible.factions}
    actors = {c.id:c for c in world.world_bible.characters}
    result = {}
    for entity in entities:
        if (entity.ref.kind != KIND or set(entity.components) != {CONFIG}
                or entity.components[CONFIG].schema_version != 1 or entity.attribute_schema
                or entity.provenance.source_kind != "creative_addition"
                or not entity.provenance.note.strip() or len(entity.ref.id)>64 or entity.ref.id in result):
            raise ValueError("purchase contract must be reviewed")
        spec = Contract.model_validate(entity.components[CONFIG].data)
        account = package.attributes.get(spec.cash_attribute) if package else None
        if (spec.seller_faction == spec.buyer_faction or spec.seller_actor == spec.buyer_actor
                or any(f not in orgs or f not in factions for f in (spec.seller_faction,spec.buyer_faction))
                or any(spec.goods not in factions[f].resources for f in (spec.seller_faction,spec.buyer_faction))
                or any(a not in actors for a in (spec.seller_actor,spec.buyer_actor))
                or account is None or account.kind != "integer" or account.minimum != 0
                or account.maximum is None or spec.cash_attribute in _protected(package)
                or spec.unit_price*spec.max_quantity > account.maximum):
            raise ValueError("invalid contract accounts or parties")
        result[entity.ref.id] = entity,spec,digest([entity.model_dump(mode="json"),account.model_dump(mode="json")])
    return result


def _book(state, entity, fp):
    rows = [r for r in state.entity_states if r.ref==entity.ref]
    if not rows:
        return Book(fingerprint=fp)
    if (len(rows)!=1 or rows[0].attributes or rows[0].location_ref is not None
            or set(rows[0].components)!={STATE} or rows[0].components[STATE].schema_version!=1):
        raise ValueError("invalid purchase book")
    book=Book.model_validate(rows[0].components[STATE].data)
    if book.fingerprint!=fp:
        raise ValueError("purchase contract changed")
    return book


def _id(world, entity, occurrence, index):
    from app.services.npl3_mechanism import digest
    return "npl3-order-"+digest([world.id,entity.ref.storage_key,occurrence,index])[:40]


def _settlement_id(order, status):
    from app.services.npl3_mechanism import digest
    return "npl3-order-close-"+digest([order.id,status])[:40]


def validate_step(world,package,spec,step):
    from app.services.npl3_effects import _expression
    entry=contracts(world).get(step.template_id)
    required={"kind","template_id","minimum_level"}
    if step.kind=="order_open":
        required.add("amount")
    if (entry is None or set(step.model_dump(exclude_none=True))!=required
            or spec.owner_id!=entry[1].seller_actor):
        raise ValueError("order effect requires reviewed seller contract")
    if step.kind=="order_open":
        _expression(world,package,spec,step.amount,receipt_allowed=True)
    elif spec.trigger.kind!="manual":
        raise ValueError("delivery/cancellation requires explicit manual invocation")


def _receipt(state, entity, spec, event_id, turn, status, cause=None):
    from app.services.oae_operations import append_receipt
    labels={"open":"已下单并预留货款","delivered":"交货完成，货款结算","cancelled":"订单取消，预留货款退回"}
    event=WorldEventRecord(id=event_id,turn_index=turn,event_type="story_event",
        summary=f"{entity.name}：{labels[status]}。",actor_ref=entity.ref,
        target_refs=[EntityRef(kind="faction",id=spec.seller_faction),EntityRef(kind="faction",id=spec.buyer_faction)],
        source_action_id=event_id,known_by_character_ids=[spec.seller_actor,spec.buyer_actor],
        caused_by_event_ids=[cause] if cause else [],day_index=state.day_index,
        minute_of_day=state.minute_of_day,world_time=state.world_time)
    append_receipt(state,event)


def validate_snapshot(world,state):
    available=contracts(world)
    for row in state.entity_states:
        if row.ref.kind!=KIND and STATE not in row.components:
            continue
        if row.ref.kind!=KIND or row.ref.id not in available:
            raise ValueError("unbound purchase state")
        entity,spec,fp=available[row.ref.id]
        book=_book(state,entity,fp)
        ids=set()
        for record in book.records:
            if (record.id in ids or record.id!=_id(world,entity,record.occurrence,record.index)
                    or record.quantity>spec.max_quantity or record.opened_turn>state.turn_index
                    or (record.status=="open")!=(record.settled_turn is None)
                    or (record.status=="open")!=(record.settlement is None)
                    or record.settled_turn is not None and not record.opened_turn<record.settled_turn<=state.turn_index):
                raise ValueError("invalid order lifecycle")
            ids.add(record.id)
            events=[(record.id,record.opened_turn,None)]
            if record.status!="open":
                if record.settlement!=_settlement_id(record,record.status):
                    raise ValueError("invalid order settlement identity")
                events.append((record.settlement,record.settled_turn,record.id))
            for eid,turn,cause in events:
                hits=[ev for ev in state.events if ev.id==eid]
                if not hits and len(state.events)==200 and turn<state.turn_index:
                    continue
                if (len(hits)!=1 or hits[0].actor_ref!=entity.ref or hits[0].turn_index!=turn
                        or hits[0].source_action_id!=eid or hits[0].known_by_character_ids!=[spec.seller_actor,spec.buyer_actor]
                        or hits[0].target_refs!=[EntityRef(kind="faction",id=spec.seller_faction),
                                                 EntityRef(kind="faction",id=spec.buyer_faction)]
                        or hits[0].caused_by_event_ids!=([cause] if cause and any(e.id==cause for e in state.events) else [])):
                    raise ValueError("order receipt mismatch")


def apply_step(world,baseline,state,mechanism,owner,step,identity,index,receipt,*,order_id=None,automatic_cancel=False):
    from app.services.npl3_mechanism import evaluate,number
    entity,spec,fp=contracts(world)[step.template_id]
    from app.services.oae2_order_opportunity import reserved_orders
    reserved=reserved_orders(state)
    if (order_id is not None and (step.kind not in {"order_deliver","order_cancel"} or order_id not in reserved)
            or automatic_cancel and (step.kind!="order_cancel" or order_id is None)):
        raise ValueError("automatic order settlement requires exact accepted project")
    if owner!=spec.seller_actor or not automatic_cancel and not permitted(world,state,spec.seller_faction,owner,"trade"):
        raise ValueError("current seller trade authority required")
    if step.kind=="order_open" and not permitted(world,state,spec.buyer_faction,spec.buyer_actor,"trade"):
        raise ValueError("reviewed standing buyer authority no longer active")
    book=_book(state,entity,fp)
    account=resolve_world_profile(world.world_bible).rule_package.attributes[spec.cash_attribute]
    buyer=state.entity_attributes["faction:"+spec.buyer_faction]
    seller=state.entity_attributes["faction:"+spec.seller_faction]
    key=spec.cash_attribute
    from app.services.oae2_authority import operation_allowed
    if step.kind=="order_open":
        quantity=number(evaluate(step.amount,world,baseline,owner,receipt=receipt))
        if not 1<=quantity<=spec.max_quantity or len(book.records)>=MAX_RECORDS:
            raise ValueError("order quantity or retained-book capacity")
        amount=quantity*spec.unit_price
        if (not operation_allowed(world,state,spec.seller_faction,owner,"trade",
                    target=spec.buyer_faction,debits={spec.goods:quantity})
                or not operation_allowed(world,state,spec.buyer_faction,spec.buyer_actor,"trade",
                    target=spec.seller_faction,debits={key:amount})):
            raise ValueError("order exceeds reviewed jurisdiction or debit ceiling")
        record=Order(id=_id(world,entity,identity,index),occurrence=identity,index=index,
                     quantity=quantity,opened_turn=state.turn_index)
        if any(r.id==record.id for r in book.records):
            raise ValueError("duplicate order")
        buyer[key]=checked_integer_add(account,buyer[key],-amount)
        book.records.append(record)
        _receipt(state,entity,spec,record.id,state.turn_index,"open")
        label=f"新增订单{quantity}单位，预留货款{amount}，尚未确认收入"
    else:
        record=next(r for r in book.records if r.status=="open" and r.opened_turn<state.turn_index
                    and (r.id==order_id if order_id is not None else r.id not in reserved))
        amount=record.quantity*spec.unit_price
        if step.kind=="order_deliver":
            if not operation_allowed(world,state,spec.seller_faction,owner,"trade",
                    target=spec.buyer_faction,debits={spec.goods:record.quantity}):
                raise ValueError("delivery exceeds current seller authority")
            src=next(r for r in state.faction_states if r.faction_id==spec.seller_faction)
            dst=next(r for r in state.faction_states if r.faction_id==spec.buyer_faction)
            goods=spec.goods
            if not 0<=src.resource_levels[goods]-record.quantity<=100 or not 0<=dst.resource_levels[goods]+record.quantity<=100:
                raise ValueError("actual delivery stock or destination capacity insufficient")
            seller[key]=checked_integer_add(account,seller[key],amount)
            src.resource_levels[goods]-=record.quantity
            dst.resource_levels[goods]+=record.quantity
            status="delivered"
            label=f"已交货{record.quantity}单位，实收货款{amount}"
        else:
            buyer[key]=checked_integer_add(account,buyer[key],amount)
            status="cancelled"
            label=f"取消订单并退回预留货款{amount}"
        record.status=status
        record.settled_turn=state.turn_index
        record.settlement=_settlement_id(record,status)
        _receipt(state,entity,spec,record.settlement,state.turn_index,status,
                 record.id if any(ev.id==record.id for ev in state.events) else None)
    row=EntityState(ref=entity.ref,components={STATE:ComponentInstance(type_id=STATE,data=book.model_dump(mode="json"))})
    state.entity_states=[r for r in state.entity_states if r.ref!=entity.ref]+[row]
    return label
