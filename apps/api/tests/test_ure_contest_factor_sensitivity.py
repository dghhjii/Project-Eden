"""U05 §7: isolate actual U02 capability factors in directed settlement.

Use the existing synthetic typed adapter fixture and production solver, not
a parallel numerical implementation or a public permission/consumer test.
"""
from fractions import Fraction

import pytest

from test_ure_contest_adapter import compute, setup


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
