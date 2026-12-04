"""URE 2.0 U08 allocation consumer: settle a real multi-party claim.

The solver answers "who gets how much of a bounded stock under a reviewed
policy". This adapter turns that answer into a detached WorldState candidate so
the existing F3 commit can accept or reject it, exactly like the U05/U06
consumers. It owns no transaction, mints no authority and writes nothing
directly.

Design constraints (ADR-URE2-009, URE2 U08 row):
- every claimant is a canonical character or faction, so a grant has an owner
- grants move real attribute ticks; the sum granted can never exceed the stock
- the shared capacity is charged by the solver, not recomputed here
- a claimant with no reviewed attribute slot is rejected, never silently skipped
"""
from __future__ import annotations

from dataclasses import dataclass

from app.schemas import WorldState
from app.services.ure_allocation import (
    AllocationRequest, AllocationResult, resolve_allocation, verify_allocation,
)
from app.services.ure_math import Quantity


@dataclass(frozen=True)
class AllocationSettlement:
    """Detached candidate plus the exact per-claimant write witness."""

    candidate_state: WorldState
    result: AllocationResult
    writes: tuple[tuple[str, str, int, int], ...]

    @property
    def minutes(self):
        # Allocation is an instantaneous settlement; the caller decides whether
        # any game time is spent, so this adapter charges none of its own.
        return 0


def _attribute_key(state, claimant):
    if claimant not in state.entity_attributes:
        raise ValueError(f"allocation claimant has no authoritative attributes: {claimant}")
    return claimant


def settle_allocation(world, state, request, *, attribute):
    """Apply one reviewed allocation to a detached candidate state.

    ``attribute`` names the reviewed integer attribute that receives the grant;
    it must exist on every claimant and must not be the stock holder itself.
    """
    if type(state) is not WorldState:
        raise ValueError("authoritative allocation state required")
    if type(request) is not AllocationRequest:
        raise ValueError("typed allocation request required")
    if type(attribute) is not str or not attribute.strip():
        raise ValueError("allocation target attribute required")

    result = resolve_allocation(request)
    # Independently re-derive the same answer from the same inputs; a solver
    # that disagrees with itself must not reach the commit.
    if verify_allocation(request, result) != result:
        raise ValueError("allocation candidate failed independent verification")

    granted_total = sum(share.granted_ticks for share in result.shares)
    stock_ticks = request.stock.mantissa // request.stock.scale
    capacity_ticks = request.shared_capacity.mantissa // request.shared_capacity.scale
    if granted_total > stock_ticks or granted_total > capacity_ticks:
        raise ValueError("allocation grants exceed the reviewed stock or capacity")

    candidate = state.model_copy(deep=True)
    writes = []
    for share in result.shares:
        key = _attribute_key(candidate, share.claimant_key)
        values = candidate.entity_attributes[key]
        before = values.get(attribute)
        if type(before) is not int:
            raise ValueError(f"allocation target attribute missing on {key}")
        after = before + share.granted_ticks
        values[attribute] = after
        if share.granted_ticks:
            writes.append((key, attribute, before, after))

    return AllocationSettlement(candidate, result, tuple(writes))
