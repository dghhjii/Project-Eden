"""AME E03/E04: endogenous lag, physical regional trade and real merit."""
import pytest
from app.services import ame_market as ame
from app.services.state_engine import create_initial_world_state
from app.services.state_transition import StateTransitionService as F3,migrate_world_state
from app.services.oae2_opportunity import merit
from app.services.oae_management import organization_view
from app.services.oae_organization import CONFIG
from app.schemas import StateDelta,WorldState,CacheMetrics
from app.repositories.sessions import create_session,get_session
from app import main as api
from test_ame_market import base,case,pool,advance,definition
from test_npl3_orders import cash,stock
from test_oae_operations import OPENING,primary
from test_local_npc_behavior import offline


def test_delayed_expansion_oversupply_and_recession():
    spec=base(demand=15,base_price=10,min_price=1,max_price=50,initial_cash=500,
        stock_capacity=500,background={"production":20},
        macro={"initial_capacity_bp":5000,"min_capacity_bp":0,"max_capacity_bp":20000,
               "step_bp":10000,"investment_delay":2,"demand_floor_bp":10000})
    w,s=case(spec)
    states=[]
    for _ in range(8):
        s=advance(w,s)
        states.append(pool(w,s))
    assert states[0].last.harvest==10 and states[0].last.unmet==5
    assert states[0].macro.pending_period==3 and states[1].macro.capacity_bp==5000
    assert states[2].macro.capacity_bp==15000 and states[2].last.harvest==30
    assert any(p.macro.phase=="overproduction" for p in states)
    assert any(p.macro.capacity_bp<15000 for p in states[4:])
    assert s.entity_states[0].ref.kind==ame.KIND


def test_payroll_shortfall_reduces_demand_and_employment():
    spec=base(demand=20,background={"production":10},
        macro={"min_capacity_bp":0,"demand_floor_bp":2000,"employment_step_bp":2000},
        cash_flows=[{"faction":"guild","actor":"worker","direction":"faction_to_market",
                     "amount":100,"employment_scaled":True}])
    w,s=case(spec)
    s=advance(w,s)
    p=pool(w,s)
    assert p.last.macro.payroll_due==100 and p.last.macro.payroll_paid==20
    assert p.macro.phase=="recession" and cash(s,"guild")==0
    s=advance(w,s)
    p2=pool(w,s)
    assert p2.macro.employment_bp==8000 and p2.last.macro.demand<20
    assert p2.cash==p.cash


def test_physical_trade_cash_conservation_and_dual_receipt():
    w,_=case(base(demand=0,initial_stock=20,initial_cash=10))
    w.world_bible.entities.append(definition(base(demand=0,initial_stock=0,initial_cash=100,
        imports=[{"source":"local","quantity":7,"target_stock":7,"source_reserve":10,"max_price":2}]),"remote"))
    s=create_initial_world_state(w,OPENING)
    out=advance(w,s)
    rows=ame.configurations(w)
    a=pool(w,out)
    e,m,_,fp=rows["remote"]
    b=ame._pool(out,e,m,fp)
    assert (a.stock,b.stock,a.cash,b.cash)==(13,7,24,86)
    assert a.last.exports["remote"]==b.last.imports["local"]
    assert a.stock+b.stock==20 and a.cash+b.cash==110
    assert F3.apply_ame_market_periods(w,s,out)==out
    forged=out.model_copy(deep=True)
    row=next(r for r in forged.entity_states if r.ref.id=="remote")
    row.components[ame.STATE].data["last"]["imports"]["local"]["quantity"]=6
    with pytest.raises(ValueError):
        ame.validate_snapshot(w,forged)


def test_upstream_shock_propagates_next_period():
    w,_=case(base(demand=10,background={"production":10},
        macro={"shocks":[{"start":1,"end":1,"production_bp":0}]}))
    w.world_bible.entities.append(definition(base(demand=10,background={"production":10},
        macro={"dependencies":["local"]}),"downstream"))
    s=create_initial_world_state(w,OPENING)
    s=advance(w,s)
    e,m,_,fp=ame.configurations(w)["downstream"]
    assert ame._pool(s,e,m,fp).last.harvest==10
    assert pool(w,s).last.unmet==10
    s=advance(w,s)
    assert ame._pool(s,e,m,fp).last.macro.input_bp==0
    assert ame._pool(s,e,m,fp).last.harvest==0


