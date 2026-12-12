"""Real saved API/F3/SQLite historical replay and privacy/rollback regression."""
import json
import sqlite3
from contextlib import closing, contextmanager

import pytest
from fastapi.testclient import TestClient

from app import main as main_module
from app.database import (CURRENT_SCHEMA_VERSION, create_database_backup, get_connection,
                          get_database_generation, restore_database_backup)
from app.repositories.graded_audits import read_graded_audit
from app.repositories.sessions import get_session
from test_ure_check_settlement import graded_world, event_grade
from test_structured_actions import (contest_saved_fixture, saved_options, ephemeral_options,
                                     choose, saved_turn, ephemeral_turn, assert_session_unchanged)
from test_director_opportunities import configure_api
from test_local_npc_behavior import offline


@contextmanager
def edit_backup(path):
    # SQLite backup inherits the WAL header. Mutate the single file that
    # restore actually reads, not a sidecar WAL still held by a connection.
    before = path.read_bytes()
    with closing(sqlite3.connect(path)) as conn:
        assert conn.execute("PRAGMA journal_mode=DELETE").fetchone()[0] == "delete"
        with conn:
            yield conn
    assert path.read_bytes() != before


def rows(sid):
    with get_connection() as connection:
        return [tuple(row) for row in connection.execute(
            "SELECT turn_index,graded_audit_json,graded_audit_action_id,graded_audit_commitment "
            "FROM session_turns WHERE session_id=? ORDER BY turn_index", (sid,))]


def private_fields_absent(raw):
    for key in ('"graded_audit_json"', '"graded_audit_action_id"',
                '"graded_audit_commitment"', '"before_attributes"', '"after_attributes"',
                '"graded_audits"'):
        assert key not in raw


def run_check(client, sid, request_id):
    option = choose(saved_options(client, sid), "practice")
    result = saved_turn(client, sid, option, request_id)
    assert result.status_code == 200, result.text
    private_fields_absent(result.text)
    return result.json()


def test_persisted_historical_replay_after_ordinary_continuation_and_restore(offline, monkeypatch):
    world = graded_world(mode="stochastic")
    sid, original = contest_saved_fixture(world)
    fake, _ = configure_api(monkeypatch, {"time_advance_minutes": 0})
    option = choose(saved_options(offline, sid), "practice")
    assert rows(sid) == []
    a = saved_turn(offline, sid, option, "audit-first")
    assert a.status_code == 200, a.text
    private_fields_absent(a.text)
    first = a.json()["world_state"]
    # No spy, original backup or in-memory receipt required by the consumer.
    audit = read_graded_audit(sid, 1)
    assert audit is not None
    assert dict(audit.before_attributes) == original["entity_attributes"]["character:lyra"]
    assert dict(audit.after_attributes) == first["entity_attributes"]["character:lyra"]
    assert audit.receipt.receipt.sample is not None
    assert first["minute_of_day"] == original["minute_of_day"] + audit.minutes
    assert rows(sid)[0][2:] == (audit.action_id, audit.receipt.commitment)
    assert saved_turn(offline, sid, option, "audit-first").status_code == 409
    assert len(rows(sid)) == 1

    # Ordinary narrative receives no private record, even after a prior check.
    complete = fake.complete
    observed = []
    async def inspect_prompt(messages, **kwargs):
        for message in messages:
            private_fields_absent(message["content"])
        observed.append(True)
        return await complete(messages, **kwargs)
    monkeypatch.setattr(fake, "complete", inspect_prompt)
    plain = offline.post(f"/api/sessions/{sid}/turns", json={
        "player_action": "我想与在场同伴谈谈近况", "request_id": "ordinary-after"})
    assert plain.status_code == 200, plain.text
    assert observed
    private_fields_absent(plain.text)
    assert rows(sid)[1] == (2, None, None, None)
    assert read_graded_audit(sid, 2) is None

    second = run_check(offline, sid, "audit-second")
    assert second["world_state"]["turn_index"] == 3
    # Post-turn backup only; all prior live state is already overwritten.
    after = create_database_backup()
    run_check(offline, sid, "audit-third")
    assert restore_database_backup(after) == 1
    with TestClient(main_module.app) as reopened:
        detail = reopened.get(f"/api/sessions/{sid}")
        assert detail.status_code == 200, detail.text
        private_fields_absent(detail.text)
        options = reopened.get(f"/api/sessions/{sid}/action-options")
        assert options.status_code == 200
        private_fields_absent(options.text)
        persisted = read_graded_audit(sid, 1)
        assert persisted.receipt == audit.receipt
        assert dict(persisted.before_attributes) == dict(audit.before_attributes)
        assert dict(persisted.after_attributes) == dict(audit.after_attributes)
        assert read_graded_audit(sid, 3) is not None
        assert read_graded_audit(sid, 4) is None
        assert get_session(sid)["turn_count"] == 3
        # Ephemeral check has no stored history row.
        current = get_session(sid)["world_state"].model_dump(mode="json")
        temp = choose(ephemeral_options(reopened, world, current), "practice")
        stored = rows(sid)
        ep = ephemeral_turn(reopened, world, current, temp)
        assert ep.status_code == 200, ep.text
        private_fields_absent(ep.text)
        assert rows(sid) == stored


