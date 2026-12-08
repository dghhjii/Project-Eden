"""NPL3-02 bounded effect adapters over F3's existing accounts and entity catalog.

No extra ledger, scheduler or arbitrary rule evaluation. All operations are
recomputed on a detached snapshot; the containing mechanism owns acceptance.
"""
from __future__ import annotations
from typing import Literal
from pydantic import Field, StrictStr, StrictInt, StrictBool
from app.domain.entities import DomainModel, EntityRef, EntityDefinition, EntityState, ComponentInstance, EntityProvenance
from app.schemas import InventoryItem, InventoryEffectRecord, WorldEventRecord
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
    index: StrictInt = Field(ge=0, le=255)
    template_digest: StrictStr = Field(pattern=r"^[0-9a-f]{64}$")
    retired: StrictBool = False
    initial_owner: StrictStr | None = Field(default=None, max_length=64)
    expires_minute: StrictInt | None = Field(default=None, ge=0)
    transfer_receipt: StrictStr | None = Field(default=None, max_length=96)
    transfer_turn: StrictInt | None = Field(default=None, ge=1)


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
                or record.turn > state.turn_index or sum(c.id==record.owner for c in world.world_bible.characters)!=1
                or (record.expires_minute is not None and spec.kind!="ability")
                or (record.transfer_receipt is None)!=(record.transfer_turn is None)
                or (record.transfer_turn or 0)>state.turn_index
                or (record.initial_owner is not None and sum(c.id==record.initial_owner for c in world.world_bible.characters)!=1)
                or ((record.initial_owner or record.owner)!=record.owner)!=(record.transfer_receipt is not None)):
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
                or source.actor_ref.kind!="custom_mechanism" or source.source_action_id!=source.id or not source.target_refs
                or source.target_refs[0]!=EntityRef(kind="character",id=rec.initial_owner or rec.owner)
                or row.ref not in source.target_refs):
            raise ValueError("runtime asset receipt mismatch")
        if source is None and (len(state.events)<200 or rec.turn>=state.turn_index):
            raise ValueError("runtime asset receipt missing")
        if rec.transfer_receipt:
            transfer=next((ev for ev in state.events if ev.id==rec.transfer_receipt),None)
            if transfer is None and (len(state.events)<200 or rec.transfer_turn>=state.turn_index):
                raise ValueError("missing asset transfer receipt")
            if transfer is not None and (transfer.actor_ref!=row.ref or transfer.turn_index!=rec.transfer_turn
                    or transfer.target_refs!=[EntityRef(kind="character",id=rec.owner)]
                    or set(transfer.known_by_character_ids)!={rec.initial_owner,rec.owner}):
                raise ValueError("asset transfer receipt mismatch")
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


def owned_assets(world,state,owner,template_id=None):
    from app.services.opportunity_rules import clock
    rows=[]
    for row in state.entity_states:
        if ASSET not in row.components:
            continue
        record=AssetRecord.model_validate(row.components[ASSET].data)
        if (record.owner==owner and not record.retired and (template_id is None or record.template_id==template_id)
                and (record.expires_minute is None or clock(state)<record.expires_minute)):
            rows.append((row,record))
    return tuple(sorted(rows,key=lambda pair:(pair[1].turn,pair[0].ref.storage_key)))


def asset_receipt_fields(before,after,owner,identity):
    targets=[EntityRef(kind="character",id=owner)]
    old={r.ref.storage_key:r for r in before.entity_states if ASSET in r.components}
    for row in after.entity_states:
        if ASSET in row.components and old.get(row.ref.storage_key)!=row:
            targets.append(row.ref)
    a={i.item_id:i for i in before.inventory}; b={i.item_id:i for i in after.inventory}
    inventory=[]
    for key in sorted(set(a)|set(b)):
        left,right=a.get(key),b.get(key)
        l,r=(left.quantity if left else 0),(right.quantity if right else 0)
        if l!=r:
            inventory.append(InventoryEffectRecord(item_id=key,operation="add" if r>l else "remove",
                owner_character_id=owner,name=(right or left).name[:80],before_quantity=l,after_quantity=r))
    if len(inventory)>16 or len(targets)>25:
        raise ValueError("effect receipt capacity")
    return targets,inventory


def level_for(growth,experience):
    return 1+sum(experience>=threshold for threshold in growth.thresholds) if growth else 1


