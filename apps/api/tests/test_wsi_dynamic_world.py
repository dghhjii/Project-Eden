"""WSI03/04: actual five-genre saved/ephemeral dynamic institutional economy."""
import pytest

from app import main as api
from app.schemas import CacheMetrics, StateDelta, WorldState, ReviewedInitialRelation
from app.services import ame_market as ame, oae2_lifecycle as life, urs_rights as rights
from app.services.oae_organization import CONFIG as OAE, permitted
from app.services.state_engine import create_initial_world_state
from app.services.state_transition import migrate_world_state, MAX_WORLD_EVENTS
from app.repositories.sessions import create_session,get_session
from app.services.npl3_spawn import project_world
from test_oae2_lifecycle import case as lifecycle_case
from test_ame_market import base,definition
from test_urs_rights import ref
from test_oae_operations import OPENING
from test_local_npc_behavior import offline
from test_npl3_loop_memory import policy,strip_archive,archive
from test_npl3_mechanism import const
from app.domain.entities import EntityDefinition,EntityRef,EntityProvenance,ComponentInstance
from app.services import npl3_mechanism as npl


GENRES=["现代企业","古代朝堂","修仙宗门","学校社团","科幻殖民地"]


def case(genre,*,loop=False,trade=True):
    world,_=lifecycle_case(genre)
    world.initial_relations=[ReviewedInitialRelation(kind="npc",source_id="worker",target_id="mira",
        score=60,label="同事",note="已审核合作关系")]
    root=world.world_bible.mechanics[life.CONFIG]["roots"]["guild"]
    root.update(min_trust=0,max_children=2)
    org=world.world_bible.mechanics[OAE]["organizations"]["guild"]
    org["assignments"]={"mira":"manager"}
    org["governance"]={"mode":"vote","autonomous":False}
    org["merit"]={"value_per_point":1}
    root["formation_rights"]={"kind":"organization","rights":["ownership","revenue","vote"],
        "mode":"share","initial_units":100,"representative_office":"manager",
        "resource_attribute":"money","initial_amount":5,"reserve":10,
        "resource_action":"internal_reform",
        "offices":{"leader":{"title":"负责人","rank":60,
            "actions":["internal_reform","trade"] if trade else ["internal_reform"]}}}
    resource=world.world_bible.factions[0].resources[0]
    world.world_bible.entities=[definition(base(resource=resource,demand=0,initial_cash=100,initial_stock=20,
        cash_flows=[dict(faction="guild",actor="mira",direction="market_to_faction",amount=1)],
        formation_traders=[dict(faction="guild",actor="mira",side="buy",quantity=2,
            stock_target=2,limit_price=2,unit_value=20)]))]
    world.world_bible.mechanics["attributes"]["skill"]={"label":"经验","kind":"integer",
        "default":0,"minimum":0,"maximum":100}
    world.world_bible.entities.append(EntityDefinition(ref=EntityRef(kind=npl.KIND,id="growth"),
        name="训练机制",provenance=EntityProvenance(note="合成审核"),
        components={npl.CONFIG:ComponentInstance(type_id=npl.CONFIG,data={
            "owner_id":"mira","authority":"external_grant","attribute_id":"skill",
            "amount":const(1),"max_delta":1,"max_executions":50,
            "trigger":{"kind":"period","period_minutes":15,"catch_up":True}})}))
    if loop:
        policy(world,keepers=("mira",),loop_after_minutes=45,max_restores=1)
    return world,resource


def pool(world,state):
    e,s,_,fp=ame.configurations(world,state)["local"]
    return ame._pool(state,e,s,fp)


def total_money(world,state):
    return sum(v["money"] for k,v in state.entity_attributes.items() if k.startswith("faction:"))+pool(world,state).cash


def runner(offline,monkeypatch,world,saved):
    if saved:
        response=offline.post("/api/worlds/review/compile",json={"prompt":"合成审核集成测试"})
        assert response.status_code==200,response.text
        draft=response.json()
        world.id=draft["world"]["id"]
        path=f"/api/worlds/review/{draft['draft_id']}"
        edited=offline.post(path+"/edit",json={"expected_revision_id":draft["revision"]["revision_id"],
            "world":world.model_dump(mode="json")})
        assert edited.status_code==200,edited.text
        confirmed=offline.post(path+"/confirm",json={"expected_revision_id":edited.json()["revision"]["revision_id"],
            "confirmed":True})
        assert confirmed.status_code==200,confirmed.text
        sid=confirmed.json()["session_id"]
        state=get_session(sid)["world_state"]
    else:
        sid=None
        state=create_initial_world_state(world,OPENING)
    def call(action="等待15分钟",request_id=None):
        nonlocal state
        body={"player_action":action,"director_preference":"no_intervention"}
        if saved and request_id:
            body["request_id"]=request_id
        if not saved:
            body.update(world=world.model_dump(mode="json"),world_state=state.model_dump(mode="json"))
        result=offline.post(f"/api/sessions/{sid}/turns" if saved else "/api/game/turn",json=body)
        assert result.status_code==200,result.text
        state=WorldState.model_validate(result.json()["world_state"])
        if saved:
            assert get_session(sid)["world_state"]==state
        return state
    return sid,state,call


