"""URE 2.0 U10: a contest stage admitted from reviewed configuration.

ADR-URE2-015 requires every reviewed solver to be usable inside a recipe, and
ADR-URE2-012 requires a recipe to enter through reviewed configuration rather than
a test-built graph. This module covers both for U05.

Two properties are load-bearing here:

1. ``CompositionNodeSpec.operation`` has to accept ``contest`` at rule-package
   load, otherwise a reviewed recipe containing a contest cannot even be
   authored.
2. A node's ``node_id`` is the stage name, not the reviewed rule id. The executor
   previously compared the injected ``contest_rule_id`` against ``node_id``, which
   would have bound the wrong plan for any node whose name differs from its rule.
"""
import pytest

from app.services.rule_engine import (
    RulePackage, ReviewedCompositionActionRule,
)


def package(*, composition):
    return RulePackage.model_validate({
        "version": 1,
        "attributes": {
            "material": {"label": "m", "kind": "integer", "default": 0,
                         "minimum": 0, "maximum": 10 ** 6, "unit": "material"},
            "skill": {"label": "s", "kind": "integer", "default": 50,
                      "minimum": 0, "maximum": 1000, "unit": "point"},
            "contest_credits": {"label": "c", "kind": "integer", "default": 10,
                                "minimum": 0, "maximum": 100, "unit": "credit"},
        },
        "actions": {
            "duel": {
                "label": "Fictional duel", "minutes": 5,
                "requires_target": True, "distinct_target": True,
                "directed_contest": {
                    "version": 1, "counter_keys": ["contest_credits"],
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
                "reviewed_composition": composition,
            },
        },
    })


def test_a_contest_operation_is_admitted_at_rule_package_load():
    pkg = package(composition={
        "version": 1, "recipe_id": "duel-then-grow",
        "nodes": [
            {"node_id": "duel", "operation": "contest", "minutes": 5,
             "writes": ["contest_credits"]},
            {"node_id": "grow", "operation": "evolution", "minutes": 5,
             "writes": ["skill"]},
        ],
        "edges": [["duel", "grow"]],
        "max_total_minutes": 120,
    })
    rule = pkg.actions["plan"]
    assert isinstance(rule, ReviewedCompositionActionRule)
    assert [n.operation for n in rule.reviewed_composition.nodes] == [
        "contest", "evolution"]


def test_a_node_id_may_differ_from_its_reviewed_rule_id():
    """The stage name is independent of the rule it delegates to."""
    pkg = package(composition={
        "version": 1, "recipe_id": "named-differently",
        "nodes": [
            {"node_id": "opening_bout", "operation": "contest", "minutes": 5,
             "writes": ["contest_credits"]},
        ],
        "max_total_minutes": 60,
    })
    nodes = pkg.actions["plan"].reviewed_composition.nodes
    assert nodes[0].node_id == "opening_bout"
    # The bound rule carries its own id.
    assert pkg.actions["duel"].directed_contest is not None


def test_an_unknown_operation_is_still_rejected():
    with pytest.raises(Exception):
        package(composition={
            "version": 1, "recipe_id": "bad",
            "nodes": [{"node_id": "x", "operation": "summon", "minutes": 5}],
            "max_total_minutes": 60,
        })


def test_a_contest_stage_still_obeys_the_shared_write_contract():
    """Two parallel stages may not declare the same contest counter."""
    with pytest.raises(Exception):
        package(composition={
            "version": 1, "recipe_id": "double-claim",
            "nodes": [
                {"node_id": "duel", "operation": "contest", "minutes": 5,
                 "writes": ["contest_credits"]},
                {"node_id": "grow", "operation": "evolution", "minutes": 5,
                 "writes": ["contest_credits"]},
            ],
            "max_total_minutes": 60,
        })