@pytest.mark.parametrize("fault", ["payload", "missing", "wrong_action", "commitment", "oversize", "all_null", "copied_turn", "event_location"])
def test_corrupt_private_audit_backup_cannot_replace_live_database(offline, monkeypatch, tmp_path, fault):
    world = graded_world()
    sid, _ = contest_saved_fixture(world)
    configure_api(monkeypatch, {"time_advance_minutes": 0})
    run_check(offline, sid, "first")
    run_check(offline, sid, "second")
    before = get_session(sid)
    expected = rows(sid)
    generation = get_database_generation()
    path = tmp_path / "corrupt-backup.db"
    path.write_bytes(create_database_backup())
    with edit_backup(path) as conn:
        if fault == "all_null":
            conn.execute("UPDATE session_turns SET graded_audit_json=NULL, graded_audit_action_id=NULL,"
                         "graded_audit_commitment=NULL WHERE session_id=? AND turn_index=1", (sid,))
        elif fault == "event_location":
            raw = json.loads(conn.execute("SELECT world_state_json FROM game_sessions WHERE id=?", (sid,)).fetchone()[0])
            event = next(e for e in raw["events"] if e["id"] == expected[0][2])
            locations = [loc.id for loc in world.world_bible.locations if loc.id != event["location_id"]]
            assert locations
            event["location_id"] = locations[0]
            conn.execute("UPDATE game_sessions SET world_state_json=? WHERE id=?", (json.dumps(raw), sid))
        elif fault == "copied_turn":
            conn.execute("UPDATE session_turns SET graded_audit_json=?,graded_audit_action_id=?,"
                         "graded_audit_commitment=? WHERE session_id=? AND turn_index=1", (*expected[1][1:], sid))
        else:
            col, value = {"payload": ("graded_audit_json", "{}"), "missing": ("graded_audit_json", None),
                          "wrong_action": ("graded_audit_action_id", "forged"),
                          "commitment": ("graded_audit_commitment", "0"*64),
                          "oversize": ("graded_audit_json", "x"*(256*1024+1))}[fault]
            conn.execute(f"UPDATE session_turns SET {col}=? WHERE session_id=? AND turn_index=1", (value, sid))
    with pytest.raises(ValueError):
        restore_database_backup(path.read_bytes())
    assert get_database_generation() == generation
    assert_session_unchanged(sid, before)
    assert rows(sid) == expected


def test_atomic_rollback_at_actual_sql_turn_insert(offline, monkeypatch):
    world = graded_world()
    sid, _ = contest_saved_fixture(world)
    configure_api(monkeypatch, {"time_advance_minutes": 0})
    before = get_session(sid)
    option = choose(saved_options(offline, sid), "practice")
    # Real SQLite fault after the current snapshot UPDATE, before turn commit.
    with get_connection() as conn:
        conn.execute("CREATE TRIGGER reject_audit BEFORE INSERT ON session_turns "
                     "WHEN NEW.graded_audit_json IS NOT NULL BEGIN "
                     "SELECT RAISE(ABORT, 'synthetic audit insert failure'); END")
    rejected=saved_turn(offline,sid,option,"retry")
    assert rejected.status_code==500 and "存档数据库" in rejected.json()["detail"]
    assert_session_unchanged(sid, before)
    assert rows(sid) == []
    with get_connection() as conn:
        conn.execute("DROP TRIGGER reject_audit")
    result = saved_turn(offline, sid, option, "retry")
    assert result.status_code == 200, result.text
    assert read_graded_audit(sid, 1) is not None


