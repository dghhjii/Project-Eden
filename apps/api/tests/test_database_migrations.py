import json
import sqlite3

import pytest

from app.repositories.sessions import get_session
from app.services.state_transition import CURRENT_WORLD_STATE_SCHEMA_VERSION
from app.database import (
    CURRENT_SCHEMA_VERSION,
    _ensure_schema,
    create_database_backup,
    get_connection,
    restore_database_backup,
)


@pytest.mark.parametrize("version", [1, 2])
@pytest.mark.parametrize("restore", [False, True])
def test_legacy_database_migrates_and_session_remains_readable(tmp_path, monkeypatch, version, restore) -> None:
    database_path = tmp_path / "legacy-eden.db"
    connection = sqlite3.connect(database_path)
    connection.execute(
        """
        CREATE TABLE worlds (
            id TEXT PRIMARY KEY,
            title TEXT NOT NULL,
            world_json TEXT NOT NULL,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )
        """
    )
    connection.execute(
        """
        CREATE TABLE game_sessions (
            id TEXT PRIMARY KEY,
            world_id TEXT NOT NULL REFERENCES worlds(id) ON DELETE CASCADE,
            title TEXT NOT NULL,
            current_turn_json TEXT NOT NULL,
            history_json TEXT NOT NULL DEFAULT '[]',
            turn_count INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )
        """
    )
    connection.execute(
        """
        CREATE TABLE session_turns (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            session_id TEXT NOT NULL REFERENCES game_sessions(id) ON DELETE CASCADE,
            turn_index INTEGER NOT NULL,
            player_action TEXT NOT NULL,
            turn_json TEXT NOT NULL,
            created_at TEXT NOT NULL,
            UNIQUE(session_id, turn_index)
        )
        """
    )
    world = {
        "id": "legacy-world",
        "title": "旧世界",
        "tagline": "旧存档。",
        "premise": "旧设定。",
        "setting": "旧背景。",
        "protagonist_name": "莉雅",
        "protagonist_role": "引路人",
        "opening_narration": "故事开始。",
        "opening_line": "你好。",
        "choices": [],
    }
    turn = {
        "chapter": "序章",
        "narration": "故事开始。",
        "speaker_name": "莉雅",
        "speaker_role": "引路人",
        "dialogue": "你好。",
        "choices": [],
    }
    connection.execute(
        "INSERT INTO worlds VALUES (?, ?, ?, ?, ?)",
        ("legacy-world", "旧世界", json.dumps(world, ensure_ascii=False), "2026-01-01", "2026-01-01"),
    )
    connection.execute(
        """
        INSERT INTO game_sessions (
            id, world_id, title, current_turn_json, history_json,
            turn_count, created_at, updated_at
        ) VALUES (?, ?, ?, ?, '[]', 0, ?, ?)
        """,
        (
            "legacy-session",
            "legacy-world",
            "旧存档",
            json.dumps(turn, ensure_ascii=False),
            "2026-01-01",
            "2026-01-01",
        ),
    )
    if version == 2:
        connection.execute(
            "ALTER TABLE game_sessions ADD COLUMN world_state_json TEXT NOT NULL DEFAULT '{}'"
        )
    connection.execute(f"PRAGMA user_version = {version}")
    connection.commit()
    connection.close()

    if restore:
        monkeypatch.setenv("EDEN_DATABASE_PATH", str(tmp_path / "restored.db"))
        assert restore_database_backup(database_path.read_bytes()) == 1
    else:
        monkeypatch.setenv("EDEN_DATABASE_PATH", str(database_path))
    with get_connection() as migrated:
        _assert_current_schema(migrated)
        version = int(migrated.execute("PRAGMA user_version").fetchone()[0])
        columns = {
            row["name"]
            for row in migrated.execute("PRAGMA table_info(game_sessions)").fetchall()
        }
        tables = {
            row["name"]
            for row in migrated.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            ).fetchall()
        }
        stored = migrated.execute(
            "SELECT world_state_json FROM game_sessions WHERE id = ?",
            ("legacy-session",),
        ).fetchone()

    assert version == CURRENT_SCHEMA_VERSION == 15
    assert "world_state_json" in columns
    assert "source_documents" in tables
    assert "source_chunks" in tables
    assert stored["world_state_json"] == "{}"

    session = get_session("legacy-session")
    assert session is not None
    assert session["world"].title == "旧世界"
    assert session["world_state"].turn_index == 0
    assert session["world_state"].events == []
    assert session["world_state"].schema_version == CURRENT_WORLD_STATE_SCHEMA_VERSION
    assert session["source_index"] is None
    with get_connection() as migrated:
        persisted = json.loads(migrated.execute(
            "SELECT world_state_json FROM game_sessions WHERE id = ?",
            ("legacy-session",),
        ).fetchone()["world_state_json"])
    assert persisted["schema_version"] == CURRENT_WORLD_STATE_SCHEMA_VERSION
    assert persisted["entity_states"] == []


