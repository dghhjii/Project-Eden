"""D06/D07: actual independently evaluated standing-order and cash settlement."""
import pytest
from app import main as api
from app.schemas import CacheMetrics,StateDelta,WorldState,WorldLocation,NPCScheduleEntry,CharacterProfile,NPCRelationshipRecord
from app.repositories.sessions import create_session,append_turn,get_session
from app.services.state_engine import create_initial_world_state
from app.services.state_transition import StateTransitionService,migrate_world_state
from app.services.oae_organization import CONFIG,organization_roster,permitted
from app.services.oae2_order_opportunity import records,history,identity,validate_snapshot,validate_continuation,reserved_orders
from app.services.oae2_opportunity import merit
from app.services.oae2_governance import history as gov_history
from app.services.npl3_orders import contracts,_book,apply_step
from app.services.npl3_mechanism import EffectStep
from test_npl3_orders import case as order_case,cash,stock
from test_oae2_lifecycle import primary
from test_oae_operations import OPENING
from test_local_npc_behavior import offline


def case():
    world,_=order_case()
    world.world_bible.locations=[WorldLocation(id="port",name="市场",description="测试交易场所")]
    world.world_bible.characters.append(CharacterProfile(id="director",name="主管",faction_ids=["guild"],simulation_tier="core"))
    for c in world.world_bible.characters[1:]:
        c.simulation_tier="core"
        c.daily_schedule=[NPCScheduleEntry(id="work",start_minute=0,end_minute=1440,location_id="port",activity="经营")]
    org=world.world_bible.mechanics[CONFIG]["organizations"]["guild"]
    org["offices"]["manager"]["rank"]=10
    org["offices"]["director"]={"title":"主管","rank":80,"actions":["internal_reform","trade"]}
    org["offices"]["senior"]={"title":"高级经理","rank":60,"actions":["trade","internal_reform","other"]}
    org["assignments"]={"worker":"manager","director":"director"}
    org["governance"]={"mode":"appointment","autonomous":True,"interval_minutes":15,
        "voting_minutes":90,"offices":["senior"]}
    org["order_opportunities"]={"contract":{"location_id":"port","minutes":30,"cooldown":60,
        "buyer_target_stock":54,"max_quantity":4,"unit_cost":1,"buyer_unit_value":15}}
    org["merit"]={"nomination_minimum":10}
    contract=world.world_bible.entities[0]
    contract.components["eden_npl3_purchase_contract"].data["seller_actor"]="worker"
    state=create_initial_world_state(world,OPENING)
    state.npc_relationships=[NPCRelationshipRecord(source_character_id="director",
        target_character_id="worker",trust=45,respect=0)]
    return world,state


def work(world,state,minutes=15):
    baseline=primary(world,state,minutes)
    after,event=StateTransitionService.apply_oae2_order_opportunity(world,state,baseline)
    assert migrate_world_state(world,after.model_dump(mode="json"))[0]==after
    return after,event


