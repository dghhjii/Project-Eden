"""URE2-U11 bounded graph admission, bound only to live reviewed capabilities."""
from __future__ import annotations
from dataclasses import dataclass
from hashlib import sha256
import json

from app.services.ure_composition import COMPOSITION_VERSION, RecipeGraph, RecipeNode, StageWrites
from app.services.ure_recipe_capabilities import RegisteredRecipeCapability

PROPOSAL_VERSION = 2
MAX_PROPOSAL_NODES = 12
MAX_PROPOSAL_EDGES = 24
MAX_PROPOSAL_TOTAL_MINUTES = 720
MAX_CACHE_ENTRIES = 64
ALLOWED_KEYS = frozenset({"version", "recipe_id", "nodes", "edges"})
NODE_KEYS = frozenset({"node_id", "capability_id", "repeat"})


class ProposalRejected(ValueError):
    """Malformed or unregistered proposal; never a business refusal."""


@dataclass(frozen=True)
class RecipeCapabilityBinding:
    node_id: str
    capability: RegisteredRecipeCapability


@dataclass(frozen=True)
class AdmittedRecipe:
    graph: RecipeGraph
    structure_digest: str
    source: str
    bindings: tuple[RecipeCapabilityBinding, ...]


def _exact_keys(mapping, allowed, what):
    if type(mapping) is not dict or any(type(key) is not str for key in mapping):
        raise ProposalRejected(f"{what} must be an object")
    extra = set(mapping) - allowed
    if extra:
        raise ProposalRejected(f"{what} has unsupported keys: {sorted(extra)}")
    required = (NODE_KEYS - {"repeat"}) if what == "node" else (ALLOWED_KEYS - {"edges"})
    missing = required - set(mapping)
    if missing:
        raise ProposalRejected(f"{what} is missing keys: {sorted(missing)}")


def _structure_digest(graph, bindings):
    by_node = {item.node_id: item.capability for item in bindings}
    payload = {
        "version": PROPOSAL_VERSION,
        "composition_version": graph.version,
        "recipe_id": graph.recipe_id,
        "nodes": [{
            "node_id": node.node_id,
            "capability_id": by_node[node.node_id].capability_id,
            "fingerprint": by_node[node.node_id].fingerprint,
            "operation": node.operation,
            "minutes": node.minutes,
            "writes": list(node.writes.keys),
            "repeat": node.repeat,
            "time_mode": node.time_mode,
        } for node in graph.nodes],
        "edges": [list(edge) for edge in graph.edges],
        "max_total_minutes": graph.max_total_minutes,
    }
    return sha256(json.dumps(payload, sort_keys=True, separators=(",", ":"),
                             ensure_ascii=True).encode("ascii")).hexdigest()


def admit_recipe_proposal(payload, *, source, registered_capabilities):
    """Model controls graph topology only; all operation semantics come from the catalog."""
    if type(source) is not str or not source.strip():
        raise ProposalRejected("proposal source required")
    _exact_keys(payload, ALLOWED_KEYS, "recipe")
    if type(payload.get("version")) is not int or payload["version"] != PROPOSAL_VERSION:
        raise ProposalRejected("unsupported proposal version")
    if (type(registered_capabilities) is not dict or not registered_capabilities
            or any(type(cap) is not RegisteredRecipeCapability or key != cap.capability_id
                   for key, cap in registered_capabilities.items())):
        raise ProposalRejected("live registered recipe capabilities required")
    def valid_id(value):
        return (type(value) is str and 1 <= len(value) <= 64 and value.isascii()
                and all(c.isalnum() or c in "_-" for c in value))
    if not valid_id(payload.get("recipe_id")):
        raise ProposalRejected("invalid recipe identity")
    raw_nodes = payload.get("nodes")
    if type(raw_nodes) is not list or not 2 <= len(raw_nodes) <= MAX_PROPOSAL_NODES:
        raise ProposalRejected("proposal node list out of bounds")
    nodes, bindings = [], []
    for raw in raw_nodes:
        _exact_keys(raw, NODE_KEYS, "node")
        if not valid_id(raw.get("node_id")):
            raise ProposalRejected("invalid node identity")
        capability_id = raw.get("capability_id")
        if type(capability_id) is not str:
            raise ProposalRejected("node capability id must be a string")
        capability = registered_capabilities.get(capability_id)
        if capability is None:
            raise ProposalRejected(f"unregistered recipe capability: {capability_id!r}")
        repeat = raw.get("repeat", 1)
        if type(repeat) is not int or not 1 <= repeat <= capability.max_repeat:
            raise ProposalRejected("node repeat exceeds the reviewed capability limit")
        try:
            node = RecipeNode(
                raw["node_id"], capability.operation, capability.minutes,
                # Write permissions are a set, not an execution sequence.
                # Normalize at U11 admission before hashing the graph.
                StageWrites(tuple(sorted(capability.writes))), repeat, time_mode=capability.time_mode,
            )
        except (ValueError, KeyError, TypeError) as error:
            raise ProposalRejected(f"invalid node: {error}") from error
        nodes.append(node)
        bindings.append(RecipeCapabilityBinding(node.node_id, capability))
    raw_edges = payload.get("edges", [])
    if type(raw_edges) is not list or len(raw_edges) > MAX_PROPOSAL_EDGES:
        raise ProposalRejected("proposal edges are out of bounds")
    edges = []
    for edge in raw_edges:
        if type(edge) is not list or len(edge) != 2:
            raise ProposalRejected("each edge must be a two-element list")
        edges.append((edge[0], edge[1]))
    try:
        graph = RecipeGraph(COMPOSITION_VERSION, payload["recipe_id"], tuple(nodes),
                            tuple(edges), MAX_PROPOSAL_TOTAL_MINUTES)
        graph.order()
        groups = graph.parallel_groups()
        graph.validate_time_model()
        by_id = {node.node_id: node for node in nodes}
        elapsed = sum(max((by_id[node_id].total_minutes for node_id in group), default=0)
                      for group in groups)
        if elapsed > MAX_PROPOSAL_TOTAL_MINUTES:
            raise ValueError("proposal exceeds the bounded elapsed-time budget")
    except (ValueError, KeyError, TypeError) as error:
        raise ProposalRejected(f"invalid recipe graph: {error}") from error
    bindings = tuple(bindings)
    return AdmittedRecipe(graph, _structure_digest(graph, bindings), source.strip(), bindings)


class RecipeStructureCache:
    """Bounded cache of structure only; it stores no outcome, permission or authority."""
    def __init__(self, limit=MAX_CACHE_ENTRIES):
        if type(limit) is not int or not 1 <= limit <= MAX_CACHE_ENTRIES:
            raise ValueError("invalid cache limit")
        self._limit = limit
        self._entries = {}

    def put(self, admitted):
        if type(admitted) is not AdmittedRecipe:
            raise ValueError("admitted recipe required")
        if len(self._entries) >= self._limit:
            self._entries.pop(next(iter(self._entries)), None)
        self._entries[admitted.structure_digest] = admitted

    def get(self, digest):
        if type(digest) is not str:
            raise ValueError("invalid structure digest")
        return self._entries.get(digest)

    def __len__(self):
        return len(self._entries)
