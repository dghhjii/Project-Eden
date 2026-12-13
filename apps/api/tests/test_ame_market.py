"""AME actual F3 clock, bounded markets, real accounts and saved/ephemeral HTTP."""
import pytest
from app.domain.entities import EntityDefinition,EntityRef,EntityProvenance,ComponentInstance
from app.schemas import WorldState
from app.services import ame_market as ame
from app.services.state_engine import create_initial_world_state
from app.services.state_transition import StateTransitionService as F3, migrate_world_state
from app.services.oae_organization import CONFIG
from app.repositories.sessions import create_session,get_session
from test_npl3_orders import case as old_case,cash,stock
from test_oae_operations import OPENING,primary
from test_local_npc_behavior import offline


def definition(spec,key="local"):
    return EntityDefinition(ref=EntityRef(kind=ame.KIND,id=key),name="测试市场",
        provenance=EntityProvenance(note="Synthetic reviewed market"),
        components={ame.CONFIG:ComponentInstance(type_id=ame.CONFIG,data=spec)})


def base(**kw):
    result=dict(resource="goods",cash_attribute="money",period_minutes=15,
                initial_cash=100,initial_stock=0,stock_capacity=100,cash_capacity=1000,
                demand=6,base_price=2,min_price=2,max_price=2)
    result.update(kw)
    return result


def case(spec=None,genre="现代企业"):
    world,_=old_case()
    world.world_bible.genre=genre
    world.world_bible.entities=[]
    world.world_bible.characters[1].simulation_tier="core"
    world.world_bible.characters[2].simulation_tier="core"
    org=world.world_bible.mechanics[CONFIG]["organizations"]["guild"]
    org["assignments"]={"worker":"manager"}
    spec=spec or base(traders=[dict(faction="guild",actor="worker",side="sell",quantity=10,limit_price=1)])
    world.world_bible.entities=[definition(spec)]
    state=create_initial_world_state(world,OPENING)
    return world,state


def pool(world,state):
    e,s,_,fp=ame.configurations(world)["local"]
    return ame._pool(state,e,s,fp)


def advance(world,state,minutes=15):
    candidate=primary(world,state,minutes)
    out=F3.apply_ame_market_periods(world,state,candidate)
    assert migrate_world_state(world,out.model_dump(mode="json"))[0]==out
    ame.validate_continuation(world,state,out)
    return out


def test_finite_market_cash_and_real_sale():
    world,before=case()
    out=advance(world,before)
    p=pool(world,out)
    assert p.last.bought==6 and p.last.consumed==6
    assert p.cash==88 and p.stock==0
    assert cash(out,"guild")==cash(before,"guild")+12
    assert stock(out,"guild")==stock(before,"guild")-6
    assert F3.apply_ame_market_periods(world,before,out)==out
    assert advance(world,before,5).entity_states==before.entity_states
    forged=out.model_copy(deep=True)
    row=next(r for r in forged.entity_states if r.ref.kind==ame.KIND)
    row.components[ame.STATE].data["cash"]+=1
    with pytest.raises(ValueError):
        ame.validate_continuation(world,before,forged)


def test_ancient_seed_household_tax_and_surplus():
    world,before=case(base(background=dict(production=40,seed_need=5,self_use=20,
        reserve_target=10,initial_reserve=5,tax=dict(faction="buyer",actor="mira",amount=4))),"古代小农")
    out=advance(world,before)
    p=pool(world,out)
    assert (p.last.seed_used,p.last.harvest,p.last.household_used,p.last.tax_paid)==(5,40,20,4)
    assert (p.reserve,p.last.surplus,p.stock)==(10,6,0)
    assert stock(out,"buyer")==stock(before,"buyer")+4
    # Explicit new harvest must be funded by real next-season seeds.
    out2=advance(world,out)
    assert pool(world,out2).last.harvest==40


