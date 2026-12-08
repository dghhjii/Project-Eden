"""Opt-in private places: real location, exclusive stock and existing work rules.

The authored space owns only its independent inventory and return anchor.
Movement, work math, turn clock and persistence remain with F2/F3/URE.
"""
from pydantic import Field, StrictInt, StrictStr
from app.domain.entities import DomainModel, EntityRef, EntityState, ComponentInstance
from app.schemas import InventoryItem

KIND = "private_space"
CONFIG = "eden_npl3_private_space"
STATE = "eden_npl3_space_state"
SPACE_STEPS = frozenset({"space_enter","space_exit","space_store","space_take"})


class Space(DomainModel):
    owner_id: StrictStr = Field(min_length=1,max_length=64)
    location_id: StrictStr = Field(min_length=1,max_length=64)
    capacity: StrictInt = Field(ge=1,le=1000)
    work_rules: list[StrictStr] = Field(default_factory=list,max_length=8)


class StoredItem(DomainModel):
    item_id: StrictStr = Field(min_length=1,max_length=64)
    name: StrictStr = Field(min_length=1,max_length=80)
    description: StrictStr = Field(default="",max_length=2000)
    quantity: StrictInt = Field(ge=1,le=99)
    acquired_turn: StrictInt = Field(ge=0)


class SpaceState(DomainModel):
    fingerprint: StrictStr = Field(pattern=r"^[0-9a-f]{64}$")
    items: list[StoredItem] = Field(default_factory=list,max_length=100)
    return_location: StrictStr | None = Field(default=None,max_length=64)
    last_receipt: StrictStr = Field(pattern=r"^npl3-[0-9a-f]{48}$")
    last_turn: StrictInt = Field(ge=1)


def spaces(world):
    entries=[e for e in world.world_bible.entities if e.ref.kind==KIND or CONFIG in e.components]
    if not entries:
        return {}
    from app.services.npl3_mechanism import digest,player
    from app.services.world_profile import resolve_world_profile
    from app.services.rule_engine import ActionRule
    package=resolve_world_profile(world.world_bible).rule_package
    locations=[l.id for l in world.world_bible.locations]
    result={}
    used=set()
    rules=set()
    if len(entries)>8:
        raise ValueError("space capacity")
    for entity in entries:
        if (entity.ref.kind!=KIND or set(entity.components)!={CONFIG}
                or entity.components[CONFIG].schema_version!=1 or entity.attribute_schema
                or entity.provenance.source_kind!="creative_addition" or not entity.provenance.note.strip()
                or entity.ref.id in result or len(entity.ref.id)>64):
            raise ValueError("space must be reviewed")
        spec=Space.model_validate(entity.components[CONFIG].data)
        if (spec.owner_id!=player(world) or locations.count(spec.location_id)!=1
                or spec.location_id==locations[0] or spec.location_id in used
                or any(entry.location_id==spec.location_id for actor in world.world_bible.characters
                       for entry in actor.daily_schedule)
                or len(set(spec.work_rules))!=len(spec.work_rules)
                or set(spec.work_rules)&rules):
            raise ValueError("space requires exclusive non-opening location and reviewed owner")
        for key in spec.work_rules:
            rule=package.actions.get(key) if package else None
            if (type(rule) is not ActionRule or rule.objective_work is None
                    or rule.requires_target or rule.same_location or rule.objective_work_gate is not None
                    or rule.objective_allocation_gate is not None or rule.objective_contest is not None):
                raise ValueError("space work must use existing ordinary objective work")
        used.add(spec.location_id)
        rules.update(spec.work_rules)
        result[entity.ref.id]=(entity,spec,digest(entity.model_dump(mode="json")))
    return result


def private_location_owner(world,location_id):
    return next((spec.owner_id for _,spec,_ in spaces(world).values()
                 if spec.location_id==location_id),None)


def rule_available(world,state,owner,rule_id):
    try:
        for _,spec,_ in spaces(world).values():
            if rule_id in spec.work_rules:
                return owner==spec.owner_id and state.current_location_id==spec.location_id
        return True
    except (ValueError,TypeError,KeyError):
        return False


def _record(state,entity,fp):
    rows=[r for r in state.entity_states if r.ref==entity.ref]
    if not rows:
        return None
    if (len(rows)!=1 or rows[0].attributes or rows[0].location_ref is not None
            or set(rows[0].components)!={STATE} or rows[0].components[STATE].schema_version!=1):
        raise ValueError("invalid space state")
    result=SpaceState.model_validate(rows[0].components[STATE].data)
    if result.fingerprint!=fp:
        raise ValueError("space definition changed")
    return result


