"""UWE01/02 first vertical slice: real AME/F3 and saved/ephemeral consumers."""
import pytest
from app.services import ame_market as ame
from app.services.state_transition import StateTransitionService as F3
from app.services.oae_organization import CONFIG
from app.schemas import WorldState, StateDelta, CacheMetrics
from app.repositories.sessions import create_session, get_session
from app import main as api
from test_ame_market import base, case, pool, advance
from test_npl3_orders import cash
from test_oae_operations import OPENING
from test_local_npc_behavior import offline


def society(**updates):
    w,_=case(base())
    spec=dict(region_id=w.world_bible.locations[0].id, carrying_capacity=200,
              household_need_bp=5000, cohorts=[
                  {"id":"owners","initial":80,"mobility_target":"workers","mobility_bp":10000},
                  {"id":"workers","initial":20}])
    spec.update(updates)
    return spec


def credit(**updates):
    spec=dict(faction="guild", actor="worker", principal=10, draw_below_cash=21,
              interest_bp=2000, delay_periods=1, installment=7)
    spec.update(updates)
    return spec


def test_cohort_shortage_mobility_and_conservation():
    w,s=case(base(demand=0,background={"production":40},society=society()),"古代")
    out=advance(w,s)
    p=pool(w,out)
    assert p.last.household_used==40 and p.last.household_shortfall==10
    assert p.society.populations=={"owners":64,"workers":36}
    assert p.last.evolution.moved==16
    assert sum(p.society.populations.values())==100
    assert F3.apply_ame_market_periods(w,s,out)==out
    forged=out.model_copy(deep=True)
    row=next(r for r in forged.entity_states if r.ref.kind==ame.KIND)
    row.components[ame.STATE].data["society"]["populations"]["owners"]+=1
    with pytest.raises(ValueError):
        ame.validate_continuation(w,s,forged)


def test_births_deaths_and_capacity():
    policy=society(carrying_capacity=105,household_need_bp=1000,
                   cohorts=[{"id":"population","initial":100,"births_bp":2000,"deaths_bp":1000}])
    w,s=case(base(demand=0,background={"production":100},society=policy))
    out=advance(w,s)
    p=pool(w,out)
    assert p.last.evolution.deaths==10 and p.last.evolution.births==15
    assert p.society.populations["population"]==105


def test_knowledge_consumes_real_surplus_and_changes_next_harvest():
    policy=society(household_need_bp=1000,
        knowledge={"material_per_period":4,"materials_required":8,"yield_bonus_bp":5000})
    w,s=case(base(demand=0,background={"production":20},society=policy))
    s=advance(w,s)
    p=pool(w,s)
    assert (p.last.harvest,p.last.household_used,p.last.evolution.research_used,p.last.surplus)==(20,10,4,6)
    s=advance(w,s)
    p=pool(w,s)
    assert p.society.research_materials==8 and p.last.harvest==20
    s=advance(w,s)
    p=pool(w,s)
    assert (p.last.harvest,p.last.evolution.research_used,p.last.surplus)==(30,0,20)
    assert p.stock==32


def test_no_surplus_no_research():
    policy=society(knowledge={"material_per_period":4,"materials_required":8,"yield_bonus_bp":5000})
    w,s=case(base(demand=0,background={"production":20},society=policy))
    p=pool(w,advance(w,s))
    assert p.last.household_shortfall==30 and p.society.research_materials==0


def test_credit_real_cash_interest_and_no_second_draw():
    w,s=case(base(demand=0,credit=credit()))
    total=pool(w,s).cash+cash(s,"guild")
    s=advance(w,s)
    p=pool(w,s)
    assert p.last.credit.draw==10 and p.credit.balance==12
    assert cash(s,"guild")==30 and p.cash==90
    s=advance(w,s)
    assert pool(w,s).credit.balance==5 and cash(s,"guild")==23
    s=advance(w,s)
    p=pool(w,s)
    assert p.credit.balance==0 and p.credit.repaid==12 and cash(s,"guild")==18
    assert p.cash+cash(s,"guild")==total
    s=advance(w,s)
    assert pool(w,s).last.credit.draw==0 and cash(s,"guild")==18


def test_credit_default_does_not_mint_or_seize():
    w,s=case(base(demand=0,credit=credit()))
    s=advance(w,s)
    w.world_bible.mechanics[CONFIG]["organizations"]["guild"]["offices"]["manager"]["actions"]=["internal_reform"]
    out=advance(w,s)
    p=pool(w,out)
    assert p.last.credit.due==7 and p.last.credit.paid==0
    assert p.credit.missed_periods==1 and p.credit.balance==12
    assert p.cash==pool(w,s).cash and cash(out,"guild")==cash(s,"guild")


def test_credit_unfunded_and_invalid_reviewed_policy():
    w,s=case(base(demand=0,initial_cash=5,credit=credit()))
    p=pool(w,advance(w,s))
    assert p.credit.draw_period is None and p.credit.balance==0
    with pytest.raises(ValueError):
        case(base(background={"production":10},society=society(region_id="missing-region")))
    with pytest.raises(ValueError):
        case(base(background={"production":10,"self_use":1},society=society()))


def test_disabled_world_serialization_unchanged():
    w,s=case(base())
    out=advance(w,s)
    data=next(r for r in out.entity_states if r.ref.kind==ame.KIND).components[ame.STATE].data
    assert "society" not in data and "credit" not in data
    assert "evolution" not in data["last"] and "credit" not in data["last"]


@pytest.mark.parametrize("saved",[False,True])
def test_real_http_population_knowledge_credit(offline,monkeypatch,saved):
    policy=society(household_need_bp=1000,
        knowledge={"material_per_period":4,"materials_required":8,"yield_bonus_bp":5000})
    w,s=case(base(demand=0,background={"production":20},society=policy,credit=credit()))
    async def story(*args,**kwargs):
        return OPENING,StateDelta(time_advance_minutes=15),"local-fallback",CacheMetrics()
    monkeypatch.setattr(api,"direct_story_turn",story)
    if saved:
        sid=create_session(w,OPENING)["session_id"]
        s=get_session(sid)["world_state"]
        endpoint=f"/api/sessions/{sid}/turns"
    else:
        endpoint="/api/game/turn"
    body={"player_action":"观察","director_preference":"no_intervention"}
    if not saved:
        body.update(world=w.model_dump(mode="json"),world_state=s.model_dump(mode="json"))
    response=offline.post(endpoint,json=body)
    assert response.status_code==200,response.text
    out=WorldState.model_validate(response.json()["world_state"])
    p=pool(w,out)
    assert p.society.research_materials==4 and p.credit.balance==12
    assert cash(out,"guild")==cash(s,"guild")+10
    if saved:
        assert get_session(sid)["world_state"]==out


def regional_world(*, connected=True):
    from app.schemas import WorldLocation
    from app.services.state_engine import create_initial_world_state
    from test_ame_market import definition
    source=society(household_need_bp=5000,cohorts=[{"id":"people","initial":100}])
    w,_=case(base(demand=0,background={"production":0},society=source))
    w.world_bible.locations.append(WorldLocation(id="uwe-remote",name="远方地区",description="Synthetic migration target"))
    if connected:
        next(l for l in w.world_bible.locations if l.id==source["region_id"]).connections=["uwe-remote"]
    w.world_bible.entities[0].components[ame.CONFIG].data["society"]["migrations"]=[
        {"destination":"remote","cohort":"people","rate_bp":5000}]
    remote=society(region_id="uwe-remote",household_need_bp=5000,
                   cohorts=[{"id":"people","initial":20}])
    w.world_bible.entities.append(definition(base(demand=0,background={"production":50},society=remote),"remote"))
    return w,create_initial_world_state(w,OPENING)


def test_regional_migration_uses_previous_shortage_and_paired_receipts():
    w,s=regional_world()
    s=advance(w,s)
    assert pool(w,s).society.populations["people"]==100
    out=advance(w,s)
    e,m,_,fp=ame.configurations(w)["remote"]
    local,remote=pool(w,out),ame._pool(out,e,m,fp)
    assert (local.society.populations["people"],remote.society.populations["people"])==(50,70)
    assert local.last.evolution.outbound=={"remote":{"people":50}}
    assert remote.last.evolution.inbound=={"local":{"people":50}}
    assert remote.last.household_used==35
    assert sum(local.society.populations.values())+sum(remote.society.populations.values())==120
    forged=out.model_copy(deep=True)
    row=next(r for r in forged.entity_states if r.ref.id=="remote")
    row.components[ame.STATE].data["last"]["evolution"]["inbound"]["local"]["people"]=51
    with pytest.raises(ValueError):
        ame.validate_continuation(w,s,forged)


def test_migration_requires_actual_map_connection():
    with pytest.raises(ValueError):
        regional_world(connected=False)


def test_reviewed_knowledge_transfer_requires_source_mastery_and_real_materials():
    from app.schemas import WorldLocation
    from app.services.state_engine import create_initial_world_state
    from test_ame_market import definition
    source=society(household_need_bp=1000,knowledge={"key":"craft","material_per_period":4,
                   "materials_required":4,"yield_bonus_bp":5000})
    w,_=case(base(demand=0,background={"production":30},society=source))
    w.world_bible.locations.append(WorldLocation(id="uwe-remote",name="远方地区",description="Synthetic research target"))
    next(l for l in w.world_bible.locations if l.id==source["region_id"]).connections=["uwe-remote"]
    dest=society(region_id="uwe-remote",household_need_bp=1000,knowledge={
        "key":"craft","source_market":"local","material_per_period":2,"materials_required":2,"yield_bonus_bp":5000})
    w.world_bible.entities.append(definition(base(demand=0,background={"production":30},society=dest),"remote"))
    s=create_initial_world_state(w,OPENING)
    e,m,_,fp=ame.configurations(w)["remote"]
    s=advance(w,s)
    assert pool(w,s).society.research_materials==4
    p=ame._pool(s,e,m,fp)
    assert p.society.research_materials==0 and not p.last.evolution.source_ready
    s=advance(w,s)
    p=ame._pool(s,e,m,fp)
    assert p.society.research_materials==2 and p.last.evolution.source_ready and p.last.harvest==30
    s=advance(w,s)
    assert ame._pool(s,e,m,fp).last.harvest==45


def test_disclosed_debt_blocks_second_loan_until_paid():
    from app.services.state_engine import create_initial_world_state
    from test_ame_market import definition
    w,_=case(base(demand=0,credit=credit()))
    w.world_bible.entities.append(definition(base(demand=0,credit=credit(
        draw_below_cash=100,disclosed_sources=["local"])),"remote"))
    s=create_initial_world_state(w,OPENING)
    e,m,_,fp=ame.configurations(w)["remote"]
    total=pool(w,s).cash+ame._pool(s,e,m,fp).cash+cash(s,"guild")
    s=advance(w,s)
    assert pool(w,s).credit.balance==12 and ame._pool(s,e,m,fp).credit.draw_period is None
    s=advance(w,s)
    assert ame._pool(s,e,m,fp).credit.draw_period is None
    s=advance(w,s)
    assert pool(w,s).credit.balance==0 and ame._pool(s,e,m,fp).credit.draw_period is None
    s=advance(w,s)
    p=ame._pool(s,e,m,fp)
    assert p.credit.balance==12 and p.last.credit.draw==10
    assert p.cash+pool(w,s).cash+cash(s,"guild")==total


