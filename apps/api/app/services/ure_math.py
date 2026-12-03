"""URE 2.0 U01-A: exact, bounded, dimension-tagged fixed-point arithmetic.

Pure arithmetic only. No world reads, effects, permission, randomness, clock
or persistence. A quantity's unit is an opaque, explicitly reviewed identity:
no implicit cross-world/unit conversion, no coercion of bool or float.
"""
from __future__ import annotations

from dataclasses import dataclass
import re

BASIS_POINTS = 10_000
MAX_MANTISSA = 10 ** 32
MAX_SCALE = 10 ** 16
MAX_INTERVAL_MINUTES = 720
_SCALES = frozenset(10 ** power for power in range(17))


def _integer(value: int, minimum: int, maximum: int) -> int:
    if type(value) is not int or not minimum <= value <= maximum:
        raise ValueError("invalid bounded integer")
    return value


@dataclass(frozen=True)
class Quantity:
    """Nonnegative amount, mantissa / scale; no rounding before a consumer boundary."""

    mantissa: int
    scale: int
    unit: str

    def __post_init__(self):
        _integer(self.mantissa, 0, MAX_MANTISSA)
        if type(self.scale) is not int or self.scale not in _SCALES:
            raise ValueError("unsupported fixed-point scale")
        if not isinstance(self.unit, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,24}", self.unit):
            raise ValueError("invalid quantity unit")

    def scaled(self, *factors_bp: int) -> Quantity:
        """Apply bounded dimensionless factors once, retaining exact numerator."""
        if not 1 <= len(factors_bp) <= 4:
            raise ValueError("invalid factor count")
        scale = self.scale * BASIS_POINTS ** len(factors_bp)
        if scale > MAX_SCALE:
            raise ValueError("fixed-point precision limit")
        mantissa = self.mantissa
        for factor in factors_bp:
            _integer(factor, 0, 2 * BASIS_POINTS)
            mantissa *= factor
            _integer(mantissa, 0, MAX_MANTISSA)
        return Quantity(mantissa, scale, self.unit)

    def at_least(self, other: Quantity) -> bool:
        if not isinstance(other, Quantity) or self.unit != other.unit:
            raise ValueError("incompatible quantity units")
        return self.mantissa * other.scale >= other.mantissa * self.scale

    def floor(self) -> int:
        return self.mantissa // self.scale


@dataclass(frozen=True)
class IntegratedAmount:
    """Whole output units and an exact remainder in the rate's denominator."""

    whole: int
    remainder: int
    scale: int
    unit: str


def integrate_rate(rate_per_minute: Quantity, minutes: int, *,
                   remainder: int = 0) -> IntegratedAmount:
    """Integrate one approved interval; caller owns the single authoritative clock.

    Remainder belongs to exactly the same unit and scale and is supplied by a
    trusted consumer. This helper does not allocate time or persist a remainder.
    """
    if not isinstance(rate_per_minute, Quantity):
        raise ValueError("expected a typed rate")
    _integer(minutes, 0, MAX_INTERVAL_MINUTES)
    _integer(remainder, 0, rate_per_minute.scale - 1)
    total = rate_per_minute.mantissa * minutes + remainder
    _integer(total, 0, MAX_MANTISSA)
    whole, residual = divmod(total, rate_per_minute.scale)
    return IntegratedAmount(whole, residual, rate_per_minute.scale, rate_per_minute.unit)
