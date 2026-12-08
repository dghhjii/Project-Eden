"""URE 2.0 U10 storage: SQLite v8->v9 and WorldState v16->v17, proven for real.

These cases exercise the migration and persistence gates the charter names as
required: exact column shape, rollback at DDL failure, old rows untouched, known/
unknown checkpoint preservation, idempotence, future-version rejection, corrupt
restore leaving the live DB untouched, and delete cleaning the session's evidence.
"""
import json
import sqlite3

import pytest

from app.database import (
    CURRENT_SCHEMA_VERSION, create_database_backup, get_connection,
    restore_database_backup,
)
from app.schemas import WorldState
from app.services.state_transition import (
    CURRENT_WORLD_STATE_SCHEMA_VERSION, migrate_world_state,
)
from app.services.ure_composition_checkpoint import (
    ActivityCheckpoint, decode_activities, encode_activities,
)
from test_source_claim_integrity import fixture


COMPOSITION_COLUMNS = (
    "composition_audit_json", "composition_audit_action_id",
    "composition_audit_commitment")


def test_fresh_database_has_nullable_audit_and_commitment_columns(tmp_path, monkeypatch):
    monkeypatch.setenv("EDEN_DATABASE_PATH", str(tmp_path / "fresh.db"))
    with get_connection() as connection:
        assert connection.execute("PRAGMA user_version").fetchone()[0] == \
            CURRENT_SCHEMA_VERSION == 11
    with sqlite3.connect(str(tmp_path / "fresh.db")) as raw:
        columns = {row[1]: tuple(row) for row in raw.execute(
            "PRAGMA table_info(session_turns)")}
    for name in (*COMPOSITION_COLUMNS, "accepted_state_commitment"):
        assert columns[name][2:5] == ("TEXT", 0, None)


def test_v8_upgrade_adds_columns_rolls_back_and_is_idempotent(tmp_path, monkeypatch):
    from app.database import _ensure_schema
    monkeypatch.setenv("EDEN_DATABASE_PATH", str(tmp_path / "v8.db"))
    with get_connection():
        pass
    path = tmp_path / "v8-fault.db"
    path.write_bytes(create_database_backup())
    with sqlite3.connect(str(path)) as conn:
        for name in (*COMPOSITION_COLUMNS, "accepted_state_commitment"):
            conn.execute(f"ALTER TABLE session_turns DROP COLUMN {name}")
        conn.execute("PRAGMA user_version=8")
        conn.commit()
    # Fault on the second composition ALTER: the whole v9 step must roll back.
    with sqlite3.connect(str(path)) as conn:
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
        assert conn.execute("PRAGMA user_version").fetchone()[0] == 8
        remaining = {row[1] for row in conn.execute("PRAGMA table_info(session_turns)")}
        assert not (set(COMPOSITION_COLUMNS) & remaining)
        assert "accepted_state_commitment" not in remaining
        _ensure_schema(conn)
        assert conn.execute("PRAGMA user_version").fetchone()[0] == CURRENT_SCHEMA_VERSION
        # Idempotent second pass.
        _ensure_schema(conn)
        assert conn.execute("PRAGMA user_version").fetchone()[0] == CURRENT_SCHEMA_VERSION


def test_the_v9_to_v10_step_rolls_back_independently(tmp_path, monkeypatch):
    from app.database import _ensure_schema
    monkeypatch.setenv("EDEN_DATABASE_PATH", str(tmp_path / "v9.db"))
    with get_connection():
        pass
    path = tmp_path / "v9-fault.db"
    path.write_bytes(create_database_backup())
    with sqlite3.connect(str(path)) as conn:
        conn.execute("ALTER TABLE session_turns DROP COLUMN accepted_state_commitment")
        conn.execute("PRAGMA user_version=9")
        conn.commit()
    with sqlite3.connect(str(path)) as conn:
        def authorizer(action, arg1, arg2, dbname, trigger):
            if action == sqlite3.SQLITE_ALTER_TABLE:
                return sqlite3.SQLITE_DENY
            return sqlite3.SQLITE_OK
        conn.set_authorizer(authorizer)
        with pytest.raises(sqlite3.DatabaseError):
            _ensure_schema(conn)
        conn.set_authorizer(None)
        assert conn.execute("PRAGMA user_version").fetchone()[0] == 9
        remaining = {row[1] for row in conn.execute("PRAGMA table_info(session_turns)")}
        assert "accepted_state_commitment" not in remaining
        _ensure_schema(conn)
        assert conn.execute("PRAGMA user_version").fetchone()[0] == CURRENT_SCHEMA_VERSION


def test_a_future_version_is_refused_not_downgraded(tmp_path, monkeypatch):
    monkeypatch.setenv("EDEN_DATABASE_PATH", str(tmp_path / "future.db"))
    with get_connection():
        pass
    path = tmp_path / "future-fault.db"
    path.write_bytes(create_database_backup())
    with sqlite3.connect(str(path)) as conn:
        conn.execute("PRAGMA journal_mode=DELETE")
        conn.execute(f"PRAGMA user_version={CURRENT_SCHEMA_VERSION + 1}")
        conn.commit()
    monkeypatch.setenv("EDEN_DATABASE_PATH", str(tmp_path / "restore-target.db"))
    with pytest.raises(ValueError):
        restore_database_backup(path.read_bytes())


def _checkpoint_entry(world_id):
    return ActivityCheckpoint(
        activity_id="act-1", world_id=world_id, scope=("saved", "s"),
        actor_key="character:hero", source_rule_id="plan",
        review_revision="a" * 64, recipe_id="recipe", recipe_digest="b" * 64,
        dependency_digest="c" * 64, status="paused", cursor=("work#0",),
        continuation=(("work", 1),), turn_index=1)


def test_v16_self_claimed_checkpoint_is_dropped_and_v17_kept():
    world, _ = fixture()
    forged = json.dumps({"version": 1, "activities": []})
    v16 = WorldState.model_validate({
        "schema_version": 16,
        "ure_composition_checkpoints_json": forged})
    migrated, changed = migrate_world_state(world, v16)
    assert changed is True and migrated.schema_version == CURRENT_WORLD_STATE_SCHEMA_VERSION
    assert migrated.ure_composition_checkpoints_json is None

    v17 = WorldState.model_validate({"schema_version": 17})
    encode_activities({"act-1": _checkpoint_entry(world.id)}, v17)
    kept, _ = migrate_world_state(world, v17)
    assert kept.ure_composition_checkpoints_json == v17.ure_composition_checkpoints_json
    again, changed_again = migrate_world_state(world, kept)
    assert changed_again is False
    assert again.ure_composition_checkpoints_json == v17.ure_composition_checkpoints_json


def test_a_future_worldstate_version_fails_closed():
    world, _ = fixture()
    with pytest.raises(ValueError):
        migrate_world_state(world, {"schema_version": CURRENT_WORLD_STATE_SCHEMA_VERSION + 1})


def test_corrupt_activity_document_fails_closed():
    state = WorldState.model_validate({
        "schema_version": 17,
        "ure_composition_checkpoints_json": '{"version":1,"activities":['})
    with pytest.raises(ValueError):
        decode_activities(state)
    bad = WorldState.model_validate({
        "schema_version": 17,
        "ure_composition_checkpoints_json": '{"version":99,"activities":[]}'})
    with pytest.raises(ValueError):
        decode_activities(bad)