@pytest.mark.parametrize("genre",GENRES)
@pytest.mark.parametrize("saved",[False,True])
def test_five_genre_actual_formation_market_rights_growth(offline,monkeypatch,genre,saved):
    world,resource=case(genre)
    sid,start,call=runner(offline,monkeypatch,world,saved)
    cash=total_money(world,start)
    one=call()
    r,=life.records(one)
    child=r.target
    assert r.actor=="mira" and r.autonomous
    assert rights.has_right(world,one,ref("faction","guild"),ref("faction",child),"ownership")
    assert one.entity_attributes["faction:"+child]["money"]==5
    assert pool(world,one).last.period==1 and child not in pool(world,one).last.trades
    assert total_money(world,one)==cash
    two=call()
    assert pool(world,two).last.period==2
    assert pool(world,two).last.trades[child].quantity==2
    assert next(x for x in two.faction_states if x.faction_id==child).resource_levels[resource]==2
    assert two.entity_attributes["faction:"+child]["money"]==1
    assert total_money(world,two)==cash
    assert ame.known_trade_reports(world,two,"hero")==[]
    assert any(t["faction_id"]==child for t in ame.known_trade_reports(world,two,"mira"))
    assert permitted(world,two,child,"mira","trade")
    assert not permitted(world,two,child,"hero","trade")
    assert two.entity_attributes["character:mira"]["skill"]==2
    for period in range(3,9):
        two=call()
        assert pool(world,two).last.period==period
        assert total_money(world,two)==cash
        assert rights.has_right(world,two,ref("faction","guild"),ref("faction",child),"ownership")
        assert len(two.events)<=MAX_WORLD_EVENTS
    assert two.entity_attributes["character:mira"]["skill"]==8
    assert migrate_world_state(world,two.model_dump(mode="json"))[0]==two


def test_dynamic_market_does_not_grant_trade_authority(offline,monkeypatch):
    world,_=case(GENRES[0],trade=False)
    _,start,call=runner(offline,monkeypatch,world,False)
    one=call()
    child=life.records(one)[0].target
    two=call()
    assert child not in pool(world,two).last.trades
    assert two.entity_attributes["faction:"+child]["money"]==5
    assert not permitted(world,two,child,"mira","trade")
    assert total_money(world,two)==total_money(world,start)


def test_review_rejects_unbound_or_excess_formation_template():
    world,_=case(GENRES[0])
    raw=world.world_bible.entities[0].components[ame.CONFIG].data
    raw["formation_traders"][0]["faction"]="invented"
    with pytest.raises(ValueError):
        create_initial_world_state(world)
    world,_=case(GENRES[0])
    world.world_bible.mechanics[life.CONFIG]["roots"]["guild"].pop("formation_rights")
    with pytest.raises(ValueError):
        create_initial_world_state(world)


def test_atomic_loop_restores_dynamic_organization_rights_market_and_mechanism(offline,monkeypatch):
    from app.services.actor_evidence import actor_evidence
    from app.database import create_database_backup,restore_database_backup
    world,_=case("修仙宗门",loop=True)
    sid,start,call=runner(offline,monkeypatch,world,True)
    one=call(request_id="one")
    child=life.records(one)[0].target
    two=call(request_id="two")
    assert pool(world,two).last.trades[child].quantity==2
    reset=call(request_id="three")
    assert reset.turn_index==0
    assert strip_archive(reset)==start
    assert archive(reset)["completed_loops"]==1
    assert set(archive(reset)["by_owner"])=={"mira"}
    assert actor_evidence(reset,"mira").previous_timeline
    assert not actor_evidence(reset,"hero").previous_timeline
    assert not life.records(reset)
    assert not rights.has_right(world,reset,ref("faction","guild"),ref("faction",child),"ownership")
    assert pool(world,reset).last is None
    assert not any(f.id==child for f in project_world(world,reset).world_bible.factions)
    assert restore_database_backup(create_database_backup())==1
    assert get_session(sid)["world_state"]==reset
    repeated=call(request_id="new-one")
    assert life.records(repeated)[0].target==child
    assert repeated.entity_attributes["faction:"+child]["money"]==5
    assert total_money(world,repeated)==total_money(world,start)



def route_synthetic_story(monkeypatch, story):
    """Long tests exercise progression/retention, not provider intent quality."""
    from app.services.decision_router import ActionRoute
    async def route(request,**kwargs):
        assert request.player_action=="我和米拉聊起今天的经历"
        return ActionRoute(mode="deepseek",reason="jev_escalated",task_category="narrative",disposition="interact")
    monkeypatch.setattr(api,"route_player_action",route)
    monkeypatch.setattr(api,"direct_story_turn",story)


