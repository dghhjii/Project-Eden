"""W3: actual HTTP and temp SQLite; no provider transport or real saves."""
from app.database import create_database_backup, get_connection, restore_database_backup
from app.repositories.sessions import create_session, get_session
from test_f6_exit_matrix import NEUTRAL
from test_local_npc_behavior import offline
from test_structured_actions import world_fixture, saved_options, choose, saved_turn


def setup_saved(client):
    world=world_fixture(resource="energy",label="精力",consumer="消耗精力")
    sid=create_session(world,NEUTRAL)["session_id"]
    other=create_session(world,NEUTRAL)["session_id"]
    selection=choose(saved_options(client,sid))
    reply=saved_turn(client,sid,selection,request_id="pre-upgrade-deplete")
    assert reply.status_code==200,reply.text
    return sid,other


def snapshot(sid):
    with get_connection(read_only=True) as con:
        save=dict(con.execute("SELECT * FROM game_sessions WHERE id=?",(sid,)).fetchone())
        turns=[tuple(x) for x in con.execute("SELECT * FROM session_turns WHERE session_id=? ORDER BY turn_index",(sid,))]
        return save,turns


def test_opt_in_upgrade_preserves_history_and_requires_actual_next_action(offline):
    sid,other=setup_saved(offline)
    root=f"/api/sessions/{sid}/legacy-recovery"
    before,turns=snapshot(sid)
    sibling=snapshot(other)
    initial=get_session(sid)
    from app.services.model_attempts import account_balance, preserve_account_floor
    preserve_account_floor("saved",sid,.025,0)
    account_before=account_balance("saved",sid,0)
    probe=offline.post(root+"/preview",json={})
    assert probe.status_code==200,probe.text
    assert snapshot(sid)==(before,turns)
    data=probe.json()
    assert data["action"]["action_id"]=="wcr_recover_energy" and not data["writes_gameplay_state"]
    body={"revision_id":data["revision_id"],"confirmed":True}
    assert offline.post(root+"/confirm",json={**body,"confirmed":False}).status_code==409
    assert offline.post(f"/api/sessions/{other}/legacy-recovery/confirm",json=body).status_code==409
    assert snapshot(sid)==(before,turns)
    result=offline.post(root+"/confirm",json=body)
    assert result.status_code==200,result.text
    after,retained=snapshot(sid)
    assert after["world_id"]!=before["world_id"]
    assert {**after,"world_id":before["world_id"]}==before
    assert retained==turns and snapshot(other)==sibling
    assert account_balance("saved",sid,0)==account_before
    assert get_session(sid)["world"].id==initial["world"].id
    assert offline.post(root+"/confirm",json=body).status_code==409
    assert offline.post(root+"/preview",json={}).status_code==409
    option=choose(saved_options(offline,sid),key="wcr_recover_energy")
    rested=saved_turn(offline,sid,option,request_id="upgrade-rest")
    assert rested.status_code==200,rested.text
    state=get_session(sid)["world_state"]
    assert state.turn_index==2 and state.entity_attributes["character:hero"]["energy"]==5
    restore_database_backup(create_database_backup())
    assert get_session(sid)["world_state"]==state
    assert snapshot(other)==sibling
    assert saved_turn(offline,sid,option,request_id="upgrade-rest").json()["detail"]["code"]=="request_already_committed"


def test_legacy_upgrade_rejects_stale_draft_and_missing_sql_proof(offline):
    from app.repositories.ui_save_slots import snapshot as copy_save, SlotConflict
    import pytest
    sid,_=setup_saved(offline)
    root=f"/api/sessions/{sid}/legacy-recovery"
    data=offline.post(root+"/preview",json={}).json()
    body={"revision_id":data["revision_id"],"confirmed":True}
    assert offline.post(f"/api/sessions/{sid}/turns",json={"player_action":"等待15分钟","request_id":"advance"}).status_code==200
    assert offline.post(root+"/confirm",json=body).status_code==409
    data=offline.post(root+"/preview",json={}).json()
    body["revision_id"]=data["revision_id"]
    assert offline.post(root+"/confirm",json=body).status_code==200
    with pytest.raises(SlotConflict,match="升级凭证"):
        copy_save(sid,"copy",2)
    with get_connection() as con:
        con.execute("DELETE FROM legacy_recovery_upgrades WHERE session_id=?",(sid,))
    with pytest.raises(ValueError,match="missing legacy upgrade proof"):
        get_session(sid,read_only=True)
    with pytest.raises(ValueError,match="旧档升级凭证"):
        create_database_backup()
    assert offline.get("/api/system/backup").status_code==409



