"""E19 real HTTP automation: no free progress, safe selection and durable counts."""
import pytest
from app import main as main_module
from app.schemas import WorldState
from app.services.state_engine import create_initial_world_state
from app.services.state_transition import migrate_world_state
from app.services import npl3_mechanism as m
from app.repositories.sessions import create_session,get_session
from test_npl3_effects import world_case
from test_npl3_mechanism import OPENING,configuration
from test_local_npc_behavior import offline
from test_npl3_configuration import OfflineJev


@pytest.mark.parametrize("saved",[False,True])
def test_automatic_real_turn_falls_back_when_cost_unavailable(offline,monkeypatch,saved):
    monkeypatch.setattr(main_module,"JevClient",OfflineJev)
    async def unexpected(*args,**kwargs):
        pytest.fail("ordinary automation must not call story provider")
    monkeypatch.setattr(main_module,"direct_story_turn",unexpected)
    world,_=world_case()
    actions=world.world_bible.mechanics["actions"]
    actions["train"]["costs"]=[{"role":"actor","attribute":"money","op":"add","value":-12}]
    actions["slow"]={"label":"静坐","minutes":30,"success_percent":100,
        "success_effects":[{"role":"actor","attribute":"skill","op":"add","value":1}]}
    state=create_initial_world_state(world)
    sid=create_session(world,OPENING)["session_id"] if saved else None
    if saved:
        state=get_session(sid)["world_state"]
    endpoint=f"/api/sessions/{sid}/mechanisms" if saved else "/api/game/mechanisms"
    turn_endpoint=f"/api/sessions/{sid}/turns" if saved else "/api/game/turn"
    def body(snapshot,extra):
        return extra if saved else {**extra,"world":world.model_dump(mode="json"),"world_state":snapshot.model_dump(mode="json")}
    def turn(snapshot,action,ok=True):
        response=offline.post(turn_endpoint,json=body(snapshot,{"player_action":action,"director_preference":"no_intervention"}))
        if not ok:
            assert response.status_code==409,response.text
            return snapshot,None
        assert response.status_code==200,response.text
        data=response.json()
        return WorldState.model_validate(data["world_state"]),data
    plan=offline.post(endpoint+"/design",json=body(state,{"key":"auto","text":"自动选择练习、静坐"}))
    assert plan.status_code==200,plan.text
    design=plan.json()
    assert design["status"]=="exact" and design["offer"]["configuration"]["auto_rule_ids"]==["train","slow"]
    assert design["offer"]["configuration"]["authority"]=="automation"
    if not saved:
        state=WorldState.model_validate(design["world_state"])
    state,_=turn(state,design["offer"]["command"])
    before=state
    state,first=turn(state,"机制 live-auto 使用")
    assert first["model"]=="local-rule-engine"
    assert m.clock(state)-m.clock(before)==15
    assert state.entity_attributes["character:hero"]["money"]==8
    assert state.entity_attributes["character:hero"]["skill"]==1
    rule,= [e for e in state.events if e.turn_index==state.turn_index and e.event_type=="rule_action"]
    auto,= [e for e in state.events if e.turn_index==state.turn_index and e.actor_ref and e.actor_ref.id=="live-auto"]
    assert auto.caused_by_event_ids==[rule.id] and auto.known_by_character_ids==["hero"]
    assert any(c["label"]=="机制 live-auto 使用" for c in first["turn"]["choices"])
    before=state
    state,second=turn(state,"机制 live-auto 使用")
    assert m.clock(state)-m.clock(before)==30
    assert state.entity_attributes["character:hero"]["money"]==8
    assert state.entity_attributes["character:hero"]["skill"]==2
    assert migrate_world_state(world,state.model_dump(mode="json"))[0]==state
    item=m.configs(world,state)["live-auto"]
    assert m.cursor_for(state,item[0],item[3]).count==2
    state,_=turn(state,"机制 live-auto 暂停")
    turn(state,"机制 live-auto 使用",False)
    if saved:
        assert get_session(sid)["world_state"]==state


def test_automation_never_invents_or_runs_targeted_rules(offline):
    world,state=world_case()
    world.world_bible.mechanics["actions"]["target"]={"label":"接触","minutes":15,"success_percent":100,
        "requires_target":True,"same_location":True}
    state=create_initial_world_state(world)
    for ids in (["missing"],["target"],["train","train"]):
        spec={"owner_id":"hero","authority":"automation","trigger":{"kind":"manual"},"auto_rule_ids":ids}
        response=offline.post("/api/game/turn",json={"world":world.model_dump(mode="json"),
            "world_state":state.model_dump(mode="json"),"player_action":configuration("bad",spec)})
        assert response.status_code==409,response.text


@pytest.mark.parametrize("cap",[1,2])
def test_automation_cap_and_no_candidate_are_atomic(offline,cap):
    world,_=world_case()
    world.world_bible.mechanics["attributes"]["money"]["default"]=12 if cap==2 else 20
    world.world_bible.mechanics["actions"]["train"]["costs"]=[{"role":"actor","attribute":"money","op":"add","value":-12}]
    sid=create_session(world,OPENING)["session_id"]
    endpoint=f"/api/sessions/{sid}/turns"
    spec={"owner_id":"hero","authority":"automation","trigger":{"kind":"manual"},
          "auto_rule_ids":["train"],"max_executions":cap}
    assert offline.post(endpoint,json={"player_action":configuration("auto",spec)}).status_code==200
    assert offline.post(endpoint,json={"player_action":"机制 live-auto 使用","director_preference":"no_intervention"}).status_code==200
    before=get_session(sid)
    response=offline.post(endpoint,json={"player_action":"机制 live-auto 使用"})
    assert response.status_code==409,response.text
    after=get_session(sid)
    assert after["world_state"]==before["world_state"] and after["turn_count"]==before["turn_count"]
    response=offline.get(f"/api/sessions/{sid}/mechanisms")
    assert response.status_code==200,response.text
    assert "使用" not in response.json()["items"][0]["commands"]