def _expression(world,package,spec,expr,*,unit=None,receipt_allowed=False):
    from app.services.npl3_mechanism import validate_expr,expression_unit,expression_ops
    validate_expr(expr,package,world,member_reads=spec.member_reads)
    actual=expression_unit(expr,package)
    if actual is not None and actual!=unit:
        raise ValueError("effect unit mismatch")
    if "descendant_delta" in expression_ops(expr):
        raise ValueError("descendant feedback is a dedicated positive grant")
    if "event_delta" in expression_ops(expr) and not (receipt_allowed and spec.trigger.kind=="event" and spec.trigger.event_type=="rule_action"):
        raise ValueError("unbound numeric event feedback")


def _attribute(package,key):
    attr=package.attributes.get(key)
    if (attr is None or attr.kind!="integer" or attr.minimum is None or attr.maximum is None or key in _protected(package)):
        raise ValueError("unknown, protected or unbounded effect account")
    return attr


def _validate_step(world,package,spec,step,*,cost=False):
    if cost and (step.kind not in {"debit","consume_asset","consume_inventory"} or step.minimum_level!=1):
        raise ValueError("costs must be unconditional debits")
    if step.kind=="spawn_group":
        from app.services.npl3_spawn import validate_step as validate_spawn_step
        validate_spawn_step(world,spec,step)
        return
    if step.kind=="lineage_recognize":
        from app.services.npl3_lineage import validate_step as validate_lineage_step
        validate_lineage_step(world,spec,step)
        return
    if step.kind=="inspect_mind":
        from app.services.npl3_insight import validate_step as validate_insight_step
        validate_insight_step(world,spec,step)
        return
    from app.services.npl3_life import LIFE_STEPS, validate_step as validate_life_step
    if step.kind in LIFE_STEPS:
        validate_life_step(world,package,spec,step)
        return
    from app.services.npl3_spaces import SPACE_STEPS, validate_step as validate_space_step
    if step.kind in SPACE_STEPS:
        validate_space_step(world, spec, step)
        return
    from app.services.npl3_orders import ORDER_STEPS, validate_step as validate_order_step
    if step.kind in ORDER_STEPS:
        validate_order_step(world, package, spec, step)
        return
    from app.services.npl3_advanced import ADVANCED_STEPS, validate_step
    if step.kind in ADVANCED_STEPS:
        validate_step(world, package, spec, step)
        return
    if step.quantity is not None:
        if step.kind not in {"create_asset","consume_asset","copy_asset"}:
            raise ValueError("only asset batch creation, copying and consumption accept quantity")
        _expression(world,package,spec,step.quantity,receipt_allowed=True)
    if (step.multiplier_min_bp is None)!=(step.multiplier_max_bp is None):
        raise ValueError("incomplete random multiplier")
    if step.multiplier_min_bp is not None:
        if step.kind not in {"credit","debit","set","transfer"} or step.random_max is not None:
            raise ValueError("random multiplier requires numeric amount and no second random range")
        _expression(world,package,spec,step.multiplier_min_bp,receipt_allowed=True)
        _expression(world,package,spec,step.multiplier_max_bp,receipt_allowed=True)
    asset_kinds={"create_asset","consume_asset","copy_asset","lease_ability","transfer_asset"}
    if step.kind in asset_kinds:
        available=templates(world)
        if step.template_id not in available or any(v is not None for v in (step.attribute,step.amount,step.random_max,step.source_attribute,step.capability,step.operation)):
            raise ValueError("asset operation requires an existing reviewed template")
        if (step.kind=="lease_ability")!=(step.duration_minutes is not None) or (
                step.kind=="lease_ability" and available[step.template_id][1].kind!="ability"):
            raise ValueError("invalid temporary ability grant")
        if step.kind=="transfer_asset":
            if (step.target_id==spec.owner_id or sum(c.id==step.target_id for c in world.world_bible.characters)!=1
                    or available[step.template_id][1].kind=="item"):
                raise ValueError("asset gift requires distinct actor with a real non-inventory asset")
        elif step.target_id is not None:
            raise ValueError("unexpected asset target")
        return
    if step.kind=="consume_inventory":
        if (not step.template_id or step.template_id.startswith(PREFIX)
                or any(v is not None for v in (step.attribute,step.amount,step.random_max,step.target_id,
                    step.source_attribute,step.duration_minutes,step.capability,step.operation))):
            raise ValueError("consume exact existing ordinary inventory item")
        return
    if step.kind=="reviewed_capability":
        if (step.capability is None or step.template_id is None or step.operation is None
                or any(v is not None for v in (step.attribute,step.amount,step.random_max,step.target_id,step.source_attribute,step.duration_minutes))):
            raise ValueError("reviewed capability requires exact typed binding")
        if step.capability in {"item_lifecycle","constraint_schedule","opportunity_open"} and spec.trigger.kind!="manual":
            raise ValueError("manual reviewed capability required")
        _reviewed_binding(world,spec.owner_id,step)
        return
    if any(v is not None for v in (step.template_id,step.duration_minutes,step.capability,step.operation)):
        raise ValueError("unexpected asset or capability parameters")
    attr=_attribute(package,step.attribute)
    if step.kind=="copy_attribute":
        source=_attribute(package,step.source_attribute)
        if step.amount is not None or step.random_max is not None or source.unit!=attr.unit or step.target_id is not None:
            raise ValueError("attribute copy must preserve units and ownership")
    else:
        if step.source_attribute is not None or step.amount is None:
            raise ValueError("missing or unexpected amount")
        _expression(world,package,spec,step.amount,unit=attr.unit,receipt_allowed=True)
        if step.random_max is not None:
            _expression(world,package,spec,step.random_max,unit=attr.unit,receipt_allowed=True)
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


