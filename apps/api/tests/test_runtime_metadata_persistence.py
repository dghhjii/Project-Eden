import json
import sqlite3

import pytest

from app.compat.legacy_runtime import runtime_metadata_from_legacy_state
from app.database import create_database_backup, get_connection, restore_database_backup
from app.domain.runtime import load_persisted_runtime_metadata
from app.services.state_transition import CURRENT_WORLD_STATE_SCHEMA_VERSION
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
    assert first.schema_version == CURRENT_WORLD_STATE_SCHEMA_VERSION
    assert load_persisted_runtime_metadata(row["runtime_metadata_json"]) == expected
    assert first.model_usage_total_calls == 550
    assert first.budget_spent_usd == 3.75
    assert get_session(sid)["world_state"] == first
    assert _row(sid) == row
    assert restore_database_backup(legacy_backup) == 1
    assert _row(sid)["runtime_metadata_json"] is None
    assert get_session(sid)["world_state"] == first
    assert load_persisted_runtime_metadata(_row(sid)["runtime_metadata_json"]) == expected


def _import_historical_fixture(sid, state):
    # The 550 historical calls are an imported legacy ledger, not new calls
    # performed in one turn. Preserve the intended old-save fixture semantics.
    legacy = _legacy(state)
    with get_connection() as connection:
        connection.execute(
            "UPDATE game_sessions SET world_state_json=?,runtime_metadata_json=NULL WHERE id=?",
            (legacy.model_dump_json(), sid),
        )
    return get_session(sid)["world_state"]


def test_authoritative_metadata_repairs_stale_projection_and_survives_restore(saved, monkeypatch):
    sid, state, turn = saved
    current = _import_historical_fixture(sid, state).model_copy(update={"turn_index": 1})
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
    # Exercise a real incremental usage write, not a synthetic import
    # masquerading as a new turn. Rollback must preserve the old authority.
    from app.services.usage_tracking import append_runtime_usage
    snapshot = get_session(sid)
    runtime = snapshot["runtime_metadata"]
    append_runtime_usage(runtime, turn_index=1, provider="primary",
                         task_type="story_turn", model="test", usage=None,
                         estimated_cost_usd=0.25)
    changed = state.model_copy(update={"turn_index": 1}, deep=True)
    before = _row(sid)
    with get_connection() as connection:
        connection.execute("""
            CREATE TRIGGER reject_runtime_turn BEFORE INSERT ON session_turns
            BEGIN SELECT RAISE(ABORT, 'runtime insert failure'); END
        """)
    with pytest.raises(sqlite3.IntegrityError, match="runtime insert failure"):
        append_turn(sid, "调查", turn, ["调查"], changed, 0, "retry", runtime_metadata=runtime)
    assert _row(sid) == before
    with get_connection() as connection:
        assert connection.execute("SELECT COUNT(*) FROM session_turns").fetchone()[0] == 0
        connection.execute("DROP TRIGGER reject_runtime_turn")
    assert append_turn(sid, "调查", turn, ["调查"], changed, 0, "retry", runtime_metadata=runtime) == 1
    assert load_persisted_runtime_metadata(_row(sid)["runtime_metadata_json"]) == runtime
    assert get_session(sid)["world_state"].total_estimated_cost_usd == 0.25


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



def test_explicit_runtime_commit_overrides_stale_world_projection(saved):
    from app.services.usage_tracking import append_runtime_usage

    sid, state, turn = saved
    snapshot = get_session(sid)
    runtime = snapshot["runtime_metadata"]
    append_runtime_usage(runtime, turn_index=1, provider="primary",
                         task_type="story_turn", model="test", usage=None,
                         estimated_cost_usd=0.25)
    stale = state.model_copy(update={"turn_index": 1}, deep=True)
    assert stale.model_usage_total_calls == 0
    assert append_turn(sid, "调查", turn, ["调查"], stale, 0, "typed",
                       runtime_metadata=runtime) == 1
    after = get_session(sid)
    assert after["runtime_metadata"] == runtime
    assert after["world_state"].model_usage_total_calls == 1
    assert after["world_state"].total_estimated_cost_usd == 0.25
    assert stale.model_usage_total_calls == 0
    assert load_persisted_runtime_metadata(_row(sid)["runtime_metadata_json"]) == runtime


