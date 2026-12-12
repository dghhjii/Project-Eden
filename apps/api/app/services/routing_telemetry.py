"""F4-G: bounded content-free diagnostics for one turn invocation.

This is a technical observation, not authoritative state, billing, or a
persisted audit ledger. No identifiers, free text, model names, prompts,
exceptions, credentials or usage/cost fields enter the trace.
"""
from __future__ import annotations

import json
import logging
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import asdict, dataclass, field
from functools import wraps
from typing import Literal, get_args

import httpx

from app.services.task_routing import (
    EligibilityReason, RouteDecisionReason, RouteMode, TaskCategory,
)

Stage = Literal[
    "initial_route", "task_category", "eligibility", "route_decision",
    "selected_route", "final_route", "route_port", "story_port", "social_port", "director_port",
    "recipe_port", "story_fallback", "dispatch", "claim", "schedule", "scheduled_candidates",
    "primary_acceptance", "primary_receipts", "background_batch",
    "background_events", "final_events", "story_patterns", "candidate", "turn_end",
    "reason_code", "disposition", "provider_attempted", "execution_status", "native_intent",
]
Code = (
    EligibilityReason | RouteDecisionReason | RouteMode | TaskCategory | Literal[
        "direct_story", "attempted", "received", "parsed", "timeout", "invalid_response",
        "error", "disabled", "budget_denied", "invalid_request", "major_event",
        "daily_boundary", "both", "invalid_snapshot", "no_relevant_event", "cooldown",
        "claimed", "duplicate_claim", "not_due_or_stale", "duplicate_attempt",
        "batch_exhausted", "empty", "invalid_batch", "admitted", "npc_action",
        "faction_action", "npc_interaction", "npc_relationship", "accepted",
        "rejected", "not_evaluated", "retained", "ready", "revision_mismatch",
        "saved_committed", "ephemeral_returned", "aborted",
        "execute", "display", "interact", "preview", "confirm", "need_input",
        "reject", "unresolved", "unavailable", "not_attempted", "not_applicable",
        "read_only", "saved_read_only", "ephemeral_read_only", "bound",
    ]
)
TurnPath = Literal["saved", "ephemeral", "internal"]
_MAX_EVENTS = 64


def _literal_values(annotation) -> frozenset[str]:
    values = set()
    for arg in get_args(annotation):
        if isinstance(arg, str):
            values.add(arg)
        else:
            values.update(_literal_values(arg))
    return frozenset(values)


_STAGES = _literal_values(Stage)
_CODES = _literal_values(Code)
_PATHS = _literal_values(TurnPath)
logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class RouteTraceEvent:
    stage: Stage
    code: Code
    count: int = 0


@dataclass
class _TurnTrace:
    path: TurnPath
    events: list[RouteTraceEvent] = field(default_factory=list)
    truncated: bool = False


_active: ContextVar[_TurnTrace | None] = ContextVar("turn_route_trace", default=None)


def record(stage: Stage, code: Code, count: int = 0) -> None:
    """Best-effort, allowlisted enum/count only; never affect game execution."""
    try:
        trace = _active.get()
        if (trace is None or type(stage) is not str or stage not in _STAGES
                or type(code) is not str or code not in _CODES
                or type(count) is not int or not 0 <= count <= 1_000_000):
            return
        if len(trace.events) >= _MAX_EVENTS:
            trace.truncated = True
            return
        trace.events.append(RouteTraceEvent(stage, code, count))
    except Exception:
        # Diagnostics cannot cause a turn failure or change any fact.
        pass


def record_port_error(stage: Stage, error: Exception) -> None:
    # Classify by type, never by message or exception repr.
    try:
        code = ("timeout" if isinstance(error, (TimeoutError, httpx.TimeoutException))
                else "invalid_response" if isinstance(error, ValueError)
                else "error")
        record(stage, code)
    except Exception:
        pass


def _publish(path: TurnPath, events: tuple[RouteTraceEvent, ...], truncated: bool) -> None:
    logger.info("runtime_route_trace %s", json.dumps({
        "schema_version": 1, "path": path,
        "events": [asdict(event) for event in events], "truncated": truncated,
    }, separators=(",", ":")))


@contextmanager
def trace_scope(path: TurnPath = "internal"):
    """Invocation-local context; concurrent requests cannot share a trace."""
    trace = _TurnTrace(path if path in _PATHS else "internal")
    token = _active.set(trace)
    try:
        yield
    finally:
        try:
            if trace.path != "internal" and not any(
                event.stage == "turn_end" for event in trace.events
            ):
                record("turn_end", "aborted")
            _publish(trace.path, tuple(trace.events), trace.truncated)
        except Exception:
            pass
        finally:
            _active.reset(token)


def trace_turn(path: TurnPath):
    """Preserve endpoint signature and all success/error/commit behavior."""
    def decorate(func):
        @wraps(func)
        async def wrapped(*args, **kwargs):
            with trace_scope(path):
                return await func(*args, **kwargs)
        return wrapped
    return decorate