def test_v11_world_state_migrates_on_load_and_preserves_legacy_fields(tmp_path, monkeypatch) -> None:
    from app.repositories.sessions import create_session
    from app.schemas import StoryTurn, WorldDefinition

    monkeypatch.setenv("EDEN_DATABASE_PATH", str(tmp_path / "v11-save.db"))
    world = WorldDefinition(
        id="v11-world",
        title="旧版本世界",
        tagline="兼容测试",
        premise="旧世界定义。",
        setting="旧世界设定。",
        protagonist_name="主角",
        protagonist_role="旅行者",
        opening_narration="故事开始。",
        opening_line="你好。",
    )
    opening = StoryTurn(
        chapter="序章",
        narration="故事开始。",
        speaker_name="主角",
        speaker_role="旅行者",
        dialogue="你好。",
    )
    created = create_session(world, opening)

    legacy_snapshot = {
        "schema_version": 11,
        "turn_index": 7,
        "world_time": "第 3 天 09:00",
        "day_index": 3,
        "minute_of_day": 540,
        "flags": {"clue": "old-save-value"},
        "entity_attributes": {"character:hero": {"energy": 12}},
        "model_usage": [
            {
                "id": "legacy-usage",
                "turn_index": 7,
                "provider": "primary",
                "task_type": "story_turn",
                "model": "legacy-model",
                "input_tokens": 100,
                "output_tokens": 20,
                "total_tokens": 120,
                "cached_input_tokens": 40,
                "usage_reported": True,
                "estimated_cost_usd": 0.0125,
                "cost_source": "reported_usage",
            }
        ],
        "model_usage_total_calls": 1,
        "total_estimated_cost_usd": 0.0125,
        "unpriced_model_calls": 0,
        "budget_enabled": True,
        "budget_limit_usd": 1.0,
        "budget_tracking_started_turn": 5,
        "budget_spent_usd": 0.0125,
        "budget_unpriced_calls": 0,
    }
    legacy_json = json.dumps(legacy_snapshot, ensure_ascii=False, separators=(",", ":"))
    with get_connection() as connection:
        connection.execute(
            "UPDATE game_sessions SET world_state_json = ?, runtime_metadata_json = NULL WHERE id = ?",
            (legacy_json, created["session_id"]),
        )

    loaded = get_session(created["session_id"])
    assert loaded is not None
    assert loaded["world_state"].schema_version == CURRENT_WORLD_STATE_SCHEMA_VERSION
    assert loaded["world_state"].turn_index == 7
    assert loaded["world_state"].day_index == 3
    assert loaded["world_state"].minute_of_day == 540
    assert loaded["world_state"].flags == {"clue": "old-save-value"}
    assert loaded["world_state"].entity_attributes == {
        "character:hero": {"energy": 12}
    }
    assert loaded["world_state"].model_usage_total_calls == 1
    assert loaded["world_state"].model_usage[0].id == "legacy-usage"
    assert loaded["world_state"].total_estimated_cost_usd == 0.0125
    assert loaded["world_state"].budget_enabled is True
    assert loaded["world_state"].budget_spent_usd == 0.0125

    with get_connection() as connection:
        persisted = json.loads(connection.execute(
            "SELECT world_state_json FROM game_sessions WHERE id = ?",
            (created["session_id"],),
        ).fetchone()["world_state_json"])
    assert persisted["schema_version"] == CURRENT_WORLD_STATE_SCHEMA_VERSION
    assert persisted["entity_states"] == []


