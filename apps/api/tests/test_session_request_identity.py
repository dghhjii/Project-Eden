import hashlib
import json
import sqlite3

import pytest
from fastapi.testclient import TestClient

from app import main as main_module
from app.database import get_connection
from app.repositories.sessions import (
    TurnRequestIdentityError,
    append_turn,
    check_turn_request,
    create_session,
    get_session,
)
from app.schemas import CacheMetrics, StateDelta, StoryTurn, WorldDefinition
from app.services.decision_router import ActionRoute


@pytest.fixture
def world():
    return WorldDefinition(
        id="request-world",
        title="请求测试世界",
        tagline="幂等测试",
        premise="验证同一行动最多提交一次。",
        setting="测试存档。",
        protagonist_name="主角",
        protagonist_role="探索者",
        opening_narration="故事开始。",
        opening_line="你好。",
    )


def _turn(dialogue="你好。"):
    return StoryTurn(
        chapter="测试章节",
        narration="测试叙述。",
        speaker_name="主角",
        speaker_role="探索者",
        dialogue=dialogue,
    )


@pytest.fixture
def saved(tmp_path, monkeypatch, world):
    monkeypatch.setenv("EDEN_DATABASE_PATH", str(tmp_path / "requests.db"))
    return create_session(world, _turn())


def _append(saved, action, request_id, expected=0):
    return append_turn(
        session_id=saved["session_id"],
        player_action=action,
        turn=_turn(action),
        history=[action],
        world_state=saved["world_state"].model_copy(
            update={"turn_index": expected + 1}, deep=True
        ),
        expected_turn_count=expected,
        request_id=request_id,
    )


def _rows(session_id):
    with get_connection() as connection:
        session = dict(connection.execute(
            "SELECT * FROM game_sessions WHERE id = ?", (session_id,)
        ).fetchone())
        turns = [dict(row) for row in connection.execute(
            "SELECT * FROM session_turns WHERE session_id = ? ORDER BY turn_index",
            (session_id,),
        )]
    return session, turns


def test_repository_preflight_and_final_recheck_precede_stale_guard(saved):
    sid = saved["session_id"]
    action = "调查线索"
    # Both candidates can pass the read-only preflight before either commits.
    check_turn_request(sid, "same", action)
    check_turn_request(sid, "same", action)
    assert _append(saved, action, "same") == 1
    before = _rows(sid)
    for candidate, code in [
        (action, "request_already_committed"),
        (action + " ", "idempotency_conflict"),
    ]:
        with pytest.raises(TurnRequestIdentityError) as preflight:
            check_turn_request(sid, "same", candidate)
        assert preflight.value.code == code
        with pytest.raises(TurnRequestIdentityError) as commit:
            _append(saved, candidate, "same")
        assert commit.value.code == code
        assert commit.value.turn_index == 1
    assert _append(saved, "其他行动", "different") is None
    assert _rows(sid) == before
    expected_hash = hashlib.sha256(json.dumps(
        {"player_action": action}, ensure_ascii=False,
        sort_keys=True, separators=(",", ":")
    ).encode("utf-8")).hexdigest()
    assert before[1][0]["request_id"] == "same"
    assert before[1][0]["request_hash"] == expected_hash
    assert get_session(sid)["turn_count"] == 1


def test_request_id_is_session_scoped_and_legacy_requests_stay_nullable(saved, world):
    other = create_session(world, _turn())
    assert _append(saved, "行动 A", "same") == 1
    assert _append(other, "行动 B", "same") == 1
    assert _append(other, "旧客户端", None, expected=1) == 2
    assert _append(other, "旧客户端", None, expected=2) == 3
    _, turns = _rows(other["session_id"])
    assert [(row["request_id"], row["request_hash"]) for row in turns[1:]] == [
        (None, None), (None, None)
    ]


def test_failed_insert_rolls_back_identity_and_allows_retry(saved):
    sid = saved["session_id"]
    before = _rows(sid)
    with get_connection() as connection:
        connection.execute("""
            CREATE TRIGGER reject_request_insert
            BEFORE INSERT ON session_turns
            BEGIN
                SELECT RAISE(ABORT, 'forced identity insert failure');
            END
        """)
    with pytest.raises(sqlite3.IntegrityError, match="forced identity insert failure"):
        _append(saved, "调查", "retry")
    assert _rows(sid) == before
    check_turn_request(sid, "retry", "调查")
    with get_connection() as connection:
        connection.execute("DROP TRIGGER reject_request_insert")
    assert _append(saved, "调查", "retry") == 1


