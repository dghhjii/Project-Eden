"""WP2 focused technical-journal invariants. No network or real saves."""
import sqlite3
from contextlib import contextmanager
import json

import pytest

from app.services import model_attempts as journal


@pytest.fixture
def attempt_db(tmp_path, monkeypatch):
    path = tmp_path / "test-save.db.model-attempts.sqlite3"
    monkeypatch.setattr(journal, "journal_path", lambda: path)
    monkeypatch.setenv("EDEN_DATABASE_PATH", str(tmp_path / "test-save.db"))
    monkeypatch.setenv("EDEN_BUDGET_ENABLED", "false")
    monkeypatch.setenv("EDEN_SESSION_BUDGET_USD", "1")
    monkeypatch.setenv("LLM_API_KEY", "")
    monkeypatch.setenv("JEV_API_KEY", "")
    monkeypatch.setenv("JEV_ENABLED", "false")
    monkeypatch.setenv("EDEN_PRIMARY_INPUT_USD_PER_MILLION", "1")
    monkeypatch.setenv("EDEN_PRIMARY_CACHED_INPUT_USD_PER_MILLION", "0.1")
    monkeypatch.setenv("EDEN_PRIMARY_OUTPUT_USD_PER_MILLION", "2")
    monkeypatch.setenv("EDEN_JEV_INPUT_USD_PER_MILLION", "1")
    monkeypatch.setenv("EDEN_JEV_OUTPUT_USD_PER_MILLION", "0")
    return path


def rows(path):
    with sqlite3.connect(path) as db:
        db.row_factory = sqlite3.Row
        return [dict(r) for r in db.execute("SELECT * FROM model_attempts ORDER BY sequence")]


def test_reserve_before_network_and_settle_reported_usage(attempt_db):
    with journal.attempt_scope("saved", "private-session", "private-request"):
        journal.bind_revision(8, 2)
        with journal.model_attempt("primary", "test/model", "private-prompt", 100) as attempt:
            row, = rows(attempt_db)
            assert row["status"] == "reserved"
            assert row["reserved_usd"] > 0
            assert row["game_outcome"] == "unknown"
            attempt.observe({"usage": {
                "prompt_tokens": 100, "completion_tokens": 20,
                "prompt_tokens_details": {"cached_tokens": 50},
            }, "content": "private-answer"})
        journal.mark_game_outcome("committed")
    row, = rows(attempt_db)
    assert row["status"] == "reported"
    assert row["charged_usd"] == pytest.approx(0.000095)
    assert row["game_outcome"] == "committed"
    assert (row["turn_index"], row["generation"]) == (8, 2)
    assert all(len(row[k]) == 64 for k in ("request_digest", "scope_digest"))
    assert b"private-" not in attempt_db.read_bytes()


def test_timeout_retains_reservation_and_retry_has_new_identity(attempt_db):
    for request in ("first", "explicit-retry"):
        with journal.attempt_scope("saved", "same", request):
            journal.bind_revision(3, 1)
            with pytest.raises(TimeoutError):
                with journal.model_attempt("primary", "test/model", "prompt", 50):
                    raise TimeoutError()
    with journal.attempt_scope("saved", "same", "first"):
        with pytest.raises(journal.AttemptAdmissionError):
            with journal.model_attempt("primary", "test/model", "prompt", 50):
                pytest.fail("replayed transport was admitted")
    first, second = rows(attempt_db)
    assert first["request_digest"] != second["request_digest"]
    assert first["attempt_id"] != second["attempt_id"]
    assert first["invocation"] != second["invocation"]
    assert first["sequence"] < second["sequence"]
    for row in (first, second):
        assert row["status"] == "unknown"
        assert row["outcome"] == "failed"
        assert row["game_outcome"] == "unknown"
        assert row["charged_usd"] == row["reserved_usd"] > 0


def test_malformed_answer_retains_priced_usage(attempt_db):
    with pytest.raises(ValueError):
        with journal.model_attempt("primary", "test/model", "prompt", 100) as attempt:
            attempt.observe({"usage": {"input_tokens": 100, "output_tokens": 10}})
            raise ValueError("response validation failed")
    row, = rows(attempt_db)
    assert row["status"] == "reported"
    assert row["outcome"] == "failed"
    assert row["charged_usd"] == pytest.approx(0.00012)


