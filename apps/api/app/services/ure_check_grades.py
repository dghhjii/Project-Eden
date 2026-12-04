"""URE 2.0 U04: isolated graded extension of U01's pure Check mathematics.

Not a RulePackage, a second executor, public schema, or authorization boundary.
The future trusted adapter must bind reviewed definitions and the original
snapshot (U02/U03), validate permission and every reachable effect/cost/time
branch (F2), and independently recompute the receipt (F3). No model, database,
clock, write, public visibility projection or ambient randomness here.
"""
from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction
from hashlib import sha256
import json
from math import lcm
import re
from typing import Literal

from app.services.ure_math import (
    MAX_PROBABILITY_DENOMINATOR, Probability, Quantity, ReplayIdentity,
    ReplaySample, sample_replay,
)

MAX_CHANNELS = 8
MAX_GATES = 16
CHECK_NODE = "check-graded"
# Internal candidate contract only; not a public ObjectiveCheckV2Spec change.
CHECK_FORMULA_VERSION = 2
Grade = Literal["executed_failure", "partial", "success"]
Status = Literal["ready", "blocked", "insufficient_data"]


def _key(value: str) -> None:
    if type(value) is not str or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", value):
        raise ValueError("invalid graded check identity")


def _quantity(value: Quantity) -> None:
    if type(value) is not Quantity:
        raise ValueError("expected U01 typed quantity")
    # Revalidate even if a detached dataclass was constructed incorrectly.
    Quantity(value.mantissa, value.scale, value.unit)


@dataclass(frozen=True)
class CheckChannel:
    """One REQUIRED reviewed capability channel; no cross-unit aggregation.

    Effective amount must already contain the approved U02 modifiers once.
    evidence_ref identifies the reviewed U03/configured calibration binding,
    not raw notes or an authorization. None is missing, not zero.
    """

    key: str
    effective: Quantity | None
    partial_difficulty: Quantity
    success_difficulty: Quantity
    exponent: int
    evidence_ref: str | None

    def __post_init__(self) -> None:
        _key(self.key)
        _quantity(self.partial_difficulty)
        _quantity(self.success_difficulty)
        if not self.success_difficulty.at_least(self.partial_difficulty):
            raise ValueError("inverted grade thresholds")
        if self.effective is not None:
            _quantity(self.effective)
            if self.effective.unit != self.success_difficulty.unit:
                raise ValueError("incompatible graded check units")
        if type(self.exponent) is not int or not 1 <= self.exponent <= 4:
            raise ValueError("invalid graded check exponent")
        if self.evidence_ref is not None:
            _key(self.evidence_ref)


@dataclass(frozen=True)
class CheckGate:
    """Already evaluated categorical prerequisite; unknown fails closed."""

    key: str
    passed: bool | None

    def __post_init__(self) -> None:
        _key(self.key)
        if self.passed is not None and type(self.passed) is not bool:
            raise ValueError("invalid categorical gate result")


@dataclass(frozen=True)
class GradedCheck:
    mode: Literal["deterministic", "stochastic"]
    channels: tuple[CheckChannel, ...]
    gates: tuple[CheckGate, ...] = ()

    def __post_init__(self) -> None:
        if self.mode not in ("deterministic", "stochastic"):
            raise ValueError("unsupported graded check mode")
        if type(self.channels) is not tuple or not 1 <= len(self.channels) <= MAX_CHANNELS:
            raise ValueError("invalid graded check channel count")
        if type(self.gates) is not tuple or len(self.gates) > MAX_GATES:
            raise ValueError("invalid graded check gate count")
        for entries, cls in ((self.channels, CheckChannel), (self.gates, CheckGate)):
            if any(type(entry) is not cls for entry in entries):
                raise ValueError("invalid graded check entry")
            for entry in entries:
                entry.__post_init__()
            if len({entry.key for entry in entries}) != len(entries):
                raise ValueError("duplicate graded check identity")


@dataclass(frozen=True)
class ChannelTrace:
    channel: CheckChannel
    at_least_partial: Probability
    at_least_success: Probability


@dataclass(frozen=True)
class GradeDistribution:
    """Exact exclusive outcome masses over a single common denominator."""

    failure: int
    partial: int
    success: int
    denominator: int

    def __post_init__(self) -> None:
        for mass in (self.failure, self.partial, self.success):
            Probability(mass, self.denominator)
        if self.failure + self.partial + self.success != self.denominator:
            raise ValueError("graded check distribution does not conserve mass")

    def reachable(self) -> tuple[Grade, ...]:
        return tuple(grade for grade, mass in (
            ("executed_failure", self.failure), ("partial", self.partial),
            ("success", self.success),
        ) if mass)

    def grade_for(self, draw: int) -> Grade:
        # Use U01's bounded draw validation and exact comparator.
        if Probability(self.failure, self.denominator).accepts(draw):
            return "executed_failure"
        if Probability(self.failure + self.partial, self.denominator).accepts(draw):
            return "partial"
        return "success"


@dataclass(frozen=True)
class CheckProbe:
    status: Status
    reasons: tuple[str, ...]
    distribution: GradeDistribution | None = None
    channels: tuple[ChannelTrace, ...] = ()


