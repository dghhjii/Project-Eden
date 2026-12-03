"""Independent v8 repository regression, only disposable synthetic SQLite.

A owns existing v7 restore/DDL tests and E owns directed-contest HTTP
execution. Here both migration entry points preserve identical historical
rows, allow an actual ordinary F3 continuation, and reject unsupported
database schemas without replacing or partially writing the live save.
"""
from contextlib import closing
import sqlite3

import pytest

from app.database import (
    create_database_backup, get_connection, get_database_generation,
    restore_database_backup,
)
from app.repositories.contest_audits import read_contest_audit
from app.repositories.graded_audits import read_graded_audit
from app.repositories.sessions import (
    TurnRequestIdentityError, append_turn, check_turn_request, create_session, get_session,
)
from app.schemas import StateDelta
from app.services.state_transition import StateTransitionService
from test_objective_contest import make_opening
from test_ure_check_settlement import graded_world


CONTEST_COLUMNS = (
    "contest_audit_json", "contest_audit_action_id", "contest_audit_commitment",
)
TABLES = (
    "worlds", "game_sessions", "session_turns", "world_reviews",
    "source_documents", "source_chunks", "sqlite_sequence",
)


def _rows(conn, *, legacy_columns=False):
    result = {}
    for table in TABLES:
        columns = [row[1] for row in conn.execute(f"PRAGMA table_info({table})")]
        if legacy_columns and table == "session_turns":
            columns = [name for name in columns if name not in CONTEST_COLUMNS]
        result[table] = [tuple(row) for row in conn.execute(
            f"SELECT {','.join(columns)} FROM {table} ORDER BY 1")]
    return result


def _schema(conn):
    return (
        conn.execute("PRAGMA user_version").fetchone()[0],
        [tuple(row) for row in conn.execute(
            "SELECT type,name,tbl_name,sql FROM sqlite_master ORDER BY type,name")],
    )


def _durable():
    with get_connection() as conn:
        return _schema(conn), _rows(conn)


def _logical_session(sid):
    loaded = get_session(sid)
    assert loaded is not None
    return {key: value for key, value in loaded.items() if key != "database_generation"}


def _transition(sid, rule_id):
    saved = get_session(sid)
    assert saved is not None
    world = saved["world"]
    label = world.world_bible.mechanics["actions"][rule_id]["label"]
    next_index = saved["turn_count"] + 1
    outcome = StateTransitionService.apply_with_outcome(
        world, saved["world_state"],
        StateDelta(time_advance_minutes=0, rule_actions=[
            {"action_id": rule_id, "summary": label}]),
        next_index, player_action=label, replay_scope=("saved", sid),
    )
    assert outcome.status == "accepted", outcome.warnings
    assert outcome.state.turn_index == next_index
    assert any(event.id == f"turn-{next_index}-rule-{rule_id}"
               for event in outcome.state.events)
    return saved, label, outcome


def _append(saved, label, outcome, request_id):
    return append_turn(
        saved["session_id"], label, make_opening(),
        saved["history"] + [label], outcome.state, saved["turn_count"], request_id,
        runtime_metadata=saved["runtime_metadata"],
        expected_runtime_metadata=saved["runtime_metadata"],
        expected_database_generation=saved["database_generation"],
        graded_audits=outcome.graded_audits,
        contest_audits=outcome.contest_audits,
    )


@pytest.fixture
def populated(tmp_path, monkeypatch):
    # Production repository and F3 seed an actual U04 audit; no generated
    # JSON receipt, fake reviewer, HTTP test, or provider is required.
    live = tmp_path / "live.sqlite3"
    monkeypatch.setenv("EDEN_DATABASE_PATH", str(live))
    sid = create_session(
        graded_world(), make_opening(), source_name="fixture.txt",
        source_text="第一章 港口\n\n港口的灯火在海雾中闪烁。",
    )["session_id"]
    saved, label, outcome = _transition(sid, "practice")
    assert len(outcome.graded_audits) == 1
    assert _append(saved, label, outcome, "v7-graded") == 1
    proof = read_graded_audit(sid, 1)
    assert proof is not None
    assert read_contest_audit(sid, 1) is None
    logical = _logical_session(sid)
    with get_connection() as conn:
        old_rows = _rows(conn, legacy_columns=True)
    return live, sid, proof, logical, old_rows


def _v7_file(path):
    path.write_bytes(create_database_backup())
    with closing(sqlite3.connect(path)) as conn:
        assert conn.execute("PRAGMA journal_mode=DELETE").fetchone()[0] == "delete"
        with conn:
            for name in CONTEST_COLUMNS:
                conn.execute(f"ALTER TABLE session_turns DROP COLUMN {name}")
            conn.execute("PRAGMA user_version=7")
    return path