def _create_v3_fixture(path) -> None:
    """A genuine pre-v4 schema and populated records, independent of migration code."""
    with sqlite3.connect(path) as connection:
        connection.executescript("""
            CREATE TABLE worlds (
                id TEXT PRIMARY KEY, title TEXT NOT NULL, world_json TEXT NOT NULL,
                created_at TEXT NOT NULL, updated_at TEXT NOT NULL
            );
            CREATE TABLE game_sessions (
                id TEXT PRIMARY KEY, world_id TEXT NOT NULL REFERENCES worlds(id) ON DELETE CASCADE,
                title TEXT NOT NULL, current_turn_json TEXT NOT NULL,
                history_json TEXT NOT NULL DEFAULT '[]', turn_count INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
                world_state_json TEXT NOT NULL DEFAULT '{}'
            );
            CREATE TABLE session_turns (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id TEXT NOT NULL REFERENCES game_sessions(id) ON DELETE CASCADE,
                turn_index INTEGER NOT NULL, player_action TEXT NOT NULL,
                turn_json TEXT NOT NULL, created_at TEXT NOT NULL,
                UNIQUE(session_id, turn_index)
            );
            CREATE INDEX idx_game_sessions_updated_at ON game_sessions(updated_at DESC);
            CREATE INDEX idx_session_turns_session ON session_turns(session_id, turn_index);
            CREATE TABLE source_documents (
                session_id TEXT PRIMARY KEY REFERENCES game_sessions(id) ON DELETE CASCADE,
                source_name TEXT NOT NULL DEFAULT '', source_text TEXT NOT NULL,
                character_count INTEGER NOT NULL DEFAULT 0, chapter_count INTEGER NOT NULL DEFAULT 0,
                chunk_count INTEGER NOT NULL DEFAULT 0, indexed_at TEXT NOT NULL
            );
            CREATE TABLE source_chunks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id TEXT NOT NULL REFERENCES source_documents(session_id) ON DELETE CASCADE,
                chunk_index INTEGER NOT NULL, chapter_title TEXT NOT NULL,
                char_start INTEGER NOT NULL, char_end INTEGER NOT NULL, content TEXT NOT NULL,
                UNIQUE(session_id, chunk_index)
            );
            CREATE INDEX idx_source_chunks_session ON source_chunks(session_id, chunk_index);
            INSERT INTO worlds VALUES ('w', 'world', '{}', 'created', 'updated');
            INSERT INTO game_sessions VALUES ('s1', 'w', 'first', '{}', '[{"action":"look"}]', 2,
                'created', 'updated', '{"schema_version":13,"turn_index":2}');
            INSERT INTO game_sessions VALUES ('s2', 'w', 'second', '{}', '[]', 0,
                'created', 'updated', '{"schema_version":13,"turn_index":0}');
            INSERT INTO session_turns VALUES (7, 's1', 1, 'look', '{"narration":"first"}', 't1');
            INSERT INTO session_turns VALUES (8, 's1', 2, 'walk', '{"narration":"second"}', 't2');
            INSERT INTO source_documents VALUES ('s1', 'novel.txt', 'abc', 3, 1, 1, 'indexed');
            INSERT INTO source_chunks VALUES (9, 's1', 0, 'chapter', 0, 3, 'abc');
            PRAGMA user_version = 3;
        """)


def _assert_current_schema(connection) -> None:
    assert connection.execute("PRAGMA user_version").fetchone()[0] == CURRENT_SCHEMA_VERSION
    assert {row[1] for row in connection.execute("PRAGMA table_info(world_reviews)")} == {"world_id", "receipt_json"}
    session_columns = {row[1]: tuple(row) for row in connection.execute("PRAGMA table_info(game_sessions)")}
    assert session_columns["runtime_metadata_json"][2:5] == ("TEXT", 0, None)
    columns = {row[1]: tuple(row) for row in connection.execute("PRAGMA table_info(session_turns)")}
    for name in ("request_id", "request_hash", "graded_audit_json", "graded_audit_action_id", "graded_audit_commitment",
                 "contest_audit_json", "contest_audit_action_id", "contest_audit_commitment",
                 "composition_audit_json", "composition_audit_action_id", "composition_audit_commitment", "accepted_state_commitment"):
        assert columns[name][2:5] == ("TEXT", 0, None)
    indexes = {row[1]: tuple(row) for row in connection.execute("PRAGMA index_list(session_turns)")}
    assert indexes["idx_session_turns_request_id"][2] == 1
    assert [row[2] for row in connection.execute(
        "PRAGMA index_info(idx_session_turns_request_id)"
    )] == ["session_id", "request_id"]


