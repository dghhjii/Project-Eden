"""NPL3-02 bounded effect adapters over F3's existing accounts and entity catalog.

No extra ledger, scheduler or arbitrary rule evaluation. All operations are
recomputed on a detached snapshot; the containing mechanism owns acceptance.
"""
from __future__ import annotations
from typing import Literal
from pydantic import Field, StrictStr, StrictInt
from app.domain.entities import DomainModel, EntityRef, EntityDefinition, EntityState, ComponentInstance, EntityProvenance
from app.schemas import InventoryItem
from app.services.npl_resource_capabilities import _protected
from app.services.rule_engine import checked_integer_add
from app.services.world_profile import resolve_world_profile

TEMPLATE = "eden_npl3_asset_template"
ASSET = "eden_npl3_asset_state"
PREFIX = "npl3asset-"
MAX_ASSETS = 100


class AssetTemplate(DomainModel):
    kind: Literal["item", "ability", "asset"]
    rule_id: StrictStr | None = Field(default=None, max_length=64)


class AssetRecord(DomainModel):
    template_id: StrictStr = Field(min_length=1, max_length=64)
    owner: StrictStr = Field(min_length=1, max_length=64)
    receipt: StrictStr = Field(pattern=r"^npl3-[0-9a-f]{48}$")
    turn: StrictInt = Field(ge=1)
    index: StrictInt = Field(ge=0, le=31)
    template_digest: StrictStr = Field(pattern=r"^[0-9a-f]{64}$")
    retired: bool = False


def templates(world):
    from app.services.npl3_mechanism import digest
    result = {}
    package = resolve_world_profile(world.world_bible).rule_package
    for entity in world.world_bible.entities:
        if ASSET in entity.components or entity.ref.id.startswith(PREFIX):
            raise ValueError("runtime asset namespace is reserved")
        if TEMPLATE not in entity.components:
            continue
        if (set(entity.components) != {TEMPLATE} or entity.components[TEMPLATE].schema_version != 1
                or entity.provenance.source_kind != "creative_addition" or not entity.provenance.note.strip()
                or entity.ref.id in result or len(result) >= 32 or len(entity.ref.id) > 64):
            raise ValueError("invalid reviewed asset template")
        spec = AssetTemplate.model_validate(entity.components[TEMPLATE].data)
        if (spec.kind != entity.ref.kind or (spec.kind == "ability") != bool(spec.rule_id)
                or spec.rule_id is not None and (package is None or spec.rule_id not in package.actions)):
            raise ValueError("asset template kind or consumer mismatch")
        result[entity.ref.id] = entity, spec, digest(entity.model_dump(mode="json"))
    return result


def asset_ref(world, record, kind):
    from app.services.npl3_mechanism import digest
    return EntityRef(kind=kind, id=PREFIX+digest([world.id,record.template_id,record.receipt,record.index])[:40])


def runtime_assets(world,state):
    if not state.entity_states:
        return ()
    rows = [row for row in state.entity_states if ASSET in row.components or row.ref.id.startswith(PREFIX)]
    if not rows:
        return ()
    if len(rows) > MAX_ASSETS:
        raise ValueError("runtime asset capacity")
    available = templates(world)
    result = []
    for row in rows:
        if set(row.components) != {ASSET} or row.components[ASSET].schema_version != 1 or row.location_ref is not None:
            raise ValueError("invalid runtime asset state")
        record = AssetRecord.model_validate(row.components[ASSET].data)
        if record.template_id not in available:
            raise ValueError("unknown runtime asset template")
        template,spec,fp = available[record.template_id]
        if (record.template_digest != fp or row.ref != asset_ref(world,record,spec.kind)
                or record.turn > state.turn_index or sum(c.id==record.owner for c in world.world_bible.characters)!=1):
            raise ValueError("invalid asset identity")
        result.append(EntityDefinition(ref=row.ref,name=template.name,description=template.description,
            provenance=EntityProvenance(note="Reviewed runtime asset instance"),
            tags=["npl3_asset"],attribute_schema=template.attribute_schema))
    return tuple(result)


