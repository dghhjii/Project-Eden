"""D01 acceptance uses the real F3, native directory, F4 and SQLite paths."""
import pytest
from app import main as api
from app.schemas import (CacheMetrics, CharacterProfile, NPCScheduleEntry, NPCRelationshipRecord,
                         StateDelta, WorldLocation, WorldState)
from app.repositories.sessions import create_session, append_turn, get_session
from app.services.state_engine import create_initial_world_state
from app.services.state_transition import StateTransitionService, migrate_world_state
from app.services.npl3_spawn import project_world
from app.services.oae_organization import CONFIG as OAE, policies, organization_roster, permitted
from app.services.oae_management import organization_view
from app.services.oae2_lifecycle import (CONFIG, PREFIX, records, retired, visible_notices,
    validate_snapshot, validate_continuation)
from app.services.actor_evidence import actor_known_events
from test_oae_organization import configured
from test_oae_operations import OPENING
from test_local_npc_behavior import offline


def case(genre="古代朝堂", *, autonomous=True):
    world,_=configured()
    world.world_bible.genre=genre
    world.world_bible.locations=[WorldLocation(id="port",name="议事堂",description="合成测试地点")]
    world.world_bible.characters[0].faction_ids=["guild"]
    world.world_bible.characters.append(CharacterProfile(id="advisor",name="参议",faction_ids=["guild"],
        simulation_tier="background"))
    for c in world.world_bible.characters[1:]:
        c.daily_schedule=[NPCScheduleEntry(id="duty",start_minute=0,end_minute=1440,
            location_id="port",activity="议事")]
    p=world.world_bible.mechanics[OAE]["organizations"]["guild"]
    p["offices"]["manager"]["actions"]=["internal_reform","other","trade","diplomacy"]
    p["assignments"].update(hero="manager",advisor="manager")
    world.world_bible.mechanics["attributes"]={"money":{"label":"资金","kind":"integer","default":20,
        "minimum":0,"maximum":1000}}
    world.world_bible.mechanics[CONFIG]={"roots":{"guild":{"kinds":["organization","department","faction","alliance"],
        "autonomous":autonomous,"interval_minutes":15,"max_children":8,"transferable_attributes":["money"]}}}
    state=create_initial_world_state(world,OPENING)
    state.npc_relationships=[NPCRelationshipRecord(source_character_id=c.id,target_character_id=target.id,
        trust=60,respect=50) for c in world.world_bible.characters if c.id!="hero"
        for target in world.world_bible.characters if c.id!=target.id]
    return world,state


def row(state,key):
    return next(r for r in state.faction_states if r.faction_id==key)


def cash(state,key):
    return state.entity_attributes["faction:"+key]["money"]


def total(state):
    return sum(r.resource_levels["资金"] for r in state.faction_states),sum(cash(state,r.faction_id) for r in state.faction_states)


def primary(world,state,minutes):
    result=StateTransitionService.apply_with_outcome(world,state,StateDelta(time_advance_minutes=minutes),
        state.turn_index+1)
    assert result.status=="accepted",result.warnings
    return result.state


def player(world,state,text,*,accepted=True):
    baseline=primary(world,state,0)
    after,event=StateTransitionService.apply_oae2_lifecycle(world,state,baseline,player_action=text)
    if not accepted:
        assert event is None and after==baseline
        return state
    assert event is not None,text
    assert after.turn_index==state.turn_index+1 and after.minute_of_day==state.minute_of_day
    assert migrate_world_state(world,after.model_dump(mode="json"))[0]==after
    return after


def autonomous(world,state):
    baseline=primary(world,state,15)
    return StateTransitionService.apply_oae2_lifecycle(world,state,baseline)