def test_wrong_credit_disclosure_is_rejected():
    from app.services.state_engine import create_initial_world_state
    from test_ame_market import definition
    w,_=case(base(demand=0,credit=credit()))
    w.world_bible.entities.append(definition(base(demand=0,credit=credit(
        faction="buyer",actor="mira",disclosed_sources=["local"])),"remote"))
    with pytest.raises(ValueError):
        create_initial_world_state(w,OPENING)


def ration_world():
    from app.services.state_engine import create_initial_world_state
    from test_urs_rights import ref, pool as rights_pool
    from test_urs_integration import term
    policy=society(household_need_bp=10000,cohorts=[
        {"id":"owners","initial":50},{"id":"workers","initial":50}])
    w,_=case(base(demand=0,background={"production":50},society=policy),"古代")
    policy["cohorts"][0]["holder_faction"]="guild"
    policy["cohorts"][1]["holder_faction"]="buyer"
    policy["ration"]={"rights_pool":"land","entitlement_bp":10000}
    w.world_bible.entities[0].components[ame.CONFIG].data["society"]=policy
    g,b=ref("faction","guild"),ref("faction","buyer")
    w.world_bible.entities.append(rights_pool("land",ref("location",policy["region_id"]),[(g,90),(b,10)],
        ["ownership"],transfer_rule="consent",representatives={"guild":"manager","buyer":"manager"},
        terms={"reform":term("grant",g,b,40,npc={"worker":100,"mira":100})}))
    return w,create_initial_world_state(w,OPENING)


def test_real_urs_entitlement_allocates_finite_household_goods():
    w,s=ration_world()
    out=advance(w,s)
    p=pool(w,out)
    assert p.last.evolution.rights_units=={"owners":90,"workers":10}
    assert p.last.evolution.rations=={"owners":45,"workers":5}
    assert sum(p.last.evolution.rations.values())==p.last.household_used==50
    assert p.last.household_shortfall==50


def test_actual_urs_transfer_changes_next_ration_without_second_ownership_ledger():
    from test_urs_integration import consent, G, B
    w,s=ration_world()
    s=advance(w,s)
    assert pool(w,s).last.evolution.rations=={"owners":45,"workers":5}
    s=consent(w,s,"land","reform",G,"worker")
    s=consent(w,s,"land","reform",B,"mira")
    out=advance(w,s)
    assert pool(w,out).last.evolution.rights_units=={"owners":50,"workers":50}
    assert pool(w,out).last.evolution.rations=={"owners":25,"workers":25}


def test_renewable_stock_limits_actual_harvest_and_recovers():
    policy=society(household_need_bp=1000,natural={
        "capacity":30,"initial_stock":20,"regeneration":5})
    w,s=case(base(demand=0,background={"production":15},society=policy))
    s=advance(w,s)
    p=pool(w,s)
    assert (p.last.harvest,p.society.natural_stock,p.last.evolution.natural_regenerated)==(15,10,5)
    s=advance(w,s)
    assert pool(w,s).society.natural_stock==0
    s=advance(w,s)
    p=pool(w,s)
    assert p.last.harvest==5 and p.last.household_shortfall==5
    assert p.last.evolution.natural_extracted==5 and p.society.natural_stock==0
    forged=s.model_copy(deep=True)
    row=next(r for r in forged.entity_states if r.ref.kind==ame.KIND)
    row.components[ame.STATE].data["society"]["natural_stock"]=1
    with pytest.raises(ValueError):
        ame.validate_snapshot(w,forged)


def development(**kw):
    d=dict(faction="guild",actor="worker",cash_per_stage=4,materials_per_stage=3,
           stages=2,yield_bonus_bp=10000,cash_reserve=12)
    d.update(kw)
    return d


def test_infrastructure_actual_cash_materials_and_lagged_productivity():
    policy=society(household_need_bp=1000,development=development())
    w,s=case(base(demand=0,background={"production":20},society=policy))
    total=pool(w,s).cash+cash(s,"guild")
    s=advance(w,s)
    p=pool(w,s)
    assert (p.last.harvest,p.last.surplus,p.society.development_stages)==(20,7,1)
    assert p.last.evolution.investment_cash==4 and p.last.evolution.investment_materials==3
    assert p.cash==104 and cash(s,"guild")==16
    s=advance(w,s)
    p=pool(w,s)
    assert (p.last.harvest,p.last.surplus,p.society.development_stages)==(30,17,2)
    assert p.cash+cash(s,"guild")==total
    s=advance(w,s)
    p=pool(w,s)
    assert (p.last.harvest,p.last.surplus,p.society.development_stages)==(40,30,2)
    assert p.last.evolution.investment_cash==0 and cash(s,"guild")==12


def test_infrastructure_needs_both_cash_and_surplus_and_current_permission():
    policy=society(household_need_bp=1000,development=development(cash_reserve=19))
    w,s=case(base(demand=0,background={"production":20},society=policy))
    p=pool(w,advance(w,s))
    assert p.society.development_stages==0 and p.last.surplus==10
    policy=society(development=development())
    w,s=case(base(demand=0,background={"production":20},society=policy))
    p=pool(w,advance(w,s))
    assert p.society.development_stages==0 and p.last.household_shortfall==30
    policy=society(household_need_bp=1000,development=development())
    w,s=case(base(demand=0,background={"production":20},society=policy))
    w.world_bible.mechanics[CONFIG]["organizations"]["guild"]["offices"]["manager"]["actions"]=["internal_reform"]
    p=pool(w,advance(w,s))
    assert p.society.development_stages==0 and p.cash==100


def standing_obligation(**kw):
    spec=dict(faction="guild",actor="worker",direction="faction_to_market",
              amount=7,periods=3,payment_limit=9,cash_reserve=10)
    spec.update(kw)
    return spec


def test_recurring_obligation_preserves_arrears_and_pays_after_contract_end():
    w,s=case(base(demand=0,obligation=standing_obligation()))
    total=cash(s,"guild")+pool(w,s).cash
    s=advance(w,s)
    p=pool(w,s)
    assert (p.obligation.billed_periods,p.obligation.paid,p.obligation.arrears)==(1,7,0)
    s=advance(w,s)
    p=pool(w,s)
    assert (p.obligation.paid,p.obligation.arrears)==(10,4)
    s=advance(w,s)
    p=pool(w,s)
    assert (p.obligation.paid,p.obligation.arrears,p.obligation.missed_settlements)==(10,11,2)
    s=advance(w,s)
    p=pool(w,s)
    assert (p.last.obligation.accrued,p.last.obligation.paid,p.obligation.arrears)==(0,0,11)
    assert cash(s,"guild")+p.cash==total
    # A later legal AME sale replenishes cash; collection resumes next cycle.
    # Independently test restored liquidity at the opening state.
    s=s.model_copy(deep=True)
    s.entity_attributes["faction:guild"]["money"]+=11
    s=advance(w,s)
    p=pool(w,s)
    assert (p.obligation.paid,p.obligation.arrears)==(19,2)
    s=advance(w,s)
    assert pool(w,s).obligation.arrears==0


def test_recurring_obligation_accrues_skipped_boundaries_and_finite_term():
    w,s=case(base(demand=0,obligation=standing_obligation(cash_reserve=0)))
    s=advance(w,s,minutes=60)
    p=pool(w,s)
    assert p.last.obligation.accrued==21 and p.obligation.billed_periods==3
    assert p.obligation.arrears==12 and cash(s,"guild")==11
    s=advance(w,s)
    assert pool(w,s).last.obligation.accrued==0
    forged=s.model_copy(deep=True)
    row=next(r for r in forged.entity_states if r.ref.kind==ame.KIND)
    row.components[ame.STATE].data["obligation"]["arrears"]-=1
    with pytest.raises(ValueError):
        ame.validate_snapshot(w,forged)


def test_market_to_faction_contract_uses_finite_cash_and_reserve():
    w,s=case(base(demand=0,initial_cash=12,obligation=standing_obligation(
        direction="market_to_faction",amount=8,cash_reserve=5)))
    total=cash(s,"guild")+pool(w,s).cash
    s=advance(w,s)
    p=pool(w,s)
    assert p.cash==5 and p.obligation.arrears==1
    assert cash(s,"guild")==27 and cash(s,"guild")+p.cash==total
    s=advance(w,s)
    assert pool(w,s).obligation.arrears==9


def test_population_loss_reduces_real_workforce_harvest_and_discretionary_demand():
    policy=society(household_need_bp=1000,workforce_required=100,discretionary_need_bp=2000,
        cohorts=[{"id":"workers","initial":100,"labor_bp":10000,"deaths_bp":2000}])
    w,s=case(base(demand=0,background={"production":100},society=policy))
    s=advance(w,s)
    p=pool(w,s)
    assert p.last.harvest==100 and p.last.consumed==20
    assert p.society.populations["workers"]==80
    s=advance(w,s)
    p=pool(w,s)
    assert p.last.harvest==80 and p.last.consumed==16
    assert p.last.household_used==8 and p.society.populations["workers"]==64


def test_real_payroll_shortfall_reduces_next_workforce_output_and_demand():
    policy=society(household_need_bp=1000,workforce_required=100,discretionary_need_bp=2000,
        cohorts=[{"id":"workers","initial":100,"labor_bp":10000}])
    w,s=case(base(demand=0,background={"production":100},society=policy,
        macro={"min_capacity_bp":0,"demand_floor_bp":0,"employment_step_bp":2000},
        cash_flows=[{"faction":"guild","actor":"worker","direction":"faction_to_market",
                     "amount":100,"employment_scaled":True}]))
    s=advance(w,s)
    p=pool(w,s)
    assert p.last.macro.payroll_due==100 and p.last.macro.payroll_paid==20
    assert p.last.harvest==100 and p.last.macro.demand==20
    s=advance(w,s)
    p=pool(w,s)
    assert p.last.macro.employment_bp==8000 and p.last.macro.demand==16
    assert p.last.harvest<=80


def test_demographic_demand_requires_exclusive_consumer():
    policy=society(discretionary_need_bp=2000)
    with pytest.raises(ValueError):
        case(base(demand=10,background={"production":100},society=policy))


def technology_work_world(*,key="advanced"):
    from app.services.state_engine import create_initial_world_state
    from test_oae2_opportunity import case as work_case
    from test_ame_market import definition
    w,old=work_case(second=False)
    policy=society(region_id="port",household_need_bp=1000,knowledge={
        "key":"advanced","material_per_period":4,"materials_required":8,"yield_bonus_bp":0})
    w.world_bible.entities.append(definition(base(resource="成果",demand=0,
        background={"production":20},society=policy)))
    rule=w.world_bible.mechanics[CONFIG]["organizations"]["guild"]["opportunities"]["local"]
    rule["technology"]={"market":"local","key":key}
    s=create_initial_world_state(w,OPENING)
    s.faction_states=old.faction_states
    s.entity_attributes=old.entity_attributes
    s.npc_relationships=old.npc_relationships
    return w,s


def test_real_knowledge_unlocks_actual_ure_organization_project():
    from test_oae2_opportunity import stocks, SCOPE
    from test_oae_operations import primary
    from app.services.oae2_opportunity import records,merit
    from app.services.state_transition import migrate_world_state
    w,s=technology_work_world()
    for i in range(5):
        before=s
        candidate=primary(w,s,15)
        candidate,event=F3.apply_oae2_opportunity(w,s,candidate,scope=SCOPE)
        s=F3.apply_ame_market_periods(w,before,candidate)
        assert migrate_world_state(w,s.model_dump(mode="json"))[0]==s
        ame.validate_continuation(w,before,s)
        if i<2:
            assert not records(s)
        if i==1:
            assert pool(w,s).society.mastered_turn==s.turn_index
        if i==2:
            assert records(s)[0].stage=="start"
            assert records(s)[0].turn>pool(w,s).society.mastered_turn
    assert records(s)[-1].stage=="success"
    assert stocks(s)=={"原料":48,"成果":25}
    assert merit(s,"guild","worker")==23


