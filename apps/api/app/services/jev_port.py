"""F4-B: shared JEV batch contract, independent of transport and world mutation."""
from __future__ import annotations

import json
import math
from copy import deepcopy
from dataclasses import dataclass
from typing import Any, Protocol

MAX_QUESTIONS_PER_REQUEST = 100
MAX_STATE_CHARACTERS = 24_000
JevQuestions = dict[str, dict[str, Any]]


@dataclass(frozen=True)
class JevBatchRequest:
    state: str
    questions: JevQuestions


@dataclass
class JevResult:
    answers: dict[str, dict[str, Any]]
    model: str
    usage: dict[str, Any]


class JevDecisionPort(Protocol):
    """Consumer-facing batch interface; no transport, credentials or state writes."""

    @property
    def configured(self) -> bool: ...

    @property
    def model(self) -> str: ...

    async def evaluate(self, state: str | dict[str, Any], questions: JevQuestions) -> JevResult: ...


def prepare_jev_batch(state: str | dict[str, Any], questions: JevQuestions) -> JevBatchRequest:
    """Normalize the existing wire contract before either real or mock evaluation."""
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
        if not isinstance(kind, str) or kind not in {"noul", "choice", "score", "recipe"}:
            raise ValueError(f"Unsupported JEV question type for {key}")
        if not isinstance(instructions, str) or not instructions.strip() or len(instructions) > 2_000:
            raise ValueError(f"JEV question {key} requires concise instructions")
        item: dict[str, Any] = {"type": kind, "instructions": instructions.strip()}
        criteria = question.get("criteria")
        if kind == "recipe":
            # Extra fields and a missing required schema are distinct errors.
            # Missing/null schema must reach the strict-schema validation below.
            if set(question) - {"type", "instructions", "schema"}:
                raise ValueError(f"JEV recipe question {key} has unsupported fields")
            schema = question.get("schema")
            if (not isinstance(schema, dict) or schema.get("type") != "object"
                    or schema.get("additionalProperties") is not False
                    or not isinstance(schema.get("required"), list)
                    or not isinstance(schema.get("properties"), dict)
                    or criteria is not None):
                raise ValueError(f"JEV recipe question {key} requires a strict object schema")
            if len(json.dumps(schema, ensure_ascii=False, separators=(",", ":"))) > 8_000:
                raise ValueError(f"JEV recipe schema {key} is too large")
            item["schema"] = deepcopy(schema)
        elif kind == "choice":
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
    return JevBatchRequest(state_text, deepcopy(normalized_questions))


def parse_jev_batch_response(request: JevBatchRequest, payload: object, model: str) -> JevResult:
    """Reject a missing batch/key; malformed individual objects cannot authorize decisions.

    Additional keys remain compatible with the old result type; consumers only
    inspect their own requested keys. The requested choice itself is untrusted.
    """
    if not isinstance(payload, dict):
        raise ValueError("JEV response must be a JSON object")
    answers = payload.get("answers")
    if not isinstance(answers, dict):
        raise ValueError("JEV returned no answers object")
    missing = set(request.questions) - set(answers)
    if missing:
        raise ValueError("JEV response omitted one or more requested answers")
    return JevResult(
        answers={key: value for key, value in answers.items() if isinstance(value, dict)},
        model=str(payload.get("model") or model),
        usage=payload.get("usage") if isinstance(payload.get("usage"), dict) else {},
    )


def _probability(value: object) -> float | None:
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        return None
    try:
        number = float(value)
    except OverflowError:
        return None
    if not math.isfinite(number):
        return None
    return min(1.0, max(0.0, number))


def read_choice_answer(answer: object) -> tuple[str | None, float, dict[str, float]]:
    """Return a safe choice candidate; absent type remains legacy-compatible."""
    if not isinstance(answer, dict) or ("type" in answer and answer["type"] != "choice"):
        return None, 0.0, {}
    selected = answer.get("choice")
    if not isinstance(selected, str):
        return None, 0.0, {}
    raw = answer.get("probabilities")
    probabilities: dict[str, float] = {}
    if isinstance(raw, dict):
        for option, value in raw.items():
            probability = _probability(value)
            if probability is not None:
                probabilities[str(option)[:64]] = probability
    confidence = _probability(answer.get("confidence"))
    if confidence is None:
        confidence = probabilities.get(selected, 0.0)
    return selected, confidence, probabilities