@pytest.mark.parametrize("genre",["古代朝堂","现代企业","学校社团","修仙宗门"])
@pytest.mark.parametrize("saved",[False,True])
def test_actual_http_dynamic_foundation_and_authority(offline,monkeypatch,genre,saved):
    world,state=case(genre,autonomous=False)
    async def story(*args,**kwargs):
        return OPENING,StateDelta(time_advance_minutes=15),"local-fallback",CacheMetrics()
    monkeypatch.setattr(api,"direct_story_turn",story)
    if saved:
        sid=create_session(world,OPENING)["session_id"]
        state.turn_index=1
        assert append_turn(sid,"合成初始关系",OPENING,["合成初始关系"],state,0)==1
        state=get_session(sid)["world_state"]
        endpoint=f"/api/sessions/{sid}/turns"
    else:
        endpoint="/api/game/turn"
    def call(action,expected=200):
        nonlocal state
        body={"player_action":action,"director_preference":"no_intervention"}
        if not saved:
            body.update(world=world.model_dump(mode="json"),world_state=state.model_dump(mode="json"))
        r=offline.post(endpoint,json=body)
        assert r.status_code==expected,r.text
        if expected==200:
            state=WorldState.model_validate(r.json()["world_state"])
            if saved: assert state==get_session(sid)["world_state"]
        return r.json()
    before=total(state)
    call("组织演化 创建 guild organization 同盟 mira")
    fid=records(state)[-1].target
    assert fid.startswith(PREFIX) and row(state,fid).member_character_ids==["hero","mira"]
    assert total(state)==before and cash(state,fid)==0
    projected=project_world(world,state)
    assert policies(projected)[fid].parent_id=="guild"
    assert policies(projected)[fid].kind=="organization"
    assert permitted(world,state,fid,"hero","internal_reform")
    assert not permitted(world,state,fid,"mira","internal_reform")
    assert organization_view(world,state,fid)["can_manage"]
    call("组织 "+fid+" 查看")
    call("观察")
    assert row(state,fid).member_character_ids==["hero","mira"]
    call("组织演化 继承 "+fid+" mira")
    assert permitted(world,state,fid,"mira","internal_reform")
    assert not permitted(world,state,fid,"hero","internal_reform")
    frozen=state
    call("组织演化 解散 "+fid,409)
    assert state==frozen
    assert total(state)==before
    assert migrate_world_state(world,state.model_dump(mode="json"))[0]==state


def test_real_static_split_and_autonomous_merge_conserve_both_accounts():
    world,state=case()
    initial=total(state)
    one=player(world,state,"组织演化 分裂 guild organization 第一组织 mira")
    a=records(one)[-1].target
    assert row(one,a).resource_levels["资金"]==12 and cash(one,a)==5
    assert row(one,"guild").member_character_ids==["advisor","hero","worker"]
    assert not permitted(world,one,"guild","mira","internal_reform")
    assert permitted(world,one,a,"mira","trade")
    two=player(world,one,"组织演化 分裂 guild organization 第二组织 worker")
    b=records(two)[-1].target
    assert total(two)==initial
    assert row(two,b).resource_levels["资金"]==12 and cash(two,b)==5
    assert row(two,"guild").member_character_ids==["advisor","hero"]
    row(two,a).cohesion=30  # synthetic prior political decline
    merged,event=autonomous(world,two)
    assert event is not None and records(merged)[-1].operation=="merge"
    assert records(merged)[-1].source==a and records(merged)[-1].target==b
    assert retired(merged,a) and not row(merged,a).member_character_ids
    assert row(merged,b).member_character_ids==["mira","worker"]
    assert row(merged,b).resource_levels["资金"]==24 and cash(merged,b)==10
    assert total(merged)==initial and not permitted(world,merged,a,"mira","other")
    assert migrate_world_state(world,merged.model_dump(mode="json"))[0]==merged
    assert validate_continuation(two,merged) is None
    # F3 refuses an old command/clock occurrence, and closed rows stay empty.
    same,duplicate=StateTransitionService.apply_oae2_lifecycle(world,two,merged)
    assert same==merged and duplicate is None
    next_state=primary(world,merged,15)
    assert row(next_state,a).member_character_ids==[] and total(next_state)==initial


def test_autonomous_dissolution_returns_stock_and_former_members():
    world,state=case()
    split=player(world,state,"组织演化 分裂 guild organization 分支 mira")
    fid=records(split)[-1].target
    row(split,fid).cohesion=10
    after,event=autonomous(world,split)
    assert event is not None and records(after)[-1].operation=="dissolve"
    assert retired(after,fid) and row(after,fid).member_character_ids==[]
    assert row(after,"guild").member_character_ids==["advisor","hero","mira","worker"]
    assert row(after,"guild").resource_levels["资金"]==50 and cash(after,"guild")==20
    assert total(after)==total(state)
    assert not permitted(world,after,fid,"mira","internal_reform")
    assert migrate_world_state(world,after.model_dump(mode="json"))[0]==after


