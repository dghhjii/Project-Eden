"""NPL3.1 initial bridge: real rights and market receipts, not synthetic prose."""
import pytest
from app.domain.entities import ComponentInstance, EntityDefinition, EntityProvenance, EntityRef
from app.services import npl3_mechanism as m, npl31_bridge as bridge
from app.services.state_engine import create_initial_world_state
from app.services.state_transition import migrate_world_state
from test_urs_rights import world_case, pool, ref
from test_ame_market import case as market_case, advance
from test_npl3_mechanism import const, balance, step
from test_local_npc_behavior import offline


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


def test_system_action_real_independent_rights_and_failed_replay():
    from test_urs_integration import individual_world,term,H,M,G,consent
    from test_npl3_effects import configure,use
    from app.services import urs_rights as rights
    world=individual_world()
    world.world_bible.entities=[pool("equity",G,[(M,100)],["ownership","vote"],
        transfer_rule="consent",cash_attribute="money",
        terms={"sale":term("transfer",M,H,60,8,{"mira":20})})]
    state=create_initial_world_state(world)
    spec={"owner_id":"hero","authority":"system_action","trigger":{"kind":"manual"},
          "system_action":{"family":"rights","command":"权益 同意 equity sale character:hero"}}
    state=configure(world,state,"sign",spec)
    before=state
    state,view=use(world,state,"sign")
    assert view is not None and state.turn_index==before.turn_index+1
    assert rights.direct_fraction(world,state,H,G,"ownership")==0
    assert balance(state)==balance(before)
    denied,view=use(world,state,"sign")
    assert view is None and denied==state
    state=consent(world,state,"equity","sale",M)
    assert bridge.right_metric(world,state,"hero","guild","ownership_bp")==6000
    assert balance(state)==balance(before)-8
    assert migrate_world_state(world,state.model_dump(mode="json"))[0]==state


def test_manual_governance_mechanism_proposes_not_forces_vote():
    from test_oae2_governance import case as gov_case
    from test_npl3_effects import configure,use
    from app.services import oae2_governance as gov
    from app.services.oae_organization import permitted
    world,state=gov_case()
    spec={"owner_id":"hero","authority":"system_action","trigger":{"kind":"manual"},
          "system_action":{"family":"governance","command":"组织治理 交接 guild mira worker"}}
    state=configure(world,state,"proposal",spec)
    after,view=use(world,state,"proposal")
    assert view is not None
    assert gov.records(after)[-1].kind=="motion"
    assert permitted(world,after,"guild","mira","internal_reform")
    assert not permitted(world,after,"guild","worker","internal_reform")
    assert bridge.organization_metric(world,after,"hero","guild","governance_pending")==1
    assert migrate_world_state(world,after.model_dump(mode="json"))[0]==after


def test_nominal_and_effective_authority_queries_and_mechanism_delegation():
    from test_oae2_authority import case as auth_case
    from test_npl3_effects import configure,use
    world,state=auth_case()
    assert bridge.organization_metric(world,state,"hero","guild","nominal_other")==1
    assert bridge.organization_metric(world,state,"hero","guild","effective_other")==1
    spec={"owner_id":"hero","authority":"system_action","trigger":{"kind":"manual"},
          "system_action":{"family":"authority","command":"组织权限 委托 guild worker other"}}
    state=configure(world,state,"delegate",spec)
    after,view=use(world,state,"delegate")
    assert view is not None
    assert bridge.organization_metric(world,after,"hero","guild","nominal_other")==1
    assert bridge.organization_metric(world,after,"hero","guild","effective_other")==0
    assert bridge.organization_metric(world,after,"worker","guild","effective_other")==1
    assert migrate_world_state(world,after.model_dump(mode="json"))[0]==after


def test_scoped_market_quantity_and_actual_receipt_value():
    from test_ame_market import base, pool as market_pool
    world,_=market_case(base(traders=[dict(faction="guild",actor="worker",side="sell",
        quantity=10,limit_price=1,unit_value=1)]))
    from app.services.oae_organization import CONFIG
    world.world_bible.mechanics[CONFIG]["organizations"]["guild"]["decision"]={"action_cost":1}
    world.world_bible.entities.extend([
        EntityDefinition(ref=EntityRef(kind=m.KIND,id="quantity"),name="交易意愿",
            provenance=EntityProvenance(note="Synthetic reviewed modifier"),
            components={m.CONFIG:ComponentInstance(type_id=m.CONFIG,data={
                "owner_id":"worker","authority":"modifier","trigger":{"kind":"manual"},
                "modifiers":[{"rule_id":"local","slot":"system.market.quantity_bp","mode":"override","amount":const(5000)}]})}),
        EntityDefinition(ref=EntityRef(kind=m.KIND,id="trade_value"),name="成交奖励",
            provenance=EntityProvenance(note="Synthetic reviewed listener"),
            components={m.CONFIG:ComponentInstance(type_id=m.CONFIG,data={
                "owner_id":"worker","attribute_id":"money","authority":"external_grant","max_delta":100,
                "trigger":{"kind":"event","event_type":"market_trade","event_scope":"local"},
                "amount":{"op":"system_event_value","key":"quantity"}})})])
    before=create_initial_world_state(world)
    end=advance(world,before)
    quantity=market_pool(world,end).last.bought
    assert quantity==5
    after=m.apply_due(world,before,end)
    assert balance(after,"worker")==balance(end,"worker")+quantity
    assert m.apply_due(world,before,after)==after
    assert migrate_world_state(world,after.model_dump(mode="json"))[0]==after


