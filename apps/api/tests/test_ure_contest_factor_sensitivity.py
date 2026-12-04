"""U05 §7: isolate actual U02 capability factors in directed settlement.

Use the existing synthetic typed adapter fixture and production solver, not
a parallel numerical implementation or a public permission/consumer test.
"""
from fractions import Fraction

import pytest

from dataclasses import replace

from test_ure_contest_adapter import compute, setup
from app.services.ure_contest_adapter import (
    ContestFactorBindings, ReviewedContestFactor,
)

FACTORS = ("organization", "command", "morale", "supply")


@pytest.mark.parametrize(
    "factor,value,actor_ticks,target_ticks",
    [
        ("aptitude", 90, 120, 110),
        ("gear_slot", "none", 90, 110),
        ("readiness", 4000, 55, 110),
        ("readiness", 0, 0, 110),
        ("environment", 7500, 66, 66),
    ],
    ids=["base", "equipment", "readiness", "zero-readiness", "environment"],
)
def test_single_factor_changes_real_bilateral_contest(factor, value, actor_ticks, target_ticks):
    # Baseline: (80 base + 20 tool + 10 lens) * .8 readiness
    # * 1.0 focus * 1.25 environment = 110 ticks on both sides.
    # The reviewed half-tick/minute conversion acts exactly once.
    baseline = compute(setup())
    assert baseline.result.minutes == 2
    assert baseline.result.outcome == "ongoing"
    assert all(r.effective.mantissa * 10 == 110 * r.effective.scale
               for r in baseline.rates)
    assert all(Fraction(r.rate.mantissa, r.rate.scale) == 55
               for r in baseline.rates)
    for side in (baseline.result.actor_after, baseline.result.target_after):
        assert side.channels[0].progress == 110
        assert side.channels[0].carry == 0
        assert side.credits == 8

    args = setup()
    world, state, _, _, _ = args
    if factor == "environment":
        # Vary the one explicitly authored factor for the shared location,
        # not actor placement or any other input. Both sides see it.
        layered = world.world_bible.mechanics["actions"]["practice"]["objective_check"]["layered_attributes"]
        layered["environment_factors_bp"]["harbor"] = value
    else:
        state.entity_attributes["character:lyra"][factor] = value
    original_world = world.model_dump(mode="json")
    original_state = state.model_dump(mode="json")

    candidate = compute(args)
    result = candidate.result
    assert result.minutes == 2 and result.outcome == "ongoing"
    assert len(result.steps) == 2
    rates = {r.entity_key: r for r in candidate.rates}
    assert len(candidate.rates) == len(rates) == 2
    for owner, ticks, side in (
        ("character:lyra", actor_ticks, result.actor_after),
        ("character:rival", target_ticks, result.target_after),
    ):
        evidence = rates[owner]
        assert evidence.effective.unit == evidence.rate.unit == "skill-point"
        assert Fraction(evidence.effective.mantissa, evidence.effective.scale) == Fraction(ticks, 10)
        assert Fraction(evidence.rate.mantissa, evidence.rate.scale) == Fraction(ticks, 2)
        # Two minutes at ticks/2, including the exact fractional readiness
        # case: carry must integrate rather than round away half ticks.
        assert side.channels[0].progress == ticks
        assert side.channels[0].carry == 0
        assert side.credits == (8 if ticks else 10)
    if factor != "environment":
        assert result.target_after == baseline.result.target_after
    for step in result.steps:
        assert step.actor_credit_debit == (1 if actor_ticks else 0)
        assert step.target_credit_debit == 1
    assert world.model_dump(mode="json") == original_world
    assert state.model_dump(mode="json") == original_state


# EDEN-ADR-URE2-004: organization, command, morale and supply are four
# independent reviewed inputs. Composition happens only in arithmetic; the
# data layer never collapses them. Each case changes exactly one factor and
# asserts a real settlement change, proving independence rather than a
# middle-layer coefficient.

