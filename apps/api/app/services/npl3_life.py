"""Opt-in actor vitality/lifespan using real F2 accounts and F3 game time.

No parallel simulation clock or invented wounds. The world explicitly selects
the bounded health account. Ordinary rule settlement remains authoritative.
"""
from pydantic import Field, StrictInt, StrictStr
from app.domain.entities import DomainModel,EntityRef,EntityState,ComponentInstance
from app.services.opportunity_rules import clock
from app.services.rule_engine import checked_integer_add
from app.services.world_profile import resolve_world_profile
from app.services.npl_resource_capabilities import _protected

KIND="life_policy"
CONFIG="eden_npl3_life_policy"
STATE="eden_npl3_life_state"
LIFE_STEPS=frozenset({"life_restore","life_extend","life_protect","life_revive"})
YEAR=365*1440
MAX_EXTENSION=10000*YEAR


class Policy(DomainModel):
    owner_id: StrictStr=Field(min_length=1,max_length=64)
    health_attribute: StrictStr=Field(min_length=1,max_length=64)
    controller_id: StrictStr|None=Field(default=None,min_length=1,max_length=64)
    initial_age_years: StrictInt=Field(ge=0,le=10000)
    lifespan_years: StrictInt=Field(ge=1,le=10000)


class LifeState(DomainModel):
    fingerprint: StrictStr=Field(pattern=r"^[0-9a-f]{64}$")
    extended_minutes: StrictInt=Field(default=0,ge=0,le=MAX_EXTENSION)
    protected_until: StrictInt=Field(default=0,ge=0)
    last_receipt: StrictStr=Field(pattern=r"^npl3-[0-9a-f]{48}$")
    last_turn: StrictInt=Field(ge=1)
    last_controller: StrictStr|None=Field(default=None,min_length=1,max_length=64)


def policies(world):
    rows=[e for e in world.world_bible.entities if e.ref.kind==KIND or CONFIG in e.components]
    if not rows:
        return {}
    from app.services.npl3_mechanism import player,digest
    from app.services.npl3_spawn import templates as spawn_templates
    if len(rows)>32:
        raise ValueError("life policy capacity")
    native={c.id for c in world.world_bible.characters}
    future={c.id for _,spec,_ in spawn_templates(world).values() for c in spec.characters}
    package=resolve_world_profile(world.world_bible).rule_package
    result={}
    for entity in rows:
        if (entity.ref.kind!=KIND or set(entity.components)!={CONFIG} or entity.attribute_schema
                or entity.components[CONFIG].schema_version!=1
                or entity.provenance.source_kind!="creative_addition" or not entity.provenance.note.strip()):
            raise ValueError("life policy must be reviewed")
        spec=Policy.model_validate(entity.components[CONFIG].data)
        attr=package.attributes.get(spec.health_attribute) if package else None
        if (spec.owner_id not in native|future or spec.owner_id in result
                or spec.controller_id is not None and spec.controller_id!=player(world)
                or spec.initial_age_years>=spec.lifespan_years
                or attr is None or attr.kind!="integer" or attr.minimum!=0
                or attr.maximum is None or attr.default<=0 or spec.health_attribute in _protected(package)):
            raise ValueError("life policy needs reviewed positive bounded actor vitality")
        result[spec.owner_id]=(entity,spec,attr,digest([entity.model_dump(mode="json"),attr.model_dump(mode="json")]))
    return result


def policy(world,owner=None):
    from app.services.npl3_mechanism import player
    return policies(world).get(owner if owner is not None else player(world))

def _record(state,entity,fp):
    rows=[r for r in state.entity_states if r.ref==entity.ref]
    if not rows:
        return None
    if (len(rows)!=1 or rows[0].attributes or rows[0].location_ref is not None
            or set(rows[0].components)!={STATE} or rows[0].components[STATE].schema_version!=1):
        raise ValueError("invalid life state")
    record=LifeState.model_validate(rows[0].components[STATE].data)
    if record.fingerprint!=fp or record.last_turn>state.turn_index:
        raise ValueError("life policy changed or future record")
    return record


