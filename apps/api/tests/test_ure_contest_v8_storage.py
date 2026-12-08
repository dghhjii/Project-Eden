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
    restore_database_backup, CURRENT_SCHEMA_VERSION,
)
from app.repositories.contest_audits import read_contest_audit
from app.repositories.graded_audits import read_graded_audit
from app.repositories.sessions import (
    TurnRequestIdentityError, append_turn, check_turn_request, create_session, get_session,
)
from app.schemas import StateDelta
from app.services.state_transition import StateTransitionService
from app.services.structured_actions import action_options
from app.services.rule_engine import directed_contest_keys
from app.services.world_profile import resolve_world_profile
from test_objective_contest import make_opening
from test_ure_check_settlement import graded_world
from test_ure_contest_review_binding import reviewed
from test_world_review_lifecycle import api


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
            columns = [name for name in columns
                       if name not in CONTEST_COLUMNS
                       and name not in ("composition_audit_json",
                                        "composition_audit_action_id",
                                        "composition_audit_commitment",
                                        "accepted_state_commitment")]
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


def _append(saved, label, outcome, request_id, *, selection=None):
    return append_turn(
        saved["session_id"], label, make_opening(),
        saved["history"] + [label], outcome.state, saved["turn_count"], request_id,
        runtime_metadata=saved["runtime_metadata"],
        expected_runtime_metadata=saved["runtime_metadata"],
        expected_database_generation=saved["database_generation"],
        structured_action=selection,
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
            # Strip every private audit column added after v7 so this is a
            # genuine v7 schema (composition columns are v9, graded/contest are
            # removed here by their own historical step).
            for name in (*CONTEST_COLUMNS,
                         "composition_audit_json", "composition_audit_action_id",
                         "composition_audit_commitment",
                         "accepted_state_commitment"):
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
        assert conn.execute("PRAGMA user_version").fetchone()[0] == CURRENT_SCHEMA_VERSION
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
    committed_before_retry = _durable()
    with pytest.raises(TurnRequestIdentityError) as error:
        _append(saved, label, outcome, "v8-ordinary")
    assert error.value.code == "request_already_committed"
    assert error.value.turn_index == 2
    assert _durable() == committed_before_retry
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
                conn.execute(f"PRAGMA user_version={CURRENT_SCHEMA_VERSION + 1}")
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


def test_reviewed_u05_history_replays_after_ordinary_gear_change_and_reopen(
        api, tmp_path, monkeypatch):
    # Reuse actual manual F5 approval, not a hand-built receipt. All turns
    # below go directly through F8 selection, F3 and the SQLite repository;
    # E owns HTTP turn execution, privacy and multi-stage contest coverage.
    saved, _, _ = reviewed(api, monkeypatch)
    sid = saved["session_id"]
    world, original, receipt = saved["world"], saved["world_state"], saved["world_review"]
    scope = ("saved", sid, saved["database_generation"])
    option, = [o for o in action_options(world, original, scope, contest_review=receipt)
               if o.selection.action_id == "contest"]
    assert option.target.character_id == "rival"
    outcome = StateTransitionService.apply_with_outcome(
        world, original, StateDelta(time_advance_minutes=0, rule_actions=[{
            "action_id": "contest", "summary": option.label, "importance": 2,
            "target_entity_id": "character:rival", "location_id": original.current_location_id,
        }]), 1, player_action=option.label, replay_scope=scope[:2],
        contest_review=receipt, contest_rule_id="contest",
    )
    assert outcome.status == "accepted", outcome.warnings
    capture, = outcome.contest_audits
    assert not outcome.graded_audits
    assert _append(saved, option.label, outcome, "historical-u05",
                   selection=option.selection) == 1
    proof = read_contest_audit(sid, 1)
    assert proof is not None
    assert proof.candidate == capture.candidate
    assert proof.replay_inputs.original_state == original
    assert proof.minutes == 2
    assert proof.after_attributes["character:lyra"]["contest_credits"] == 8
    assert proof.after_attributes["character:rival"]["contest_credits"] == 8
    committed_first = _durable()[1]["session_turns"]
    assert len(committed_first) == 1
    keys = directed_contest_keys(resolve_world_profile(world.world_bible).rule_package)
    assert keys
    first_state = get_session(sid)["world_state"]
    protected = {owner: {key: attrs[key] for key in keys}
                 for owner, attrs in first_state.entity_attributes.items()}

    # Gear is an actual input to the historical U02 rate calculation. The
    # ordinary action changes that input without changing reserved counters.
    # A replay based on today's state rather than archived inputs is wrong.
    prior, label, ordinary = _transition(sid, "stow")
    assert prior["world_state"] == first_state
    assert first_state.entity_attributes["character:lyra"]["gear_slot"] == "tool"
    assert ordinary.state.entity_attributes["character:lyra"]["gear_slot"] == "none"
    assert not ordinary.contest_audits and not ordinary.graded_audits
    assert _append(prior, label, ordinary, "after-contest-stow") == 2

    # Repository connections have closed on return; read the actual file
    # again via independent connections, not an in-memory outcome/cache.
    reopened = _logical_session(sid)
    assert reopened["turn_count"] == 2
    assert reopened["world_state"].entity_attributes["character:lyra"]["gear_slot"] == "none"
    assert {owner: {key: attrs[key] for key in keys}
            for owner, attrs in reopened["world_state"].entity_attributes.items()} == protected
    assert read_contest_audit(sid, 1) == proof
    assert read_contest_audit(sid, 2) is None
    with get_connection() as conn:
        assert _rows(conn)["session_turns"][:1] == committed_first
        assert [tuple(row) for row in conn.execute(
            f"SELECT {','.join(CONTEST_COLUMNS)} FROM session_turns WHERE turn_index=2"
        )] == [(None, None, None)]
    durable = _durable()
    backup = create_database_backup()
    generation = get_database_generation()
    # Restore to a different disposable SQLite file; no original live DB or
    # in-memory receipt can supply the evidence to the historical consumer.
    destination = tmp_path / "restored-u05.sqlite3"
    assert not destination.exists()
    monkeypatch.setenv("EDEN_DATABASE_PATH", str(destination))
    assert restore_database_backup(backup) == 1
    assert get_database_generation() == generation + 1
    assert _durable() == durable
    assert _logical_session(sid) == reopened
    assert read_contest_audit(sid, 1) == proof
    assert read_contest_audit(sid, 2) is None
