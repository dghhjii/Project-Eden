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
from decimal import Decimal, ROUND_CEILING
from pathlib import Path
from typing import Literal

Provider = Literal["primary", "jev"]


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _digest(*parts: str) -> str:
    return hashlib.sha256(json.dumps(parts, separators=(",", ":")).encode()).hexdigest()


def _public_model(value: str) -> str:
    return value if re.fullmatch(r"[A-Za-z0-9_.:/-]{1,120}", value) else "unknown"


def _purpose(value: str) -> str:
    return value if value in {"action_routing", "semantic_repair", "story_turn", "story_repair",
        "social_simulation", "director_selection", "recipe_planning", "mechanism_design",
        "wcs_stage", "wcs_urc_capabilities", "wcs_urc_templates", "connection_test",
        "legacy_compile"} else "unspecified"


@dataclass
class AttemptScope:
    kind: str
    scope_digest: str
    request_digest: str
    invocation: str
    turn_index: int | None = None
    generation: int | None = None
    ordinal: int = 0
    baseline_usd: float | None = None
    limit_usd: float | None = None
    reserve_usd: float = 0.0
    authorized_provider: Provider | None = None
    authorized_estimate: float | None = None
    legacy_spent_usd: float = 0.0
    preview_request_digest: str | None = None
    purpose: str = "unspecified"


_SCOPE: ContextVar[AttemptScope | None] = ContextVar("model_attempt_scope", default=None)


@contextmanager
def attempt_scope(kind: Literal["saved", "ephemeral", "wcs", "preview", "diagnostic", "compile"],
                  scope_id: str, request_id: str | None = None, *, purpose: str = "unspecified"):
    invocation = uuid.uuid4().hex
    scope = AttemptScope(kind, _digest(kind, scope_id),
                         _digest(kind, scope_id, request_id or invocation), invocation)
    scope.purpose = _purpose(purpose)
    if request_id is not None:
        scope.preview_request_digest = hashlib.sha256(json.dumps(request_id, ensure_ascii=True, separators=(",", ":")).encode("ascii")).hexdigest()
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
                call_type TEXT NOT NULL DEFAULT 'unspecified',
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
        if "call_type" not in {row[1] for row in db.execute("PRAGMA table_info(model_attempts)")}:
            db.execute("BEGIN IMMEDIATE")
            if "call_type" not in {row[1] for row in db.execute("PRAGMA table_info(model_attempts)")}:
                db.execute("ALTER TABLE model_attempts ADD COLUMN call_type TEXT NOT NULL DEFAULT 'unspecified'")
            db.commit()
        db.execute("CREATE INDEX IF NOT EXISTS model_attempt_scope ON model_attempts(scope_digest, sequence)")
        db.execute("CREATE INDEX IF NOT EXISTS model_attempt_request ON model_attempts(request_digest, invocation)")
        db.execute("""CREATE TABLE IF NOT EXISTS restored_request_fences (
            scope_digest TEXT NOT NULL,
            request_digest TEXT NOT NULL,
            PRIMARY KEY(scope_digest,request_digest)
        )""")
        db.execute("""CREATE TABLE IF NOT EXISTS restored_preview_archives (
            scope_digest TEXT NOT NULL,
            journal_digest TEXT NOT NULL,
            PRIMARY KEY(scope_digest,journal_digest)
        )""")
        db.execute("""
            CREATE TABLE IF NOT EXISTS model_budget_floors (
                scope_digest TEXT PRIMARY KEY,
                effective_usd REAL NOT NULL CHECK(effective_usd >= 0),
                unknown_count INTEGER NOT NULL CHECK(unknown_count >= 0)
            )
        """)
        db.execute("""
            CREATE TABLE IF NOT EXISTS model_budget_baselines (
                scope_digest TEXT PRIMARY KEY,
                legacy_usd REAL NOT NULL CHECK(legacy_usd >= 0)
            )
        """)
        with db:
            yield db
    finally:
        db.close()


class AttemptAdmissionError(ValueError):
    """Local admission failure; no transport was sent."""


def bind_account(spent_usd: float, *, limit_usd: float | None = None) -> None:
    """Capture the pre-invocation legacy spend before any real provider call."""
    scope = _SCOPE.get()
    if scope is not None:
        if scope.baseline_usd is None:
            scope.baseline_usd = max(0.0, float(spent_usd))
        scope.legacy_spent_usd = max(scope.legacy_spent_usd, float(spent_usd))
        scope.limit_usd = limit_usd


