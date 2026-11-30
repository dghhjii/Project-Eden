from __future__ import annotations

from typing import Any, Literal

from app.schemas import ModelUsageRecord, WorldState
from app.services.llm_client import cache_metrics_from_usage
from app.services.budget_manager import estimate_usage_cost


def append_model_usage(
    state: WorldState,
    *,
    turn_index: int,
    provider: Literal["primary", "jev"],
    task_type: Literal["story_turn", "action_routing", "social_simulation"],
    model: str,
    usage: dict[str, Any] | None,
    estimated_cost_usd: float | None = None,
) -> None:
    """Persist token usage without storing prompts, completions, or credentials."""
    raw_usage = usage if isinstance(usage, dict) else {}
    metrics = cache_metrics_from_usage(raw_usage)
    usage_reported = (
        bool(raw_usage["usage_reported"])
        if "usage_reported" in raw_usage
        else bool(metrics["usage_reported"])
    )
    reported_cost = estimate_usage_cost(provider, raw_usage) if usage_reported else None
    cost = reported_cost if reported_cost is not None else estimated_cost_usd
    cost = round(max(0.0, float(cost)), 8) if cost is not None else None
    cost_source = (
        "reported_usage" if reported_cost is not None
        else "preflight_estimate" if cost is not None
        else "unavailable"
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
        estimated_cost_usd=cost,
        cost_source=cost_source,
    ))
    state.model_usage_total_calls += 1
    if cost is None:
        state.unpriced_model_calls += 1
    else:
        state.total_estimated_cost_usd = round(state.total_estimated_cost_usd + cost, 8)
    if (
        state.budget_enabled
        and state.budget_tracking_started_turn is not None
        and turn_index >= state.budget_tracking_started_turn
    ):
        if cost is None:
            state.budget_unpriced_calls += 1
        else:
            state.budget_spent_usd = round(state.budget_spent_usd + cost, 8)
    state.model_usage = state.model_usage[-500:]