def _draw(world,spec,cursor,owner,identity,fp,eligible,scope):
    from app.services.ure_math import ReplayIdentity,Probability,sample_replay
    from app.services.npl3_mechanism import digest
    total=sum(weight for _,weight in eligible)
    if total<=0:
        raise ValueError("no eligible reward")
    for index,(option,weight) in enumerate(eligible):
        # Sequential exact conditional probabilities, independent replay substreams.
        replay=ReplayIdentity(world.id,scope[0],scope[1],identity,"character:"+owner,
            "npl3-reward-"+str(index),2,digest([cursor.count,cursor.pity,[(o.id,w) for o,w in eligible]]),fp)
        if sample_replay(Probability(weight,total),replay).accepted:
            return option
        total-=weight
    raise ValueError("reward selection exhausted")


def _reviewed_binding(world,owner,step):
    from app.services import npl_social_information as social, npl_environment_task as env, npl_constraints_scheduling as constraints, npl_entity_capabilities as items
    from app.services import opportunity_rules as opportunities
    modules={"social_information":social,"environment_task":env,"constraint_schedule":constraints,
             "item_lifecycle":items,"opportunity_open":opportunities}
    module=modules[step.capability]
    definitions=[entity for entity in module.definitions(world) if entity.ref.id==step.template_id]
    if len(definitions)!=1:
        raise ValueError("unknown reviewed capability")
    entity=definitions[0]
    from app.services.npl_dsl_compiler import activation_plans
    if any(key==entity.ref.storage_key and op==step.operation
           for plan in activation_plans(world) for key,op in plan.reserved):
        raise ValueError("existing reviewed composition owns this effect")
    if module is opportunities:
        from app.services.npl3_mechanism import player
        module.config_for(world,entity.ref.id)
        if owner!=player(world) or step.operation!="opportunity_open":
            raise ValueError("opportunity must be explicitly reviewed and player scoped")
    elif module is social:
        _,spec,_=module.config_for(world,entity.ref.storage_key)
        if owner not in {spec.actor_id,spec.target_id} or step.operation!=spec.operation:
            raise ValueError("reviewed social authority outside mechanism holder")
    elif module is items:
        from app.services.npl3_mechanism import player
        if owner!=player(world) or step.operation not in items.OPERATIONS:
            raise ValueError("item lifecycle outside player scope")
        # Director-only lifecycle remains subject to F7's policy at use.
    else:
        _,spec,*_=module.config_for(world,entity.ref.id)
        if step.operation!=spec.operation:
            raise ValueError("reviewed capability operation mismatch")
        # Do not let a mechanism select another actor's private environment or
        # constraint. The existing capability still independently checks source.
        from app.services.npl3_mechanism import player
        if owner!=player(world) or (module is constraints and spec.actor_id!=owner):
            raise ValueError("environment capabilities currently player scoped")
    return module,entity