def _balance(db, scope_digest, legacy_spent):
    baseline = db.execute(
        "SELECT legacy_usd FROM model_budget_baselines WHERE scope_digest=?", (scope_digest,)
    ).fetchone()
    total, unknown, count = db.execute("""
        SELECT COALESCE(SUM(COALESCE(charged_usd,reserved_usd)),0),
               COALESCE(SUM(CASE WHEN COALESCE(charged_usd,reserved_usd) IS NULL THEN 1 ELSE 0 END),0),
               COUNT(*)
        FROM model_attempts WHERE scope_digest=?
    """, (scope_digest,)).fetchone()
    # No summing of the fictional projection and the same physical calls.
    # Old saves may report less than this independent monotonic account.
    durable = Decimal(str(baseline[0] if baseline else 0)) + Decimal(str(total))
    floor = db.execute(
        "SELECT effective_usd,unknown_count FROM model_budget_floors WHERE scope_digest=?", (scope_digest,)
    ).fetchone()
    return (float(max(Decimal(str(legacy_spent)), durable,
                      Decimal(str(floor[0] if floor else 0))).quantize(Decimal("0.00000001"))),
            max(int(unknown), int(floor[1] if floor else 0)), int(count))


def account_balance(kind: str, scope_id: str, legacy_spent: float) -> tuple[float, int, int]:
    path = journal_path()
    if not path.exists():
        return legacy_spent, 0, 0
    with _connection(path) as db:
        return _balance(db, _digest(kind, scope_id), legacy_spent)


def preserve_account_floor(kind: str, scope_id: str, spent: float, unknown: int = 0) -> None:
    """Archive readable pre-WP2 spend without rewriting historical game facts."""
    if not spent and not unknown:
        return
    key = _digest(kind, scope_id)
    with _connection(journal_path()) as db:
        db.execute("BEGIN IMMEDIATE")
        # Only verified historical projection is frozen, never a live reserve
        # that may settle below its preflight estimate.
        settled = db.execute("""SELECT COALESCE(SUM(COALESCE(charged_usd,reserved_usd)),0)
            FROM model_attempts WHERE scope_digest=? AND (status<>'reserved' OR kind='wcs')""", (key,)).fetchone()[0]
        db.execute("""INSERT INTO model_budget_floors VALUES (?,?,?)
            ON CONFLICT(scope_digest) DO UPDATE SET
                effective_usd=MAX(effective_usd,excluded.effective_usd),
                unknown_count=MAX(unknown_count,excluded.unknown_count)
            """, (key, spent, unknown))
        legacy = max(0.0, round(spent - float(settled), 8))
        db.execute("""INSERT INTO model_budget_baselines VALUES (?,?)
            ON CONFLICT(scope_digest) DO UPDATE SET legacy_usd=MAX(legacy_usd,excluded.legacy_usd)
            """, (key, legacy))


def archive_restored_requests(rows) -> None:
    """Retain only request identities removed by restoring a whole database."""
    keys = [(_digest("saved", sid), _digest("saved", sid, request))
            for sid, request in rows if isinstance(sid, str) and isinstance(request, str)]
    if not keys:
        return
    with _connection(journal_path()) as db:
        db.executemany("INSERT OR IGNORE INTO restored_request_fences VALUES (?,?)", keys)


def archive_preview(session_id: str, data: dict) -> None:
    key = _digest("saved", session_id)
    identity = _digest("preview-journal", json.dumps(data, sort_keys=True, separators=(",", ":")))
    with _connection(journal_path()) as db:
        db.execute("INSERT OR IGNORE INTO restored_preview_archives VALUES (?,?)", (key, identity))
        db.executemany("INSERT OR IGNORE INTO restored_request_fences VALUES (?,?)",
                       [(key, digest) for digest in data["requests"]])


def preview_archived(session_id: str, data: dict) -> bool:
    if not journal_path().exists():
        return False
    key = _digest("saved", session_id)
    identity = _digest("preview-journal", json.dumps(data, sort_keys=True, separators=(",", ":")))
    with _connection(journal_path()) as db:
        return db.execute("SELECT 1 FROM restored_preview_archives WHERE scope_digest=? AND journal_digest=?",
                          (key, identity)).fetchone() is not None


def _fenced(db, scope: AttemptScope) -> bool:
    return bool(db.execute("""SELECT 1 FROM restored_request_fences
        WHERE scope_digest=? AND request_digest IN (?,?) LIMIT 1""",
        (scope.scope_digest, scope.request_digest, scope.preview_request_digest)).fetchone())


def _receipt_row(db, identity: str):
    match = re.fullmatch(r"model-attempt-(\d{1,18})-([0-9a-f]{32})", identity)
    if not match:
        return None
    db.row_factory = sqlite3.Row
    row = db.execute("SELECT * FROM model_attempts WHERE sequence=? AND attempt_id=?",
                     (int(match[1]), match[2])).fetchone()
    return dict(row) if row is not None else None