@pytest.mark.parametrize("entry", ["open", "restore"])
def test_v7_entry_preserves_rows_and_allows_atomic_ordinary_continuation(
        populated, tmp_path, monkeypatch, entry):
    _, sid, proof, logical, old_rows = populated
    path = _v7_file(tmp_path / "historical-v7.sqlite3")
    with closing(sqlite3.connect(path)) as conn:
        assert _rows(conn) == old_rows
    generation = get_database_generation()
    if entry == "open":
        monkeypatch.setenv("EDEN_DATABASE_PATH", str(path))
        # Existing backup entry must also tolerate an untouched v7 file,
        # without implicitly migrating or fabricating a U05 occurrence.
        copy = tmp_path / "untouched-v7.sqlite3"
        copy.write_bytes(create_database_backup())
        with closing(sqlite3.connect(copy)) as conn:
            assert conn.execute("PRAGMA user_version").fetchone()[0] == 7
            assert _rows(conn) == old_rows
        assert get_session(sid) is not None
        assert get_database_generation() == generation
    else:
        assert restore_database_backup(path.read_bytes()) == 1
        assert get_database_generation() == generation + 1

    assert _logical_session(sid) == logical
    assert read_graded_audit(sid, 1) == proof
    assert read_contest_audit(sid, 1) is None
    with get_connection() as conn:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == 8
        assert _rows(conn, legacy_columns=True) == old_rows
        assert tuple(conn.execute(
            f"SELECT {','.join(CONTEST_COLUMNS)} FROM session_turns").fetchone()) == (None, None, None)

    # A normal subsequent F3 action on the migrated database must retain
    # exact legacy proof and request identity. Use a real SQL fault after
    # insertion (therefore after the session UPDATE) and retry once.
    saved, label, outcome = _transition(sid, "stow")
    assert not outcome.graded_audits and not outcome.contest_audits
    assert outcome.state.entity_attributes["character:lyra"]["gear_slot"] == "none"
    with get_connection() as conn:
        conn.execute("""
            CREATE TRIGGER synthetic_ordinary_insert_failure
            AFTER INSERT ON session_turns WHEN NEW.turn_index=2
            BEGIN SELECT RAISE(ABORT, 'synthetic ordinary insert failure'); END
        """)
    before = _durable()
    with pytest.raises(sqlite3.IntegrityError, match="synthetic ordinary insert failure"):
        _append(saved, label, outcome, "v8-ordinary")
    assert _durable() == before
    assert check_turn_request(sid, "v8-ordinary", label)
    assert read_graded_audit(sid, 1) == proof
    with get_connection() as conn:
        conn.execute("DROP TRIGGER synthetic_ordinary_insert_failure")

    assert _append(saved, label, outcome, "v8-ordinary") == 2
    with pytest.raises(TurnRequestIdentityError) as error:
        _append(saved, label, outcome, "v8-ordinary")
    assert error.value.code == "request_already_committed"
    assert error.value.turn_index == 2
    after = _logical_session(sid)
    assert after["turn_count"] == 2
    assert after["world_state"].entity_attributes["character:lyra"]["gear_slot"] == "none"
    assert after["runtime_metadata"] == logical["runtime_metadata"]
    assert read_graded_audit(sid, 1) == proof
    assert read_graded_audit(sid, 2) is None
    assert read_contest_audit(sid, 1) is None
    assert read_contest_audit(sid, 2) is None
    with get_connection() as conn:
        history = _rows(conn, legacy_columns=True)["session_turns"]
        assert history[:1] == old_rows["session_turns"]
        assert len(history) == 2
        assert [tuple(row) for row in conn.execute(
            f"SELECT {','.join(CONTEST_COLUMNS)} FROM session_turns ORDER BY turn_index"
        )] == [(None, None, None), (None, None, None)]
    committed = _durable()
    assert restore_database_backup(create_database_backup()) == 1
    assert _durable() == committed
    assert _logical_session(sid) == after
    assert read_graded_audit(sid, 1) == proof


@pytest.mark.parametrize("fault,open_error,open_message,restore_message", [
    ("future", RuntimeError, "newer application version", "版本不兼容"),
    ("partial_v7", sqlite3.DatabaseError, "incomplete contest audit migration", "不是有效的 SQLite"),
    ("incomplete_v8", sqlite3.DatabaseError, "invalid private contest audit columns", "不是有效的 SQLite"),
])
def test_invalid_database_schema_is_refused_on_open_and_restore(
        populated, tmp_path, monkeypatch, fault, open_error, open_message, restore_message):
    live, sid, proof, logical, _ = populated
    # Schema-only compatibility fixtures, not action or authorization inputs.
    path = _v7_file(tmp_path / f"{fault}.sqlite3")
    with closing(sqlite3.connect(path)) as conn:
        with conn:
            if fault == "future":
                conn.execute("PRAGMA user_version=9")
            else:
                conn.execute("ALTER TABLE session_turns ADD COLUMN contest_audit_json TEXT")
                if fault == "incomplete_v8":
                    conn.execute("PRAGMA user_version=8")
        invalid = (_schema(conn), _rows(conn))
    generation = get_database_generation()
    live_before = _durable()

    monkeypatch.setenv("EDEN_DATABASE_PATH", str(path))
    with pytest.raises(open_error, match=open_message):
        get_session(sid)
    with closing(sqlite3.connect(path)) as conn:
        assert (_schema(conn), _rows(conn)) == invalid
    assert get_database_generation() == generation

    monkeypatch.setenv("EDEN_DATABASE_PATH", str(live))
    with pytest.raises(ValueError, match=restore_message):
        restore_database_backup(path.read_bytes())
    assert get_database_generation() == generation
    assert _durable() == live_before
    assert _logical_session(sid) == logical
    assert read_graded_audit(sid, 1) == proof