def autonomous_case(cost=1):
    t={"faction":"guild","actor":"worker","side":"sell","quantity":6,"limit_price":1,
       "unit_value":cost,"report_to":["hero"]}
    w,_=case(base(traders=[t]))
    org=w.world_bible.mechanics[CONFIG]["organizations"]["guild"]
    org["assignments"]["hero"]="manager"
    org["merit"]={"value_per_point":1}
    # A 6-unit margin has utility 12 under default weight 2, below
    # default action cost 15. Configure a genuinely positive reviewed trade.
    org["decision"]={"action_cost":1}
    return w,create_initial_world_state(w,OPENING)


@pytest.mark.parametrize("saved",[False,True])
def test_real_http_merit_and_known_management_view(offline,monkeypatch,saved):
    w,s=autonomous_case()
    async def story(*args,**kwargs):
        return OPENING,StateDelta(time_advance_minutes=15),"local-fallback",CacheMetrics()
    monkeypatch.setattr(api,"direct_story_turn",story)
    if saved:
        sid=create_session(w,OPENING)["session_id"]
        s=get_session(sid)["world_state"]
        endpoint=f"/api/sessions/{sid}/turns"
    else:
        endpoint="/api/game/turn"
    body={"player_action":f"界面行动 {s.turn_index} 等待 15","director_preference":"no_intervention"}
    if not saved:
        body.update(world=w.model_dump(mode="json"),world_state=s.model_dump(mode="json"))
    response=offline.post(endpoint,json=body)
    assert response.status_code==200,response.text
    out=WorldState.model_validate(response.json()["world_state"])
    assert pool(w,out).last.trades["guild"].actor=="worker"
    assert cash(out,"guild")==cash(s,"guild")+12 and stock(out,"guild")==stock(s,"guild")-6
    assert merit(out,"guild","worker")==6 and merit(out,"guild","worker",viewer="hero")==6
    assert merit(out,"guild","worker",viewer="mira")==0
    view=organization_view(w,out,"guild")
    assert view["markets"][0]["own_trade"]["quantity"]==6
    assert view["known_merit"]["worker"]==6
    if saved:
        assert get_session(sid)["world_state"]==out


def test_unprofitable_autonomous_trade_and_forged_credit():
    w,s=autonomous_case(cost=3)
    out=advance(w,s)
    assert pool(w,out).last.bought==0 and merit(out,"guild","worker")==0
    w,s=autonomous_case()
    out=advance(w,s)
    forged=out.model_copy(deep=True)
    row=next(r for r in forged.entity_states if r.ref.kind==ame.KIND)
    data=row.components[ame.STATE].data["merit"][ame._merit_key("guild","worker")]
    data["points"]+=1
    data["known"]["worker"]+=1
    with pytest.raises(ValueError):
        ame.validate_continuation(w,s,forged)


def test_bounded_long_run_and_constant_market_entities():
    w,s=case(base(demand=4,background={"production":6},macro={}))
    for _ in range(48):
        s=advance(w,s)
    assert pool(w,s).last.period==48
    assert len([r for r in s.entity_states if r.ref.kind==ame.KIND])==1
    assert len(s.model_dump_json().encode())<100000


