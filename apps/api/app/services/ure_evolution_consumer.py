"""URE 2.0 U09 evolution consumer: time-driven state change on a real snapshot.

The solver integrates a bounded constant rate over an interval. This adapter
applies the result to a detached WorldState candidate so the existing F3 commit
accepts or rejects it. It owns no clock: the caller supplies the already
authorised interval, and the adapter never advances time by itself.

Constraints (ADR-URE2-009, URE2 U09 row):
- the change is bounded by the reviewed lower/upper limits
- a zero-minute request is a strict no-op
- carry is preserved so chunked intervals integrate consistently
- the original snapshot is never mutated
"""
from __future__ import annotations

from dataclasses import dataclass

from app.schemas import WorldState
from app.services.ure_evolution import (
    EvolutionRequest, EvolutionResult, resolve_evolution, verify_evolution,
)


@dataclass(frozen=True)
class EvolutionSettlement:
    """Detached candidate with the exact single-attribute write witness."""

    candidate_state: WorldState
    result: EvolutionResult
    writes: tuple[tuple[str, str, int, int], ...]

    @property
    def minutes(self):
        return getattr(self.result, "minutes", 0)


def settle_evolution(world, state, request, *, owner, attribute):
    """Apply one reviewed evolution interval to a detached candidate.

    ``owner`` is a canonical character/faction key and ``attribute`` the
    reviewed integer attribute it evolves. Both must already exist; a missing
    slot is rejected instead of being created implicitly.
    """
    if type(state) is not WorldState:
        raise ValueError("authoritative evolution state required")
    if type(request) is not EvolutionRequest:
        raise ValueError("typed evolution request required")
    if type(owner) is not str or not owner.strip():
        raise ValueError("evolution owner required")
    if type(attribute) is not str or not attribute.strip():
        raise ValueError("evolution target attribute required")
    if owner not in state.entity_attributes:
        raise ValueError(f"evolution owner has no authoritative attributes: {owner}")

    result = resolve_evolution(request)
    if verify_evolution(request, result) != result:
        raise ValueError("evolution candidate failed independent verification")

    before_value = state.entity_attributes[owner].get(attribute)
    if type(before_value) is not int:
        raise ValueError(f"evolution target attribute missing on {owner}")

    evolved = getattr(result, "value", None)
    if evolved is None or evolved.unit != request.current.unit:
        raise ValueError("evolution result must expose the evolved quantity in the same unit")
    # The attribute stores whole ticks; a fractional remainder stays in carry.
    after_value = evolved.mantissa // evolved.scale if evolved.scale else 0
    if type(after_value) is not int:
        raise ValueError("evolution result must resolve to whole ticks")

    # Only per-entity attributes may change here; share the rest of the state so
    # a long accumulated history is not deep-copied on every evolution node.
    candidate = state.model_copy(deep=False)
    candidate.entity_attributes = {
        key: dict(values) for key, values in state.entity_attributes.items()}
    candidate.entity_attributes[owner][attribute] = after_value
    writes = () if after_value == before_value else (
        (owner, attribute, before_value, after_value),)
    return EvolutionSettlement(candidate, result, writes)