def test_wrong_technology_identity_is_rejected():
    with pytest.raises(ValueError):
        technology_work_world(key="unknown")


def test_reviewed_dormant_cohort_activates_then_merges_when_small():
    policy=society(household_need_bp=10000,cohorts=[
        {"id":"source","initial":100,"mobility_target":"new","mobility_bp":10000},
        {"id":"new","initial":0,"deaths_bp":5000,"merge_target":"stable","merge_below":10},
        {"id":"stable","initial":0}])
    w,s=case(base(demand=0,background={"production":80},society=policy))
    s=advance(w,s)
    p=pool(w,s)
    assert p.society.populations=={"source":80,"new":20,"stable":0}
    assert p.last.evolution.activated==["new"]
    s=advance(w,s)
    p=pool(w,s)
    # Ten deaths and 16 additional transfers under pressure prevent early merger.
    assert p.society.populations=={"source":64,"new":26,"stable":0}
    assert not p.last.evolution.merged


def test_small_cohort_merge_conserves_population_and_rejects_cycles():
    policy=society(household_need_bp=1000,cohorts=[
        {"id":"small","initial":9,"merge_target":"stable","merge_below":10},
        {"id":"stable","initial":91}])
    w,s=case(base(demand=0,background={"production":100},society=policy))
    s=advance(w,s)
    p=pool(w,s)
    assert p.society.populations=={"small":0,"stable":100}
    assert p.last.evolution.retired==["small"] and p.last.evolution.merged=={"small":9}
    bad=society(cohorts=[
        {"id":"a","initial":50,"merge_target":"b","merge_below":10},
        {"id":"b","initial":50,"merge_target":"a","merge_below":10}])
    with pytest.raises(ValueError):
        case(base(demand=0,background={"production":100},society=bad))


def add_life(world,actor,age,lifespan=80):
    from app.services import npl3_life as life
    from app.domain.entities import EntityDefinition,EntityRef,EntityProvenance,ComponentInstance
    world.world_bible.mechanics["attributes"]["hp"]={"label":"生命","kind":"integer","default":10,"minimum":0,"maximum":10}
    world.world_bible.entities.append(EntityDefinition(ref=EntityRef(kind=life.KIND,id=actor+"-life"),
        name="生命",provenance=EntityProvenance(note="Synthetic named life policy"),
        components={life.CONFIG:ComponentInstance(type_id=life.CONFIG,data={
            "owner_id":actor,"health_attribute":"hp","initial_age_years":age,"lifespan_years":lifespan})}))


def test_named_actor_ages_and_dies_using_existing_life_clock():
    from app.services.state_engine import create_initial_world_state
    from app.services import uwe_evolution as uwe,npl3_life as life
    policy=society(household_need_bp=1000,named_members=[
        {"actor":"worker","cohort":"workers","origin":"native","elder_years":60}])
    w,_=case(base(demand=0,background={"production":100}))
    add_life(w,"worker",59,61)
    w.world_bible.entities[0].components[ame.CONFIG].data["society"]=policy
    s=create_initial_world_state(w,OPENING)
    assert uwe.represented_population(pool(w,s).society)==101
    s=advance(w,s)
    assert pool(w,s).society.named_stages=={"worker":"adult"}
    s.day_index=366
    s.minute_of_day=465
    s.world_time=f"第 {s.day_index} 天 07:45"
    s=advance(w,s)
    assert pool(w,s).society.named_stages=={"worker":"elder"}
    s.day_index=731
    s.minute_of_day=465
    s.world_time=f"第 {s.day_index} 天 07:45"
    s=advance(w,s)
    p=pool(w,s)
    assert life.dead(w,s,"worker") and p.society.named_stages=={"worker":"dead"}
    assert uwe.represented_population(p.society)==100


def test_reserved_population_slot_becomes_real_npc_without_double_count():
    from app.services.state_engine import create_initial_world_state
    from app.services import uwe_evolution as uwe
    from test_npl3_spawn import case as spawn_case,config,ID,CONFIG as SPAWN_CONFIG
    from test_npl3_effects import configure,use
    from test_ame_market import definition
    w,_=spawn_case()
    w.world_bible.entities[0].components[SPAWN_CONFIG].data["parents"]=[]
    add_life(w,ID,20)
    policy=society(region_id="port",household_need_bp=1000,named_members=[
        {"actor":ID,"cohort":"workers","origin":"reserved"}])
    w.world_bible.entities.append(definition(base(demand=0,background={"production":20},society=policy)))
    s=create_initial_world_state(w,OPENING)
    p=pool(w,s)
    assert p.society.populations["workers"]==19 and p.society.named_stages[ID]=="reserved"
    assert uwe.represented_population(p.society)==100
    s=configure(w,s,"spawn",config())
    s,view=use(w,s,"spawn")
    assert view and "character:"+ID in s.entity_attributes
    s=advance(w,s)
    p=pool(w,s)
    assert p.society.named_stages[ID]=="adult"
    assert p.society.populations["workers"]==19 and uwe.represented_population(p.society)==100


def test_actual_family_birth_adds_named_person_not_anonymous_duplicate():
    from app.services.state_engine import create_initial_world_state
    from app.services import uwe_evolution as uwe
    from test_npl3_spawn import family_case,family_advance
    from test_npl3_effects import configure,bundle
    from test_ame_market import definition
    w,_=family_case(gestation=45,repeat=1,life_policy=True)
    child="npl3spawn-family-child"
    policy=society(region_id="port",household_need_bp=1000,named_members=[
        {"actor":"hero","cohort":"owners","origin":"native"},
        {"actor":"mira","cohort":"workers","origin":"native"},
        {"actor":child,"cohort":"workers","origin":"birth"}])
    w.world_bible.entities.append(definition(base(demand=0,background={"production":20},society=policy)))
    s=create_initial_world_state(w,OPENING)
    birth=bundle(effects=[{"kind":"spawn_group","template_id":"new-group"}])
    birth["trigger"]={"kind":"event","event_type":"rule_action","event_rule_id":"family_birth","event_outcome":"success"}
    s=configure(w,s,"family",birth)
    before=s
    s=family_advance(w,s,30,"family_birth")
    s=F3.apply_ame_market_periods(w,before,s)
    p=pool(w,s)
    assert p.society.named_stages[child]=="unborn" and uwe.represented_population(p.society)==102
    before=s
    s=family_advance(w,s,45)
    s=F3.apply_ame_market_periods(w,before,s)
    p=pool(w,s)
    assert "character:"+child in s.entity_attributes and p.society.named_stages[child]=="child"
    assert uwe.represented_population(p.society)==103
    from app.services.state_transition import migrate_world_state
    assert migrate_world_state(w,s.model_dump(mode="json"))[0]==s


def test_cash_pledge_is_funded_and_returned_after_full_payment():
    w,s=case(base(demand=0,credit=credit(cash_pledge=4)))
    total=pool(w,s).cash+cash(s,"guild")
    s=advance(w,s)
    p=pool(w,s)
    assert (p.cash,p.credit.escrow,cash(s,"guild"),p.credit.balance)==(90,4,26,12)
    assert p.last.credit.pledged==4
    s=advance(w,s)
    assert pool(w,s).credit.escrow==4
    s=advance(w,s)
    p=pool(w,s)
    assert (p.credit.balance,p.credit.escrow,p.last.credit.released)==(0,0,4)
    assert p.cash+cash(s,"guild")==total
    assert cash(s,"guild")==18


def test_default_offset_only_consumes_already_pledged_cash():
    w,s=case(base(demand=0,credit=credit(cash_pledge=4,enforce_after_misses=2)))
    total=pool(w,s).cash+cash(s,"guild")
    s=advance(w,s)
    w.world_bible.mechanics[CONFIG]["organizations"]["guild"]["offices"]["manager"]["actions"]=["internal_reform"]
    s=advance(w,s)
    p=pool(w,s)
    assert p.credit.escrow==4 and p.credit.balance==12 and p.last.credit.setoff==0
    s=advance(w,s)
    p=pool(w,s)
    assert (p.credit.escrow,p.credit.balance,p.last.credit.setoff)==(0,8,4)
    assert cash(s,"guild")==26 and p.cash==94
    assert p.cash+cash(s,"guild")+p.credit.escrow==total
    s=advance(w,s)
    assert pool(w,s).last.credit.setoff==0 and pool(w,s).credit.balance==8


def test_pledge_requires_real_opening_cash_and_authority():
    w,s=case(base(demand=0,credit=credit(cash_pledge=4)))
    s.entity_attributes["faction:guild"]["money"]=3
    out=advance(w,s)
    assert pool(w,out).credit.draw_period is None
    assert pool(w,out).credit.escrow==0 and cash(out,"guild")==3


def test_reviewed_in_kind_obligation_uses_actual_inventory_and_retains_arrears():
    from test_npl3_orders import stock
    w,s=case(base(demand=0,cash_attribute=None,obligation=standing_obligation(
        unit="goods",amount=30,payment_limit=30,cash_reserve=10)))
    initial=stock(s,"guild")
    s=advance(w,s)
    p=pool(w,s)
    assert stock(s,"guild")==initial-30 and p.stock==30
    s=advance(w,s)
    p=pool(w,s)
    assert stock(s,"guild")==10 and p.stock==initial-10
    assert p.obligation.arrears==60-(initial-10)
    assert stock(s,"guild")+p.stock==initial
    assert p.cash==100


def test_in_kind_market_delivery_uses_real_inventory():
    from test_npl3_orders import stock
    w,s=case(base(demand=0,cash_attribute=None,initial_stock=12,obligation=standing_obligation(
        unit="goods",direction="market_to_faction",amount=8,cash_reserve=5)))
    initial=stock(s,"guild")
    s=advance(w,s)
    p=pool(w,s)
    assert p.stock==5 and stock(s,"guild")==initial+7
    assert p.obligation.arrears==1
    s=advance(w,s)
    assert pool(w,s).obligation.arrears==9


def test_organization_research_requires_real_money_materials_and_permission():
    policy=society(household_need_bp=1000,knowledge={
        "key":"craft","material_per_period":4,"materials_required":8,"yield_bonus_bp":5000,
        "faction":"guild","actor":"worker","cash_per_period":6,"cash_reserve":8})
    w,s=case(base(demand=0,background={"production":20},society=policy))
    total=cash(s,"guild")+pool(w,s).cash
    s=advance(w,s)
    p=pool(w,s)
    assert p.society.research_materials==4 and p.last.evolution.research_cash==6
    assert p.cash==106 and cash(s,"guild")==14
    s=advance(w,s)
    p=pool(w,s)
    assert p.society.research_materials==8 and p.cash==112 and cash(s,"guild")==8
    assert p.cash+cash(s,"guild")==total
    s=advance(w,s)
    assert pool(w,s).last.harvest==30 and pool(w,s).last.evolution.research_cash==0
    policy["knowledge"]["cash_reserve"]=19
    w,s=case(base(demand=0,background={"production":20},society=policy))
    p=pool(w,advance(w,s))
    assert p.society.research_materials==0 and p.last.surplus==10
    policy["knowledge"]["cash_reserve"]=0
    w,s=case(base(demand=0,background={"production":20},society=policy))
    w.world_bible.mechanics[CONFIG]["organizations"]["guild"]["offices"]["manager"]["actions"]=["internal_reform"]
    p=pool(w,advance(w,s))
    assert p.society.research_materials==0 and p.cash==100


