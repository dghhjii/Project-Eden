"""U05 exact detached precision and bounded workload (synthetic only).

Default: zero-tolerance arithmetic, partition and homogeneous-span differential
regressions. Optional measurement: EDEN_U05_BENCHMARK=1 pytest -q -s
tests/test_ure_contest_precision_workload.py -k benchmark

The opt-in profile is 100 independent 60-minute stages per case, not a saved
campaign or a new adaptive solver. 120 s / 128 MiB are provisional engineering
targets per 100-stage profile on a declared Linux/Windows reference environment,
not default CI wall-clock assertions. A measurement is not a gameplay claim.
"""
from dataclasses import replace
from fractions import Fraction
import json
import os
import platform
from time import perf_counter
import tracemalloc

import pytest

from app.services.ure_contest_channels import (
    RATE_SCALE, ContestRequest, compute_contest_stage,
)
from app.services.ure_math import Quantity, ReplayIdentity
from test_ure_contest_channels import channel, identity, population, side


def _replay(actor, attempt) -> ReplayIdentity:
    return identity(actor.key, attempt_id=attempt)


def _stage(actor, target, budget, attempt):
    return compute_contest_stage(
        ContestRequest(actor, target, budget, True), _replay(actor, attempt)
    )


def _ticks(rate):
    exact = rate * RATE_SCALE
    assert exact.denominator == 1
    return exact.numerator


def _cumulative(own, other, rate_ticks, minute):
    # Independent closed-form arithmetic for the FIXED-rate fixtures below:
    # generated(t) = floor((initial carry + t*rate_ticks)/RATE_SCALE).
    # These fixtures have no changing effective rate before their first stop.
    generated, carry = divmod(own.carry + minute * rate_ticks, RATE_SCALE)
    shield = min(other.protection, generated)
    gain = min(own.goal - own.progress, generated - shield)
    unused = generated - shield - gain
    if own.progress + gain == own.goal:
        carry = 0
    return generated, shield, gain, unused, carry


def _assert_direction(own, other, own_after, other_after, effects, rates, members,
                      minutes, *, all_steps):
    for i, (c, opposite, rate, count) in enumerate(
        zip(own.channels, other.channels, rates, members)
    ):
        ticks = _ticks(rate)
        end = _cumulative(c, opposite, ticks, minutes)
        assert own_after.channels[i] == replace(
            c, progress=c.progress + end[2], carry=end[4],
            protection=own_after.channels[i].protection,
        )
        assert other_after.channels[i].protection == opposite.protection - end[1]
        if all_steps:
            for minute, row in enumerate(effects, 1):
                previous = _cumulative(c, opposite, ticks, minute - 1)
                current = _cumulative(c, opposite, ticks, minute)
                e = row[i]
                assert e.key == c.key
                assert e.effective_members == count
                assert e.exact_rate == Quantity(ticks, RATE_SCALE, c.unit)
                assert (e.generated, e.protection_debit, e.progress_gain, e.unused) == tuple(
                    current[j] - previous[j] for j in range(4)
                )
                assert (e.carry_before, e.carry_after) == (previous[4], current[4])
                assert e.generated == e.protection_debit + e.progress_gain + e.unused


def _assert_fixed_stage(result, actor, target, rates_a, rates_b, members_a, members_b,
                        minutes, outcome, reason, *, all_steps=True):
    assert (result.minutes, result.outcome, result.stop_reason) == (minutes, outcome, reason)
    assert len(result.steps) == minutes
    assert result.actor_after.key == actor.key and result.target_after.key == target.key
    debit_a = actor.credit_per_minute if any(rates_a) else 0
    debit_b = target.credit_per_minute if any(rates_b) else 0
    assert result.actor_after.credits == actor.credits - minutes * debit_a
    assert result.target_after.credits == target.credits - minutes * debit_b
    assert all((s.actor_credit_debit, s.target_credit_debit) == (debit_a, debit_b)
               for s in result.steps)
    _assert_direction(actor, target, result.actor_after, result.target_after,
                      tuple(s.actor_effects for s in result.steps), rates_a, members_a,
                      minutes, all_steps=all_steps)
    _assert_direction(target, actor, result.target_after, result.actor_after,
                      tuple(s.target_effects for s in result.steps), rates_b, members_b,
                      minutes, all_steps=all_steps)