def test_cash_flow_and_buy_from_market():
    spec=base(traders=[dict(faction="buyer",actor="mira",side="buy",quantity=4,stock_target=54,limit_price=2)],
        background=dict(production=10),cash_flows=[dict(faction="guild",actor="worker",direction="faction_to_market",amount=2,units=3)])
    world,before=case(spec)
    out=advance(world,before)
    p=pool(world,out)
    assert (p.last.cash_paid,p.last.sold,p.last.consumed)==(6,4,6)
    assert cash(out,"guild")==cash(before,"guild")-6
    assert cash(out,"buyer")==cash(before,"buyer")-8
    assert stock(out,"buyer")==54 and p.cash==114 and p.stock==0
    assert p.cash+cash(out,"guild")+cash(out,"buyer")==100+cash(before,"guild")+cash(before,"buyer")


def test_external_inflow_and_unfunded_internal():
    spec=base(market_type="external",external_cash=3,external_stock=2)
    world,before=case(spec)
    out=advance(world,before)
    p=pool(world,out)
    assert (p.external_cash_total,p.external_stock_total,p.last.unmet)==(3,2,4)
    with pytest.raises(ValueError):
        case(base(external_cash=1))


def test_competition_and_permission():
    spec=base(traders=[dict(faction=f,actor=a,side="sell",quantity=10,limit_price=1)
        for f,a in [("guild","worker"),("buyer","mira")]])
    world,before=case(spec)
    out=advance(world,before)
    assert stock(out,"guild")==47 and stock(out,"buyer")==47
    world.world_bible.mechanics[CONFIG]["organizations"]["guild"]["offices"]["manager"]["actions"]=["internal_reform"]
    # Initial market fingerprint is independent of office changes; live gates
    # are rechecked in both snapshots.
    out=advance(world,before)
    assert stock(out,"guild")==50 and stock(out,"buyer")==44


@pytest.mark.parametrize("saved",[False,True])
def test_http_shared_consumer(offline,monkeypatch,saved):
    world,state=case()
    if saved:
        sid=create_session(world,OPENING)["session_id"]
        state=get_session(sid)["world_state"]
        endpoint=f"/api/sessions/{sid}/turns"
    else:
        endpoint="/api/game/turn"
    body={"player_action":"等待15分钟","director_preference":"no_intervention"}
    if not saved:
        body.update(world=world.model_dump(mode="json"),world_state=state.model_dump(mode="json"))
    response=offline.post(endpoint,json=body)
    assert response.status_code==200,response.text
    out=WorldState.model_validate(response.json()["world_state"])
    assert pool(world,out).last.bought==6
    assert cash(out,"guild")==cash(state,"guild")+12
    if saved:
        assert get_session(sid)["world_state"]==out


def test_price_changes_and_finite_funded_demand():
    trader=dict(faction="guild",actor="worker",side="sell",quantity=10,limit_price=1)
    world,before=case(base(demand=20,base_price=10,min_price=1,max_price=50,traders=[trader]))
    out=advance(world,before)
    p=pool(world,out)
    assert (p.last.quote_demand,p.last.quote_supply,p.price)==(10,10,10)
    assert p.last.bought==10 and p.cash==0 and p.last.unmet==10
    out2=advance(world,out)
    p2=pool(world,out2)
    assert p2.last.bought==0 and p2.last.quote_demand==0 and p2.price==1
    assert p2.cash==0 and cash(out2,"guild")==cash(out,"guild")


def test_no_seed_no_output_and_actual_shortfall():
    spec=base(demand=0,background=dict(production=100,seed_need=5,self_use=20,
        reserve_target=10,initial_reserve=0,tax=dict(faction="buyer",actor="mira",rate_bp=1000)))
    world,before=case(spec,"古代小农")
    out=advance(world,before)
    p=pool(world,out)
    assert p.last.harvest==0 and p.last.household_shortfall==20
    assert p.last.tax_paid==0 and p.stock==0 and p.reserve==0
    assert stock(out,"buyer")==stock(before,"buyer")