def test_actual_technology_usage_license_unlocks_existing_production():
    from app.services.state_engine import create_initial_world_state
    from test_urs_rights import ref,pool as rights_pool
    from test_urs_integration import term,consent,H,W
    from test_oae2_opportunity import stocks,SCOPE
    from test_oae_operations import primary
    from app.services.oae2_opportunity import records
    w,old=technology_work_world()
    rule=w.world_bible.mechanics[CONFIG]["organizations"]["guild"]["opportunities"]["local"]
    rule["technology"]["rights_pool"]="license"
    w.world_bible.entities.append(rights_pool("license",ref(ame.KIND,"local"),[(H,1)],
        ["use"],mode="exclusive",transfer_rule="consent",terms={
            "grant":term("grant",H,W,1,npc={"worker":100})}))
    s=create_initial_world_state(w,OPENING)
    s.faction_states=old.faction_states
    s.entity_attributes=old.entity_attributes
    s.npc_relationships=old.npc_relationships
    def step(s):
        before=s
        candidate=primary(w,s,15)
        candidate,event=F3.apply_oae2_opportunity(w,s,candidate,scope=SCOPE)
        out=F3.apply_ame_market_periods(w,before,candidate)
        ame.validate_continuation(w,before,out)
        return out
    for _ in range(3):
        s=step(s)
    assert pool(w,s).society.mastered_turn is not None and not records(s)
    s=consent(w,s,"license","grant",H)
    s=consent(w,s,"license","grant",W)
    for _ in range(3):
        s=step(s)
    assert records(s)[-1].stage=="success" and stocks(s)=={"原料":48,"成果":25}
    from app.services.state_transition import migrate_world_state
    assert migrate_world_state(w,s.model_dump(mode="json"))[0]==s


def test_group_income_is_actual_cash_payment_and_affects_later_class_mobility():
    policy=society(household_need_bp=1000,cohorts=[
        {"id":"owners","initial":80,"income_faction":"guild","income_need_bp":10000,
         "mobility_target":"workers","mobility_bp":10000},
        {"id":"workers","initial":20}])
    w,s=case(base(demand=0,background={"production":100},society=policy,
        cash_flows=[{"faction":"guild","actor":"worker","direction":"market_to_faction","amount":20}]))
    total=pool(w,s).cash+cash(s,"guild")
    s=advance(w,s)
    p=pool(w,s)
    assert p.last.household_shortfall==0
    assert p.society.income=={"owners":20} and cash(s,"guild")==40
    assert p.society.populations=={"owners":80,"workers":20}
    s=advance(w,s)
    p=pool(w,s)
    assert p.society.populations=={"owners":20,"workers":80}
    assert p.last.evolution.moved==60 and p.last.household_shortfall==0
    assert p.cash+cash(s,"guild")==total


def test_income_cannot_be_claimed_without_a_reviewed_real_payment():
    policy=society(cohorts=[{"id":"owners","initial":100,"income_faction":"guild","income_need_bp":10000}])
    with pytest.raises(ValueError):
        case(base(demand=0,background={"production":100},society=policy))
    w,s=case(base(demand=0,initial_cash=0,background={"production":100},society=policy,
        cash_flows=[{"faction":"guild","actor":"worker","direction":"market_to_faction","amount":20}]))
    s=advance(w,s)
    p=pool(w,s)
    assert p.society.income=={"owners":0} and cash(s,"guild")==20
    forged=s.model_copy(deep=True)
    row=next(r for r in forged.entity_states if r.ref.kind==ame.KIND)
    row.components[ame.STATE].data["society"]["income"]["owners"]=100
    with pytest.raises(ValueError):
        ame.validate_snapshot(w,forged)


def test_matured_reciprocal_obligations_are_offset_without_fake_cash():
    w,s=case(base(demand=0,credit=credit(),obligation=standing_obligation(
        direction="market_to_faction",net_credit=True,start_period=2,periods=2,
        amount=7,payment_limit=7,cash_reserve=0)))
    total=pool(w,s).cash+cash(s,"guild")
    s=advance(w,s)
    assert pool(w,s).credit.balance==12 and cash(s,"guild")==30
    s=advance(w,s)
    p=pool(w,s)
    assert p.credit.balance==5 and p.obligation.arrears==0
    assert p.last.credit.mutual_offset==p.last.obligation.mutual_offset==7
    assert p.last.credit.paid==p.last.obligation.paid==0
    assert p.cash==90 and cash(s,"guild")==30
    s=advance(w,s)
    p=pool(w,s)
    assert p.credit.balance==p.obligation.arrears==0
    assert p.last.credit.mutual_offset==p.last.obligation.mutual_offset==5
    assert p.last.obligation.paid==2 and p.credit.repaid==12
    assert p.cash+cash(s,"guild")==total
    assert p.cash==88 and cash(s,"guild")==32


def test_netting_rejects_missing_or_nonreciprocal_contract():
    with pytest.raises(ValueError):
        case(base(demand=0,obligation=standing_obligation(net_credit=True)))
    with pytest.raises(ValueError):
        case(base(demand=0,credit=credit(),obligation=standing_obligation(net_credit=True)))
    with pytest.raises(ValueError):
        case(base(demand=0,credit=credit(),obligation=standing_obligation(
            net_credit=True,unit="goods",direction="market_to_faction")))


def test_regional_census_tracks_actual_npc_presence_without_duplicate_headcount():
    from app.schemas import NPCScheduleEntry
    from app.services.state_engine import create_initial_world_state
    w,_=regional_world()
    add_life(w,"worker",25)
    policy=w.world_bible.entities[0].components[ame.CONFIG].data["society"]
    region=policy["region_id"]
    policy["named_members"]=[{"actor":"worker","cohort":"people","origin":"native"}]
    worker=next(c for c in w.world_bible.characters if c.id=="worker")
    worker.daily_schedule=[
        NPCScheduleEntry(id="before",start_minute=0,end_minute=495,location_id=region,activity="工作"),
        NPCScheduleEntry(id="after",start_minute=495,end_minute=1440,location_id="uwe-remote",activity="出行")]
    s=create_initial_world_state(w,OPENING)
    a=ame.regional_population(w,s)
    assert a["total"]==121 and a["regions"][region]["named"]==1
    s=advance(w,s)
    assert any(r.character_id=="worker" and r.location_id=="uwe-remote" for r in s.npc_presence)
    b=ame.regional_population(w,s)
    assert b["regions"][region]["named"]==0 and b["regions"]["uwe-remote"]["named"]==1
    assert b["total"]==a["total"] and b["outside"]==0


def test_named_death_and_existing_autonomous_urs_inheritance_are_linked():
    from app.services.state_engine import create_initial_world_state
    from test_urs_rights import pool as rights_pool
    from test_urs_integration import term,W,M,G
    from test_oae_operations import primary
    from app.services import urs_rights as urs
    w,_=case(base(demand=0,background={"production":100}))
    add_life(w,"worker",79)
    policy=society(household_need_bp=1000,named_members=[
        {"actor":"worker","cohort":"owners","origin":"native"}])
    w.world_bible.entities[0].components[ame.CONFIG].data["society"]=policy
    w.world_bible.entities.append(rights_pool("estate",G,[(W,1)],["ownership"],
        mode="exclusive",succession_rule="approved",
        terms={"inherit":term("inherit",W,M,1,npc={"mira":100})}))
    s=create_initial_world_state(w,OPENING)
    early=primary(w,s,15)
    denied,event=F3.apply_urs_rights(w,s,early)
    assert event is None and urs.has_right(w,denied,W,G,"ownership")
    s.day_index=366
    s.minute_of_day=479
    s.world_time="第 366 天 07:59"
    before=s
    candidate=primary(w,before,1)
    candidate,event=F3.apply_urs_rights(w,before,candidate)
    assert event is not None and urs.has_right(w,candidate,M,G,"ownership")
    s=F3.apply_ame_market_periods(w,before,candidate)
    assert pool(w,s).society.named_stages["worker"]=="dead"
    assert ame.regional_population(w,s)["total"]==100
    from app.services.state_transition import migrate_world_state
    assert migrate_world_state(w,s.model_dump(mode="json"))[0]==s


def project(key,**updates):
    p=dict(key=key,material_per_period=4,materials_required=8,yield_bonus_bp=0)
    p.update(updates)
    return p


@pytest.mark.parametrize("genre",["古代王朝","现代企业","修仙宗门","科幻"])
def test_parallel_research_shared_real_budget_and_lagged_prerequisites(genre):
    policy=society(household_need_bp=1000,projects=[
        project("a",yield_bonus_bp=5000,faction="guild",actor="worker",cash_per_period=3),
        project("b",materials_required=4),
        project("c",materials_required=4,prerequisites=["a"],yield_bonus_bp=2500)])
    w,s=case(base(demand=0,background={"production":20},society=policy),genre)
    total=pool(w,s).cash+cash(s,"guild")
    s=advance(w,s)
    p=pool(w,s)
    assert p.society.projects["a"].materials==4
    assert p.society.projects["b"].mastered_turn==s.turn_index
    assert p.society.projects["c"].materials==0
    assert p.last.surplus==2 and cash(s,"guild")==17
    s=advance(w,s)
    p=pool(w,s)
    assert p.society.projects["a"].mastered_turn==s.turn_index
    assert p.society.projects["c"].materials==0 and p.last.harvest==20
    s=advance(w,s)
    p=pool(w,s)
    assert p.society.projects["c"].mastered_turn==s.turn_index and p.last.harvest==30
    s=advance(w,s)
    p=pool(w,s)
    assert p.last.harvest==35 and not p.last.evolution.project_spending
    assert p.cash+cash(s,"guild")==total and cash(s,"guild")==14


def test_parallel_research_cannot_spend_same_material_twice():
    policy=society(household_need_bp=1000,projects=[project("a"),project("b")])
    w,s=case(base(demand=0,background={"production":15},society=policy))
    s=advance(w,s)
    p=pool(w,s)
    assert p.society.projects["a"].materials==4 and p.society.projects["b"].materials==1
    assert p.last.surplus==0 and sum(x.materials for x in p.last.evolution.project_spending.values())==5
    forged=s.model_copy(deep=True)
    row=next(r for r in forged.entity_states if r.ref.kind==ame.KIND)
    row.components[ame.STATE].data["last"]["evolution"]["project_spending"]["b"]["materials"]=4
    with pytest.raises(ValueError):
        ame.validate_snapshot(w,forged)


def test_research_prerequisite_cycles_rejected():
    policy=society(projects=[project("a",prerequisites=["b"]),project("b",prerequisites=["a"])])
    with pytest.raises(ValueError):
        case(base(demand=0,background={"production":20},society=policy))


def test_additional_knowledge_unlocks_existing_real_production():
    from app.services.state_engine import create_initial_world_state
    from test_oae2_opportunity import stocks,SCOPE
    from test_oae_operations import primary
    from app.services.oae2_opportunity import records
    w,old=technology_work_world()
    cfg=next(e for e in w.world_bible.entities if e.ref.kind==ame.KIND).components[ame.CONFIG].data
    cfg["society"]["projects"]=[project("other",materials_required=4)]
    rule=w.world_bible.mechanics[CONFIG]["organizations"]["guild"]["opportunities"]["local"]
    rule["technology"]["key"]="other"
    s=create_initial_world_state(w,OPENING)
    s.faction_states=old.faction_states
    s.entity_attributes=old.entity_attributes
    s.npc_relationships=old.npc_relationships
    for i in range(4):
        before=s
        candidate=primary(w,s,15)
        candidate,event=F3.apply_oae2_opportunity(w,s,candidate,scope=SCOPE)
        s=F3.apply_ame_market_periods(w,before,candidate)
        if i==0:
            assert not records(s) and pool(w,s).society.projects["other"].mastered_turn==s.turn_index
    assert records(s)[-1].stage=="success" and stocks(s)=={"原料":48,"成果":25}


