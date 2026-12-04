"""U05 opt-in exact factor arithmetic; authority and binding belong to callers.

Inputs are already selected reviewed multiply_bp operands, not an implicit
product of every role. No state, Quantity widening, persistence or receipts.
"""
from dataclasses import dataclass
from math import prod
import re


_MAX_TICKS = 10**9
_BASIS_POINTS = 10_000
_FACTOR_ID = re.compile(r"[A-Za-z0-9_:-]{1,64}", re.ASCII)


@dataclass(frozen=True)
class ExactFactorProjection:
    numerator: int
    denominator: int
    floor_ticks: int
    capability_ticks: int


def _bounded_integer(value: int, lower: int, upper: int) -> None:
    if type(value) is not int or not lower <= value <= upper:
        raise ValueError("invalid bounded integer operand")


def project_factor_ticks(
    *,
    base_ticks: int,
    equipment_ticks: tuple[int, ...],
    factors_bp: tuple[tuple[str, int], ...],
    cap_ticks: int,
) -> ExactFactorProjection:
    """Project once, retaining the original (unreduced) exact tick fraction.

    The owning caller proves equipment ownership/uniqueness, role applicability
    and provenance. Equal numerical contributions are legitimate. Validate
    every operand before arithmetic, including after zero-valued factors.
    """
    _bounded_integer(base_ticks, 0, _MAX_TICKS)
    _bounded_integer(cap_ticks, 1, _MAX_TICKS)
    if type(equipment_ticks) is not tuple or len(equipment_ticks) > 4:
        raise ValueError("invalid equipment tuple")
    for ticks in equipment_ticks:
        _bounded_integer(ticks, 0, _MAX_TICKS)

    if type(factors_bp) is not tuple or len(factors_bp) > 5:
        raise ValueError("invalid factor tuple")
    seen: set[str] = set()
    for factor in factors_bp:
        if type(factor) is not tuple or len(factor) != 2:
            raise ValueError("invalid factor pair")
        key, bp = factor
        if type(key) is not str or _FACTOR_ID.fullmatch(key) is None:
            raise ValueError("invalid factor identity")
        if key in seen:
            raise ValueError("duplicate factor identity")
        seen.add(key)
        _bounded_integer(bp, 0, 2 * _BASIS_POINTS)

    # At most five 2x factors, with at most 5 * 10**9 input ticks.
    # Python integers retain the exact raw fraction, even beyond Quantity's
    # existing scale limit. Do not round, reduce or cap intermediate results.
    numerator = (base_ticks + sum(equipment_ticks)) * prod(bp for _, bp in factors_bp)
    denominator = _BASIS_POINTS ** len(factors_bp)
    floor_ticks = numerator // denominator
    return ExactFactorProjection(
        numerator, denominator, floor_ticks, min(cap_ticks, floor_ticks),
    )