def test_saved_turn_uses_one_authoritative_runtime_ledger_across_consumers(saved, monkeypatch):
    from app import main as main_module
    from app.schemas import CacheMetrics, StateDelta
    from app.services.decision_router import ActionRoute
    from app.services.usage_tracking import append_runtime_usage
    from fastapi.testclient import TestClient

    sid, state, turn = saved
    monkeypatch.setenv("EDEN_BUDGET_ENABLED", "true")
    monkeypatch.setenv("EDEN_SESSION_BUDGET_USD", "10")
    for prefix in ("EDEN_PRIMARY", "EDEN_JEV"):
        monkeypatch.setenv(prefix + "_INPUT_USD_PER_MILLION", "")
        monkeypatch.setenv(prefix + "_OUTPUT_USD_PER_MILLION", "")
    seen = []

    async def route(request, *, runtime_metadata):
        seen.append(runtime_metadata)
        assert runtime_metadata.total_calls == 0
        return ActionRoute(mode="deepseek", reason="test", estimated_cost_usd=0.1)

    async def story(request, *, runtime_metadata):
        assert runtime_metadata is seen[0]
        assert runtime_metadata.total_calls == 1
        assert runtime_metadata.budget.spent_usd == 0.1
        return turn, StateDelta(time_advance_minutes=0), "test-model", CacheMetrics(
            estimated_cost_usd=0.2
        )

    async def social(world, previous, next_state, turn_index, *, runtime_metadata, dispatcher=None):
        assert runtime_metadata is seen[0]
        assert runtime_metadata.total_calls == 2
        assert runtime_metadata.budget.spent_usd == 0.3
        append_runtime_usage(runtime_metadata, turn_index=turn_index, provider="jev",
                             task_type="social_simulation", model="test", usage=None,
                             estimated_cost_usd=0.4)
        # Deliberately stale projection cannot erase accepted technical usage.
        return next_state.model_copy(update={
            "model_usage": [], "model_usage_total_calls": 0,
            "total_estimated_cost_usd": 0.0, "budget_spent_usd": 0.0,
        }), []

    monkeypatch.setattr(main_module, "route_player_action", route)
    monkeypatch.setattr(main_module, "direct_story_turn", story)
    monkeypatch.setattr(main_module, "run_jev_social_simulation", social)
    client = TestClient(main_module.app)
    url = f"/api/sessions/{sid}/turns"
    payload = {"player_action": "调查", "request_id": "typed-api"}
    result = client.post(url, json=payload)
    assert result.status_code == 200, result.text
    response_state = result.json()["world_state"]
    assert response_state["model_usage_total_calls"] == 3
    assert response_state["budget_spent_usd"] == 0.7
    after = _row(sid)
    runtime = load_persisted_runtime_metadata(after["runtime_metadata_json"])
    assert runtime.total_calls == 3
    assert runtime.budget.spent_usd == 0.7
    assert [entry.task_type for entry in runtime.usage_ledger] == [
        "action_routing", "story_turn", "social_simulation",
    ]
    duplicate = client.post(url, json=payload)
    assert duplicate.status_code == 409
    assert duplicate.json()["detail"]["code"] == "request_already_committed"
    assert _row(sid) == after
    assert len(seen) == 1
    backup = create_database_backup()
    assert restore_database_backup(backup) == 1
    loaded = client.get(f"/api/sessions/{sid}").json()
    assert "runtime_metadata" not in loaded  # unchanged public wire contract
    assert loaded["world_state"] == response_state
    assert get_session(sid)["runtime_metadata"] == runtime


def _seed_authority(saved):
    sid, state, turn = saved
    changed = _import_historical_fixture(sid, state).model_copy(update={"turn_index": 1})
    assert append_turn(sid, "调查", turn, ["调查"], changed, 0, "seed") == 1
    row = _row(sid)
    return sid, turn, row, load_persisted_runtime_metadata(row["runtime_metadata_json"])


