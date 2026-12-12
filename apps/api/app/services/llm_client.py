import asyncio
import json
import os
from typing import Any

import httpx


# Re-export ModelResult for existing compile/diagnostic and test callers.
from app.services.completion_port import (
    ModelResult, prepare_completion, parse_completion_response,
)


def primary_timeout_seconds() -> float:
    try:
        value=float(os.getenv("LLM_TIMEOUT_SECONDS", "240"))
    except (TypeError, ValueError):
        return 240.0
    return value if 10 <= value <= 600 else 240.0


class OpenAICompatibleClient:
    """Small server-side adapter for Chat Completions-compatible gateways."""

    def __init__(self) -> None:
        self.timeout_seconds = primary_timeout_seconds()
        self.base_url = os.getenv("LLM_BASE_URL", "").strip().rstrip("/")
        self.api_key = os.getenv("LLM_API_KEY", "").strip()
        self.model = os.getenv("LLM_MODEL", "").strip()
        self.chat_path = os.getenv("LLM_CHAT_COMPLETIONS_PATH", "/chat/completions").strip()

    @property
    def configured(self) -> bool:
        return bool(self.base_url and self.api_key and self.model)

    async def complete(
        self,
        messages: list[dict[str, str]],
        *,
        max_tokens: int | None = None,
    ) -> ModelResult:
        if not self.configured:
            raise RuntimeError("LLM gateway is not configured")

        request = prepare_completion(messages, max_tokens)
        path = self.chat_path if self.chat_path.startswith("/") else "/" + self.chat_path
        # httpx limits individual I/O phases. Bound the complete transport
        # operation too, so a trickling response cannot extend the turn forever.
        from app.services.model_attempts import model_attempt
        from app.services.budget_manager import load_budget_config
        ceiling = request.max_tokens or load_budget_config().max_primary_output_tokens
        prompt = json.dumps(request.messages, ensure_ascii=False, separators=(",", ":"))
        with model_attempt("primary", self.model, prompt, ceiling) as attempt:
            async with asyncio.timeout(self.timeout_seconds):
                async with httpx.AsyncClient(timeout=httpx.Timeout(self.timeout_seconds)) as client:
                    request_body: dict[str, Any] = {
                        "model": self.model,
                        "messages": request.messages,
                        "temperature": 0.65,
                    }
                    if request.max_tokens is not None:
                        request_body["max_tokens"] = request.max_tokens
                    response = await client.post(
                        self.base_url + path,
                        headers={
                            "Authorization": "Bearer " + self.api_key,
                            "Content-Type": "application/json",
                        },
                        json=request_body,
                    )
                    response.raise_for_status()
                    payload = response.json()

            attempt.observe(payload)

            result = parse_completion_response(payload, self.model)
            if attempt.scope.kind in {"saved", "ephemeral", "preview"}:
                result.usage = attempt.tagged_usage(result.usage)
            return result


def parse_json_content(content: str) -> dict[str, Any]:
    cleaned = content.strip()
    if cleaned.startswith("```"):
        lines = cleaned.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        cleaned = "\n".join(lines).strip()
    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start < 0 or end < start:
        raise ValueError("Model response did not contain a JSON object")
    parsed = json.loads(cleaned[start : end + 1])
    if not isinstance(parsed, dict):
        raise ValueError("Model response JSON must be an object")
    return parsed


def _safe_token_count(*values: Any) -> int:
    for value in values:
        if value is None:
            continue
        try:
            parsed = int(value)
        except (TypeError, ValueError, OverflowError):
            continue
        if parsed > 0:
            return parsed
    return 0


def cache_metrics_from_usage(usage: dict[str, Any]) -> dict[str, int | float | bool]:
    prompt_tokens = _safe_token_count(
        usage.get("prompt_tokens"), usage.get("input_tokens"), usage.get("input_token_count")
    )
    details = usage.get("prompt_tokens_details") or usage.get("input_tokens_details") or {}
    if not isinstance(details, dict):
        details = {}
    completion_tokens = _safe_token_count(
        usage.get("completion_tokens"), usage.get("output_tokens"), usage.get("output_token_count")
    )
    cached_tokens = _safe_token_count(
        details.get("cached_tokens"),
        details.get("cache_read_input_tokens"),
        usage.get("cached_input_tokens"),
        usage.get("prompt_cache_hit_tokens"),
        usage.get("cache_read_input_tokens"),
    )
    cached_tokens = min(cached_tokens, prompt_tokens) if prompt_tokens else 0
    ratio = round(cached_tokens / prompt_tokens, 4) if prompt_tokens > 0 else 0.0
    reported_total = _safe_token_count(usage.get("total_tokens"), usage.get("total_token_count"))
    usage_reported = any(
        key in usage
        for key in (
            "prompt_tokens", "input_tokens", "input_token_count",
            "completion_tokens", "output_tokens", "output_token_count",
            "total_tokens", "total_token_count", "prompt_tokens_details",
            "input_tokens_details",
        )
    )
    return {
        "input_tokens": prompt_tokens,
        "output_tokens": completion_tokens,
        "total_tokens": reported_total or (prompt_tokens + completion_tokens),
        "cached_input_tokens": cached_tokens,
        "cache_hit_ratio": ratio,
        "usage_reported": usage_reported,
    }
