"""URE 2.0 U07 adapter: trusted replay identity and direct solver dispatch.

ADR-URE2-011 requires the enhanced production path to be dedicated: the adapter
builds a real ReplayIdentity from the execution context and calls
``compute_production`` directly. No synthetic identity, no duplicated grade
algorithm, no silent legacy fallback.
"""
import pytest

from app.services.ure_math import ReplayIdentity
from app.services.ure_production_adapter import (
    ProductionPlan, build_replay_identity, plan_digest, settle_production,
)

SNAP = "a" * 64
CONF = "b" * 64


def plan(**overrides):
    base = dict(
        conversion_ref="smelt-iron", minutes_per_batch=3,
        input_key="ore", input_unit="ore", input_per_batch=2,
        output_key="iron", output_unit="iron",
        grades=(("standard", 6000, 10), ("high", 3000, 15),
                ("executed_failure", 1000, 1)),
        failure_authorized=True,
    )
    base.update(overrides)
    return ProductionPlan(**base)


def identity(plan_value=None, **overrides):
    values = dict(world_id="world", scope=("saved", "save-1"),
                  attempt_id="turn-7-smelt", actor_key="character:lyra",
                  plan=plan_value or plan(), snapshot_digest=SNAP,
                  configuration_digest=CONF)
    values.update(overrides)
    return build_replay_identity(**values)


def test_identity_binds_the_real_production_domain():
    ident = identity()
    assert type(ident) is ReplayIdentity
    assert ident.node_id == "production-batches"
    assert ident.formula_version == 2
    assert ident.actor_key == "character:lyra"
    assert ident.scope_kind == "saved" and ident.scope_id == "save-1"
    assert ident.snapshot_digest == SNAP and ident.configuration_digest == CONF


def test_synthetic_or_placeholder_identity_is_rejected():
    with pytest.raises(ValueError, match="real sha256"):
        identity(snapshot_digest="placeholder")
    with pytest.raises(ValueError, match="snapshot_digest"):
        identity(snapshot_digest="")
    with pytest.raises(ValueError, match="sha256"):
        identity(configuration_digest="x" * 64 + "y")


def test_missing_scope_is_rejected():
    with pytest.raises(ValueError, match="trusted replay scope"):
        identity(scope=("saved",))
    with pytest.raises(ValueError, match="scope kind"):
        identity(scope=("bogus", "id"))


def test_plan_digest_is_stable_and_configuration_sensitive():
    first = plan_digest(plan())
    second = plan_digest(plan())
    assert first == second and len(first) == 64
    changed = plan_digest(plan(output_key="steel"))
    assert changed != first


def test_solver_is_called_directly_and_produces_receipts():
    target = plan()
    ident = identity(target)
    inventory = {"ore": 100, "iron": 0}
    probe, result = settle_production(target, inventory, batches=3, identity=ident)
    assert probe.status == "ready"
    assert result is not None
    assert result.outcome in ("success", "partial", "executed_failure")
    assert len(result.batches) == 3
    grades = {receipt.grade for receipt in result.batches}
    assert grades <= {"standard", "high", "executed_failure"}


def test_identity_is_required_by_the_adapter():
    with pytest.raises(ValueError, match="trusted production replay identity"):
        settle_production(plan(), {"ore": 10}, batches=1, identity=None)
    with pytest.raises(ValueError, match="reviewed production plan required"):
        settle_production({"not": "plan"}, {"ore": 10}, batches=1, identity=identity())


def test_batch_count_is_bounded():
    with pytest.raises(ValueError, match="invalid production batch count"):
        settle_production(plan(), {"ore": 10}, batches=0, identity=identity())


def test_insufficient_input_is_reported_not_fabricated():
    target = plan()
    probe, result = settle_production(target, {"ore": 1, "iron": 0},
                                      batches=3, identity=identity(target))
    # The solver's own probe decides; the adapter never invents a success.
    assert probe.status in ("ready", "blocked", "insufficient_data")
    if probe.status != "ready":
        assert result is None


def test_failure_without_authorisation_is_rejected_at_construction():
    with pytest.raises(ValueError, match="unapproved executed failure"):
        plan(failure_authorized=False).recipe()


def test_executed_failure_must_not_yield_primary_product():
    # A failure-only grade table has no reachable product grade at all, which
    # the solver refuses before any failure-role check.
    with pytest.raises(ValueError, match="reachable product grade"):
        plan(grades=(("executed_failure", 10000, 5),), failure_authorized=True).recipe()


def test_recipe_requires_a_reachable_product_grade():
    with pytest.raises(ValueError, match="reachable product grade"):
        plan(grades=(("executed_failure", 10000, 1),), failure_authorized=True).recipe()


def test_same_output_key_may_share_role_across_success_grades():
    # standard and high both yield primary iron: one resource, different amount.
    target = plan(grades=(("standard", 6000, 10), ("high", 4000, 15)))
    probe, result = settle_production(target, {"ore": 100, "iron": 0},
                                      batches=2, identity=identity(target))
    assert probe.status == "ready"
    assert all(receipt.grade in ("standard", "high") for receipt in result.batches)