def _write_raw(sid, *, state_json=None, metadata_json=None):
    with get_connection() as connection:
        if state_json is not None:
            connection.execute("UPDATE game_sessions SET world_state_json=? WHERE id=?", (state_json, sid))
        if metadata_json is not None:
            connection.execute("UPDATE game_sessions SET runtime_metadata_json=? WHERE id=?", (metadata_json, sid))


@pytest.mark.parametrize("projection", ["negative", "wrong_types", "missing", "oversized", "stale", "nonfinite"])
def test_authoritative_runtime_repairs_malformed_legacy_projection_and_restore(saved, projection):
    sid, _, before, authority = _seed_authority(saved)
    raw = json.loads(before["world_state_json"])
    if projection == "negative":
        raw.update(model_usage_total_calls=-1, budget_spent_usd=-8, unpriced_model_calls=-3)
    elif projection == "wrong_types":
        raw.update(model_usage={"bad":"ledger"}, budget_enabled={"bad":True}, budget_limit_usd="invalid")
    elif projection == "missing":
        for key in ("model_usage","model_usage_total_calls","total_estimated_cost_usd",
                    "unpriced_model_calls","budget_enabled","budget_limit_usd",
                    "budget_tracking_started_turn","budget_spent_usd","budget_unpriced_calls"):
            raw.pop(key)
    elif projection == "oversized":
        raw["model_usage"] = [{"untrusted":"value"}] * 501
    elif projection == "nonfinite":
        raw.update(budget_spent_usd=float("inf"), total_estimated_cost_usd=float("nan"))
    else:
        raw.update(model_usage=[],model_usage_total_calls=99999,budget_spent_usd=99999)
    # Use deliberately noncanonical formatting to prove repair never rewrites
    # already-authoritative serialized metadata.
    authority_json = json.dumps(authority.model_dump(mode="json"), indent=2)
    _write_raw(sid,state_json=json.dumps(raw),metadata_json=authority_json)
    broken = create_database_backup()
    assert get_session(sid)["runtime_metadata"] == authority
    loaded = get_session(sid)["world_state"]
    assert runtime_metadata_from_legacy_state(loaded) == authority
    assert loaded.flags == {"story":"retained"}
    repaired = _row(sid)
    assert repaired["runtime_metadata_json"] == authority_json
    assert repaired["updated_at"] == before["updated_at"]
    assert json.loads(repaired["world_state_json"])["model_usage_total_calls"] == 550
    assert get_session(sid)["world_state"] == loaded
    assert _row(sid) == repaired
    assert restore_database_backup(broken) == 1
    assert get_session(sid)["world_state"] == loaded
    assert _row(sid) == repaired


@pytest.mark.parametrize("case", ["missing_budget", "missing_entry", "future", "duplicate", "nonfinite",
                                  "overflow", "wrong_counter", "json_null", "bad_world_version", "bad_world_fact"])
