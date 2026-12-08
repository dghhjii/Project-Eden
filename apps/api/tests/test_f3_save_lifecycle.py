"""F3-G cross-boundary regressions; all databases and providers are disposable."""
import hashlib
import json
import sqlite3

import pytest
from fastapi.testclient import TestClient

from app import main as main_module
from app.compat.legacy_runtime import runtime_metadata_from_legacy_state
from app.database import CURRENT_SCHEMA_VERSION, create_database_backup, get_connection
from app.domain.runtime import load_persisted_runtime_metadata
from app.services.state_transition import CURRENT_WORLD_STATE_SCHEMA_VERSION
from app.repositories.sessions import append_turn, create_session, get_session
from app.schemas import CacheMetrics, StateDelta, StoryTurn, WorldDefinition, WorldState
from app.services.decision_router import ActionRoute
from app.services.usage_tracking import append_runtime_usage


def _turn(text):
    return StoryTurn(chapter="回合测试", narration=text, speaker_name="莉雅",
                     speaker_role="引路人", dialogue=text)


def _rows(sid):
    with get_connection() as connection:
        session = dict(connection.execute(
            "SELECT * FROM game_sessions WHERE id=?", (sid,)
        ).fetchone())
        turns = [dict(row) for row in connection.execute(
            "SELECT * FROM session_turns WHERE session_id=? ORDER BY turn_index", (sid,)
        )]
        return session, turns


def _assert_consistent(sid, expected_count):
    session, turns = _rows(sid)
    assert session["turn_count"] == expected_count
    assert [row["turn_index"] for row in turns] == list(range(1, expected_count + 1))
    assert json.loads(session["history_json"]) == [row["player_action"] for row in turns]
    if turns:
        assert json.loads(session["current_turn_json"]) == json.loads(turns[-1]["turn_json"])
    state = WorldState.model_validate_json(session["world_state_json"])
    runtime = load_persisted_runtime_metadata(session["runtime_metadata_json"])
    assert state.turn_index == expected_count
    assert runtime_metadata_from_legacy_state(state) == runtime
    for row in turns:
        if row["request_id"] is not None:
            payload = json.dumps({"player_action": row["player_action"]},
                                 ensure_ascii=False, sort_keys=True, separators=(",", ":"))
            assert row["request_hash"] == hashlib.sha256(payload.encode("utf-8")).hexdigest()
    return runtime


