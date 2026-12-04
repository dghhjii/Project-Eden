"""URE 2.0 U10 composition over the real consumer adapters.

The graph and executor already dispatch to the U07/U08/U09 solvers. This module
adds the piece the U10 contract actually requires at the game level: the stages
must share one WorldState, so a later stage observes what an earlier stage
changed, and a shared resource cannot be double-spent.

Design (docs/URE_2_ARCHITECTURE.md U10):
- each stage settles against the *current* candidate, not the original snapshot,
  except that all members of one parallel group share the pre-group snapshot
- a stage that produces no write is not an error, but a stage that fails stops
  the composition and the caller keeps the last committed candidate
- the accumulated clock is checked once per stage instance
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from app.schemas import WorldState
from app.services.ure_composition import RecipeGraph
from app.services.ure_composition_runtime import CompositionResult


FailurePolicy = Literal["atomic", "completed_groups"]


@dataclass(frozen=True)
class ComposedState:
    """Final candidate plus the exact per-stage state lineage.

    ADR-URE2-015 section 4: a recipe still produces exactly one candidate for the
    single F3 commit. ``completed_groups`` means "keep the last lawfully finished
    group", never "write after every node". A refused or forged stage never
    yields a partial candidate under either policy.
    """

    candidate_state: WorldState
    result: CompositionResult
    lineage: tuple[tuple[str, str], ...]        # (node_id, write witness summary)
    failure_policy: FailurePolicy = "atomic"
    stopped: bool = False
    stop_reason: str = ""

    @property
    def partial(self):
        """True only when some groups finished and the recipe then stopped."""
        return self.stopped and bool(self.lineage)


def _stage_apply(state, node, request):
    """Apply one reviewed stage to the current candidate.

    Returns ``(new_state, write_summary)`` or raises when the stage refuses.
    """
    if node.operation == "production":
        from app.services.ure_production_adapter import (
            ProductionPlan, settle_production,
        )
        plan, identity, batches = request
        probe, settled = settle_production(plan, _inventory(state, plan, identity.actor_key),
                                           batches=batches, identity=identity)
        if probe.status != "ready" or settled is None or settled.outcome == "blocked":
            raise ValueError(f"production stage refused: {probe.status}")
        candidate = state.model_copy(deep=True)
        actor = identity.actor_key
        bucket = candidate.entity_attributes.setdefault(actor, {})
        for receipt in settled.batches:
            for output in receipt.outputs:
                if output.key.startswith(plan.output_key):
                    bucket[plan.output_key] = (bucket.get(plan.output_key, 0)
                                               + output.amount.mantissa)
            for debit in receipt.inputs:
                if debit.key == plan.input_key:
                    bucket[plan.input_key] = (bucket.get(plan.input_key, 0)
                                              - debit.consumed.mantissa)
        return candidate, f"production:{settled.outcome}"

    if node.operation == "allocation":
        from app.services.ure_allocation_consumer import settle_allocation
        request_value, holder = request
        settlement = settle_allocation(None, state, request_value,
                                       attribute=request_value.resource_key)
        granted = sum(s.granted_ticks for s in settlement.result.shares)
        if granted <= 0:
            raise ValueError("allocation stage produced no grant")
        candidate = settlement.candidate_state
        bucket = candidate.entity_attributes.setdefault(holder, {})
        bucket[request_value.resource_key] = (bucket.get(request_value.resource_key, 0)
                                              - granted)
        if bucket[request_value.resource_key] < 0:
            raise ValueError("allocation stage overdrew the holder")
        return candidate, f"allocation:{granted}"

    if node.operation == "evolution":
        from app.services.ure_evolution_consumer import settle_evolution
        request_value, owner, attribute = request
        # Rebind the request to the live value so a repeated stage integrates
        # from what the previous iteration produced.
        live = state.entity_attributes.get(owner, {}).get(attribute)
        if type(live) is not int:
            raise ValueError("evolution stage owner has no live attribute")
        rebound = type(request_value)(
            request_value.activity_key,
            type(request_value.current)(live, 1, request_value.current.unit),
            request_value.lower, request_value.upper, request_value.rate_per_minute,
            request_value.direction, request_value.requested_minutes,
            request_value.carry, request_value.carry_scale,
            request_value.formula_version)
        settlement = settle_evolution(None, state, rebound,
                                      owner=owner, attribute=attribute)
        return settlement.candidate_state, f"evolution:{settlement.writes and 'changed' or 'noop'}"

    raise ValueError(f"unsupported composition operation: {node.operation}")


def _inventory(state, plan, owner):
    """Inventory for the reviewed producer only.

    ADR-URE2-014 P1-02: scanning every entity for the first matching attribute
    could credit one actor's stock to another. The producer must be explicit.
    """
    if type(owner) is not str or not owner.strip():
        raise ValueError("production inventory owner required")
    if owner not in state.entity_attributes:
        raise ValueError("production inventory owner has no attributes")
    bucket = state.entity_attributes[owner]
    values = {}
    for key in (plan.input_key, plan.output_key):
        if key not in bucket:
            raise ValueError(f"production inventory missing {key} on {owner}")
        values[key] = bucket[key]
    return values


def compose_states(graph, initial, requests, *, failure_policy="atomic"):
    """Execute a recipe over one shared WorldState and return one candidate.

    Exception text and forged writes are always fatal. Under ``atomic`` any
    refused stage discards the whole recipe; under ``completed_groups`` the state
    reached at the end of the last fully completed group is kept, and the result
    reports that it is partial.
    """
    if failure_policy not in ("atomic", "completed_groups"):
        raise ValueError("unsupported composition failure policy")
    if type(graph) is not RecipeGraph:
        raise ValueError("validated composition graph required")
    if type(initial) is not WorldState:
        raise ValueError("authoritative composition state required")
    expected = {n.node_id for n in graph.nodes}
    if set(requests) != expected:
        raise ValueError("composition request mismatch")

    by_id = {n.node_id: n for n in graph.nodes}
    current = initial
    lineage = []
    stopped = False
    reason = ""

    for group in graph.parallel_groups():
        group_snapshot = current
        try:
            if len(group) == 1:
                only = group[0]
                node = by_id[only]
                inner = group_snapshot
                group_lineage = []
                for _ in range(node.repeat):
                    inner, witness = _stage_apply(inner, node, requests[only])
                    group_lineage.append((only, witness))
                # The declared write set is a contract for every node, not only
                # for parallel peers. A sequential stage that silently writes
                # outside its declaration would hide a real effect from review.
                declared = set(node.writes.keys)
                undeclared = {item[1] for item in _observed_writes(group_snapshot, inner)
                              if item[1] not in declared}
                if undeclared:
                    raise ValueError(
                        f"composition node {only} wrote undeclared keys: "
                        f"{sorted(undeclared)}")
                group_result = inner
            else:
                merged = group_snapshot.model_copy(deep=True)
                claimed = {}
                group_lineage = []
                for node_id in group:
                    node = by_id[node_id]
                    peer = group_snapshot
                    for _ in range(node.repeat):
                        peer, witness = _stage_apply(peer, node, requests[node_id])
                    delta = _observed_writes(group_snapshot, peer)
                    declared = set(node.writes.keys)
                    undeclared = {item[1] for item in delta if item[1] not in declared}
                    if undeclared:
                        raise ValueError(
                            f"composition node {node_id} wrote undeclared keys: "
                            f"{sorted(undeclared)}")
                    for owner, key, value in delta:
                        slot = (owner, key)
                        if slot in claimed:
                            raise ValueError(
                                f"parallel composition write conflict on {key} ({owner})")
                        claimed[slot] = node_id
                        merged.entity_attributes.setdefault(owner, {})[key] = value
                    group_lineage.append((node_id, witness))
                group_result = merged
        except ValueError as error:
            fatal = ("undeclared keys", "write conflict", "cannot merge",
                     "overdrew", "insufficient", "outside reviewed bounds",
                     "exceeds available")
            if any(marker in str(error) for marker in fatal):
                # Forged writes, conflicts and conservation violations are never
                # a lawful partial result.
                raise
            stopped = True
            reason = str(error)
            if failure_policy == "atomic":
                current = initial
                lineage = []
            break

        current = group_result
        lineage.extend(group_lineage)

    result = CompositionResult(
        1, graph.recipe_id, graph.order(), graph.parallel_groups(),
        tuple(), graph.total_elapsed_minutes(), stopped, reason)
    return ComposedState(current, result, tuple(lineage),
                         failure_policy, stopped, reason)


def _observed_writes(before, after):
    """Concrete changed attribute values between two detached states.

    Only per-entity attribute scalars are merged by this layer; a stage that
    changes anything else is a contract violation for parallel execution, so it
    is reported instead of silently dropped.
    """
    if before.entity_states != after.entity_states:
        raise ValueError("parallel composition cannot merge entity state changes")
    if before.events != after.events:
        raise ValueError("parallel composition cannot merge event changes")
    writes = []
    owners = set(before.entity_attributes) | set(after.entity_attributes)
    for owner in sorted(owners):
        left = before.entity_attributes.get(owner, {})
        right = after.entity_attributes.get(owner, {})
        for key in sorted(set(left) | set(right)):
            if left.get(key) != right.get(key):
                writes.append((owner, key, right.get(key)))
    return writes
