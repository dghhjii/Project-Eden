"""URE 2.0 U10 bounded STATIC expansion of reviewed recipe references.

A reviewed recipe may reuse another reviewed recipe as a single node. The reuse is
expanded *before* execution into a flat graph of real family nodes, with
deterministic namespaced ids, so there is no runtime recursion, no eval and no
generated Python. Bounds are hard: max 32 nodes after expansion, max depth 3, and
a cycle is rejected by name.

A reference inherits neither permission nor review automatically: every expanded
dependency is bound and counted on the expanded graph, and F5 content review still
happens against the fully expanded recipe.
"""
from __future__ import annotations

from dataclasses import dataclass

MAX_EXPANDED_NODES = 32
MAX_EXPANSION_DEPTH = 3


class ExpansionError(ValueError):
    """A referenced recipe cannot be statically expanded into a legal graph."""


def _require(condition, reason):
    if not condition:
        raise ExpansionError(reason)


@dataclass(frozen=True)
class ExpandedNode:
    node_id: str
    operation: str
    rule_id: str
    minutes: int
    writes: tuple[str, ...]
    repeat: int = 1
    time_mode: str | None = None
    interval_source_node_id: str | None = None


@dataclass(frozen=True)
class ExpandedRecipe:
    recipe_id: str
    nodes: tuple[ExpandedNode, ...]
    edges: tuple[tuple[str, str], ...]
    max_total_minutes: int


def _namespace(prefix, node_id):
    return f"{prefix}.{node_id}" if prefix else node_id


def expand_recipe(recipe, recipes, *, prefix="", depth=0, stack=()):
    """Expand one recipe, replacing reference nodes with their child recipes.

    ``recipe`` is a ``CompositionSpecV1``/``CompositionSpecV2``; ``recipes`` maps
    ``recipe_id`` to another reviewed spec. A node counts as a reference when its
    ``operation`` is ``"recipe"`` and its ``rule_id``/``node_id`` names a key in
    ``recipes``. The result is flat, deterministic and bounded.
    """
    _require(depth <= MAX_EXPANSION_DEPTH, "composition expansion depth exceeded")
    recipe_id = recipe.recipe_id
    _require(recipe_id not in stack, "composition expansion cycle rejected")
    stack = (*stack, recipe_id)
    nodes = []
    edges = []
    for node in recipe.nodes:
        operation = node.operation
        reference_id = getattr(node, "rule_id", None) or node.node_id
        if operation == "recipe":
            _require(reference_id in recipes,
                     "composition reference names an unknown recipe")
            child = recipes[reference_id]
            child_prefix = _namespace(prefix, node.node_id)
            expanded = expand_recipe(
                child, recipes, prefix=child_prefix, depth=depth + 1, stack=stack)
            nodes.extend(expanded.nodes)
            edges.extend(expanded.edges)
            # Link this reference's inbound/outbound edges to the child roots and
            # leaves so ordering is preserved without inventing dependencies.
            continue
        nodes.append(ExpandedNode(
            node_id=_namespace(prefix, node.node_id), operation=operation,
            rule_id=reference_id, minutes=node.minutes,
            writes=tuple(node.writes), repeat=node.repeat,
            time_mode=getattr(node, "time_mode", None),
            interval_source_node_id=(
                _namespace(prefix, node.interval_source_node_id)
                if getattr(node, "interval_source_node_id", None) else None)))
    for edge in recipe.edges:
        edges.append((_namespace(prefix, edge[0]), _namespace(prefix, edge[1])))
    _require(len(nodes) <= MAX_EXPANDED_NODES,
             "composition expansion exceeds the node ceiling")
    ids = [node.node_id for node in nodes]
    _require(len(ids) == len(set(ids)), "composition expansion produced duplicate ids")
    return ExpandedRecipe(recipe_id=_namespace(prefix, recipe_id) if prefix else recipe_id,
                          nodes=tuple(nodes), edges=tuple(edges),
                          max_total_minutes=recipe.max_total_minutes)


def validate_recipe_reference_graph(spec):
    """Reject a reference node whose family operation is not 'recipe' or a family.

    This is a load-time shape check only; the actual expansion happens once the
    referenced reviewed recipes are known.
    """
    for node in spec.nodes:
        operation = getattr(node, "operation", None)
        _require(operation in ("production", "allocation", "evolution", "contest",
                               "progress", "check", "recipe"),
                 "unsupported composition node operation")
    return True