def _invoke_reviewed(world,state,owner,step):
    from app.services.state_transition import StateTransitionService
    module,entity=_reviewed_binding(world,owner,step)
    if step.capability=="opportunity_open":
        from app.domain.actions import ActionProposal, OpportunityOpenPayload
        _,spec,_=module.config_for(world,entity.ref.id)
        event_id=module.event_id(entity.ref.id,state.turn_index)
        proposal=ActionProposal(action_id=event_id,proposal_id=event_id,action_kind="system.opportunity_open",
            target_refs=[entity.ref],location_ref=EntityRef(kind="location",id=spec.location_id),
            payload=OpportunityOpenPayload(opportunity_id=entity.ref.id,base_digest=module.snapshot_digest(state)))
        candidate,event=StateTransitionService.apply_director_opportunity(world,state,proposal)
        if event is None or owner not in event.known_by_character_ids:
            raise ValueError("reviewed opportunity rejected or private")
        return candidate,event.summary
    matches=[p for p in module.proposals_for(world,state)
        if p.target_refs==[entity.ref] and p.payload.operation==step.operation]
    if len(matches)!=1:
        raise ValueError("no live reviewed capability occurrence")
    handlers={"social_information":StateTransitionService.apply_reviewed_social_information,
        "environment_task":StateTransitionService.apply_reviewed_environment_task,
        "constraint_schedule":StateTransitionService.apply_reviewed_constraint_schedule,
        "item_lifecycle":StateTransitionService.apply_director_entity_lifecycle}
    candidate,event=handlers[step.capability](world,state,matches[0])
    if event is None or owner not in event.known_by_character_ids:
        raise ValueError("existing consumer rejected or effect not known to holder")
    return candidate,event.summary


def has_early_reviewed_consumer(spec):
    if spec.bundle is None:
        return False
    steps=list(spec.bundle.effects)
    if spec.bundle.rewards:
        steps.extend(step for option in spec.bundle.rewards.options for step in option.effects)
    return any(step.kind=="reviewed_capability" and step.capability in {"social_information","environment_task"}
               for step in steps)


def _gift_consent(world,state,owner,target,benefit):
    from app.services.oae_local_decision import _personal
    from app.services.npl3_mechanism import player
    actor=next(c for c in world.world_bible.characters if c.id==target)
    if owner!=player(world) or not any(p.character_id==target and p.location_id==state.current_location_id for p in state.npc_presence):
        raise ValueError("asset gift requires present recipient")
    relation=next((r for r in state.npc_relationships if r.source_character_id==target and r.target_character_id==owner),None)
    trust=(relation.trust-relation.tension)//10 if relation else 0
    if min(10,benefit)+_personal(actor,state,"trade")+trust<=0:
        raise ValueError("recipient independently declined")