def _legacy_rows(connection) -> dict:
    result = {}
    for table in ("worlds", "source_documents", "source_chunks"):
        result[table] = [tuple(row) for row in connection.execute(f"SELECT * FROM {table} ORDER BY 1")]
    result["game_sessions"] = [tuple(row) for row in connection.execute(
        "SELECT id, world_id, title, current_turn_json, history_json, turn_count, "
        "created_at, updated_at, world_state_json FROM game_sessions ORDER BY id"
    )]
    result["session_turns"] = [tuple(row) for row in connection.execute(
        "SELECT id, session_id, turn_index, player_action, turn_json, created_at "
        "FROM session_turns ORDER BY id"
    )]
    return result


def test_v3_migration_preserves_all_rows_and_enforces_request_identity(tmp_path, monkeypatch) -> None:
    path = tmp_path / "old.db"
    _create_v3_fixture(path)
    with sqlite3.connect(path) as legacy:
        before = _legacy_rows(legacy)
    monkeypatch.setenv("EDEN_DATABASE_PATH", str(path))
    with get_connection() as migrated:
        _assert_current_schema(migrated)
        assert _legacy_rows(migrated) == before
        assert [tuple(row) for row in migrated.execute(
            "SELECT request_id, request_hash FROM session_turns ORDER BY id"
        )] == [(None, None), (None, None)]
        insert = (
            "INSERT INTO session_turns(session_id, turn_index, player_action, turn_json, "
            "created_at, request_id, request_hash) VALUES (?, ?, 'act', '{}', 'now', ?, ?)"
        )
        migrated.execute(insert, ("s1", 3, "req", "hash-a"))
        with pytest.raises(sqlite3.IntegrityError):
            migrated.execute(insert, ("s1", 4, "req", "hash-b"))
        migrated.execute(insert, ("s2", 1, "req", "hash-b"))
        with pytest.raises(sqlite3.IntegrityError):
            migrated.execute(insert, ("s1", 3, "different", "hash-c"))
        migrated.execute(insert, ("s1", 4, None, None))
        assert migrated.execute("PRAGMA foreign_key_check").fetchone() is None

    # Reopening must not re-run ALTER TABLE or lose existing non-NULL identity.
    with get_connection() as reopened:
        _assert_current_schema(reopened)
        assert tuple(reopened.execute(
            "SELECT request_id, request_hash FROM session_turns "
            "WHERE session_id='s1' AND turn_index=3"
        ).fetchone()) == ("req", "hash-a")
        assert reopened.execute("SELECT COUNT(*) FROM session_turns").fetchone()[0] == 5


