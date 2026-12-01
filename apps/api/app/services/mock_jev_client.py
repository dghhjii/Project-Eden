"""Deterministic scripted JEV adapter. No network, credentials or real billing."""
from __future__ import annotations

from collections.abc import Sequence
from copy import deepcopy
from dataclasses import replace
from typing import Any

from app.services.jev_port import (
    JevBatchRequest, JevQuestions, JevResult, prepare_jev_batch, parse_jev_batch_response,
)


class MockJevClient:
    """Each valid invocation consumes exactly one raw response or exception.

    Calls contain detached normalized requests. No default guessed answers,
    retries, sleep, randomness, environment configuration or HTTP.
    """

    model = "mock-jev"

    def __init__(self, replies: Sequence[object] = (), *, configured: bool = True):
        self.configured = configured
        self._replies = list(replies)
        self.calls: list[JevBatchRequest] = []

    async def evaluate(
        self, state: str | dict[str, Any], questions: JevQuestions, *, require_enabled: bool = True,
    ) -> JevResult:
        if require_enabled and not self.configured:
            raise RuntimeError("Mock JEV is disabled")
        batch = prepare_jev_batch(state, questions)
        index = len(self.calls)
        self.calls.append(batch)
        if index >= len(self._replies):
            raise RuntimeError("Mock JEV script exhausted")
        reply = self._replies[index]
        if isinstance(reply, Exception):
            raise reply
        result = parse_jev_batch_response(batch, deepcopy(reply), self.model)
        # A scripted payload must not impersonate a live service's telemetry.
        return replace(result, model=self.model)