def test_npc_incentive_changes_real_choice_not_objective_outcome():
    from test_oae2_opportunity import case as work_case,work,stocks
    from app.services.oae_organization import CONFIG
    from app.services.oae2_opportunity import records
    world,state=work_case(second=False)
    world.world_bible.mechanics[CONFIG]["organizations"]["guild"]["decision"]={
        "organization_weight":1,"personal_weight":0,"allied_weight":0,"action_cost":35}
    baseline,event=work(world,state)
    assert event is None and not records(baseline)
    world.world_bible.entities.extend([
        EntityDefinition(ref=EntityRef(kind=m.KIND,id="ambition"),name="经营激励",
            provenance=EntityProvenance(note="Synthetic reviewed modifier"),
            components={m.CONFIG:ComponentInstance(type_id=m.CONFIG,data={
                "owner_id":"worker","authority":"modifier","trigger":{"kind":"manual"},
                "modifiers":[{"rule_id":"guild","slot":"system.organization.opportunity_gain_bp",
                    "mode":"override","amount":const(20000)}]})}),
        EntityDefinition(ref=EntityRef(kind=m.KIND,id="earned_reward"),name="真实功绩奖励",
            provenance=EntityProvenance(note="Synthetic reviewed listener"),
            components={m.CONFIG:ComponentInstance(type_id=m.CONFIG,data={
                "owner_id":"worker","attribute_id":"money","authority":"external_grant","max_delta":100,
                "trigger":{"kind":"event","event_type":"organization_achievement","event_scope":"guild"},
                "amount":{"op":"system_event_value","key":"merit"}})})])
    state,event=work(world,state)
    assert event is not None and records(state)[0].stage=="start"
    assert stocks(state)=={"原料":50,"成果":20}
    before=state
    state,event=work(world,state,30)
    assert event is not None and records(state)[-1].stage=="success"
    assert records(state)[-1].merit==23 and stocks(state)=={"原料":48,"成果":25}
    after=m.apply_due(world,before,state)
    assert balance(after,"worker")==balance(state,"worker")+23
    assert m.apply_due(world,before,after)==after


@pytest.mark.parametrize("genre",["现代企业","古代商号","修仙宗门","都市共同财产"])
@pytest.mark.parametrize("saved",[False,True])
def test_system_action_http_independent_consent_and_rollback(offline,genre,saved):
    from test_urs_integration import individual_world,term,H,M,G
    from test_npl3_effects import configuration,OPENING,create_session,get_session,WorldState
    from app.services import urs_rights as rights
    world=individual_world(genre)
    world.world_bible.entities=[pool("equity",G,[(M,100)],["ownership","vote"],
        transfer_rule="consent",cash_attribute="money",
        terms={"sale":term("transfer",M,H,60,8,{"mira":20})})]
    state=create_initial_world_state(world,OPENING)
    if saved:
        sid=create_session(world,OPENING)["session_id"]
        state=get_session(sid)["world_state"]
        endpoint=f"/api/sessions/{sid}/turns"
    else:
        endpoint="/api/game/turn"
    def call(action,ok=True):
        nonlocal state
        body={"player_action":action,"director_preference":"no_intervention"}
        if not saved:
            body.update(world=world.model_dump(mode="json"),world_state=state.model_dump(mode="json"))
        response=offline.post(endpoint,json=body)
        if not ok:
            assert response.status_code!=200,response.text
            if saved:
                assert get_session(sid)["world_state"]==state
            return
        assert response.status_code==200,response.text
        state=WorldState.model_validate(response.json()["world_state"])
    spec={"owner_id":"hero","authority":"system_action","trigger":{"kind":"manual"},
          "system_action":{"family":"rights","command":"权益 同意 equity sale character:hero"}}
    call(configuration("sign",spec))
    before=balance(state)
    call("机制 live-sign 使用")
    assert rights.direct_fraction(world,state,H,G,"ownership")==0
    assert balance(state)==before
    assert any(e.id.startswith("npl3-") and e.caused_by_event_ids for e in state.events)
    call("机制 live-sign 使用",False)
    if saved:
        assert get_session(sid)["world_state"]==state
    assert migrate_world_state(world,state.model_dump(mode="json"))[0]==state