def test_fresh_database_has_v6_schema(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("EDEN_DATABASE_PATH", str(tmp_path / "new.db"))
    with get_connection() as connection:
        _assert_current_schema(connection)
        assert connection.execute("SELECT COUNT(*) FROM session_turns").fetchone()[0] == 0


def test_v4_migration_rolls_back_both_columns_and_version_on_index_failure(tmp_path) -> None:
    path = tmp_path / "rollback.db"
    _create_v3_fixture(path)
    connection = sqlite3.connect(path)
    try:
        before = _legacy_rows(connection)

        def deny_index(action, name, table, database, trigger):
            if action == sqlite3.SQLITE_CREATE_INDEX and name == "idx_session_turns_request_id":
                return sqlite3.SQLITE_DENY
            return sqlite3.SQLITE_OK

        connection.set_authorizer(deny_index)
        with pytest.raises(sqlite3.DatabaseError):
            _ensure_schema(connection)
        connection.set_authorizer(None)
        assert connection.execute("PRAGMA user_version").fetchone()[0] == 3
        assert [row[1] for row in connection.execute("PRAGMA table_info(session_turns)")] == [
            "id", "session_id", "turn_index", "player_action", "turn_json", "created_at"
        ]
        assert _legacy_rows(connection) == before
        assert not connection.in_transaction
    finally:
        connection.close()

    with sqlite3.connect(path) as reopened:
        assert reopened.execute("PRAGMA user_version").fetchone()[0] == 3
        _ensure_schema(reopened)
        _assert_current_schema(reopened)
        assert _legacy_rows(reopened) == before


def test_v3_backup_restore_migrates_and_current_backup_preserves_identity(tmp_path, monkeypatch) -> None:
    legacy_path = tmp_path / "legacy.db"
    _create_v3_fixture(legacy_path)
    with sqlite3.connect(legacy_path) as legacy:
        before = _legacy_rows(legacy)
    live_path = tmp_path / "live.db"
    monkeypatch.setenv("EDEN_DATABASE_PATH", str(live_path))
    with get_connection():
        pass
    assert restore_database_backup(legacy_path.read_bytes()) == 2
    with get_connection() as connection:
        _assert_current_schema(connection)
        assert _legacy_rows(connection) == before
        assert [tuple(row) for row in connection.execute(
            "SELECT request_id, request_hash FROM session_turns ORDER BY id"
        )] == [(None, None), (None, None)]
        connection.execute(
            "UPDATE session_turns SET request_id='req', request_hash='hash' WHERE id=7"
        )
    backup = create_database_backup()
    with get_connection() as connection:
        connection.execute("DELETE FROM session_turns")
    assert restore_database_backup(backup) == 2
    with get_connection() as connection:
        _assert_current_schema(connection)
        assert _legacy_rows(connection) == before
        assert tuple(connection.execute(
            "SELECT request_id, request_hash FROM session_turns WHERE id=7"
        ).fetchone()) == ("req", "hash")
        assert connection.execute("PRAGMA foreign_key_check").fetchone() is None


def test_failed_v3_backup_migration_does_not_replace_live_database(tmp_path, monkeypatch) -> None:
    legacy_path = tmp_path / "bad-v3.db"
    _create_v3_fixture(legacy_path)
    with sqlite3.connect(legacy_path) as invalid:
        # A colliding index name forces failure after both ALTER statements.
        invalid.execute("CREATE INDEX idx_session_turns_request_id ON session_turns(turn_index)")
    live_path = tmp_path / "live.db"
    monkeypatch.setenv("EDEN_DATABASE_PATH", str(live_path))
    with get_connection() as connection:
        connection.execute("INSERT INTO worlds VALUES ('live', 'keep', '{}', 'c', 'u')")
    with pytest.raises(ValueError):
        restore_database_backup(legacy_path.read_bytes())
    with get_connection() as connection:
        _assert_current_schema(connection)
        assert [row[0] for row in connection.execute("SELECT id FROM worlds")] == ["live"]



def test_v4_migration_rechecks_version_after_competing_connection_commits(tmp_path) -> None:
    path = tmp_path / "concurrent-v3.db"
    _create_v3_fixture(path)
    interleaved = False

    class InterleavedConnection(sqlite3.Connection):
        def execute(self, sql, parameters=()):
            nonlocal interleaved
            # Force the other connection to finish after the initial version
            # read but before this connection acquires its migration lock.
            if sql in ("BEGIN IMMEDIATE", "SAVEPOINT migrate_schema_v4") and not interleaved:
                interleaved = True
                competing = sqlite3.connect(path)
                try:
                    _ensure_schema(competing)
                    _assert_current_schema(competing)
                finally:
                    competing.close()
            return super().execute(sql, parameters)

    connection = sqlite3.connect(path, factory=InterleavedConnection)
    try:
        before = _legacy_rows(connection)
        _ensure_schema(connection)
        assert interleaved
        _assert_current_schema(connection)
        assert _legacy_rows(connection) == before
        assert not connection.in_transaction
        assert [tuple(row) for row in connection.execute(
            "SELECT request_id, request_hash FROM session_turns ORDER BY id"
        )] == [(None, None), (None, None)]
    finally:
        connection.close()


def test_v4_migration_rejects_incomplete_v3_identity_schema(tmp_path) -> None:
    path = tmp_path / "partial-v3.db"
    _create_v3_fixture(path)
    connection = sqlite3.connect(path)
    try:
        connection.execute("ALTER TABLE session_turns ADD COLUMN request_id TEXT")
        before = _legacy_rows(connection)
        with pytest.raises(sqlite3.DatabaseError, match="incomplete request identity migration"):
            _ensure_schema(connection)
        assert connection.execute("PRAGMA user_version").fetchone()[0] == 3
        assert _legacy_rows(connection) == before
        assert not connection.in_transaction
        columns = {row[1] for row in connection.execute("PRAGMA table_info(session_turns)")}
        assert "request_id" in columns
        assert "request_hash" not in columns
    finally:
        connection.close()



def _create_v4_fixture(path) -> None:
    _create_v3_fixture(path)
    with sqlite3.connect(path) as connection:
        connection.executescript("""
            ALTER TABLE session_turns ADD COLUMN request_id TEXT;
            ALTER TABLE session_turns ADD COLUMN request_hash TEXT;
            CREATE UNIQUE INDEX idx_session_turns_request_id
                ON session_turns(session_id, request_id);
            UPDATE session_turns SET request_id='legacy-request', request_hash='legacy-hash' WHERE id=7;
            PRAGMA user_version = 4;
        """)


@pytest.mark.parametrize("restore", [False, True])
def test_v4_upgrade_preserves_legacy_rows_and_request_identity(tmp_path, monkeypatch, restore):
    old = tmp_path / "legacy-v4.db"
    _create_v4_fixture(old)
    with sqlite3.connect(old) as connection:
        before = _legacy_rows(connection)
        turns = list(connection.execute("SELECT * FROM session_turns ORDER BY id"))
    monkeypatch.setenv("EDEN_DATABASE_PATH", str(tmp_path / "live.db" if restore else old))
    if restore:
        assert restore_database_backup(old.read_bytes()) == 2
    with get_connection() as connection:
        _assert_current_schema(connection)
        assert _legacy_rows(connection) == before
        # Legacy rows keep their exact original values; every column added by the
        # migrations after v4 is NULL, never a fabricated default.
        columns = [row[1] for row in connection.execute("PRAGMA table_info(session_turns)")]
        added = len(columns) - len(turns[0])
        assert [tuple(row) for row in connection.execute(
            "SELECT * FROM session_turns ORDER BY id")] == [
            turn + tuple([None] * added) for turn in turns
        ]
        assert [row[0] for row in connection.execute(
            "SELECT runtime_metadata_json FROM game_sessions ORDER BY id"
        )] == [None, None]
    with get_connection() as connection:
        _assert_current_schema(connection)
        assert _legacy_rows(connection) == before


def test_v5_migration_rolls_back_column_when_version_write_fails(tmp_path):
    path = tmp_path / "v4-rollback.db"
    _create_v4_fixture(path)
    connection = sqlite3.connect(path)
    try:
        before = _legacy_rows(connection)
        def deny_version(action, arg1, arg2, database, trigger):
            if action == sqlite3.SQLITE_PRAGMA and arg1 == "user_version" and arg2 == "5":
                return sqlite3.SQLITE_DENY
            return sqlite3.SQLITE_OK
        connection.set_authorizer(deny_version)
        with pytest.raises(sqlite3.DatabaseError):
            _ensure_schema(connection)
        connection.set_authorizer(None)
        assert connection.execute("PRAGMA user_version").fetchone()[0] == 4
        assert "runtime_metadata_json" not in {
            row[1] for row in connection.execute("PRAGMA table_info(game_sessions)")
        }
        assert _legacy_rows(connection) == before
        assert not connection.in_transaction
        _ensure_schema(connection)
        _assert_current_schema(connection)
        assert _legacy_rows(connection) == before
    finally:
        connection.close()


def test_v5_rechecks_version_when_another_connection_migrates(tmp_path):
    path = tmp_path / "v4-race.db"
    _create_v4_fixture(path)
    interleaved = False

    class InterleavedConnection(sqlite3.Connection):
        def execute(self, sql, parameters=()):
            nonlocal interleaved
            if sql == "BEGIN IMMEDIATE" and not interleaved:
                interleaved = True
                other = sqlite3.connect(path)
                try:
                    _ensure_schema(other)
                    _assert_current_schema(other)
                finally:
                    other.close()
            return super().execute(sql, parameters)

    connection = sqlite3.connect(path, factory=InterleavedConnection)
    try:
        before = _legacy_rows(connection)
        _ensure_schema(connection)
        assert interleaved
        _assert_current_schema(connection)
        assert _legacy_rows(connection) == before
        assert not connection.in_transaction
    finally:
        connection.close()


def _create_v5_fixture(path):
    _create_v4_fixture(path)
    with sqlite3.connect(path) as connection:
        connection.execute("ALTER TABLE game_sessions ADD COLUMN runtime_metadata_json TEXT")
        connection.execute("PRAGMA user_version = 5")


@pytest.mark.parametrize("restore", [False, True])
def test_v5_migration_preserves_existing_rows_without_fabricating_reviews(tmp_path, monkeypatch, restore):
    path = tmp_path / "old-v5.db"
    _create_v5_fixture(path)
    with sqlite3.connect(path) as connection:
        before = _legacy_rows(connection)
    monkeypatch.setenv("EDEN_DATABASE_PATH", str(tmp_path / "restored.db" if restore else path))
    if restore:
        restore_database_backup(path.read_bytes())
    with get_connection() as connection:
        _assert_current_schema(connection)
        assert _legacy_rows(connection) == before
        assert connection.execute("SELECT COUNT(*) FROM world_reviews").fetchone()[0] == 0


def test_v6_migration_rolls_back_table_and_version_on_pragma_failure(tmp_path):
    path = tmp_path / "rollback-v6.db"
    _create_v5_fixture(path)
    with sqlite3.connect(path) as connection:
        before = _legacy_rows(connection)
        def deny_version(action, arg1, arg2, database, trigger):
            return (sqlite3.SQLITE_DENY if action == sqlite3.SQLITE_PRAGMA
                    and arg1 == "user_version" and arg2 == "6" else sqlite3.SQLITE_OK)
        connection.set_authorizer(deny_version)
        with pytest.raises(sqlite3.DatabaseError):
            _ensure_schema(connection)
        connection.set_authorizer(None)
        assert connection.execute("PRAGMA user_version").fetchone()[0] == 5
        assert connection.execute("SELECT name FROM sqlite_master WHERE name='world_reviews'").fetchone() is None
        assert _legacy_rows(connection) == before
        assert not connection.in_transaction
        _ensure_schema(connection)
        _assert_current_schema(connection)
        assert _legacy_rows(connection) == before


def test_v6_migration_rechecks_after_competing_connection(tmp_path):
    path = tmp_path / "race-v6.db"
    _create_v5_fixture(path)
    interleaved = False
    class RacingConnection(sqlite3.Connection):
        def execute(self, sql, parameters=()):
            nonlocal interleaved
            if sql == "BEGIN IMMEDIATE" and not interleaved:
                interleaved = True
                with sqlite3.connect(path) as competing:
                    _ensure_schema(competing)
                    _assert_current_schema(competing)
            return super().execute(sql, parameters)
    with sqlite3.connect(path, factory=RacingConnection) as connection:
        before = _legacy_rows(connection)
        _ensure_schema(connection)
        assert interleaved
        _assert_current_schema(connection)
        assert _legacy_rows(connection) == before


@pytest.mark.parametrize("existing", ["absent", "valid", "malformed"])
def test_v13_rewind_runtime_table_upgrade_is_atomic_and_idempotent(tmp_path, existing):
    path = tmp_path / ("v12-" + existing + ".db")
    with sqlite3.connect(path) as connection:
        _ensure_schema(connection)
        if existing != "valid":
            connection.execute("DROP TABLE npl3_rewind_runtime")
        if existing == "malformed":
            connection.execute("CREATE TABLE npl3_rewind_runtime (session_id TEXT)")
        connection.execute("PRAGMA user_version = 12")
        connection.commit()
        if existing == "malformed":
            with pytest.raises(sqlite3.DatabaseError, match="Invalid v13 rewind runtime proof storage"):
                _ensure_schema(connection)
            assert connection.execute("PRAGMA user_version").fetchone()[0] == 12
            assert not connection.in_transaction
            assert [row[1] for row in connection.execute("PRAGMA table_info(npl3_rewind_runtime)")] == ["session_id"]
        else:
            _ensure_schema(connection)
            _assert_current_schema(connection)
            _ensure_schema(connection)
            _assert_current_schema(connection)