def _with_factors(args, **coefficients):
    """Bind selected factors to real reviewed basis-point attributes."""
    world, state, binding, action, proposal = args
    for name, (attribute, bp) in coefficients.items():
        world.world_bible.mechanics["attributes"][attribute] = {
            "label": name, "kind": "integer", "unit": "basis-point",
            "default": bp, "minimum": 0, "maximum": 20000}
        for key, values in state.entity_attributes.items():
            values[attribute] = bp
    factors = ContestFactorBindings(
        **{name: ReviewedContestFactor(attribute, "character:lyra", bp)
           for name, (attribute, bp) in coefficients.items()})
    actor = replace(binding.actor, factors=factors)
    return (world, state, replace(binding, actor=actor), action, proposal)


@pytest.mark.parametrize("factor,bp,expected_ticks", [
    ("organization", 5000, 55),
    ("organization", 15000, 165),
    ("command", 5000, 55),
    ("command", 15000, 165),
    ("morale", 5000, 55),
    ("morale", 15000, 165),
    ("supply", 5000, 55),
    ("supply", 15000, 165),
], ids=[
    "org-low", "org-high", "cmd-low", "cmd-high",
    "morale-low", "morale-high", "supply-low", "supply-high",
])
def test_ure05_fs_each_independent_factor_changes_real_settlement(factor, bp, expected_ticks):
    args = setup()
    baseline = compute(args)
    assert baseline.result.actor_after.channels[0].progress == 110
    attribute = factor + "_{}".format(bp)
    candidate = compute(_with_factors(args, **{factor: (attribute, bp)}))
    result = candidate.result
    # The independent factor multiplies the reviewed effective rate exactly
    # once; the target side is untouched because it binds no factors.
    assert result.actor_after.channels[0].progress == expected_ticks
    assert result.target_after == baseline.result.target_after


def test_ure05_fs_neutral_factors_reproduce_previous_result():
    args = setup()
    baseline = compute(args)
    neutral = compute(_with_factors(
        args, **{name: (name + "_neutral", 10000) for name in FACTORS}))
    assert neutral.result.actor_after == baseline.result.actor_after
    assert neutral.result.target_after == baseline.result.target_after
    assert neutral.result.minutes == baseline.result.minutes
    assert neutral.result.outcome == baseline.result.outcome


def test_ure05_fs_four_factors_compose_exactly():
    args = setup()
    baseline = compute(args)
    candidate = compute(_with_factors(args, **{
        "organization": ("organization_x", 12000),
        "command": ("command_x", 13000),
        "morale": ("morale_x", 8000),
        "supply": ("supply_x", 6000),
    }))
    # F = 1.2 * 1.3 * 0.8 * 0.6 = 0.7488; 110 ticks * 0.7488 = 82.368 -> 82
    expected = (110 * 12000 * 13000 * 8000 * 6000) // (10000 ** 4)
    assert expected == 82
    assert candidate.result.actor_after.channels[0].progress == expected


def test_ure05_fs_unbound_factor_source_is_rejected():
    args = setup()
    world, state, binding, action, proposal = args
    factors = ContestFactorBindings(
        command=ReviewedContestFactor("missing_attribute", "character:lyra", 10000))
    broken = (world, state, replace(binding, actor=replace(binding.actor, factors=factors)),
              action, proposal)
    with pytest.raises(Exception):
        compute(broken)


# ADR-URE2-006 precision contract (P01-P07). The four reviewed factors and the
# per-minute factor multiply as exact integers with scale 10000**n; trailing
# decimal zeroes are cancelled first, and only a genuine over-precision case
# takes one ROUND_HALF_UP step onto the contest rate grid.

def test_ure05_p03_exact_decimal_rescale_is_lossless():
    from app.services.ure_contest_adapter import _exact_decimal_rescale

    # 234/625 is already lowest-terms and equals 3744/10000; either
    # representation is exact, so no lossy rounding may occur.
    from fractions import Fraction
    numerator, scale, rounded = _exact_decimal_rescale(234 * 10 ** 4, 625 * 10 ** 4, 10 ** 8)
    assert Fraction(numerator, scale) == Fraction(234, 625)
    assert rounded is False