def _status(world,state,entry,at_minute=None):
    entity,spec,attr,fp=entry
    from app.services.npl3_spawn import PREFIX,birth_minute
    born=birth_minute(world,state,spec.owner_id) if spec.owner_id.startswith(PREFIX) else 480
    if born is None:
        return None
    record=_record(state,entity,fp)
    hp=state.entity_attributes["character:"+spec.owner_id][spec.health_attribute]
    attr.check(hp)
    now=clock(state) if at_minute is None else at_minute
    age=spec.initial_age_years*YEAR+max(0,now-born)
    deadline=spec.lifespan_years*YEAR+(record.extended_minutes if record else 0)
    protection=record.protected_until if record else 0
    age_dead=age>=deadline
    return {"health":hp,"age_minutes":age,"lifespan_minutes":deadline,
            "protected_until":protection,"age_dead":age_dead,
            "dead":age_dead or (hp==0 and now>=protection)}


def status(world,state,owner=None):
    entry=policy(world,owner)
    return _status(world,state,entry) if entry is not None else None


def dead(world,state,owner=None):
    value=status(world,state,owner)
    return value is not None and value["dead"]


def dead_ids(world,state,at_minute=None):
    return {owner for owner,entry in policies(world).items()
            if (value:=_status(world,state,entry,at_minute)) is not None and value["dead"]}


def reconcile_presence(world,state):
    if not policies(world):
        return
    from app.services.npl3_spawn import project_world
    from app.services.state_transition import resolve_npc_presence
    world=project_world(world,state)
    state.npc_presence=resolve_npc_presence(world,state.day_index,state.minute_of_day,state.npc_travel,life_state=state)

def revival_spec(spec,owner=None):
    return (spec.authority=="bundle" and spec.trigger.kind=="manual" and spec.bundle is not None
            and len(spec.bundle.effects)==1 and spec.bundle.effects[0].kind=="life_revive"
            and (owner is None or (spec.bundle.effects[0].target_id or spec.owner_id)==owner)
            and spec.bundle.rewards is None and spec.bundle.growth is None)


def revival_command(world,state,text):
    from app.services.npl3_mechanism import parse_command,configs
    parsed=parse_command(text)
    if parsed is None or parsed[1]!="使用":
        return False
    item=configs(world,state).get(parsed[0])
    from app.services.npl3_mechanism import player
    return item is not None and revival_spec(item[1],player(world))


def validate_step(world,package,mechanism,step):
    from app.services.npl3_effects import _expression
    target=step.target_id or mechanism.owner_id
    entry=policy(world,target)
    fields={"kind","minimum_level"}
    if step.target_id is not None:
        fields.add('target_id')
    if target!=mechanism.owner_id and (entry is None or entry[1].controller_id!=mechanism.owner_id or mechanism.trigger.kind!='manual'):
        raise ValueError('life target requires reviewed controller')
    if step.kind=="life_restore":
        fields.add("amount")
    elif step.kind in {"life_extend","life_protect"}:
        fields.add("duration_minutes")
    elif step.duration_minutes is not None:
        fields.add("duration_minutes")
    if (entry is None or set(step.model_dump(exclude_none=True))!=fields):
        raise ValueError("life effect requires exact reviewed owner policy")
    if step.kind=="life_restore":
        _expression(world,package,mechanism,step.amount,unit=entry[2].unit,receipt_allowed=True)
    if step.kind=="life_revive" and (not revival_spec(mechanism) or step.minimum_level!=1):
        raise ValueError("revival must be an isolated manual effect")


