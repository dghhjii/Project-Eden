import json
import sqlite3

import pytest

from app.compat.legacy_runtime import runtime_metadata_from_legacy_state
from app.database import create_database_backup, get_connection, restore_database_backup
from app.domain.runtime import load_persisted_runtime_metadata
from app.repositories.sessions import append_turn, create_session, get_session, TurnRequestIdentityError
from app.schemas import ModelUsageRecord, StoryTurn, WorldDefinition
from app.services.usage_tracking import append_model_usage


@pytest.fixture
def saved(tmp_path, monkeypatch):
    monkeypatch.setenv("EDEN_DATABASE_PATH", str(tmp_path / "runtime.db"))
    world = WorldDefinition(
        id="runtime-world", title="预算测试", tagline="测试",
        premise="运行时存档测试", setting="本机",
        protagonist_name="主角", protagonist_role="探索者",
        opening_narration="开始", opening_line="你好",
    )
    turn = StoryTurn(
        chapter="测试", narration="开始", speaker_name="主角",
        speaker_role="探索者", dialogue="你好",
    )
    created = create_session(world, turn)
    return created["session_id"], created["world_state"], turn


def _row(sid):
    with get_connection() as connection:
        return dict(connection.execute("SELECT * FROM game_sessions WHERE id = ?", (sid,)).fetchone())


def _legacy(state):
    return state.model_copy(update={
        "schema_version": 11,
        "model_usage": [ModelUsageRecord(
            id="legacy-call", turn_index=1, provider="primary",
            task_type="story_turn", model="old", input_tokens=10,
            output_tokens=5, total_tokens=15, estimated_cost_usd=0.02,
            cost_source="reported_usage"
        )],
        "model_usage_total_calls": 550,
        "total_estimated_cost_usd": 12.25,
        "unpriced_model_calls": 5,
        "budget_enabled": True,
        "budget_limit_usd": 20.0,
        "budget_tracking_started_turn": 1,
        "budget_spent_usd": 3.75,
        "budget_unpriced_calls": 2,
        "flags": {"story": "retained"},
    }, deep=True)


def test_new_session_persists_complete_metadata(saved):
    sid, state, _ = saved
    assert load_persisted_runtime_metadata(_row(sid)["runtime_metadata_json"]) == runtime_metadata_from_legacy_state(state)


def test_lazy_import_preserves_cumulative_totals_and_is_idempotent(saved):
    sid, state, _ = saved
    legacy = _legacy(state)
    raw = legacy.model_dump_json()
    with get_connection() as connection:
        connection.execute(
            "UPDATE game_sessions SET world_state_json=?, runtime_metadata_json=NULL WHERE id=?",
            (raw, sid),
        )
    # A backup before first load must still contain enough information to import.
    legacy_backup = create_database_backup()
    first = get_session(sid)["world_state"]
    expected = runtime_metadata_from_legacy_state(legacy)
    row = _row(sid)
    assert first.flags == {"story": "retained"}
    assert first.schema_version == 13
    assert load_persisted_runtime_metadata(row["runtime_metadata_json"]) == expected
    assert first.model_usage_total_calls == 550
    assert first.budget_spent_usd == 3.75
    assert get_session(sid)["world_state"] == first
    assert _row(sid) == row
    assert restore_database_backup(legacy_backup) == 1
    assert _row(sid)["runtime_metadata_json"] is None
    assert get_session(sid)["world_state"] == first
    assert load_persisted_runtime_metadata(_row(sid)["runtime_metadata_json"]) == expected


def test_authoritative_metadata_repairs_stale_projection_and_survives_restore(saved, monkeypatch):
    sid, state, turn = saved
    current = _legacy(state).model_copy(update={"schema_version": 13, "turn_index": 1})
    assert append_turn(sid, "调查", turn, ["调查"], current, 0, "first") == 1
    before = _row(sid)
    persisted = load_persisted_runtime_metadata(before["runtime_metadata_json"])
    raw = json.loads(before["world_state_json"])
    raw.update(model_usage=[], model_usage_total_calls=0, total_estimated_cost_usd=0.0,
               budget_spent_usd=0.0, unpriced_model_calls=0, budget_unpriced_calls=0)
    with get_connection() as connection:
        connection.execute("UPDATE game_sessions SET world_state_json=? WHERE id=?", (json.dumps(raw), sid))
    loaded = get_session(sid)["world_state"]
    assert runtime_metadata_from_legacy_state(loaded) == persisted
    assert loaded.flags == {"story": "retained"}
    next_state = loaded.model_copy(update={"turn_index": 2}, deep=True)
    monkeypatch.delenv("EDEN_PRIMARY_INPUT_USD_PER_MILLION", raising=False)
    monkeypatch.delenv("EDEN_PRIMARY_OUTPUT_USD_PER_MILLION", raising=False)
    append_model_usage(next_state, turn_index=2, provider="primary", task_type="story_turn",
                       model="test", usage=None, estimated_cost_usd=0.25)
    assert append_turn(sid, "继续", turn, ["调查", "继续"], next_state, 1, "second") == 2
    committed = _row(sid)
    metadata = load_persisted_runtime_metadata(committed["runtime_metadata_json"])
    assert metadata.total_calls == 551
    assert metadata.total_estimated_cost_usd == 12.5
    assert metadata.budget.spent_usd == 4.0
    with pytest.raises(TurnRequestIdentityError):
        append_turn(sid, "继续", turn, ["调查", "继续"], next_state, 1, "second")
    assert _row(sid) == committed
    backup = create_database_backup()
    with get_connection() as connection:
        connection.execute("DELETE FROM game_sessions")
    assert restore_database_backup(backup) == 1
    assert _row(sid) == committed
    assert runtime_metadata_from_legacy_state(get_session(sid)["world_state"]) == metadata


def test_runtime_metadata_rolls_back_with_turn_insert_failure(saved):
    sid, state, turn = saved
    before = _row(sid)
    changed = _legacy(state).model_copy(update={"schema_version": 13, "turn_index": 1})
    with get_connection() as connection:
        connection.execute("""
            CREATE TRIGGER reject_runtime_turn BEFORE INSERT ON session_turns
            BEGIN SELECT RAISE(ABORT, 'runtime insert failure'); END
        """)
    with pytest.raises(sqlite3.IntegrityError, match="runtime insert failure"):
        append_turn(sid, "调查", turn, ["调查"], changed, 0, "retry")
    assert _row(sid) == before
    with get_connection() as connection:
        assert connection.execute("SELECT COUNT(*) FROM session_turns").fetchone()[0] == 0
        connection.execute("DROP TRIGGER reject_runtime_turn")
    assert append_turn(sid, "调查", turn, ["调查"], changed, 0, "retry") == 1
    assert load_persisted_runtime_metadata(_row(sid)["runtime_metadata_json"]).total_calls == 550


@pytest.mark.parametrize("raw", ["{}", '{"schema_version": 1}', '{"schema_version": 2}', "invalid-json"])
def test_corrupt_or_future_metadata_is_not_silently_reset(saved, raw):
    sid, _, _ = saved
    live_backup = create_database_backup()
    with get_connection() as connection:
        connection.execute("UPDATE game_sessions SET runtime_metadata_json=? WHERE id=?", (raw, sid))
    corrupt_backup = create_database_backup()
    before = _row(sid)
    with pytest.raises(ValueError):
        get_session(sid)
    assert _row(sid) == before
    assert restore_database_backup(live_backup) == 1
    good = _row(sid)
    with pytest.raises(ValueError):
        restore_database_backup(corrupt_backup)
    assert _row(sid) == good
