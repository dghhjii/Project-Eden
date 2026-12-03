"""Synthetic U04 graded Check core; not F2/F3/API acceptance evidence."""
from dataclasses import replace
from fractions import Fraction
from itertools import product

import pytest

from app.services import ure_check_grades as graded
from app.services.ure_math import Probability, Quantity, ReplayIdentity, sample_replay
from app.services.ure_check_grades import (
    CHECK_NODE, MAX_CHANNELS, MAX_GATES, CheckChannel, CheckGate,
    GradeDistribution, GradedCheck, probe_graded_check, resolve_graded_check,
)


def channel(key="skill", value=10, partial=5, success=10, unit="skill", exponent=1):
    def q(v):
        return Quantity(v, 1, unit)
    return CheckChannel(key, None if value is None else q(value), q(partial),
                        q(success), exponent, "reviewed-1")


def identity(**kwargs):
    return replace(ReplayIdentity("fiction-world", "saved", "save-a", "turn-1-rule-exam",
                                  "character:student", CHECK_NODE, 2, "a" * 64, "b" * 64), **kwargs)


@pytest.mark.parametrize("value,expected", [(0, "executed_failure"), (5, "partial"),
                                           (9, "partial"), (10, "success"), (20, "success")])
def test_deterministic_grade_threshold_and_no_draw(monkeypatch, value, expected):
    monkeypatch.setattr(graded, "sample_replay", lambda *_: pytest.fail("unexpected draw"))
    check = GradedCheck("deterministic", (channel(value=value),))
    probe = probe_graded_check(check)
    assert probe.status == "ready"
    assert probe.distribution.reachable() == (expected,)
    receipt = resolve_graded_check(check, identity())
    assert receipt.grade == expected and receipt.sample is None
    assert receipt.identity_digest and len(receipt.commitment()) == 64


@pytest.mark.parametrize("mode", ["deterministic", "stochastic"])
@pytest.mark.parametrize("gate,expected", [(False, "blocked"), (None, "insufficient_data")])
def test_hard_or_unknown_gate_precedes_any_math_or_rng(monkeypatch, mode, gate, expected):
    monkeypatch.setattr(graded, "_threshold", lambda *_: pytest.fail("premature math"))
    monkeypatch.setattr(graded, "sample_replay", lambda *_: pytest.fail("premature draw"))
    check = GradedCheck(mode, (channel(),), (CheckGate("permission", gate),))
    assert probe_graded_check(check).status == expected
    receipt = resolve_graded_check(check, identity())
    assert receipt.probe.status == expected and receipt.grade is None
    assert receipt.identity_digest is None and receipt.sample is None


@pytest.mark.parametrize("missing", [channel(value=None), replace(channel(), evidence_ref=None)])
def test_missing_calibration_is_not_zero(monkeypatch, missing):
    monkeypatch.setattr(graded, "sample_replay", lambda *_: pytest.fail("unexpected draw"))
    check = GradedCheck("stochastic", (missing,))
    assert probe_graded_check(check).status == "insufficient_data"
    assert resolve_graded_check(check, identity()).grade is None


def test_exact_distribution_and_replay_against_u01():
    check = GradedCheck("stochastic", (channel(),))
    d = probe_graded_check(check).distribution
    # P(at least partial)=2/3, P(success)=1/2 => 1/3, 1/6, 1/2.
    assert d == GradeDistribution(2, 1, 3, 6)
    assert [d.grade_for(i) for i in range(6)] == [
        "executed_failure", "executed_failure", "partial", "success", "success", "success"]
    receipt = resolve_graded_check(check, identity())
    assert receipt.sample == sample_replay(Probability(1, 6), identity())
    assert receipt.grade == d.grade_for(receipt.sample.draw)
    assert receipt == resolve_graded_check(check, identity())
    assert receipt.commitment() == resolve_graded_check(check, identity()).commitment()
    assert receipt.commitment() != resolve_graded_check(check, identity(scope_id="save-b")).commitment()


def test_preview_never_samples_even_when_multiple_grades(monkeypatch):
    monkeypatch.setattr(graded, "sample_replay", lambda *_: pytest.fail("preview draw"))
    check = GradedCheck("stochastic", (channel(),))
    assert probe_graded_check(check).distribution.reachable() == (
        "executed_failure", "partial", "success")


@pytest.mark.parametrize("value,partial,success,expected", [
    (0, 0, 0, "executed_failure"), (10, 0, 0, "success"), (0, 1, 2, "executed_failure")])
def test_stochastic_endpoints_without_draw(monkeypatch, value, partial, success, expected):
    monkeypatch.setattr(graded, "sample_replay", lambda *_: pytest.fail("endpoint draw"))
    check = GradedCheck("stochastic", (channel(value=value, partial=partial, success=success),))
    receipt = resolve_graded_check(check, identity())
    assert receipt.grade == expected and receipt.sample is None


