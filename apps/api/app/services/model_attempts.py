"""WP2 transport-attempt journal, independent of fictional game transactions.

The sidecar is intentionally outside game backup/restore and stores no prompts,
answers, URLs, API keys or raw request/session identifiers. A reservation is
committed before transport. A process interruption leaves a conservative
unresolved reservation, not a zero-cost success. Session budget projection and
WCS reconciliation are separate consumers of this evidence.
"""
from __future__ import annotations

import hashlib
import json
import logging
import re
import sqlite3
import uuid
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal

Provider = Literal["primary", "jev"]


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _digest(*parts: str) -> str:
    return hashlib.sha256(json.dumps(parts, separators=(",", ":")).encode()).hexdigest()


def _public_model(value: str) -> str:
    return value if re.fullmatch(r"[A-Za-z0-9_.:/-]{1,120}", value) else "unknown"


@dataclass
class AttemptScope:
    kind: str
    scope_digest: str
    request_digest: str
    invocation: str
    turn_index: int | None = None
    generation: int | None = None
    ordinal: int = 0


_SCOPE: ContextVar[AttemptScope | None] = ContextVar("model_attempt_scope", default=None)


@contextmanager
def attempt_scope(kind: Literal["saved", "ephemeral", "wcs", "preview"],
                  scope_id: str, request_id: str | None = None):
    invocation = uuid.uuid4().hex
    scope = AttemptScope(kind, _digest(kind, scope_id),
                         _digest(kind, scope_id, request_id or invocation), invocation)
    token = _SCOPE.set(scope)
    try:
        yield scope
    finally:
        _SCOPE.reset(token)


def bind_revision(turn_index: int, generation: int | None = None) -> None:
    scope = _SCOPE.get()
    if scope is not None:
        scope.turn_index = turn_index
        scope.generation = generation


def journal_path() -> Path:
    from app.database import get_database_path
    path = get_database_path()
    return path.with_name(path.name + ".model-attempts.sqlite3")


@contextmanager
def _connection(path: Path):
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(str(path), timeout=15)
    try:
        db.execute("PRAGMA synchronous=FULL")
        db.execute("""
            CREATE TABLE IF NOT EXISTS model_attempts (
                sequence INTEGER PRIMARY KEY AUTOINCREMENT,
                attempt_id TEXT NOT NULL UNIQUE,
                kind TEXT NOT NULL,
                scope_digest TEXT NOT NULL,
                request_digest TEXT NOT NULL,
                invocation TEXT NOT NULL,
                ordinal INTEGER NOT NULL,
                turn_index INTEGER,
                generation INTEGER,
                provider TEXT NOT NULL CHECK(provider IN ('primary','jev')),
                model TEXT NOT NULL,
                reserved_usd REAL,
                pricing_json TEXT NOT NULL,
                status TEXT NOT NULL CHECK(status IN ('reserved','unknown','reported','received_unpriced')),
                input_tokens INTEGER,
                output_tokens INTEGER,
                cached_tokens INTEGER,
                charged_usd REAL,
                outcome TEXT NOT NULL CHECK(outcome IN ('pending','returned','failed')),
                game_outcome TEXT NOT NULL CHECK(game_outcome IN ('unknown','committed','read_only','not_applicable')),
                started_at TEXT NOT NULL,
                finished_at TEXT,
                UNIQUE(invocation, ordinal)
            )
        """)
        db.execute("CREATE INDEX IF NOT EXISTS model_attempt_scope ON model_attempts(scope_digest, sequence)")
        with db:
            yield db
    finally:
        db.close()


def mark_game_outcome(outcome: Literal["committed", "read_only"]) -> None:
    scope = _SCOPE.get()
    if scope is None or not scope.ordinal:
        return
    try:
        with _connection(journal_path()) as db:
            db.execute("UPDATE model_attempts SET game_outcome=? WHERE invocation=? AND game_outcome='unknown'",
                       (outcome, scope.invocation))
    except (sqlite3.Error, OSError):
        # The fictional transaction may already be committed. Do not convert
        # a successful game commit into a misleading HTTP rollback response.
        # The reservation/receipt remains durable with unknown game outcome.
        logging.getLogger(__name__).warning("Model attempt game-outcome reconciliation deferred")


def _valid_count(raw: dict, keys: tuple[str, ...]) -> int | None:
    for key in keys:
        value = raw.get(key)
        # Reject booleans, fractional numbers, negative or SQLite-overflow values.
        if type(value) is int and 0 <= value <= 2**63 - 1:
            return value
    return None