@pytest.fixture
def restored_v4(tmp_path, monkeypatch):
    # Build a populated old-format fixture, not a downgrade path for user saves.
    monkeypatch.setenv("EDEN_DATABASE_PATH", str(tmp_path / "fixture-source.db"))
    world = WorldDefinition.model_validate({
        "id": "f3-lifecycle", "title": "港口存档", "tagline": "回归测试",
        "premise": "验证存档完整性", "setting": "测试环境",
        "protagonist_name": "莉雅", "protagonist_role": "引路人",
        "opening_narration": "故事开始。", "opening_line": "你好。",
        "world_bible": {
            "locations": [{"id": "harbor", "name": "港口", "description": "海边港口。"}],
            "characters": [{"id": "lyra", "name": "莉雅", "role": "引路人"}],
        },
    })
    created = create_session(world, _turn("开场"), source_text="第一章 港口\n\n港口的灯火在海雾中闪烁。",
                             source_name="fixture.txt")
    sid = created["session_id"]
    state = created["world_state"].model_copy(update={
        "turn_index": 1, "flags": {"legacy": "retained"},
        "model_usage_total_calls": 530, "total_estimated_cost_usd": 4.25,
        "unpriced_model_calls": 6, "budget_enabled": True, "budget_limit_usd": 10.0,
        "budget_tracking_started_turn": 1, "budget_spent_usd": 1.25,
        "budget_unpriced_calls": 2,
    }, deep=True)
    # Explicitly seed the historical legacy projection before first import;
    # cumulative old usage is not an incremental call batch.
    with get_connection() as connection:
        connection.execute(
            "UPDATE game_sessions SET world_state_json=?,runtime_metadata_json=NULL WHERE id=?",
            (state.model_copy(update={"turn_index": 0}).model_dump_json(), sid),
        )
    state = get_session(sid)["world_state"].model_copy(update={"turn_index": 1})
    assert append_turn(sid, "旧行动", _turn("旧回合"), ["旧行动"], state, 0, "legacy") == 1
    expected_runtime = _assert_consistent(sid, 1)
    old_path = tmp_path / "fixture-v4.sqlite3"
    old_path.write_bytes(create_database_backup())
    connection = sqlite3.connect(old_path)
    try:
        connection.execute("PRAGMA journal_mode=DELETE")
        for column in ("graded_audit_json", "graded_audit_action_id", "graded_audit_commitment",
                     "contest_audit_json", "contest_audit_action_id", "contest_audit_commitment",
                     "composition_audit_json", "composition_audit_action_id",
                     "composition_audit_commitment",
                     "accepted_state_commitment"):
            connection.execute(f"ALTER TABLE session_turns DROP COLUMN {column}")
        connection.execute("DROP TABLE world_reviews")
        connection.execute("ALTER TABLE game_sessions DROP COLUMN runtime_metadata_json")
        raw = json.loads(connection.execute(
            "SELECT world_state_json FROM game_sessions WHERE id=?", (sid,)
        ).fetchone()[0])
        raw["schema_version"] = 12
        connection.execute("UPDATE game_sessions SET world_state_json=? WHERE id=?",
                           (json.dumps(raw), sid))
        connection.execute("PRAGMA user_version=4")
        connection.commit()
    finally:
        connection.close()
    monkeypatch.setenv("EDEN_DATABASE_PATH", str(tmp_path / "restored.db"))
    client = TestClient(main_module.app, raise_server_exceptions=False)
    restore = client.post("/api/system/restore", content=old_path.read_bytes())
    assert restore.status_code == 200, restore.text
    assert restore.json() == {"restored": True, "session_count": 1}
    with get_connection() as connection:
        assert connection.execute("PRAGMA user_version").fetchone()[0] == CURRENT_SCHEMA_VERSION
        assert connection.execute("SELECT runtime_metadata_json FROM game_sessions").fetchone()[0] is None
    loaded = client.get(f"/api/sessions/{sid}")
    assert loaded.status_code == 200, loaded.text
    assert loaded.json()["world_state"]["schema_version"] == CURRENT_WORLD_STATE_SCHEMA_VERSION
    assert loaded.json()["world_state"]["flags"] == {"legacy": "retained"}
    assert loaded.json()["source_index"]["source_name"] == "fixture.txt"
    assert _assert_consistent(sid, 1) == expected_runtime
    return client, sid


@pytest.fixture
def mock_calls(monkeypatch):
    monkeypatch.setenv("EDEN_BUDGET_ENABLED", "true")
    monkeypatch.setenv("EDEN_SESSION_BUDGET_USD", "10")
    for prefix in ("EDEN_PRIMARY", "EDEN_JEV"):
        monkeypatch.setenv(prefix + "_INPUT_USD_PER_MILLION", "")
        monkeypatch.setenv(prefix + "_OUTPUT_USD_PER_MILLION", "")
    calls = []

    async def route(request, *, runtime_metadata):
        calls.append(("route", request.player_action))
        return ActionRoute(mode="deepseek", reason="test", estimated_cost_usd=0.1)

    async def story(request, *, runtime_metadata=None):
        calls.append(("story", request.player_action))
        return (
            _turn("已经到达不存在的目的地。"),
            StateDelta(
                time_advance_minutes=0, current_location_id="missing-location",
                events=[{"id": "record-action", "summary": "玩家执行了记录操作。",
                         "location_id": "harbor", "participant_character_ids": ["lyra"],
                         "flag_effects": [{"key": "action", "operation": "set",
                                           "value": request.player_action}]}],
                flags_set=[{"key": "action", "value": request.player_action,
                            "source_event_id": "record-action"}],
            ),
            "mock-story", CacheMetrics(estimated_cost_usd=0.25),
        )

    async def social(world, previous_state, next_state, turn_index, *, runtime_metadata, dispatcher=None):
        calls.append(("social", turn_index))
        return next_state, []

    monkeypatch.setattr(main_module, "route_player_action", route)
    monkeypatch.setattr(main_module, "direct_story_turn", story)
    monkeypatch.setattr(main_module, "run_jev_social_simulation", social)
    return calls


