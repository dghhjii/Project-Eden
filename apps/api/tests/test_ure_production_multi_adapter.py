"""Isolated adapter contracts for the V2 reviewed production channels."""
from types import SimpleNamespace as NS

import pytest

from app.services.ure_production_adapter import (
    reviewed_plan, plan_digest, probe_reviewed_multi_rule, settle_production,
    build_replay_identity, project_multi_production, multi_action_outcome,
)


def fixture(capacity=20):
    units = {"steel": "kg", "power": "kwh", "parts": "piece",
             "vehicle": "car", "waste": "kg"}
    attrs = {key: NS(kind="integer", unit=unit, minimum=0,
                    maximum=capacity if key == "waste" else 100)
             for key, unit in units.items()}
    values = {"steel": 20, "power": 20, "parts": 20, "vehicle": 0, "waste": 0}
    spec = NS(version=2, conversion_ref="assemble", minutes_per_batch=4,
              requested_batches=3, failure_authorized=False, outcomes=[
                  NS(grade="standard", weight=10000,
                     inputs=[NS(attribute=k, unit=units[k], amount=n, loss=int(k == "steel"))
                             for k, n in (("steel", 3), ("power", 2), ("parts", 1))],
                     outputs=[NS(attribute=k, unit=units[k], amount=n, kind=role)
                              for k, n, role in (("vehicle", 2, "primary"),
                                                 ("waste", 1, "byproduct"))])])
    return NS(reviewed_production=spec, conditions=[]), attrs, values


@pytest.mark.parametrize("capacity,count", [(20, 3), (2, 2), (0, 0)])
def test_multi_adapter_capacity_and_exact_channels(capacity, count):
    rule, attrs, values = fixture(capacity)
    plan = reviewed_plan(rule.reviewed_production, attrs)
    actor = "character:hero"
    preflight = probe_reviewed_multi_rule(rule, attrs, values, actor)
    assert preflight.batches == count
    identity = build_replay_identity(world_id="synthetic", scope=("saved", "test"),
        attempt_id="turn-1", actor_key=actor, plan=plan,
        snapshot_digest="a"*64, configuration_digest=plan_digest(plan))
    probe, result = settle_production(plan, values, batches=3, identity=identity)
    assert probe == preflight
    if count == 0:
        assert result is None
        return
    assert result == settle_production(plan, values, batches=3, identity=identity)[1]
    assert result.probe.minutes == count * 4
    assert sum(r.inputs[2].loss.mantissa for r in result.batches) == count
    projected = dict(values)
    project_multi_production(plan, projected, result)
    assert projected == {"steel": 20 - count*3, "power": 20 - count*2,
                         "parts": 20 - count, "vehicle": count*2, "waste": count}
    assert multi_action_outcome(result) == ("success" if count == 3 else "partial")
    assert values == fixture(capacity)[2]


def test_binding_checks_units_and_commits_capacity():
    rule, attrs, _ = fixture()
    plan = reviewed_plan(rule.reviewed_production, attrs)
    attrs["waste"].maximum -= 1
    assert plan_digest(plan) != plan_digest(reviewed_plan(rule.reviewed_production, attrs))
    attrs["steel"].unit = "piece"
    with pytest.raises(ValueError, match="bounded compatible integer"):
        reviewed_plan(rule.reviewed_production, attrs)