def test_invalid_counts_are_not_zero_cost_receipts(attempt_db):
    with journal.model_attempt("primary", "test/model", "prompt", 100) as attempt:
        attempt.observe({"usage": {"input_tokens": True, "output_tokens": 0}})
    row, = rows(attempt_db)
    assert row["status"] == "received_unpriced"
    assert row["charged_usd"] == row["reserved_usd"]
    assert row["input_tokens"] is None


def test_interrupted_reservation_survives_game_file_replacement(attempt_db):
    game_file = attempt_db.with_name("test-save.db")
    game_file.write_bytes(b"new fictional revision")
    attempt = journal.ModelAttempt("jev", "test/jev", "prompt", 100)
    game_file.write_bytes(b"old backup")
    row, = rows(attempt_db)
    assert row["attempt_id"] == attempt.id
    assert row["status"] == "reserved"
    assert row["reserved_usd"] > 0


def test_read_only_marks_only_current_invocation(attempt_db):
    with journal.attempt_scope("saved", "same", "same"):
        with journal.model_attempt("jev", "test/jev", "prompt", 100):
            pass
    with journal.attempt_scope("saved", "same", "new"):
        with journal.model_attempt("jev", "test/jev", "prompt", 100):
            pass
        with journal.model_attempt("primary", "test/model", "prompt", 100):
            pass
        journal.mark_game_outcome("read_only")
    first, second, third = rows(attempt_db)
    assert first["game_outcome"] == "unknown"
    assert second["game_outcome"] == third["game_outcome"] == "read_only"
    assert (second["ordinal"], third["ordinal"]) == (1, 2)


def test_budget_recheck_uses_durable_floor_not_duplicate_projection(attempt_db, monkeypatch):
    from app.domain.runtime import SessionBudgetMetadata
    from app.services.budget_manager import check_runtime_budget
    monkeypatch.setenv("EDEN_BUDGET_ENABLED", "true")
    monkeypatch.setenv("EDEN_SESSION_BUDGET_USD", "0.25")
    with journal.attempt_scope("saved", "save", "r1"):
        journal.bind_account(.2)
        assert journal.authorize_budget("primary", .2, .25, .03, purpose="story_turn") == (.2, 0)
        with pytest.raises(TimeoutError):
            with journal.model_attempt("primary", "test/model", "x", 20):
                raise TimeoutError()
        with pytest.raises(journal.AttemptAdmissionError):
            with journal.model_attempt("primary", "test/model", "x", 20):
                pytest.fail("second invocation without new budget")
    assert journal.account_balance("saved", "save", .23) == (.23, 0, 1)
    assert journal.account_balance("saved", "save", 0) == (.23, 0, 1)
    with journal.attempt_scope("saved", "save", "r2"):
        budget = SessionBudgetMetadata(enabled=True, limit_usd=.25, spent_usd=0)
        decision = check_runtime_budget(budget, "primary", "x", 15000)
        assert not decision.allowed
        assert decision.remaining_usd == pytest.approx(.02)
    assert len(rows(attempt_db)) == 1


def test_pricing_snapshot_and_projection_identity_are_deduplicated(attempt_db, monkeypatch):
    from app.domain.runtime import SessionRuntimeMetadata
    from app.services.usage_tracking import append_runtime_usage
    metadata = SessionRuntimeMetadata()
    with journal.attempt_scope("saved", "save", "r1"):
        journal.authorize_budget("primary", 0, None, .001, purpose="story_turn")
        with journal.model_attempt("primary", "test/model", "x", 20) as attempt:
            attempt.observe({"usage": {"prompt_tokens": 100, "completion_tokens": 20}})
            usage = attempt.tagged_usage()
        monkeypatch.setenv("EDEN_PRIMARY_OUTPUT_USD_PER_MILLION", "100")
        for _ in range(2):
            append_runtime_usage(metadata, turn_index=1, provider="primary", task_type="story_turn",
                                 model="test/model", usage=usage, estimated_cost_usd=.001)
        assert metadata.total_calls == 1
        assert metadata.usage_ledger[0].id == attempt.projection_id
        assert metadata.total_estimated_cost_usd == pytest.approx(.00014)
        assert journal.receipt_belongs_to_save(attempt.projection_id, "save")
        assert not journal.receipt_belongs_to_save(attempt.projection_id, "other")
    assert rows(attempt_db)[0]["call_type"] == "story_turn"