def validate_snapshot(world,state):
    available=policies(world)
    rows=[r for r in state.entity_states if r.ref.kind==KIND or STATE in r.components]
    refs={entry[0].ref.storage_key:entry for entry in available.values()}
    if any(row.ref.storage_key not in refs for row in rows):
        raise ValueError("unbound life state")
    for owner,entry in available.items():
        entity,spec,attr,fp=entry
        actual=_status(world,state,entry)
        record=_record(state,entity,fp)
        if actual is None:
            if record is not None:
                raise ValueError("life state for inactive actor")
            continue
        if actual["dead"] and any(p.character_id==owner for p in state.npc_presence):
            raise ValueError("dead actor cannot have active presence")
        if record is None:
            continue
        if record.protected_until>clock(state)+5256000:
            raise ValueError("invalid life protection horizon")
        controller=record.last_controller or owner
        if controller not in {owner,spec.controller_id}:
            raise ValueError("unreviewed life controller")
        hits=[e for e in state.events if e.id==record.last_receipt]
        if not hits and len(state.events)==200 and record.last_turn<state.turn_index:
            continue
        if (len(hits)!=1 or hits[0].turn_index!=record.last_turn or hits[0].actor_ref is None
                or hits[0].actor_ref.kind!="custom_mechanism" or hits[0].source_action_id!=record.last_receipt
                or hits[0].known_by_character_ids!=[controller]):
            raise ValueError("life receipt mismatch")

def apply_step(world,baseline,state,owner,step,identity,receipt):
    from app.services.npl3_mechanism import evaluate,number
    target=step.target_id or owner
    entity,spec,attr,fp=policy(world,target)
    if owner not in {spec.owner_id,spec.controller_id}:
        raise ValueError("life owner/controller required")
    actual=status(world,state,target)
    if actual is None:
        raise ValueError('life target not active')
    record=_record(state,entity,fp) or LifeState(fingerprint=fp,last_receipt=identity,last_turn=state.turn_index)
    values=state.entity_attributes["character:"+target]
    key=spec.health_attribute
    if step.kind=="life_revive":
        if not actual["dead"]:
            raise ValueError("living actor cannot revive")
        if actual["age_dead"]:
            extra=step.duration_minutes or 0
            if actual["age_minutes"]>=actual["lifespan_minutes"]+extra:
                raise ValueError("revival must restore sufficient remaining lifespan")
            record.extended_minutes+=extra
        elif step.duration_minutes:
            raise ValueError("no lifespan extension needed for health-only revival")
        values[key]=attr.maximum
        record.protected_until=0
        label="复活，生命恢复"
    elif actual["dead"]:
        raise ValueError("dead actor requires explicit revival")
    elif step.kind=="life_restore":
        amount=number(evaluate(step.amount,world,baseline,owner,receipt=receipt))
        if not 1<=amount<=10**9 or values[key]>=attr.maximum:
            raise ValueError("no restorative effect")
        gain=min(amount,attr.maximum-values[key])
        values[key]=checked_integer_add(attr,values[key],gain)
        label=f"恢复生命{gain}"
    elif step.kind=="life_extend":
        record.extended_minutes+=step.duration_minutes
        label=f"寿命延长{step.duration_minutes}游戏分钟"
    else:
        until=clock(state)+step.duration_minutes
        if until<=record.protected_until:
            raise ValueError("protection would not extend")
        record.protected_until=until
        label="暂时豁免生命值归零造成的死亡（不豁免寿尽）"
    if record.extended_minutes>MAX_EXTENSION:
        raise ValueError("lifespan extension capacity")
    record.last_turn=state.turn_index
    record.last_receipt=identity
    record.last_controller=owner
    # Revalidate model_copy/assignment-derived values before acceptance.
    record=LifeState.model_validate(record.model_dump(mode="json"))
    row=EntityState(ref=entity.ref,components={STATE:ComponentInstance(type_id=STATE,data=record.model_dump(mode="json"))})
    state.entity_states=[r for r in state.entity_states if r.ref!=entity.ref]+[row]
    return label