def _apply_step(world,baseline,state,spec,owner,step,receipt,identity,index,level,package,scope,fp):
    from app.services.npl3_mechanism import evaluate,number,player
    from app.services.opportunity_rules import clock
    if step.minimum_level>level:
        return None
    if step.kind=="spawn_group":
        from app.services.npl3_spawn import activate
        return activate(world,state,owner,step,identity)
    if step.kind=="lineage_recognize":
        from app.services.npl3_lineage import recognize
        return recognize(world,baseline,state,owner,step,identity)
    if step.kind=="inspect_mind":
        from app.services.npl3_insight import inspect
        return inspect(world,baseline,owner,step)
    from app.services.npl3_life import LIFE_STEPS, apply_step as apply_life_step
    if step.kind in LIFE_STEPS:
        return apply_life_step(world,baseline,state,owner,step,identity,receipt)
    from app.services.npl3_spaces import SPACE_STEPS, apply_step as apply_space_step
    if step.kind in SPACE_STEPS:
        return apply_space_step(world, state, owner, step, identity,scope=scope)
    from app.services.npl3_orders import ORDER_STEPS, apply_step as apply_order_step
    if step.kind in ORDER_STEPS:
        return apply_order_step(world, baseline, state, spec, owner, step, identity, index, receipt)
    from app.services.npl3_advanced import ADVANCED_STEPS, apply_step
    if step.kind in ADVANCED_STEPS:
        return apply_step(world, baseline, state, owner, step, package)
    if step.kind=="consume_inventory":
        if owner!=player(world):
            raise ValueError("no NPC inventory consumer")
        item=next(i for i in state.inventory if i.item_id==step.template_id)
        state.inventory=[i for i in state.inventory if i.item_id!=item.item_id]
        return "消耗"+item.name
    if step.kind in {"create_asset","consume_asset","copy_asset","lease_ability","transfer_asset"}:
        entity,template,template_fp=templates(world)[step.template_id]
        if template.kind=="item" and owner!=player(world):
            raise ValueError("no NPC inventory consumer")
        if step.kind in {"create_asset","copy_asset","lease_ability"}:
            if step.kind=="copy_asset" and not owned_assets(world,baseline,owner,step.template_id):
                raise ValueError("copy requires actually owned source asset")
            if len([r for r in state.entity_states if ASSET in r.components])>=MAX_ASSETS:
                raise ValueError("asset capacity")
            record=AssetRecord(template_id=step.template_id,owner=owner,receipt=identity,
                turn=state.turn_index,index=index,template_digest=template_fp,initial_owner=owner,
                expires_minute=(clock(state)+step.duration_minutes
                    if step.kind=="lease_ability" else None))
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
        row,record=next((row,rec) for row,rec in owned_assets(world,state,owner,step.template_id)
                        if rec.turn<state.turn_index)
        if step.kind=="transfer_asset":
            if record.transfer_receipt or record.expires_minute is not None:
                raise ValueError("only permanent untransferred asset may be gifted")
            _gift_consent(world,state,owner,step.target_id,10)
            from app.services.npl3_mechanism import digest
            from app.services.oae_operations import append_receipt
            event_id="npl3-asset-transfer-"+digest([world.id,identity,row.ref.storage_key,index])[:40]
            event=WorldEventRecord(id=event_id,turn_index=state.turn_index,event_type="story_event",
                summary=f"{step.target_id}接受{entity.name}。",actor_ref=row.ref,
                target_refs=[EntityRef(kind="character",id=step.target_id)],source_action_id=event_id,
                known_by_character_ids=[owner,step.target_id],participant_character_ids=[owner,step.target_id],
                day_index=state.day_index,minute_of_day=state.minute_of_day,world_time=state.world_time)
            row.components[ASSET]=ComponentInstance(type_id=ASSET,data=record.model_copy(update={
                "initial_owner":record.initial_owner or owner,"owner":step.target_id,"transfer_receipt":event_id,
                "transfer_turn":state.turn_index}).model_dump(mode="json"))
            append_receipt(state,event)
            return "赠予"+entity.name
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
        new=baseline.entity_attributes["character:"+owner][step.source_attribute]
        attr.check(new)
        values[step.attribute]=new
        return attr.label+"复制"
    # Costs/effects read the same pre-occurrence snapshot, never recursively
    # multiply their own newly-created resources.
    amount=number(evaluate(step.amount,world,baseline,owner,receipt=receipt))
    if step.random_max is not None:
        maximum=number(evaluate(step.random_max,world,baseline,owner,receipt=receipt))
        if not 0<=amount<=maximum<=10**9:
            raise ValueError("invalid random quantity range")
        from app.services.ure_math import ReplayIdentity,Probability,sample_replay
        from app.services.npl3_mechanism import digest
        replay=ReplayIdentity(world.id,scope[0],scope[1],identity,"character:"+owner,
            "npl3-quantity-"+str(index),2,digest([amount,maximum]),fp)
        sample=sample_replay(Probability(1,maximum-amount+1),replay)
        amount+=sample.draw or 0
    if step.multiplier_min_bp is not None:
        low=number(evaluate(step.multiplier_min_bp,world,baseline,owner,receipt=receipt))
        high=number(evaluate(step.multiplier_max_bp,world,baseline,owner,receipt=receipt))
        if not 0<=low<=high<=1000000 or amount<0:
            raise ValueError("invalid multiplier interval")
        from app.services.ure_math import ReplayIdentity,Probability,sample_replay
        from app.services.npl3_mechanism import digest
        replay=ReplayIdentity(world.id,scope[0],scope[1],identity,"character:"+owner,
            "npl3-multiplier-"+str(index),2,digest([amount,low,high]),fp)
        sample=sample_replay(Probability(1,high-low+1),replay)
        amount=amount*(low+(sample.draw or 0))//10000
    if not 0<=amount<=10**9:
        raise ValueError("invalid bounded effect quantity")
    if step.kind=="set":
        attr.check(amount)
        values[step.attribute]=amount
    elif step.kind=="transfer":
        from app.services.npl3_life import dead
        if dead(world,state,step.target_id):
            raise ValueError("dead recipient requires authorized revival")
        if amount<=0 or old<amount:
            raise ValueError("insufficient transfer balance")
        recipient=state.entity_attributes["character:"+step.target_id]
        # Only voluntary gift out of the holder's actual balance; no forced debit.
        recipient[step.attribute]=checked_integer_add(attr,recipient[step.attribute],amount)
        values[step.attribute]=checked_integer_add(attr,old,-amount)
    else:
        values[step.attribute]=checked_integer_add(attr,old,amount if step.kind=="credit" else -amount)
    return f"{attr.label}{values[step.attribute]-old:+d}"


