"""Bounded static expansion shared by U10 review and trusted execution.

A reference is a structural macro, never a second runtime or authority. Its
incoming edges enter every child root and its outgoing edges leave every child
leaf. Leaf identities, internal branch identities and shared interval sources
are namespaced. The outer recipe owns the execution budget.
"""
from __future__ import annotations

from dataclasses import dataclass

MAX_EXPANDED_NODES = 32
MAX_EXPANSION_DEPTH = 3


class ExpansionError(ValueError):
    """A referenced recipe cannot be expanded into a legal graph."""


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
class ExpandedBranch:
    branch_id: str
    source_node_id: str
    fact: str
    operator: str
    threshold: int | None
    enum_value: str | None
    when_true: tuple[str, ...]
    when_false: tuple[str, ...]


@dataclass(frozen=True)
class ExpandedRecipe:
    recipe_id: str
    nodes: tuple[ExpandedNode, ...]
    edges: tuple[tuple[str, str], ...]
    max_total_minutes: int
    branches: tuple[ExpandedBranch, ...] = ()
    references: tuple = ()


def _namespace(prefix, node_id):
    return f"{prefix}.{node_id}" if prefix else node_id


def _boundary(nodes, edges):
    ids = {n.node_id for n in nodes}
    roots = tuple(sorted(ids - {b for _, b in edges}))
    leaves = tuple(sorted(ids - {a for a, _ in edges}))
    _require(bool(roots) and bool(leaves), "composition expansion cycle rejected")
    return roots, leaves


def _graph(expanded):
    from app.services.ure_composition import (
        COMPOSITION_VERSION, RecipeGraph, RecipeNode, StageWrites,
    )
    from app.services.ure_composition_branch import (
        BranchOn, BranchPlan, validate_branches,
    )
    graph = RecipeGraph(
        COMPOSITION_VERSION, expanded.recipe_id,
        tuple(RecipeNode(n.node_id, n.operation, n.minutes, StageWrites(n.writes),
                         n.repeat, n.time_mode, n.interval_source_node_id)
              for n in expanded.nodes),
        expanded.edges, expanded.max_total_minutes)
    graph.order()
    graph.validate_time_model()
    plans = tuple(BranchPlan(
        b.branch_id, BranchOn(b.source_node_id, b.fact, b.operator,
                              b.threshold if b.threshold is not None else 0,
                              enum_value=b.enum_value),
        b.when_true, b.when_false) for b in expanded.branches)
    validate_branches(graph, plans)
    graph.parallel_groups(plans)
    # Validate the same implicit branch dependencies execution will add.
    edges = tuple(dict.fromkeys((*graph.edges, *(
        (b.source_node_id, target) for b in expanded.branches
        for target in (*b.when_true, *b.when_false)))))
    if edges != graph.edges:
        graph = RecipeGraph(graph.version, graph.recipe_id, graph.nodes,
                            edges, graph.max_total_minutes)
        graph.parallel_groups(plans)
    return graph


def expand_recipe(recipe, recipes, *, prefix="", depth=0, stack=()):
    """Flatten references from a complete mapping of reviewed action ids.

    Reference wrappers are structural only. Repetition and shared intervals
    belong to concrete family nodes; ambiguous wrapper modifiers are rejected
    instead of silently changing their meaning.
    """
    _require(depth <= MAX_EXPANSION_DEPTH, "composition expansion depth exceeded")
    recipe_id = recipe.recipe_id
    _require(recipe_id not in stack, "composition expansion cycle rejected")
    stack = (*stack, recipe_id)
    nodes, edges, branches, references = [], [], [], []
    boundaries = {}
    for node in recipe.nodes:
        ident = _namespace(prefix, node.node_id)
        bound_id = getattr(node, "rule_id", None) or node.node_id
        if node.operation == "recipe":
            _require(bound_id in recipes,
                     "composition reference names an unknown recipe")
            _require(node.repeat == 1 and getattr(node, "time_mode", None) is None
                     and getattr(node, "interval_source_node_id", None) is None,
                     "composition reference wrapper cannot repeat or own an interval")
            child = recipes[bound_id]
            _require(child.version == 2, "composition references require a v2 recipe")
            expanded = expand_recipe(child, recipes, prefix=ident,
                                     depth=depth + 1, stack=stack)
            nodes.extend(expanded.nodes)
            edges.extend(expanded.edges)
            branches.extend(expanded.branches)
            references.append((ident, bound_id, child))
            references.extend(expanded.references)
            boundaries[node.node_id] = _boundary(expanded.nodes, expanded.edges)
            if node.writes:
                _require(set(node.writes) == {k for n in expanded.nodes for k in n.writes},
                         "composition reference write declaration differs from its leaves")
        else:
            source = getattr(node, "interval_source_node_id", None)
            nodes.append(ExpandedNode(
                ident, node.operation, bound_id, node.minutes, tuple(node.writes),
                node.repeat, getattr(node, "time_mode", None),
                _namespace(prefix, source) if source else None))
            boundaries[node.node_id] = ((ident,), (ident,))
        _require(len(nodes) <= MAX_EXPANDED_NODES,
                 "composition expansion exceeds the node ceiling")
    for a, b in recipe.edges:
        _require(a in boundaries and b in boundaries,
                 "composition edge references unknown node")
        edges.extend((leaf, root) for leaf in boundaries[a][1]
                     for root in boundaries[b][0])
    for b in getattr(recipe, "branches", ()):
        source = boundaries.get(b.source_node_id)
        _require(source is not None and
                 source == ((_namespace(prefix, b.source_node_id),),
                            (_namespace(prefix, b.source_node_id),)),
                 "composition branch source must be a concrete family node")
        def targets(items):
            _require(all(i in boundaries for i in items),
                     "composition branch successor does not exist")
            return tuple(root for i in items for root in boundaries[i][0])
        branches.append(ExpandedBranch(
            _namespace(prefix, b.branch_id), source[0][0], b.fact, b.operator,
            b.threshold, b.enum_value, targets(b.when_true), targets(b.when_false)))
    _require(len({n.node_id for n in nodes}) == len(nodes),
             "composition expansion produced duplicate ids")
    _require(len(branches) <= 16, "composition expansion exceeds branch ceiling")
    result = ExpandedRecipe(
        _namespace(prefix, recipe_id), tuple(nodes), tuple(dict.fromkeys(edges)),
        recipe.max_total_minutes, tuple(branches), tuple(references))
    _graph(result)
    return result


def expand_for_package(spec, package):
    """Return one identical representation for F5 review and F2/F3 replay."""
    if not any(node.operation == "recipe" for node in spec.nodes):
        return spec
    from app.services.rule_engine import ReviewedCompositionActionRule
    recipes = {key: rule.reviewed_composition
               for key, rule in package.actions.items()
               if isinstance(rule, ReviewedCompositionActionRule)}
    return expand_recipe(spec, recipes)


def validate_recipe_reference_graph(spec):
    for node in spec.nodes:
        _require(node.operation in ("production", "allocation", "evolution",
                                    "contest", "progress", "check", "recipe"),
                 "unsupported composition node operation")
    return True
