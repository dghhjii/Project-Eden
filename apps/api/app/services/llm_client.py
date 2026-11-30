import json
import os
from dataclasses import dataclass
from typing import Any

import httpx


@dataclass
class ModelResult:
    content: str
    model: str
    usage: dict[str, Any]


class OpenAICompatibleClient:
    """Small server-side adapter for Chat Completions-compatible gateways."""

    def __init__(self) -> None:
        self.base_url = os.getenv("LLM_BASE_URL", "").strip().rstrip("/")
        self.api_key = os.getenv("LLM_API_KEY", "").strip()
        self.model = os.getenv("LLM_MODEL", "").strip()
        self.chat_path = os.getenv("LLM_CHAT_COMPLETIONS_PATH", "/chat/completions").strip()

    @property
    def configured(self) -> bool:
        return bool(self.base_url and self.api_key and self.model)

    async def complete(self, messages: list[dict[str, str]]) -> ModelResult:
        if not self.configured:
            raise RuntimeError("LLM gateway is not configured")

        path = self.chat_path if self.chat_path.startswith("/") else "/" + self.chat_path
        async with httpx.AsyncClient(timeout=httpx.Timeout(60.0)) as client:
            response = await client.post(
                self.base_url + path,
                headers={
                    "Authorization": "Bearer " + self.api_key,
                    "Content-Type": "application/json",
                },
                json={
                    "model": self.model,
                    "messages": messages,
                    "temperature": 0.65,
                },
            )
            response.raise_for_status()
            payload = response.json()

        choices = payload.get("choices") or []
        if not choices:
            raise ValueError("Model gateway returned no choices")
        message = (choices[0].get("message") or {})
        content = message.get("content", "")
        if isinstance(content, list):
            content = "".join(
                part.get("text", "") for part in content if isinstance(part, dict)
            )
        if not isinstance(content, str) or not content.strip():
            raise ValueError("Model gateway returned empty content")
        return ModelResult(
            content=content,
            model=str(payload.get("model") or self.model),
            usage=payload.get("usage") or {},
        )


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


def cache_metrics_from_usage(usage: dict[str, Any]) -> dict[str, int | float]:
    prompt_tokens = int(usage.get("prompt_tokens") or usage.get("input_tokens") or 0)
    details = usage.get("prompt_tokens_details") or usage.get("input_tokens_details") or {}
    completion_tokens = int(
        usage.get("completion_tokens")
        or usage.get("output_tokens")
        or usage.get("output_token_count")
        or 0
    )
    cached_tokens = int(
        details.get("cached_tokens")
        or details.get("cache_read_input_tokens")
        or usage.get("cached_input_tokens")
        or usage.get("prompt_cache_hit_tokens")
        or usage.get("cache_read_input_tokens")
        or 0
    )
    cached_tokens = min(cached_tokens, prompt_tokens) if prompt_tokens else cached_tokens
    ratio = round(cached_tokens / prompt_tokens, 4) if prompt_tokens > 0 else 0.0
    return {
        "input_tokens": prompt_tokens,
        "output_tokens": completion_tokens,
        "total_tokens": int(usage.get("total_tokens") or usage.get("total_token_count") or (prompt_tokens + completion_tokens)),
        "cached_input_tokens": cached_tokens,
        "cache_hit_ratio": ratio,
    }