def preview_bundle(world,state,spec,cursor,owner,identity,fp,*,receipt=None,scope=("ephemeral","ephemeral")):
    from app.services.npl3_mechanism import evaluate,digest,number
    package=resolve_world_profile(world.world_bible).rule_package
    bundle=spec.bundle
    growth=bundle.growth
    level=level_for(growth,cursor.experience)
    if growth and growth.required_task_id:
        if growth.required_task_id in cursor.rewarded_tasks or len(cursor.rewarded_tasks)>=32:
            raise ValueError("task reward already settled or capacity exhausted")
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
            if weight or option.id==pool.pity_id:
                eligible.append((option,weight))
        if pool.pity_after is not None and pity+1>=pool.pity_after:
            selected=next((o for o,w in eligible if o.id==pool.pity_id),None)
            if selected is None:
                raise ValueError("pity reward not eligible")
        else:
            selected=_draw(world,spec,cursor,owner,identity,fp,[(o,w) for o,w in eligible if w],scope)
        pity=0 if selected.id==pool.pity_id else min(100000,pity+1)
    steps=[*bundle.costs,*bundle.effects,*(selected.effects if selected else ())]
    labels=[]
    for i,step in enumerate(steps):
        if step.kind=="reviewed_capability" and step.minimum_level<=level:
            candidate,label=_invoke_reviewed(world,candidate,owner,step)
        elif step.minimum_level<=level and step.quantity is not None:
            count=number(evaluate(step.quantity,world,state,owner,receipt=receipt))
            if not 1<=count<=8:
                raise ValueError("asset batch outside bound")
            for j in range(count):
                # First instance preserves the original single-step identity;
                # remaining instances occupy disjoint sub-index ranges.
                index=i if j==0 else 32+i*7+j-1
                label=_apply_step(world,state,candidate,spec,owner,step,receipt,identity,index,level,package,scope,fp)
                if label is not None:
                    labels.append(label)
            continue
        else:
            label=_apply_step(world,state,candidate,spec,owner,step,receipt,identity,i,level,package,scope,fp)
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
    awarded=list(cursor.rewarded_tasks)
    if growth and growth.required_task_id:
        awarded.append(growth.required_task_id)
    extra={"experience":xp,"pity":pity,"last_reward":selected.id if selected else None,"rewarded_tasks":awarded}
    summary="；".join(([f"奖励{selected.id}"] if selected else [])+labels)
    commitment=digest([candidate.entity_attributes,[i.model_dump(mode="json") for i in candidate.inventory],
        [row.model_dump(mode="json") for row in candidate.entity_states],
        [event.model_dump(mode="json") for event in candidate.events],candidate.model_dump(mode="json"),extra,summary])
    return candidate,summary,extra,commitment


def ability_rule_available(world,state,owner,rule_id):
    from app.services.npl3_life import dead
    if dead(world,state,owner):
        return False
    from app.services.npl3_spaces import rule_available as space_rule_available
    if not space_rule_available(world,state,owner,rule_id):
        return False
    if not any(TEMPLATE in item.components for item in world.world_bible.entities):
        return True
    ids={key for key,(_,spec,_) in templates(world).items() if spec.kind=="ability" and spec.rule_id==rule_id}
    if not ids:
        return True
    return any(rec.template_id in ids for _,rec in owned_assets(world,state,owner))
