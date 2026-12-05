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


def test_nested_review_binds_transitive_leaf_and_executes_real_settlement():
    from app.schemas import WorldState
    from app.services.ure_composition_review import (
        CompositionReviewPlan, CompositionReviewRecord,
        install_composition_review_record, normalize_recipe_entry,
        CompositionReviewRequired, reviewed_recipe_entry,
    )
    from app.services.ure_composition_trusted import settle_reviewed_composition
    from app.services.world_profile import resolve_world_profile
    from app.domain.world_review import digest_text
    from test_ure2_u10_repair_closures import _mechanics_world

    def mutate(mechanics):
        mechanics["attributes"]["skill"] = {
            "label": "Skill", "kind": "integer", "default": 10,
            "minimum": 0, "maximum": 1000, "unit": "point"}
        actions = mechanics["actions"]
        actions["train"] = _rule()
        def leaf(node_id):
            return {"node_id": node_id, "rule_id": "train",
                    "operation": "evolution", "minutes": 1, "writes": ["skill"]}
        def ref(node_id, rule_id):
            return {"node_id": node_id, "rule_id": rule_id,
                    "operation": "recipe", "minutes": 1}
        def plan(recipe_id, nodes, edges):
            return {"label": recipe_id, "minutes": 4,
                    "reviewed_composition": {
                        "version": 2, "recipe_id": recipe_id,
                        "nodes": nodes, "edges": edges, "max_total_minutes": 60}}
        actions["child"] = plan("child", [leaf("one"), leaf("two")],
                                [["one", "two"]])
        actions["middle"] = plan("middle", [ref("inner", "child")], [])
        actions["parent"] = plan("parent", [
            leaf("before"), ref("sub", "middle"), leaf("after")],
            [["before", "sub"], ["sub", "after"]])

    world = _mechanics_world(mutate)
    entry = normalize_recipe_entry(world, "parent", source_revision="")
    assert [b.node_id for b in entry.bindings] == [
        "before", "sub.inner.one", "sub.inner.two", "after"]
    install_composition_review_record(world, CompositionReviewRecord(
        version=1, plan=CompositionReviewPlan(
            version=1, source_revision=digest_text("src"), recipes=[entry]),
        status="optimal"))
    state = WorldState(schema_version=17,
                       entity_attributes={"character:lyra": {"skill": 10}})
    package = resolve_world_profile(world.world_bible).rule_package
    settlement = settle_reviewed_composition(
        world, package, state, "parent", actor_key="character:lyra",
        replay_scope=("saved", "s1"), attempt_id="nested-test")
    assert settlement.accepted and settlement.status == "completed"
    assert settlement.elapsed_minutes == 4
    assert settlement.candidate_state.entity_attributes["character:lyra"]["skill"] == 14
    assert [r.node_id for r in settlement.composed.receipts] == [
        "before", "sub.inner.one", "sub.inner.two", "after"]
    changed = world.model_copy(deep=True)
    changed.world_bible.mechanics["actions"]["train"]["reviewed_evolution"][
        "rate_ticks_per_minute"] = 2
    with pytest.raises(CompositionReviewRequired):
        reviewed_recipe_entry(changed, "parent")


def test_nested_branch_sources_and_alternative_targets_are_namespaced():
    child = CompositionSpecV2.model_validate({
        "version": 2, "recipe_id": "child-with-branch",
        "nodes": [
            {"node_id": "source", "rule_id": "train",
             "operation": "evolution", "minutes": 1, "writes": ["source"]},
            {"node_id": "success", "rule_id": "train",
             "operation": "evolution", "minutes": 1, "writes": ["result"]},
            {"node_id": "failure", "rule_id": "train",
             "operation": "evolution", "minutes": 1, "writes": ["result"]},
        ],
        "edges": [["source", "success"], ["source", "failure"]],
        "branches": [{
            "branch_id": "choose", "source_node_id": "source",
            "fact": "minutes", "operator": "ge", "threshold": 1,
            "when_true": ["success"], "when_false": ["failure"],
        }],
        "max_total_minutes": 3,
    })
    parent = _spec("parent-with-branch", [{
        "node_id": "sub", "rule_id": "child",
        "operation": "recipe", "minutes": 1,
        "writes": ["source", "result"],
    }])
    expanded = expand_recipe(parent, {"child": child})
    assert len(expanded.branches) == 1
    branch = expanded.branches[0]
    assert branch.branch_id == "sub.choose"
    assert branch.source_node_id == "sub.source"
    assert branch.when_true == ("sub.success",)
    assert branch.when_false == ("sub.failure",)


def test_reference_wrapper_cannot_smuggle_ignored_time_or_repetition():
    child = _spec("child", [{
        "node_id": "work", "rule_id": "train", "operation": "evolution",
        "minutes": 1, "writes": ["skill"]}])
    parent = _spec("parent", [{
        "node_id": "sub", "rule_id": "child", "operation": "recipe",
        "minutes": 2, "repeat": 2, "writes": ["skill"]}])
    with pytest.raises(ExpansionError, match="cannot own time, repeat"):
        expand_recipe(parent, {"child": child})
