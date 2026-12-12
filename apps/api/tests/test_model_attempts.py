"""WP2 focused technical-journal invariants. No network or real saves."""
import sqlite3

import pytest

from app.services import model_attempts as journal


@pytest.fixture
def attempt_db(tmp_path, monkeypatch):
    path = tmp_path / "test-save.db.model-attempts.sqlite3"
    monkeypatch.setattr(journal, "journal_path", lambda: path)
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
    for _ in range(2):
        with journal.attempt_scope("saved", "same", "same"):
            journal.bind_revision(3, 1)
            with pytest.raises(TimeoutError):
                with journal.model_attempt("primary", "test/model", "prompt", 50):
                    raise TimeoutError()
    first, second = rows(attempt_db)
    assert first["request_digest"] == second["request_digest"]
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
    with journal.attempt_scope("saved", "same", "same"):
        with journal.model_attempt("jev", "test/jev", "prompt", 100):
            pass
        with journal.model_attempt("primary", "test/model", "prompt", 100):
            pass
        journal.mark_game_outcome("read_only")
    first, second, third = rows(attempt_db)
    assert first["game_outcome"] == "unknown"
    assert second["game_outcome"] == third["game_outcome"] == "read_only"
    assert (second["ordinal"], third["ordinal"]) == (1, 2)
