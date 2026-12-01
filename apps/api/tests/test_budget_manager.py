from app.schemas import WorldState
from app.services.budget_manager import (
    check_budget,
    estimate_tokens,
    estimate_usage_cost,
    prepare_budget_state,
)
from app.services.usage_tracking import append_model_usage


def set_prices(monkeypatch) -> None:
    monkeypatch.setenv("EDEN_BUDGET_ENABLED", "true")
    monkeypatch.setenv("EDEN_SESSION_BUDGET_USD", "1")
    monkeypatch.setenv("EDEN_PRIMARY_INPUT_USD_PER_MILLION", "1")
    monkeypatch.setenv("EDEN_PRIMARY_CACHED_INPUT_USD_PER_MILLION", "0.1")
    monkeypatch.setenv("EDEN_PRIMARY_OUTPUT_USD_PER_MILLION", "2")
    monkeypatch.setenv("EDEN_JEV_INPUT_USD_PER_MILLION", "1")
    monkeypatch.setenv("EDEN_JEV_CACHED_INPUT_USD_PER_MILLION", "")
    monkeypatch.setenv("EDEN_JEV_OUTPUT_USD_PER_MILLION", "0")
    monkeypatch.setenv("EDEN_PRIMARY_MAX_OUTPUT_TOKENS", "1800")
    monkeypatch.setenv("EDEN_STORY_RESERVE_RATIO", "0.2")


def test_token_estimator_counts_cjk_and_latin_conservatively() -> None:
    assert estimate_tokens("你好 Eden") == 3


def test_actual_usage_cost_respects_cached_input_rate(monkeypatch) -> None:
    set_prices(monkeypatch)
    cost = estimate_usage_cost("primary", {
        "prompt_tokens": 100,
        "completion_tokens": 20,
        "prompt_tokens_details": {"cached_tokens": 50},
    })
    assert cost == 0.000095


def test_budget_state_starts_at_next_turn_and_preserves_spend(monkeypatch) -> None:
    set_prices(monkeypatch)
    state = WorldState(turn_index=7, budget_spent_usd=0.15)
    prepared = prepare_budget_state(state)
    assert prepared.budget_enabled is True
    assert prepared.budget_limit_usd == 1
    assert prepared.budget_tracking_started_turn == 8
    assert prepared.budget_spent_usd == 0.15
    assert state.budget_tracking_started_turn is None


def test_primary_call_is_blocked_when_conservative_estimate_exceeds_budget(monkeypatch) -> None:
    set_prices(monkeypatch)
    state = WorldState(
        budget_enabled=True,
        budget_limit_usd=0.000003,
        budget_tracking_started_turn=1,
    )
    decision = check_budget(state, "primary", "你好", 1)
    assert decision.allowed is False
    assert decision.estimated_cost_usd == 0.000005
    assert decision.remaining_usd == 0.000003


def test_background_jev_keeps_reserved_budget_for_player_story(monkeypatch) -> None:
    set_prices(monkeypatch)
    state = WorldState(
        budget_enabled=True,
        budget_limit_usd=0.00001,
        budget_spent_usd=0.0000075,
        budget_tracking_started_turn=1,
    )
    decision = check_budget(
        state, "jev", "x", 0, reserve_story_budget=True
    )
    assert decision.allowed is False
    assert decision.estimated_cost_usd == 0.000002


def test_usage_ledger_adds_estimated_cost_and_budget_spend(monkeypatch) -> None:
    set_prices(monkeypatch)
    state = WorldState(
        budget_enabled=True,
        budget_limit_usd=1,
        budget_tracking_started_turn=2,
    )
    append_model_usage(
        state,
        turn_index=2,
        provider="primary",
        task_type="story_turn",
        model="test/deepseek",
        usage={
            "prompt_tokens": 100,
            "completion_tokens": 20,
            "prompt_tokens_details": {"cached_tokens": 50},
        },
    )
    assert state.model_usage[0].estimated_cost_usd == 0.000095
    assert state.model_usage[0].cost_source == "reported_usage"
    assert state.total_estimated_cost_usd == 0.000095
    assert state.budget_spent_usd == 0.000095
    assert state.model_usage_total_calls == 1


def test_missing_usage_uses_preflight_estimate_instead_of_false_zero(monkeypatch) -> None:
    set_prices(monkeypatch)
    state = WorldState(
        budget_enabled=True,
        budget_limit_usd=1,
        budget_tracking_started_turn=1,
    )
    append_model_usage(
        state,
        turn_index=1,
        provider="primary",
        task_type="story_turn",
        model="test/deepseek",
        usage={"usage_reported": False, "input_tokens": 0, "output_tokens": 0},
        estimated_cost_usd=0.0004,
    )
    assert state.model_usage[0].estimated_cost_usd == 0.0004
    assert state.model_usage[0].cost_source == "preflight_estimate"
    assert state.budget_spent_usd == 0.0004



def test_total_only_usage_does_not_masquerade_as_zero_cost(monkeypatch) -> None:
    set_prices(monkeypatch)
    assert estimate_usage_cost("primary", {"total_tokens": 120}) is None



def test_malformed_split_usage_does_not_become_zero_cost(monkeypatch) -> None:
    set_prices(monkeypatch)
    assert estimate_usage_cost("primary", {
        "prompt_tokens": "not-a-number",
        "completion_tokens": None,
    }) is None



def test_typed_budget_and_usage_do_not_require_world_state(monkeypatch):
    from app.domain.runtime import SessionBudgetMetadata, SessionRuntimeMetadata
    from app.services.budget_manager import check_runtime_budget, prepare_runtime_budget
    from app.services.usage_tracking import append_runtime_usage

    set_prices(monkeypatch)
    initial = SessionRuntimeMetadata(
        total_calls=550, total_estimated_cost_usd=0.8, unpriced_calls=7,
        budget=SessionBudgetMetadata(spent_usd=0.75, unpriced_calls=3),
    )
    prepared = prepare_runtime_budget(initial, 8)
    assert prepared.budget.tracking_started_turn == 9
    assert prepared.budget.spent_usd == 0.75
    assert initial.budget.tracking_started_turn is None
    assert check_runtime_budget(prepared.budget, "primary", "你好", 1).allowed
    append_runtime_usage(prepared, turn_index=9, provider="jev",
                         task_type="action_routing", model="test", usage=None,
                         estimated_cost_usd=0.25)
    assert prepared.total_calls == 551
    assert prepared.total_estimated_cost_usd == 1.05
    assert prepared.budget.spent_usd == 1
    assert not check_runtime_budget(prepared.budget, "primary", "你好", 1).allowed
    assert initial.total_calls == 550
    assert initial.budget.spent_usd == 0.75
    append_runtime_usage(prepared, turn_index=9, provider="primary",
                         task_type="story_turn", model="test", usage=None)
    assert prepared.unpriced_calls == 8
    assert prepared.budget.unpriced_calls == 4
