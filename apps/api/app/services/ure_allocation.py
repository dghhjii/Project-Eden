"""U08 pure allocation of one reviewed, discrete resource quantum.

A trusted consumer supplies already-authorized claims and existing reservations.
No permissions, consent, autonomous choice, inventory writes, clock or ledger.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from hashlib import sha256
import json
import re

from app.services.ure_math import Quantity

FORMULA_VERSION = 1
MAX_CLAIMS = 128
MAX_TICKS = 10**9


def _integer(value, lo=0, hi=MAX_TICKS):
    if type(value) is not int or not lo <= value <= hi:
        raise ValueError("invalid allocation integer")


def _key(value):
    if type(value) is not str or not re.fullmatch(r"[A-Za-z0-9_:-]{1,64}", value):
        raise ValueError("invalid allocation identity")


def _quantity(value):
    if type(value) is not Quantity:
        raise ValueError("typed allocation quantity required")
    value.__post_init__()
    _integer(value.mantissa)


def _canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)


@dataclass(frozen=True)
class AllocationClaim:
    claimant_key: str
    demand_ticks: int
    capacity_ticks: int
    reserved_ticks: int
    eligible: bool
    priority: int

    def __post_init__(self):
        _key(self.claimant_key)
        if not re.fullmatch(r"(character|faction):[A-Za-z0-9_-]{1,54}", self.claimant_key):
            raise ValueError("canonical allocation claimant required")
        for value in (self.demand_ticks, self.capacity_ticks, self.reserved_ticks, self.priority):
            _integer(value)
        if type(self.eligible) is not bool:
            raise ValueError("explicit allocation eligibility required")
        if self.reserved_ticks > min(self.demand_ticks, self.capacity_ticks):
            raise ValueError("reservation exceeds demand or capacity")


@dataclass(frozen=True)
class AllocationRequest:
    resource_key: str
    stock: Quantity
    shared_capacity: Quantity
    claims: tuple[AllocationClaim, ...]
    policy: str
    formula_version: int

    def __post_init__(self):
        _key(self.resource_key)
        _quantity(self.stock)
        _quantity(self.shared_capacity)
        if (self.stock.unit, self.stock.scale) != (self.shared_capacity.unit, self.shared_capacity.scale):
            raise ValueError("allocation requires identical reviewed quantum")
        if type(self.formula_version) is not int or self.formula_version != FORMULA_VERSION:
            raise ValueError("unsupported allocation formula version")
        if type(self.policy) is not str or self.policy not in ("priority", "max_min"):
            raise ValueError("unsupported allocation policy")
        if type(self.claims) is not tuple or not 0 <= len(self.claims) <= MAX_CLAIMS:
            raise ValueError("invalid allocation claim collection")
        for claim in self.claims:
            if type(claim) is not AllocationClaim:
                raise ValueError("invalid allocation claim")
            claim.__post_init__()
        if len({c.claimant_key for c in self.claims}) != len(self.claims):
            raise ValueError("duplicate allocation claimant")
        if sum(c.reserved_ticks for c in self.claims) > min(self.stock.mantissa, self.shared_capacity.mantissa):
            raise ValueError("overbooked allocation reservation")


@dataclass(frozen=True)
class AllocationShare:
    claimant_key: str
    reserved_ticks: int
    granted_ticks: int
    unmet_ticks: int


@dataclass(frozen=True)
class AllocationResult:
    formula_version: int
    input_digest: str
    shares: tuple[AllocationShare, ...]
    stock_remaining: Quantity
    capacity_remaining: Quantity


def _fair(limits, available):
    """Max-min over NEW grants, not historic reservations; bounded log search."""
    if not limits or available == 0:
        return {key: 0 for key in limits}
    if sum(limits.values()) <= available:
        return dict(limits)
    lo, hi = 0, max(limits.values())
    while lo < hi:
        mid = (lo + hi + 1) // 2
        if sum(min(limit, mid) for limit in limits.values()) <= available:
            lo = mid
        else:
            hi = mid - 1
    grants = {key: min(limit, lo) for key, limit in limits.items()}
    residual = available - sum(grants.values())
    # Maximal feasible water level ensures residual < number still unsaturated.
    for key in sorted(limits):
        if residual and grants[key] < limits[key]:
            grants[key] += 1
            residual -= 1
    if residual:
        raise ValueError("allocation rounding invariant violated")
    return grants


def resolve_allocation(request: AllocationRequest) -> AllocationResult:
    """Compute detached shares from the one original snapshot, never commit."""
    if type(request) is not AllocationRequest:
        raise ValueError("typed allocation request required")
    request.__post_init__()
    claims = tuple(sorted(request.claims, key=lambda c: c.claimant_key))
    reserved = sum(c.reserved_ticks for c in claims)
    available = min(request.stock.mantissa, request.shared_capacity.mantissa) - reserved
    limits = {c.claimant_key: min(c.demand_ticks, c.capacity_ticks) - c.reserved_ticks
              if c.eligible else 0 for c in claims}
    if request.policy == "priority":
        grants = {}
        left = available
        for c in sorted(claims, key=lambda item: (-item.priority, item.claimant_key)):
            grant = min(left, limits[c.claimant_key])
            grants[c.claimant_key] = grant
            left -= grant
    else:
        grants = _fair(limits, available)
    shares = tuple(AllocationShare(c.claimant_key, c.reserved_ticks, grants[c.claimant_key],
                                   c.demand_ticks - c.reserved_ticks - grants[c.claimant_key])
                   for c in claims)
    used = reserved + sum(s.granted_ticks for s in shares)
    body = asdict(request)
    body["claims"] = [asdict(c) for c in claims]
    digest = sha256(_canonical(["eden/ure2/allocation-v1", body]).encode("utf-8")).hexdigest()
    return AllocationResult(FORMULA_VERSION, digest, shares,
        Quantity(request.stock.mantissa - used, request.stock.scale, request.stock.unit),
        Quantity(request.shared_capacity.mantissa - used,
                 request.shared_capacity.scale, request.shared_capacity.unit))


def verify_allocation(request: AllocationRequest, candidate: AllocationResult) -> AllocationResult:
    """Recompute exact typed detached evidence; input must be rebound by caller."""
    expected = resolve_allocation(request)
    if (type(candidate) is not AllocationResult
            or type(candidate.shares) is not tuple
            or any(type(s) is not AllocationShare for s in candidate.shares)
            or type(candidate.stock_remaining) is not Quantity
            or type(candidate.capacity_remaining) is not Quantity
            or _canonical(asdict(candidate)) != _canonical(asdict(expected))):
        raise ValueError("allocation candidate mismatch")
    return expected