def projection_receipt(usage: dict, provider: Provider) -> dict | None:
    """Resolve only an adapter-added identity in the current invocation."""
    identity = usage.get("_eden_attempt_id")
    if not isinstance(identity, str) or not journal_path().exists():
        return None
    scope = _SCOPE.get()
    with _connection(journal_path()) as db:
        row = _receipt_row(db, identity)
    if row is None or row["provider"] != provider or row["status"] == "reserved":
        return None
    if scope is not None and row["invocation"] != scope.invocation:
        return None
    if scope is None and row["kind"] != "unscoped":
        return None
    return row


def receipt_belongs_to_save(identity: str, session_id: str) -> bool:
    if not journal_path().exists():
        return False
    with _connection(journal_path()) as db:
        row = _receipt_row(db, identity)
    return row is not None and row["status"] != "reserved" and row["scope_digest"] == _digest("saved", session_id)


def recent_attempts(kind: str, scope_id: str, limit: int = 50) -> list[dict]:
    """A bounded, content-free technical projection for diagnostics/UI."""
    if not journal_path().exists():
        return []
    with _connection(journal_path()) as db:
        db.row_factory = sqlite3.Row
        rows = db.execute("""SELECT sequence,attempt_id,provider,model,call_type,ordinal,turn_index,
                generation,reserved_usd,charged_usd,status,input_tokens,output_tokens,
                cached_tokens,outcome,game_outcome,started_at,finished_at
                FROM model_attempts WHERE scope_digest=? ORDER BY sequence DESC LIMIT ?""",
                          (_digest(kind, scope_id), max(1, min(limit, 100)))).fetchall()
        return [dict(row) for row in rows]


def authorize_budget(provider: Provider, spent: float, limit: float | None,
                     estimate: float | None, reserve: float = 0.0, *,
                     purpose: str = "unspecified") -> tuple[float, int]:
    """Existing caller preflight plus durable lower bound; consumes no money."""
    scope = _SCOPE.get()
    if scope is None:
        return spent, 0
    scope.purpose = _purpose(purpose)
    if scope.kind not in {"saved", "wcs"}:
        return spent, 0
    bind_account(spent, limit_usd=limit)
    scope.authorized_provider = provider
    scope.authorized_estimate = estimate
    scope.reserve_usd = reserve
    path = journal_path()
    if not path.exists():
        return spent, 0
    with _connection(path) as db:
        effective, unknown, _ = _balance(db, scope.scope_digest, spent)
        return effective, unknown


def check_request_replay() -> None:
    scope = _SCOPE.get()
    if scope is None or scope.kind not in {"saved", "wcs"} or not journal_path().exists():
        return
    with _connection(journal_path()) as db:
        if _fenced(db, scope) or db.execute(
            "SELECT 1 FROM model_attempts WHERE request_digest=? AND invocation<>? LIMIT 1",
            (scope.request_digest, scope.invocation),
        ).fetchone():
            raise AttemptAdmissionError("Previously attempted provider request; reload and use a new request ID")