def test_v6_backup_migrates_only_private_nullable_columns(offline, monkeypatch, tmp_path):
    from test_mixed_attributes import layered_world
    world = layered_world()
    sid, _ = contest_saved_fixture(world)
    configure_api(monkeypatch, {"time_advance_minutes": 0})
    result = saved_turn(offline, sid, choose(saved_options(offline, sid), "stow"), "legacy")
    assert result.status_code == 200, result.text
    assert rows(sid) == [(1, None, None, None)]
    before = get_session(sid)
    path = tmp_path / "version6.db"
    path.write_bytes(create_database_backup())
    with edit_backup(path) as conn:
        for name in ("graded_audit_json", "graded_audit_action_id", "graded_audit_commitment",
                     "contest_audit_json", "contest_audit_action_id", "contest_audit_commitment",
                     "composition_audit_json", "composition_audit_action_id",
                     "composition_audit_commitment",
                     "accepted_state_commitment"):
            conn.execute(f"ALTER TABLE session_turns DROP COLUMN {name}")
        conn.execute("PRAGMA user_version=6")
    assert restore_database_backup(path.read_bytes()) == 1
    with get_connection() as conn:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == CURRENT_SCHEMA_VERSION
    assert_session_unchanged(sid, before)
    assert rows(sid) == [(1, None, None, None)]
    assert read_graded_audit(sid, 1) is None



def test_capacity_rejects_first_audit_before_commit_without_pruning(offline, monkeypatch):
    from app import database
    world = graded_world()
    sid, _ = contest_saved_fixture(world)
    configure_api(monkeypatch, {"time_advance_minutes": 0})
    before = get_session(sid)
    # Exercise the real transaction/aggregate SQLite size policy with a tiny
    # test-only cap; do not allocate a 100MB synthetic database.
    with get_connection() as conn:
        size = conn.execute("PRAGMA page_count").fetchone()[0] * conn.execute("PRAGMA page_size").fetchone()[0]
    option = choose(saved_options(offline, sid), "practice")
    monkeypatch.setattr(database, "MAX_DATABASE_BACKUP_BYTES", size - 1)
    failed = saved_turn(offline, sid, option, "capacity")
    assert failed.status_code == 409, failed.text
    assert failed.json()["detail"]["code"] == "audit_backup_capacity"
    assert_session_unchanged(sid, before)
    assert rows(sid) == []
    monkeypatch.setattr(database, "MAX_DATABASE_BACKUP_BYTES", 100*1024*1024)
    assert saved_turn(offline, sid, option, "capacity").status_code == 200
    stored = rows(sid)
    assert read_graded_audit(sid, 1) is not None
    # All subsequent writes in this database count, including other saves and
    # ordinary narrative; do not evict earlier proof to fit a new record.
    with get_connection() as conn:
        size = conn.execute("PRAGMA page_count").fetchone()[0] * conn.execute("PRAGMA page_size").fetchone()[0]
    before = get_session(sid)
    monkeypatch.setattr(database, "MAX_DATABASE_BACKUP_BYTES", size - 1)
    plain = offline.post(f"/api/sessions/{sid}/turns", json={
        "player_action": f"界面行动 {get_session(sid)['turn_count']} 等待 15", "request_id": "capacity-ordinary"})
    assert plain.status_code == 409
    assert plain.json()["detail"]["code"] == "audit_backup_capacity"
    assert_session_unchanged(sid, before)
    assert rows(sid) == stored


def test_restore_endpoint_redacts_invalid_private_codec_input(offline, monkeypatch, tmp_path):
    world = graded_world()
    sid, _ = contest_saved_fixture(world)
    configure_api(monkeypatch, {"time_advance_minutes": 0})
    run_check(offline, sid, "private")
    path = tmp_path / "bad-private.db"
    path.write_bytes(create_database_backup())
    secret = "PRIVATE_SYNTHETIC_AUDIT_SENTINEL"
    with edit_backup(path) as conn:
        conn.execute("UPDATE session_turns SET graded_audit_json=? WHERE session_id=?",
                     (json.dumps({"private": secret}), sid))
    response = offline.post("/api/system/restore", content=path.read_bytes())
    assert response.status_code == 422
    assert secret not in response.text
    private_fields_absent(response.text)
    assert read_graded_audit(sid, 1) is not None


