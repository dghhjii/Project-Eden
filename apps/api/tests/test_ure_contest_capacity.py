"""Real U05 HTTP capacity guards; no production changes or fake settlement.

The aggregate boundary is reduced to a measured small temporary SQLite
footprint. Per-record checks also exercise the actual 256 KiB ceiling.
"""
import json

from app import database
from app.database import get_connection
from app.repositories.contest_audits import read_contest_audit
from app.services import ure_contest_audit_evidence as codec
from app.services.ure_contest_channels import RATE_SCALE
from test_local_npc_behavior import offline
from test_structured_actions import saved_turn
from test_ure_contest_api_integration import (
    client, reviewed_session, review_draft, edit_plan, options, accepted_stage,
    db_snapshot, private_absent, clock, reject, RULE,
)
from test_world_review_lifecycle import confirm, ok


RECORD_LIMIT = 256 * 1024
DATABASE_LIMIT = 100 * 1024 * 1024
CAPACITY_DETAIL = {
    "code": "audit_backup_capacity",
    "message": "存档容量已达可恢复备份上限，本回合未提交。",
}


def page_bytes():
    with get_connection() as conn:
        return (conn.execute("PRAGMA page_count").fetchone()[0]
                * conn.execute("PRAGMA page_size").fetchone()[0])


def saved_rows(sid):
    with get_connection() as conn:
        session = dict(conn.execute(
            "SELECT * FROM game_sessions WHERE id=?", (sid,)).fetchone())
        turns = [dict(row) for row in conn.execute(
            "SELECT * FROM session_turns WHERE session_id=? ORDER BY turn_index", (sid,))]
    return session, turns


def observe_encoder(monkeypatch):
    """Observe actual successful record sizes and real codec refusal reasons."""
    sizes, errors = [], []
    original = codec.encode_contest_audit

    def observed(*args, **kwargs):
        try:
            payload = original(*args, **kwargs)
        except codec.ContestAuditEvidenceError as error:
            errors.append(str(error))
            raise
        assert payload.isascii()
        sizes.append(len(payload.encode("utf-8")))
        return payload

    monkeypatch.setattr(codec, "encode_contest_audit", observed)
    return sizes, errors


def assert_unchanged(client, sid, detail, snapshot):
    assert db_snapshot() == snapshot
    assert ok(client.get(f"/api/sessions/{sid}")) == detail
    assert db_snapshot() == snapshot


def test_actual_256kib_reviewed_snapshot_omits_contest_option(client, monkeypatch):
    assert codec.MAX_CONTEST_AUDIT_BYTES == RECORD_LIMIT
    draft, proposed, config, compiler = review_draft(client, monkeypatch)
    # A synthetic reviewed ordinary label attribute is initialized through
    # F5 and create_initial_world_state, not installed by private SQL writes.
    # Its value is unrelated to rates, gates or reserved contest counters.
    label = "x" * (96 * 1024)
    proposed["world_bible"]["mechanics"]["attributes"]["capacity_fixture"] = {
        "label": "Synthetic large label", "kind": "label", "default": label,
    }
    pending = ok(edit_plan(client, draft, proposed,
        contest_plan={"version": 1, "config": config, "deployment": None}))
    sid = ok(confirm(client, pending))["session_id"]
    detail = ok(client.get(f"/api/sessions/{sid}"))
    state = detail["world_state"]
    assert state["turn_index"] == detail["turn_count"] == 0
    assert all(values["capacity_fixture"] == label
               for values in state["entity_attributes"].values())
    assert len(json.dumps(state, ensure_ascii=True,
                          separators=(",", ":")).encode("ascii")) > RECORD_LIMIT
    assert page_bytes() < 4 * 1024 * 1024
    before = db_snapshot()
    sizes, errors = observe_encoder(monkeypatch)
    response = client.get(f"/api/sessions/{sid}/action-options")
    private_absent(response)
    pool = response.json()
    assert pool["revision"] == 0
    assert RULE not in {o["selection"]["action_id"] for o in pool["options"]}
    # Not a generic ineligibility: the real settlement/replay reached the
    # unchanged 256 KiB encoder guard and explicitly rejected the record.
    assert sizes == []
    assert errors == ["contest audit evidence exceeds byte limit"]
    assert "capacity_fixture" not in response.text
    assert read_contest_audit(sid, 1) is None
    assert_unchanged(client, sid, detail, before)
    assert len(compiler.calls) == 1