def test_ure05_p04_production_rate_grid_single_rounding():
    """ADR-URE2-007 P04: go straight to the production rate grid (10**8).

    The U05 rate channel is stricter than public Quantity, so the conversion
    must land directly on 10**8 instead of rounding to 10**16 and then again to
    10**8. 1.0001**5 == 1.00050010001000050001 becomes 1.00050010.
    """
    from app.services.ure_contest_adapter import _exact_decimal_rescale
    from app.services.ure_contest_channels import MAX_RATE_SCALE

    assert MAX_RATE_SCALE == 10 ** 8
    exact = 10001 ** 5
    numerator, scale, rounded = _exact_decimal_rescale(exact, 10000 ** 5, MAX_RATE_SCALE)
    assert (numerator, scale) == (100050010, 10 ** 8)
    assert rounded is True
    # Single-step bound: |error| <= 0.5 / 10**8.
    from fractions import Fraction
    error = abs(Fraction(numerator, scale) - Fraction(exact, 10000 ** 5))
    assert error <= Fraction(1, 2 * 10 ** 8)


def test_ure05_p05_exact_rounding_midpoint_goes_up():
    from app.services.ure_contest_adapter import _exact_decimal_rescale

    # A tail of exactly half a target-grid unit must round up, not truncate.
    # Value = 5/1e8 + 0.5 * 1/1e8 expressed at a finer grid (1e9).
    target = 10 ** 8
    numerator = 55            # 55 / 1e9 == 5.5 / 1e8
    scale = 10 ** 9
    out_num, out_scale, rounded = _exact_decimal_rescale(numerator, scale, target)
    assert rounded is True
    assert out_scale == target
    assert out_num == 6       # 5.5 rounds up to 6 at the 1e8 grid


def test_ure05_p06_repeat_settlement_is_identical():
    args = setup()
    bound = _with_factors(args, **{
        "organization": ("organization_r", 12000),
        "command": ("command_r", 13000),
        "morale": ("morale_r", 8000),
        "supply": ("supply_r", 6000),
    })
    first = compute(bound).result
    second = compute(_with_factors(args, **{
        "organization": ("organization_r", 12000),
        "command": ("command_r", 13000),
        "morale": ("morale_r", 8000),
        "supply": ("supply_r", 6000),
    })).result
    assert first.actor_after == second.actor_after
    assert first.steps == second.steps


def test_ure05_fs07_real_group_settlement_applies_shared_factor_once():
    """ADR-URE2-007 FS07: prove the settled rate, not the parse count.

    The target is a reviewed faction side. Its single factor is bound once at
    the side level, so the settled rate must be 55 * 1.5 == 82.5 exactly. If the
    factor were applied per span or re-applied at the group layer it would be
    123.75. The comparison is on the actual solver output, not on parsing.
    """
    from fractions import Fraction

    from app.services.ure_contest_adapter import _side_factor_bp
    from app.services.world_profile import resolve_world_profile

    args = setup(group=True)
    world, state, binding, action, proposal = args
    baseline = compute(args)
    base_rates = {r.entity_key: Fraction(r.rate.mantissa, r.rate.scale)
                  for r in baseline.rates}
    assert base_rates["character:rival"] == Fraction(55)

    world.world_bible.mechanics["attributes"]["command_factor"] = {
        "label": "command", "kind": "integer", "unit": "basis-point",
        "default": 15000, "minimum": 0, "maximum": 20000}
    state.entity_attributes["character:rival"]["command_factor"] = 15000
    target = replace(binding.target, factors=ContestFactorBindings(
        command=ReviewedContestFactor("command_factor", "character:rival")))
    grouped = (world, state, replace(binding, target=target), action, proposal)

    package = resolve_world_profile(world.world_bible).rule_package
    operands = _side_factor_bp(package, state, target, {})
    assert operands == (15000,)

    settled = compute(grouped)
    rates = {r.entity_key: Fraction(r.rate.mantissa, r.rate.scale)
             for r in settled.rates}
    assert rates["character:rival"] == Fraction(165, 2)     # 55 * 1.5, once
    assert rates["character:rival"] != Fraction(12375, 100)  # not applied twice
    assert rates["character:lyra"] == base_rates["character:lyra"]