def test_v7_ddl_failure_is_atomic(offline, tmp_path):
    from app.database import _ensure_schema
    with get_connection():
        pass
    path = tmp_path / "migration-fault.db"
    path.write_bytes(create_database_backup())
    with edit_backup(path) as conn:
        for name in ("graded_audit_json", "graded_audit_action_id", "graded_audit_commitment",
                     "contest_audit_json", "contest_audit_action_id", "contest_audit_commitment",
                     "composition_audit_json", "composition_audit_action_id",
                     "composition_audit_commitment",
                     "accepted_state_commitment"):
            conn.execute(f"ALTER TABLE session_turns DROP COLUMN {name}")
        conn.execute("PRAGMA user_version=6")
    with edit_backup(path) as conn:
        alters = []
        def authorizer(action, arg1, arg2, dbname, trigger):
            if action == sqlite3.SQLITE_ALTER_TABLE:
                alters.append((arg1, arg2))
                if len(alters) == 2:
                    return sqlite3.SQLITE_DENY
            return sqlite3.SQLITE_OK
        conn.set_authorizer(authorizer)
        with pytest.raises(sqlite3.DatabaseError):
            _ensure_schema(conn)
        conn.set_authorizer(None)
        assert len(alters) == 2
        assert conn.execute("PRAGMA user_version").fetchone()[0] == 6
        assert not any(row[1].startswith("graded_audit_")
                       for row in conn.execute("PRAGMA table_info(session_turns)"))
        _ensure_schema(conn)
        assert conn.execute("PRAGMA user_version").fetchone()[0] == CURRENT_SCHEMA_VERSION



def test_ordinary_actor_name_containing_trace_marker_does_not_require_audit(offline, monkeypatch):
    from test_mixed_attributes import layered_world
    world = layered_world()
    old = world.protagonist_name
    name = old + "【URE Check-graded-v1；"
    world.protagonist_name = name
    for character in world.world_bible.characters:
        if character.name == old:
            character.name = name
    sid, _ = contest_saved_fixture(world)
    configure_api(monkeypatch, {"time_advance_minutes": 0})
    response = saved_turn(offline, sid, choose(saved_options(offline, sid), "stow"), "ordinary-marker")
    assert response.status_code == 200, response.text
    assert any("【URE Check-graded-v1；" in e["summary"] and e["event_type"] == "rule_action"
               for e in response.json()["world_state"]["events"])
    assert rows(sid) == [(1, None, None, None)]
    assert read_graded_audit(sid, 1) is None
    assert restore_database_backup(create_database_backup()) == 1
    assert read_graded_audit(sid, 1) is None


def test_graded_action_identity_cannot_collide_with_ordinary_rule():
    from copy import deepcopy
    from app.services.rule_engine import RulePackage
    world = graded_world()
    ordinary = deepcopy(world.world_bible.mechanics["actions"]["practice"])
    del ordinary["graded_check"]
    ordinary["label"] = "另一个动作"
    world.world_bible.mechanics["actions"]["_practice"] = ordinary
    with pytest.raises(ValueError, match="ambiguous graded action occurrence identity"):
        RulePackage.model_validate(world.world_bible.mechanics)


@pytest.mark.parametrize("fault", ["missing_capture", "clock", "attributes", "event_clock"])
def test_saved_append_rejects_tampered_final_candidate_after_actual_f3(offline, monkeypatch, fault):
    from dataclasses import replace
    world = graded_world()
    sid, _ = contest_saved_fixture(world)
    configure_api(monkeypatch, {"time_advance_minutes": 0})
    before = get_session(sid)
    option = choose(saved_options(offline, sid), "practice")
    actual = main_module.coordinate_turn
    async def corrupted(*args, **kwargs):
        candidate = await actual(*args, **kwargs)
        assert len(candidate.graded_audits) == 1
        if fault == "missing_capture":
            return replace(candidate, graded_audits=())
        state = candidate.world_state.model_copy(deep=True)
        if fault == "clock":
            state.minute_of_day += 1
        elif fault == "attributes":
            state.entity_attributes["character:lyra"]["progress"] += 1
        else:
            event = next(e for e in state.events if e.id == candidate.graded_audits[0].event_id)
            event.minute_of_day += 1
        return replace(candidate, world_state=state)
    monkeypatch.setattr(main_module, "coordinate_turn", corrupted)
    result = saved_turn(offline, sid, option, "tampered")
    assert result.status_code == 409, result.text
    assert_session_unchanged(sid, before)
    assert rows(sid) == []



