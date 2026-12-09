import pytest
from app.repositories.sessions import create_session,get_session,append_turn
from app.services.state_engine import create_initial_world_state
from app.services.state_transition import StateTransitionService
from app.schemas import StateDelta
from test_urs_rights import world_case
from test_oae_operations import OPENING
from test_local_npc_behavior import offline


def test_snapshot_independent_and_history(offline):
    world=world_case()
    original=create_session(world,OPENING,source_text="第一章\n合成原文测试。",source_name="synthetic.txt")["session_id"]
    before=get_session(original)
    first=StateTransitionService.apply_with_outcome(world,before["world_state"],StateDelta(time_advance_minutes=15),1)
    assert first.status=="accepted"
    assert append_turn(original,"first",OPENING,["first"],first.state,0)==1
    original_before=get_session(original)
    history=offline.get(f"/api/sessions/{original}/history?limit=1")
    assert history.status_code==200,history.text
    assert history.json()["entries"][0]["action"]=="first"
    assert history.json()["revision"]==1
    renamed=offline.patch(f"/api/sessions/{original}/title",json={"title":"原始存档"})
    assert renamed.status_code==200,renamed.text
    stale=offline.post(f"/api/sessions/{original}/snapshot",json={"title":"旧版本","expected_revision":0})
    assert stale.status_code==409
    copied=offline.post(f"/api/sessions/{original}/snapshot",json={"title":"独立副本","expected_revision":1})
    assert copied.status_code==200,copied.text
    fork=copied.json()["session_id"]
    assert fork!=original
    clone=get_session(fork)
    assert clone["world_state"]==original_before["world_state"]
    assert clone["runtime_metadata"]==original_before["runtime_metadata"]
    assert clone["history"]==["first"]
    assert clone["source_index"]==original_before["source_index"]
    assert get_session(original)["title"]=="原始存档"
    result=offline.post(f"/api/sessions/{fork}/turns",json={"player_action":"界面行动 1 等待 20","request_id":"fork-wait"})
    assert result.status_code==200,result.text
    assert get_session(fork)["turn_count"]==2
    assert get_session(original)["turn_count"]==1
    assert get_session(original)["world_state"]==original_before["world_state"]


def test_history_pagination_and_missing(offline):
    world=world_case()
    sid=create_session(world,OPENING)["session_id"]
    for index in range(1,4):
        before=get_session(sid)
        candidate=StateTransitionService.apply_with_outcome(world,before["world_state"],StateDelta(time_advance_minutes=1),index)
        assert candidate.status=="accepted"
        assert append_turn(sid,str(index),OPENING,[str(index)],candidate.state,index-1)==index
    a=offline.get(f"/api/sessions/{sid}/history?limit=2").json()
    assert [x["turn_index"] for x in a["entries"]]==[3,2] and a["next_before"]==2
    b=offline.get(f"/api/sessions/{sid}/history?limit=2&before=2").json()
    assert [x["turn_index"] for x in b["entries"]]==[1] and b["next_before"] is None
    assert get_session(sid)["turn_count"]==3
    assert offline.get("/api/sessions/missing/history").status_code==404


def test_fork_database_backup_and_restore(offline):
    from app.database import create_database_backup,restore_database_backup
    world=world_case()
    source=create_session(world,OPENING)["session_id"]
    for index in range(1,3):
        original=get_session(source)
        candidate=StateTransitionService.apply_with_outcome(world,original["world_state"],StateDelta(time_advance_minutes=1),index)
        assert candidate.status=="accepted"
        assert append_turn(source,str(index),OPENING,[str(index)],candidate.state,index-1)==index
    response=offline.post(f"/api/sessions/{source}/snapshot",json={"title":"副本","expected_revision":2})
    assert response.status_code==200,response.text
    new=response.json()["session_id"]
    original=get_session(source)
    copied=get_session(new)
    assert original["world_state"]==copied["world_state"]
    backup=create_database_backup()
    assert backup.startswith(b"SQLite format 3")
    restore_database_backup(backup)
    assert get_session(new)["world_state"]==copied["world_state"]
    assert get_session(source)["world_state"]==original["world_state"]
    assert offline.delete(f"/api/sessions/{new}").status_code==200
    assert get_session(source)["world_state"]==original["world_state"]


def test_snapshot_refuses_real_rewind_anchor_without_mutation(offline):
    from test_npl3_checkpoints import world_case as checkpoint_world
    from app.database import get_connection
    world=checkpoint_world()
    sid=create_session(world,OPENING)["session_id"]
    anchor=offline.post(f"/api/sessions/{sid}/turns",json={"player_action":"机制 rewind 锚定","request_id":"ui-anchor"})
    assert anchor.status_code==200,anchor.text
    before=get_session(sid)
    with get_connection(read_only=True) as con:
        evidence=[tuple(r) for r in con.execute("SELECT * FROM npl3_checkpoints WHERE session_id=?",(sid,))]
    result=offline.post(f"/api/sessions/{sid}/snapshot",json={"title":"禁止复制","expected_revision":before["turn_count"]})
    assert result.status_code==409,result.text
    assert "时间回溯" in result.json()["detail"]
    assert get_session(sid)["world_state"]==before["world_state"]
    with get_connection(read_only=True) as con:
        assert [tuple(r) for r in con.execute("SELECT * FROM npl3_checkpoints WHERE session_id=?",(sid,))]==evidence
        assert con.execute("SELECT COUNT(*) FROM game_sessions").fetchone()[0]==1