def validate_snapshot(world,state):
    available=spaces(world)
    if not available and not any(row.ref.kind==KIND or STATE in row.components for row in state.entity_states):
        return
    private={spec.location_id for _,spec,_ in available.values()}
    stored=set()
    carried={item.item_id for item in state.inventory}
    active=[]
    for row in state.entity_states:
        if row.ref.kind!=KIND and STATE not in row.components:
            continue
        if row.ref.kind!=KIND or row.ref.id not in available:
            raise ValueError("unbound space state")
        entity,spec,fp=available[row.ref.id]
        record=_record(state,entity,fp)
        if (record.last_turn>state.turn_index or sum(i.quantity for i in record.items)>spec.capacity
                or record.return_location is not None and (
                    record.return_location in private
                    or sum(l.id==record.return_location for l in world.world_bible.locations)!=1)):
            raise ValueError("invalid space capacity, anchor or revision")
        if record.return_location is not None:
            active.append(spec.location_id)
        for item in record.items:
            if (item.item_id in carried or item.item_id in stored
                    or item.item_id.startswith("npl3asset-") or item.acquired_turn>state.turn_index):
                raise ValueError("duplicate, unsupported or future stored item")
            stored.add(item.item_id)
        hits=[ev for ev in state.events if ev.id==record.last_receipt]
        if not hits and len(state.events)==200 and record.last_turn<state.turn_index:
            continue
        if (len(hits)!=1 or hits[0].turn_index!=record.last_turn
                or hits[0].actor_ref is None or hits[0].actor_ref.kind!="custom_mechanism"
                or hits[0].source_action_id!=record.last_receipt
                or hits[0].known_by_character_ids!=[spec.owner_id]):
            raise ValueError("space update receipt mismatch")
    if (active!=([state.current_location_id] if state.current_location_id in private else [])
            or any(p.location_id in private for p in state.npc_presence)
            or any(t.to_location_id in private or t.from_location_id in private for t in state.npc_travel)):
        raise ValueError("invalid private location access")


def validate_step(world,mechanism,step):
    entry=spaces(world).get(step.template_id)
    keys={"kind","template_id","minimum_level"}
    if step.kind in {"space_store","space_take"}:
        keys.add("target_id")
    if (entry is None or mechanism.owner_id!=entry[1].owner_id or mechanism.trigger.kind!="manual"
            or set(step.model_dump(exclude_none=True))!=keys
            or step.target_id is not None and step.target_id.startswith("npl3asset-")):
        raise ValueError("space action requires reviewed owner and exact item binding")


def apply_step(world,state,owner,step,identity):
    from app.services.npl_environment_task import location_available
    entity,spec,fp=spaces(world)[step.template_id]
    if owner!=spec.owner_id:
        raise ValueError("private space owner required")
    record=_record(state,entity,fp) or SpaceState(fingerprint=fp,last_receipt=identity,last_turn=state.turn_index)
    if step.kind=="space_enter":
        origin=state.current_location_id
        if (record.return_location is not None or not origin or private_location_owner(world,origin) is not None
                or sum(l.id==origin for l in world.world_bible.locations)!=1
                or not location_available(world,state,spec.location_id,private_owner=owner)):
            raise ValueError("space entry unavailable")
        record.return_location=origin
        state.current_location_id=spec.location_id
        if spec.location_id not in state.explored_location_ids:
            if len(state.explored_location_ids)>=200:
                raise ValueError("explored location capacity")
            state.explored_location_ids.append(spec.location_id)
        label="进入私有空间"
    else:
        if record.return_location is None or state.current_location_id!=spec.location_id:
            raise ValueError("must be inside the private space")
        if step.kind=="space_exit":
            if not location_available(world,state,record.return_location):
                raise ValueError("return anchor unavailable")
            state.current_location_id=record.return_location
            record.return_location=None
            label="离开私有空间"
        elif step.kind=="space_store":
            hits=[i for i in state.inventory if i.item_id==step.target_id]
            if (len(hits)!=1 or any(i.item_id==step.target_id for i in record.items)
                    or len(record.items)>=100 or sum(i.quantity for i in record.items)+hits[0].quantity>spec.capacity):
                raise ValueError("actual inventory or space capacity unavailable")
            item=StoredItem.model_validate(hits[0].model_dump(mode="json"))
            state.inventory=[i for i in state.inventory if i.item_id!=step.target_id]
            record.items.append(item)
            label="存入"+item.name
        else:
            hits=[i for i in record.items if i.item_id==step.target_id]
            if len(hits)!=1 or len(state.inventory)>=100 or any(i.item_id==step.target_id for i in state.inventory):
                raise ValueError("stored item or carry capacity unavailable")
            record.items=[i for i in record.items if i.item_id!=step.target_id]
            state.inventory.append(InventoryItem.model_validate(hits[0].model_dump(mode="json")))
            label="取出"+hits[0].name
    record.last_receipt=identity
    record.last_turn=state.turn_index
    row=EntityState(ref=entity.ref,components={STATE:ComponentInstance(type_id=STATE,data=record.model_dump(mode="json"))})
    state.entity_states=[r for r in state.entity_states if r.ref!=entity.ref]+[row]
    return label
