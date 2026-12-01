import json
import sqlite3

import pytest

from app.database import CURRENT_SCHEMA_VERSION, get_connection
from app.repositories.sessions import append_turn, create_session, get_session
from app.schemas import StoryTurn, WorldDefinition


def _turn(dialogue: str) -> StoryTurn:
    return StoryTurn(
        chapter="测试章节",
        narration="测试叙述。",
        speaker_name="主角",
        speaker_role="探索者",
        dialogue=dialogue,
    )


def _persisted_rows(session_id: str) -> tuple[dict, list[dict]]:
    with get_connection() as connection:
        session = dict(connection.execute(
            "SELECT * FROM game_sessions WHERE id = ?", (session_id,)
        ).fetchone())
        turns = [
            dict(row)
            for row in connection.execute(
                "SELECT * FROM session_turns WHERE session_id = ? ORDER BY turn_index",
                (session_id,),
            ).fetchall()
        ]
    return session, turns


def test_append_turn_rolls_back_session_update_when_turn_insert_fails(
    tmp_path, monkeypatch
) -> None:
    monkeypatch.setenv("EDEN_DATABASE_PATH", str(tmp_path / "atomicity.db"))
    world = WorldDefinition(
        id="atomicity-world",
        title="事务测试世界",
        tagline="事务测试",
        premise="测试回合提交。",
        setting="本机测试。",
        protagonist_name="主角",
        protagonist_role="探索者",
        opening_narration="故事开始。",
        opening_line="你好。",
    )
    created = create_session(world, _turn("你好。"))
    session_id = created["session_id"]

    first_turn = _turn("第一回合。")
    first_state = created["world_state"].model_copy(
        update={"turn_index": 1, "flags": {"clue": "committed"}}, deep=True
    )
    assert append_turn(
        session_id=session_id,
        player_action="检查线索",
        turn=first_turn,
        history=["检查线索"],
        world_state=first_state,
        expected_turn_count=0,
    ) == 1
    before_session, before_turns = _persisted_rows(session_id)
    assert before_session["turn_count"] == 1
    assert len(before_turns) == 1

    # Inject a real SQLite statement failure only in the disposable test database.
    # The preceding UPDATE must be rolled back, not merely the failed INSERT.
    with get_connection() as connection:
        connection.execute("""
            CREATE TRIGGER reject_test_turn_insert
            BEFORE INSERT ON session_turns
            WHEN NEW.turn_index = 2
            BEGIN
                SELECT RAISE(ABORT, 'forced test turn insert failure');
            END
        """)

    next_turn = _turn("第二回合。")
    next_state = first_state.model_copy(
        update={"turn_index": 2, "flags": {"clue": "new"}}, deep=True
    )
    with pytest.raises(sqlite3.IntegrityError, match="forced test turn insert failure"):
        append_turn(
            session_id=session_id,
            player_action="追踪线索",
            turn=next_turn,
            history=["检查线索", "追踪线索"],
            world_state=next_state,
            expected_turn_count=1,
        )

    # Reopen the database: compare every persisted session field and ledger row.
    assert _persisted_rows(session_id) == (before_session, before_turns)
    loaded = get_session(session_id)
    assert loaded is not None
    assert loaded["turn_count"] == 1
    assert loaded["current_turn"] == first_turn
    assert loaded["history"] == ["检查线索"]
    assert loaded["world_state"].flags == {"clue": "committed"}

    with get_connection() as connection:
        connection.execute("DROP TRIGGER reject_test_turn_insert")
        assert connection.execute("PRAGMA user_version").fetchone()[0] == CURRENT_SCHEMA_VERSION

    # The failed transaction must not consume the expected turn or prevent retry.
    assert append_turn(
        session_id=session_id,
        player_action="追踪线索",
        turn=next_turn,
        history=["检查线索", "追踪线索"],
        world_state=next_state,
        expected_turn_count=1,
    ) == 2
    after_session, after_turns = _persisted_rows(session_id)
    assert after_session["turn_count"] == 2
    assert json.loads(after_session["current_turn_json"]) == next_turn.model_dump(mode="json")
    assert json.loads(after_session["history_json"]) == ["检查线索", "追踪线索"]
    assert json.loads(after_session["world_state_json"]) == next_state.model_dump(mode="json")
    assert after_turns[0] == before_turns[0]
    assert len(after_turns) == 2
    assert after_turns[1]["turn_index"] == 2
    assert after_turns[1]["player_action"] == "追踪线索"
    assert json.loads(after_turns[1]["turn_json"]) == next_turn.model_dump(mode="json")