def _threshold(channel: CheckChannel, threshold: Quantity, mode: str) -> Probability:
    effective = channel.effective
    if effective is None:
        raise ValueError("missing effective capability")
    if mode == "deterministic":
        return Probability(int(effective.at_least(threshold)), 1)
    return Probability.capability_ratio(effective, threshold, exponent=channel.exponent)


def probe_graded_check(check: GradedCheck) -> CheckProbe:
    """No draw, no outcome, no permission/cost/time effect.

    Engineering policy: conjunctive mandatory channels, a bottleneck
    cumulative probability per grade (not independence or weighted averaging).
    Higher grade uses an equal/higher difficulty on every channel. This yields
    nested cumulative masses; the exact differences give exclusive grades.
    """
    if type(check) is not GradedCheck:
        raise ValueError("expected internal graded check input")
    check.__post_init__()
    gates = sorted(check.gates, key=lambda item: item.key)
    channels = sorted(check.channels, key=lambda item: item.key)
    failed = tuple(gate.key for gate in gates if gate.passed is False)
    if failed:
        return CheckProbe("blocked", failed)
    missing = tuple(
        ["gate:" + gate.key for gate in gates if gate.passed is None]
        + ["channel:" + channel.key for channel in channels
           if channel.effective is None or channel.evidence_ref is None]
    )
    if missing:
        return CheckProbe("insufficient_data", missing)

    trace = tuple(ChannelTrace(
        channel,
        _threshold(channel, channel.partial_difficulty, check.mode),
        _threshold(channel, channel.success_difficulty, check.mode),
    ) for channel in channels)
    partial = min(Fraction(t.at_least_partial.numerator, t.at_least_partial.denominator)
                  for t in trace)
    success = min(Fraction(t.at_least_success.numerator, t.at_least_success.denominator)
                  for t in trace)
    if not 0 <= success <= partial <= 1:
        raise ValueError("nonmonotone grade distribution")
    denominator = lcm(partial.denominator, success.denominator)
    if denominator > MAX_PROBABILITY_DENOMINATOR:
        raise ValueError("exact grade distribution exceeds U01 replay bound")
    partial_mass = int(partial * denominator)
    success_mass = int(success * denominator)
    distribution = GradeDistribution(
        denominator - partial_mass, partial_mass - success_mass,
        success_mass, denominator,
    )
    return CheckProbe("ready", (), distribution, trace)


@dataclass(frozen=True)
class GradedCheckReceipt:
    """Internal candidate evidence only; never publish hidden values as prose."""

    probe: CheckProbe
    grade: Grade | None
    identity_digest: str | None
    sample: ReplaySample | None

    def commitment(self) -> str:
        """Correlation candidate for future F2/F3 exact recomputation.

        Not an authorization, not a persistent event shape. Includes the
        entire bounded trace, gate outcomes via the ready request identity's
        snapshot/config digests, and the actual grade rather than the U01
        sampling receipt's unrelated boolean.
        """
        d = self.probe.distribution
        def amount(q: Quantity | None):
            return None if q is None else [q.mantissa, q.scale, q.unit]
        def prob(p: Probability):
            return [p.numerator, p.denominator]
        data = [
            "eden/ure2/check-graded-candidate-v1", self.probe.status,
            self.probe.reasons, self.grade, self.identity_digest,
            None if d is None else [d.failure, d.partial, d.success, d.denominator],
            [[t.channel.key, amount(t.channel.effective),
              amount(t.channel.partial_difficulty), amount(t.channel.success_difficulty),
              t.channel.exponent, t.channel.evidence_ref,
              prob(t.at_least_partial), prob(t.at_least_success)]
             for t in self.probe.channels],
            None if self.sample is None else self.sample.commitment(),
        ]
        return sha256(json.dumps(data, ensure_ascii=True, separators=(",", ":")).encode("ascii")).hexdigest()


def resolve_graded_check(check: GradedCheck, identity: ReplayIdentity) -> GradedCheckReceipt:
    """Only after trusted caller validates every reachable lawful branch.

    U01 sample_replay supplies an unbiased uniform integer using probability
    1/D, which is already reduced. Its boolean means draw==0, NOT success.
    Grade selection uses the exact cumulative masses with that one draw.
    Singleton distributions need no sampler, including deterministic checks.
    """
    probe = probe_graded_check(check)
    if probe.status != "ready":
        return GradedCheckReceipt(probe, None, None, None)
    if type(identity) is not ReplayIdentity:
        raise ValueError("trusted U01 replay identity required")
    identity.__post_init__()
    if identity.node_id != CHECK_NODE or identity.formula_version != CHECK_FORMULA_VERSION:
        raise ValueError("wrong graded check replay domain")
    digest = sha256(identity.canonical_bytes()).hexdigest()
    distribution = probe.distribution
    if distribution is None:
        raise ValueError("missing grade distribution")
    grades = distribution.reachable()
    if len(grades) == 1:
        return GradedCheckReceipt(probe, grades[0], digest, None)
    sample = sample_replay(Probability(1, distribution.denominator), identity)
    if (sample.identity_digest != digest or sample.numerator != 1
            or sample.denominator != distribution.denominator or sample.draw is None):
        raise ValueError("invalid graded check replay sample")
    grade = distribution.grade_for(sample.draw)
    return GradedCheckReceipt(probe, grade, digest, sample)
