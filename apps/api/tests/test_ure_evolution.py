"""Exact U09-A arithmetic tests; no public runtime/clock/authority claims."""
from dataclasses import asdict, replace
from fractions import Fraction
from itertools import product

import pytest

from app.services.ure_evolution import (
    EvolutionRequest, MAX_TICKS, resolve_evolution, verify_evolution,
)
from app.services.ure_math import MAX_INTERVAL_MINUTES, MAX_SCALE, Quantity


def request(*, current=2, lower=0, upper=10, rate=125, rate_scale=100,
            scale=1, direction="increase", minutes=2, carry=0, carry_scale=None):
    denominator = rate_scale // min(rate_scale, scale)
    return EvolutionRequest("workshop:condition", Quantity(current, scale, "condition"),
                            Quantity(lower, scale, "condition"), Quantity(upper, scale, "condition"),
                            Quantity(rate, rate_scale, "condition"), direction, minutes, carry,
                            denominator if carry_scale is None else carry_scale, 1)


def physical_delta(req, result):
    return abs(result.value.mantissa - req.current.mantissa)


def check_balance(req, result):
    exact = Fraction(req.rate_per_minute.mantissa * req.current.scale,
                     req.rate_per_minute.scale) * result.minutes
    exact += Fraction(req.carry, req.carry_scale)
    assert exact == (physical_delta(req, result)
                     + Fraction(result.carry + result.discarded_numerator, result.carry_scale))
    assert req.lower.mantissa <= result.value.mantissa <= req.upper.mantissa
    assert 0 <= result.minutes <= req.requested_minutes
    assert 0 <= result.carry < result.carry_scale


@pytest.mark.parametrize("direction,current,expected", [
    ("increase", 2, 4), ("decrease", 8, 6),
])
def test_exact_fraction_and_carry(direction, current, expected):
    req = request(direction=direction, current=current)
    result = resolve_evolution(req)
    assert result.value.mantissa == expected and result.minutes == 2
    assert (result.carry, result.carry_scale, result.discarded_numerator) == (50, 100, 0)
    assert result.stop_reason == "interval"
    check_balance(req, result)


@pytest.mark.parametrize("direction,current,expected", [
    ("increase", 8, 10), ("decrease", 2, 0),
])
def test_earliest_whole_minute_bound_clips_and_explains_excess(direction, current, expected):
    req = request(direction=direction, current=current, minutes=10, carry=75)
    result = resolve_evolution(req)
    assert result.value.mantissa == expected and result.minutes == 1
    assert result.stop_reason == "bound"
    assert (result.carry, result.discarded_numerator) == (0, 0)
    check_balance(req, result)
    overshoot = replace(req, carry=90)
    clipped = resolve_evolution(overshoot)
    assert clipped.minutes == 1 and clipped.discarded_numerator == 15
    assert clipped.carry == 0 and clipped.value.mantissa == expected
    check_balance(overshoot, clipped)
    # Reapplying at the same directional limit is a zero interval, not latent work.
    at_bound = replace(req, current=clipped.value, carry=clipped.carry)
    stopped = resolve_evolution(at_bound)
    assert stopped.minutes == 0 and stopped.stop_reason == "bound"
    assert stopped.value == clipped.value and stopped.discarded_numerator == 0


def test_explicit_zero_interval_zero_rate_and_subtick():
    for req, reason in ((request(minutes=0, carry=30), "no_interval"),
                        (request(rate=0, carry=30), "zero_rate")):
        result = resolve_evolution(req)
        assert result.minutes == 0 and result.value == req.current
        assert result.carry == 30 and result.stop_reason == reason
        check_balance(req, result)
    req = request(rate=1, minutes=1)
    result = resolve_evolution(req)
    assert result.value == req.current and result.minutes == 1
    assert result.carry == 1 and result.stop_reason == "interval"
    check_balance(req, result)


@pytest.mark.parametrize("scale,rate,rate_scale,expected,carry,denominator", [
    (100, 15, 10, 150, 0, 1),
    (10, 15, 100, 1, 5, 10),
    (10, 15, 10, 15, 0, 1),
    (100, 1, 10000, 0, 1, 100),
])
def test_reviewed_quantum_conversion(scale, rate, rate_scale, expected, carry, denominator):
    req = request(current=0, upper=1000, scale=scale, rate=rate,
                  rate_scale=rate_scale, minutes=1)
    result = resolve_evolution(req)
    assert result.value == Quantity(expected, scale, "condition")
    assert (result.carry, result.carry_scale) == (carry, denominator)
    check_balance(req, result)


def reference(req):
    """Independent minute-by-minute Fraction oracle, never used by production."""
    value = req.current.mantissa
    fraction = Fraction(req.carry, req.carry_scale)
    step = Fraction(req.rate_per_minute.mantissa * req.current.scale, req.rate_per_minute.scale)
    bound = req.upper.mantissa if req.direction == "increase" else req.lower.mantissa
    sign = 1 if req.direction == "increase" else -1
    if value == bound:
        return value, 0, Fraction(0), Fraction(0), "bound"
    if not req.requested_minutes or not step:
        return value, 0, fraction, Fraction(0), "no_interval" if not req.requested_minutes else "zero_rate"
    for minute in range(1, req.requested_minutes + 1):
        total = fraction + step
        room = abs(bound - value)
        whole = total.numerator // total.denominator
        if whole >= room:
            return bound, minute, Fraction(0), total - room, "bound"
        value += sign * whole
        fraction = total - whole
    return value, req.requested_minutes, fraction, Fraction(0), "interval"