@pytest.mark.parametrize("saved",[False,True])
def test_real_no_model_npc_foundation_keeps_player_outside(offline,monkeypatch,saved):
    world,state=case()
    async def story(*args,**kwargs):
        return OPENING,StateDelta(time_advance_minutes=15),"local-fallback",CacheMetrics()
    monkeypatch.setattr(api,"direct_story_turn",story)
    if saved:
        sid=create_session(world,OPENING)["session_id"]
        state.turn_index=1
        assert append_turn(sid,"fixture",OPENING,["fixture"],state,0)==1
        endpoint=f"/api/sessions/{sid}/turns"
        body={"player_action":f"界面行动 {state.turn_index} 等待 15","director_preference":"no_intervention"}
    else:
        endpoint="/api/game/turn"
        body={"player_action":f"界面行动 {state.turn_index} 等待 15","director_preference":"no_intervention",
            "world":world.model_dump(mode="json"),"world_state":state.model_dump(mode="json")}
    response=offline.post(endpoint,json=body)
    assert response.status_code==200,response.text
    result=WorldState.model_validate(response.json()["world_state"])
    occurrence,=records(result)
    assert occurrence.operation=="create" and occurrence.autonomous
    assert occurrence.actor=="mira" and "hero" not in occurrence.members
    fid=occurrence.target
    assert "mira" in row(result,fid).member_character_ids
    assert organization_view(world,result,fid) is None
    assert not visible_notices(world,result)
    assert any(e.id.startswith("oae2-life-") for e in actor_known_events(result,"mira"))
    assert not any(e.id.startswith("oae2-life-") for e in actor_known_events(result,"hero"))
    assert total(result)==total(state)
    if saved: assert get_session(sid)["world_state"]==result


def test_refusal_no_effect_and_invalid_journal_rejected():
    world,state=case(autonomous=False)
    state.npc_relationships=[]
    assert player(world,state,"组织演化 创建 guild faction 不能强迫 mira",accepted=False)==state
    assert player(world,state,"组织演化 分裂 guild organization 拒绝 mira",accepted=False)==state
    good=player(world,state,"组织演化 创建 guild faction 自己的派系")
    fid=records(good)[-1].target
    bad=good.model_copy(deep=True)
    row(bad,fid).member_character_ids.append("worker")
    with pytest.raises(ValueError):
        validate_snapshot(world,bad)
    bad=good.model_copy(deep=True)
    bad.entity_states=[]
    with pytest.raises(ValueError):
        validate_continuation(good,bad)



def test_empty_extension_snapshot_cannot_mint_dynamic_faction():
    from app.schemas import FactionStateRecord
    from app.compat.legacy_entities import validate_extension_entity_states
    world,state=case(autonomous=False)
    assert not state.entity_states and not world.world_bible.entities
    bad=state.model_copy(deep=True)
    bad.faction_states.append(FactionStateRecord(faction_id=PREFIX+"forged",
        member_character_ids=["hero"],resource_levels={"资金":50}))
    with pytest.raises(ValueError,match="unaccepted organization account"):
        validate_extension_entity_states(world,bad)
    with pytest.raises(ValueError,match="unaccepted organization account"):
        migrate_world_state(world,bad.model_dump(mode="json"))


def test_fixed_party_order_remains_funded_and_deliverable_after_rejected_split():
    from test_npl3_orders import case as order_case,effect,stock
    from test_npl3_effects import bundle,configure,use
    from test_npl3_mechanism import const
    world,state=order_case()
    world.world_bible.mechanics[CONFIG]={"roots":{"guild":{
        "kinds":["organization"],"autonomous":False,"transferable_attributes":["money"]}}}
    worker=next(c for c in world.world_bible.characters if c.id=="worker")
    worker.daily_schedule=[NPCScheduleEntry(id="duty",start_minute=0,end_minute=1440,
        location_id="port",activity="履约")]
    state.current_location_id="port"
    state.npc_relationships=[NPCRelationshipRecord(source_character_id="worker",
        target_character_id="hero",trust=60,respect=50)]
    state=configure(world,state,"order",bundle(effects=[effect("order_open",const(2))]))
    state=configure(world,state,"deliver",bundle(effects=[effect("order_deliver")]))
    opened,view=use(world,state,"order")
    assert view and cash(opened,"buyer")==10 and cash(opened,"guild")==20
    assert player(world,opened,"组织演化 分裂 guild organization 分支 worker",accepted=False)==opened
    assert not records(opened)
    delivered,view=use(world,opened,"deliver")
    assert view and cash(delivered,"guild")==30 and stock(delivered,"guild")==48
