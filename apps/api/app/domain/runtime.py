from __future__ import annotations

import json
import math
from typing import Literal

from pydantic import Field, StrictBool, StrictFloat, StrictInt, StrictStr, model_validator

from app.domain.entities import DomainModel

MoneyValue = StrictInt | StrictFloat


class UsageLedgerEntry(DomainModel):
    """One provider call's normalized, content-free usage record."""

    id: StrictStr = Field(min_length=1, max_length=96)
    turn_index: StrictInt = Field(ge=0)
    provider: Literal["primary", "jev"]
    task_type: Literal["story_turn", "action_routing", "social_simulation", "director_selection", "recipe_planning"]
    model: StrictStr = Field(default="unknown", max_length=120)
    input_tokens: StrictInt = Field(default=0, ge=0)
    output_tokens: StrictInt = Field(default=0, ge=0)
    total_tokens: StrictInt = Field(default=0, ge=0)
    cached_input_tokens: StrictInt = Field(default=0, ge=0)
    usage_reported: StrictBool = True
    estimated_cost_usd: MoneyValue | None = Field(default=None, ge=0)
    cost_source: Literal["reported_usage", "preflight_estimate", "unavailable"] = "unavailable"


class SessionBudgetMetadata(DomainModel):
    """Technical budget policy and counters; not part of the fictional world."""

    enabled: StrictBool = False
    limit_usd: MoneyValue | None = Field(default=None, ge=0)
    tracking_started_turn: StrictInt | None = Field(default=None, ge=0)
    spent_usd: MoneyValue = Field(default=0.0, ge=0)
    unpriced_calls: StrictInt = Field(default=0, ge=0)


class SessionRuntimeMetadata(DomainModel):
    """Versioned per-save runtime telemetry and budget state."""

    schema_version: StrictInt = Field(default=1, ge=1)
    usage_ledger: list[UsageLedgerEntry] = Field(default_factory=list, max_length=500)
    total_calls: StrictInt = Field(default=0, ge=0)
    total_estimated_cost_usd: MoneyValue = Field(default=0.0, ge=0)
    unpriced_calls: StrictInt = Field(default=0, ge=0)
    budget: SessionBudgetMetadata = Field(default_factory=SessionBudgetMetadata)

    @model_validator(mode="after")
    def validate_counters(self) -> SessionRuntimeMetadata:
        if self.total_calls < len(self.usage_ledger):
            raise ValueError("total_calls cannot be smaller than the retained usage ledger")
        if self.unpriced_calls > self.total_calls:
            raise ValueError("unpriced_calls cannot exceed total_calls")
        return self


def _unique_json_object(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result: dict[str, object] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate persisted runtime metadata key")
        result[key] = value
    return result


def _reject_json_constant(value: str) -> None:
    raise ValueError("Nonfinite persisted runtime metadata number")


def validate_runtime_money(metadata: SessionRuntimeMetadata) -> None:
    """The public compatibility wire uses finite floats, including legacy integers."""
    amounts = [
        metadata.total_estimated_cost_usd, metadata.budget.limit_usd, metadata.budget.spent_usd,
        *(entry.estimated_cost_usd for entry in metadata.usage_ledger),
    ]
    try:
        if any(value is not None and not math.isfinite(float(value)) for value in amounts):
            raise ValueError("Nonfinite persisted runtime metadata money")
    except OverflowError:
        raise ValueError("Out-of-range persisted runtime metadata money") from None


def load_persisted_runtime_metadata(raw: str) -> SessionRuntimeMetadata:
    """Read a complete versioned ledger; never default a corrupt saved ledger."""
    if not isinstance(raw, str):
        raise ValueError("Persisted runtime metadata must be JSON text")
    payload = json.loads(raw, object_pairs_hook=_unique_json_object, parse_constant=_reject_json_constant)
    if not isinstance(payload, dict) or type(payload.get("schema_version")) is not int:
        raise ValueError("Invalid persisted runtime metadata version")
    if payload["schema_version"] != 1:
        raise ValueError("Unsupported persisted runtime metadata version")
    if set(payload) != set(SessionRuntimeMetadata.model_fields):
        raise ValueError("Incomplete persisted runtime metadata")
    budget = payload["budget"]
    if not isinstance(budget, dict) or set(budget) != set(SessionBudgetMetadata.model_fields):
        raise ValueError("Incomplete persisted budget metadata")
    ledger = payload["usage_ledger"]
    if not isinstance(ledger, list) or any(
        not isinstance(entry, dict) or set(entry) != set(UsageLedgerEntry.model_fields)
        for entry in ledger
    ):
        raise ValueError("Incomplete persisted usage ledger entry")
    metadata = SessionRuntimeMetadata.model_validate(payload)
    validate_runtime_money(metadata)
    return metadata


def runtime_continues(
    previous: SessionRuntimeMetadata, candidate: SessionRuntimeMetadata, next_turn_index: int,
) -> bool:
    """Prove the candidate appends this turn's retained calls to the stored ledger.

    Historic imports may contain cumulative counters beyond the retained ledger.
    Keep those counters as the starting point rather than summing old entries.
    Reject an unprovable batch instead of allowing a projection to replace them.
    """
    added = candidate.total_calls - previous.total_calls
    if added < 0 or added > len(candidate.usage_ledger):
        return False
    additions = candidate.usage_ledger[-added:] if added else []
    if candidate.usage_ledger != (previous.usage_ledger + additions)[-500:]:
        return False
    if any(entry.turn_index != next_turn_index for entry in additions):
        return False
    # Budget policy may be refreshed from environment configuration, but the
    # historical tracking epoch, spend and unpriced counters are cumulative.
    started = candidate.budget.tracking_started_turn
    if previous.budget.tracking_started_turn is not None:
        if started != previous.budget.tracking_started_turn:
            return False
    elif started is not None and started != next_turn_index:
        return False
    cost = float(previous.total_estimated_cost_usd)
    unpriced = previous.unpriced_calls
    budget_spent = float(previous.budget.spent_usd)
    budget_unpriced = previous.budget.unpriced_calls
    for entry in additions:
        amount = entry.estimated_cost_usd
        if amount is None:
            unpriced += 1
        else:
            cost = round(cost + float(amount), 8)
        if candidate.budget.enabled and started is not None and entry.turn_index >= started:
            if amount is None:
                budget_unpriced += 1
            else:
                budget_spent = round(budget_spent + float(amount), 8)
    return (
        candidate.total_estimated_cost_usd == cost
        and candidate.unpriced_calls == unpriced
        and candidate.budget.spent_usd == budget_spent
        and candidate.budget.unpriced_calls == budget_unpriced
    )
