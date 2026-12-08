"""Genuine pre-upgrade legacy history: v8 SQLite / WorldState 16, real bytes.

The fixture ``legacy_history_fixture.json`` was produced by running the ACCEPTED
baseline code (git archive of 2c7fb03) in an isolated process: the real F3
acceptance plus the real repository wrote a directed-contest audit and a graded
audit into a genuine SQLite v8 database whose WorldState snapshots are schema 16
(therefore without the later ``ure_composition_checkpoints_json`` field).

These cases rebuild that exact v8 database from the archived raw rows and prove
the repaired candidate can still open, validate, export, restore and continue it:

- the original audit bytes are never rewritten or reinterpreted;
- the old snapshot is restored under its own canonical field set, keeping the
  historical commitment valid;
- an old snapshot that self-claims a field introduced later is still refused;
- the migrated WorldState is current (v20) with an honestly NULL composition document.

No real player data and no committed binary database: the fixture is text JSON and
the database is assembled into a temporary directory per test.
"""
import json
import os
import sqlite3
from pathlib import Path

import pytest

from app.database import (
    CURRENT_SCHEMA_VERSION, create_database_backup, get_connection,
    restore_database_backup,
)
from app.repositories.contest_audits import read_contest_audit
from app.repositories.graded_audits import read_graded_audit
from app.repositories.sessions import append_turn, get_session
from app.schemas import StateDelta
from app.services.state_transition import (
    CURRENT_WORLD_STATE_SCHEMA_VERSION, StateTransitionService, migrate_world_state,
)
from app.schemas import WorldDefinition, WorldState

FIXTURE = Path(__file__).with_name("legacy_history_fixture.json")
V8_TURN_COLUMNS = (
    "id", "session_id", "turn_index", "player_action", "turn_json", "created_at",
    "request_id", "request_hash", "graded_audit_json", "graded_audit_action_id",
    "graded_audit_commitment", "contest_audit_json", "contest_audit_action_id",
    "contest_audit_commitment",
)
POST_V8_COLUMNS = (
    "composition_audit_json", "composition_audit_action_id",
    "composition_audit_commitment", "accepted_state_commitment",
)


@pytest.fixture(scope="module")
def fixture_data():
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


def _insert(connection, table, row):
    columns = list(row)
    connection.execute(
        f"INSERT INTO {table} ({','.join(columns)}) VALUES "
        f"({','.join('?' for _ in columns)})",
        [row[column] for column in columns])


def _build_v8_database(path, entry):
    """Assemble the genuine v8 database from the archived raw rows."""
    os.environ["EDEN_DATABASE_PATH"] = str(path)
    with get_connection():
        pass
    with sqlite3.connect(str(path)) as connection:
        for table in ("session_turns", "game_sessions", "world_reviews",
                      "source_documents", "worlds"):
            connection.execute(f"DELETE FROM {table}")
        for name in POST_V8_COLUMNS:
            connection.execute(f"ALTER TABLE session_turns DROP COLUMN {name}")
        _insert(connection, "worlds", entry["world"])
        if entry["review"] is not None:
            _insert(connection, "world_reviews", entry["review"])
        _insert(connection, "game_sessions", entry["session"])
        if entry["source"] is not None:
            _insert(connection, "source_documents", entry["source"])
        for turn in entry["turns"]:
            _insert(connection, "session_turns",
                    {name: turn[name] for name in V8_TURN_COLUMNS})
        connection.execute("PRAGMA user_version=8")
        connection.commit()


def _raw_audit_rows(path, sid):
    with sqlite3.connect(str(path)) as connection:
        return connection.execute(
            "SELECT turn_index,graded_audit_json,graded_audit_action_id,"
            "graded_audit_commitment,contest_audit_json,contest_audit_action_id,"
            "contest_audit_commitment FROM session_turns WHERE session_id=? "
            "ORDER BY turn_index", (sid,)).fetchall()


@pytest.fixture
def contest_v8(tmp_path, monkeypatch, fixture_data):
    entry = fixture_data["contest"]
    path = tmp_path / "genuine-v8-contest.sqlite3"
    _build_v8_database(path, entry)
    monkeypatch.setenv("EDEN_DATABASE_PATH", str(path))
    return path, entry, fixture_data


@pytest.fixture
def graded_v8(tmp_path, monkeypatch, fixture_data):
    entry = fixture_data["graded"]
    path = tmp_path / "genuine-v8-graded.sqlite3"
    _build_v8_database(path, entry)
    monkeypatch.setenv("EDEN_DATABASE_PATH", str(path))
    return path, entry, fixture_data


def test_the_fixture_is_a_genuine_v16_worldstate_v8_database(fixture_data):
    assert fixture_data["provenance"]["sqlite_user_version"] == 8
    assert fixture_data["provenance"]["world_state_schema"] == 16
    snapshot = json.loads(
        fixture_data["contest"]["turns"][0]["contest_audit_json"])["body"]["snapshot"]
    assert snapshot["schema_version"] == 16
    # The whole point: the archived snapshot predates the U10 composition field.
    assert "ure_composition_checkpoints_json" not in snapshot
    graded_snapshot = json.loads(
        fixture_data["graded"]["turns"][0]["graded_audit_json"])["body"]["snapshot"]
    assert graded_snapshot["schema_version"] == 16


def test_genuine_v8_contest_history_opens_and_replays_unchanged(contest_v8):
    path, entry, _ = contest_v8
    sid = entry["session"]["id"]
    before = _raw_audit_rows(path, sid)
    session = get_session(sid)
    assert session is not None
    # The archived audit verifies under its original canonical shape.
    proof = read_contest_audit(sid, 1)
    assert proof is not None
    assert proof.candidate.result.minutes == 2
    # The migrated live state is current, with an honestly absent cursor.
    assert session["world_state"].schema_version == CURRENT_WORLD_STATE_SCHEMA_VERSION
    assert session["world_state"].ure_composition_checkpoints_json is None
    # The private row bytes were never rewritten or reinterpreted.
    assert _raw_audit_rows(path, sid) == before