def validate_assets(world,state):
    from app.services.npl3_mechanism import player
    runtime_assets(world,state)
    known = {}
    for row in state.entity_states:
        if ASSET not in row.components:
            continue
        rec = AssetRecord.model_validate(row.components[ASSET].data)
        source = next((e for e in state.events if e.id==rec.receipt),None)
        if source is not None and (source.turn_index!=rec.turn or source.actor_ref is None
                or source.actor_ref.kind!="custom_mechanism" or source.target_refs!=[EntityRef(kind="character",id=rec.owner)]):
            raise ValueError("runtime asset receipt mismatch")
        if source is None and (len(state.events)<200 or rec.turn>=state.turn_index):
            raise ValueError("runtime asset receipt missing")
        if row.ref.kind == "item":
            known[row.ref.id] = rec
    for item in state.inventory:
        if item.item_id.startswith(PREFIX):
            rec = known.get(item.item_id)
            if rec is None or rec.retired or rec.owner!=player(world) or item.quantity!=1 or item.acquired_turn!=rec.turn:
                raise ValueError("unbacked runtime inventory asset")
    for key,rec in known.items():
        if not rec.retired and rec.owner==player(world) and sum(i.item_id==key for i in state.inventory)!=1:
            raise ValueError("runtime item missing actual inventory identity")


def level_for(growth,experience):
    return 1+sum(experience>=threshold for threshold in growth.thresholds) if growth else 1


def _expression(world,package,spec,expr,*,unit=None,receipt_allowed=False):
    from app.services.npl3_mechanism import validate_expr,expression_unit,expression_ops
    validate_expr(expr,package,world,member_reads=spec.member_reads)
    actual=expression_unit(expr,package)
    if actual is not None and actual!=unit:
        raise ValueError("effect unit mismatch")
    if "event_delta" in expression_ops(expr) and not (receipt_allowed and spec.trigger.kind=="event" and spec.trigger.event_type=="rule_action"):
        raise ValueError("unbound numeric event feedback")


def _attribute(package,key):
    attr=package.attributes.get(key)
    if (attr is None or attr.kind!="integer" or attr.minimum is None or attr.maximum is None or key in _protected(package)):
        raise ValueError("unknown, protected or unbounded effect account")
    return attr


def _validate_step(world,package,spec,step,*,cost=False):
    if cost and (step.kind not in {"debit","consume_asset"} or step.minimum_level!=1):
        raise ValueError("costs must be unconditional debits")
    if step.kind in {"create_asset","consume_asset"}:
        if step.template_id not in templates(world) or any(v is not None for v in (step.attribute,step.amount,step.target_id,step.source_attribute)):
            raise ValueError("asset operation requires an existing reviewed template")
        if step.kind=="create_asset" and cost:
            raise ValueError("cannot create a cost")
        return
    if step.template_id is not None:
        raise ValueError("unexpected asset template")
    attr=_attribute(package,step.attribute)
    if step.kind=="copy_attribute":
        source=_attribute(package,step.source_attribute)
        if step.amount is not None or source.unit!=attr.unit or step.target_id is not None:
            raise ValueError("attribute copy must preserve units and ownership")
    else:
        if step.source_attribute is not None or step.amount is None:
            raise ValueError("missing or unexpected amount")
        _expression(world,package,spec,step.amount,unit=attr.unit,receipt_allowed=True)
    if step.kind=="transfer":
        if step.target_id==spec.owner_id or sum(c.id==step.target_id for c in world.world_bible.characters)!=1:
            raise ValueError("transfer target must be distinct existing actor")
    elif step.target_id is not None:
        raise ValueError("unapproved target write")


