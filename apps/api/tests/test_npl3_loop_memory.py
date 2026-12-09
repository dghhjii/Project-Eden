"""Actual saved NPC time-loop, private decision context and ledger boundaries."""
import json
import pytest
from app.domain.entities import EntityDefinition,EntityRef,EntityProvenance,ComponentInstance
from app.schemas import GameTurnRequest,StateDelta,RuleActionProposal,WorldState,NPCScheduleEntry
from app.services import npl3_life as life
from app.services.npl3_loop_memory import ARCHIVE,private_recollections
from app.services.actor_evidence import actor_evidence,actor_known_events
from app.services.state_transition import StateTransitionService
from app.services.jev_simulation import build_social_decision_batch
from app.services.prompt_builder import build_story_messages
from app.repositories.npl3_checkpoints import KIND,CONFIG
from app.repositories.sessions import create_session,get_session,append_turn
from app.database import get_connection,create_database_backup,restore_database_backup
from test_npl3_presentation import case
from test_npl3_life import case as life_case
from test_npl3_mechanism import OPENING
from test_local_npc_behavior import offline


def policy(world,trigger="elapsed",keepers=("mira",),**kwargs):
    config={"owner_id":"mira","memory_keepers":list(keepers),"reset_trigger":trigger,
            "max_turn_distance":128,"max_restores":2}
    if trigger=="elapsed":
        config["loop_after_minutes"]=15
    config.update(kwargs)
    world.world_bible.entities.append(EntityDefinition(ref=EntityRef(kind=KIND,id="hidden-loop"),
        name="隐藏轮回",provenance=EntityProvenance(note="Synthetic reviewed NPC loop"),
        components={CONFIG:ComponentInstance(type_id=CONFIG,data=config)}))


def archive(state):
    row,=[r for r in state.entity_states if ARCHIVE in r.components]
    return row.components[ARCHIVE].data


def strip_archive(state):
    result=state.model_copy(deep=True)
    result.entity_states=[r for r in result.entity_states if ARCHIVE not in r.components]
    return result


def test_real_saved_http_repeated_opening_reset_and_actor_isolation(offline):
    world,_=case()
    policy(world)
    sid=create_session(world,OPENING)["session_id"]
    path=f"/api/sessions/{sid}"
    opening=get_session(sid)
    other=create_session(world,OPENING)["session_id"]
    assert offline.get(path+"/mechanisms").json()["rewinds"]==[]
    assert offline.post(path+"/turns",json={"player_action":"机制 hidden-loop 回溯"}).status_code==409
    for index in (1,2):
        response=offline.post(path+"/turns",json={"player_action":"练习","request_id":f"loop-{index}",
            "director_preference":"no_intervention"})
        assert response.status_code==200,response.text
        payload=response.json()
        assert payload["turn_index"]==0 and payload["rewind_history"]==[]
        saved=get_session(sid)
        restored=saved["world_state"]
        assert restored.turn_index==0 and restored.minute_of_day==480
        assert saved["history"]==opening["history"] and saved["current_turn"]==opening["current_turn"]
        assert strip_archive(restored)==opening["world_state"]
        assert restored.entity_attributes["character:hero"]["skill"]==0
        data=archive(restored)
        assert data["completed_loops"]==index and set(data["by_owner"])=={"mira"}
        assert {r["loop"] for r in data["by_owner"]["mira"]}==set(range(1,index+1))
        assert all(r["previous_turn"]==1 for r in data["by_owner"]["mira"])
        assert actor_evidence(restored,"mira").previous_timeline
        assert not actor_evidence(restored,"hero").previous_timeline
        assert not actor_evidence(restored,"worker").previous_timeline
        assert not actor_evidence(restored,"far").previous_timeline
        assert not any(e.turn_index>0 for e in actor_known_events(restored,"mira"))
        context,questions,metadata=build_social_decision_batch(world,restored)
        assert context["entities"]["npc:mira"]["previous_timeline_recollections"]
        assert all("previous_timeline_recollections" not in entity
            for key,entity in context["entities"].items() if key!="npc:mira")
        assert all(not meta["source_event_ids"] or set(meta["source_event_ids"])<={e.id for e in restored.events}
            for meta in metadata.values())
        messages=build_story_messages(GameTurnRequest(world=world,world_state=restored,player_action="观察"))
        dynamic=json.loads(messages[2]["content"].split("\n",1)[1])
        assert {item["character_id"] for item in dynamic["previous_timeline_memories_by_owner"]}=={"mira"}
        assert "hidden-loop" not in messages[1]["content"]
        assert offline.post(path+"/turns",json={"player_action":"练习","request_id":f"loop-{index}"}).status_code==409
        with get_connection() as db:
            assert db.execute("SELECT COUNT(*) FROM session_turns WHERE session_id=?",(sid,)).fetchone()[0]==0
            assert db.execute("SELECT uses FROM npl3_checkpoints WHERE session_id=? AND policy_id='hidden-loop'",(sid,)).fetchone()[0]==index
        assert restore_database_backup(create_database_backup())==2
        assert get_session(sid)["world_state"]==restored
    assert get_session(other)["world_state"]==opening["world_state"]
    # Exhaustion leaves the next timeline intact, not an infinite reset.
    final=offline.post(path+"/turns",json={"player_action":"练习","request_id":"normal"})
    assert final.status_code==200,final.text
    assert final.json()["turn_index"]==1
    assert get_session(sid)["world_state"].entity_attributes["character:hero"]["skill"]==1


