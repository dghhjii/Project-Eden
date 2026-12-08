"""URE 2.0 U10 composition rule: one player action settles a whole recipe.

ADR-URE2-013 R01. The reviewed rule names its stages, and each stage delegates to
a sibling reviewed rule (allocation, evolution) rather than restating arithmetic.
"""
import pytest

from app.services.rule_engine import (
    RulePackage, ReviewedCompositionActionRule,
)


def package(*, composition=None, extra_actions=None):
    actions = {
        "split": {
            "label": "Split", "minutes": 1,
            "reviewed_allocation": {
                "version": 1, "resource_attribute": "material",
                "resource_unit": "material", "stock_ticks": 100,
                "capacity_ticks": 100, "policy": "max_min",
                "claimants": [{"claimant_key": "character:mira",
                               "demand_ticks": 40, "capacity_ticks": 40}],
            },
        },
        "grow": {
            "label": "Grow", "minutes": 5,
            "reviewed_evolution": {
                "version": 1, "owner_key": "character:hero",
                "attribute": "skill", "unit": "point",
                "lower_ticks": 0, "upper_ticks": 1000,
                "rate_ticks_per_minute": 10, "direction": "increase",
            },
        },
        "plan": {
            "label": "Run plan", "minutes": 6,
            "reviewed_composition": composition or {
                "version": 1, "recipe_id": "make-and-grow",
                "nodes": [
                    {"node_id": "split", "operation": "allocation", "minutes": 1},
                    {"node_id": "grow", "operation": "evolution", "minutes": 5},
                ],
                "edges": [["split", "grow"]],
                "max_total_minutes": 120,
            },
        },
    }
    if extra_actions:
        actions.update(extra_actions)
    return RulePackage.model_validate({
        "version": 1,
        "attributes": {
            "material": {"label": "m", "kind": "integer", "default": 0,
                         "minimum": 0, "maximum": 10 ** 6, "unit": "material"},
            "skill": {"label": "s", "kind": "integer", "default": 50,
                      "minimum": 0, "maximum": 1000, "unit": "point"},
        },
        "actions": actions,
    })


def test_plan_parses_as_the_dedicated_composition_type():
    pkg = package()
    rule = pkg.actions["plan"]
    assert isinstance(rule, ReviewedCompositionActionRule)
    spec = rule.reviewed_composition
    assert spec.recipe_id == "make-and-grow"
    assert [n.node_id for n in spec.nodes] == ["split", "grow"]


def test_rule_rejects_a_legacy_effect_slot():
    with pytest.raises(Exception, match="exclusive fixed action slot"):
        RulePackage.model_validate({
            "version": 1,
            "attributes": {
                "material": {"label": "m", "kind": "integer", "default": 0,
                             "minimum": 0, "maximum": 1000, "unit": "material"},
            },
            "actions": {"plan": {
                "label": "Plan", "minutes": 6,
                "success_effects": [{"attribute": "material", "op": "add", "value": 1}],
                "reviewed_composition": {
                    "version": 1, "recipe_id": "r",
                    "nodes": [{"node_id": "split", "operation": "allocation",
                               "minutes": 1}],
                    "edges": [],
                },
            }},
        })


def test_duplicate_node_is_rejected():
    with pytest.raises(Exception, match="duplicate composition node"):
        package(composition={
            "version": 1, "recipe_id": "r",
            "nodes": [{"node_id": "split", "operation": "allocation", "minutes": 1},
                      {"node_id": "split", "operation": "evolution", "minutes": 5}],
            "edges": [],
        })


def test_edge_to_unknown_node_is_rejected():
    with pytest.raises(Exception, match="unknown node"):
        package(composition={
            "version": 1, "recipe_id": "r",
            "nodes": [{"node_id": "split", "operation": "allocation", "minutes": 1}],
            "edges": [["split", "ghost"]],
        })


def test_self_dependency_is_rejected():
    with pytest.raises(Exception, match="self dependency"):
        package(composition={
            "version": 1, "recipe_id": "r",
            "nodes": [{"node_id": "split", "operation": "allocation", "minutes": 1}],
            "edges": [["split", "split"]],
        })


def test_unsupported_operation_is_rejected_at_load():
    with pytest.raises(Exception):
        package(composition={
            "version": 1, "recipe_id": "r",
            "nodes": [{"node_id": "split", "operation": "summon", "minutes": 1}],
            "edges": [],
        })


def test_node_bounds_are_enforced():
    with pytest.raises(Exception):
        package(composition={
            "version": 1, "recipe_id": "r",
            "nodes": [{"node_id": "split", "operation": "allocation",
                       "minutes": 1, "repeat": 99}],
            "edges": [],
        })