def test_runtime_corrupt_nonnull_or_unrecoverable_world_never_overwrites_live_backup(saved, monkeypatch, case):
    from fastapi.testclient import TestClient
    from app import main as main_module
    from app.database import get_database_generation
    sid, _, before, authority = _seed_authority(saved)
    good = create_database_backup()
    payload = authority.model_dump(mode="json")
    raw = None
    if case == "missing_budget":
        del payload["budget"]["spent_usd"]
    elif case == "missing_entry":
        del payload["usage_ledger"][0]["input_tokens"]
    elif case == "future":
        payload["schema_version"] = 2
    elif case == "duplicate":
        raw = json.dumps(payload).replace('"total_calls": 550','"total_calls": 1, "total_calls": 550')
    elif case == "nonfinite":
        payload["budget"]["spent_usd"] = float("inf")
    elif case == "overflow":
        raw = json.dumps(payload).replace('"total_estimated_cost_usd": 12.25','"total_estimated_cost_usd": 1e999')
    elif case == "wrong_counter":
        payload["total_calls"] = "550"
    elif case == "json_null":
        raw = "null"
    else:
        state = json.loads(before["world_state_json"])
        if case == "bad_world_version":
            # A snapshot from a newer build must be refused, so the fixture has
            # to be one version ahead of the current constant.
            state["schema_version"] = CURRENT_WORLD_STATE_SCHEMA_VERSION + 1
        else:
            state["flags"] = ["bad"]
        _write_raw(sid,state_json=json.dumps(state))
    if not case.startswith("bad_world"):
        _write_raw(sid,metadata_json=raw if raw is not None else json.dumps(payload))
    corrupt = _row(sid)
    backup = create_database_backup()
    async def forbidden(*args, **kwargs):
        raise AssertionError("No provider should be reached for a corrupt save")
    monkeypatch.setattr(main_module,"route_player_action",forbidden)
    monkeypatch.setattr(main_module,"direct_story_turn",forbidden)
    monkeypatch.setattr(main_module,"run_jev_social_simulation",forbidden)
    client = TestClient(main_module.app,raise_server_exceptions=False)
    with pytest.raises(ValueError):
        get_session(sid)
    assert client.get(f"/api/sessions/{sid}").status_code == 409
    assert client.post(f"/api/sessions/{sid}/turns",json={
        "player_action":"继续","request_id":"bad-authority"}).status_code == 409
    assert _row(sid) == corrupt
    assert restore_database_backup(good) == 1
    live = _row(sid)
    epoch = get_database_generation()
    with pytest.raises(ValueError):
        restore_database_backup(backup)
    assert _row(sid) == live and get_database_generation() == epoch


@pytest.mark.parametrize("case", [
    "legacy_stale", "typed_stale", "typed_conflict", "legacy_conflict", "corrupt_prior",
    "inflated_legacy", "inflated_typed", "wrong_turn", "cost_inflation", "unpriced_inflation",
])
def test_runtime_commit_rejects_regression_or_conflict_inside_transaction(saved, case):
    sid, turn, before, authority = _seed_authority(saved)
    snapshot = get_session(sid)
    candidate = snapshot["world_state"].model_copy(update={"turn_index":2},deep=True)
    typed = authority.model_copy(deep=True)
    if case in {"legacy_stale","typed_stale"}:
        candidate.model_usage = []
        candidate.model_usage_total_calls = 0
        candidate.total_estimated_cost_usd = 0
        candidate.unpriced_model_calls = 0
        candidate.budget_spent_usd = 0
        candidate.budget_unpriced_calls = 0
        typed = runtime_metadata_from_legacy_state(candidate)
    elif case in {"typed_conflict","legacy_conflict"}:
        candidate.model_usage[0].model = "rewritten-history"
        typed.usage_ledger[0].model = "rewritten-history"
    elif case in {"inflated_legacy","inflated_typed"}:
        candidate.model_usage_total_calls += 600
        typed.total_calls += 600
    elif case in {"wrong_turn","cost_inflation","unpriced_inflation"}:
        from app.services.usage_tracking import append_runtime_usage
        append_runtime_usage(typed,turn_index=1 if case=="wrong_turn" else 2,
                             provider="primary",task_type="story_turn",model="new",
                             usage=None,estimated_cost_usd=0.25)
        if case=="cost_inflation":
            typed.total_estimated_cost_usd += 10
        if case=="unpriced_inflation":
            typed.unpriced_calls += 1
    else:
        _write_raw(sid,metadata_json='{"schema_version":1}')
        before = _row(sid)
    kwargs = {"runtime_metadata":typed} if case not in {
        "legacy_stale","legacy_conflict","inflated_legacy"
    } else {}
    if case == "corrupt_prior":
        with pytest.raises(ValueError):
            append_turn(sid,"继续",turn,["调查","继续"],candidate,1,"next",**kwargs)
    else:
        assert append_turn(sid,"继续",turn,["调查","继续"],candidate,1,"next",**kwargs) is None
    assert _row(sid) == before
    with get_connection() as connection:
        assert connection.execute("SELECT COUNT(*) FROM session_turns WHERE session_id=?",(sid,)).fetchone()[0] == 1


