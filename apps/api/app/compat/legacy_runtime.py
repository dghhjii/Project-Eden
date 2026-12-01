from __future__ import annotations

import json

from app.domain.runtime import (
    SessionBudgetMetadata, SessionRuntimeMetadata, UsageLedgerEntry,
    load_persisted_runtime_metadata, validate_runtime_money,
)
from app.schemas import ModelUsageRecord, WorldState

RUNTIME_PROJECTION_FIELDS = frozenset({
    "model_usage", "model_usage_total_calls", "total_estimated_cost_usd",
    "unpriced_model_calls", "budget_enabled", "budget_limit_usd",
    "budget_tracking_started_turn", "budget_spent_usd", "budget_unpriced_calls",
})


def decode_runtime_snapshot(
    raw_state_json: str, raw_metadata: str | None,
) -> tuple[dict, SessionRuntimeMetadata | None, bool]:
    """Decode authority first; replace only its redundant legacy projection.

    A syntactically invalid or unsupported WorldState is not repairable by
    telemetry metadata. SQL NULL alone permits legacy import.
    """
    metadata = load_persisted_runtime_metadata(raw_metadata) if raw_metadata is not None else None
    if not isinstance(raw_state_json, str):
        raise ValueError("Persisted WorldState must be JSON text")
    raw_state = json.loads(raw_state_json)
    if not isinstance(raw_state, dict):
        raise ValueError("WorldState snapshot must be a JSON object")
    version = raw_state.get("schema_version", 1)
    if type(version) is not int or version < 1 or version > WorldState.model_fields["schema_version"].default:
        raise ValueError("Unsupported persisted WorldState version")
    if metadata is None:
        return raw_state, None, False
    projection = project_runtime_metadata_to_legacy_state(WorldState(), metadata).model_dump(
        mode="json", include=RUNTIME_PROJECTION_FIELDS,
    )
    # Compare JSON representations, not Python's permissive bool/int equality.
    changed = any(
        key not in raw_state or json.dumps(raw_state[key], sort_keys=True) != json.dumps(value, sort_keys=True)
        for key, value in projection.items()
    )
    return {**raw_state, **projection}, metadata, changed


def runtime_metadata_from_legacy_payload(payload: dict) -> SessionRuntimeMetadata:
    """Validate only the legacy import fields without altering world facts."""
    return runtime_metadata_from_legacy_state(WorldState.model_validate({
        key: value for key, value in payload.items() if key in RUNTIME_PROJECTION_FIELDS
    }))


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
    metadata = SessionRuntimeMetadata(
        usage_ledger=ledger,
        total_calls=total_calls,
        total_estimated_cost_usd=state.total_estimated_cost_usd,
        unpriced_calls=state.unpriced_model_calls,
        budget=budget_metadata_from_legacy_state(state),
    )
    validate_runtime_money(metadata)
    return metadata


def project_runtime_metadata_to_legacy_state(
    state: WorldState,
    metadata: SessionRuntimeMetadata,
) -> WorldState:
    """Project new runtime metadata into v12-compatible legacy WorldState fields.

    This adapter preserves the existing API and save format while callers migrate
    incrementally. It never changes the supplied WorldState instance.
    """
    runtime = SessionRuntimeMetadata.model_validate(metadata.model_dump(mode="python"))
    validate_runtime_money(runtime)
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