def test_required_channels_preserve_units_and_bottleneck_and_order():
    exam = channel("knowledge", 10, 5, 10, "knowledge")
    research = channel("method", 1, 2, 4, "method")
    check = GradedCheck("stochastic", (exam, research))
    # Min(2/3,1/3)=1/3; min(1/2,1/5)=1/5.
    assert probe_graded_check(check).distribution == GradeDistribution(10, 2, 3, 15)
    reverse = replace(check, channels=(research, exam))
    assert resolve_graded_check(check, identity()) == resolve_graded_check(reverse, identity())


def test_synthetic_exam_crafting_research_use_same_core():
    # U02 adapter supplies exact already-modified quantities; never multiply twice.
    base = Quantity(10, 1, "craft")
    effective = base.scaled(15000, 8000, 10000)
    craft = replace(channel("craft", 10, 11, 12, "craft"), effective=effective)
    assert resolve_graded_check(GradedCheck("deterministic", (craft,)), identity()).grade == "success"
    assert resolve_graded_check(GradedCheck("deterministic", (channel(value=5),)), identity()).grade == "partial"
    research = GradedCheck("deterministic", (channel("analysis", 8, 3, 7, "analysis"),
                                           channel("data", 1, 2, 4, "data")))
    assert resolve_graded_check(research, identity()).grade == "executed_failure"


def test_rational_reference_and_monotonicity():
    for exponent, p, s in product(range(1, 5), (0, 1, 3), (3, 9)):
        previous = (Fraction(0), Fraction(0))
        for value in range(0, 20):
            check = GradedCheck("stochastic", (channel(value=value, partial=p, success=s,
                                                       exponent=exponent),))
            d = probe_graded_check(check).distribution
            def reference(difficulty):
                return Fraction(value ** exponent, value ** exponent + difficulty ** exponent) if value else Fraction(0)
            current = (Fraction(d.partial + d.success, d.denominator),
                       Fraction(d.success, d.denominator))
            assert current == (reference(p), reference(s))
            assert current[0] >= previous[0] and current[1] >= previous[1]
            assert sum((d.failure, d.partial, d.success)) == d.denominator
            previous = current


def test_equal_thresholds_no_partial_grade():
    d = probe_graded_check(GradedCheck("stochastic", (channel(partial=10, success=10),))).distribution
    assert d == GradeDistribution(1, 0, 1, 2)


@pytest.mark.parametrize("make_invalid", [
    lambda: channel(partial=11, success=10),
    lambda: channel(exponent=True),
    lambda: channel(exponent=5),
    lambda: replace(channel(), effective=Quantity(1, 1, "other")),
    lambda: replace(channel(), evidence_ref="raw source prose"),
    lambda: CheckGate("permission", 1),
    lambda: GradedCheck("stochastic", ()),
    lambda: GradedCheck("stochastic", tuple(channel(str(i)) for i in range(MAX_CHANNELS + 1))),
    lambda: GradedCheck("deterministic", (channel(), channel())),
    lambda: GradedCheck("stochastic", (channel(),), tuple(CheckGate(str(i), True) for i in range(MAX_GATES + 1))),
    lambda: GradedCheck("stochastic", (channel(),), (CheckGate("a", True), CheckGate("a", False))),
    lambda: GradedCheck("other", (channel(),)),
    lambda: GradeDistribution(1, 1, 1, 2),
])
def test_reject_invalid_inputs(make_invalid):
    with pytest.raises(ValueError):
        make_invalid()


@pytest.mark.parametrize("bad_identity", [identity(node_id="check"), identity(formula_version=3), None])
def test_reject_wrong_replay_domain_before_draw(monkeypatch, bad_identity):
    monkeypatch.setattr(graded, "sample_replay", lambda *_: pytest.fail("unexpected draw"))
    with pytest.raises(ValueError):
        resolve_graded_check(GradedCheck("stochastic", (channel(),)), bad_identity)


def test_receipt_commits_actual_grade_and_trace():
    check = GradedCheck("deterministic", (channel(value=10),))
    receipt = resolve_graded_check(check, identity())
    assert receipt.commitment() != replace(receipt, grade="partial").commitment()
    different = replace(check, channels=(channel(value=11),))
    assert receipt.grade == resolve_graded_check(different, identity()).grade
    assert receipt.commitment() != resolve_graded_check(different, identity()).commitment()


def test_replay_failure_has_no_fallback(monkeypatch):
    def exhausted(*_):
        raise ValueError("bounded replay sampling exhausted")
    monkeypatch.setattr(graded, "sample_replay", exhausted)
    with pytest.raises(ValueError, match="exhausted"):
        resolve_graded_check(GradedCheck("stochastic", (channel(),)), identity())
