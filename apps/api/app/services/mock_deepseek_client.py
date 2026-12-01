"""Scripted completion adapter; no HTTP, random answers, sleeps or real billing."""
from collections.abc import Sequence
from copy import deepcopy
from dataclasses import replace

from app.services.completion_port import (
    CompletionRequest, CompletionResponseError, ModelResult,
    prepare_completion, parse_completion_response,
)


class MockDeepSeekClient:
    model = "mock-deepseek"

    def __init__(self, replies: Sequence[object] = (), *, configured: bool = True):
        self.configured = configured
        self._replies = list(replies)
        self.calls: list[CompletionRequest] = []

    async def complete(
        self, messages: list[dict[str, str]], *, max_tokens: int | None = None,
    ) -> ModelResult:
        if not self.configured:
            raise RuntimeError("Mock completion is disabled")
        request = prepare_completion(messages, max_tokens)
        index = len(self.calls)
        self.calls.append(request)
        if index >= len(self._replies):
            raise RuntimeError("Mock completion script exhausted")
        reply = self._replies[index]
        if isinstance(reply, CompletionResponseError):
            raise CompletionResponseError(str(reply), model=self.model, usage=reply.usage)
        if isinstance(reply, Exception):
            raise reply
        try:
            result = parse_completion_response(deepcopy(reply), self.model)
        except CompletionResponseError as error:
            raise CompletionResponseError(str(error), model=self.model, usage=error.usage) from None
        return replace(result, model=self.model)
