import json
import os
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlsplit

import httpx


JEV_ENDPOINT = "https://api.commandcode.ai/provider/v1/systemone"
ALLOWED_MODELS = {"typesafe/jev", "typesafe/jev-1.14.0"}
MAX_QUESTIONS_PER_REQUEST = 100
MAX_STATE_CHARACTERS = 24_000


@dataclass
class JevResult:
    answers: dict[str, dict[str, Any]]
    model: str
    usage: dict[str, Any]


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
        if not isinstance(questions, dict) or not 1 <= len(questions) <= MAX_QUESTIONS_PER_REQUEST:
            raise ValueError("JEV accepts between 1 and 100 questions per request")

        state_text = (
            json.dumps(state, ensure_ascii=False, separators=(",", ":"))
            if isinstance(state, dict)
            else state
        )
        if not isinstance(state_text, str) or not state_text.strip():
            raise ValueError("JEV state must be a non-empty string or JSON object")
        if len(state_text) > MAX_STATE_CHARACTERS:
            raise ValueError("JEV state exceeds the conservative 32K-context safety limit")

        normalized_questions: dict[str, dict[str, Any]] = {}
        for key, question in questions.items():
            if not isinstance(key, str) or not key.strip() or len(key) > 64:
                raise ValueError("JEV question keys must be non-empty strings of at most 64 characters")
            if not isinstance(question, dict):
                raise ValueError("Each JEV question must be an object")
            kind = question.get("type")
            instructions = question.get("instructions")
            if not isinstance(kind, str) or kind not in {"noul", "choice", "score"}:
                raise ValueError(f"Unsupported JEV question type for {key}")
            if not isinstance(instructions, str) or not instructions.strip() or len(instructions) > 2_000:
                raise ValueError(f"JEV question {key} requires concise instructions")
            item: dict[str, Any] = {"type": kind, "instructions": instructions.strip()}
            criteria = question.get("criteria")
            if kind == "choice":
                if not isinstance(criteria, dict) or not 2 <= len(criteria) <= 20:
                    raise ValueError(f"JEV choice question {key} requires 2-20 named criteria")
                item["criteria"] = criteria
            elif kind == "score":
                if not isinstance(criteria, list) or not 2 <= len(criteria) <= 20:
                    raise ValueError(f"JEV score question {key} requires 2-20 ordered criteria")
                item["criteria"] = criteria
            elif criteria is not None:
                if not isinstance(criteria, dict) or set(criteria) - {"true", "false"}:
                    raise ValueError(f"JEV noul criteria for {key} must describe true / false")
                item["criteria"] = criteria
            normalized_questions[key] = item

        async with httpx.AsyncClient(timeout=httpx.Timeout(45.0)) as client:
            response = await client.post(
                JEV_ENDPOINT,
                headers={
                    "Authorization": "Bearer " + self.api_key,
                    "Content-Type": "application/json",
                },
                json={
                    "model": self.model,
                    "state": state_text,
                    "questions": normalized_questions,
                },
            )
            response.raise_for_status()
            payload = response.json()

        if not isinstance(payload, dict):
            raise ValueError("JEV response must be a JSON object")
        answers = payload.get("answers")
        if not isinstance(answers, dict):
            raise ValueError("JEV returned no answers object")
        missing = set(normalized_questions) - set(answers)
        if missing:
            raise ValueError("JEV response omitted one or more requested answers")
        return JevResult(
            answers={key: value for key, value in answers.items() if isinstance(value, dict)},
            model=str(payload.get("model") or self.model),
            usage=payload.get("usage") if isinstance(payload.get("usage"), dict) else {},
        )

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
