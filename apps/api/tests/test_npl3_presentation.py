"""G10 actual accepted presentation and scoped NPC evidence, not invented dialogue."""
import json
import pytest
from app import main as main_module
from app.schemas import WorldState,WorldLocation,CharacterProfile,NPCScheduleEntry
from app.services.state_engine import create_initial_world_state
from app.services.state_transition import migrate_world_state
from app.services.actor_evidence import actor_known_events
from app.services import npl3_mechanism as m,npl3_configuration as design
from app.repositories.sessions import create_session,get_session
from test_npl3_effects import world_case,bundle,credit
from test_npl3_mechanism import OPENING
from test_npl3_configuration import OfflineJev,FakeJev
from test_local_npc_behavior import offline


def case():
    world,_=world_case()
    world.world_bible.locations.append(WorldLocation(id="market",name="市集",description="远离港口"))
    world.world_bible.characters.append(CharacterProfile(id="far",name="远方人物",simulation_tier="supporting"))
    for actor in world.world_bible.characters:
        if actor.id=="hero":
            continue
        actor.daily_schedule=[NPCScheduleEntry(id="stay",start_minute=0,end_minute=1440,
            location_id="market" if actor.id=="far" else "port",activity="停留")]
    return world,create_initial_world_state(world)


@pytest.mark.parametrize("visibility,recipients,expected",[
    ("private",[],[]),("co_present",[],["mira","worker"]),
    ("selected",["mira","far"],["mira"])])
def test_real_saved_presentation_and_disclosure_respects_witnesses(offline,monkeypatch,visibility,recipients,expected):
    monkeypatch.setattr(main_module,"JevClient",OfflineJev)
    world,_=case()
    sid=create_session(world,OPENING)["session_id"]
    endpoint=f"/api/sessions/{sid}/mechanisms"
    turn_endpoint=f"/api/sessions/{sid}/turns"
    original=get_session(sid)["world_state"]
    panel=offline.get(endpoint)
    assert panel.status_code==200,panel.text
    assert {p["id"] for p in panel.json()["disclosure_recipients"]}=={"mira","worker"}
    reply=offline.post(endpoint+"/design",json={"key":"reward","text":"主动使用时增加5资金",
        "presentation":{"name":"青羽","style":"persona","tone":"warm",
                        "visibility":visibility,"recipients":recipients}})
    assert reply.status_code==200,reply.text
    plan=reply.json()
    assert plan["offer"]["configuration"]["presentation"]["visibility"]==visibility
    assert get_session(sid)["world_state"]==original
    assert offline.post(turn_endpoint,json={"player_action":plan["offer"]["command"]}).status_code==200
    response=offline.post(turn_endpoint,json={"player_action":"机制 live-reward 使用"})
    assert response.status_code==200,response.text
    after=get_session(sid)["world_state"]
    assert after.entity_attributes["character:hero"]["money"]==25
    private,=[e for e in after.events if e.actor_ref and e.actor_ref.id=="live-reward"
              and e.id.startswith("npl3-") and not e.id.startswith("npl3-public-")]
    assert private.known_by_character_ids==["hero"]
    assert private.summary.startswith("青羽：「本次已经结算。")
    assert "资金+5" in private.summary
    assert private.summary in response.json()["turn"]["narration"]
    public=[e for e in after.events if e.id.startswith("npl3-public-")]
    assert len(public)==bool(expected)
    if expected:
        event=public[0]
        assert event.known_by_character_ids==["hero",*expected]
        assert event.caused_by_event_ids==[private.id]
        assert "资金" not in event.summary and "青羽" in event.summary
        for actor in ("mira","worker","far"):
            ids={e.id for e in actor_known_events(after,actor)}
            assert private.id not in ids and (event.id in ids)==(actor in expected)
    assert migrate_world_state(world,after.model_dump(mode="json"))[0]==after
    assert offline.get(endpoint).json()["items"][0]["name"]=="青羽"
    # A later privacy change cannot rewrite old witnesses or add knowledge.
    reply=offline.post(endpoint+"/design",json={"action":"edit","key":"reward",
        "text":"主动使用时增加5资金","presentation":{"visibility":"private"}})
    assert reply.status_code==200 and reply.json()["offer"],reply.text
    assert offline.post(turn_endpoint,json={"player_action":reply.json()["offer"]["command"]}).status_code==200
    assert offline.post(turn_endpoint,json={"player_action":"机制 live-reward 使用"}).status_code==200
    later=get_session(sid)["world_state"]
    assert [e for e in later.events if e.id.startswith("npl3-public-")]==public
    assert later.entity_attributes["character:hero"]["money"]==30


def test_model_cannot_infer_public_authority(offline,monkeypatch):
    from types import SimpleNamespace
    world,state=case()
    spec=dict(bundle(effects=[credit("money",5)]),presentation={"visibility":"co_present"})
    fake=FakeJev({"status":"exact","spec_json":json.dumps(spec),
        "explanation":"模型试图自行公开。","differences":[]})
    monkeypatch.setattr(main_module,"JevClient",lambda:fake)
    monkeypatch.setattr(design,"check_runtime_budget",lambda *a,**k:SimpleNamespace(allowed=True,estimated_cost_usd=.01))
    response=offline.post("/api/game/mechanisms/design",json={"key":"secret","text":"复杂奖励",
        "world":world.model_dump(mode="json"),"world_state":state.model_dump(mode="json")})
    assert response.status_code==200,response.text
    assert response.json()["offer"] is None and fake.calls==1
    assert WorldState.model_validate(response.json()["world_state"]).entity_attributes==state.entity_attributes