@pytest.mark.parametrize("trigger,subject", [("player_death","hero"),("owner_death","mira")])
def test_actual_death_trigger_and_cost_retention(offline,trigger,subject):
    from app.services.usage_tracking import append_runtime_usage
    world,_=life_case()
    mira=next(c for c in world.world_bible.characters if c.id=="mira")
    mira.daily_schedule=[NPCScheduleEntry(id="stay",start_minute=0,end_minute=1440,location_id="port",activity="在场")]
    world.world_bible.entities.append(EntityDefinition(ref=EntityRef(kind=life.KIND,id="npc-life"),name="生命",
        provenance=EntityProvenance(note="Synthetic NPC life"),
        components={life.CONFIG:ComponentInstance(type_id=life.CONFIG,data={
            "owner_id":"mira","health_attribute":"hp","initial_age_years":20,"lifespan_years":80})}))
    world.world_bible.mechanics["actions"]["hit"]={"label":"打击","minutes":15,
        "requires_target":True,"same_location":True,"success_percent":100,
        "success_effects":[{"role":"target","attribute":"hp","op":"add","value":-10}]}
    policy(world,trigger)
    sid=create_session(world,OPENING)["session_id"]
    opening=get_session(sid)
    def advance(rule,target=None):
        before=get_session(sid)
        state=before["world_state"]
        action=world.world_bible.mechanics["actions"][rule]["label"]
        outcome=StateTransitionService.apply_with_outcome(world,state,StateDelta(time_advance_minutes=15,
            rule_actions=[RuleActionProposal(action_id=rule,target_entity_id=target,summary=action)]),
            state.turn_index+1,player_action=action)
        assert outcome.status=="accepted",outcome.warnings
        runtime=before["runtime_metadata"].model_copy(deep=True)
        runtime.budget.enabled=True
        runtime.budget.limit_usd=1
        runtime.budget.tracking_started_turn=1
        append_runtime_usage(runtime,turn_index=state.turn_index+1,provider="primary",task_type="story_turn",
            model="synthetic",usage=None,estimated_cost_usd=.125)
        return append_turn(sid,action,OPENING,before["history"]+[action],outcome.state,before["turn_count"],
            runtime_metadata=runtime,expected_runtime_metadata=before["runtime_metadata"],
            expected_database_generation=before["database_generation"])
    assert advance("train")==1
    assert advance("risk" if subject=="hero" else "hit",None if subject=="hero" else "character:mira")==0
    restored=get_session(sid)
    assert not life.dead(world,restored["world_state"],subject)
    assert restored["world_state"].entity_attributes==opening["world_state"].entity_attributes
    assert restored["runtime_metadata"].total_calls==2
    assert restored["runtime_metadata"].total_estimated_cost_usd==.25
    assert restored["runtime_metadata"].budget.spent_usd==.25
    assert private_recollections(restored["world_state"],"mira")
    assert not private_recollections(restored["world_state"],"hero")
    assert restore_database_backup(create_database_backup())==1


