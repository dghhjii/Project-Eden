from __future__ import annotations

import math
import os
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Any, Literal

from app.compat.legacy_runtime import (
    budget_metadata_from_legacy_state,
    project_runtime_metadata_to_legacy_state,
    runtime_metadata_from_legacy_state,
)
from app.domain.runtime import SessionBudgetMetadata, SessionRuntimeMetadata
from app.schemas import WorldState
from app.services.llm_client import cache_metrics_from_usage


ProviderName = Literal["primary", "jev"]
MILLION = Decimal("1000000")
COST_QUANTUM = Decimal("0.00000001")


@dataclass(frozen=True)
class ProviderPricing:
    input_usd_per_million: Decimal | None
    cached_input_usd_per_million: Decimal | None
    output_usd_per_million: Decimal | None

    @property
    def complete(self) -> bool:
        return self.input_usd_per_million is not None and self.output_usd_per_million is not None


@dataclass(frozen=True)
class BudgetConfig:
    enabled: bool
    session_budget_usd: Decimal
    max_primary_output_tokens: int
    story_reserve_ratio: Decimal
    primary: ProviderPricing
    jev: ProviderPricing


@dataclass(frozen=True)
class BudgetDecision:
    allowed: bool
    estimated_cost_usd: float | None
    remaining_usd: float | None
    reason: str = ""


def _env_decimal(name: str) -> Decimal | None:
    raw = os.getenv(name, "").strip()
    if not raw:
        return None
    try:
        value = Decimal(raw)
    except (InvalidOperation, ValueError):
        return None
    if not value.is_finite() or value < 0:
        return None
    return value


def _env_int(name: str, default: int, minimum: int, maximum: int) -> int:
    try:
        value = int(os.getenv(name, str(default)).strip())
    except (TypeError, ValueError):
        value = default
    return max(minimum, min(maximum, value))


def _provider_pricing(prefix: str) -> ProviderPricing:
    return ProviderPricing(
        input_usd_per_million=_env_decimal(f"{prefix}_INPUT_USD_PER_MILLION"),
        cached_input_usd_per_million=_env_decimal(f"{prefix}_CACHED_INPUT_USD_PER_MILLION"),
        output_usd_per_million=_env_decimal(f"{prefix}_OUTPUT_USD_PER_MILLION"),
    )


def load_budget_config() -> BudgetConfig:
    enabled = os.getenv("EDEN_BUDGET_ENABLED", "false").strip().lower() in {
        "1", "true", "yes", "on"
    }
    try:
        session_budget = Decimal(os.getenv("EDEN_SESSION_BUDGET_USD", "0").strip() or "0")
        if not session_budget.is_finite() or session_budget < 0:
            session_budget = Decimal("0")
    except (InvalidOperation, ValueError):
        session_budget = Decimal("0")
    try:
        reserve = Decimal(os.getenv("EDEN_STORY_RESERVE_RATIO", "0.2").strip() or "0.2")
        if not reserve.is_finite():
            reserve = Decimal("0.2")
    except (InvalidOperation, ValueError):
        reserve = Decimal("0.2")
    reserve = min(Decimal("0.8"), max(Decimal("0"), reserve))
    return BudgetConfig(
        enabled=enabled,
        session_budget_usd=session_budget,
        max_primary_output_tokens=_env_int("EDEN_PRIMARY_MAX_OUTPUT_TOKENS", 1800, 256, 8192),
        story_reserve_ratio=reserve,
        primary=_provider_pricing("EDEN_PRIMARY"),
        jev=_provider_pricing("EDEN_JEV"),
    )


def prepare_runtime_budget(
    metadata: SessionRuntimeMetadata, turn_index: int
) -> SessionRuntimeMetadata:
    """Prepare a detached per-turn runtime ledger without resetting spend."""
    config = load_budget_config()
    metadata = metadata.model_copy(deep=True)
    metadata.budget.enabled = config.enabled and config.session_budget_usd > 0
    metadata.budget.limit_usd = (
        float(config.session_budget_usd) if metadata.budget.enabled else None
    )
    if metadata.budget.enabled and metadata.budget.tracking_started_turn is None:
        metadata.budget.tracking_started_turn = turn_index + 1
    return metadata


def prepare_budget_state(state: WorldState) -> WorldState:
    """Compatibility facade for callers without a separate runtime ledger."""
    metadata = prepare_runtime_budget(
        runtime_metadata_from_legacy_state(state), state.turn_index
    )
    return project_runtime_metadata_to_legacy_state(state, metadata)


def estimate_tokens(text: str) -> int:
    """Conservative, dependency-free estimate for mixed Chinese / Latin prompts."""
    cjk = 0
    other = 0
    for char in text:
        code = ord(char)
        if (
            0x3400 <= code <= 0x9FFF
            or 0xF900 <= code <= 0xFAFF
            or 0x3040 <= code <= 0x30FF
            or 0xAC00 <= code <= 0xD7AF
        ):
            cjk += 1
        elif not char.isspace():
            other += 1
    return cjk + math.ceil(other / 4)


