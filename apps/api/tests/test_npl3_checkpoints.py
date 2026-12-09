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


def test_rewind_preserves_billed_calls_original_commitment_and_replayed_turn_ids(offline):
    from app.repositories.sessions import append_turn
    from app.repositories.npl3_checkpoints import execute
    from app.services.usage_tracking import append_runtime_usage
    from app.services.state_transition import StateTransitionService
    from app.compat.legacy_runtime import project_runtime_metadata_to_legacy_state
    from app.schemas import StateDelta

    world=world_case()
    world.world_bible.entities.append(EntityDefinition(ref=EntityRef(kind=KIND,id="alternate"),name="备用锚点",
        provenance=EntityProvenance(note="Synthetic reviewed alternate rewind policy"),
        components={CONFIG:ComponentInstance(type_id=CONFIG,data={"owner_id":"hero","max_turn_distance":8})}))
    sid=create_session(world,OPENING)["session_id"]

    def advance(*,bill=False):
        old=get_session(sid)
        index=old["turn_count"]+1
        transition=StateTransitionService.apply_with_outcome(world,old["world_state"],
            StateDelta(time_advance_minutes=15),index,player_action="等待")
        assert transition.status=="accepted",transition.warnings
        runtime=old["runtime_metadata"].model_copy(deep=True)
        if bill:
            runtime.budget.enabled=True
            runtime.budget.limit_usd=1.0
            if runtime.budget.tracking_started_turn is None:
                runtime.budget.tracking_started_turn=index
            append_runtime_usage(runtime,turn_index=index,provider="primary",task_type="story_turn",
                model="synthetic",usage=None,estimated_cost_usd=.125)
            append_runtime_usage(runtime,turn_index=index,provider="jev",task_type="action_routing",
                model="synthetic",usage=None)
        assert append_turn(sid,"等待",OPENING,old["history"]+["等待"],transition.state,
            old["turn_count"],runtime_metadata=runtime,
            expected_runtime_metadata=old["runtime_metadata"])==index
        return get_session(sid)

    anchor=advance()
    execute(sid,"rewind","锚定",request_id="fee-anchor")
    execute(sid,"alternate","锚定",request_id="fee-alt-anchor")
    with get_connection() as db:
        original=db.execute("SELECT accepted_state_commitment FROM session_turns WHERE session_id=? AND turn_index=1",(sid,)).fetchone()[0]
    advance()
    billed=advance(bill=True)
    assert billed["runtime_metadata"].total_calls==2
    assert billed["runtime_metadata"].budget.spent_usd==.125
    assert billed["runtime_metadata"].budget.tracking_started_turn==3
    restored=execute(sid,"rewind","回溯",request_id="fee-rewind")
    runtime=restored["runtime_metadata"]
    assert restored["turn_count"]==1
    assert runtime.total_calls==2 and runtime.unpriced_calls==1
    assert runtime.total_estimated_cost_usd==.125 and runtime.budget.spent_usd==.125
    assert runtime.budget.unpriced_calls==1 and runtime.budget.tracking_started_turn==2
    assert runtime.usage_ledger==billed["runtime_metadata"].usage_ledger
    assert restored["world_state"]==project_runtime_metadata_to_legacy_state(anchor["world_state"],runtime)
    with get_connection() as db:
        assert db.execute("SELECT accepted_state_commitment FROM session_turns WHERE session_id=? AND turn_index=1",(sid,)).fetchone()[0]==original
        assert db.execute("SELECT COUNT(*) FROM npl3_rewind_runtime WHERE session_id=?",(sid,)).fetchone()[0]==1
        assert db.execute("SELECT snapshot_json FROM npl3_checkpoints WHERE session_id=? AND policy_id='alternate'",(sid,)).fetchone()[0] is None
        from app.repositories.composition_audits import _baseline_commitment
        from app.services.turn_state_commitment import build_state_commitment
        assert _baseline_commitment(db,sid,2,restored["world_state"])==build_state_commitment(world.id,sid,1,restored["world_state"])
        assert _baseline_commitment(db,sid,2,restored["world_state"])!=original
    assert restore_database_backup(create_database_backup())==1
    advance(bill=True)
    repeated=advance(bill=True)["runtime_metadata"]
    assert repeated.total_calls==6 and repeated.total_estimated_cost_usd==.375
    assert repeated.budget.spent_usd==.375 and repeated.budget.unpriced_calls==3
    assert len({entry.id for entry in repeated.usage_ledger})==6
    assert restore_database_backup(create_database_backup())==1


def test_rewind_panel_and_response_preserve_exact_history_and_limits(offline):
    world=world_case()
    sid=create_session(world,OPENING)["session_id"]
    endpoint=f"/api/sessions/{sid}"
    def panel():
        response=offline.get(endpoint+"/mechanisms")
        assert response.status_code==200,response.text
        return response.json()["rewinds"][0]
    def call(action):
        response=offline.post(endpoint+"/turns",json={"player_action":action})
        assert response.status_code==200,response.text
        return response.json()
    view=panel()
    assert view["anchor_turn"] is None and view["remaining"]==1 and view["commands"]==["锚定"]
    call(configuration("reward",bundle(effects=[credit("money",5)])))
    before=get_session(sid)
    anchored=call("机制 rewind 锚定")
    assert anchored["rewind_history"]==before["history"]
    assert panel()["anchor_turn"]==before["turn_count"]
    assert panel()["commands"]==["锚定"]
    call("机制 live-reward 使用")
    assert panel()["commands"]==["锚定","回溯"]
    restored=call("机制 rewind 回溯")
    assert restored["rewind_history"]==before["history"]
    assert restored["world_state"]==before["world_state"].model_dump(mode="json")
    assert get_session(sid)["history"]==before["history"]
    assert panel()["remaining"]==0 and panel()["anchor_turn"] is None and panel()["commands"]==[]
    response=offline.post("/api/game/mechanisms",json={"world":world.model_dump(mode="json")})
    assert response.status_code==200,response.text
    assert response.json()["rewinds"]==[]