def test_private_history_outlives_actual_event_retention(offline, monkeypatch, tmp_path):
    from app.services import state_transition
    world = graded_world()
    sid, _ = contest_saved_fixture(world)
    configure_api(monkeypatch, {"time_advance_minutes": 0})
    run_check(offline, sid, "aged")
    original = read_graded_audit(sid, 1)
    assert original is not None
    # Reduce only the test retention ceiling. Later real F2/F3/API turns
    # exercise the production trimming function, not manual DB deletion.
    monkeypatch.setattr(state_transition, "MAX_WORLD_EVENTS", 2)
    for index in range(3):
        reply = saved_turn(offline, sid, choose(saved_options(offline, sid), "rest"),
                           f"age-{index}")
        assert reply.status_code == 200, reply.text
    assert all(e.id != original.action_id for e in get_session(sid)["world_state"].events)
    assert read_graded_audit(sid, 1).receipt == original.receipt
    backup = create_database_backup()
    assert restore_database_backup(backup) == 1
    assert read_graded_audit(sid, 1).receipt == original.receipt
    path = tmp_path / "aged-corruption.db"
    path.write_bytes(backup)
    with edit_backup(path) as conn:
        conn.execute("UPDATE session_turns SET graded_audit_json=NULL WHERE session_id=? AND turn_index=1", (sid,))
    generation = get_database_generation()
    with pytest.raises(ValueError):
        restore_database_backup(path.read_bytes())
    assert get_database_generation() == generation
    assert read_graded_audit(sid, 1).receipt == original.receipt


def test_v7_contest_columns_migration_preserves_actual_graded_history(offline, monkeypatch, tmp_path):
    sid, _ = contest_saved_fixture(graded_world())
    configure_api(monkeypatch, {"time_advance_minutes": 0})
    run_check(offline, sid, "v7-proof")
    before = rows(sid)
    verified = read_graded_audit(sid, 1)
    path = tmp_path / "v7-with-history.db"
    path.write_bytes(create_database_backup())
    with edit_backup(path) as conn:
        for name in ("contest_audit_json", "contest_audit_action_id", "contest_audit_commitment",
                     "composition_audit_json", "composition_audit_action_id",
                     "composition_audit_commitment",
                     "accepted_state_commitment"):
            conn.execute(f"ALTER TABLE session_turns DROP COLUMN {name}")
        conn.execute("PRAGMA user_version=7")
    assert restore_database_backup(path.read_bytes()) == 1
    assert rows(sid) == before
    assert read_graded_audit(sid, 1) == verified
    with get_connection() as conn:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == CURRENT_SCHEMA_VERSION
        assert tuple(conn.execute("SELECT contest_audit_json,contest_audit_action_id,contest_audit_commitment "
                                  "FROM session_turns WHERE session_id=?", (sid,)).fetchone()) == (None, None, None)


def test_v8_ddl_failure_is_atomic(offline, tmp_path):
    from app.database import _ensure_schema
    with get_connection():
        pass
    path = tmp_path / "v8-migration-fault.db"
    path.write_bytes(create_database_backup())
    with edit_backup(path) as conn:
        for name in ("contest_audit_json", "contest_audit_action_id", "contest_audit_commitment",
                     "composition_audit_json", "composition_audit_action_id",
                     "composition_audit_commitment",
                     "accepted_state_commitment"):
            conn.execute(f"ALTER TABLE session_turns DROP COLUMN {name}")
        conn.execute("PRAGMA user_version=7")
    with edit_backup(path) as conn:
        alters = []
        def authorizer(action, arg1, arg2, dbname, trigger):
            if action == sqlite3.SQLITE_ALTER_TABLE:
                alters.append((arg1, arg2))
                if len(alters) == 2:
                    return sqlite3.SQLITE_DENY
            return sqlite3.SQLITE_OK
        conn.set_authorizer(authorizer)
        with pytest.raises(sqlite3.DatabaseError):
            _ensure_schema(conn)
        conn.set_authorizer(None)
        assert len(alters) == 2
        assert conn.execute("PRAGMA user_version").fetchone()[0] == 7
        columns = {row[1] for row in conn.execute("PRAGMA table_info(session_turns)")}
        assert not any(name.startswith("contest_audit_") for name in columns)
        assert {"graded_audit_json", "graded_audit_action_id", "graded_audit_commitment"} <= columns
        _ensure_schema(conn)
        assert conn.execute("PRAGMA user_version").fetchone()[0] == CURRENT_SCHEMA_VERSION


