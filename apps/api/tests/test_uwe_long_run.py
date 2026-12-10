"""UWE04 integration/retention: only real local F3/WSI and disposable SQLite."""
import pytest
from app.services import ame_market as ame
from app.services.state_engine import create_initial_world_state
from app.services.state_transition import migrate_world_state
from app.services.world_integration import settle_economic_tail,validate_economic_tail
from app.schemas import WorldLocation
from app.repositories.sessions import create_session,get_session,append_turn
from test_ame_market import base,case,definition,pool
from test_npl3_orders import cash
from test_oae_operations import OPENING,primary
from test_uwe_evolution import society,credit,project,standing_obligation,regional_world,ration_world
from test_local_npc_behavior import offline


def step(world,before,minutes=15):
    candidate=primary(world,before,minutes)
    out,_=settle_economic_tail(world,before,candidate)
    validate_economic_tail(world,before,out)
    assert migrate_world_state(world,out.model_dump(mode="json"))[0]==out
    return out


def all_pools(world,state):
    return {key:ame._pool(state,e,s,fp) for key,(e,s,_,fp) in ame.configurations(world,state).items()}


@pytest.mark.parametrize("genre,turns",[("古代王朝",72),("现代企业",24),("修仙宗门",24)])
def test_interconnected_evolution_remains_conservative_and_bounded(genre,turns):
    # Three markets, two connected by actual migration and one isolated
    # aggregate market with bounded catch-up. No genre-specific logic.
    w,_=regional_world()
    w.world_bible.genre=genre
    local=w.world_bible.entities[0].components[ame.CONFIG].data
    local.update(credit=credit(),obligation=standing_obligation(amount=2,periods=5,
        payment_limit=2,cash_reserve=0))
    remote=w.world_bible.entities[1].components[ame.CONFIG].data
    remote["background"]["production"]=80
    remote["society"]["projects"]=[project("tools",materials_required=4,yield_bonus_bp=2000)]
    w.world_bible.locations.append(WorldLocation(id="isolated-region",name="独立地区",description="Synthetic aggregate region"))
    w.world_bible.entities.append(definition(base(demand=0,catchup_limit=4,background={"production":20},
        society=society(region_id="isolated-region",cohorts=[{"id":"people","initial":100,
            "births_bp":100,"deaths_bp":50}],household_need_bp=1000,demographic_carry=True,
            natural={"capacity":80,"initial_stock":60,"regeneration":15},
            projects=[project("tech",materials_required=4)])),"isolated"))
    state=create_initial_world_state(w,OPENING)
    initial_cash=sum(p.cash for p in all_pools(w,state).values())+cash(state,"guild")+cash(state,"buyer")
    initial_count=len(state.entity_states)
    first_event=None
    for i in range(turns):
        state=step(w,state)
        rows=all_pools(w,state)
        assert all(p.last.period==i+1 for p in rows.values())
        assert sum(rows[k].society.populations["people"] for k in ("local","remote"))==120
        assert sum(p.cash for p in rows.values())+cash(state,"guild")+cash(state,"buyer")==initial_cash
        assert 0<=rows["isolated"].society.natural_stock<=80
        assert 0<=rows["isolated"].society.populations["people"]<=200
        assert len(state.entity_states)==initial_count
        assert len(state.events)<=200
        if i==0:
            first_event=ame._event_id(w,w.world_bible.entities[0],1)
    rows=all_pools(w,state)
    assert rows["remote"].society.populations["people"]>20
    assert rows["remote"].society.projects["tools"].mastered_turn is not None
    assert rows["isolated"].society.projects["tech"].mastered_turn is not None
    assert rows["local"].credit.draw_period==1
    assert rows["local"].credit.balance+rows["local"].credit.repaid==12
    assert rows["local"].obligation.billed_periods==5
    if turns==72:
        assert first_event not in {e.id for e in state.events}
        assert len(state.events)==200
    assert len(state.model_dump_json().encode())<350000
    # A long interval is accepted by the existing clock, not a fabricated year.
    state=step(w,state,150)
    rows=all_pools(w,state)
    assert rows["local"].last.period==turns+10
    assert rows["isolated"].last.period==turns+4
    assert rows["isolated"].last.catchup_from==turns+1
    for n in (8,10):
        state=step(w,state,1)
        assert all_pools(w,state)["isolated"].last.period==turns+n