@pytest.fixture
def mock_providers(monkeypatch):
    calls = []

    async def route(request, *, runtime_metadata=None):
        calls.append("route")
        return ActionRoute(mode="deepseek", reason="no_unambiguous_local_rule", disposition="display")

    async def story(request, *, runtime_metadata=None):
        calls.append("story")
        return _turn("新回合"), StateDelta(time_advance_minutes=0), "test-model", CacheMetrics()

    async def social(_world, _current_state, next_state, _turn_index, *, runtime_metadata=None, dispatcher=None):
        calls.append("social")
        return next_state, []

    monkeypatch.setattr(main_module, "route_player_action", route)
    monkeypatch.setattr(main_module, "direct_story_turn", story)
    monkeypatch.setattr(main_module, "run_jev_social_simulation", social)
    return calls


def test_api_duplicate_and_conflict_do_not_call_providers_again(saved, mock_providers):
    sid = saved["session_id"]
    client = TestClient(main_module.app)
    url = f"/api/sessions/{sid}/turns"
    payload = {"player_action": "调查", "request_id": "api-request"}
    assert client.post(url, json=payload).status_code == 200
    before = _rows(sid)
    assert mock_providers == ["route", "story", "social"]
    duplicate = client.post(url, json=payload)
    assert duplicate.status_code == 409
    detail = duplicate.json()["detail"]
    assert detail["code"] == "request_already_committed"
    assert detail["turn_index"] == 1
    assert detail["reload_required"] is True
    conflict = client.post(url, json={**payload, "player_action": "交谈"})
    assert conflict.status_code == 409
    assert conflict.json()["detail"]["code"] == "idempotency_conflict"
    assert mock_providers == ["route", "story", "social"]
    assert _rows(sid) == before
    assert client.post(url, json={"player_action": "旧客户端"}).status_code == 200
    assert get_session(sid)["turn_count"] == 2


@pytest.mark.parametrize("winning_action,expected_code", [
    ("调查", "request_already_committed"),
    ("交谈", "idempotency_conflict"),
])
def test_api_commit_race_rechecks_identity(saved, mock_providers, monkeypatch,
                                          winning_action, expected_code):
    sid = saved["session_id"]
    original = main_module.append_turn

    def interleaved_append(**kwargs):
        # Commit an independent candidate after the API preflight but before
        # the losing candidate enters its final transaction.
        assert _append(saved, winning_action, "race") == 1
        return original(**kwargs)

    monkeypatch.setattr(main_module, "append_turn", interleaved_append)
    response = TestClient(main_module.app).post(
        f"/api/sessions/{sid}/turns",
        json={"player_action": "调查", "request_id": "race"},
    )
    assert response.status_code == 409
    assert response.json()["detail"]["code"] == expected_code
    session, turns = _rows(sid)
    assert session["turn_count"] == 1
    assert len(turns) == 1
    assert turns[0]["player_action"] == winning_action


@pytest.mark.parametrize("request_id", ["", " ", "a" * 129, "a/b", 123])
def test_api_rejects_invalid_request_ids_before_provider_work(saved, mock_providers, request_id):
    sid = saved["session_id"]
    response = TestClient(main_module.app).post(
        f"/api/sessions/{sid}/turns",
        json={"player_action": "调查", "request_id": request_id},
    )
    assert response.status_code == 422
    assert mock_providers == []
    assert _rows(sid)[1] == []


def test_preference_identity_legacy_hash_and_transaction_recheck(saved):
    sid = saved["session_id"]
    action = "调查"
    check_turn_request(sid, "preference-race", action, director_preference="no_intervention")
    check_turn_request(sid, "preference-race", action)
    assert append_turn(
        session_id=sid, player_action=action, turn=_turn(), history=[action],
        world_state=saved["world_state"].model_copy(update={"turn_index": 1}, deep=True),
        expected_turn_count=0, request_id="preference-race",
        director_preference="no_intervention",
    ) == 1
    before = _rows(sid)
    expected = hashlib.sha256(json.dumps(
        {"player_action": action, "director_preference": "no_intervention"},
        ensure_ascii=False, sort_keys=True, separators=(",", ":"),
    ).encode("utf-8")).hexdigest()
    assert before[1][0]["request_hash"] == expected
    with pytest.raises(TurnRequestIdentityError) as duplicate:
        check_turn_request(sid, "preference-race", action, director_preference="no_intervention")
    assert duplicate.value.code == "request_already_committed"
    with pytest.raises(TurnRequestIdentityError) as conflict:
        check_turn_request(sid, "preference-race", action)
    assert conflict.value.code == "idempotency_conflict"
    with pytest.raises(TurnRequestIdentityError) as commit:
        _append(saved, action, "preference-race")
    assert commit.value.code == "idempotency_conflict"
    assert _rows(sid) == before
