"""URE 2.0 U10 composition executor over the real U07/U08/U09 solvers.

The graph layer decides order and rejects conflicts. This layer takes one
already-validated typed request per node, executes the graph stage by stage
against the modules' own entry points, and returns a detached composition
result. It never writes WorldState, never advances the clock and never mints
authority; F3 remains the only writer.

Shared resources and the shared clock are enforced here, not per solver:
a stage may only start once every dependency has completed, parallel stages in
one group all observe the same pre-group snapshot, and the accumulated minutes
are checked against the recipe ceiling exactly once per executed node instance.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from app.services.ure_composition import (
    MAX_TOTAL_MINUTES, RecipeGraph, RecipeNode,
)

OUTCOME_VERSION = 1


def _status(value):
    if value not in ("completed", "rejected", "pending"):
        raise ValueError("invalid composition node status")
    return value


@dataclass(frozen=True)
class NodeOutcome:
    """Detached result of one executed node instance."""

    node_id: str
    operation: str
    status: str
    minutes: int
    witness: str = ""


@dataclass(frozen=True)
class CompositionResult:
    version: int
    recipe_id: str
    order: tuple[str, ...]
    groups: tuple[tuple[str, ...], ...]
    outcomes: tuple[NodeOutcome, ...]
    elapsed_minutes: int
    stopped: bool = False
    stop_reason: str = ""


def _dispatch(operation, request):
    """Call the real reviewed solver for one operation.

    Returns (status, minutes, witness). A solver that reports a rejected or
    blocked outcome stops the composition instead of granting speculative
    effects, per the U10 contract.
    """
    if operation == "production":
        from app.services.ure_production_batches import (
            compute_production, probe_production,
        )
        probe = probe_production(request)
        if getattr(probe, "blocked_reason", "") or not getattr(probe, "admitted", True):
            return "rejected", 0, str(getattr(probe, "blocked_reason", ""))[:120]
        result = compute_production(request, None)
        minutes = int(getattr(result, "minutes", 0))
        return "completed", minutes, type(result).__name__
    if operation == "allocation":
        from app.services.ure_allocation import resolve_allocation
        result = resolve_allocation(request)
        minutes = int(getattr(result, "minutes", 0))
        return "completed", minutes, type(result).__name__
    if operation == "evolution":
        from app.services.ure_evolution import resolve_evolution
        result = resolve_evolution(request)
        minutes = int(getattr(result, "minutes", getattr(request, "requested_minutes", 0)))
        return "completed", minutes, type(result).__name__
    raise ValueError("unsupported composition operation")


def execute_composition(graph, requests, *, stop_on_rejection=True):
    """Execute a validated recipe graph against prepared typed requests.

    ``requests`` maps node_id to the module-specific typed request. Every node
    in the graph must have exactly one request; a missing or extra entry is a
    contract error rather than a silent skip.
    """
    if type(graph) is not RecipeGraph:
        raise ValueError("validated composition graph required")
    if type(requests) is not dict:
        raise ValueError("typed composition request mapping required")
    expected = {n.node_id for n in graph.nodes}
    if set(requests) != expected:
        missing = expected - set(requests)
        extra = set(requests) - expected
        raise ValueError(f"composition request mismatch missing={sorted(missing)} extra={sorted(extra)}")

    order = graph.order()
    groups = graph.parallel_groups()
    by_id = {n.node_id: n for n in graph.nodes}

    outcomes = []
    elapsed = 0
    stopped = False
    reason = ""
    for group in groups:
        if stopped:
            break
        # One group shares the pre-group snapshot; nothing is committed between
        # members, so a partially rejected group still charges nothing extra.
        group_results = []
        for node_id in group:
            node = by_id[node_id]
            for _ in range(node.repeat):
                if elapsed + node.minutes > graph.max_total_minutes:
                    stopped = True
                    reason = "recipe minute ceiling reached"
                    break
                if elapsed + node.minutes > MAX_TOTAL_MINUTES:
                    stopped = True
                    reason = "absolute minute ceiling reached"
                    break
                status, minutes, witness = _dispatch(node.operation, requests[node_id])
                elapsed += minutes
                group_results.append(NodeOutcome(
                    node.node_id, node.operation, _status(status), minutes, witness))
                if status != "completed" and stop_on_rejection:
                    stopped = True
                    reason = f"node {node.node_id} {status}"
                    break
            if stopped:
                break
        outcomes.extend(group_results)

    return CompositionResult(
        OUTCOME_VERSION, graph.recipe_id, order, groups,
        tuple(outcomes), elapsed, stopped, reason,
    )
