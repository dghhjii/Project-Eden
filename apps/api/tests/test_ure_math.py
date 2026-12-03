"""U01-A exact math contract and backward compatibility, synthetic only."""
from fractions import Fraction
from itertools import product

import pytest

from app.services.ure_math import (
    BASIS_POINTS, MAX_MANTISSA, MAX_SCALE, Probability, Quantity, integrate_rate,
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


def test_scaling_factor_order_cannot_change_acceptance_or_zero():
    assert Quantity(MAX_MANTISSA, 1, "tick").scaled(20000, 0) == (
        Quantity(MAX_MANTISSA, 1, "tick").scaled(0, 20000))
    for left, right in ((1, 20000), (9999, 10000), (0, 10000)):
        value = Quantity(7, 1, "tick")
        assert value.scaled(left, right) == value.scaled(right, left)
    with pytest.raises(ValueError):
        Quantity(0, 1, "tick").scaled(0, 20001)


def test_legacy_probability_comparator_exact_for_all_draws():
    for percent, draw in product(range(101), range(100)):
        assert Probability(percent, 100).accepts(draw) is (draw < percent)


@pytest.mark.parametrize("a,d,exponent", [
    (0, 0, 1), (0, 1, 4), (1, 0, 4), (1, 1, 1), (1, 1, 4),
    (1, 10000, 4), (10000, 1, 4), (10 ** 9, 1, 4),
    (MAX_MANTISSA, 1, 4), (1, MAX_MANTISSA, 4),
])
def test_nonlinear_probability_exact_reference(a, d, exponent):
    capability = Quantity(a, 1, "skill")
    difficulty = Quantity(d, MAX_SCALE, "skill")
    chance = Probability.capability_ratio(capability, difficulty, exponent=exponent)
    scaled_a = a * MAX_SCALE
    expected = (Fraction(scaled_a ** exponent, scaled_a ** exponent + d ** exponent)
                if a or d else Fraction(0))
    assert Fraction(chance.numerator, chance.denominator) == expected
    assert chance.accepts(0) is (expected > 0)
    assert chance.accepts(chance.denominator - 1) is (expected == 1)


@pytest.mark.parametrize("exponent", [1, 2, 3, 4])
def test_ratio_monotonic_and_unit_scale_invariant(exponent):
    d = Quantity(2, 1, "skill")
    chances = [Probability.capability_ratio(Quantity(a, 10, "skill"), d, exponent=exponent)
               for a in range(21)]
    exact = [Fraction(x.numerator, x.denominator) for x in chances]
    assert exact == sorted(exact)
    assert exact[-1] == Fraction(1, 2)
    assert Probability.capability_ratio(Quantity(10, 10, "skill"), d, exponent=exponent) == (
        Probability.capability_ratio(Quantity(1, 1, "skill"), Quantity(20, 10, "skill"),
                                     exponent=exponent))


@pytest.mark.parametrize("numerator,denominator", [(-1, 1), (2, 1), (0, 0),
                                                 (True, 1), (0, 1.0), (0, 10 ** 200)])
def test_invalid_probability(numerator, denominator):
    with pytest.raises(ValueError):
        Probability(numerator, denominator)


@pytest.mark.parametrize("draw", [-1, 100, True, 1.0])
def test_invalid_probability_draw(draw):
    with pytest.raises(ValueError):
        Probability(50, 100).accepts(draw)


@pytest.mark.parametrize("exponent", [0, 5, True, 1.0])
def test_invalid_ratio_exponent(exponent):
    with pytest.raises(ValueError):
        Probability.capability_ratio(Quantity(1, 1, "skill"), Quantity(1, 1, "skill"),
                                     exponent=exponent)


def test_ratio_does_not_mix_channels():
    with pytest.raises(ValueError):
        Probability.capability_ratio(Quantity(1, 1, "skill"), Quantity(1, 1, "kg"))
