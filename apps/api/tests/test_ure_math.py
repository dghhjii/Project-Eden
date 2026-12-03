"""U01-A exact math contract and backward compatibility, synthetic only."""
from dataclasses import replace
from fractions import Fraction
from itertools import product

import pytest

from app.services.ure_math import (
    BASIS_POINTS, MAX_MANTISSA, MAX_SCALE, MAX_PROBABILITY_DENOMINATOR,
    MAX_REPLAY_BLOCKS, REPLAY_BLOCK_BYTES, REPLAY_ALGORITHM, Probability, Quantity,
    ReplayIdentity, integrate_rate, sample_replay,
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


def replay_identity():
    return ReplayIdentity("world-1", "saved", "save-1", "turn-7-rule-study",
                          "character:hero", "check", 2, "a" * 64, "b" * 64)


def test_replay_known_answer_and_equivalent_probability():
    # Independently pinned SHA-256 identity / SHAKE256 768-bit vector.
    identity = replay_identity()
    receipt = sample_replay(Probability(5, 13), identity)
    assert receipt.algorithm == REPLAY_ALGORITHM
    assert receipt.identity_digest == "fa357d3cec39be9d700a192f5baf8742aa9b8604388685be574b61f057368c2e"
    assert (receipt.numerator, receipt.denominator, receipt.draw,
            receipt.block_index, receipt.accepted) == (5, 13, 5, 0, False)
    assert receipt == sample_replay(Probability(10, 26), identity)
    assert receipt == sample_replay(Probability(5, 13), identity)


def test_replay_identity_binds_every_domain_and_has_no_separator_collision():
    identity = replay_identity()
    probability = Probability(7, 13)
    variants = [
        replace(identity, world_id="world-2"),
        replace(identity, scope_id="save-2"),
        replace(identity, scope_kind="ephemeral", scope_id="ephemeral"),
        replace(identity, attempt_id="turn-8-rule-study"),
        replace(identity, actor_key="character:other"),
        replace(identity, node_id="next"),
        replace(identity, formula_version=3),
        replace(identity, snapshot_digest="c" * 64),
        replace(identity, configuration_digest="d" * 64),
        replace(identity, world_id="a:b", scope_id="c"),
        replace(identity, world_id="a", scope_id="b:c"),
    ]
    receipts = [sample_replay(probability, item) for item in [identity, *variants]]
    assert len({item.identity_digest for item in receipts}) == len(receipts)
    for item, receipt in reversed(list(zip([identity, *variants], receipts))):
        assert sample_replay(probability, item) == receipt
        assert 0 <= receipt.draw < receipt.denominator


@pytest.mark.parametrize("field,value", [
    ("world_id", ""), ("scope_kind", "other"), ("scope_id", " " * 4),
    ("attempt_id", "a" * 257), ("actor_key", True), ("node_id", "x\n"),
    ("formula_version", 1), ("formula_version", True),
    ("snapshot_digest", "A" * 64), ("configuration_digest", "b" * 63),
])
def test_replay_rejects_invalid_identity(field, value):
    with pytest.raises(ValueError):
        replace(replay_identity(), **{field: value})


def test_ephemeral_identity_cannot_claim_saved_scope():
    with pytest.raises(ValueError):
        replace(replay_identity(), scope_kind="ephemeral")


def test_replay_endpoints_do_not_sample(monkeypatch):
    import app.services.ure_math as math_core

    def unexpected(*args):
        pytest.fail("deterministic endpoint must not sample a hash block")

    monkeypatch.setattr(math_core, "shake_256", unexpected)
    for chance, expected in ((Probability(0, 17), False), (Probability(17, 17), True)):
        sample = sample_replay(chance, replay_identity())
        assert sample.draw is None and sample.block_index is None
        assert sample.accepted is expected and sample.denominator == 1


def test_replay_exact_extreme_probability_domain():
    identity = replay_identity()
    for chance in (
        Probability(1, MAX_PROBABILITY_DENOMINATOR),
        Probability(MAX_PROBABILITY_DENOMINATOR - 1, MAX_PROBABILITY_DENOMINATOR),
        Probability.capability_ratio(Quantity(MAX_MANTISSA, 1, "skill"),
                                     Quantity(1, MAX_SCALE, "skill"), exponent=4),
    ):
        result = sample_replay(chance, identity)
        assert Fraction(result.numerator, result.denominator) == Fraction(
            chance.numerator, chance.denominator)
        assert 0 <= result.draw < result.denominator
        assert result.accepted is (result.draw < result.numerator)
        assert result == sample_replay(chance, identity)


def test_replay_rejects_incomplete_modulo_interval_and_bounds_attempts(monkeypatch):
    import app.services.ure_math as math_core

    class Block:
        def __init__(self, value):
            self.value = value

        def digest(self, size):
            assert size == REPLAY_BLOCK_BYTES
            return self.value.to_bytes(size, "big")

    top = (1 << (REPLAY_BLOCK_BYTES * 8)) - 1
    calls = []
    def reject_then_accept(material):
        calls.append(material[-1])
        return Block(top if len(calls) == 1 else 7)

    monkeypatch.setattr(math_core, "shake_256", reject_then_accept)
    result = sample_replay(Probability(1, 7), replay_identity())
    assert calls == [0, 1] and result.block_index == 1 and result.draw == 0
    assert result.accepted
    calls.clear()

    def reject_all(material):
        calls.append(material[-1])
        return Block(top)

    monkeypatch.setattr(math_core, "shake_256", reject_all)
    with pytest.raises(ValueError, match="sampling exhausted"):
        sample_replay(Probability(1, 7), replay_identity())
    assert calls == list(range(MAX_REPLAY_BLOCKS))


def test_replay_rejects_untyped_inputs():
    with pytest.raises(ValueError):
        sample_replay(Probability(1, 2), {})
    with pytest.raises(ValueError):
        sample_replay((1, 2), replay_identity())