def test_exact_record_byte_boundary_rejects_current_option_then_retries(client, monkeypatch):
    assert codec.MAX_CONTEST_AUDIT_BYTES == RECORD_LIMIT
    sid, detail, config, compiler = reviewed_session(client, monkeypatch)
    sizes, errors = observe_encoder(monkeypatch)
    selection = options(client, sid)
    assert sizes and len(set(sizes)) == 1 and errors == []
    size = sizes[0]
    catalogue, = [o["selection"] for o in ok(client.get(f"/api/sessions/{sid}/action-options?page=0&q={RULE}"))["options"] if o["selection"]["action_id"] == RULE]
    assert catalogue["option_id"] != selection["option_id"]
    assert 1 < size < RECORD_LIMIT
    before = db_snapshot()
    # Test exact inclusive bound and one-byte excess against the genuine
    # canonical record, without replacing its serializer or enlarging a DB.
    monkeypatch.setattr(codec, "MAX_CONTEST_AUDIT_BYTES", size)
    assert options(client, sid) == selection
    monkeypatch.setattr(codec, "MAX_CONTEST_AUDIT_BYTES", size - 1)
    response = client.get(f"/api/sessions/{sid}/action-options")
    private_absent(response)
    assert RULE not in {o["selection"]["action_id"] for o in response.json()["options"]}
    assert errors[-1] == "contest audit evidence exceeds byte limit"
    count = len(errors)
    reject(saved_turn(client, sid, selection, "record-boundary"), code="invalid_action_option")
    assert errors[count:] == ["contest audit evidence exceeds byte limit"]
    count = len(errors)
    reject(saved_turn(client, sid, catalogue, "catalogue-boundary"), code="invalid_action_option")
    assert errors[count:] == ["contest audit evidence exceeds byte limit"]
    assert read_contest_audit(sid, 1) is None
    assert_unchanged(client, sid, detail, before)
    monkeypatch.setattr(codec, "MAX_CONTEST_AUDIT_BYTES", RECORD_LIMIT)
    assert options(client, sid) == selection
    final, audit = accepted_stage(client, sid, config, selection, "record-boundary",
        detail["world_state"], minutes=2, outcome="ongoing", progress=(111, 111),
        carry=(RATE_SCALE // 10, RATE_SCALE // 10))
    _, turns = saved_rows(sid)
    row, = turns
    assert row["request_id"] == "record-boundary"
    assert row["contest_audit_commitment"] == audit.commitment
    assert len(row["contest_audit_json"].encode("utf-8")) <= RECORD_LIMIT
    assert final["turn_index"] == 1 and len(compiler.calls) == 1


def test_real_contest_and_ordinary_capacity_rollback_preserve_evidence(client, monkeypatch):
    assert database.MAX_DATABASE_BACKUP_BYTES == DATABASE_LIMIT
    sid, detail, config, compiler = reviewed_session(client, monkeypatch)
    selection = options(client, sid)
    original = detail["world_state"]
    before = db_snapshot()
    session_before, turns = saved_rows(sid)
    assert turns == []
    size = page_bytes()
    assert 0 < size < 4 * 1024 * 1024
    # Initial fixture has no audit. Lower the envelope below its measured
    # page footprint; first actual U05 insertion activates the guard at
    # transaction exit. No oversized allocations or fabricated page count.
    monkeypatch.setattr(database, "MAX_DATABASE_BACKUP_BYTES", size - 1)
    assert options(client, sid) == selection
    failed = saved_turn(client, sid, selection, "db-capacity")
    assert failed.status_code == 409 and failed.json()["detail"] == CAPACITY_DETAIL
    assert read_contest_audit(sid, 1) is None
    assert saved_rows(sid) == (session_before, [])
    assert page_bytes() == size
    assert_unchanged(client, sid, detail, before)

    monkeypatch.setattr(database, "MAX_DATABASE_BACKUP_BYTES", DATABASE_LIMIT)
    first, audit = accepted_stage(client, sid, config, selection, "db-capacity",
        original, minutes=2, outcome="ongoing", progress=(111, 111),
        carry=(RATE_SCALE // 10, RATE_SCALE // 10))
    session_first, first_turns = saved_rows(sid)
    first_row, = first_turns
    assert first_row["request_id"] == "db-capacity"
    assert first_row["contest_audit_commitment"] == audit.commitment
    assert 0 < len(first_row["contest_audit_json"].encode("utf-8")) <= RECORD_LIMIT
    assert session_first["runtime_metadata_json"] == session_before["runtime_metadata_json"]
    first_detail = ok(client.get(f"/api/sessions/{sid}"))
    pool = ok(client.get(f"/api/sessions/{sid}/action-options"))
    ordinary, = [o["selection"] for o in pool["options"]
                 if o["selection"]["action_id"] == "stow"]
    assert ordinary["revision"] == 1
    committed = db_snapshot()
    size = page_bytes()
    assert 0 < size < 4 * 1024 * 1024
    # Even a non-contest action must not prune committed private history
    # merely to fit a new write in the database envelope.
    monkeypatch.setattr(database, "MAX_DATABASE_BACKUP_BYTES", size - 1)
    failed = saved_turn(client, sid, ordinary, "ordinary-capacity")
    assert failed.status_code == 409 and failed.json()["detail"] == CAPACITY_DETAIL
    assert saved_rows(sid) == (session_first, first_turns)
    assert read_contest_audit(sid, 1) == audit
    assert read_contest_audit(sid, 2) is None
    assert page_bytes() == size
    assert_unchanged(client, sid, first_detail, committed)

    monkeypatch.setattr(database, "MAX_DATABASE_BACKUP_BYTES", DATABASE_LIMIT)
    response = saved_turn(client, sid, ordinary, "ordinary-capacity")
    result = ok(response)
    final = result["world_state"]
    assert result["turn_index"] == final["turn_index"] == 2
    assert clock(final) - clock(first) == 1
    expected = json.loads(json.dumps(first["entity_attributes"]))
    assert expected["character:lyra"]["gear_slot"] == "tool"
    expected["character:lyra"]["gear_slot"] = "none"
    assert final["entity_attributes"] == expected
    _, final_turns = saved_rows(sid)
    assert len(final_turns) == 2 and final_turns[0] == first_row
    assert final_turns[1]["request_id"] == "ordinary-capacity"
    assert all(final_turns[1][key] is None for key in
               ("contest_audit_json", "contest_audit_action_id", "contest_audit_commitment"))
    assert read_contest_audit(sid, 1) == audit
    assert read_contest_audit(sid, 2) is None
    private_absent(response, audit)
    assert final["model_usage_total_calls"] == original["model_usage_total_calls"]
    assert final["total_estimated_cost_usd"] == original["total_estimated_cost_usd"]
    assert len(compiler.calls) == 1
    after = db_snapshot()
    reject(saved_turn(client, sid, ordinary, "ordinary-capacity"), code="request_already_committed")
    assert db_snapshot() == after
