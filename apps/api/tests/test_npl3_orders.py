"""Real funded order lifecycle on existing OAE stock and F2 money accounts."""
import pytest
from app.domain.entities import EntityRef,EntityDefinition,EntityProvenance,ComponentInstance
from app.schemas import WorldFaction,WorldState
from app.services.state_engine import create_initial_world_state
from app.services.state_transition import StateTransitionService,migrate_world_state
from app.services import npl3_orders as o,npl3_mechanism as m
from app.services.oae_organization import CONFIG
from app.repositories.sessions import create_session,get_session
from test_npl3_mechanism import const,configuration,SCOPE,OPENING,step
from test_npl3_effects import world_case,bundle,configure,use
from test_local_npc_behavior import offline


def case():
    world,_=world_case()
    world.world_bible.factions[0].resources=["goods"]
    world.world_bible.factions.append(WorldFaction(id="buyer",name="客户",goal="采购",resources=["goods"]))
    world.world_bible.characters[0].faction_ids=["guild"]
    world.world_bible.characters[1].faction_ids=["buyer"]
    world.world_bible.characters[2].faction_ids=["guild"]
    org=lambda actor: {"offices":{"manager":{"title":"经理","actions":["trade","internal_reform"]}},"assignments":{actor:"manager"}}
    world.world_bible.mechanics[CONFIG]={"version":1,"organizations":{"guild":org("hero"),"buyer":org("mira")}}
    world.world_bible.entities=[EntityDefinition(ref=EntityRef(kind=o.KIND,id="contract"),
        name="订单合同",provenance=EntityProvenance(note="Synthetic reviewed standing purchase"),
        components={o.CONFIG:ComponentInstance(type_id=o.CONFIG,data={
            "seller_faction":"guild","buyer_faction":"buyer","seller_actor":"hero","buyer_actor":"mira",
            "goods":"goods","cash_attribute":"money","unit_price":5,"max_quantity":4})})]
    return world,create_initial_world_state(world)


def effect(kind,amount=None):
    return {"kind":kind,"template_id":"contract",**({"amount":amount} if amount is not None else {})}


def cash(state,faction):
    return state.entity_attributes["faction:"+faction]["money"]


def stock(state,faction):
    return next(r.resource_levels["goods"] for r in state.faction_states if r.faction_id==faction)


def test_periodic_member_order_actual_delivery_and_replay():
    world,state=case()
    spec=bundle(effects=[effect("order_open",{"op":"member_count","key":"guild"})])
    spec["trigger"]={"kind":"period","period_minutes":1440,"phase_minute":495}
    state=configure(world,state,"open",spec)
    state=configure(world,state,"deliver",bundle(effects=[effect("order_deliver")]))
    end=step(world,state)
    after=m.apply_due(world,state,end)
    assert cash(after,"guild")==20 and cash(after,"buyer")==10
    assert stock(after,"guild")==50 and stock(after,"buyer")==50
    assert m.apply_due(world,state,after)==after
    delivered,view=use(world,after,"deliver")
    assert view and cash(delivered,"guild")==30 and cash(delivered,"buyer")==10
    assert stock(delivered,"guild")==48 and stock(delivered,"buyer")==52
    assert migrate_world_state(world,delivered.model_dump(mode="json"))[0]==delivered
    denied,view=use(world,delivered,"deliver")
    assert view is None and denied==delivered


def test_insufficient_funds_stock_and_atomic_cancel():
    world,state=case()
    state=configure(world,state,"open",bundle(effects=[effect("order_open",const(4))]))
    state=configure(world,state,"deliver",bundle(effects=[effect("order_deliver")]))
    state=configure(world,state,"cancel",bundle(effects=[effect("order_cancel")]))
    opened,view=use(world,state,"open")
    assert view and cash(opened,"buyer")==0
    unchanged,view=use(world,opened,"open")
    assert view is None and unchanged==opened
    row=next(r for r in opened.faction_states if r.faction_id=="guild")
    row.resource_levels["goods"]=1
    unchanged,view=use(world,opened,"deliver")
    assert view is None and unchanged==opened
    cancelled,view=use(world,opened,"cancel")
    assert view and cash(cancelled,"buyer")==20 and cash(cancelled,"guild")==20
    assert stock(cancelled,"guild")==1
    unchanged,view=use(world,cancelled,"cancel")
    assert view is None and unchanged==cancelled


@pytest.mark.parametrize("saved",[False,True])
def test_real_http_order_and_fulfilment(offline,saved):
    world,state=case()
    if saved:
        sid=create_session(world,OPENING)["session_id"]
        state=get_session(sid)["world_state"]
        endpoint=f"/api/sessions/{sid}/turns"
    else:
        endpoint="/api/game/turn"
    def call(state,text):
        body={"player_action":text,"director_preference":"no_intervention"}
        if not saved:
            body.update(world=world.model_dump(mode="json"),world_state=state.model_dump(mode="json"))
        response=offline.post(endpoint,json=body)
        assert response.status_code==200,response.text
        return WorldState.model_validate(response.json()["world_state"])
    state=call(state,configuration("order",bundle(effects=[effect("order_open",const(2))])))
    state=call(state,configuration("deliver",bundle(effects=[effect("order_deliver")])))
    state=call(state,"机制 live-order 使用")
    assert cash(state,"buyer")==10 and cash(state,"guild")==20
    state=call(state,"机制 live-deliver 使用")
    assert cash(state,"guild")==30 and stock(state,"guild")==48
    if saved:
        assert get_session(sid)["world_state"]==state