def test_unknown_unpriced_reserve_blocks_new_budgeted_call(attempt_db, monkeypatch):
    monkeypatch.delenv("EDEN_PRIMARY_INPUT_USD_PER_MILLION")
    with journal.attempt_scope("saved", "save", "first"):
        with journal.model_attempt("primary", "test/model", "x", 20):
            pass
    assert journal.account_balance("saved", "save", 0) == (0, 1, 1)
    monkeypatch.setenv("EDEN_PRIMARY_INPUT_USD_PER_MILLION", "1")
    with journal.attempt_scope("saved", "save", "second"):
        assert journal.authorize_budget("primary", 0, 1, .001)[1] == 1
        with pytest.raises(journal.AttemptAdmissionError):
            with journal.model_attempt("primary", "test/model", "x", 20):
                pytest.fail("unknown spend bypassed")


def test_restored_legacy_floor_is_additive_only_to_new_actual_charges(attempt_db):
    journal.preserve_account_floor("saved", "save", .2)
    journal.archive_restored_requests([("save", "legacy-action")])
    with journal.attempt_scope("saved", "save", "legacy-action"):
        with pytest.raises(journal.AttemptAdmissionError):
            journal.check_request_replay()
    with journal.attempt_scope("saved", "save", "new-action"):
        journal.authorize_budget("primary", 0, 1, .01)
        with journal.model_attempt("primary", "test/model", "x", 20) as attempt:
            attempt.observe({"usage": {"prompt_tokens": 100, "completion_tokens": 20}})
    assert journal.account_balance("saved", "save", .20014) == (.20014, 0, 1)
    assert journal.account_balance("saved", "save", 0) == (.20014, 0, 1)


@pytest.fixture
def saved_transport(attempt_db, monkeypatch):
    """Use the real HTTP adapter with a fake local transport, actual F3/SQLite."""
    import httpx
    from fastapi.testclient import TestClient
    from app import main as main_module
    from app.repositories.sessions import create_session
    from app.services.llm_client import OpenAICompatibleClient
    from app.services.budget_manager import prepare_runtime_budget, check_runtime_budget
    from app.services.usage_tracking import append_runtime_usage
    from app.services.turn_coordinator import CandidateTurn, TurnRejected
    from app.services.state_transition import StateTransitionService
    from app.compat.legacy_runtime import project_runtime_metadata_to_legacy_state
    from app.schemas import CacheMetrics, StateDelta
    from test_source_claim_integrity import fixture
    from test_state_engine import make_opening

    monkeypatch.setenv("EDEN_BUDGET_ENABLED", "true")
    monkeypatch.setenv("LLM_BASE_URL", "https://offline.invalid/v1")
    monkeypatch.setenv("LLM_MODEL", "test/model")
    monkeypatch.setenv("LLM_API_KEY", "synthetic-not-a-real-key")
    sent = []
    mode = {"fault": None}

    def handler(request):
        # Confirm pre-send reservation is already committed.
        assert rows(attempt_db)[-1]["status"] == "reserved"
        sent.append(request.url.host)
        return httpx.Response(200, json={"model": "test/model", "choices": [
            {"finish_reason": "stop", "message": {"content": "synthetic"}}],
            "usage": {"prompt_tokens": 100, "completion_tokens": 10}})

    original = httpx.AsyncClient
    def offline_async_client(*args, **kwargs):
        kwargs["transport"] = httpx.MockTransport(handler)
        return original(*args, **kwargs)
    monkeypatch.setattr(httpx, "AsyncClient", offline_async_client)

    world, _ = fixture()
    sid = create_session(world, make_opening())["session_id"]

    async def candidate(request, **kwargs):
        runtime = prepare_runtime_budget(kwargs["runtime_metadata"], request.world_state.turn_index)
        index = request.world_state.turn_index + 1
        messages = [{"role": "user", "content": "synthetic"}]
        decision = check_runtime_budget(runtime.budget, "primary", json.dumps(messages), 100,
                                        purpose="story_turn")
        assert decision.allowed
        result = await OpenAICompatibleClient().complete(messages, max_tokens=100)
        append_runtime_usage(runtime, turn_index=index, provider="primary", task_type="story_turn",
                             model=result.model, usage=result.usage, estimated_cost_usd=decision.estimated_cost_usd)
        if mode["fault"] == "f3_reject":
            raise TurnRejected("primary_rejected")
        accepted = StateTransitionService.apply_with_outcome(
            request.world, request.world_state, StateDelta(time_advance_minutes=15), index,
            player_action=request.player_action)
        assert accepted.status == "accepted", accepted.warnings
        return CandidateTurn(make_opening(),
            project_runtime_metadata_to_legacy_state(accepted.state, runtime), [],
            result.model, CacheMetrics(), runtime)

    monkeypatch.setattr(main_module, "coordinate_turn", candidate)
    return TestClient(main_module.app, raise_server_exceptions=False), sid, sent, mode


