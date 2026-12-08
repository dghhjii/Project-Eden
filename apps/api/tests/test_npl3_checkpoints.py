"""Session-local checkpoint and rollback with real HTTP/SQLite, no providers."""
import pytest
from app.domain.entities import EntityDefinition,EntityRef,EntityProvenance,ComponentInstance
from app.database import get_connection,create_database_backup,restore_database_backup
from app.repositories.sessions import create_session,get_session
from app.repositories.npl3_checkpoints import KIND,CONFIG
from test_npl3_life import case,cfg
from test_npl3_effects import bundle,credit
from test_npl3_mechanism import configuration,OPENING,const
from test_local_npc_behavior import offline


def world_case():
    world,_=case()
    world.world_bible.entities.append(EntityDefinition(ref=EntityRef(kind=KIND,id="rewind"),name="回溯",
        provenance=EntityProvenance(note="Synthetic reviewed rewind policy"),
        components={CONFIG:ComponentInstance(type_id=CONFIG,data={"owner_id":"hero","max_turn_distance":8})}))
    return world


def test_actual_saved_death_rewind_restores_entire_session_and_history(offline):
    world=world_case()
    sid=create_session(world,OPENING)["session_id"]
    other=create_session(world,OPENING)["session_id"]
    other_before=get_session(other)["world_state"]
    endpoint=f"/api/sessions/{sid}/turns"
    def call(action,request_id,ok=True):
        response=offline.post(endpoint,json={"player_action":action,"request_id":request_id})
        if ok:
            assert response.status_code==200,response.text
        else:
            assert response.status_code!=200
        return response
    call(configuration("fatal",bundle(effects=[{"kind":"debit","attribute":"hp","amount":const(10)}])),"setup")
    call(configuration("reward",bundle(effects=[credit("money",5)])),"setup2")
    anchor=get_session(sid)
    call("机制 rewind 锚定","anchor")
    assert get_session(sid)["world_state"]==anchor["world_state"]
    call("机制 live-reward 使用","reward")
    call("机制 live-fatal 使用","death")
    assert get_session(sid)["world_state"].entity_attributes["character:hero"]["hp"]==0
    backup=create_database_backup()
    assert restore_database_backup(backup)==2
    call("机制 rewind 回溯","restore")
    restored=get_session(sid)
    assert restored["world_state"]==anchor["world_state"]
    assert restored["history"]==anchor["history"] and restored["current_turn"]==anchor["current_turn"]
    assert restored["runtime_metadata"]==anchor["runtime_metadata"]
    assert restored["turn_count"]==anchor["turn_count"]
    assert restored["database_generation"]>anchor["database_generation"]
    assert get_session(other)["world_state"]==other_before
    with get_connection() as db:
        assert db.execute("SELECT COUNT(*) FROM session_turns WHERE session_id=?",(sid,)).fetchone()[0]==anchor["turn_count"]
    call("机制 live-reward 使用","reward",False)
    call("机制 rewind 回溯","restore-again",False)
    call("机制 rewind 锚定","anchor-again",False)
    call("机制 live-reward 使用","new-reward")
    assert get_session(sid)["world_state"].entity_attributes["character:hero"]["money"]==25
    assert restore_database_backup(create_database_backup())==2


def test_no_unreviewed_or_ephemeral_checkpoint_and_forged_anchor(offline):
    world=world_case()
    sid=create_session(world,OPENING)["session_id"]
    endpoint=f"/api/sessions/{sid}/turns"
    def call(text):
        return offline.post(endpoint,json={"player_action":text})
    assert call("机制 missing 锚定").status_code!=200
    assert call("机制 rewind 锚定").status_code==200
    with get_connection() as db:
        db.execute("UPDATE npl3_checkpoints SET fingerprint='bad' WHERE session_id=?",(sid,))
    before=get_session(sid)["world_state"]
    assert call("机制 rewind 回溯").status_code!=200
    assert get_session(sid)["world_state"]==before
