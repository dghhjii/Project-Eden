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
    assert session["world_state"].schema_version == 13
    assert session["source_index"] is None
    with get_connection() as migrated:
        persisted = json.loads(migrated.execute(
            "SELECT world_state_json FROM game_sessions WHERE id = ?",
            ("legacy-session",),
        ).fetchone()["world_state_json"])
    assert persisted["schema_version"] == 13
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
            "UPDATE game_sessions SET world_state_json = ? WHERE id = ?",
            (legacy_json, created["session_id"]),
        )

    loaded = get_session(created["session_id"])
    assert loaded is not None
    assert loaded["world_state"].schema_version == 13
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
    assert persisted["schema_version"] == 13
    assert persisted["entity_states"] == []