@pytest.mark.parametrize("fault", ["f3_reject", "cas_409", "sqlite_write_failure"])
def test_paid_response_then_game_failure_keeps_fee_and_replay_fence(
        saved_transport, attempt_db, monkeypatch, fault):
    from app import main as main_module
    from app.repositories import sessions
    client, sid, sent, mode = saved_transport
    initial = sessions.get_session(sid)
    if fault == "f3_reject":
        mode["fault"] = fault
    elif fault == "cas_409":
        monkeypatch.setattr(main_module, "append_turn", lambda **kwargs: None)
    else:
        original = sessions.get_connection
        @contextmanager
        def fail_insert(**kwargs):
            with original(**kwargs) as db:
                class FaultConnection:
                    def execute(self, sql, parameters=()):
                        result = db.execute(sql, parameters)
                        if "INSERT INTO session_turns" in sql:
                            raise sqlite3.OperationalError("synthetic write failure")
                        return result
                    def __getattr__(self, name):
                        return getattr(db, name)
                yield FaultConnection()
        monkeypatch.setattr(sessions, "get_connection", fail_insert)
    endpoint = f"/api/sessions/{sid}/turns"
    payload = {"player_action": "核验", "request_id": "failed-paid"}
    response = client.post(endpoint, json=payload)
    # A physical SQLite failure is a server error; F3/CAS rejection is a conflict.
    assert response.status_code == (500 if fault == "sqlite_write_failure" else 409), response.text
    assert len(sent) == 1
    current = sessions.get_session(sid)
    assert current["turn_count"] == initial["turn_count"] == 0
    assert current["world_state"] == initial["world_state"]
    assert current["runtime_metadata"] == initial["runtime_metadata"]
    row, = rows(attempt_db)
    assert row["status"] == "reported" and row["game_outcome"] == "unknown"
    assert row["charged_usd"] == pytest.approx(.00012)
    assert client.post(endpoint, json=payload).status_code == 409
    assert len(sent) == 1
    summary = client.get(f"/api/sessions/{sid}/model-budget")
    assert summary.status_code == 200, summary.text
    assert summary.json()["effective_spent_usd"] == pytest.approx(.00012)


def test_actual_old_backup_restore_retains_budget_and_prevents_replay(saved_transport, attempt_db):
    from app.database import create_database_backup, restore_database_backup
    from app.repositories.sessions import get_session
    client, sid, sent, mode = saved_transport
    old = create_database_backup()
    endpoint = f"/api/sessions/{sid}/turns"
    first = {"player_action": "核验", "request_id": "old-paid"}
    accepted = client.post(endpoint, json=first)
    assert accepted.status_code == 200, accepted.text
    assert get_session(sid)["turn_count"] == 1
    assert rows(attempt_db)[0]["game_outcome"] == "committed"
    assert restore_database_backup(old) == 1
    assert get_session(sid)["turn_count"] == 0
    assert client.post(endpoint, json=first).status_code == 409
    assert len(sent) == 1
    summary = client.get(f"/api/sessions/{sid}/model-budget").json()
    assert summary["effective_spent_usd"] == pytest.approx(.00012)
    second = client.post(endpoint, json={**first, "request_id": "new-explicit"})
    assert second.status_code == 200, second.text
    assert get_session(sid)["turn_count"] == 1
    assert len(sent) == 2
    assert client.get(f"/api/sessions/{sid}/model-budget").json()["effective_spent_usd"] == pytest.approx(.00024)