def test_invalid_keeper_or_unreviewed_death_rejected(offline):
    world,_=case()
    policy(world,keepers=("mira","hero"))
    with pytest.raises(ValueError):
        create_session(world,OPENING)
    world,_=case()
    policy(world,trigger="owner_death")
    with pytest.raises(ValueError):
        create_session(world,OPENING)


def test_normal_turn_cannot_forge_previous_timeline_archive(offline):
    from app.services.npl3_loop_memory import inherit
    from app.repositories.npl3_checkpoints import policies
    world,_=case()
    policy(world)
    sid=create_session(world,OPENING)["session_id"]
    before=get_session(sid)
    state=before["world_state"]
    outcome=StateTransitionService.apply_with_outcome(world,state,StateDelta(time_advance_minutes=15,
        rule_actions=[RuleActionProposal(action_id="train",summary="练习")]),1,player_action="练习")
    assert outcome.status=="accepted"
    forged=inherit(world,outcome.state,state,"hidden-loop",policies(world)["hidden-loop"],1)
    forged.turn_index=1
    with pytest.raises(ValueError):
        append_turn(sid,"练习",OPENING,["练习"],forged,0)
    assert get_session(sid)["world_state"]==state


def test_multiple_keepers_preserve_only_own_knowledge_and_ephemeral_forgery_rejected(offline):
    world,_=case()
    policy(world,keepers=("mira","far","worker"))
    sid=create_session(world,OPENING)["session_id"]
    response=offline.post(f"/api/sessions/{sid}/turns",json={"player_action":"练习"})
    assert response.status_code==200,response.text
    state=get_session(sid)["world_state"]
    assert state.turn_index==0
    assert private_recollections(state,"mira") and private_recollections(state,"worker")
    assert not private_recollections(state,"far") and not private_recollections(state,"hero")
    ctx,_,_=build_social_decision_batch(world,state)
    assert ctx["entities"]["npc:worker"]["previous_timeline_recollections"]
    assert "npc:far" not in ctx["entities"] or not ctx["entities"]["npc:far"].get("previous_timeline_recollections")
    response=offline.post("/api/game/turn",json={"world":world.model_dump(mode="json"),
        "world_state":state.model_dump(mode="json"),"player_action":"练习"})
    assert response.status_code==409


def test_explicit_world_review_revision_creates_actual_automatic_loop_save(offline):
    response=offline.post("/api/worlds/review/compile",json={"prompt":"合成审核测试世界"})
    assert response.status_code==200,response.text
    draft=response.json()
    world,_=case()
    world.id=draft["world"]["id"]
    policy(world,max_restores=1)
    base=f"/api/worlds/review/{draft['draft_id']}"
    edited=offline.post(base+"/edit",json={"expected_revision_id":draft["revision"]["revision_id"],
        "world":world.model_dump(mode="json")})
    assert edited.status_code==200,edited.text
    revision=edited.json()["revision"]
    assert revision["origin"]=="manual_edit"
    assert offline.get("/api/sessions").json()["sessions"]==[]
    confirmed=offline.post(base+"/confirm",json={"expected_revision_id":revision["revision_id"],"confirmed":True})
    assert confirmed.status_code==200,confirmed.text
    sid=confirmed.json()["session_id"]
    saved=get_session(sid)
    assert saved["world_review"].confirmed_revision_id==revision["revision_id"]
    with get_connection() as db:
        assert db.execute("SELECT uses FROM npl3_checkpoints WHERE session_id=? AND policy_id='hidden-loop'",(sid,)).fetchone()[0]==0
    response=offline.post(f"/api/sessions/{sid}/turns",json={"player_action":"练习","request_id":"review-loop"})
    assert response.status_code==200,response.text
    assert response.json()["turn_index"]==0
    restored=get_session(sid)
    assert restored["world_review"]==saved["world_review"]
    assert private_recollections(restored["world_state"],"mira")
    assert not private_recollections(restored["world_state"],"hero")
