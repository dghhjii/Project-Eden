"""Actual saved U05 evidence: recoverable export/restore rejection, not a solver mock.

A-owned repository/backup regression reuses E's frozen real F5 and HTTP
fixture, and uses only synthetic disposable SQLite files.
"""
import json

import pytest

from app.database import (ContestAuditBackupIntegrityError, create_database_backup,
                          get_connection, get_database_generation)
from app.repositories.contest_audits import read_contest_audit
from app.services.ure_contest_channels import RATE_SCALE
from test_local_npc_behavior import offline
from test_ure_check_audit_storage import edit_backup
from test_ure_contest_api_integration import (client, reviewed_session, options,
                                              accepted_stage, db_snapshot)


def damage_history(conn, sid, fault):
    # Model ordinary storage loss/incomplete history or incompatible format.
    # Never manufacture a valid receipt or modify the accepted world/counters.
    if fault == "missing":
        conn.execute("UPDATE session_turns SET contest_audit_json=NULL, "
                     "contest_audit_action_id=NULL, contest_audit_commitment=NULL "
                     "WHERE session_id=? AND turn_index=1", (sid,))
    elif fault == "partial":
        conn.execute("UPDATE session_turns SET contest_audit_json=NULL "
                     "WHERE session_id=? AND turn_index=1", (sid,))
    else:
        payload, = conn.execute("SELECT contest_audit_json FROM session_turns "
                                "WHERE session_id=? AND turn_index=1", (sid,)).fetchone()
        raw = json.loads(payload)
        raw["body"]["version"] = 999
        conn.execute("UPDATE session_turns SET contest_audit_json=? "
                     "WHERE session_id=? AND turn_index=1",
                     (json.dumps(raw, ensure_ascii=True, sort_keys=True, separators=(",", ":")), sid))


@pytest.mark.parametrize("fault", ["missing", "partial", "unsupported_version"])
def test_actual_u05_history_required_for_export_and_restore(client, monkeypatch, tmp_path, fault):
    sid, detail, config, _ = reviewed_session(client, monkeypatch)
    _, proof = accepted_stage(client, sid, config, options(client, sid), "first",
                              detail["world_state"], minutes=2, outcome="ongoing",
                              progress=(111, 111), carry=(RATE_SCALE // 10, RATE_SCALE // 10))
    backup = client.get("/api/system/backup")
    assert backup.status_code == 200, backup.text
    assert read_contest_audit(sid, 1) == proof
    generation = get_database_generation()
    committed = db_snapshot()

    path = tmp_path / "damaged-contest-backup.db"
    path.write_bytes(backup.content)
    with edit_backup(path) as conn:
        damage_history(conn, sid, fault)
    rejected = client.post("/api/system/restore", content=path.read_bytes(),
                           headers={"Content-Type": "application/vnd.sqlite3"})
    assert rejected.status_code == 422
    assert rejected.json()["detail"] == "备份私有检定证据无效或超出容量限制，已拒绝恢复。"
    assert db_snapshot() == committed
    assert get_database_generation() == generation
    assert read_contest_audit(sid, 1) == proof

    # The same damaged history in the disposable live DB cannot be exported
    # as a recoverable backup. Rejection does not repair or erase any row.
    with get_connection() as conn:
        damage_history(conn, sid, fault)
    damaged = db_snapshot()
    with pytest.raises(ContestAuditBackupIntegrityError, match="Private contest backup history is invalid"):
        create_database_backup()
    denied = client.get("/api/system/backup")
    assert denied.status_code == 409
    assert denied.json()["detail"] == "私有对抗证据无效，未生成可恢复备份。"
    assert "content-disposition" not in denied.headers
    assert proof.digest not in denied.text
    assert db_snapshot() == damaged
    assert get_database_generation() == generation
