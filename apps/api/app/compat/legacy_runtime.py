from __future__ import annotations

from app.domain.runtime import SessionBudgetMetadata, SessionRuntimeMetadata, UsageLedgerEntry
from app.schemas import ModelUsageRecord, WorldState


def budget_metadata_from_legacy_state(state: WorldState) -> SessionBudgetMetadata:
    """Read only the budget compatibility fields, without copying the ledger."""
    return SessionBudgetMetadata(
        enabled=state.budget_enabled,
        limit_usd=state.budget_limit_usd,
        tracking_started_turn=state.budget_tracking_started_turn,
        spent_usd=state.budget_spent_usd,
        unpriced_calls=state.budget_unpriced_calls,
    )


def runtime_metadata_from_legacy_state(state: WorldState) -> SessionRuntimeMetadata:
    """Read the legacy WorldState telemetry fields into their new domain boundary."""
    ledger = [
        UsageLedgerEntry.model_validate(item.model_dump(mode="python"))
        for item in state.model_usage[-500:]
    ]
    total_calls = max(state.model_usage_total_calls, len(ledger), state.unpriced_model_calls)
    return SessionRuntimeMetadata(
        usage_ledger=ledger,
        total_calls=total_calls,
        total_estimated_cost_usd=state.total_estimated_cost_usd,
        unpriced_calls=state.unpriced_model_calls,
        budget=budget_metadata_from_legacy_state(state),
    )


def project_runtime_metadata_to_legacy_state(
    state: WorldState,
    metadata: SessionRuntimeMetadata,
) -> WorldState:
    """Project new runtime metadata into v12-compatible legacy WorldState fields.

    This adapter preserves the existing API and save format while callers migrate
    incrementally. It never changes the supplied WorldState instance.
    """
    runtime = SessionRuntimeMetadata.model_validate(metadata.model_dump(mode="python"))
    projected = state.model_copy(deep=True)
    projected.model_usage = [
        ModelUsageRecord.model_validate(item.model_dump(mode="python"))
        for item in runtime.usage_ledger[-500:]
    ]
    projected.model_usage_total_calls = runtime.total_calls
    projected.total_estimated_cost_usd = float(runtime.total_estimated_cost_usd)
    projected.unpriced_model_calls = runtime.unpriced_calls
    projected.budget_enabled = runtime.budget.enabled
    projected.budget_limit_usd = (
        float(runtime.budget.limit_usd) if runtime.budget.limit_usd is not None else None
    )
    projected.budget_tracking_started_turn = runtime.budget.tracking_started_turn
    projected.budget_spent_usd = float(runtime.budget.spent_usd)
    projected.budget_unpriced_calls = runtime.budget.unpriced_calls
    return projected