class ModelAttempt:
    def __init__(self, provider: Provider, model: str, prompt_text: str, max_output: int):
        from app.services.budget_manager import load_budget_config, estimate_tokens, _cost_for_tokens
        import math
        config = load_budget_config()
        self.pricing = config.primary if provider == "primary" else config.jev
        self.provider = provider
        self.model = _public_model(model)
        self.reserved = _cost_for_tokens(
            self.pricing, math.ceil(estimate_tokens(prompt_text) * 1.2), max(0, max_output))
        self.path = journal_path()
        self.id = uuid.uuid4().hex
        self.usage: tuple[int, int, int] | None = None
        self.received = False
        scope = _SCOPE.get()
        if scope is None:
            self.scope = AttemptScope("unscoped", _digest("unscoped", self.id),
                                      _digest("unscoped", self.id), self.id)
        else:
            self.scope = scope
        self.scope.ordinal += 1
        prices = json.dumps({
            "input": str(self.pricing.input_usd_per_million) if self.pricing.input_usd_per_million is not None else None,
            "cached": str(self.pricing.cached_input_usd_per_million) if self.pricing.cached_input_usd_per_million is not None else None,
            "output": str(self.pricing.output_usd_per_million) if self.pricing.output_usd_per_million is not None else None,
            "currency": "USD", "basis": "per_million_tokens", "version": 1,
        }, sort_keys=True, separators=(",", ":"))
        with _connection(self.path) as db:
            db.execute("""
                INSERT INTO model_attempts
                  (attempt_id,kind,scope_digest,request_digest,invocation,ordinal,turn_index,generation,
                   provider,model,reserved_usd,pricing_json,status,outcome,game_outcome,started_at)
                VALUES (?,?,?,?,?,?,?,?,?,?,?,?,'reserved','pending',?,?)
            """, (self.id, self.scope.kind, self.scope.scope_digest, self.scope.request_digest,
                  self.scope.invocation, self.scope.ordinal, self.scope.turn_index, self.scope.generation,
                  provider, self.model, float(self.reserved) if self.reserved is not None else None,
                  prices, "not_applicable" if self.scope.kind in {"unscoped", "wcs"} else "unknown", _now()))

    def observe(self, payload: object) -> None:
        """Capture only validated token counts even if response parsing later fails."""
        self.received = True
        raw = payload.get("usage") if isinstance(payload, dict) else None
        if not isinstance(raw, dict) or raw.get("usage_reported") is False:
            return
        inputs = _valid_count(raw, ("prompt_tokens", "input_tokens", "input_token_count"))
        outputs = _valid_count(raw, ("completion_tokens", "output_tokens", "output_token_count"))
        if inputs is None or outputs is None:
            return
        details = raw.get("prompt_tokens_details") or raw.get("input_tokens_details")
        cached = _valid_count(details, ("cached_tokens", "cache_read_input_tokens")) if isinstance(details, dict) else None
        if cached is None:
            cached = _valid_count(raw, ("cached_input_tokens", "prompt_cache_hit_tokens", "cache_read_input_tokens"))
        self.usage = (inputs, outputs, min(inputs, cached or 0))

    def finish(self, returned: bool) -> None:
        from app.services.budget_manager import _cost_for_tokens
        cost = _cost_for_tokens(self.pricing, *self.usage) if self.usage is not None else None
        status = ("reported" if cost is not None else "received_unpriced" if self.received else "unknown")
        # Without a priced receipt retain the reservation, including after a
        # malformed response. Null remains explicitly unknown if no price exists.
        charged = cost if cost is not None else self.reserved
        counts = self.usage if self.usage is not None else (None, None, None)
        with _connection(self.path) as db:
            db.execute("""
                UPDATE model_attempts SET status=?,input_tokens=?,output_tokens=?,cached_tokens=?,
                    charged_usd=?,outcome=?,finished_at=? WHERE attempt_id=? AND status='reserved'
            """, (status, *counts, float(charged) if charged is not None else None,
                  "returned" if returned else "failed", _now(), self.id))


@contextmanager
def model_attempt(provider: Provider, model: str, prompt_text: str, max_output: int):
    attempt = ModelAttempt(provider, model, prompt_text, max_output)
    try:
        yield attempt
    except BaseException:
        attempt.finish(False)
        raise
    else:
        attempt.finish(True)
