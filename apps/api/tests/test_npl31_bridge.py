"""NPL3.1 initial bridge: real rights and market receipts, not synthetic prose."""
import pytest
from app.domain.entities import ComponentInstance, EntityDefinition, EntityProvenance, EntityRef
from app.services import npl3_mechanism as m, npl31_bridge as bridge
from app.services.state_engine import create_initial_world_state
from app.services.state_transition import migrate_world_state
from test_urs_rights import world_case, pool, ref
from test_ame_market import case as market_case, advance
from test_npl3_mechanism import const, balance, step


def test_own_direct_rights_and_entitlement_not_permission():
    world=world_case()
    hero,mira,guild=ref("character","hero"),ref("character","mira"),ref("faction","guild")
    world.world_bible.entities=[
        pool("equity",guild,[(hero,40),(mira,60)],["ownership","revenue"]),
        pool("access",guild,[(hero,1)],["use"],"eligibility"),
    ]
    state=create_initial_world_state(world)
    assert m.evaluate(m.Expression(op="right_metric",scope="guild",key="ownership_bp"),world,state,"hero")==4000
    assert bridge.right_metric(world,state,"mira","guild","ownership_bp")==6000
    assert bridge.right_metric(world,state,"hero","guild","use")==1
    assert bridge.right_metric(world,state,"mira","guild","use")==0
    with pytest.raises(ValueError):
        bridge.right_metric(world,state,"hero","guild","private_balance")
    assert bridge.catalogue(world,state,"hero")["own_rights"]==[
        {"organization":"guild","metrics":["ownership","ownership_bp","revenue","revenue_bp","use"]}]


def test_market_listener_real_receipt_known_scope_and_no_repeat():
    world,_=market_case()
    world.world_bible.entities.append(EntityDefinition(ref=EntityRef(kind=m.KIND,id="trade_bonus"),
        name="交易反馈",provenance=EntityProvenance(note="Synthetic reviewed listener"),
        components={m.CONFIG:ComponentInstance(type_id=m.CONFIG,data={
            "owner_id":"worker","attribute_id":"money","authority":"external_grant",
            "max_delta":5,"amount":const(5),"trigger":{"kind":"event","event_type":"market_trade"},
            "max_executions":3})}))
    before=create_initial_world_state(world)
    end=advance(world,before)
    assert bridge.accepted_source(world,before,end,"hero","market_trade",
        m.cursor_for(end,*((lambda x:(x[0],x[3]))(m.configs(world,end)["trade_bonus"])))) is None
    after=m.apply_due(world,before,end)
    assert balance(after,"worker")==balance(end,"worker")+5
    assert m.apply_due(world,before,after)==after
    assert migrate_world_state(world,after.model_dump(mode="json"))[0]==after
    # A prose-only event of the same type cannot mint a second effect.
    later=step(world,after,minutes=1)
    assert m.apply_due(world,after,later)==later