@pytest.mark.parametrize("genre",["古代王朝","现代企业","修仙宗门"])
def test_actual_entitlement_transfer_changes_real_fiscal_collection(genre):
    from app.services.state_engine import create_initial_world_state
    from test_urs_integration import consent,G,B
    from test_npl3_orders import stock
    w,_=ration_world()
    w.world_bible.genre=genre
    cfg=w.world_bible.entities[0].components[ame.CONFIG].data
    cfg["society"]["household_need_bp"]=1000
    cfg["background"]={"production":200,"tax":{"faction":"buyer","actor":"mira",
        "rate_bp":2000,"relief_cohorts":["owners"],"relief_bp":10000}}
    s=create_initial_world_state(w,OPENING)
    initial=stock(s,"buyer")
    s=advance(w,s)
    p=pool(w,s)
    assert p.last.tax_due==4 and p.last.tax_paid==4 and stock(s,"buyer")==initial+4
    s=consent(w,s,"land","reform",G,"worker")
    s=consent(w,s,"land","reform",B,"mira")
    s=advance(w,s)
    p=pool(w,s)
    assert p.last.tax_due==20 and p.last.tax_paid==20 and stock(s,"buyer")==initial+24


def test_fiscal_relief_requires_actual_rights_binding():
    with pytest.raises(ValueError):
        case(base(demand=0,background={"production":100,"tax":{
            "faction":"buyer","actor":"mira","rate_bp":2000,"relief_cohorts":["owners"],"relief_bp":10000}},
            society=society()))


@pytest.mark.parametrize("rate,closing",[("births_bp",11),("deaths_bp",9)])
def test_small_cohort_fractional_rates_accumulate_without_per_person_simulation(rate,closing):
    policy=society(household_need_bp=1000,demographic_carry=True,cohorts=[
        {"id":"people","initial":10,rate:100}])
    w,s=case(base(demand=0,background={"production":20},society=policy))
    for i in range(10):
        s=advance(w,s)
        p=pool(w,s)
        if i<9:
            assert p.society.populations["people"]==10
    assert p.society.populations["people"]==closing
    assert p.society.birth_remainders=={"people":0}
    assert p.society.death_remainders=={"people":0}


@pytest.mark.parametrize("genre",["古代王朝","现代企业","修仙宗门"])
def test_multi_knowledge_diffusion_requires_prior_mastery_and_local_inputs(genre):
    from app.schemas import WorldLocation
    from app.services.state_engine import create_initial_world_state
    from test_ame_market import definition
    source=society(household_need_bp=1000,projects=[
        project("a",materials_required=4),project("b",materials_required=8)])
    w,_=case(base(demand=0,background={"production":30},society=source),genre)
    w.world_bible.locations.append(WorldLocation(id="remote-region",name="远方",description="Synthetic connected region"))
    next(l for l in w.world_bible.locations if l.id==source["region_id"]).connections=["remote-region"]
    remote=society(region_id="remote-region",household_need_bp=1000,projects=[
        project("a",materials_required=4,source_market="local",yield_bonus_bp=5000),
        project("b",materials_required=4,source_market="local",prerequisites=["a"])])
    w.world_bible.entities.append(definition(base(demand=0,background={"production":30},society=remote),"remote"))
    s=create_initial_world_state(w,OPENING)
    e,m,_,fp=ame.configurations(w)["remote"]
    s=advance(w,s)
    p=ame._pool(s,e,m,fp)
    assert p.last.evolution.project_sources=={"a":False,"b":False}
    assert all(x.materials==0 for x in p.society.projects.values())
    s=advance(w,s)
    p=ame._pool(s,e,m,fp)
    assert p.last.evolution.project_sources=={"a":True,"b":False}
    assert p.society.projects["a"].mastered_turn==s.turn_index
    assert p.society.projects["b"].materials==0
    s=advance(w,s)
    p=ame._pool(s,e,m,fp)
    assert p.last.harvest==45 and p.society.projects["b"].mastered_turn==s.turn_index
    assert p.last.evolution.project_spending["b"].materials==4


def test_knowledge_fact_is_authorized_npl_expression_for_existing_solver_slots():
    from app.services import npl3_mechanism as npl
    policy=society(household_need_bp=1000,projects=[project("a",materials_required=4,
        faction="guild",actor="worker",cash_per_period=1)])
    w,s=case(base(demand=0,background={"production":20},society=policy))
    expr=npl.Expression(op="market_metric",scope="local",key="knowledge:a")
    assert npl.evaluate(expr,w,s,"worker")==0
    s=advance(w,s)
    assert npl.evaluate(expr,w,s,"worker")==1
    assert ame.metric(w,s,"worker","local","knowledge:a",before=True)==0
    with pytest.raises(ValueError):
        npl.evaluate(expr,w,s,"mira")


def secured_world(genre="现代企业"):
    from app.services.state_engine import create_initial_world_state
    from test_urs_rights import ref,pool as rights_pool
    from test_urs_integration import term,G,B
    w,_=case(base(demand=0),genre)
    w.world_bible.entities[0].components[ame.CONFIG].data["credit"]=credit(
        property_pledge={"pool":"asset","enforcement_term":"realize","value":5})
    w.world_bible.entities.append(rights_pool("asset",ref("location",w.world_bible.locations[0].id),
        [(G,90),(B,10)],["ownership"],transfer_rule="consent",
        representatives={"guild":"manager","buyer":"manager"},terms={
            "realize":term("grant",G,B,40,npc={"worker":100,"mira":100}),
            "other":term("grant",G,B,60,npc={"worker":100,"mira":100})}))
    return w,create_initial_world_state(w,OPENING)


@pytest.mark.parametrize("genre",["古代王朝","现代企业","修仙宗门"])
def test_actual_property_rights_reserved_then_disposed_after_default(genre):
    from app.services import urs_transactions as tx,urs_rights as urs
    from test_urs_integration import consent,G,B
    from test_oae_operations import primary
    w,s=secured_world(genre)
    with pytest.raises(ValueError):
        tx.settle(w,primary(w,s,0),"worker",("asset","realize",G),autonomous=True)
    s=advance(w,s)
    assert pool(w,s).credit.balance==12
    with pytest.raises(ValueError):
        tx.settle(w,primary(w,s,0),"worker",("asset","other",G),autonomous=True)
    # Actual reserve/authorization shortage prevents ordinary cash repayment.
    s.entity_attributes["faction:guild"]["money"]=0
    s=advance(w,s)
    assert pool(w,s).credit.missed_periods==1
    s=consent(w,s,"asset","realize",G,"worker")
    s=consent(w,s,"asset","realize",B,"mira")
    assert sum(h.units for h in urs.current_entries(w,s)["asset"][1].holders if h.holder==G)==50
    s=advance(w,s)
    p=pool(w,s)
    assert p.last.credit.property_offset==5 and p.credit.property_realized and p.credit.balance==7
    assert p.cash==90 and cash(s,"guild")==0
    s=advance(w,s)
    assert pool(w,s).last.credit.property_offset==0 and pool(w,s).credit.balance==7


def test_property_reservation_released_on_full_cash_repayment():
    from test_urs_integration import consent,G,B
    from app.services import urs_rights as urs
    w,s=secured_world()
    for _ in range(3):
        s=advance(w,s)
    assert pool(w,s).credit.balance==0
    s=consent(w,s,"asset","other",G,"worker")
    s=consent(w,s,"asset","other",B,"mira")
    assert sum(h.units for h in urs.current_entries(w,s)["asset"][1].holders if h.holder==G)==30


def test_multiple_obligations_use_shared_accounts_and_independent_arrears():
    from test_npl3_orders import stock
    w,s=case(base(demand=0,obligations={
        "a":standing_obligation(amount=7,periods=2,payment_limit=7,cash_reserve=0),
        "b":standing_obligation(amount=15,periods=2,payment_limit=15,cash_reserve=0),
        "c":standing_obligation(unit="goods",amount=8,periods=2,payment_limit=8,cash_reserve=0)}))
    cash_total=pool(w,s).cash+cash(s,"guild")
    goods_total=pool(w,s).stock+stock(s,"guild")
    s=advance(w,s)
    p=pool(w,s)
    assert p.obligations["a"].paid==7 and p.obligations["b"].arrears==2
    assert p.obligations["b"].paid==13 and p.obligations["c"].paid==8
    assert p.cash+cash(s,"guild")==cash_total and p.stock+stock(s,"guild")==goods_total
    s=advance(w,s)
    p=pool(w,s)
    assert p.obligations["a"].arrears==7 and p.obligations["b"].arrears==17
    assert p.obligations["c"].paid==16


def test_real_entitlement_distribution_changes_after_accepted_rights_transfer():
    from app.services.state_engine import create_initial_world_state
    from test_urs_integration import consent,G,B
    w,_=ration_world()
    cfg=w.world_bible.entities[0].components[ame.CONFIG].data
    cfg["cash_flows"]=[
        {"faction":"guild","actor":"worker","direction":"market_to_faction","amount":20,
         "entitlement_pool":"land","entitlement_right":"ownership"},
        {"faction":"buyer","actor":"mira","direction":"market_to_faction","amount":20,
         "entitlement_pool":"land","entitlement_right":"ownership"}]
    s=create_initial_world_state(w,OPENING)
    g,b=cash(s,"guild"),cash(s,"buyer")
    s=advance(w,s)
    p=pool(w,s)
    assert (cash(s,"guild")-g,cash(s,"buyer")-b)==(18,2)
    assert p.cash==80 and p.last.entitlements["guild"].units==90
    s=consent(w,s,"land","reform",G,"worker")
    s=consent(w,s,"land","reform",B,"mira")
    s=advance(w,s)
    p=pool(w,s)
    assert (cash(s,"guild")-g,cash(s,"buyer")-b)==(28,12)
    assert p.cash==60 and p.last.entitlements["guild"].units==50


@pytest.mark.parametrize("kind",["progress","production"])
def test_mastered_knowledge_changes_actual_existing_ure_work_solver(kind):
    from app.domain.entities import EntityDefinition,EntityRef,EntityProvenance,ComponentInstance
    from app.services import npl3_mechanism as npl
    from app.services.npl3_modifiers import project_package
    from app.services.world_profile import resolve_world_profile
    from app.services.rule_engine import MechanicsState,ActionRequest,execute_action
    from app.services.state_engine import create_initial_world_state
    from test_objective_work import mechanics
    policy=society(household_need_bp=1000,projects=[project("a",materials_required=4,
        faction="guild",actor="worker",cash_per_period=1)])
    w,_=case(base(demand=0,background={"production":20},society=policy))
    authored=mechanics(kind)
    authored["attributes"]["energy"].update(default=100,maximum=100)
    authored["attributes"]["progress"].update(default=0,maximum=1000)
    w.world_bible.mechanics["attributes"].update(authored["attributes"])
    w.world_bible.mechanics["actions"].update(authored["actions"])
    w.world_bible.entities.append(EntityDefinition(ref=EntityRef(kind=npl.KIND,id="knowledge-work"),
        name="审核技术效果",provenance=EntityProvenance(note="Synthetic technology consumer"),
        components={npl.CONFIG:ComponentInstance(type_id=npl.CONFIG,data={
            "owner_id":"worker","authority":"modifier","trigger":{"kind":"manual"},
            "modifiers":[{"rule_id":"practice","slot":"objective_work."+("base_rate" if kind=="progress" else "yield_per_batch"),
                "mode":"multiply_bp","amount":{"op":"add","args":[{"op":"const","value":10000},
                    {"op":"mul","args":[{"op":"const","value":10000},{"op":"market_metric","scope":"local","key":"knowledge:a"}]}]}}]})}))
    s=create_initial_world_state(w,OPENING)
    package=resolve_world_profile(w.world_bible).rule_package
    def run(snapshot):
        effective=project_package(w,snapshot,package,"worker","practice")
        initial=MechanicsState.model_validate({"entities":{"worker":{"attributes":{"energy":100,"progress":0}}}})
        result=execute_action(effective,initial,ActionRequest(rule_id="practice",actor_id="worker"),seed=0)
        assert result.status=="success"
        return result.state.entities["worker"].attributes
    before=run(s)
    s=advance(w,s)
    after=run(s)
    assert after["progress"]==2*before["progress"]
    assert after["energy"]==before["energy"]