def test_genuine_v8_graded_history_opens_and_replays_unchanged(graded_v8):
    path, entry, _ = graded_v8
    sid = entry["session"]["id"]
    before = _raw_audit_rows(path, sid)
    session = get_session(sid)
    assert session is not None
    assert session["world_state"].schema_version == CURRENT_WORLD_STATE_SCHEMA_VERSION
    proof = read_graded_audit(sid, 1)
    assert proof is not None
    assert _raw_audit_rows(path, sid) == before


@pytest.mark.parametrize("entry_name", ["contest", "graded"])
def test_genuine_v8_backup_export_and_restore(tmp_path, monkeypatch, fixture_data,
                                             entry_name):
    entry = fixture_data[entry_name]
    source = tmp_path / f"source-{entry_name}.sqlite3"
    _build_v8_database(source, entry)
    monkeypatch.setenv("EDEN_DATABASE_PATH", str(source))
    sid = entry["session"]["id"]
    backup = create_database_backup()
    # The export is a consistent v8 database, not a migrated rewrite.
    copy = tmp_path / f"export-{entry_name}.sqlite3"
    copy.write_bytes(backup)
    with sqlite3.connect(str(copy)) as connection:
        assert connection.execute("PRAGMA user_version").fetchone()[0] == 8
    destination = tmp_path / f"restored-{entry_name}.sqlite3"
    monkeypatch.setenv("EDEN_DATABASE_PATH", str(destination))
    assert restore_database_backup(backup) == 1
    assert get_session(sid) is not None
    if entry_name == "contest":
        assert read_contest_audit(sid, 1) is not None
    else:
        assert read_graded_audit(sid, 1) is not None
    # Corrupt restore is refused and leaves the live database untouched.
    with get_connection() as connection:
        version = connection.execute("PRAGMA user_version").fetchone()[0]
        rows = connection.execute(
            "SELECT COUNT(*) FROM session_turns").fetchone()[0]
    broken = bytearray(backup)
    broken[100:140] = b"\x00" * 40
    with pytest.raises(ValueError):
        restore_database_backup(bytes(broken))
    with get_connection() as connection:
        assert connection.execute("PRAGMA user_version").fetchone()[0] == version
        assert connection.execute(
            "SELECT COUNT(*) FROM session_turns").fetchone()[0] == rows


def test_genuine_v8_contest_history_continues_with_a_real_ordinary_turn(contest_v8):
    path, entry, _ = contest_v8
    sid = entry["session"]["id"]
    original = _raw_audit_rows(path, sid)
    saved = get_session(sid)
    label = saved["world"].world_bible.mechanics["actions"]["stow"]["label"]
    outcome = StateTransitionService.apply_with_outcome(
        saved["world"], saved["world_state"],
        StateDelta(time_advance_minutes=0, rule_actions=[
            {"action_id": "stow", "summary": label}]),
        saved["turn_count"] + 1, player_action=label, replay_scope=("saved", sid))
    assert outcome.status == "accepted", outcome.warnings
    assert append_turn(
        sid, label, saved["current_turn"], saved["history"] + [label],
        outcome.state, saved["turn_count"], "legacy-continuation",
        runtime_metadata=saved["runtime_metadata"],
        expected_runtime_metadata=saved["runtime_metadata"],
        expected_database_generation=saved["database_generation"]) == 2
    # The historical proof is byte-identical after a later ordinary turn.
    assert _raw_audit_rows(path, sid)[:1] == original
    assert read_contest_audit(sid, 1) is not None
    assert get_session(sid)["turn_count"] == 2


@pytest.mark.parametrize(("field", "value"), [
    ("ure_composition_checkpoints_json", '{"version":1,"activities":[]}'),
    ("npl_program_instances", []),
    ("npl_event_relations", []),
    ("director_last_intervention_minute", 0),
    ("director_last_intervention_turn", 0),
    ("director_cooldown_until_minute", 0),
])
def test_a_v16_snapshot_self_claiming_any_later_field_is_refused(contest_v8, field, value):
    from app.services.legacy_state_view import (
        LegacyStateViewError, restore_versioned_world_state,
    )
    _, entry, _ = contest_v8
    snapshot = json.loads(
        entry["turns"][0]["contest_audit_json"])["body"]["snapshot"]
    claimed = dict(snapshot)
    claimed[field] = value
    with pytest.raises(LegacyStateViewError):
        restore_versioned_world_state(claimed)
    # The genuine snapshot restores and keeps its archived version.
    restored = restore_versioned_world_state(snapshot)
    assert restored.schema_version == 16


def test_a_missing_later_field_is_not_silently_invented_for_the_commitment(contest_v8):
    """The archived value must round-trip under the archived field set only."""
    from app.services.legacy_state_view import restore_versioned_world_state
    _, entry, _ = contest_v8
    snapshot = json.loads(
        entry["turns"][0]["contest_audit_json"])["body"]["snapshot"]
    restored = restore_versioned_world_state(snapshot)
    dumped = restored.model_dump(mode="json")
    # The current model gains neutral defaults for fields introduced after v16,
    # but those fields are not part of the archived commitment.
    from app.services.legacy_state_view import fields_owned_by_version
    owned = fields_owned_by_version(16)
    assert "ure_composition_checkpoints_json" in dumped
    assert "ure_composition_checkpoints_json" not in snapshot
    assert set(snapshot) == owned
    assert owned.issubset(dumped)
    assert set(dumped) - set(snapshot) == set(WorldState.model_fields) - owned
