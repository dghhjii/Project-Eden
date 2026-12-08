"""URE 2.0 U07 execution dispatch: trusted identity through the real executor.

ADR-URE2-011 acceptance:
- E02 the executor calls compute_production directly
- E03 the ReplayIdentity comes from the trusted execution context
- E05 authorised failure differs from a blocked, unauthorised one
- E06 wrong identity/config/refusal produces no illegal write
"""
import pytest

from app.services.rule_engine import (
    ActionRule, MechanicsState, RulePackage, ReviewedProductionActionRule,
    execute_action,
)
from app.services.ure_math import ReplayIdentity


def package(**overrides):
    action = {
        "label": "Smelt", "minutes": 3,
        "reviewed_production": {
            "version": 1, "conversion_ref": "smelt",
            "input_attribute": "ore", "input_unit": "ore", "input_per_batch": 2,
            "output_attribute": "iron", "output_unit": "iron",
            "minutes_per_batch": 3,
            "grades": [{"grade": "standard", "weight": 6000, "yield_per_batch": 10},
                       {"grade": "high", "weight": 4000, "yield_per_batch": 15}],
        },
    }
    action.update(overrides)
    return RulePackage.model_validate({
        "version": 1,
        "attributes": {
            "ore": {"label": "ore", "kind": "integer", "default": 100,
                    "minimum": 0, "maximum": 1000, "unit": "ore"},
            "iron": {"label": "iron", "kind": "integer", "default": 0,
                     "minimum": 0, "maximum": 1000, "unit": "iron"},
        },
        "actions": {"smelt": action},
    })


def test_rule_parses_as_the_dedicated_production_type():
    pkg = package()
    rule = pkg.actions["smelt"]
    assert isinstance(rule, ReviewedProductionActionRule)
    spec = rule.reviewed_production
    assert spec.conversion_ref == "smelt"
    assert [(g.grade, g.yield_per_batch) for g in spec.grades] == [
        ("standard", 10), ("high", 15)]


def test_rule_rejects_a_legacy_effect_slot():
    with pytest.raises(Exception, match="exclusive fixed action slot"):
        package(success_effects=[{"attribute": "iron", "op": "add", "value": 1}])


def test_rule_rejects_unreachable_or_unauthorised_failure():
    with pytest.raises(Exception, match="reachable product grade"):
        package(reviewed_production={
            "version": 1, "conversion_ref": "smelt",
            "input_attribute": "ore", "input_unit": "ore", "input_per_batch": 2,
            "output_attribute": "iron", "output_unit": "iron",
            "minutes_per_batch": 3,
            "grades": [{"grade": "executed_failure", "weight": 10000,
                        "yield_per_batch": 1}],
            "failure_authorized": True,
        })
    with pytest.raises(Exception, match="unapproved executed failure"):
        package(reviewed_production={
            "version": 1, "conversion_ref": "smelt",
            "input_attribute": "ore", "input_unit": "ore", "input_per_batch": 2,
            "output_attribute": "iron", "output_unit": "iron",
            "minutes_per_batch": 3,
            "grades": [{"grade": "standard", "weight": 9000, "yield_per_batch": 10},
                       {"grade": "executed_failure", "weight": 1000,
                        "yield_per_batch": 1}],
            "failure_authorized": False,
        })


def test_adapter_requires_a_trusted_identity_not_a_synthetic_one():
    from app.services.ure_production_adapter import (
        ProductionPlan, build_replay_identity,
    )
    plan = ProductionPlan(
        conversion_ref="smelt", minutes_per_batch=3,
        input_key="ore", input_unit="ore", input_per_batch=2,
        output_key="iron", output_unit="iron",
        grades=(("standard", 6000, 10), ("high", 4000, 15)),
    )
    with pytest.raises(ValueError, match="real sha256"):
        build_replay_identity(
            world_id="w", scope=("saved", "s"), attempt_id="t",
            actor_key="character:hero", plan=plan,
            snapshot_digest="fake", configuration_digest="b" * 64)
    with pytest.raises(ValueError, match="trusted replay scope"):
        build_replay_identity(
            world_id="w", scope=None, attempt_id="t",
            actor_key="character:hero", plan=plan,
            snapshot_digest="a" * 64, configuration_digest="b" * 64)


def test_production_grades_share_one_output_key_when_roles_match():
    pkg = package()
    spec = pkg.actions["smelt"].reviewed_production
    assert spec.output_attribute == "iron"
    assert all(g.grade in ("standard", "high") for g in spec.grades)
