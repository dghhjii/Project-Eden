"""URE 2.0 U11: bounded AI recipe proposal admission.

A model may *propose* a composition recipe; it never executes one. This module
turns a structured proposal into a validated RecipeGraph, or rejects it. It
holds no authority, writes no state, and calls no provider.

Contract (docs/URE_2_ARCHITECTURE.md U11): the proposal is a versioned recipe
over registered capabilities, not narration and not unrestricted execution.
Backend ids and parameters are validated against the approved definitions, and
an unknown mechanism suggests review rather than an invented capability. The
normalised structure may be cached, but eligibility, stale references, budgets
and the snapshot must be rechecked on every invocation, and a cached entry must
never carry an outcome or a permanent authorisation.
"""
from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
import json

from app.services.ure_composition import (
    COMPOSITION_VERSION, MAX_NODES, RecipeGraph, RecipeNode, StageWrites,
)

PROPOSAL_VERSION = 1
MAX_CACHE_ENTRIES = 64
# Operations a *model* proposal may name. U05 contest and U06 progress are
# reviewed composition nodes, but a model must never be able to trigger a
# contest or a progress settlement through a proposal, so they stay out of this
# set and are reachable only from local reviewed configuration.
OPERATIONS = ("production", "allocation", "evolution")
ALLOWED_KEYS = frozenset({
    "version", "recipe_id", "nodes", "edges", "max_total_minutes",
})
NODE_KEYS = frozenset({"node_id", "operation", "minutes", "writes", "repeat"})


class ProposalRejected(ValueError):
    """A proposal the backend refuses. Never a silent downgrade."""


@dataclass(frozen=True)
class AdmittedRecipe:
    """A proposal that passed every structural and authority check."""

    graph: RecipeGraph
    structure_digest: str
    source: str


def _exact_keys(mapping, allowed, what):
    if type(mapping) is not dict:
        raise ProposalRejected(f"{what} must be an object")
    extra = set(mapping) - allowed
    if extra:
        raise ProposalRejected(f"{what} has unsupported keys: {sorted(extra)}")
    required = NODE_KEYS - {"repeat"} if what == "node" else ALLOWED_KEYS - {"edges"}
    missing = required - set(mapping)
    if missing:
        raise ProposalRejected(f"{what} is missing keys: {sorted(missing)}")


def _structure_digest(graph):
    payload = {
        "version": graph.version,
        "recipe_id": graph.recipe_id,
        "nodes": [
            {"node_id": n.node_id, "operation": n.operation,
             "minutes": n.minutes, "writes": list(n.writes.keys),
             "repeat": n.repeat}
            for n in graph.nodes
        ],
        "edges": [list(e) for e in graph.edges],
        "max_total_minutes": graph.max_total_minutes,
    }
    return sha256(json.dumps(payload, sort_keys=True, separators=(",", ":"),
                             ensure_ascii=True).encode("ascii")).hexdigest()


def admit_recipe_proposal(payload, *, source, registered_operations=OPERATIONS):
    """Validate one structured recipe proposal, or raise ProposalRejected.

    ``source`` names who produced it ("jev", "player", "author"). No branch
    here executes anything; admission is structural plus capability membership.
    """
    if type(source) is not str or not source.strip():
        raise ProposalRejected("proposal source required")
    _exact_keys(payload, ALLOWED_KEYS, "recipe")
    if payload.get("version") != PROPOSAL_VERSION:
        raise ProposalRejected("unsupported proposal version")
    nodes_raw = payload.get("nodes")
    if type(nodes_raw) is not list or not 1 <= len(nodes_raw) <= MAX_NODES:
        raise ProposalRejected("proposal node list out of bounds")

    nodes = []
    for raw in nodes_raw:
        _exact_keys(raw, NODE_KEYS, "node")
        operation = raw.get("operation")
        if operation not in registered_operations:
            # Unknown mechanism suggests review; it never becomes a capability.
            raise ProposalRejected(f"unregistered composition operation: {operation!r}")
        writes = raw.get("writes")
        if type(writes) is not list:
            raise ProposalRejected("node writes must be a list")
        if any(type(key) is not str for key in writes):
            raise ProposalRejected("node write keys must be strings")
        try:
            nodes.append(RecipeNode(
                raw["node_id"], operation, raw["minutes"],
                StageWrites(tuple(writes)), raw.get("repeat", 1),
            ))
        except (ValueError, KeyError, TypeError) as error:
            raise ProposalRejected(f"invalid node: {error}") from error

    edges_raw = payload.get("edges", [])
    if type(edges_raw) is not list:
        raise ProposalRejected("proposal edges must be a list")
    edges = []
    for edge in edges_raw:
        if type(edge) is not list or len(edge) != 2:
            raise ProposalRejected("each edge must be a two-element list")
        edges.append((edge[0], edge[1]))

    try:
        graph = RecipeGraph(
            COMPOSITION_VERSION, payload["recipe_id"], tuple(nodes),
            tuple(edges), payload.get("max_total_minutes", 720),
        )
        graph.order()
        graph.parallel_groups()
    except (ValueError, KeyError, TypeError) as error:
        raise ProposalRejected(f"invalid recipe graph: {error}") from error

    return AdmittedRecipe(graph, _structure_digest(graph), source.strip())


class RecipeStructureCache:
    """Bounded cache of *validated structure only*.

    Deliberately stores no outcome, no eligibility decision and no authorisation.
    Callers must re-admit (or at least revalidate) before every execution, which
    is why this cache can only short-circuit parsing, never permission.
    """

    def __init__(self, limit=MAX_CACHE_ENTRIES):
        if type(limit) is not int or not 1 <= limit <= MAX_CACHE_ENTRIES:
            raise ValueError("invalid cache limit")
        self._limit = limit
        self._entries: dict[str, AdmittedRecipe] = {}

    def put(self, admitted):
        if type(admitted) is not AdmittedRecipe:
            raise ValueError("admitted recipe required")
        if len(self._entries) >= self._limit:
            oldest = next(iter(self._entries))
            self._entries.pop(oldest, None)
        self._entries[admitted.structure_digest] = admitted

    def get(self, digest):
        if type(digest) is not str:
            raise ValueError("invalid structure digest")
        return self._entries.get(digest)

    def __len__(self):
        return len(self._entries)
