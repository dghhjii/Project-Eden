from __future__ import annotations

from typing import Any, Literal

from app.compat.legacy_runtime import (
    project_runtime_metadata_to_legacy_state,
    runtime_metadata_from_legacy_state,
)
from app.domain.runtime import SessionRuntimeMetadata, UsageLedgerEntry
from app.schemas import WorldState
from app.services.llm_client import cache_metrics_from_usage
from app.services.budget_manager import estimate_usage_cost
from app.services.model_attempts import projection_receipt


def append_runtime_usage(
    metadata: SessionRuntimeMetadata,
    *,
    turn_index: int,
    provider: Literal["primary", "jev"],
    task_type: Literal["story_turn", "action_routing", "social_simulation", "director_selection", "recipe_planning"],
    model: str,
    usage: dict[str, Any] | None,
    estimated_cost_usd: float | None = None,
) -> None:
    """Record one call in the turn-owned runtime ledger, without world state."""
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

    receipt = projection_receipt(raw_usage, provider)
    if receipt is not None:
        # The current invocation's actual receipt owns pricing and identity.
        # The same receipt can appear in a detached semantic repair ledger and
        # the eventual coordinator ledger, but never twice in one projection.
        receipt_id = raw_usage["_eden_attempt_id"]
        if any(entry.id == receipt_id for entry in metadata.usage_ledger):
            return
        cost = receipt["charged_usd"]
        usage_reported = receipt["input_tokens"] is not None and receipt["output_tokens"] is not None
        metrics = {
            "input_tokens": receipt["input_tokens"] or 0,
            "output_tokens": receipt["output_tokens"] or 0,
            "total_tokens": (receipt["input_tokens"] or 0) + (receipt["output_tokens"] or 0),
            "cached_input_tokens": receipt["cached_tokens"] or 0,
        }
        cost_source = ("reported_usage" if receipt["status"] == "reported"
                       else "preflight_estimate" if cost is not None else "unavailable")
        model = receipt["model"]
    else:
        receipt_id = None
    base_id=f"usage-{turn_index}-{task_type}"
    # Replaying a fictional turn may incur a distinct real call. Preserve
    # historical IDs and allocate a new identity when the index is reused.
    used={entry.id for entry in metadata.usage_ledger}
    entry_id=receipt_id or (base_id if base_id not in used else f"{base_id}-{metadata.total_calls+1}")
    while entry_id in used:
        entry_id += "x"
    entry = UsageLedgerEntry(
        id=entry_id,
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
    )
    metadata.usage_ledger = (metadata.usage_ledger + [entry])[-500:]
    metadata.total_calls += 1

    if cost is None:
        metadata.unpriced_calls += 1
    else:
        metadata.total_estimated_cost_usd = round(
            float(metadata.total_estimated_cost_usd) + cost,
            8,
        )

    if (
        metadata.budget.enabled
        and metadata.budget.tracking_started_turn is not None
        and turn_index >= metadata.budget.tracking_started_turn
    ):
        if cost is None:
            metadata.budget.unpriced_calls += 1
        else:
            metadata.budget.spent_usd = round(
                float(metadata.budget.spent_usd) + cost,
                8,
            )




def append_model_usage(
    state: WorldState,
    *,
    turn_index: int,
    provider: Literal["primary", "jev"],
    task_type: Literal["story_turn", "action_routing", "social_simulation", "director_selection", "recipe_planning"],
    model: str,
    usage: dict[str, Any] | None,
    estimated_cost_usd: float | None = None,
) -> None:
    """Compatibility facade for callers without a separate runtime ledger."""
    metadata = runtime_metadata_from_legacy_state(state)
    append_runtime_usage(
        metadata, turn_index=turn_index, provider=provider, task_type=task_type,
        model=model, usage=usage, estimated_cost_usd=estimated_cost_usd,
    )
    projected = project_runtime_metadata_to_legacy_state(state, metadata)
    for field in (
        "model_usage",
        "model_usage_total_calls",
        "total_estimated_cost_usd",
        "unpriced_model_calls",
        "budget_enabled",
        "budget_limit_usd",
        "budget_tracking_started_turn",
        "budget_spent_usd",
        "budget_unpriced_calls",
    ):
        setattr(state, field, getattr(projected, field))
