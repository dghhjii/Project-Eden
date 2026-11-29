from __future__ import annotations

import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

PROJECT_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_DATABASE_PATH = PROJECT_ROOT / ".eden" / "data" / "eden.db"
CURRENT_SCHEMA_VERSION = 3


def get_database_path() -> Path:
    configured = os.getenv("EDEN_DATABASE_PATH", "").strip()
    path = Path(configured).expanduser() if configured else DEFAULT_DATABASE_PATH
    if not path.is_absolute():
        path = PROJECT_ROOT / path
    return path.resolve()


def _ensure_schema(connection: sqlite3.Connection) -> None:
    current_version = int(connection.execute("PRAGMA user_version").fetchone()[0])
    if current_version > CURRENT_SCHEMA_VERSION:
        raise RuntimeError("The local Eden database was created by a newer application version.")

    if current_version == 0:
        connection.executescript(
            """
            CREATE TABLE IF NOT EXISTS worlds (
                id TEXT PRIMARY KEY,
                title TEXT NOT NULL,
                world_json TEXT NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS game_sessions (
                id TEXT PRIMARY KEY,
                world_id TEXT NOT NULL REFERENCES worlds(id) ON DELETE CASCADE,
                title TEXT NOT NULL,
                current_turn_json TEXT NOT NULL,
                history_json TEXT NOT NULL DEFAULT '[]',
                turn_count INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS session_turns (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id TEXT NOT NULL REFERENCES game_sessions(id) ON DELETE CASCADE,
                turn_index INTEGER NOT NULL,
                player_action TEXT NOT NULL,
                turn_json TEXT NOT NULL,
                created_at TEXT NOT NULL,
                UNIQUE(session_id, turn_index)
            );

            CREATE INDEX IF NOT EXISTS idx_game_sessions_updated_at
                ON game_sessions(updated_at DESC);

            CREATE INDEX IF NOT EXISTS idx_session_turns_session
                ON session_turns(session_id, turn_index);
            """
        )
        connection.execute("PRAGMA user_version = 1")
        current_version = 1

    if current_version < 2:
        columns = {
            row["name"]
            for row in connection.execute("PRAGMA table_info(game_sessions)").fetchall()
        }
        if "world_state_json" not in columns:
            connection.execute(
                "ALTER TABLE game_sessions "
                "ADD COLUMN world_state_json TEXT NOT NULL DEFAULT '{}'"
            )
        connection.execute("PRAGMA user_version = 2")
        current_version = 2

    if current_version < 3:
        connection.executescript(
            """
            CREATE TABLE IF NOT EXISTS source_documents (
                session_id TEXT PRIMARY KEY REFERENCES game_sessions(id) ON DELETE CASCADE,
                source_name TEXT NOT NULL DEFAULT '',
                source_text TEXT NOT NULL,
                character_count INTEGER NOT NULL DEFAULT 0,
                chapter_count INTEGER NOT NULL DEFAULT 0,
                chunk_count INTEGER NOT NULL DEFAULT 0,
                indexed_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS source_chunks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id TEXT NOT NULL REFERENCES source_documents(session_id) ON DELETE CASCADE,
                chunk_index INTEGER NOT NULL,
                chapter_title TEXT NOT NULL,
                char_start INTEGER NOT NULL,
                char_end INTEGER NOT NULL,
                content TEXT NOT NULL,
                UNIQUE(session_id, chunk_index)
            );

            CREATE INDEX IF NOT EXISTS idx_source_chunks_session
                ON source_chunks(session_id, chunk_index);
            """
        )
        connection.execute("PRAGMA user_version = 3")


@contextmanager
def get_connection() -> Iterator[sqlite3.Connection]:
    database_path = get_database_path()
    database_path.parent.mkdir(parents=True, exist_ok=True)

    connection = sqlite3.connect(str(database_path), timeout=15)
    connection.row_factory = sqlite3.Row
    try:
        connection.execute("PRAGMA foreign_keys = ON")
        connection.execute("PRAGMA busy_timeout = 15000")
        connection.execute("PRAGMA journal_mode = WAL")
        _ensure_schema(connection)
        yield connection
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()