def test_independent_knowledge_usage_right_is_real_and_not_shared_between_projects():
    from app.services.state_engine import create_initial_world_state
    from test_urs_rights import ref,pool as rights_pool
    from test_urs_integration import term,consent,H,W
    policy=society(household_need_bp=1000,projects=[
        project("a",materials_required=4,faction="guild",actor="worker",cash_per_period=1,use_rights_pool="license-a"),
        project("b",materials_required=4,faction="guild",actor="worker",cash_per_period=1,use_rights_pool="license-b")])
    w,_=case(base(demand=0,background={"production":20}))
    w.world_bible.entities[0].components[ame.CONFIG].data["society"]=policy
    w.world_bible.entities.append(rights_pool("license-a",ref("location",policy["region_id"]),[(H,1)],["use"],
        mode="exclusive",transfer_rule="consent",terms={"grant":term("grant",H,W,1,npc={"worker":100})}))
    w.world_bible.entities.append(rights_pool("license-b",ref(ame.KIND,"local"),[(H,1)],["use"],mode="exclusive"))
    s=create_initial_world_state(w,OPENING)
    s=advance(w,s)
    assert pool(w,s).society.projects["a"].mastered_turn and pool(w,s).society.projects["b"].mastered_turn
    assert ame.metric(w,s,"worker","local","knowledge:a")==0
    assert ame.metric(w,s,"worker","local","knowledge:b")==0
    s=consent(w,s,"license-a","grant",H)
    s=consent(w,s,"license-a","grant",W)
    assert ame.metric(w,s,"worker","local","knowledge:a")==1
    assert ame.metric(w,s,"worker","local","knowledge:b")==0


def mandate(**kw):
    m=dict(cohort="owners",faction="guild",observers={"worker":0},
           response="internal_reform",threshold_bp=3000,influence=100,memory_minutes=60)
    m.update(kw)
    return m


@pytest.mark.parametrize("genre",["古代朝堂","现代企业","修仙宗门"])
def test_collective_pressure_is_actual_smoothed_and_subjective_evidence_is_bounded(genre):
    from test_oae_operations import primary
    # Isolate sustained pressure from the separate mobility consumer.
    policy=society(cohorts=[{"id":"owners","initial":80},{"id":"workers","initial":20}],
        social_mandates=[mandate(observers={"worker":-1000,"hero":1000})])
    w,s=case(base(demand=0,background={"production":0},society=policy),genre)
    assert ame.social_observations(w,s,"worker","guild")==[]
    s=advance(w,s)
    p=pool(w,s)
    assert p.society.social_pressure=={"owners":5000}
    worker,=ame.social_observations(w,s,"worker","guild")
    hero,=ame.social_observations(w,s,"hero","guild")
    assert worker["perceived_bp"]==4000 and hero["perceived_bp"]==6000
    assert worker["confidence_bp"]==10000 and worker["event_id"]==hero["event_id"]
    assert ame.social_observations(w,s,"mira","guild")==[]
    later=primary(w,s,15)
    aged,=ame.social_observations(w,later,"worker","guild")
    assert aged["confidence_bp"]==7500 and aged["perceived_bp"]==3000
    expired=primary(w,s,60)
    assert ame.social_observations(w,expired,"worker","guild")==[]
    s=advance(w,s)
    assert pool(w,s).society.social_pressure=={"owners":7500}
    forged=s.model_copy(deep=True)
    row=next(r for r in forged.entity_states if r.ref.kind==ame.KIND)
    row.components[ame.STATE].data["society"]["social_pressure"]["owners"]=0
    with pytest.raises(ValueError):
        ame.validate_snapshot(w,forged)


def test_social_mandate_requires_real_active_goal_and_known_event():
    from app.schemas import NPCGoalDefinition
    from app.services.state_engine import create_initial_world_state
    w,_=case(base(demand=0,background={"production":0}))
    worker=next(c for c in w.world_bible.characters if c.id=="worker")
    worker.goals=[NPCGoalDefinition(id="secure",title="保障资源",description="维持群体资源")]
    w.world_bible.entities[0].components[ame.CONFIG].data["society"]=society(
        social_mandates=[mandate(goal_id="secure")])
    s=create_initial_world_state(w,OPENING)
    s=advance(w,s)
    assert ame.social_benefit(w,s,"worker","guild","internal_reform")==50
    goal=next(g for g in s.npc_goals if g.character_id=="worker" and g.goal_id=="secure")
    goal.status="suspended"
    assert ame.social_benefit(w,s,"worker","guild","internal_reform")==0
    goal.status="active"
    event=next(e for e in s.events if e.actor_ref and e.actor_ref.kind==ame.KIND)
    event.known_by_character_ids=[]
    assert ame.social_observations(w,s,"worker","guild")==[]


def test_pressure_can_change_actual_reform_candidate_without_granting_authority():
    from app.services.oae_local_decision import select_local_organization_actions
    policy=society(social_mandates=[mandate()])
    w,s=case(base(demand=0,background={"production":0},society=policy))
    org=w.world_bible.mechanics[CONFIG]["organizations"]["guild"]
    org["decision"]={"cohesion_target":50,"personal_weight":0,"action_cost":10}
    row=next(r for r in s.faction_states if r.faction_id=="guild")
    row.cohesion=50
    s=advance(w,s)
    event=next(e for e in s.events if e.actor_ref and e.actor_ref.kind==ame.KIND)
    proposals=select_local_organization_actions(w,s,trigger_event_ids={event.id})
    assert any(p.faction_id=="guild" and p.action_type=="internal_reform"
               and p.source_event_id==event.id for p in proposals)
    org["offices"]["manager"]["actions"]=["trade"]
    assert not any(p.faction_id=="guild" for p in select_local_organization_actions(w,s,trigger_event_ids={event.id}))


def test_collective_pressure_creates_real_voluntary_organization_via_existing_lifecycle():
    from test_oae2_lifecycle import case as life_case,primary,records,total
    from test_ame_market import definition
    from app.services.state_engine import create_initial_world_state
    from app.services import oae2_lifecycle as life
    w,old=life_case()
    policy=society(household_need_bp=10000,social_mandates=[
        mandate(response="formation",observers={"mira":0})])
    w.world_bible.entities.append(definition(base(resource="资金",demand=0,background={"production":0},society=policy)))
    s=create_initial_world_state(w,OPENING)
    s.npc_relationships=old.npc_relationships
    assert life.autonomous_candidate(w,s,primary(w,s,15)) is None
    s=advance(w,s)
    before=total(s)
    candidate=primary(w,s,15)
    out,event=F3.apply_oae2_lifecycle(w,s,candidate)
    assert event is not None
    r=records(out)[-1]
    assert r.operation=="create" and r.autonomous and r.actor=="mira"
    assert "hero" not in r.members and total(out)==before
    from app.services.state_transition import migrate_world_state
    assert migrate_world_state(w,out.model_dump(mode="json"))[0]==out


def test_known_pressure_changes_actual_governance_motion_and_ballot():
    from app.services.state_engine import create_initial_world_state
    from app.services import oae2_governance as gov
    from test_oae_operations import primary
    from app.schemas import NPCScheduleEntry
    policy=society(social_mandates=[mandate(response="pause",memory_minutes=1440)])
    w,_=case(base(demand=0,background={"production":0},society=policy))
    org=w.world_bible.mechanics[CONFIG]["organizations"]["guild"]
    org["decision"]={"personal_weight":0,"organization_weight":2,"action_cost":10}
    org["offices"]["manager"]["actions"].append("other")
    org["operating_shift"]={"location_id":"port","start_minute":700,"minutes":15,
        "inputs":{"goods":2},"outputs":{"output":3},"benefit":20}
    org["governance"]={"mode":"vote","autonomous":True,"operating_decisions":True,
        "interval_minutes":15,"weights":{"worker":10},"voting_minutes":60}
    next(f for f in w.world_bible.factions if f.id=="guild").resources.append("output")
    for c in w.world_bible.characters:
        c.daily_schedule=[NPCScheduleEntry(id="duty",start_minute=0,end_minute=1440,
            location_id="port",activity="活动")]
    s=create_initial_world_state(w,OPENING)
    assert gov._operating_benefit(w,s,"guild","worker",20)==20
    s=advance(w,s)
    candidate=primary(w,s,15)
    out,event=F3.apply_oae2_governance(w,s,candidate,scope=("ephemeral","ephemeral"))
    assert event is not None
    motion=gov.records(out)[-1]
    assert motion.motion.operation=="pause" and motion.actor=="worker"
    candidate=primary(w,out,15)
    end,event=F3.apply_oae2_governance(w,out,candidate,scope=("ephemeral","ephemeral"))
    assert event and gov.records(end)[-1].vote=="yes"
    from app.services.state_transition import migrate_world_state
    assert migrate_world_state(w,end.model_dump(mode="json"))[0]==end


@pytest.mark.parametrize("genre",["现代企业","古代王朝","修仙宗门"])
def test_actual_social_feedback_funds_relief_and_goal_directed_innovation(genre):
    from app.schemas import NPCGoalDefinition
    from app.services.state_engine import create_initial_world_state
    w,_=case(base(demand=0,initial_cash=500,background={"production":30}),genre)
    worker=next(c for c in w.world_bible.characters if c.id=="worker")
    worker.goals=[NPCGoalDefinition(id="secure",title="保障资源",description="维持生产与分配")]
    cfg=w.world_bible.entities[0].components[ame.CONFIG].data
    cfg["society"]=society(household_need_bp=1000,cohorts=[
        {"id":"owners","initial":100,"income_faction":"guild","income_need_bp":10000}],
        social_mandates=[mandate(response="relief"),mandate(response="research",goal_id="secure")],
        projects=[project("a",materials_required=8,faction="guild",actor="worker",cash_per_period=1,
            strategic_goal="secure",social_cohort="owners")])
    cfg["cash_flows"]=[{"faction":"guild","actor":"worker","direction":"market_to_faction","amount":100,
                        "relief_cohort":"owners"}]
    s=create_initial_world_state(w,OPENING)
    total=pool(w,s).cash+cash(s,"guild")
    s=advance(w,s)
    p=pool(w,s)
    assert p.society.income=={"owners":0} and p.society.social_pressure=={"owners":0}
    assert not p.last.evolution.project_spending
    s=advance(w,s)
    p=pool(w,s)
    assert p.society.social_pressure=={"owners":5000} and p.last.cash_paid==0
    s=advance(w,s)
    p=pool(w,s)
    assert p.society.social_pressure=={"owners":7500} and p.society.income=={"owners":100}
    assert p.society.projects["a"].materials==4 and p.last.evolution.project_spending["a"].cash==1
    assert p.cash+cash(s,"guild")==total
    s=advance(w,s)
    p=pool(w,s)
    assert p.society.social_pressure=={"owners":3750} and p.society.projects["a"].mastered_turn==s.turn_index
    s=advance(w,s)
    assert pool(w,s).society.social_pressure=={"owners":1875}
    s=advance(w,s)
    assert pool(w,s).last.cash_paid==0 and pool(w,s).cash+cash(s,"guild")==total


