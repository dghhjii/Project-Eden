"""URE2 U05: detached, directed abstract fictional contest stage.

No physical effects, tactics, autonomous choices, provider, state writes, clock
or new authority. The accepted v1 score resolver remains the legacy consumer.
Trusted adapter supplies reviewed rates, identities, eligibility and definitions.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, replace
from hashlib import sha256
import json
import re
from typing import Literal

from app.services.ure_math import (
    BASIS_POINTS, Quantity, ReplayIdentity, integrate_rate,
)

MAX_MEMBERS = 10_000
MAX_POOLS = 32
MAX_CHANNELS = 8
MAX_MINUTES = 60
MAX_COUNTER = 10**9
RATE_SCALE = 10**12
MAX_RATE_SCALE = 10**8
MAX_RATE = 10**6
CONTEST_NODE = "contest-channels"
CONTEST_FORMULA_VERSION = 2

Outcome = Literal[
    "blocked", "insufficient_data", "disengaged", "already_terminal",
    "stalemate", "ongoing", "partial", "actor_objective",
    "target_objective", "mutual_objective",
]


def _integer(value, lo, hi):
    if type(value) is not int or not lo <= value <= hi:
        raise ValueError("invalid bounded contest integer")


def _key(value):
    if type(value) is not str or not re.fullmatch(r"[A-Za-z0-9_:-]{1,64}", value):
        raise ValueError("invalid contest key")


def _entries(items, cls, cap):
    if type(items) is not tuple or not 1 <= len(items) <= cap:
        raise ValueError("invalid contest collection size")
    for item in items:
        if type(item) is not cls:
            raise ValueError("invalid contest entry")
        item.__post_init__()


@dataclass(frozen=True)
class ChannelRate:
    key: str
    per_member_minute: Quantity

    def __post_init__(self):
        _key(self.key)
        q = self.per_member_minute
        if type(q) is not Quantity:
            raise ValueError("typed contest rate required")
        Quantity(q.mantissa, q.scale, q.unit)
        if q.scale > MAX_RATE_SCALE or q.mantissa > MAX_RATE * q.scale:
            raise ValueError("contest rate exceeds exact stage bound")


@dataclass(frozen=True)
class PopulationSpan:
    """Stable detached population interval; named singleton has own identity.

    The adapter must prove that population IDs represent disjoint real
    membership and that a named singleton is excluded from anonymous spans.
    The solver rejects overlapping intervals in a single population.
    """
    population_key: str
    first: int
    count: int
    rates: tuple[ChannelRate, ...]
    named: bool = False

    def __post_init__(self):
        _key(self.population_key)
        _integer(self.first, 0, MAX_MEMBERS - 1)
        _integer(self.count, 1, MAX_MEMBERS)
        if self.first + self.count > MAX_MEMBERS:
            raise ValueError("population interval outside bound")
        if type(self.named) is not bool or (self.named and (self.count != 1 or self.first != 0)):
            raise ValueError("invalid named singleton")
        _entries(self.rates, ChannelRate, MAX_CHANNELS)
        if len({r.key for r in self.rates}) != len(self.rates):
            raise ValueError("duplicate population rate channel")


@dataclass(frozen=True)
class ChannelState:
    """Objective and protection are game counters, not physical effects.

    The carry belongs to this outgoing direction and channel at RATE_SCALE.
    Incoming immunity and attenuation are independent of outgoing capability.
    """
    key: str
    unit: str
    goal: int
    progress: int
    protection: int
    coverage_cap: int
    received_bp: int
    immune: bool
    carry: int = 0

    def __post_init__(self):
        _key(self.key)
        Quantity(0, 1, self.unit)
        _integer(self.goal, 1, MAX_COUNTER)
        _integer(self.progress, 0, self.goal)
        _integer(self.protection, 0, MAX_COUNTER)
        _integer(self.coverage_cap, 0, MAX_MEMBERS)
        _integer(self.received_bp, 0, BASIS_POINTS)
        _integer(self.carry, 0, RATE_SCALE - 1)
        if type(self.immune) is not bool:
            raise ValueError("typed immunity required")
        if self.progress == self.goal and self.carry:
            raise ValueError("completed channel cannot retain fractional output")


@dataclass(frozen=True)
class ContestSide:
    key: str
    population: tuple[PopulationSpan, ...]
    channels: tuple[ChannelState, ...]
    participation_cap: int
    credits: int
    credit_per_minute: int

    def __post_init__(self):
        _key(self.key)
        _entries(self.population, PopulationSpan, MAX_POOLS)
        _entries(self.channels, ChannelState, MAX_CHANNELS)
        _integer(self.participation_cap, 0, MAX_MEMBERS)
        _integer(self.credits, 0, MAX_COUNTER)
        _integer(self.credit_per_minute, 0, MAX_COUNTER)
        if sum(p.count for p in self.population) > MAX_MEMBERS:
            raise ValueError("side population exceeds bound")
        units = {c.key: c.unit for c in self.channels}
        if len(units) != len(self.channels):
            raise ValueError("duplicate objective channel")
        for p in self.population:
            if set(r.key for r in p.rates) != set(units):
                raise ValueError("population lacks explicit channel rates")
            for rate in p.rates:
                if rate.per_member_minute.unit != units[rate.key]:
                    raise ValueError("incompatible contest rate unit")


@dataclass(frozen=True)
class ContestRequest:
    actor: ContestSide
    target: ContestSide
    minutes: int
    admitted: bool | None
    disengage: bool = False

    def __post_init__(self):
        for side in (self.actor, self.target):
            if type(side) is not ContestSide:
                raise ValueError("typed contest sides required")
            side.__post_init__()
        if self.actor.key == self.target.key:
            raise ValueError("contest sides must differ")
        _integer(self.minutes, 1, MAX_MINUTES)
        if self.admitted is not None and type(self.admitted) is not bool:
            raise ValueError("invalid contest admission")
        if type(self.disengage) is not bool:
            raise ValueError("invalid disengagement decision")
        if {c.key: c.unit for c in self.actor.channels} != {c.key: c.unit for c in self.target.channels}:
            raise ValueError("incompatible directed channels")
        # The same actual population cannot participate twice, including across sides.
        spans = sorted((*self.actor.population, *self.target.population),
                       key=lambda p: (p.population_key, p.first))
        for left, right in zip(spans, spans[1:]):
            if left.population_key == right.population_key:
                if left.named or right.named or left.first + left.count > right.first:
                    raise ValueError("duplicate or overlapping contest population")


@dataclass(frozen=True)
class DirectedEffect:
    key: str
    effective_members: int
    exact_rate: Quantity
    generated: int
    protection_debit: int
    progress_gain: int
    unused: int
    carry_before: int
    carry_after: int


@dataclass(frozen=True)
class ContestStep:
    actor_effects: tuple[DirectedEffect, ...]
    target_effects: tuple[DirectedEffect, ...]
    actor_credit_debit: int
    target_credit_debit: int


@dataclass(frozen=True)
class ContestStageResult:
    before: ContestRequest
    actor_after: ContestSide
    target_after: ContestSide
    minutes: int
    outcome: Outcome
    stop_reason: str
    steps: tuple[ContestStep, ...]
    identity_digest: str | None

    def commitment(self) -> str:
        """Deterministic candidate correlation, not an authorization signature."""
        # Input order is normalized by compute_contest_stage.
        data = ["eden/ure2/contest-channels-candidate-v1", asdict(self)]
        return sha256(json.dumps(data, ensure_ascii=True, sort_keys=True,
                                 separators=(",", ":")).encode("ascii")).hexdigest()


def _canonical(side: ContestSide) -> ContestSide:
    populations = tuple(replace(p, rates=tuple(sorted(p.rates, key=lambda r: r.key)))
                        for p in sorted(side.population, key=lambda p: (p.population_key, p.first)))
    return replace(side, population=populations, channels=tuple(sorted(side.channels, key=lambda c: c.key)))


@dataclass(frozen=True)
class _StageCounters:
    """Private minute-local mutable-by-replacement counters, not a public side.

    Population, membership, units, caps and receiving factors are immutable
    during a stage. Validate them at admission and on materializing the public
    result, not recursively for every simulated minute.
    """
    channels: tuple[ChannelState, ...]
    credits: int
    credit_per_minute: int

    @classmethod
    def from_side(cls, side: ContestSide) -> _StageCounters:
        return cls(side.channels, side.credits, side.credit_per_minute)

    def materialize(self, original: ContestSide) -> ContestSide:
        return replace(original, channels=self.channels, credits=self.credits)


def _objective(side: ContestSide | _StageCounters) -> bool:
    return all(c.progress == c.goal for c in side.channels)


def _outcome(actor: ContestSide | _StageCounters, target: ContestSide | _StageCounters) -> Outcome | None:
    a, b = _objective(actor), _objective(target)
    if a and b:
        return "mutual_objective"
    if a:
        return "actor_objective"
    if b:
        return "target_objective"
    return None


def _active_outcome(actor: ContestSide | _StageCounters, target: ContestSide | _StageCounters) -> Outcome:
    return "partial" if any(c.progress == c.goal for c in (*actor.channels, *target.channels)) else "ongoing"


def _participants(side: ContestSide) -> tuple[tuple[PopulationSpan, int], ...]:
    # One shared participation budget; deterministic order is an explicit
    # reviewed candidate policy, not a preference or autonomous allocation.
    remaining = side.participation_cap
    selected = []
    for p in side.population:
        take = min(remaining, p.count)
        if take:
            selected.append((p, take))
            remaining -= take
    return tuple(selected)


def _direction_plan(source: ContestSide, target: ContestSide) -> tuple[tuple[int, Quantity], ...]:
    """Resolve the immutable ordered population contribution once per stage."""
    participants = _participants(source)
    plan = []
    for own, other in zip(source.channels, target.channels):
        remaining = other.coverage_cap
        members = 0
        mantissa = 0
        if not other.immune and other.received_bp:
            for p, count in participants:
                take = min(remaining, count)
                if not take:
                    break
                rate = next(r.per_member_minute for r in p.rates if r.key == own.key)
                contribution = Quantity(rate.mantissa * take, rate.scale, rate.unit).scaled(other.received_bp)
                mantissa += contribution.mantissa * (RATE_SCALE // contribution.scale)
                remaining -= take
                members += take
        plan.append((members, Quantity(mantissa, RATE_SCALE, own.unit)))
    return tuple(plan)


def _available(source: _StageCounters, plan: tuple[tuple[int, Quantity], ...]) -> bool:
    return source.credits >= source.credit_per_minute and any(
        c.progress < c.goal and rate.mantissa
        for c, (_, rate) in zip(source.channels, plan)
    )


def _direction(source: _StageCounters, target: _StageCounters,
               plan: tuple[tuple[int, Quantity], ...]) -> tuple[tuple[DirectedEffect, ...], int]:
    allowed = source.credits >= source.credit_per_minute
    effects = []
    for own, other, (members, exact) in zip(source.channels, target.channels, plan):
        if not allowed or own.progress == own.goal:
            members, exact = 0, Quantity(0, RATE_SCALE, own.unit)
        # A zero rate never turns a stored fraction into a whole effect or cost.
        integrated = integrate_rate(exact, 1, remainder=own.carry)
        debit = min(other.protection, integrated.whole)
        gain = min(own.goal - own.progress, integrated.whole - debit)
        carry = 0 if own.progress + gain == own.goal else integrated.remainder
        effects.append(DirectedEffect(own.key, members, exact, integrated.whole,
                                      debit, gain, integrated.whole - debit - gain,
                                      own.carry, carry))
    active = any(e.exact_rate.mantissa for e in effects)
    return tuple(effects), source.credit_per_minute if active else 0


def _apply(side: _StageCounters, outgoing, incoming, debit) -> _StageCounters:
    # Each ChannelState still validates its new progress, protection and carry.
    # The affordable debit was chosen by _direction; static population and
    # cross-channel invariants cannot change within these private counters.
    return replace(side, credits=side.credits - debit,
                   channels=tuple(replace(c, progress=c.progress + out.progress_gain,
                                          protection=c.protection - inc.protection_debit,
                                          carry=out.carry_after)
                                  for c, out, inc in zip(side.channels, outgoing, incoming)))


def compute_contest_stage(request: ContestRequest, identity: ReplayIdentity | None) -> ContestStageResult:
    """Pure deterministic stage; no draw even on execution.

    Trusted caller must first bind legal participants, decisions, all costs and
    writes. One discrete minute is the explicit smallest interval. Stop at the
    first objective, depletion or other material boundary; no inferred winner.
    """
    if type(request) is not ContestRequest:
        raise ValueError("typed contest request required")
    request.__post_init__()
    request = replace(request, actor=_canonical(request.actor), target=_canonical(request.target))
    a, b = _StageCounters.from_side(request.actor), _StageCounters.from_side(request.target)
    steps = []
    digest = None

    def result(outcome, reason):
        return ContestStageResult(request, a.materialize(request.actor), b.materialize(request.target),
                                  len(steps), outcome, reason, tuple(steps), digest)

    if request.admitted is False:
        return result("blocked", "hard_gate")
    if request.admitted is None:
        return result("insufficient_data", "unknown_gate")
    if request.disengage:
        return result("disengaged", "authorized_decision")
    if _outcome(a, b) is not None:
        return result("already_terminal", "prior_objective")
    if type(identity) is not ReplayIdentity:
        raise ValueError("trusted contest replay identity required")
    identity.__post_init__()
    if (identity.node_id != CONTEST_NODE or identity.formula_version != CONTEST_FORMULA_VERSION
            or identity.actor_key != request.actor.key):
        raise ValueError("wrong contest replay domain or actor")
    digest = sha256(identity.canonical_bytes()).hexdigest()
    ap = _direction_plan(request.actor, request.target)
    bp = _direction_plan(request.target, request.actor)
    for _ in range(request.minutes):
        ae, ac = _direction(a, b, ap)
        be, bc = _direction(b, a, bp)
        if not any(e.exact_rate.mantissa for e in (*ae, *be)):
            return result("stalemate", "no_available_effect")
        new_a, new_b = _apply(a, ae, be, ac), _apply(b, be, ae, bc)
        steps.append(ContestStep(ae, be, ac, bc))
        protection_boundary = any(
            old.protection > 0 and new.protection == 0
            for before, after in ((a, new_a), (b, new_b))
            for old, new in zip(before.channels, after.channels))
        credit_boundary = any(
            old.credit_per_minute > 0 and old.credits >= old.credit_per_minute > new.credits
            for old, new in ((a, new_a), (b, new_b)))
        partial_boundary = any(
            old.progress < old.goal == new.progress
            for before, after in ((a, new_a), (b, new_b))
            for old, new in zip(before.channels, after.channels))
        a, b = new_a, new_b
        outcome = _outcome(a, b)
        if outcome is not None:
            return result(outcome, "objective")
        # Recheck dynamic affordability and objective completion without
        # rebuilding unchanged population contributions or unused receipts.
        if not (_available(a, ap) or _available(b, bp)):
            return result("stalemate", "no_available_effect")
        if protection_boundary or credit_boundary or partial_boundary:
            return result(_active_outcome(a, b), "material_boundary")
    return result(_active_outcome(a, b), "interval_budget")