def test_stray_contest_audit_blocks_ordinary_repository_load_and_append(offline, monkeypatch, tmp_path):
    from app.repositories.sessions import append_turn
    from test_mixed_attributes import layered_world
    sid, _ = contest_saved_fixture(layered_world())
    configure_api(monkeypatch, {"time_advance_minutes": 0})
    response = saved_turn(offline, sid, choose(saved_options(offline, sid), "stow"), "ordinary")
    assert response.status_code == 200, response.text
    before = get_session(sid)
    # The restore path must also reject a non-NULL stray row before replacing
    # a valid live save, even though no contest rule or receipt is present.
    bad = tmp_path / "ordinary-stray-contest.db"
    bad.write_bytes(create_database_backup())
    with edit_backup(bad) as conn:
        conn.execute("UPDATE session_turns SET contest_audit_action_id='synthetic-stray' WHERE session_id=?", (sid,))
    generation = get_database_generation()
    with pytest.raises(ValueError):
        restore_database_backup(bad.read_bytes())
    assert get_database_generation() == generation
    assert_session_unchanged(sid, before)
    with get_connection() as conn:
        conn.execute("UPDATE session_turns SET contest_audit_action_id='synthetic-stray' WHERE session_id=?", (sid,))
    def durable():
        with get_connection() as conn:
            return (tuple(conn.execute("SELECT * FROM game_sessions WHERE id=?", (sid,)).fetchone()),
                    [tuple(row) for row in conn.execute("SELECT * FROM session_turns WHERE session_id=?", (sid,))])
    stored = durable()
    from app.database import ContestAuditBackupIntegrityError
    with pytest.raises(ContestAuditBackupIntegrityError, match="Private contest backup history is invalid"):
        create_database_backup()
    rejected_backup = offline.get("/api/system/backup")
    assert rejected_backup.status_code == 409
    assert rejected_backup.json()["detail"] == "私有对抗证据无效，未生成可恢复备份。"
    assert "synthetic-stray" not in rejected_backup.text
    assert "content-disposition" not in rejected_backup.headers
    assert durable() == stored
    assert get_database_generation() == generation
    with pytest.raises(ValueError):
        get_session(sid)
    with pytest.raises(ValueError):
        append_turn(sid, "ordinary", before["current_turn"], before["history"],
                    before["world_state"].model_copy(update={"turn_index": before["turn_count"] + 1}),
                    before["turn_count"], runtime_metadata=before["runtime_metadata"])
    assert durable() == stored


@pytest.mark.parametrize("marker", ["eden_ure_contest_review_binding", "ure-contest-review-binding"])
def test_ordinary_legacy_marker_text_does_not_require_contest_review(offline, monkeypatch, marker):
    from app.repositories.contest_audits import read_contest_audit
    from app.services.rule_engine import has_directed_contest
    from test_mixed_attributes import layered_world
    world = layered_world()
    world.title = "Synthetic ordinary story " + marker
    assert not has_directed_contest(world)
    sid, _ = contest_saved_fixture(world)
    assert get_session(sid)["world_review"] is None
    configure_api(monkeypatch, {"time_advance_minutes": 0})
    response = saved_turn(offline, sid, choose(saved_options(offline, sid), "stow"), "ordinary-marker")
    assert response.status_code == 200, response.text
    before = get_session(sid)
    assert read_contest_audit(sid, 1) is None
    assert restore_database_backup(create_database_backup()) == 1
    assert_session_unchanged(sid, before)
    assert get_session(sid)["world_review"] is None
    assert read_contest_audit(sid, 1) is None
    response = offline.post(f"/api/sessions/{sid}/turns", json={
        "player_action": f"界面行动 {get_session(sid)['turn_count']} 等待 15", "request_id": "ordinary-after-restore"})
    assert response.status_code == 200, response.text
    assert get_session(sid)["turn_count"] == before["turn_count"] + 1
    assert read_contest_audit(sid, 2) is None