def test_runtime_legacy_null_does_not_import_corrupt_projection(saved):
    sid, _, before, _ = _seed_authority(saved)
    good = create_database_backup()
    raw = json.loads(before["world_state_json"])
    raw["budget_spent_usd"] = -1
    with get_connection() as connection:
        connection.execute("UPDATE game_sessions SET world_state_json=?,runtime_metadata_json=NULL WHERE id=?",
                           (json.dumps(raw),sid))
    corrupt = _row(sid)
    bad_backup = create_database_backup()
    with pytest.raises(ValueError):
        get_session(sid)
    assert _row(sid) == corrupt
    assert restore_database_backup(good) == 1
    live = _row(sid)
    with pytest.raises(ValueError):
        restore_database_backup(bad_backup)
    assert _row(sid) == live


def test_runtime_repair_transaction_failure_does_not_mix_metadata(saved):
    sid, _, before, authority = _seed_authority(saved)
    state = json.loads(before["world_state_json"])
    state["model_usage_total_calls"] = -1
    _write_raw(sid,state_json=json.dumps(state))
    bad = _row(sid)
    with get_connection() as connection:
        connection.execute("CREATE TRIGGER fail_projection BEFORE UPDATE ON game_sessions BEGIN SELECT RAISE(ABORT, 'projection write failure'); END")
    with pytest.raises(sqlite3.IntegrityError,match="projection write failure"):
        get_session(sid)
    assert _row(sid) == bad
    with get_connection() as connection:
        connection.execute("DROP TRIGGER fail_projection")
    assert get_session(sid)["runtime_metadata"] == authority
    assert _row(sid)["runtime_metadata_json"] == before["runtime_metadata_json"]

def test_runtime_full_ledger_continuation_and_budget_policy(saved, monkeypatch):
    from app.services.budget_manager import prepare_runtime_budget
    from app.services.usage_tracking import append_runtime_usage
    from app.compat.legacy_runtime import project_runtime_metadata_to_legacy_state
    sid, state, turn = saved
    original = runtime_metadata_from_legacy_state(_legacy(state))
    original.usage_ledger = [
        original.usage_ledger[0].model_copy(update={"id":f"old-{i}"}) for i in range(500)
    ]
    original.total_calls = 900
    original.total_estimated_cost_usd = 99.0
    projected = project_runtime_metadata_to_legacy_state(state,original)
    _write_raw(sid,state_json=projected.model_dump_json(),metadata_json=original.model_dump_json())
    monkeypatch.setenv("EDEN_BUDGET_ENABLED","false")
    runtime = prepare_runtime_budget(original,0)
    append_runtime_usage(runtime,turn_index=1,provider="primary",task_type="story_turn",
                         model="test",usage=None,estimated_cost_usd=0.25)
    assert len(runtime.usage_ledger)==500 and runtime.usage_ledger[0].id=="old-1"
    candidate = projected.model_copy(update={"turn_index":1},deep=True)
    assert append_turn(sid,"继续",turn,["继续"],candidate,0,"bounded",
                       runtime_metadata=runtime,expected_runtime_metadata=original)==1
    committed = get_session(sid)["runtime_metadata"]
    assert committed.total_calls==901 and committed.total_estimated_cost_usd==99.25
    assert committed.budget.spent_usd==original.budget.spent_usd
    assert committed.usage_ledger==runtime.usage_ledger