def test_long_saved_100_turns_with_saturated_history(offline,monkeypatch):
    """One actual reviewed save, 100 game intervals, no real providers."""
    from app.schemas import WorldEventProposal
    from app.database import create_database_backup,restore_database_backup
    world,resource=case("科幻殖民地")
    sid,start,call=runner(offline,monkeypatch,world,True)
    async def story(*args,**kwargs):
        return OPENING,StateDelta(time_advance_minutes=15,events=[
            WorldEventProposal(id=f"daily-{i}",summary="例行记录",
                participant_character_ids=["hero"],known_by_character_ids=["hero"])
            for i in range(3)]),"local-fallback",CacheMetrics()
    route_synthetic_story(monkeypatch,story)
    initial=total_money(world,start)
    child=None
    for period in range(1,101):
        state=call(action="我和米拉聊起今天的经历",request_id=f"wsi-long-{period}")
        if child is None:
            child=life.records(state)[0].target
        assert state.turn_index==period
        assert pool(world,state).last.period==period
        assert total_money(world,state)==initial
        assert rights.has_right(world,state,ref("faction","guild"),ref("faction",child),"ownership")
        assert len(state.events)<=MAX_WORLD_EVENTS
        assert len(state.entity_states)<=len(start.entity_states)+12
    assert len(state.events)==MAX_WORLD_EVENTS
    assert state.entity_attributes["character:mira"]["skill"]==50
    assert next(x for x in state.faction_states if x.faction_id==child).resource_levels[resource]==2
    assert state.entity_attributes["faction:"+child]["money"]==1
    assert len(state.model_dump_json().encode("utf-8"))<512*1024
    assert restore_database_backup(create_database_backup())==1
    assert get_session(sid)["world_state"]==state


def test_invalid_dynamic_market_rejected_during_world_review(offline):
    world,_=case("现代企业")
    response=offline.post("/api/worlds/review/compile",json={"prompt":"合成审核市场"})
    assert response.status_code==200,response.text
    draft=response.json()
    world.id=draft["world"]["id"]
    raw=world.world_bible.entities[0].components[ame.CONFIG].data
    raw["formation_traders"][0]["faction"]="unknown"
    result=offline.post(f"/api/worlds/review/{draft['draft_id']}/edit",json={
        "expected_revision_id":draft["revision"]["revision_id"],
        "world":world.model_dump(mode="json")})
    assert result.status_code==409,result.text
    assert offline.get("/api/sessions").json()["sessions"]==[]


def test_enterprise_saved_cross_midnight_full_jev_probabilities(offline,monkeypatch):
    """A single reviewed enterprise save crosses midnight with real-shaped JEV results."""
    from app.schemas import WorldEventProposal
    from app.services import jev_simulation
    from app.services.jev_client import JevResult
    from app.database import create_database_backup,restore_database_backup
    world,_=case("现代企业")
    for actor in world.world_bible.characters:
        if actor.id=="worker":
            actor.simulation_tier="supporting"
    sid,start,call=runner(offline,monkeypatch,world,True)
    full_batches=[]
    class FullJev:
        configured=True
        model="typesafe/jev"
        async def evaluate(self,payload,questions):
            answers={}
            for key,q in questions.items():
                criteria=q.get("criteria",{})
                if q.get("type")!="choice" or not isinstance(criteria,dict) or not criteria:
                    continue
                choice="unchanged" if "unchanged" in criteria else next(iter(criteria))
                answers[key]={"type":"choice","choice":choice,"confidence":0.9,
                    "probabilities":{option:0.9 if option==choice else 0.01 for option in criteria}}
                if len(criteria)>8:
                    full_batches.append(key)
            return JevResult(answers=answers,model=self.model,usage={"input_tokens":100,"output_tokens":50})
    monkeypatch.setattr(jev_simulation,"JevClient",FullJev)
    async def story(*args,**kwargs):
        return OPENING,StateDelta(time_advance_minutes=15,events=[
            WorldEventProposal(id=f"daily-{i}",summary="例行经营记录",
                participant_character_ids=["hero"],known_by_character_ids=["hero"])
            for i in range(3)]),"local-fallback",CacheMetrics()
    route_synthetic_story(monkeypatch,story)
    initial=total_money(world,start)
    for period in range(1,81):
        state=call(action="我和米拉聊起今天的经历",request_id=f"enterprise-midnight-{period}")
        assert state.turn_index==period
        assert total_money(world,state)==initial
        assert len(state.events)<=MAX_WORLD_EVENTS
        assert all(len(d.probabilities)<=8 for d in state.simulation_decisions)
    assert state.day_index>=2
    assert full_batches, "synthetic JEV never exercised the >8-probability case"
    assert len(state.events)==MAX_WORLD_EVENTS
    assert restore_database_backup(create_database_backup())==1
    assert get_session(sid)["world_state"]==state
