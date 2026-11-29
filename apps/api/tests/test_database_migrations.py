import json
import sqlite3

from app.repositories.sessions import get_session
from app.database import CURRENT_SCHEMA_VERSION, get_connection


def test_v1_database_migrates_and_legacy_session_remains_readable(tmp_path, monkeypatch) -> None:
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
    connection.execute("PRAGMA user_version = 1")
    connection.commit()
    connection.close()

    monkeypatch.setenv("EDEN_DATABASE_PATH", str(database_path))
    with get_connection() as migrated:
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

    assert version == CURRENT_SCHEMA_VERSION == 3
    assert "world_state_json" in columns
    assert "source_documents" in tables
    assert "source_chunks" in tables
    assert stored["world_state_json"] == "{}"

    session = get_session("legacy-session")
    assert session is not None
    assert session["world"].title == "旧世界"
    assert session["world_state"].turn_index == 0
    assert session["world_state"].events == []
    assert session["source_index"] is None