def test_small_exact_oracle_and_conservation():
    for direction, current, rate, carry, minutes in product(
            ("increase", "decrease"), range(5), range(5), range(10), range(5)):
        bound = 4 if direction == "increase" else 0
        if current == bound and carry:
            continue
        req = request(direction=direction, current=current, upper=4, rate=rate,
                      rate_scale=10, carry=carry, minutes=minutes)
        result = resolve_evolution(req)
        assert (result.value.mantissa, result.minutes, Fraction(result.carry, result.carry_scale),
                Fraction(result.discarded_numerator, result.carry_scale), result.stop_reason) == reference(req)
        check_balance(req, result)


@pytest.mark.parametrize("direction,current", [("increase", 2), ("decrease", 98)])
def test_partition_equivalence_without_boundary(direction, current):
    req = request(direction=direction, current=current, upper=100, minutes=13,
                  rate=17, rate_scale=10, carry=3)
    total = resolve_evolution(req)
    for split in range(14):
        first = resolve_evolution(replace(req, requested_minutes=split))
        second = resolve_evolution(replace(req, current=first.value, carry=first.carry,
                                           requested_minutes=13 - split))
        assert second.value == total.value and second.carry == total.carry
        assert first.minutes + second.minutes == total.minutes
        assert first.discarded_numerator + second.discarded_numerator == 0
    assert total.stop_reason == "interval"


def test_partition_stops_at_same_material_bound():
    req = request(current=0, upper=3, rate=7, rate_scale=10, minutes=10, carry=4)
    total = resolve_evolution(req)
    assert total.minutes == 4 and total.discarded_numerator == 2
    for split in range(11):
        first = resolve_evolution(replace(req, requested_minutes=split))
        second = resolve_evolution(replace(req, current=first.value, carry=first.carry,
                                           requested_minutes=10 - split))
        assert second.value == total.value and second.carry == total.carry == 0
        assert first.minutes + second.minutes == total.minutes
        assert first.discarded_numerator + second.discarded_numerator == total.discarded_numerator


def test_maximum_interval_and_exact_bound_without_per_tick_loop():
    req = request(current=0, upper=MAX_TICKS, rate=MAX_TICKS * MAX_SCALE,
                  rate_scale=MAX_SCALE, minutes=MAX_INTERVAL_MINUTES)
    result = resolve_evolution(req)
    assert result.value.mantissa == MAX_TICKS and result.minutes == 1
    assert result.carry == result.discarded_numerator == 0
    check_balance(req, result)
    slow = request(current=0, upper=MAX_TICKS, rate=1,
                   rate_scale=MAX_SCALE, minutes=MAX_INTERVAL_MINUTES)
    result = resolve_evolution(slow)
    assert result.value == slow.current and result.minutes == MAX_INTERVAL_MINUTES
    assert result.carry == MAX_INTERVAL_MINUTES
    check_balance(slow, result)


@pytest.mark.parametrize("bad", [
    {"activity_key": ""}, {"direction": "signed"}, {"formula_version": True},
    {"formula_version": 2}, {"requested_minutes": True}, {"requested_minutes": -1},
    {"requested_minutes": MAX_INTERVAL_MINUTES + 1}, {"carry": -1}, {"carry": 100},
    {"carry": True}, {"carry_scale": 10}, {"carry_scale": 100.0},
    {"current": Quantity(11, 1, "condition")}, {"lower": Quantity(3, 1, "condition")},
    {"upper": Quantity(MAX_TICKS + 1, 1, "condition")}, {"upper": Quantity(10, 10, "condition")},
    {"rate_per_minute": Quantity(1, 1, "energy")},
    {"rate_per_minute": Quantity(MAX_TICKS + 1, 1, "condition")},
    {"rate_per_minute": {"mantissa": 1, "scale": 1, "unit": "condition"}},
])
def test_invalid_inputs_fail_closed(bad):
    with pytest.raises(ValueError):
        replace(request(), **bad)


def test_bound_carry_and_all_operands_validated_even_at_zero_interval():
    with pytest.raises(ValueError):
        request(current=10, carry=1)
    with pytest.raises(ValueError):
        replace(request(minutes=0), rate_per_minute=Quantity(1, 1, "energy"))
    with pytest.raises(ValueError):
        replace(request(current=10), lower=Quantity(0, 10, "condition"))


def test_exact_replay_rejects_forgery_and_stale_input_without_mutation():
    req = request()
    before = asdict(req)
    result = resolve_evolution(req)
    assert verify_evolution(req, result) == result
    assert asdict(req) == before
    for forged in (
        replace(result, formula_version=True),
        replace(result, input_digest="0" * 64),
        replace(result, minutes=1),
        replace(result, value=Quantity(5, 1, "condition")),
        replace(result, carry=0),
        replace(result, discarded_numerator=1),
        replace(result, stop_reason="bound"),
    ):
        with pytest.raises(ValueError):
            verify_evolution(req, forged)
    with pytest.raises(ValueError):
        verify_evolution(replace(req, current=Quantity(3, 1, "condition")), result)
    with pytest.raises(ValueError):
        verify_evolution(replace(req, activity_key="other:condition"), result)
    assert asdict(req) == before