@pytest.mark.parametrize("genre",["古代朝堂","现代企业","修仙宗门"])
def test_subjective_information_propagates_one_hop_per_period_without_revealing_current_truth(genre):
    from app.schemas import NPCScheduleEntry,NPCRelationshipRecord
    from app.services.state_engine import create_initial_world_state
    from test_oae_operations import primary
    w,_=case(base(demand=0,background={"production":0}),genre)
    mira=next(c for c in w.world_bible.characters if c.id=="mira")
    mira.faction_ids.append("guild")
    for c in w.world_bible.characters:
        c.daily_schedule=[NPCScheduleEntry(id="duty",start_minute=0,end_minute=1440,
            location_id="port",activity="活动")]
    cfg=w.world_bible.entities[0].components[ame.CONFIG].data
    cfg["society"]=society(cohorts=[{"id":"owners","initial":100}],
        social_mandates=[mandate(observers={"worker":-1000,"mira":0,"hero":0},
            memory_minutes=120,routes=[
            {"source":"worker","recipient":"mira","distortion_bp":500},
            {"source":"mira","recipient":"hero"}])])
    s=create_initial_world_state(w,OPENING)
    s.npc_relationships=[NPCRelationshipRecord(source_character_id="mira",target_character_id="worker",trust=60),
        NPCRelationshipRecord(source_character_id="hero",target_character_id="mira",trust=60)]
    s=advance(w,s)
    assert pool(w,s).last.social_reports==[]
    assert not ame.social_observations(w,s,"mira","guild")
    assert not ame.social_observations(w,s,"hero","guild")
    event=next(e for e in s.events if e.actor_ref and e.actor_ref.kind==ame.KIND)
    assert event.known_by_character_ids==["worker"]
    before=s
    s=advance(w,s)
    p=pool(w,s)
    report,=p.last.social_reports
    assert report.recipient=="mira" and report.pressure_bp==4500
    assert report.source_event==event.id and p.society.social_pressure=={"owners":7500}
    observation,=ame.social_observations(w,s,"mira","guild")
    assert observation["confidence_bp"]==8750 and observation["perceived_bp"]==3937
    assert not ame.social_observations(w,s,"hero","guild")
    s=advance(w,s)
    p=pool(w,s)
    assert {r.recipient:r.pressure_bp for r in p.last.social_reports}=={"mira":7000,"hero":4500}
    observation,=ame.social_observations(w,s,"hero","guild")
    assert observation["confidence_bp"]==7500 and observation["perceived_bp"]==3375
    forged=s.model_copy(deep=True)
    row=next(r for r in forged.entity_states if r.ref.kind==ame.KIND)
    row.components[ame.STATE].data["last"]["social_reports"][0]["pressure_bp"]=9999
    with pytest.raises(ValueError):
        ame.validate_snapshot(w,forged)
    # Actual distrust or lost contact prevents another transmission.
    relation=next(r for r in s.npc_relationships if r.source_character_id=="mira" and r.target_character_id=="worker")
    relation.trust=-60
    from app.services.oae2_membership import _trust
    assert _trust(s,"mira","worker")<30
    s=advance(w,s)
    assert not ame.social_observations(w,s,"mira","guild")
    assert not any(r.recipient=="mira" for r in pool(w,s).last.social_reports)


def test_social_route_cycle_and_unknown_observer_rejected():
    with pytest.raises(ValueError):
        case(base(demand=0,background={"production":0},society=society(social_mandates=[
            mandate(observers={"worker":0,"hero":0},routes=[
                {"source":"worker","recipient":"hero"},{"source":"hero","recipient":"worker"}])])))
    with pytest.raises(ValueError):
        case(base(demand=0,background={"production":0},society=society(social_mandates=[
            mandate(routes=[{"source":"worker","recipient":"hero"}])])))


@pytest.mark.parametrize("genre",["现代企业","古代朝堂","修仙宗门"])
def test_actual_resource_viability_drives_reorganization_without_artificial_cohesion(genre):
    from test_oae2_lifecycle import case as life_case,player,autonomous,row,total,cash as life_cash
    from app.services import oae2_lifecycle as life
    w,s=life_case(genre)
    w.world_bible.mechanics[life.CONFIG]["roots"]["guild"]["viability"]={
        "account":"money","minimum_cash":6}
    before=total(s)
    s=player(w,s,"组织演化 分裂 guild organization 新组织 mira")
    fid=life.records(s)[-1].target
    assert life_cash(s,fid)==5 and row(s,fid).cohesion==50
    assert life._distressed(s,fid,life.configured(w)["guild"])
    assert not life._distressed(s,"guild",life.configured(w)["guild"])
    out,event=autonomous(w,s)
    assert event and life.records(out)[-1].operation=="dissolve"
    assert life.retired(out,fid) and total(out)==before
    from app.services.state_transition import migrate_world_state
    assert migrate_world_state(w,out.model_dump(mode="json"))[0]==out


@pytest.mark.parametrize("genre",["古代朝堂","现代企业","修仙宗门"])
def test_known_collective_demand_can_change_actual_institutional_rights_by_independent_consent(genre):
    from app.services.state_engine import create_initial_world_state
    from app.services import urs_transactions as tx,urs_rights as urs
    from test_urs_rights import pool as rights_pool
    from test_urs_integration import term,consent,H,W,G
    from test_oae_operations import primary
    w,_=case(base(demand=0,background={"production":0}),genre)
    w.world_bible.entities[0].components[ame.CONFIG].data["society"]=society(
        social_mandates=[mandate(response="institution",rights_pool="charter",rights_term="reform")])
    w.world_bible.entities.append(rights_pool("charter",G,[(W,100)],["vote","ownership"],transfer_rule="consent",
        terms={"reform":term("grant",W,H,40,npc={"worker":-20})}))
    s=create_initial_world_state(w,OPENING)
    with pytest.raises(ValueError):
        tx.settle(w,primary(w,s,0),"worker",("charter","reform",W),autonomous=True)
    s=advance(w,s)
    assert ame.institution_interest(w,s,"worker","charter","reform")==50
    s=consent(w,s,"charter","reform",W)
    assert urs.direct_fraction(w,s,W,G,"vote")==1
    s=consent(w,s,"charter","reform",H)
    assert urs.direct_fraction(w,s,H,G,"vote").numerator==2
    assert urs.direct_fraction(w,s,H,G,"vote").denominator==5
    assert urs.direct_fraction(w,s,W,G,"vote").numerator==3


def strategy_world(genre="现代企业"):
    from app.schemas import NPCGoalDefinition
    from app.services.state_engine import create_initial_world_state
    from test_oae2_opportunity import case as work_case
    w,old=work_case(genre,second=False)
    worker=next(c for c in w.world_bible.characters if c.id=="worker")
    worker.goals=[NPCGoalDefinition(id="develop",title="发展生产",description="完成实际生产链")]
    org=w.world_bible.mechanics[CONFIG]["organizations"]["guild"]
    org["opportunities"]["local"].update(strategic_goal="develop",prepares=["finish"],
        minutes=15,cooldown=15,demand={"成果":25})
    org["opportunities"]["finish"]={**org["opportunities"]["local"],
        "title":"完成生产链","inputs":{"成果":5},"outputs":{"最终产品":4},
        "values":{"成果":1,"最终产品":10},"demand":{"最终产品":8},
        "prepares":[]}
    w.world_bible.factions[0].resources.append("最终产品")
    s=create_initial_world_state(w,OPENING)
    s.npc_relationships=old.npc_relationships
    s.entity_attributes["character:worker"]["money"]=80
    s.faction_states[0].resource_levels={"原料":50,"成果":0,"最终产品":0}
    # Verify the initial authored strategy against the actual detached candidate;
    # F3 intentionally suppresses malformed proposal exceptions.
    from app.services import oae2_opportunity as op
    from app.services.oae_organization import policies,organization_roster
    from app.services.oae2_lifecycle import _location
    from app.services.oae2_authority import operation_allowed
    from test_oae_operations import primary
    candidate=primary(w,s,15)
    p=policies(w)["guild"]
    rule=p.opportunities["local"]
    assert op._strategy_goal(candidate,"worker",rule),candidate.npc_goals
    assert op._strategy_need(candidate,"guild",rule,p.opportunities)
    assert _location(w,candidate,"worker")==rule.location_id
    assert operation_allowed(w,candidate,"guild","worker",rule.action,debits=rule.inputs),organization_roster(w,candidate,"guild")
    assert op._ability(candidate,"worker",rule)==80
    assert op._demand(rule,op._stocks(candidate,"guild",rule))
    from app.services.ure_production_batches import probe_production
    assert probe_production(op._request(rule,op._stocks(candidate,"guild",rule),"worker","guild",80)[0]).batches==1
    detached,event=op.candidate_state(w,s,candidate,scope=("ephemeral","ephemeral"))
    assert event is not None,(candidate.npc_plans,candidate.events)
    op.validate_snapshot(w,detached)
    return w,s


@pytest.mark.parametrize("genre",["现代企业","古代朝堂","修仙宗门"])
def test_goal_owned_rolling_opportunity_composition_actual_ure_outputs(genre):
    from test_oae2_opportunity import work,stocks,records
    w,s=strategy_world(genre)
    for expected,stage in [("local","start"),("local","success"),("finish","start"),("finish","success"),
                           ("local","start"),("local","success"),("finish","start"),("finish","success")]:
        s,event=work(w,s)
        assert event and (records(s)[-1].opportunity,records(s)[-1].stage)==(expected,stage)
    assert stocks(s)=={"原料":46,"成果":0,"最终产品":8}
    s,event=work(w,s)
    assert event is None
    assert stocks(s)["最终产品"]==8
    # The ongoing goal can respond to actual subsequent demand, not a fixed script.
    s.faction_states[0].resource_levels["最终产品"]=4
    s,event=work(w,s)
    assert event and records(s)[-1].opportunity=="local"


def test_strategy_cancels_if_goal_suspended_or_downstream_need_disappears():
    from test_oae2_opportunity import work,stocks,records
    w,s=strategy_world()
    s,event=work(w,s)
    assert event
    goal=next(g for g in s.npc_goals if g.character_id=="worker" and g.goal_id=="develop")
    goal.status="suspended"
    s,event=work(w,s)
    assert event and records(s)[-1].stage=="cancel"
    assert stocks(s)=={"原料":50,"成果":0,"最终产品":0}
    s,event=work(w,s)
    assert event is None
    w,s=strategy_world()
    s,event=work(w,s)
    s.faction_states[0].resource_levels["最终产品"]=8
    s,event=work(w,s)
    assert event and records(s)[-1].stage=="cancel"
    assert stocks(s)["原料"]==50