@pytest.mark.parametrize("saved",[False,True])
def test_real_http_order_to_cash_and_contract_safe_promotion(offline,monkeypatch,saved):
    world,state=case()
    async def story(*args,**kwargs):
        return OPENING,StateDelta(time_advance_minutes=15),"local-fallback",CacheMetrics()
    monkeypatch.setattr(api,"direct_story_turn",story)
    if saved:
        sid=create_session(world,OPENING)["session_id"]
        state.turn_index=1
        assert append_turn(sid,"fixture",OPENING,["fixture"],state,0)==1
        state=get_session(sid)["world_state"]
        endpoint=f"/api/sessions/{sid}/turns"
    else:
        endpoint="/api/game/turn"
    def call():
        nonlocal state
        body={"player_action":f"界面行动 {state.turn_index} 等待 15","director_preference":"no_intervention"}
        if not saved:
            body.update(world=world.model_dump(mode="json"),world_state=state.model_dump(mode="json"))
        response=offline.post(endpoint,json=body)
        assert response.status_code==200,response.text
        state=WorldState.model_validate(response.json()["world_state"])
        if saved:
            assert get_session(sid)["world_state"]==state
    call()
    start,=records(state)
    assert start.actor=="worker" and start.stage=="start" and start.quantity==4
    assert reserved_orders(state)=={start.order}
    assert (cash(state,"guild"),cash(state,"buyer"))==(20,0)
    assert (stock(state,"guild"),stock(state,"buyer"))==(50,50)
    assert merit(state,"guild","worker")==0
    assert not permitted(world,state,"guild","worker","other")
    call()
    assert len(records(state))==1
    call()
    result=records(state)[-1]
    assert result.stage=="delivered" and result.project==identity(start)
    assert result.revenue==20 and result.net==16 and result.merit==16
    assert (cash(state,"guild"),cash(state,"buyer"))==(40,0)
    assert (stock(state,"guild"),stock(state,"buyer"))==(46,54)
    assert reserved_orders(state)==set()
    assert merit(state,"guild","worker",viewer="director")==16
    assert merit(state,"guild","worker",viewer="mira")==0
    for _ in range(8):
        call()
        if permitted(world,state,"guild","worker","other"):
            break
    assert organization_roster(world,state,"guild")[1]["worker"]=="senior"
    assert permitted(world,state,"guild","worker","trade")
    motions,_,closed=gov_history(state)
    key=next(k for k,m in motions.items() if m.motion.candidate=="worker")
    assert closed[key].status=="passed" and motions[key].actor=="director"
    assert (cash(state,"guild"),cash(state,"buyer"))==(40,0)
    validate_snapshot(world,state)


def test_reserved_order_cannot_be_intercepted_and_cancel_refunds():
    world,state=case()
    state,event=work(world,state)
    assert event and records(state)[0].stage=="start"
    start=records(state)[0]
    baseline=primary(world,state,15)
    detached=baseline.model_copy(deep=True)
    with pytest.raises(StopIteration):
        apply_step(world,baseline,detached,None,"worker",
            EffectStep(kind="order_deliver",template_id="contract"),"unused",0,None)
    assert detached==baseline
    state=baseline
    next(r for r in state.faction_states if r.faction_id=="guild").resource_levels["goods"]=1
    state,event=work(world,state)
    assert event and records(state)[-1].stage=="cancelled"
    assert reserved_orders(state)==set()
    assert (cash(state,"guild"),cash(state,"buyer"))==(20,20)
    assert (stock(state,"guild"),stock(state,"buyer"))==(1,50)
    assert merit(state,"guild","worker")==0
    entity,spec,fp=contracts(world)["contract"]
    assert _book(state,entity,fp).records[0].status=="cancelled"
    validate_snapshot(world,state)


def test_unfunded_demand_does_not_create_order_or_merit():
    world,state=case()
    state.entity_attributes["faction:buyer"]["money"]=0
    state,event=work(world,state)
    assert event is None and not records(state)
    assert cash(state,"guild")==20 and stock(state,"guild")==50
    assert merit(state,"guild","worker")==0


def test_order_receipt_cannot_be_forged_or_replayed():
    world,state=case()
    state,_=work(world,state)
    state,_=work(world,state)
    after,_=work(world,state)
    assert records(after)[-1].stage=="delivered"
    assert StateTransitionService.apply_oae2_order_opportunity(world,state,after)==(after,None)
    bad=after.model_copy(deep=True)
    row=next(r for r in bad.entity_states if r.ref.id==identity(records(after)[-1]))
    row.components["eden_oae2_order_opportunity_receipt"].data["merit"]=99
    with pytest.raises(ValueError):
        validate_snapshot(world,bad)
    bad=after.model_copy(deep=True)
    bad.entity_states=[r for r in bad.entity_states if r.ref.kind!="oae_order_opportunity"]
    with pytest.raises(ValueError):
        validate_continuation(state,bad)