def validate_extended_spec(world,package,spec):
    from app.services.npl3_modifiers import validate_modifier
    if (spec.attribute_id is not None or spec.transferable or spec.trigger.catch_up
            or spec.amount.op!="const" or spec.amount.value!=1):
        raise ValueError("extended mechanisms use only their explicit effect plan")
    if spec.authority=="modifier":
        if (spec.bundle is not None or not spec.modifiers or spec.trigger.kind!="manual"
                or spec.trigger.cooldown_minutes or spec.acquire_event_id is not None):
            raise ValueError("passive modifier requires manual activation lifecycle without occurrence")
        for modifier in spec.modifiers:
            validate_modifier(world,package,spec,modifier)
        return
    if spec.authority!="bundle" or spec.bundle is None or spec.modifiers is not None:
        raise ValueError("explicit effect bundle required")
    bundle=spec.bundle
    if not (bundle.costs or bundle.effects or bundle.rewards or bundle.growth):
        raise ValueError("empty effect bundle")
    for step in bundle.costs:
        _validate_step(world,package,spec,step,cost=True)
    for step in bundle.effects:
        _validate_step(world,package,spec,step)
    if bundle.rewards:
        pool=bundle.rewards
        ids={option.id for option in pool.options}
        if len(ids)!=len(pool.options) or (pool.pity_after is None)!=(pool.pity_id is None) or pool.pity_id is not None and pool.pity_id not in ids:
            raise ValueError("invalid reward pool")
        for option in pool.options:
            _expression(world,package,spec,option.weight,receipt_allowed=True)
            if option.eligibility is not None:
                _expression(world,package,spec,option.eligibility,receipt_allowed=True)
            for step in option.effects:
                _validate_step(world,package,spec,step)
    if bundle.growth:
        growth=bundle.growth
        if growth.thresholds!=sorted(set(growth.thresholds)) or any(not 1<=n<=10**9 for n in growth.thresholds):
            raise ValueError("growth thresholds must be increasing bounded integers")
        _expression(world,package,spec,growth.experience,receipt_allowed=True)


def _draw(world,spec,cursor,owner,identity,fp,eligible):
    from app.services.ure_math import ReplayIdentity,Probability,sample_replay
    from app.services.npl3_mechanism import digest
    total=sum(weight for _,weight in eligible)
    if total<=0:
        raise ValueError("no eligible reward")
    for index,(option,weight) in enumerate(eligible):
        # Sequential exact conditional probabilities, independent replay substreams.
        replay=ReplayIdentity(world.id,"ephemeral","ephemeral",identity,"character:"+owner,
            "npl3-reward-"+str(index),2,digest([cursor.count,cursor.pity,[(o.id,w) for o,w in eligible]]),fp)
        if sample_replay(Probability(weight,total),replay).accepted:
            return option
        total-=weight
    raise ValueError("reward selection exhausted")


def _apply_step(world,baseline,state,spec,owner,step,receipt,identity,index,level,package):
    from app.services.npl3_mechanism import evaluate,number,player
    if step.minimum_level>level:
        return None
    if step.kind in {"create_asset","consume_asset"}:
        entity,template,fp=templates(world)[step.template_id]
        if template.kind=="item" and owner!=player(world):
            raise ValueError("no NPC inventory consumer")
        if step.kind=="create_asset":
            if len([r for r in state.entity_states if ASSET in r.components])>=MAX_ASSETS:
                raise ValueError("asset capacity")
            record=AssetRecord(template_id=step.template_id,owner=owner,receipt=identity,
                turn=state.turn_index,index=index,template_digest=fp)
            ref=asset_ref(world,record,template.kind)
            if any(r.ref==ref for r in state.entity_states):
                raise ValueError("asset replay")
            attrs={k:v.default for k,v in entity.attribute_schema.items()}
            state.entity_states.append(EntityState(ref=ref,attributes=attrs,components={
                ASSET:ComponentInstance(type_id=ASSET,data=record.model_dump(mode="json"))}))
            if template.kind=="item":
                if len(state.inventory)>=100:
                    raise ValueError("inventory capacity")
                state.inventory.append(InventoryItem(item_id=ref.id,name=entity.name[:80],
                    description=entity.description[:240],quantity=1,acquired_turn=state.turn_index))
            return "获得"+entity.name
        rows=[(r,AssetRecord.model_validate(r.components[ASSET].data)) for r in state.entity_states if ASSET in r.components]
        row,record=next((r,rec) for r,rec in sorted(rows,key=lambda pair:pair[0].ref.storage_key)
                        if not rec.retired and rec.owner==owner and rec.template_id==step.template_id
                        and rec.turn<state.turn_index)
        if template.kind=="item" and not any(i.item_id==row.ref.id for i in state.inventory):
            raise ValueError("missing actual inventory item")
        row.components[ASSET]=ComponentInstance(type_id=ASSET,data=record.model_copy(update={"retired":True}).model_dump(mode="json"))
        if template.kind=="item":
            state.inventory=[i for i in state.inventory if i.item_id!=row.ref.id]
        return "消耗"+entity.name
    attr=_attribute(package,step.attribute)
    values=state.entity_attributes["character:"+owner]
    old=values[step.attribute]
    attr.check(old)
    if step.kind=="copy_attribute":
        new=values[step.source_attribute]
        attr.check(new)
        values[step.attribute]=new
        return attr.label+"复制"
    # Costs/effects read the same pre-occurrence snapshot, never recursively
    # multiply their own newly-created resources.
    amount=number(evaluate(step.amount,world,baseline,owner,receipt=receipt))
    if not 0<=amount<=10**9:
        raise ValueError("invalid bounded effect quantity")
    if step.kind=="set":
        attr.check(amount)
        values[step.attribute]=amount
    elif step.kind=="transfer":
        if amount<=0 or old<amount:
            raise ValueError("insufficient transfer balance")
        recipient=state.entity_attributes["character:"+step.target_id]
        # Only voluntary gift out of the holder's actual balance; no forced debit.
        recipient[step.attribute]=checked_integer_add(attr,recipient[step.attribute],amount)
        values[step.attribute]=checked_integer_add(attr,old,-amount)
    else:
        values[step.attribute]=checked_integer_add(attr,old,amount if step.kind=="credit" else -amount)
    return f"{attr.label}{values[step.attribute]-old:+d}"