def _refine(original, counts):
    """Partition one homogeneous interval, preserving canonical member IDs."""
    assert len(original.population) == 1
    span = original.population[0]
    assert not span.named and sum(counts) == span.count
    first = span.first
    parts = []
    for count in counts:
        parts.append(replace(span, first=first, count=count, rates=tuple(reversed(span.rates))))
        first += count
    # Deliberately present reverse input order; solver must canonicalize.
    return replace(original, population=tuple(reversed(parts)),
                   channels=tuple(reversed(original.channels)))


def _mechanical_state(a, b):
    # Representation and attempt identity are intentionally excluded.
    return a.channels, a.credits, b.channels, b.credits


def _precision_fixture(case):
    a_channels = (
        channel("alpha", goal=5 if case == "partial" else 1000,
                protection=100 if case == "interval" else 7,
                coverage_cap=4, received_bp=7500, carry=RATE_SCALE // 4),
        channel("beta", goal=1000, immune=True, carry=9 * RATE_SCALE // 10),
        channel("gamma", goal=1000, coverage_cap=2, received_bp=6250,
                carry=4 * RATE_SCALE // 10),
    )
    b_channels = (
        channel("alpha", goal=1000,
                protection=100 if case == "interval" else (0 if case == "partial" else 8),
                coverage_cap=5, received_bp=5000, carry=RATE_SCALE // 5),
        channel("beta", goal=1000, coverage_cap=3, received_bp=3333,
                carry=RATE_SCALE // 8),
        channel("gamma", goal=1000, immune=True, carry=RATE_SCALE // 10),
    )
    actor = side("character:alpha", cap=7, credits=9 if case == "credit" else 1000,
                 cost=3, channels=a_channels, spans=(
                     population("alpha-pool", count=11, rates=(
                         ("alpha", 7, 10), ("beta", 13, 100), ("gamma", 9, 10))),
                 ))
    target = side("character:beta", cap=6, credits=1000, cost=2,
                  channels=b_channels, spans=(
                      population("beta-pool", count=9, rates=(
                          ("alpha", 4, 10), ("beta", 8, 10), ("gamma", 23, 100))),
                  ))
    return actor, target


# Pinned independent rate oracle: participation + receiving coverage, then
# attenuation. The two immune receiving channels admit zero effective members.
RATES_A = (Fraction(7, 10) * 5 * Fraction(5000, 10000),
           Fraction(13, 100) * 3 * Fraction(3333, 10000), Fraction(0))
RATES_B = (Fraction(4, 10) * 4 * Fraction(7500, 10000),
           Fraction(0), Fraction(23, 100) * 2 * Fraction(6250, 10000))
MEMBERS_A = (5, 3, 0)
MEMBERS_B = (4, 0, 2)


@pytest.mark.parametrize("case,minutes,outcome,reason", [
    ("interval", 12, "ongoing", "interval_budget"),
    # alpha outgoing 1.75/min + .25 carry: reaches shield 8 at minute 5.
    # Opposing shield 7 survives that minute (1.2/min + .2 carry => 6).
    ("shield", 5, "ongoing", "material_boundary"),
    # Actor can afford exactly three shared debits, target remains active.
    ("credit", 3, "ongoing", "material_boundary"),
    # No target shield; alpha reaches its own goal 5 at minute 3, not victory.
    ("partial", 3, "partial", "material_boundary"),
])
def test_exact_partition_and_canonical_homogeneous_refinement(case, minutes, outcome, reason):
    actor, target = _precision_fixture(case)
    whole = _stage(actor, target, 12, "precision-whole")
    _assert_fixed_stage(whole, actor, target, RATES_A, RATES_B, MEMBERS_A, MEMBERS_B,
                        minutes, outcome, reason)
    assert whole.before.actor == actor and whole.before.target == target
    for label, a, b in (
        ("original", actor, target),
        ("refined", _refine(actor, (3, 4, 4)), _refine(target, (2, 3, 4))),
    ):
        refined = _stage(a, b, 12, label + "-whole")
        assert (refined.minutes, refined.outcome, refined.stop_reason, refined.steps) == (
            whole.minutes, whole.outcome, whole.stop_reason, whole.steps
        )
        assert _mechanical_state(refined.actor_after, refined.target_after) == (
            _mechanical_state(whole.actor_after, whole.target_after)
        )
        elapsed, steps = 0, ()
        for index, budget in enumerate((1, 2, 9)):
            part = _stage(a, b, budget, f"{label}-part-{index}")
            elapsed += part.minutes
            steps += part.steps
            a, b = part.actor_after, part.target_after
            if part.stop_reason != "interval_budget":
                break
        assert elapsed == minutes and steps == whole.steps
        assert (part.outcome, part.stop_reason) == (outcome, reason)
        assert _mechanical_state(a, b) == _mechanical_state(
            whole.actor_after, whole.target_after
        )
        # Do not compare commitments between distinct attempts or representations.


@pytest.mark.parametrize("gate,outcome,reason", [
    (False, "blocked", "hard_gate"),
    (None, "insufficient_data", "unknown_gate"),
])
def test_precision_fixture_explicit_admission_gate_never_spends(gate, outcome, reason):
    actor, target = _precision_fixture("interval")
    result = compute_contest_stage(ContestRequest(actor, target, 12, gate), None)
    assert (result.minutes, result.outcome, result.stop_reason) == (0, outcome, reason)
    assert result.steps == () and result.identity_digest is None
    assert (result.actor_after, result.target_after) == (actor, target)


# Benchmark profiles have eight channels on both sides. Counts are abstract,
# with fixed per-member rates and identical channel/credit/coverage policies.
# Count=1 vs count=10000 uses equal span counts (one); a third profile exercises
# the maximum 32 homogeneous spans PER SIDE without expanding to members.
PROFILES = ((1, 1), (10_000, 1), (10_000, 32))
STAGES = 100
MINUTES = 60
TARGET_SECONDS = 120
TARGET_PEAK_BYTES = 128 * 1024 * 1024
BENCHMARK_ENV = "EDEN_U05_BENCHMARK"


def _workload(count, spans):
    keys = tuple(f"c{i}" for i in range(8))
    a_channels = tuple(channel(k, goal=10**9, received_bp=4321,
                               carry=123456789012 + i * 111) for i, k in enumerate(keys))
    b_channels = tuple(channel(k, goal=10**9, received_bp=6789,
                               carry=987654321012 - i * 111) for i, k in enumerate(keys))
    a = side("character:alpha", cap=10_000, credits=1000, cost=3, channels=a_channels,
             spans=(population("alpha-benchmark", count=count,
                               rates=tuple((k, 1234567 * (i + 1), 10**8)
                                           for i, k in enumerate(keys))),))
    b = side("character:beta", cap=10_000, credits=1000, cost=7, channels=b_channels,
             spans=(population("beta-benchmark", count=count,
                               rates=tuple((k, 7654321 * (i + 1), 10**8)
                                           for i, k in enumerate(keys))),))
    if spans != 1:
        q, rem = divmod(count, spans)
        counts = tuple(q + (i < rem) for i in range(spans))
        # Use canonical presentation for the oracle; refinement equivalence
        # including reverse order is already exercised by the differential test.
        a = _refine(a, counts)
        b = _refine(b, counts)
        a = replace(a, channels=tuple(sorted(a.channels, key=lambda c: c.key)))
        b = replace(b, channels=tuple(sorted(b.channels, key=lambda c: c.key)))
    return a, b


def _workload_oracle(result, a, b, count, *, all_steps=True):
    # Independent closed-form expectation, not derived from solver output:
    # per-member rational rate * exact count * receiving attenuation.
    rates_a = tuple(Fraction(1234567 * (i + 1) * count * 6789, 10**12)
                    for i in range(8))
    rates_b = tuple(Fraction(7654321 * (i + 1) * count * 4321, 10**12)
                    for i in range(8))
    _assert_fixed_stage(result, a, b, rates_a, rates_b, (count,) * 8, (count,) * 8,
                        MINUTES, "ongoing", "interval_budget", all_steps=all_steps)
    assert (result.actor_after.credits, result.target_after.credits) == (820, 580)


def test_bounded_workload_exact_oracles_and_large_span_representation():
    large = None
    for count, spans in PROFILES:
        a, b = _workload(count, spans)
        assert len(a.population) == len(b.population) == spans
        assert sum(p.count for p in a.population) == sum(p.count for p in b.population) == count
        result = _stage(a, b, MINUTES, f"workload-{count}-{spans}")
        _workload_oracle(result, a, b, count)
        if (count, spans) == (10_000, 1):
            large = result
        elif (count, spans) == (10_000, 32):
            assert large is not None
            assert result.steps == large.steps
            assert _mechanical_state(result.actor_after, result.target_after) == (
                _mechanical_state(large.actor_after, large.target_after)
            )


@pytest.mark.skipif(os.environ.get(BENCHMARK_ENV) != "1",
                    reason="opt-in U05 measurement; set EDEN_U05_BENCHMARK=1")
def test_opt_in_precision_workload_benchmark():
    if tracemalloc.is_tracing():
        pytest.skip("benchmark requires its own tracemalloc session")
    for count, spans in PROFILES:
        a, b = _workload(count, spans)
        completed_stages = completed_minutes = 0
        solver_seconds = 0.0
        tracemalloc.start()
        start = perf_counter()
        try:
            for i in range(STAGES):
                before = perf_counter()
                result = _stage(a, b, MINUTES, f"benchmark-{count}-{spans}-{i}")
                solver_seconds += perf_counter() - before
                _workload_oracle(result, a, b, count, all_steps=False)
                completed_stages += 1
                completed_minutes += result.minutes
                del result
            elapsed = perf_counter() - start
            _, peak = tracemalloc.get_traced_memory()
        finally:
            tracemalloc.stop()
        assert (completed_stages, completed_minutes) == (100, 6000)
        print(json.dumps({
            "platform": platform.platform(),
            "python": platform.python_version(),
            "python_implementation": platform.python_implementation(),
            "cpu": platform.processor() or os.environ.get("PROCESSOR_IDENTIFIER")
                   or platform.machine(),
            "cpu_architecture": platform.machine(),
            "logical_cpus": os.cpu_count(),
            "members_per_side": count,
            "spans_per_side": spans,
            "channels_per_side": 8,
            "stage_minute_ceiling": MINUTES,
            "completed_stages": completed_stages,
            "completed_minutes": completed_minutes,
            "elapsed_seconds_including_oracle": elapsed,
            "solver_seconds_with_tracing": solver_seconds,
            "peak_traced_python_bytes": peak,
            "stages_per_second": completed_stages / elapsed,
            "simulated_minutes_per_second": completed_minutes / elapsed,
            "provisional_target_seconds": TARGET_SECONDS,
            "provisional_target_peak_bytes": TARGET_PEAK_BYTES,
            "within_provisional_targets": elapsed <= TARGET_SECONDS and peak <= TARGET_PEAK_BYTES,
            "measurement_scope": "traced Python loop including oracle; excludes fixture setup",
        }, sort_keys=True))
        # Deliberately no assertion on wall time or memory threshold: measured
        # results are environment-specific engineering evidence, not CI gates.