def test_runtime_api_same_revision_authority_conflict_does_not_commit(saved,monkeypatch):
    from app import main as main_module
    from app.schemas import StateDelta,CacheMetrics
    from app.services.decision_router import ActionRoute
    from fastapi.testclient import TestClient
    sid,_,_,authority = _seed_authority(saved)
    async def route(request,*,runtime_metadata):
        return ActionRoute(mode="deepseek",reason="test")
    async def story(request,*,runtime_metadata):
        # Another writer changed the authority without advancing the turn.
        # The candidate still owns its original snapshot, so fail closed.
        changed = authority.model_copy(deep=True)
        changed.budget.limit_usd = 30
        _write_raw(sid,metadata_json=changed.model_dump_json())
        return saved[2],StateDelta(time_advance_minutes=0),"mock",CacheMetrics(estimated_cost_usd=0.25)
    async def social(world,previous,next_state,turn_index,*,runtime_metadata, dispatcher=None):
        return next_state,[]
    monkeypatch.setattr(main_module,"route_player_action",route)
    monkeypatch.setattr(main_module,"direct_story_turn",story)
    monkeypatch.setattr(main_module,"run_jev_social_simulation",social)
    response=TestClient(main_module.app).post(f"/api/sessions/{sid}/turns",json={
        "player_action":"继续","request_id":"stale-authority"})
    assert response.status_code==409
    assert _row(sid)["turn_count"]==1
    assert load_persisted_runtime_metadata(_row(sid)["runtime_metadata_json"]).budget.limit_usd==30
    with get_connection() as connection:
        assert connection.execute("SELECT COUNT(*) FROM session_turns WHERE session_id=?",(sid,)).fetchone()[0]==1

@pytest.mark.parametrize("case", ["valid", "stale", "corrupt", "insert_failure"])
def test_runtime_direct_legacy_null_commit_imports_stored_authority_atomically(saved, case):
    from app.services.usage_tracking import append_model_usage
    sid, state, turn = saved
    old = _legacy(state)
    raw = old.model_dump(mode="json")
    if case == "corrupt":
        raw["budget_spent_usd"] = -1
    with get_connection() as connection:
        connection.execute(
            "UPDATE game_sessions SET world_state_json=?,runtime_metadata_json=NULL WHERE id=?",
            (json.dumps(raw), sid),
        )
    before = _row(sid)
    candidate = (state if case == "stale" else old).model_copy(update={"turn_index":1},deep=True)
    if case == "valid" or case == "insert_failure":
        append_model_usage(candidate,turn_index=1,provider="primary",task_type="story_turn",
                           model="test",usage=None,estimated_cost_usd=0.25)
    if case == "insert_failure":
        with get_connection() as connection:
            connection.execute("CREATE TRIGGER fail_legacy_import BEFORE INSERT ON session_turns BEGIN SELECT RAISE(ABORT, 'legacy commit failed'); END")
        with pytest.raises(sqlite3.IntegrityError,match="legacy commit failed"):
            append_turn(sid,"继续",turn,["继续"],candidate,0,"direct")
    elif case == "corrupt":
        with pytest.raises(ValueError):
            append_turn(sid,"继续",turn,["继续"],candidate,0,"direct")
    elif case == "stale":
        assert append_turn(sid,"继续",turn,["继续"],candidate,0,"direct") is None
    else:
        assert append_turn(sid,"继续",turn,["继续"],candidate,0,"direct")==1
        authority=load_persisted_runtime_metadata(_row(sid)["runtime_metadata_json"])
        assert authority.total_calls==551
        assert authority.total_estimated_cost_usd==12.5
        assert authority.budget.spent_usd==4.0
        assert runtime_metadata_from_legacy_state(get_session(sid)["world_state"])==authority
        return
    assert _row(sid)==before
    assert _row(sid)["runtime_metadata_json"] is None
    with get_connection() as connection:
        assert connection.execute("SELECT COUNT(*) FROM session_turns").fetchone()[0]==0


@pytest.mark.parametrize("column", ["runtime_metadata_json","world_state_json"])
def test_runtime_blob_is_not_an_authoritative_json_text(saved,column):
    sid,_,before,_ = _seed_authority(saved)
    good=create_database_backup()
    with get_connection() as connection:
        connection.execute(f"UPDATE game_sessions SET {column}=? WHERE id=?",
                           (sqlite3.Binary(before[column].encode()),sid))
    corrupt=_row(sid)
    bad=create_database_backup()
    with pytest.raises(ValueError,match="JSON text"):
        get_session(sid)
    assert _row(sid)==corrupt
    assert restore_database_backup(good)==1
    live=_row(sid)
    with pytest.raises(ValueError,match="JSON text"):
        restore_database_backup(bad)
    assert _row(sid)==live

