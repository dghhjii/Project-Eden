from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from typing import Any

from app.database import get_connection
from app.schemas import StoryTurn, WorldDefinition, WorldState
from app.services.state_engine import create_initial_world_state, migrate_world_state
from app.repositories.sources import get_source_index_summary, store_source_document

MAX_STORED_ACTIONS = 2000


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def create_session(
    world: WorldDefinition,
    opening_turn: StoryTurn,
    title: str | None = None,
    source_text: str = "",
    source_name: str = "",
) -> dict[str, Any]:
    now = _now()
    session_id = "session-" + uuid.uuid4().hex[:16]
    session_title = (title or world.title or "未命名故事").strip()[:80]
    world_json = _json(world.model_dump(mode="json"))
    world_state = create_initial_world_state(world, opening_turn)
    world_record_id = world.id
    source_index = None

    with get_connection() as connection:
        existing = connection.execute(
            "SELECT world_json FROM worlds WHERE id = ?",
            (world_record_id,),
        ).fetchone()
        if existing is not None:
            try:
                existing_world = WorldDefinition.model_validate(
                    json.loads(existing["world_json"])
                )
                existing_canonical_json = _json(existing_world.model_dump(mode="json"))
            except (TypeError, ValueError):
                existing_canonical_json = existing["world_json"]
            if existing_canonical_json != world_json:
                world_record_id = world.id + "-" + uuid.uuid4().hex[:8]

        connection.execute(
            """
            INSERT INTO worlds (id, title, world_json, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(id) DO UPDATE SET
                title = excluded.title,
                world_json = excluded.world_json,
                updated_at = excluded.updated_at
            """,
            (world_record_id, world.title, world_json, now, now),
        )
        connection.execute(
            """
            INSERT INTO game_sessions (
                id, world_id, title, current_turn_json, history_json,
                turn_count, world_state_json, created_at, updated_at
            ) VALUES (?, ?, ?, ?, '[]', 0, ?, ?, ?)
            """,
            (
                session_id,
                world_record_id,
                session_title,
                _json(opening_turn.model_dump(mode="json")),
                _json(world_state.model_dump(mode="json")),
                now,
                now,
            ),
        )
        source_index = store_source_document(
            connection,
            session_id,
            source_name,
            source_text,
        )

    return {
        "session_id": session_id,
        "world_id": world_record_id,
        "created_at": now,
        "world_state": world_state,
        "source_index": source_index,
    }


def list_sessions(limit: int = 50) -> list[dict[str, Any]]:
    with get_connection() as connection:
        rows = connection.execute(
            """
            SELECT s.id AS session_id, s.world_id, s.title, s.turn_count,
                   s.created_at, s.updated_at, w.title AS world_title
            FROM game_sessions AS s
            JOIN worlds AS w ON w.id = s.world_id
            ORDER BY s.updated_at DESC
            LIMIT ?
            """,
            (max(1, min(limit, 100)),),
        ).fetchall()

    return [dict(row) for row in rows]


def get_session(session_id: str) -> dict[str, Any] | None:
    with get_connection() as connection:
        row = connection.execute(
            """
            SELECT s.*, w.world_json
            FROM game_sessions AS s
            JOIN worlds AS w ON w.id = s.world_id
            WHERE s.id = ?
            """,
            (session_id,),
        ).fetchone()
        source_index = get_source_index_summary(connection, session_id)

        if row is None:
            return None

        world = WorldDefinition.model_validate(json.loads(row["world_json"]))
        raw_state_json = row["world_state_json"] or "{}"
        raw_state = json.loads(raw_state_json)
        world_state, migrated = migrate_world_state(world, raw_state)
        if migrated:
            connection.execute(
                """
                UPDATE game_sessions
                SET world_state_json = ?
                WHERE id = ? AND world_state_json = ?
                """,
                (_json(world_state.model_dump(mode="json")), row["id"], raw_state_json),
            )

        current_turn = StoryTurn.model_validate(json.loads(row["current_turn_json"]))
        history = json.loads(row["history_json"])
        turn_count = int(row["turn_count"])
        created_at = row["created_at"]
        updated_at = row["updated_at"]

    return {
        "session_id": row["id"],
        "world_id": row["world_id"],
        "title": row["title"],
        "world": world,
        "current_turn": current_turn,
        "world_state": world_state,
        "source_index": source_index,
        "history": history,
        "turn_count": turn_count,
        "created_at": created_at,
        "updated_at": updated_at,
    }


def append_turn(
    session_id: str,
    player_action: str,
    turn: StoryTurn,
    history: list[str],
    world_state: WorldState,
    expected_turn_count: int,
) -> int | None:
    now = _now()
    next_turn_index = expected_turn_count + 1
    stored_history = history[-MAX_STORED_ACTIONS:]

    with get_connection() as connection:
        connection.execute("BEGIN IMMEDIATE")
        result = connection.execute(
            """
            UPDATE game_sessions
            SET current_turn_json = ?, history_json = ?, turn_count = ?, world_state_json = ?, updated_at = ?
            WHERE id = ? AND turn_count = ?
            """,
            (
                _json(turn.model_dump(mode="json")),
                _json(stored_history),
                next_turn_index,
                _json(world_state.model_dump(mode="json")),
                now,
                session_id,
                expected_turn_count,
            ),
        )
        if result.rowcount != 1:
            return None

        connection.execute(
            """
            INSERT INTO session_turns (session_id, turn_index, player_action, turn_json, created_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                session_id,
                next_turn_index,
                player_action[:180],
                _json(turn.model_dump(mode="json")),
                now,
            ),
        )

    return next_turn_index


def delete_session(session_id: str) -> bool:
    with get_connection() as connection:
        row = connection.execute(
            "SELECT world_id FROM game_sessions WHERE id = ?",
            (session_id,),
        ).fetchone()
        if row is None:
            return False

        connection.execute("DELETE FROM game_sessions WHERE id = ?", (session_id,))
        connection.execute(
            """
            DELETE FROM worlds
            WHERE id = ?
              AND NOT EXISTS (SELECT 1 FROM game_sessions WHERE world_id = ?)
            """,
            (row["world_id"], row["world_id"]),
        )
    return True