def test_explicit_market_jurisdiction_and_real_debit_ceiling():
    world,_=case()
    org=world.world_bible.mechanics[CONFIG]["organizations"]["guild"]
    org["institution"]={}
    org["offices"]["manager"]["jurisdictions"]={"trade":{
        "targets":["abstract_market:local"],"debit_limits":{"goods":2}}}
    before=create_initial_world_state(world,OPENING)
    out=advance(world,before)
    assert pool(world,out).last.bought==2 and stock(out,"guild")==48
    org["offices"]["manager"]["jurisdictions"]["trade"]["targets"]=["buyer"]
    before=create_initial_world_state(world,OPENING)
    out=advance(world,before)
    assert pool(world,out).last.bought==0 and stock(out,"guild")==50


def test_funded_npl3_order_reservation_precedes_spot_sale():
    from test_npl3_orders import effect
    from test_npl3_effects import bundle,configure,use
    from test_npl3_mechanism import const
    world,_=case()
    contract_world,_=old_case()
    world.world_bible.entities.append(contract_world.world_bible.entities[0])
    org=world.world_bible.mechanics[CONFIG]["organizations"]["guild"]
    org["assignments"]["hero"]="manager"
    before=create_initial_world_state(world,OPENING)
    next(r for r in before.faction_states if r.faction_id=="guild").resource_levels["goods"]=6
    before=configure(world,before,"open",bundle(effects=[effect("order_open",const(4))]))
    before,view=use(world,before,"open")
    assert view is not None
    out=advance(world,before)
    assert pool(world,out).last.bought==2 and stock(out,"guild")==4
    assert cash(out,"buyer")==0


def test_legacy_unconfigured_market_no_effect():
    world,before=old_case()
    end=primary(world,before,15)
    assert F3.apply_ame_market_periods(world,before,end)==end


def test_market_readback_has_exact_cash_but_does_not_reveal_private_trade_to_other_speakers():
    from app.schemas import StateDelta
    from app.services.narrative_consistency import AcceptedNarrativeContext, reconcile_market_readback
    world, initial = case()
    settled = advance(world, initial)
    private, = ame.known_market_trades(world, settled, "worker")
    assert (private.quantity, private.unit_price, private.settled_gross_cash, private.net_evaluation) == (6, 2, 12, None)
    assert not ame.known_market_trades(world, settled, "hero")
    visitor = next(c for c in world.world_bible.characters if c.id == "mira")
    false = OPENING.model_copy(update={"speaker_name":visitor.name,"narration":"窗外开始落雨。",
        "dialogue":"这笔市场成交入账0元。雨下得更急了。"})
    ctx = AcceptedNarrativeContext(world, settled, StateDelta(), settled)
    safe = reconcile_market_readback(false, ctx, f"我和{visitor.name}商量核对市场回执。",
                                     speaker_may_report=True)
    assert "入账0" not in safe.dialogue and "收入 12" not in safe.dialogue
    assert "可查的结算回执" in safe.dialogue and "雨下得更急了" in safe.dialogue
    assert safe.narration == false.narration


def test_market_readback_does_not_pin_latest_receipt_to_an_unrelated_historical_trade():
    from app.schemas import Choice, StateDelta
    from app.services.narrative_consistency import AcceptedNarrativeContext, reconcile_market_readback
    world, initial = case()
    settled = advance(world, initial)
    worker = next(c for c in world.world_bible.characters if c.id=="worker")
    ctx = AcceptedNarrativeContext(world, settled, StateDelta(), settled)
    older = OPENING.model_copy(update={"speaker_name":worker.name,"narration":"窗外开始落雨。",
        "dialogue":"昨天卖出3件，货款入账9元。那是另一本早期账簿。",
        "choices":[Choice(id="older",label="核对昨天那笔成交收入9元"),
                   Choice(id="hypothetical",label="如果用单价3成交，请先计算报价")]})
    assert reconcile_market_readback(older,ctx,f"我和{worker.name}商量查看昨天的成交回执。",
                                     speaker_may_report=True) == older