def test_saved_world_evolution_checkpoint_backup_and_replay(offline):
    from app.domain.entities import EntityRef,EntityDefinition,EntityProvenance,ComponentInstance
    from app.repositories import npl3_checkpoints as rewind
    from app.database import create_database_backup,restore_database_backup
    from app.services import npl3_configuration
    w,_=case(base(demand=0,background={"production":20},society=society(household_need_bp=1000,
        projects=[project("a",materials_required=8)]),credit=credit()))
    # Give the player existing managerial read authority, not automatic execution.
    from app.services.oae_organization import CONFIG
    w.world_bible.mechanics[CONFIG]["organizations"]["guild"]["assignments"]["hero"]="manager"
    w.world_bible.entities.append(EntityDefinition(ref=EntityRef(kind=rewind.KIND,id="rewind"),name="回溯",
        provenance=EntityProvenance(note="Synthetic reviewed checkpoint"),
        components={rewind.CONFIG:ComponentInstance(type_id=rewind.CONFIG,data={"owner_id":"hero","max_turn_distance":8})}))
    sid=create_session(w,OPENING)["session_id"]
    def commit():
        old=get_session(sid)
        out=step(w,old["world_state"])
        assert append_turn(sid,"等待",OPENING,old["history"]+["等待"],out,old["turn_count"],
            runtime_metadata=old["runtime_metadata"],expected_runtime_metadata=old["runtime_metadata"])==old["turn_count"]+1
        return get_session(sid)["world_state"]
    anchor=commit()
    rewind.execute(sid,"rewind","锚定",request_id="uwe-anchor")
    commit()
    expected=commit()
    assert pool(w,expected).society.projects["a"].mastered_turn is not None
    assert pool(w,expected).credit.balance==0
    backup=create_database_backup()
    assert restore_database_backup(backup)==1
    assert get_session(sid)["world_state"]==expected
    response=offline.get(f"/api/sessions/{sid}/mechanisms")
    assert response.status_code==200,response.text
    assert response.json()["world_evolution"]==npl3_configuration.panel(w,expected)["world_evolution"]
    rewind.execute(sid,"rewind","回溯",request_id="uwe-rewind")
    assert get_session(sid)["world_state"]==anchor
    assert pool(w,anchor).credit.balance==12
    commit()
    replay=commit()
    assert all_pools(w,replay)==all_pools(w,expected)
    assert replay.entity_attributes==expected.entity_attributes
    assert restore_database_backup(create_database_backup())==1


@pytest.mark.parametrize("periods",[30,100,500])
def test_long_horizon_aggregate_math_retains_only_bounded_state(periods):
    # Pure annual-equivalent policy periods, not accepted game-time turns.
    # This supplements, never replaces, the real WSI/F3 long run.
    from app.services import uwe_evolution as u
    policy=u.Society.model_validate({
        "region_id":"region","carrying_capacity":1000,"household_need_bp":1000,
        "demographic_carry":True,
        "cohorts":[{"id":"people","initial":100,"births_bp":200,"deaths_bp":100}],
        "natural":{"capacity":5000,"initial_stock":1000,"regeneration":30},
        "knowledge":{"key":"tools","material_per_period":4,"materials_required":8,"yield_bonus_bp":5000}})
    cursor=u.initial(policy)
    total_births=total_deaths=0
    for period in range(1,periods+1):
        potential=30*u.productivity(policy,cursor)//10000
        harvested,regenerated,extracted=u.extraction(policy,cursor,potential)
        consumed=min(harvested,u.need(policy,cursor))
        research=u.research_budget(policy,cursor,harvested-consumed)
        after,receipt=u.evolve(policy,cursor,consumed=consumed,research_used=research,
            harvest_potential=potential,turn_index=period)
        assert consumed+research<=harvested
        assert after.natural_stock==cursor.natural_stock+regenerated-extracted
        total_births+=receipt.births
        total_deaths+=receipt.deaths
        assert sum(after.populations.values())==100+total_births-total_deaths
        assert 0<=after.natural_stock<=5000
        assert 0<=sum(after.populations.values())<=1000
        cursor=after
    assert cursor.mastered_turn==2
    assert len(cursor.model_dump_json().encode())<2000