def preview_bundle(world,state,spec,cursor,owner,identity,fp,*,receipt=None):
    from app.services.npl3_mechanism import evaluate,digest,number
    package=resolve_world_profile(world.world_bible).rule_package
    bundle=spec.bundle
    growth=bundle.growth
    level=level_for(growth,cursor.experience)
    if growth and growth.required_task_id:
        task=next(t for t in state.tasks if t.id==growth.required_task_id and owner in t.owner_character_ids)
        if task.progress<growth.required_progress or (growth.required_progress==100 and task.status!="completed"):
            raise ValueError("growth task not completed")
    candidate=state.model_copy(deep=True)
    selected=None
    pity=cursor.pity
    if bundle.rewards:
        pool=bundle.rewards
        eligible=[]
        for option in pool.options:
            if option.minimum_level>level or option.eligibility is not None and not evaluate(option.eligibility,world,state,owner,receipt=receipt):
                continue
            weight=number(evaluate(option.weight,world,state,owner,receipt=receipt))
            if not 0<=weight<=10**9:
                raise ValueError("invalid reward weight")
            if weight:
                eligible.append((option,weight))
        if pool.pity_after is not None and pity+1>=pool.pity_after:
            selected=next((o for o,w in eligible if o.id==pool.pity_id),None)
            if selected is None:
                raise ValueError("pity reward not eligible")
        else:
            selected=_draw(world,spec,cursor,owner,identity,fp,eligible)
        pity=0 if selected.id==pool.pity_id else min(100000,pity+1)
    steps=[*bundle.costs,*bundle.effects,*(selected.effects if selected else ())]
    labels=[]
    for i,step in enumerate(steps):
        label=_apply_step(world,state,candidate,spec,owner,step,receipt,identity,i,level,package)
        if label is not None:
            labels.append(label)
    xp=cursor.experience
    if growth:
        gain=number(evaluate(growth.experience,world,state,owner,receipt=receipt))
        if not 0<=gain<=10**9 or xp+gain>10**9:
            raise ValueError("experience bound")
        xp+=gain
        labels.append(f"经验+{gain}，等级{level_for(growth,xp)}")
    if not labels:
        raise ValueError("no eligible effect")
    extra={"experience":xp,"pity":pity,"last_reward":selected.id if selected else None}
    summary="；".join(labels)
    commitment=digest([candidate.entity_attributes,[i.model_dump(mode="json") for i in candidate.inventory],
        [row.model_dump(mode="json") for row in candidate.entity_states],extra,summary])
    return candidate,summary,extra,commitment


def ability_rule_available(world,state,owner,rule_id):
    if not any(TEMPLATE in item.components for item in world.world_bible.entities):
        return True
    ids={key for key,(_,spec,_) in templates(world).items() if spec.kind=="ability" and spec.rule_id==rule_id}
    if not ids:
        return True
    return any(rec.owner==owner and not rec.retired and rec.template_id in ids
        for row in state.entity_states if ASSET in row.components
        for rec in [AssetRecord.model_validate(row.components[ASSET].data)])