def _pricing_for(provider: ProviderName, config: BudgetConfig) -> ProviderPricing:
    return config.primary if provider == "primary" else config.jev


def _cost_for_tokens(
    pricing: ProviderPricing,
    input_tokens: int,
    output_tokens: int,
    cached_input_tokens: int = 0,
) -> Decimal | None:
    if not pricing.complete:
        return None
    cached = max(0, min(input_tokens, cached_input_tokens))
    ordinary = max(0, input_tokens - cached)
    cached_rate = (
        pricing.cached_input_usd_per_million
        if pricing.cached_input_usd_per_million is not None
        else pricing.input_usd_per_million
    )
    assert pricing.input_usd_per_million is not None
    assert pricing.output_usd_per_million is not None
    assert cached_rate is not None
    cost = (
        Decimal(ordinary) * pricing.input_usd_per_million
        + Decimal(cached) * cached_rate
        + Decimal(max(0, output_tokens)) * pricing.output_usd_per_million
    ) / MILLION
    return cost.quantize(COST_QUANTUM, rounding=ROUND_HALF_UP)


def estimate_usage_cost(provider: ProviderName, usage: dict[str, Any] | None) -> float | None:
    """Calculate a historical estimate only when the provider returned token usage."""
    raw = usage if isinstance(usage, dict) else {}
    if "usage_reported" in raw and not bool(raw["usage_reported"]):
        return None
    def has_valid_count(keys: tuple[str, ...]) -> bool:
        for key in keys:
            if key not in raw:
                continue
            try:
                if int(raw[key]) >= 0:
                    return True
            except (TypeError, ValueError, OverflowError):
                continue
        return False

    has_input_count = has_valid_count(("prompt_tokens", "input_tokens", "input_token_count"))
    has_output_count = has_valid_count(("completion_tokens", "output_tokens", "output_token_count"))
    if not has_input_count or not has_output_count:
        return None
    metrics = cache_metrics_from_usage(raw)
    if not metrics["usage_reported"]:
        return None
    cost = _cost_for_tokens(
        _pricing_for(provider, load_budget_config()),
        int(metrics["input_tokens"]),
        int(metrics["output_tokens"]),
        int(metrics["cached_input_tokens"]),
    )
    return float(cost) if cost is not None else None


def estimate_call_cost(
    provider: ProviderName,
    prompt_text: str,
    output_tokens: int,
) -> float | None:
    estimated_input_tokens = math.ceil(estimate_tokens(prompt_text) * 1.2)
    cost = _cost_for_tokens(
        _pricing_for(provider, load_budget_config()),
        estimated_input_tokens,
        max(0, int(output_tokens)),
    )
    return float(cost) if cost is not None else None


def check_runtime_budget(
    budget: SessionBudgetMetadata,
    provider: ProviderName,
    prompt_text: str,
    output_tokens: int,
    *,
    reserve_story_budget: bool = False,
    purpose: str = "unspecified",
) -> BudgetDecision:
    config = load_budget_config()
    estimated = estimate_call_cost(provider, prompt_text, output_tokens)
    from app.services.model_attempts import authorize_budget
    if not config.enabled or not budget.enabled:
        authorize_budget(provider, float(budget.spent_usd), None, estimated, purpose=purpose)
        return BudgetDecision(True, estimated, None)

    pricing = _pricing_for(provider, config)
    if not pricing.complete:
        return BudgetDecision(
            False, estimated, None,
            "预算保护已开启，但该模型尚未配置完整输入和输出单价。",
        )
    if config.session_budget_usd <= 0:
        return BudgetDecision(False, estimated, 0.0, "单存档预算上限无效。")
    if estimated is None:
        return BudgetDecision(False, None, None, "无法估算本次模型调用费用，预算保护已阻止请求。")

    limit = Decimal(str(budget.limit_usd or config.session_budget_usd))
    reserve = (
        limit * config.story_reserve_ratio
        if reserve_story_budget and provider == "jev"
        else Decimal("0")
    )
    effective, unpriced = authorize_budget(provider, float(budget.spent_usd),
        float(limit), estimated, float(reserve), purpose=purpose)
    remaining = max(Decimal("0"), limit - Decimal(str(effective)))
    if unpriced:
        return BudgetDecision(False, estimated, float(remaining),
                              "存在无法计价的历史模型调用；预算保护已停止外部请求。")
    required = Decimal(str(estimated)) + reserve
    allowed = remaining >= required
    return BudgetDecision(
        allowed=allowed,
        estimated_cost_usd=estimated,
        remaining_usd=float(remaining),
        reason="" if allowed else "本存档剩余预算不足；已跳过低优先级模型调用。",
    )


def check_budget(
    state: WorldState,
    provider: ProviderName,
    prompt_text: str,
    output_tokens: int,
    *,
    reserve_story_budget: bool = False,
) -> BudgetDecision:
    """Compatibility facade for the legacy WorldState request contract."""
    return check_runtime_budget(
        budget_metadata_from_legacy_state(state), provider, prompt_text, output_tokens,
        reserve_story_budget=reserve_story_budget,
    )
