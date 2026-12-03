"""U09-A: detached, opt-in constant-rate evolution on an approved interval.

No clock, authorization, automatic activity, persistence, or state mutation.
The caller binds the actual existing quantity, reviewed rate and interval.
All magnitudes are exact; a decrease uses a nonnegative magnitude.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from hashlib import sha256
import json
import re

from app.services.ure_math import MAX_INTERVAL_MINUTES, Quantity, integrate_rate

FORMULA_VERSION = 1
MAX_TICKS = 10**9


def _integer(value, lo, hi):
    if type(value) is not int or not lo <= value <= hi:
        raise ValueError("invalid bounded evolution integer")


def _quantity(value):
    if type(value) is not Quantity:
        raise ValueError("typed evolution quantity required")
    value.__post_init__()


def _tick_rate(rate, current):
    """Convert physical effect/minute to exact current-grid ticks/minute.

    Both scales are powers of ten. Cancel only the common grid factor, so
    the carry denominator is stable for a fixed reviewed rate and quantum.
    """
    common = min(rate.scale, current.scale)
    numerator = rate.mantissa * (current.scale // common)
    denominator = rate.scale // common
    _integer(numerator, 0, MAX_TICKS * denominator)
    return Quantity(numerator, denominator, current.unit)


@dataclass(frozen=True)
class EvolutionRequest:
    activity_key: str
    current: Quantity
    lower: Quantity
    upper: Quantity
    rate_per_minute: Quantity
    direction: str
    requested_minutes: int
    carry: int
    carry_scale: int
    formula_version: int

    def __post_init__(self):
        if type(self.activity_key) is not str or not re.fullmatch(
                r"[A-Za-z0-9_:-]{1,64}", self.activity_key):
            raise ValueError("invalid evolution activity identity")
        if type(self.formula_version) is not int or self.formula_version != FORMULA_VERSION:
            raise ValueError("unsupported evolution formula version")
        if type(self.direction) is not str or self.direction not in ("increase", "decrease"):
            raise ValueError("invalid evolution direction")
        _integer(self.requested_minutes, 0, MAX_INTERVAL_MINUTES)
        for value in (self.current, self.lower, self.upper, self.rate_per_minute):
            _quantity(value)
        for value in (self.current, self.lower, self.upper):
            _integer(value.mantissa, 0, MAX_TICKS)
            if (value.unit, value.scale) != (self.current.unit, self.current.scale):
                raise ValueError("evolution bounds require identical quantum")
        if self.rate_per_minute.unit != self.current.unit:
            raise ValueError("incompatible evolution rate unit")
        if not self.lower.mantissa <= self.current.mantissa <= self.upper.mantissa:
            raise ValueError("evolution value outside reviewed bounds")
        rate = _tick_rate(self.rate_per_minute, self.current)
        _integer(self.carry_scale, rate.scale, rate.scale)
        _integer(self.carry, 0, rate.scale - 1)
        bound = self.upper if self.direction == "increase" else self.lower
        if self.current == bound and self.carry:
            raise ValueError("directional bound cannot retain excess carry")


@dataclass(frozen=True)
class EvolutionResult:
    formula_version: int
    input_digest: str
    value: Quantity
    minutes: int
    carry: int
    carry_scale: int
    discarded_numerator: int
    stop_reason: str


def _canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)


def resolve_evolution(request: EvolutionRequest) -> EvolutionResult:
    """Compute the earliest whole-minute bound or supplied interval.

    The last used minute may overshoot the bound. Excess is reported in
    raw tick numerator units with denominator carry_scale, never credited
    to another activity or saved as latent progress. A result's minutes
    are only a candidate interval; they do not advance the world clock.
    """
    if type(request) is not EvolutionRequest:
        raise ValueError("typed evolution request required")
    request.__post_init__()
    rate = _tick_rate(request.rate_per_minute, request.current)
    increasing = request.direction == "increase"
    bound = request.upper if increasing else request.lower
    room = abs(bound.mantissa - request.current.mantissa)
    digest = sha256(_canonical(["eden/ure2/evolution-v1", asdict(request)]).encode("utf-8")).hexdigest()
    if room == 0:
        return EvolutionResult(FORMULA_VERSION, digest, request.current, 0, 0,
                               rate.scale, 0, "bound")
    if request.requested_minutes == 0 or rate.mantissa == 0:
        return EvolutionResult(FORMULA_VERSION, digest, request.current, 0, request.carry,
                               rate.scale, 0, "no_interval" if request.requested_minutes == 0 else "zero_rate")
    # room >= 1 and carry < denominator, so numerator needed is positive.
    needed = room * rate.scale - request.carry
    first_bound_minute = (needed + rate.mantissa - 1) // rate.mantissa
    minutes = min(request.requested_minutes, first_bound_minute)
    integrated = integrate_rate(rate, minutes, remainder=request.carry)
    delta = min(room, integrated.whole)
    reached = delta == room
    value = Quantity(request.current.mantissa + (delta if increasing else -delta),
                     request.current.scale, request.current.unit)
    excess = ((integrated.whole - delta) * rate.scale + integrated.remainder
              if reached else 0)
    return EvolutionResult(FORMULA_VERSION, digest, value, minutes,
                           0 if reached else integrated.remainder,
                           rate.scale, excess, "bound" if reached else "interval")


def verify_evolution(request: EvolutionRequest, candidate: EvolutionResult) -> EvolutionResult:
    """Recompute against trusted original inputs; not a signature or authorization."""
    expected = resolve_evolution(request)
    if (type(candidate) is not EvolutionResult or type(candidate.value) is not Quantity
            or _canonical(asdict(candidate)) != _canonical(asdict(expected))):
        raise ValueError("evolution candidate mismatch")
    return expected
