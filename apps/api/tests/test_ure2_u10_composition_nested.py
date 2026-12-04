"""URE 2.0 U10: bounded static expansion of reviewed recipe references.

A recipe may reuse another reviewed recipe as one node. It is expanded before
execution into flat nodes with deterministic namespaced ids; there is no runtime
recursion, eval or generated code. Cycles, unknown references, depth>3 and an
expanded graph >32 nodes are rejected.
"""
import pytest

from app.services.rule_engine import (
    CompositionSpecV2, ReviewedCompositionActionRule, RulePackage,
)
from app.services.ure_composition_expand import ExpansionError, expand_recipe


def _spec(recipe_id, nodes, edges=()):
    return CompositionSpecV2.model_validate({
        "version": 2, "recipe_id": recipe_id, "nodes": nodes,
        "edges": [list(edge) for edge in edges], "max_total_minutes": 720})


def _rule():
    return {
        "label": "Train", "minutes": 1,
        "reviewed_evolution": {
            "version": 1, "owner_key": "character:lyra", "attribute": "skill",
            "unit": "point", "lower_ticks": 0, "upper_ticks": 1000,
            "rate_ticks_per_minute": 1, "direction": "increase"},
    }


def test_a_reference_is_expanded_with_namespaced_ids():
    child = _spec("child", [
        {"node_id": "work", "rule_id": "train", "operation": "evolution",
         "minutes": 1, "writes": ["skill"]}])
    parent = _spec("parent", [
        {"node_id": "sub", "rule_id": "child", "operation": "recipe",
         "minutes": 1, "writes": ["skill"]}])
    expanded = expand_recipe(parent, {"child": child})
    assert [node.node_id for node in expanded.nodes] == ["sub.work"]
    assert expanded.nodes[0].rule_id == "train"


def test_a_reference_cycle_is_rejected():
    a = _spec("a", [{"node_id": "x", "rule_id": "b", "operation": "recipe",
                     "minutes": 1}])
    b = _spec("b", [{"node_id": "y", "rule_id": "a", "operation": "recipe",
                     "minutes": 1}])
    with pytest.raises(ExpansionError, match="cycle"):
        expand_recipe(a, {"a": a, "b": b})


def test_expansion_depth_is_bounded():
    leaf = _spec("leaf", [{"node_id": "t", "rule_id": "train",
                           "operation": "evolution", "minutes": 1,
                           "writes": ["skill"]}])
    r1 = _spec("r1", [{"node_id": "s", "rule_id": "leaf", "operation": "recipe",
                       "minutes": 1}])
    r2 = _spec("r2", [{"node_id": "s", "rule_id": "r1", "operation": "recipe",
                       "minutes": 1}])
    r3 = _spec("r3", [{"node_id": "s", "rule_id": "r2", "operation": "recipe",
                       "minutes": 1}])
    r4 = _spec("r4", [{"node_id": "s", "rule_id": "r3", "operation": "recipe",
                       "minutes": 1}])
    with pytest.raises(ExpansionError, match="depth"):
        expand_recipe(r4, {"leaf": leaf, "r1": r1, "r2": r2, "r3": r3})


def test_expanded_node_ceiling_is_enforced():
    child = _spec("child", [
        {"node_id": f"t{i}", "rule_id": "train", "operation": "evolution",
         "minutes": 1, "writes": ["skill"]} for i in range(20)],
        edges=[(f"t{i-1}", f"t{i}") for i in range(1, 20)])
    parent = _spec("parent", [
        {"node_id": "a", "rule_id": "child", "operation": "recipe", "minutes": 1},
        {"node_id": "b", "rule_id": "child", "operation": "recipe", "minutes": 1},
    ])
    with pytest.raises(ExpansionError, match="node ceiling"):
        expand_recipe(parent, {"child": child})


def test_a_reference_node_package_loads_without_expanding_yet():
    # The package accepts a v2 recipe with a reference node; expansion happens at
    # execution, so load-time graph checks must not reject the unsupported op.
    package = RulePackage.model_validate({
        "version": 1,
        "attributes": {"skill": {"label": "skill", "kind": "integer",
                                 "default": 10, "minimum": 0, "maximum": 1000,
                                 "unit": "point"}},
        "actions": {
            "train": _rule(),
            "child": {"label": "Child", "minutes": 1, "reviewed_composition": {
                "version": 2, "recipe_id": "child",
                "nodes": [{"node_id": "t", "rule_id": "train",
                           "operation": "evolution", "minutes": 1,
                           "writes": ["skill"]}],
                "edges": [], "max_total_minutes": 60}},
            "parent": {"label": "Parent", "minutes": 1, "reviewed_composition": {
                "version": 2, "recipe_id": "parent",
                "nodes": [{"node_id": "sub", "rule_id": "child",
                           "operation": "recipe", "minutes": 1}],
                "edges": [], "max_total_minutes": 60}},
        },
    })
    assert isinstance(package.actions["parent"], ReviewedCompositionActionRule)