def test_insert_fault_rolls_back_new_world_and_preserves_review_offer(offline):
    import sqlite3
    import pytest
    from app.services import legacy_recovery_review as recovery
    sid,_=setup_saved(offline)
    initial=snapshot(sid)
    root=f"/api/sessions/{sid}/legacy-recovery"
    draft=offline.post(root+"/preview",json={}).json()
    args=recovery.ConfirmUpgrade(revision_id=draft["revision_id"],confirmed=True)
    with get_connection() as con:
        count=con.execute("SELECT COUNT(*) FROM worlds").fetchone()[0]
        con.execute("CREATE TRIGGER test_upgrade_failure BEFORE INSERT ON legacy_recovery_upgrades "
                    "BEGIN SELECT RAISE(ABORT, 'synthetic storage fault'); END")
    with pytest.raises(sqlite3.IntegrityError):
        recovery.confirm(sid,args)
    assert snapshot(sid)==initial
    with get_connection() as con:
        assert con.execute("SELECT COUNT(*) FROM worlds").fetchone()[0]==count
        con.execute("DROP TRIGGER test_upgrade_failure")
    assert recovery.confirm(sid,args)["status"]=="confirmed"


def test_legacy_upgrade_rejects_corrupted_backup_before_replacing_live_save(offline, tmp_path):
    import sqlite3
    import pytest
    sid,_=setup_saved(offline)
    root=f"/api/sessions/{sid}/legacy-recovery"
    draft=offline.post(root+"/preview",json={}).json()
    assert offline.post(root+"/confirm",json={"revision_id":draft["revision_id"],"confirmed":True}).status_code==200
    before=snapshot(sid)
    corrupt=tmp_path/"mismatched-upgrade.sqlite3"
    corrupt.write_bytes(create_database_backup())
    with sqlite3.connect(corrupt) as con:
        con.execute("PRAGMA journal_mode = DELETE")
        con.execute("DELETE FROM legacy_recovery_upgrades WHERE session_id=?",(sid,))
    with pytest.raises(ValueError,match="升级凭证"):
        restore_database_backup(corrupt.read_bytes())
    assert snapshot(sid)==before



def test_legacy_upgrade_declines_malformed_runtime_and_half_written_audit(offline):
    sid,_=setup_saved(offline)
    root=f"/api/sessions/{sid}/legacy-recovery"
    initial,_=snapshot(sid)
    with get_connection() as con:
        con.execute("UPDATE game_sessions SET runtime_metadata_json=? WHERE id=?",("{}",sid))
    assert offline.post(root+"/preview",json={}).status_code==409
    with get_connection() as con:
        con.execute("UPDATE game_sessions SET runtime_metadata_json=? WHERE id=?",
                    (initial["runtime_metadata_json"],sid))
        con.execute("UPDATE session_turns SET graded_audit_action_id=? WHERE session_id=?",("incomplete",sid))
    assert offline.post(root+"/preview",json={}).status_code==409


def test_legacy_upgrade_proof_read_does_not_reinvoke_current_generator(offline,monkeypatch):
    from app.services import wcr_construction
    sid,_=setup_saved(offline)
    root=f"/api/sessions/{sid}/legacy-recovery"
    draft=offline.post(root+"/preview",json={}).json()
    assert offline.post(root+"/confirm",json={"revision_id":draft["revision_id"],"confirmed":True}).status_code==200
    def incompatible(*args,**kwargs):
        raise AssertionError("the current generator is not the v15 wire verifier")
    monkeypatch.setattr(wcr_construction,"recovery_candidates",incompatible)
    assert offline.get(f"/api/sessions/{sid}").status_code==200
    assert restore_database_backup(create_database_backup())==2



def test_only_latest_review_offer_and_non_object_world_fail_closed(offline):
    sid,_=setup_saved(offline)
    root=f"/api/sessions/{sid}/legacy-recovery"
    first=offline.post(root+"/preview",json={}).json()
    latest=offline.post(root+"/preview",json={}).json()
    assert offline.post(root+"/confirm",json={"revision_id":first["revision_id"],"confirmed":True}).status_code==409
    assert offline.post(root+"/confirm",json={"revision_id":latest["revision_id"],"confirmed":True}).status_code==200
    with get_connection() as con:
        con.execute("UPDATE worlds SET world_json='[]' WHERE id=(SELECT world_id FROM game_sessions WHERE id=?)",(sid,))
    assert offline.get(f"/api/sessions/{sid}").status_code==409
    assert offline.get("/api/system/backup").status_code==409
