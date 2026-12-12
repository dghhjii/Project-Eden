import os
from typing import Any
from urllib.parse import urlsplit

import httpx


JEV_ENDPOINT = "https://api.commandcode.ai/provider/v1/systemone"
ALLOWED_MODELS = {"typesafe/jev", "typesafe/jev-1.14.0"}
# Re-export the legacy public constants/result for existing callers.
from app.services.jev_port import (
    MAX_QUESTIONS_PER_REQUEST, MAX_STATE_CHARACTERS, JevResult,
    prepare_jev_batch, parse_jev_batch_response,
)


def _is_command_code_provider(base_url: str) -> bool:
    parsed = urlsplit(base_url.strip().rstrip("/"))
    return (
        parsed.scheme == "https"
        and parsed.hostname == "api.commandcode.ai"
        and parsed.path.rstrip("/") == "/provider/v1"
    )


class JevClient:
    """Command Code Provider API adapter for TypeSafe's structured decision model."""

    def __init__(self) -> None:
        self.enabled = os.getenv("JEV_ENABLED", "false").strip().lower() in {
            "1", "true", "yes", "on"
        }
        requested_model = os.getenv("JEV_MODEL", "typesafe/jev").strip()
        self.model = requested_model if requested_model in ALLOWED_MODELS else "typesafe/jev"
        dedicated_key = os.getenv("JEV_API_KEY", "").strip()
        if dedicated_key:
            self.api_key = dedicated_key
            self.api_key_source = "dedicated"
        elif _is_command_code_provider(os.getenv("LLM_BASE_URL", "")):
            self.api_key = os.getenv("LLM_API_KEY", "").strip()
            self.api_key_source = "shared_command_code" if self.api_key else "missing"
        else:
            self.api_key = ""
            self.api_key_source = "missing"

    @property
    def available(self) -> bool:
        return bool(self.api_key)

    @property
    def configured(self) -> bool:
        return self.enabled and self.available

    async def evaluate(
        self,
        state: str | dict[str, Any],
        questions: dict[str, dict[str, Any]],
        *,
        require_enabled: bool = True,
    ) -> JevResult:
        if require_enabled and not self.enabled:
            raise RuntimeError("JEV is disabled")
        if not self.available:
            raise RuntimeError("JEV Provider API key is not configured")
        batch = prepare_jev_batch(state, questions)

        from app.services.model_attempts import model_attempt
        import json
        # JEV has no wire max_tokens; this is an estimate, not a hard ceiling.
        prompt = json.dumps({"state": batch.state, "questions": batch.questions},
                            ensure_ascii=False, separators=(",", ":"))
        with model_attempt("jev", self.model, prompt, 4096) as attempt:
            async with httpx.AsyncClient(timeout=httpx.Timeout(45.0)) as client:
                response = await client.post(
                    JEV_ENDPOINT,
                    headers={
                        "Authorization": "Bearer " + self.api_key,
                        "Content-Type": "application/json",
                    },
                    json={
                        "model": self.model,
                        "state": batch.state,
                        "questions": batch.questions,
                    },
                )
                response.raise_for_status()
                payload = response.json()

            attempt.observe(payload)

            result = parse_jev_batch_response(batch, payload, self.model)
            if attempt.scope.kind in {"saved", "ephemeral", "preview"}:
                result.usage = attempt.tagged_usage(result.usage)
            return result

    async def test_connection(self) -> JevResult:
        return await self.evaluate(
            state={"purpose": "Project Eden connection test", "instruction": "Answer the typed question only."},
            questions={
                "connection_ok": {
                    "type": "noul",
                    "instructions": "Is this a harmless API connectivity test rather than a real-world urgent request?",
                }
            },
            require_enabled=False,
        )