def test_migrated_save_failure_retry_backup_and_replay(restored_v4, mock_calls):
    client, sid = restored_v4
    url = f"/api/sessions/{sid}/turns"
    old = {"player_action": "旧行动", "request_id": "legacy"}
    assert client.post(url, json=old).json()["detail"]["code"] == "request_already_committed"
    assert mock_calls == []
    before = _rows(sid)
    payload = {"player_action": "探索", "request_id": "new"}
    with get_connection() as connection:
        connection.execute("""
            CREATE TRIGGER reject_lifecycle_insert BEFORE INSERT ON session_turns
            WHEN NEW.turn_index=2
            BEGIN SELECT RAISE(ABORT, 'injected lifecycle failure'); END
        """)
    assert client.post(url, json=payload).status_code == 500
    assert _rows(sid) == before
    assert len(mock_calls) == 3
    with get_connection() as connection:
        connection.execute("DROP TRIGGER reject_lifecycle_insert")
    committed = client.post(url, json=payload)
    assert committed.status_code == 200, committed.text
    response = committed.json()
    assert response["turn_index"] == 2
    assert response["world_state"]["current_location_id"] == "harbor"
    assert response["turn"]["chapter"] == "行动受阻 · 前往目的地"
    assert "当前地点仍是港口" in response["turn"]["narration"]
    assert response["world_state"]["flags"]["action"] == "探索"
    runtime = _assert_consistent(sid, 2)
    assert runtime.total_calls == 532
    assert runtime.total_estimated_cost_usd == 4.6
    assert runtime.budget.spent_usd == 1.6
    assert runtime.unpriced_calls == 6
    after = _rows(sid)
    assert len(mock_calls) == 6
    backup = client.get("/api/system/backup")
    assert backup.status_code == 200
    assert client.delete(f"/api/sessions/{sid}").status_code == 200
    assert client.post("/api/system/restore", content=backup.content).status_code == 200
    assert _rows(sid) == after
    loaded = client.get(f"/api/sessions/{sid}").json()
    assert loaded["current_turn"] == response["turn"]
    assert loaded["world_state"] == response["world_state"]
    assert loaded["history"] == ["旧行动", "探索"]
    assert loaded["source_index"]["source_name"] == "fixture.txt"
    duplicate = client.post(url, json=payload)
    assert duplicate.status_code == 409
    assert duplicate.json()["detail"]["code"] == "request_already_committed"
    conflict = client.post(url, json={**payload, "player_action": "不同"})
    assert conflict.status_code == 409
    assert conflict.json()["detail"]["code"] == "idempotency_conflict"
    assert _rows(sid) == after
    assert len(mock_calls) == 6


def test_stale_losing_turn_cannot_commit_runtime_or_identity(restored_v4, mock_calls, monkeypatch):
    client, sid = restored_v4
    url = f"/api/sessions/{sid}/turns"
    winner = []
    original = main_module.append_turn

    def interleave(**kwargs):
        # Independent committed candidate wins after the losing request performed
        # its provider work, but before the losing request's SQLite transaction.
        snapshot = get_session(sid)
        metadata = snapshot["runtime_metadata"]
        append_runtime_usage(metadata, turn_index=2, provider="primary",
                             task_type="story_turn", model="winner", usage=None,
                             estimated_cost_usd=0.5)
        state = snapshot["world_state"].model_copy(update={
            "turn_index": 2, "flags": {"legacy": "retained", "winner": "yes"}
        }, deep=True)
        assert original(sid, "胜出行动", _turn("胜出"), ["旧行动", "胜出行动"],
                        state, 1, "winner", runtime_metadata=metadata) == 2
        winner.append(_rows(sid))
        return original(**kwargs)

    monkeypatch.setattr(main_module, "append_turn", interleave)
    payload = {"player_action": "竞争失败行动", "request_id": "loser"}
    stale = client.post(url, json=payload)
    assert stale.status_code == 409
    assert isinstance(stale.json()["detail"], str)
    assert _rows(sid) == winner[0]
    assert [row["request_id"] for row in winner[0][1]] == ["legacy", "winner"]
    runtime = _assert_consistent(sid, 2)
    assert runtime.total_calls == 531
    assert runtime.total_estimated_cost_usd == 4.75
    assert runtime.budget.spent_usd == 1.75
    assert len(mock_calls) == 3
    monkeypatch.setattr(main_module, "append_turn", original)
    # An explicit new attempt after loading the winning snapshot can commit;
    # the rejected candidate never consumed its request ID or changed counters.
    assert client.get(f"/api/sessions/{sid}").json()["world_state"]["flags"]["winner"] == "yes"
    retry = client.post(url, json=payload)
    assert retry.status_code == 200, retry.text
    assert retry.json()["turn_index"] == 3
    runtime = _assert_consistent(sid, 3)
    assert runtime.total_calls == 533
    assert runtime.total_estimated_cost_usd == 5.1
    assert runtime.budget.spent_usd == 2.1
    assert [row["request_id"] for row in _rows(sid)[1]] == ["legacy", "winner", "loser"]



