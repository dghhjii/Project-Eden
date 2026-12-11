"""F4-C application completion contract; no provider transport or world authority."""
from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass
from typing import Any, Protocol


@dataclass(frozen=True)
class CompletionRequest:
    messages: list[dict[str, str]]
    max_tokens: int | None = None


@dataclass
class ModelResult:
    content: str
    model: str
    usage: dict[str, Any]


class CompletionPort(Protocol):
    @property
    def configured(self) -> bool: ...

    @property
    def model(self) -> str: ...

    async def complete(
        self, messages: list[dict[str, str]], *, max_tokens: int | None = None,
    ) -> ModelResult: ...


class CompletionResponseError(ValueError):
    """A received but unusable completion; retain reported invocation evidence."""

    def __init__(self, message: str, *, model: str, usage: dict[str, Any]):
        super().__init__(message)
        self.model = model
        self.usage = deepcopy(usage)
        self.code = {
            "Model gateway returned invalid response": "invalid_envelope",
            "Model gateway returned no choices": "no_choices",
            "Model gateway truncated output at token limit": "length",
            "Model gateway returned invalid message": "invalid_message",
            "Model gateway returned invalid text part": "invalid_text_part",
            "Model gateway returned empty content": "empty_content",
        }.get(message, "invalid_completion")


def prepare_completion(
    messages: list[dict[str, str]], max_tokens: int | None = None,
) -> CompletionRequest:
    # Preserve exact message order/content for stable prompt prefix caching.
    return CompletionRequest(
        deepcopy(messages),
        None if max_tokens is None else max(1, min(24576, int(max_tokens))),
    )


def parse_completion_response(payload: object, configured_model: str) -> ModelResult:
    """Validate the existing completion envelope without interpreting story facts."""
    model = configured_model
    usage: dict[str, Any] = {}
    if isinstance(payload, dict):
        model = str(payload.get("model") or configured_model)
        raw_usage = payload.get("usage")
        if isinstance(raw_usage, dict):
            usage = deepcopy(raw_usage)
    def invalid(message: str) -> CompletionResponseError:
        return CompletionResponseError(message, model=model, usage=usage)

    if not isinstance(payload, dict):
        raise invalid("Model gateway returned invalid response")
    choices = payload.get("choices")
    if not isinstance(choices, list) or not choices or not isinstance(choices[0], dict):
        raise invalid("Model gateway returned no choices")
    if choices[0].get("finish_reason") == "length":
        raise invalid("Model gateway truncated output at token limit")
    message = choices[0].get("message")
    if not isinstance(message, dict):
        raise invalid("Model gateway returned invalid message")
    content = message.get("content", "")
    if isinstance(content, list):
        parts = [part.get("text", "") for part in content if isinstance(part, dict)]
        if not all(isinstance(part, str) for part in parts):
            raise invalid("Model gateway returned invalid text part")
        content = "".join(parts)
    if not isinstance(content, str) or not content.strip():
        raise invalid("Model gateway returned empty content")
    return ModelResult(content=content, model=model, usage=usage)
