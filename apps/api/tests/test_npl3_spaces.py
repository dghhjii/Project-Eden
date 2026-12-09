"""Private space uses real F3 location, inventory and URE work consumer."""
import pytest
from app.domain.entities import EntityRef,EntityDefinition,EntityProvenance,ComponentInstance
from app.schemas import WorldLocation,InventoryItem,StateDelta,RuleActionProposal
from app.services.state_engine import create_initial_world_state
from app.services.state_transition import StateTransitionService,migrate_world_state
from app.services.npl3_spaces import CONFIG,KIND,STATE
from test_npl3_effects import world_case,bundle,configure,use,mechanics


def case(*,work=False,capacity=5):
    world,_=world_case()
    world.world_bible.locations.append(WorldLocation(id="pocket",name="私有空间",description="独立地点"))
    if work:
        world.world_bible.mechanics=mechanics("production")
        world.world_bible.mechanics["attributes"]["progress"]["maximum"]=100
    world.world_bible.entities=[EntityDefinition(ref=EntityRef(kind=KIND,id="space"),name="随身空间",
        provenance=EntityProvenance(note="Synthetic reviewed private place"),
        components={CONFIG:ComponentInstance(type_id=CONFIG,data={
            "owner_id":"hero","location_id":"pocket","capacity":capacity,
            "work_rules":["practice"] if work else []})})]
    return world,create_initial_world_state(world)


def effect(kind,item=None):
    return {"kind":kind,"template_id":"space",**({"target_id":item} if item else {})}


def add(world,state,key,kind,item=None):
    return configure(world,state,key,bundle(effects=[effect(kind,item)]))


def turn(world,state,delta):
    return StateTransitionService.apply_with_outcome(world,state,delta,state.turn_index+1,player_action="练习")


def test_space_location_and_conserved_stack():
    world,state=case()
    item=InventoryItem(item_id="seed",name="种子",quantity=3)
    state.inventory.append(item)
    for key,kind,target in [("enter","space_enter",None),("exit","space_exit",None),
                            ("store","space_store","seed"),("take","space_take","seed")]:
        state=add(world,state,key,kind,target)
    denied=turn(world,state,StateDelta(current_location_id="pocket",explored_location_ids=["pocket"])).state
    assert denied.current_location_id=="port" and "pocket" not in denied.explored_location_ids
    denied,view=use(world,denied,"store")
    assert view is None and denied.inventory==[item]
    inside,view=use(world,denied,"enter")
    assert view and inside.current_location_id=="pocket"
    moved=turn(world,inside,StateDelta(current_location_id="port")).state
    assert moved.current_location_id=="pocket"
    stored,view=use(world,moved,"store")
    assert view and not stored.inventory
    assert migrate_world_state(world,stored.model_dump(mode="json"))[0]==stored
    unchanged,view=use(world,stored,"store")
    assert view is None and unchanged==stored
    taken,view=use(world,stored,"take")
    assert view and taken.inventory==[item]
    outside,view=use(world,taken,"exit")
    assert view and outside.current_location_id=="port" and outside.inventory==[item]


def test_capacity_and_forged_duplicate_rejected():
    world,state=case(capacity=2)
    state.inventory.append(InventoryItem(item_id="seed",name="种子",quantity=3))
    state=add(world,state,"enter","space_enter")
    state=add(world,state,"store","space_store","seed")
    inside,_=use(world,state,"enter")
    unchanged,view=use(world,inside,"store")
    assert view is None and unchanged==inside
    world,state=case()
    state.inventory.append(InventoryItem(item_id="seed",name="种子",quantity=1))
    state=add(world,state,"enter","space_enter")
    state=add(world,state,"store","space_store","seed")
    inside,_=use(world,state,"enter")
    stored,_=use(world,inside,"store")
    forged=stored.model_copy(deep=True)
    forged.inventory.append(InventoryItem(item_id="seed",name="种子"))
    with pytest.raises(ValueError,match="duplicate"):
        migrate_world_state(world,forged.model_dump(mode="json"))


def test_existing_ure_production_only_in_private_location():
    world,state=case(work=True)
    state=add(world,state,"enter","space_enter")
    request=StateDelta(time_advance_minutes=6,rule_actions=[RuleActionProposal(action_id="practice",summary="练习")])
    outside=turn(world,state,request).state
    assert outside.entity_attributes==state.entity_attributes
    inside,view=use(world,outside,"enter")
    assert view and inside.current_location_id=="pocket"
    produced=turn(world,inside,request)
    assert produced.status=="accepted",produced.warnings
    assert produced.state.entity_attributes["character:hero"]["progress"]>0
    assert produced.state.entity_attributes["character:hero"]["energy"]<inside.entity_attributes["character:hero"]["energy"]


def test_actual_private_stock_production_uses_elapsed_time_and_consumes_inputs():
    from app.services import npl3_mechanism as m
    from app.services.npl3_spaces import STATE
    world,state=case(capacity=10)
    world.world_bible.entities[0].components[CONFIG].data["production"]={
        "farm":{"period_minutes":1440,"phase_minute":540,"minutes":30,
                "inputs":{"seed":2},"outputs":{"fruit":3},"output_names":{"fruit":"果实"}}}
    state=create_initial_world_state(world)
    state.inventory.append(InventoryItem(item_id="seed",name="种子",quantity=4))
    state=add(world,state,"enter","space_enter")
    state=add(world,state,"store","space_store","seed")
    state=add(world,state,"exit","space_exit")
    spec=bundle(effects=[effect("space_produce","farm")])
    spec["trigger"]={"kind":"period","period_minutes":1440,"phase_minute":540}
    state=configure(world,state,"farm",spec)
    inside,_=use(world,state,"enter")
    stored,_=use(world,inside,"store")
    outside,_=use(world,stored,"exit")
    end=turn(world,outside,StateDelta(time_advance_minutes=60)).state
    produced=m.apply_due(world,outside,end)
    row=next(r for r in produced.entity_states if STATE in r.components)
    assert {i["item_id"]:i["quantity"] for i in row.components[STATE].data["items"]}=={"seed":2,"fruit":3}
    assert not produced.inventory and produced.current_location_id=="port"
    assert m.apply_due(world,outside,produced)==produced
    assert migrate_world_state(world,produced.model_dump(mode="json"))[0]==produced
    assert end.minute_of_day==produced.minute_of_day
    # On the next day the same real stock can produce again, then it runs out.
    middle=turn(world,produced,StateDelta(time_advance_minutes=720)).state
    end=turn(world,middle,StateDelta(time_advance_minutes=720)).state
    again=m.apply_due(world,middle,end)
    row=next(r for r in again.entity_states if STATE in r.components)
    assert {i["item_id"]:i["quantity"] for i in row.components[STATE].data["items"]}=={"fruit":6}
