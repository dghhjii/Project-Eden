from __future__ import annotations

from typing import Any, Literal

from app.schemas import ModelUsageRecord, WorldState
from app.services.llm_client import cache_metrics_from_usage


def append_model_usage(
    state: WorldState,
    *,
    turn_index: int,
    provider: Literal["primary", "jev"],
    task_type: Literal["story_turn", "action_routing", "social_simulation"],
    model: str,
    usage: dict[str, Any] | None,
) -> None:
    """Persist token usage without storing prompts, completions, or credentials."""
    raw_usage = usage if isinstance(usage, dict) else {}
    metrics = cache_metrics_from_usage(raw_usage)
    usage_reported = any(
        key in raw_usage
        for key in (
            "prompt_tokens", "input_tokens", "input_token_count",
            "completion_tokens", "output_tokens", "output_token_count",
            "total_tokens", "total_token_count", "prompt_tokens_details",
            "input_tokens_details",
        )
    )
    state.model_usage.append(ModelUsageRecord(
        id=f"usage-{turn_index}-{task_type}",
        turn_index=turn_index,
        provider=provider,
        task_type=task_type,
        model=(model or "unknown")[:120],
        input_tokens=metrics["input_tokens"],
        output_tokens=metrics["output_tokens"],
        total_tokens=metrics["total_tokens"],
        cached_input_tokens=metrics["cached_input_tokens"],
        usage_reported=usage_reported,
    ))
    state.model_usage = state.model_usage[-500:]