@pytest.mark.parametrize("request_id", ["restore-race", None])
def test_inflight_turn_cannot_cross_successful_restore(restored_v4, mock_calls, monkeypatch, request_id):
    from app.database import get_database_generation, restore_database_backup

    client, sid = restored_v4
    url = f"/api/sessions/{sid}/turns"
    backup = create_database_backup()
    before = _rows(sid)
    old_generation = get_session(sid)["database_generation"]
    original = main_module.append_turn
    restored = []

    def interleave(**kwargs):
        # Both snapshots have exactly the same session ID and turn_count.
        # Successful restore of even identical bytes must invalidate old work.
        assert kwargs["expected_database_generation"] == old_generation
        assert restore_database_backup(backup) == 1
        assert get_database_generation() != old_generation
        restored.append(_rows(sid))
        return original(**kwargs)

    monkeypatch.setattr(main_module, "append_turn", interleave)
    payload = {"player_action": "恢复前的旧计算"}
    if request_id is not None:
        payload["request_id"] = request_id
    rejected = client.post(url, json=payload)
    assert rejected.status_code == 409
    assert isinstance(rejected.json()["detail"], str)
    assert restored == [before]
    assert _rows(sid) == before
    assert len(mock_calls) == 3
    assert _assert_consistent(sid, 1).budget.spent_usd == 1.25
    monkeypatch.setattr(main_module, "append_turn", original)
    assert client.get(f"/api/sessions/{sid}").status_code == 200
    # Reusing an uncommitted ID after explicitly loading the restored timeline
    # is a new calculation, not a replay of the superseded candidate.
    fresh = client.post(url, json={"player_action": "恢复后的新行动",
                                   "request_id": request_id or "fresh"})
    assert fresh.status_code == 200, fresh.text
    assert fresh.json()["turn_index"] == 2
    assert fresh.json()["world_state"]["flags"]["action"] == "恢复后的新行动"
    runtime = _assert_consistent(sid, 2)
    assert runtime.total_calls == 532
    assert runtime.total_estimated_cost_usd == 4.6
    assert runtime.budget.spent_usd == 1.6
    assert [row["request_id"] for row in _rows(sid)[1]] == ["legacy", request_id or "fresh"]
    assert len(mock_calls) == 6


def test_generation_fence_precedes_request_identity_after_restore(restored_v4, mock_calls, monkeypatch):
    from app.database import restore_database_backup
    from app.repositories.sessions import check_turn_request

    client, sid = restored_v4
    backup = create_database_backup()
    before = _rows(sid)
    old_generation = get_session(sid)["database_generation"]

    def restore_then_preflight(*args, **kwargs):
        assert kwargs["expected_database_generation"] == old_generation
        assert restore_database_backup(backup) == 1
        return check_turn_request(*args, **kwargs)

    monkeypatch.setattr(main_module, "check_turn_request", restore_then_preflight)
    response = client.post(f"/api/sessions/{sid}/turns",
                           json={"player_action": "旧行动", "request_id": "legacy"})
    assert response.status_code == 409
    assert isinstance(response.json()["detail"], str)  # stale, not duplicate in new timeline
    assert mock_calls == []
    assert _rows(sid) == before


def test_backup_and_failed_restore_do_not_invalidate_generation(restored_v4, mock_calls, monkeypatch):
    from app import database as database_module

    client, sid = restored_v4
    before = _rows(sid)
    generation = get_session(sid)["database_generation"]
    backup = create_database_backup()
    assert database_module.get_database_generation() == generation
    with pytest.raises(ValueError):
        database_module.restore_database_backup(b"invalid backup")
    assert database_module.get_database_generation() == generation
    original_replace = database_module.os.replace

    def fail_replace(*args, **kwargs):
        raise OSError("injected replacement failure")

    monkeypatch.setattr(database_module.os, "replace", fail_replace)
    with pytest.raises(OSError, match="injected replacement failure"):
        database_module.restore_database_backup(backup)
    monkeypatch.setattr(database_module.os, "replace", original_replace)
    assert database_module.get_database_generation() == generation
    assert _rows(sid) == before
    response = client.post(f"/api/sessions/{sid}/turns",
                           json={"player_action": "正常继续", "request_id": "after-failure"})
    assert response.status_code == 200, response.text
    assert _assert_consistent(sid, 2).total_calls == 532
    assert len(mock_calls) == 3