def test_market_merit_drives_actual_governance_promotion():
    from test_oae2_order_opportunity import case as governance_case
    from app.schemas import NPCRelationshipRecord
    from app.services.oae_organization import organization_roster,permitted
    w,_=governance_case()
    org=w.world_bible.mechanics[CONFIG]["organizations"]["guild"]
    org.pop("order_opportunities")
    org["merit"]["nomination_minimum"]=5
    org["decision"]={"action_cost":1}
    w.world_bible.entities=[definition(base(demand=6,base_price=5,min_price=5,max_price=5,
        traders=[{"faction":"guild","actor":"worker","side":"sell","quantity":6,
            "limit_price":1,"unit_value":1,"report_to":["director"]}]))]
    s=create_initial_world_state(w,OPENING)
    s.npc_relationships=[NPCRelationshipRecord(source_character_id="director",
        target_character_id="worker",trust=45,respect=0)]
    s=advance(w,s)
    assert merit(s,"guild","worker",viewer="director")==24
    for _ in range(5):
        end=primary(w,s,15)
        s,event=F3.apply_oae2_governance(w,s,end,scope=("ephemeral","ephemeral"))
        if permitted(w,s,"guild","worker","other"):
            break
    assert organization_roster(w,s,"guild")[1]["worker"]=="senior"
    assert permitted(w,s,"guild","worker","other")


def test_npl3_market_metric_known_scope_and_condition_next_turn():
    from app.services import npl3_mechanism as npl
    from test_npl3_effects import configure
    from test_npl3_mechanism import const,balance
    w,s=autonomous_case()
    # Use the real configuration and accepted effect path. The macro signal
    # is read on the next accepted turn, not an untrusted narrative number.
    # Initial unmet=0; six units offered at cost above price => unmet=6.
    w.world_bible.entities[0].components[ame.CONFIG].data["traders"][0]["unit_value"]=3
    s=create_initial_world_state(w,OPENING)
    expr={"op":"market_metric","scope":"local","key":"unmet"}
    spec={"owner_id":"hero","authority":"external_grant","attribute_id":"money",
        "max_delta":20,"amount":const(5),
        "trigger":{"kind":"condition","condition":{"op":"gte","args":[expr,const(6)]}}}
    s=configure(w,s,"market-shortage",spec)
    q=advance(w,s)
    assert ame.metric(w,q,"hero","local","unmet")==6
    assert ame.metric(w,q,"hero","local","unmet",before=True)==0
    with pytest.raises(ValueError):
        ame.metric(w,q,"mira","local","unmet")
    end=primary(w,q,15)
    out=npl.apply_due(w,q,end)
    assert balance(out)==balance(q)+5
    end2=primary(w,out,15)
    assert balance(npl.apply_due(w,out,end2))==balance(out)


def test_autonomous_alternate_with_live_authority_and_long_run():
    from app.schemas import CharacterProfile
    w,_=autonomous_case()
    org=w.world_bible.mechanics[CONFIG]["organizations"]["guild"]
    org["assignments"].pop("worker")
    w.world_bible.characters.append(CharacterProfile(id="seller2",name="交易主管",
        simulation_tier="core",faction_ids=["guild"]))
    org["assignments"]["seller2"]="manager"
    raw=w.world_bible.entities[0].components[ame.CONFIG].data
    raw["traders"][0]["alternates"]=["seller2"]
    # Recurring actual cash circulation, with fixed capacity and cumulative
    # merit; no per-period entity allocation.
    raw["cash_flows"]=[{"faction":"guild","actor":"seller2","direction":"faction_to_market","amount":12}]
    s=create_initial_world_state(w,OPENING)
    s=advance(w,s)
    assert pool(w,s).last.trades["guild"].actor=="seller2"
    assert merit(s,"guild","worker")==0 and merit(s,"guild","seller2")==6
    for _ in range(7):
        s=advance(w,s)
    assert len([r for r in s.entity_states if r.ref.kind==ame.KIND])==1
    assert merit(s,"guild","seller2")==48
    assert stock(s,"guild")==2
    assert pool(w,s).cash==100


def test_eight_markets_bounded_state_over_periods():
    w,_=case(base(demand=2,background={"production":3},macro={}))
    for i in range(7):
        w.world_bible.entities.append(definition(base(demand=2,background={"production":3},macro={}),f"m{i}"))
    s=create_initial_world_state(w,OPENING)
    for _ in range(28):
        s=advance(w,s)
    assert len([r for r in s.entity_states if r.ref.kind==ame.KIND])==8
    assert all(r.components[ame.STATE].data["last"]["period"]==28
        for r in s.entity_states if r.ref.kind==ame.KIND)
    assert len(s.events)<=200 and len(s.model_dump_json().encode())<350000