def mark_game_outcome(outcome: Literal["committed", "read_only", "not_applicable"]) -> None:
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
        if self.scope.kind == "saved" and config.enabled and config.session_budget_usd > 0:
            if self.scope.authorized_provider != provider or self.scope.authorized_estimate is None:
                raise AttemptAdmissionError("Fresh budget admission required before model transport")
        if self.scope.authorized_provider == provider and self.scope.authorized_estimate is not None:
            # Match the existing reviewed budget estimate (WCS uses its exact
            # byte ceiling). It is an estimate, not an external price guarantee.
            self.reserved = Decimal(str(self.scope.authorized_estimate))
        prices = json.dumps({
            "input": str(self.pricing.input_usd_per_million) if self.pricing.input_usd_per_million is not None else None,
            "cached": str(self.pricing.cached_input_usd_per_million) if self.pricing.cached_input_usd_per_million is not None else None,
            "output": str(self.pricing.output_usd_per_million) if self.pricing.output_usd_per_million is not None else None,
            "currency": "USD", "basis": "per_million_tokens", "version": 1,
        }, sort_keys=True, separators=(",", ":"))
        with _connection(self.path) as db:
            db.execute("BEGIN IMMEDIATE")
            if self.scope.kind in {"saved", "wcs"}:
                if _fenced(db, self.scope) or db.execute("SELECT 1 FROM model_attempts WHERE request_digest=? AND invocation<>? LIMIT 1",
                              (self.scope.request_digest, self.scope.invocation)).fetchone():
                    raise AttemptAdmissionError("Previously attempted provider request")
                if self.scope.baseline_usd is not None:
                    db.execute("INSERT OR IGNORE INTO model_budget_baselines VALUES (?,?)",
                               (self.scope.scope_digest, self.scope.baseline_usd))
                if self.scope.limit_usd is not None:
                    effective, unknown, _ = _balance(db, self.scope.scope_digest, self.scope.legacy_spent_usd)
                    if (self.reserved is None or unknown or
                            Decimal(str(effective)) + self.reserved + Decimal(str(self.scope.reserve_usd))
                            > Decimal(str(self.scope.limit_usd))):
                        raise AttemptAdmissionError("Durable model budget exhausted or unpriced")
            self.scope.ordinal += 1
            cursor = db.execute("""
                INSERT INTO model_attempts
                  (attempt_id,kind,call_type,scope_digest,request_digest,invocation,ordinal,turn_index,generation,
                   provider,model,reserved_usd,pricing_json,status,outcome,game_outcome,started_at)
                VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,'reserved','pending',?,?)
            """, (self.id, self.scope.kind, self.scope.purpose, self.scope.scope_digest, self.scope.request_digest,
                  self.scope.invocation, self.scope.ordinal, self.scope.turn_index, self.scope.generation,
                  provider, self.model, float(self.reserved) if self.reserved is not None else None,
                  prices, "not_applicable" if self.scope.kind in {"unscoped", "wcs", "diagnostic", "compile"} else "unknown", _now()))
            self.sequence = int(cursor.lastrowid)
        # A subsequent invocation (including a retry) must run a new preflight.
        self.scope.authorized_provider = None
        self.scope.authorized_estimate = None
        self.scope.reserve_usd = 0.0

    def observe(self, payload: object) -> None:
        """Capture only validated token counts even if response parsing later fails."""
        self.received = True
        raw = payload.get("usage") if isinstance(payload, dict) else None
        if not isinstance(raw, dict) or raw.get("usage_reported") is False:
            return
        inputs = _valid_count(raw, ("prompt_tokens", "input_tokens", "input_token_count"))
        outputs = _valid_count(raw, ("completion_tokens", "output_tokens", "output_token_count"))
        if (outputs is None and self.provider == "jev"
                and self.pricing.output_usd_per_million == 0
                and not any(key in raw for key in ("completion_tokens", "output_tokens", "output_token_count"))):
            outputs = 0
        if inputs is None or outputs is None:
            return
        details = raw.get("prompt_tokens_details") or raw.get("input_tokens_details")
        cached = _valid_count(details, ("cached_tokens", "cache_read_input_tokens")) if isinstance(details, dict) else None
        if cached is None:
            cached = _valid_count(raw, ("cached_input_tokens", "prompt_cache_hit_tokens", "cache_read_input_tokens"))
        self.usage = (inputs, outputs, min(inputs, cached or 0))

    @property
    def projection_id(self) -> str:
        return f"model-attempt-{self.sequence}-{self.id}"

    def tagged_usage(self, usage: dict | None = None) -> dict:
        raw = dict(usage or {})
        raw["_eden_attempt_id"] = self.projection_id
        if self.usage is not None:
            inputs, outputs, cached = self.usage
            raw.update(prompt_tokens=inputs, completion_tokens=outputs,
                       cached_input_tokens=cached, usage_reported=True)
        else:
            raw["usage_reported"] = False
        return raw

    def finish(self, returned: bool) -> None:
        from app.services.budget_manager import _cost_for_tokens
        cost = _cost_for_tokens(self.pricing, *self.usage) if self.usage is not None else None
        if cost is not None and self.scope.kind == "wcs":
            # Preserve WCS's pre-existing conservative price and upward rounding.
            rate = max(self.pricing.input_usd_per_million, self.pricing.cached_input_usd_per_million or Decimal(0))
            cost = ((rate * self.usage[0] + self.pricing.output_usd_per_million * self.usage[1])
                    / Decimal(1000000)).quantize(Decimal("0.00000001"), rounding=ROUND_CEILING)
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
    try:
        attempt = ModelAttempt(provider, model, prompt_text, max_output)
    except (sqlite3.Error, OSError) as error:
        raise AttemptAdmissionError("Model journal unavailable; no network request sent") from error
    try:
        yield attempt
    except BaseException as error:
        attempt.finish(False)
        # Preserve exception classes used by existing timeout/validation paths.
        if attempt.scope.kind in {"saved", "ephemeral", "preview"}:
            error.eden_attempt_usage = attempt.tagged_usage(getattr(error, "usage", None))
            if hasattr(error, "usage"):
                error.usage = error.eden_attempt_usage
        raise
    else:
        attempt.finish(True)