@pytest.mark.parametrize("corruption", ["duplicate_history", "revision_mismatch"])
def test_rejected_turn_revision_never_commits_or_consumes_request(restored_v4, mock_calls, corruption):
    from app.database import restore_database_backup

    client, sid = restored_v4
    backup = create_database_backup()
    valid = _rows(sid)
    raw = json.loads(valid[0]["world_state_json"])
    if corruption == "duplicate_history":
        raw["events"].append(dict(raw["events"][0]))
    else:
        raw["turn_index"] = 0
    with get_connection() as connection:
        connection.execute("UPDATE game_sessions SET world_state_json=? WHERE id=?",
                           (json.dumps(raw), sid))
    snapshot = get_session(sid)
    before = _rows(sid)
    payload = {"player_action": "验证失败", "request_id": "rejected-revision"}
    url = f"/api/sessions/{sid}/turns"
    result = client.post(url, json=payload)
    assert result.status_code == 409, result.text
    assert "本回合未提交" in result.json()["detail"]
    assert _rows(sid) == before
    assert [row["request_id"] for row in before[1]] == ["legacy"]
    assert load_persisted_runtime_metadata(before[0]["runtime_metadata_json"]).total_calls == 530
    assert len(mock_calls) == (2 if corruption == "duplicate_history" else 0)
    if corruption == "duplicate_history":
        ephemeral = client.post("/api/game/turn", json={
            "world": snapshot["world"].model_dump(mode="json"),
            "world_state": snapshot["world_state"].model_dump(mode="json"),
            "history": snapshot["history"], "player_action": "验证失败",
        })
        assert ephemeral.status_code == 409, ephemeral.text
        assert len(mock_calls) == 3  # no background call on failed primary transition
    assert restore_database_backup(backup) == 1
    fresh = client.post(url, json=payload)
    assert fresh.status_code == 200, fresh.text
    runtime = _assert_consistent(sid, 2)
    assert runtime.total_calls == 532
    assert runtime.budget.spent_usd == 1.6
    assert [row["request_id"] for row in _rows(sid)[1]] == ["legacy", "rejected-revision"]


@pytest.mark.parametrize("candidate_revision", [1, 3])
def test_repository_rejects_invalid_turn_revision_atomically(restored_v4, candidate_revision):
    client, sid = restored_v4
    before = _rows(sid)
    snapshot = get_session(sid)
    runtime = snapshot["runtime_metadata"]
    append_runtime_usage(runtime, turn_index=2, provider="primary",
                         task_type="story_turn", model="test", usage=None,
                         estimated_cost_usd=0.25)
    candidate = snapshot["world_state"].model_copy(update={"turn_index": candidate_revision}, deep=True)
    assert append_turn(sid, "错误回合", _turn("错误回合"), ["旧行动", "错误回合"],
                       candidate, 1, "wrong", runtime_metadata=runtime) is None
    assert _rows(sid) == before
    correct = candidate.model_copy(update={"turn_index": 2})
    assert append_turn(sid, "正确回合", _turn("正确回合"), ["旧行动", "正确回合"],
                       correct, 1, "wrong", runtime_metadata=runtime) == 2
    assert _assert_consistent(sid, 2).total_calls == 531


def test_background_revision_mismatch_cannot_commit_saved_turn(restored_v4, mock_calls, monkeypatch):
    client, sid = restored_v4
    before = _rows(sid)
    original = main_module.run_jev_social_simulation

    async def wrong_revision(world, previous, next_state, turn_index, *, runtime_metadata=None, dispatcher=None):
        state, warnings = await original(world, previous, next_state, turn_index,
                                         runtime_metadata=runtime_metadata, dispatcher=dispatcher)
        return state.model_copy(update={"turn_index": previous.turn_index}), warnings

    monkeypatch.setattr(main_module, "run_jev_social_simulation", wrong_revision)
    payload = {"player_action": "行动", "request_id": "background-revision"}
    url = f"/api/sessions/{sid}/turns"
    rejected = client.post(url, json=payload)
    assert rejected.status_code == 409, rejected.text
    assert _rows(sid) == before
    monkeypatch.setattr(main_module, "run_jev_social_simulation", original)
    assert client.post(url, json=payload).status_code == 200
    assert _assert_consistent(sid, 2).total_calls == 532
