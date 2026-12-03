"""U01-A exact math contract and backward compatibility, synthetic only."""
from fractions import Fraction
from itertools import product

import pytest

from app.services.ure_math import (
    BASIS_POINTS, MAX_MANTISSA, MAX_SCALE, Quantity, integrate_rate,
)
from app.services.objective_resolution import ObjectiveCheckSpec, compute_check
from app.services.objective_work import ObjectiveWorkSpec, compute_work
from app.services.objective_contest import ContestSideSpec
from test_objective_resolution import check_config
from test_objective_work import work_config
from test_objective_contest import side


def test_scaling_and_exact_comparison_against_rational_reference():
    for base, left, right in product(
        (0, 1, 7, 10 ** 9), (0, 1, 9999, 10000, 20000),
        (0, 1, 5001, 10000, 20000),
    ):
        result = Quantity(base, 1, "tick").scaled(left, right)
        exact = Fraction(base * left * right, BASIS_POINTS ** 2)
        assert Fraction(result.mantissa, result.scale) == exact
        assert result.floor() == exact.numerator // exact.denominator
        for threshold in (0, 1, 10 ** 9):
            assert result.at_least(Quantity(threshold, 1, "tick")) is (exact >= threshold)


@pytest.mark.parametrize("value", [-1, True, 1.0, float("nan"), float("inf"), MAX_MANTISSA + 1])
def test_reject_invalid_mantissa(value):
    with pytest.raises(ValueError):
        Quantity(value, 1, "tick")


@pytest.mark.parametrize("scale", [0, 2, True, 1.0, MAX_SCALE * 10])
def test_reject_invalid_scale(scale):
    with pytest.raises(ValueError):
        Quantity(1, scale, "tick")


@pytest.mark.parametrize("unit", ["", "two units", "字", "x" * 25, None])
def test_reject_invalid_unit(unit):
    with pytest.raises(ValueError):
        Quantity(1, 1, unit)


@pytest.mark.parametrize("factor", [-1, True, 1.0, 20001, float("nan")])
def test_reject_invalid_factor_even_if_base_is_zero(factor):
    with pytest.raises(ValueError):
        Quantity(0, 1, "tick").scaled(factor)


def test_no_implicit_cross_unit_and_precision_or_overflow():
    with pytest.raises(ValueError):
        Quantity(100, 10, "kg").at_least(Quantity(10, 1, "litre"))
    with pytest.raises(ValueError):
        Quantity(1, MAX_SCALE, "tick").scaled(1)
    with pytest.raises(ValueError):
        Quantity(MAX_MANTISSA, 1, "tick").scaled(10000)
    with pytest.raises(ValueError):
        Quantity(1, 1, "tick").scaled()
    with pytest.raises(ValueError):
        Quantity(1, 1, "tick").scaled(1, 1, 1, 1, 1)
    assert Quantity(100, 10, "kg").at_least(Quantity(10, 1, "kg"))
    assert not Quantity(99, 10, "kg").at_least(Quantity(10, 1, "kg"))


@pytest.mark.parametrize("mantissa,scale", [(0, 1), (1, 10), (7, 100), (31, 10), (10 ** 9, 1)])
def test_partitioned_interval_is_exact(mantissa, scale):
    rate = Quantity(mantissa, scale, "tick")
    whole = integrate_rate(rate, 720)
    output = remainder = 0
    for duration in (0, 1, 17, 99, 1, 602):
        step = integrate_rate(rate, duration, remainder=remainder)
        output += step.whole
        remainder = step.remainder
        assert step.unit == "tick" and step.scale == scale
    assert (output, remainder) == (whole.whole, whole.remainder)
    assert output * scale + remainder == mantissa * 720


@pytest.mark.parametrize("minutes,remainder", [(-1, 0), (721, 0), (True, 0), (1.0, 0),
                                               (1, -1), (1, 10), (1, True)])
def test_reject_invalid_interval(minutes, remainder):
    with pytest.raises(ValueError):
        integrate_rate(Quantity(3, 10, "tick"), minutes, remainder=remainder)


def test_integration_overflow_fails_closed():
    with pytest.raises(ValueError):
        integrate_rate(Quantity(MAX_MANTISSA, 1, "tick"), 2)


def test_actual_legacy_check_solver_preserves_exact_trace_and_zero_semantics():
    for capability, difficulty, efficiency, compatibility in product(
        (0, 1, 81, 10 ** 9), (0, 1, 73, 10 ** 9),
        (0, 9876, 20000), (0, 12345, 20000),
    ):
        spec = ObjectiveCheckSpec.model_validate(check_config(
            difficulty=difficulty, efficiency_bp=efficiency, compatibility_bp=compatibility))
        result = compute_check(spec, capability, unit=spec.unit, value_source="snapshot")
        numerator = capability * efficiency * compatibility
        assert result.effective_numerator == numerator
        assert result.success is (numerator >= difficulty * 100_000_000)
        assert "URE Check-v1/" in result.public_summary()
        assert spec.source_note not in result.public_summary()


def test_actual_legacy_work_solver_preserves_integer_rate_capacity_and_inputs():
    spec = ObjectiveWorkSpec.model_validate(work_config(base_rate=80, efficiency_bp=7500,
                                                        compatibility_bp=12500))
    for energy, progress, minutes in product((0, 1, 100), (0, 73, 100), (1, 17, 720)):
        before = {"progress": progress, "energy": energy}
        result = compute_work(spec, before, output_max=100, requested_minutes=minutes)
        expected_minutes = min(minutes, energy, (100 - progress + 74) // 75)
        assert result.minutes == expected_minutes
        assert dict(result.after) == {"progress": min(100, progress + 75 * expected_minutes),
                                      "energy": energy - expected_minutes}
        assert before == {"progress": progress, "energy": energy}


def test_actual_legacy_contest_scaling_preserves_single_cap_and_rounding():
    for count, cap, readiness, compatibility in product(
        (1, 10000), (0, 1, 10000), (0, 1, 7777, 10000), (0, 1, 10000),
    ):
        spec = ContestSideSpec.model_validate(side(
            cohort_count=count, participation_cap=cap, points_per_round=1000,
            compatibility_bp=compatibility))
        expected = min(count * readiness, cap * 10000) * 1000 * compatibility // 100_000_000
        assert spec.points_at_readiness(readiness) == expected