def test_strategy_rejects_unknown_goal_and_unbound_or_cyclic_recipe():
    from app.services.oae_organization import policies
    w,s=strategy_world()
    org=w.world_bible.mechanics[CONFIG]["organizations"]["guild"]["opportunities"]
    org["local"]["strategic_goal"]="unknown"
    with pytest.raises(ValueError):
        policies(w)
    org["local"]["strategic_goal"]="develop"
    org["local"]["prepares"]=["missing"]
    with pytest.raises(ValueError):
        policies(w)
    org["local"]["prepares"]=["finish"]
    org["finish"].update(outputs={"原料":4},values={"成果":1,"原料":10},
        demand={"原料":50},prepares=["local"])
    with pytest.raises(ValueError):
        policies(w)


@pytest.mark.parametrize("genre",["古代王朝","现代企业","修仙宗门"])
def test_bounded_aggregate_catchup_matches_separate_periods(genre):
    from test_oae_operations import primary
    policy=society(household_need_bp=1000,cohorts=[{"id":"population","initial":100,"births_bp":100}],
        demographic_carry=True,knowledge={"material_per_period":4,"materials_required":8,"yield_bonus_bp":5000})
    w,initial=case(base(demand=0,catchup_limit=4,background={"production":20},society=policy),genre)
    ordinary=initial
    for _ in range(4):
        ordinary=advance(w,ordinary)
    batched=advance(w,initial,60)
    p,q=pool(w,batched),pool(w,ordinary)
    assert p.last.period==4 and p.last.catchup_from==1
    assert (p.stock,p.reserve,p.cash,p.society.populations,p.society.research_materials)==(
        q.stock,q.reserve,q.cash,q.society.populations,q.society.research_materials)
    assert p.last.harvest==q.last.harvest
    assert len([e for e in batched.events if e.id.startswith("ame-period-")])==1
    assert F3.apply_ame_market_periods(w,initial,batched)==batched
    forged=batched.model_copy(deep=True)
    row=next(r for r in forged.entity_states if r.ref.kind==ame.KIND)
    row.components[ame.STATE].data["last"]["catchup_from"]=2
    with pytest.raises(ValueError):
        ame.validate_continuation(w,initial,forged)


def test_aggregate_backlog_drains_without_extra_clock_or_historical_events():
    w,s=case(base(demand=0,catchup_limit=3,background={"production":10}))
    s=advance(w,s,150)
    assert (pool(w,s).last.period,pool(w,s).stock)==(3,30)
    assert F3.apply_ame_market_periods(w,s,s)==s
    s=advance(w,s,1)
    assert (pool(w,s).last.period,pool(w,s).stock)==(6,60)
    s=advance(w,s,1)
    assert (pool(w,s).last.period,pool(w,s).stock)==(9,90)
    s=advance(w,s,1)
    assert (pool(w,s).last.period,pool(w,s).stock)==(10,100)
    assert s.minute_of_day==633
    assert len([e for e in s.events if e.id.startswith("ame-period-")])==4
    s=advance(w,s,1)
    assert pool(w,s).last.period==10


def test_catchup_rejects_personal_and_intermarket_dependencies():
    with pytest.raises(ValueError):
        case(base(catchup_limit=3,credit=credit()))
    with pytest.raises(ValueError):
        case(base(catchup_limit=3,traders=[dict(faction="guild",actor="worker",side="sell",quantity=10,limit_price=1)]))
    from test_ame_market import definition
    from app.services.state_engine import create_initial_world_state
    w,s=case(base(catchup_limit=3))
    w.world_bible.entities.append(definition(base(imports=[{"source":"local","quantity":1,"target_stock":5,"max_price":2}]),"remote"))
    with pytest.raises(ValueError):
        create_initial_world_state(w,OPENING)


def test_legacy_market_still_settles_latest_crossing_once():
    w,s=case(base(demand=0,background={"production":10}))
    s=advance(w,s,150)
    assert pool(w,s).last.period==10 and pool(w,s).stock==10
    assert pool(w,s).last.catchup_from is None


@pytest.mark.parametrize("genre",["古代王朝","现代企业","修仙宗门"])
def test_reviewed_adaptive_policy_uses_actual_prior_shortage_and_finite_resources(genre):
    from test_npl3_orders import stock
    w,s=case(base(demand=12,background={"production":10,"tax":{
        "faction":"buyer","actor":"mira","amount":2}},
        adaptive={"metric":"unmet","threshold":1,"production_bp":20000,"fiscal_bp":5000}),genre)
    initial=stock(s,"buyer")
    s=advance(w,s)
    p=pool(w,s)
    assert (p.last.harvest,p.last.tax_paid,p.last.unmet)==(10,2,4)
    assert not p.last.adaptive.active
    s=advance(w,s)
    p=pool(w,s)
    assert p.last.adaptive.active and p.last.adaptive.basis==4
    assert (p.last.harvest,p.last.tax_paid,p.last.unmet)==(20,1,0)
    assert stock(s,"buyer")==initial+3
    assert ame.metric(w,s,"mira","local","policy_active")==1
    assert ame.metric(w,s,"mira","local","policy_active",before=True)==0
    forged=s.model_copy(deep=True)
    row=next(r for r in forged.entity_states if r.ref.kind==ame.KIND)
    row.components[ame.STATE].data["last"]["adaptive"]["basis"]=0
    with pytest.raises(ValueError):
        ame.validate_snapshot(w,forged)
    s=advance(w,s)
    assert not pool(w,s).last.adaptive.active and pool(w,s).last.harvest==10


def test_adaptive_catchup_uses_each_actual_period_not_batch_opening_signal():
    w,s=case(base(demand=12,background={"production":10},catchup_limit=4,
        adaptive={"metric":"unmet","threshold":1,"production_bp":20000}))
    separate=s
    for _ in range(4):
        separate=advance(w,separate)
    batch=advance(w,s,60)
    p,q=pool(w,batch),pool(w,separate)
    assert (p.last.harvest,p.last.unmet,p.stock,p.last.adaptive)==(q.last.harvest,q.last.unmet,q.stock,q.last.adaptive)
    assert p.last.catchup_from==1
    assert p.last.evolution_before=={"policy_active":0}


def test_policy_configuration_requires_reviewed_production_or_tax():
    with pytest.raises(ValueError):
        case(base(adaptive={"metric":"unmet","threshold":1,"production_bp":15000}))
    with pytest.raises(ValueError):
        case(base(background={"production":10},adaptive={"metric":"unmet","threshold":1,"fiscal_bp":5000}))


def test_evolution_metric_is_own_claim_or_actual_known_pressure():
    from app.services import npl3_mechanism as npl
    w,s=case(base(demand=0,credit=credit(),background={"production":0},
        society=society(social_mandates=[mandate()])))
    s=advance(w,s)
    assert ame.metric(w,s,"worker","local","population")==100
    assert ame.metric(w,s,"worker","local","household_shortfall")==50
    assert ame.metric(w,s,"worker","local","pressure:owners")==5000
    assert npl.evaluate(npl.Expression(op="market_metric",scope="local",key="credit_balance"),w,s,"worker")==12
    with pytest.raises(ValueError):
        ame.metric(w,s,"mira","local","credit_balance")
    with pytest.raises(ValueError):
        ame.metric(w,s,"mira","local","pressure:owners")


@pytest.mark.parametrize("trigger",["condition","event"])
def test_actual_evolution_reaches_existing_npl_effect_once_with_exact_source(trigger):
    from app.domain.entities import EntityDefinition,EntityRef,EntityProvenance,ComponentInstance
    from app.services import npl3_mechanism as npl
    from app.services.state_engine import create_initial_world_state
    from app.services.state_transition import migrate_world_state
    from test_oae_operations import primary
    w,_=case(base(demand=0,background={"production":0},
        society=society(cohorts=[{"id":"owners","initial":100}],social_mandates=[mandate()])))
    t={"kind":"condition","condition":{"op":"gte","args":[
        {"op":"market_metric","scope":"local","key":"pressure:owners"},{"op":"const","value":4000}]}} if trigger=="condition" else {
        "kind":"event","event_type":"market_evolution","event_scope":"local"}
    w.world_bible.entities.append(EntityDefinition(ref=EntityRef(kind=npl.KIND,id="response"),
        name="审核群体响应",provenance=EntityProvenance(note="Synthetic causal consumer"),
        components={npl.CONFIG:ComponentInstance(type_id=npl.CONFIG,data={
            "owner_id":"worker","attribute_id":"money","authority":"external_grant",
            "max_delta":10,"amount":{"op":"const","value":2},"trigger":t,"max_executions":1})}))
    s=create_initial_world_state(w,OPENING)
    initial=s.entity_attributes["character:worker"]["money"]
    s=advance(w,s)
    assert s.entity_attributes["character:worker"]["money"]==initial
    candidate=primary(w,s,1)
    out=npl.apply_due(w,s,candidate)
    assert out.entity_attributes["character:worker"]["money"]==initial+2
    assert npl.apply_due(w,s,out)==out
    assert migrate_world_state(w,out.model_dump(mode="json"))[0]==out
    if trigger=="event":
        event=next(e for e in s.events if e.actor_ref and e.actor_ref.kind==ame.KIND)
        assert any(event.id in e.caused_by_event_ids for e in out.events if e.id.startswith("npl3-"))
        hidden=s.model_copy(deep=True)
        next(e for e in hidden.events if e.id==event.id).known_by_character_ids=[]
        # F3 must reject the altered audience, rather than accepting an invalid
        # save merely to test the listener's knowledge gate.
        with pytest.raises(ValueError,match="market period receipt mismatch"):
            primary(w,hidden,1)
        from app.services.npl31_bridge import accepted_source
        e,_,_,fp=npl.configs(w,s)["response"]
        cursor=npl.cursor_for(s,e,fp)
        assert accepted_source(w,s,candidate,"mira","market_evolution",cursor,scope="local") is None


@pytest.mark.parametrize("saved",[False,True])
def test_world_evolution_player_panel_real_http_uses_current_authorized_facts(offline,saved):
    from app.services.state_engine import create_initial_world_state
    from app.services.npl3_configuration import panel
    from app.services import ame_market as ame
    from test_npl3_orders import cash
    w,_=case(base(demand=0,background={"production":0},credit=credit(),
        society=society(cohorts=[{"id":"owners","initial":100}],social_mandates=[
            mandate(observers={"worker":0,"hero":0})])))
    org=w.world_bible.mechanics[CONFIG]["organizations"]["guild"]
    org["assignments"]["hero"]="manager"
    s=create_initial_world_state(w,OPENING)
    s=advance(w,s)
    data=panel(w,s)["world_evolution"]
    row,=data
    assert row["id"]=="local" and row["period"]==1
    assert row["facts"]["population"]==100
    assert row["facts"]["household_shortfall"]==50
    assert row["facts"]["credit_balance"]==12
    assert row["facts"]["pressure:owners"]==5000
    assert "cash" not in row["facts"] and "stock" not in row["facts"]
    assert ame.evolution_panel(w,s,"mira")==[]
    if saved:
        sid=create_session(w,OPENING)["session_id"]
        initial=get_session(sid)["world_state"]
        r=offline.get(f"/api/sessions/{sid}/mechanisms")
        expected=panel(w,initial)["world_evolution"]
        assert r.status_code==200,r.text
        assert r.json()["world_evolution"]==expected
        assert r.json()["revision"]==initial.turn_index
    else:
        r=offline.post("/api/game/mechanisms",json={"world":w.model_dump(mode="json"),"world_state":s.model_dump(mode="json")})
        assert r.status_code==200,r.text
        assert r.json()["world_evolution"]==data
        assert r.json()["revision"]==s.turn_index
    org["offices"]["manager"]["actions"]=["trade"]
    assert ame.evolution_panel(w,s,"hero")==[]
