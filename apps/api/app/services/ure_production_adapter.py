"""URE 2.0 U07 production adapter: build a trusted production request.

ADR-URE2-011 decision C+A: the enhanced production path is *dedicated*. URE1's
``objective_work`` stays a pure attribute/time calculator, while this adapter
builds a fully trusted ``ProductionRequest`` and a real ``ReplayIdentity`` for
``ure_production_batches.compute_production``.

Trust rules enforced here:
- the grade plan comes from a reviewed configuration, never from model text
- the replay identity is derived from the actual execution context and the real
  snapshot/configuration digests; no placeholder or fixed digest is allowed
- a configuration that cannot be expressed as a reviewed production recipe is
  rejected instead of silently falling back to the legacy single-output path
"""
from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
import json

from app.services.ure_math import Quantity, ReplayIdentity
from app.services.ure_production_batches import (
    BatchOutcome, InputDebit, InventorySlot, OutputYield, ProductionRecipe,
    ProductionRequest, PRODUCTION_FORMULA_VERSION, PRODUCTION_NODE,
    compute_production, probe_production,
)

GRADE_ROLES = {
    # grade -> (output kind). A failure grade must not yield primary product.
    "standard": "primary",
    "high": "primary",
    "executed_failure": "byproduct",
}


def _output_key(plan, grade):
    """Reviewed output key for a grade.

    ADR-URE2-011: grades that share both role and unit may safely reuse one
    resource key (standard 10 iron vs high 15 iron), but a failure grade yields
    a byproduct and therefore must not alias the primary channel.
    """
    if GRADE_ROLES[grade] == "primary":
        return plan.output_key
    return plan.output_key + "-" + grade


@dataclass(frozen=True)
class ProductionPlan:
    """Reviewed production plan: batches, inputs, and the grade table."""

    conversion_ref: str
    minutes_per_batch: int
    input_key: str
    input_unit: str
    input_per_batch: int
    output_key: str
    output_unit: str
    grades: tuple[tuple[str, int, int], ...]      # (grade, weight_bp, yield)
    failure_authorized: bool = False
    multi: ProductionRecipe | None = None
    capacities: tuple[tuple[str, int], ...] = ()

    def world_keys(self):
        return tuple(sorted(self.multi.resources())) if self.multi is not None else (self.input_key, self.output_key)

    def recipe(self):
        if self.multi is not None:
            return self.multi
        return ProductionRecipe(
            key=self.conversion_ref,
            conversion_ref=self.conversion_ref + "-v1",
            minutes_per_batch=self.minutes_per_batch,
            failure_authorized=self.failure_authorized,
            outcomes=tuple(
                BatchOutcome(
                    grade=grade, weight=weight,
                    inputs=(InputDebit(self.input_key,
                                       Quantity(self.input_per_batch, 1, self.input_unit),
                                       Quantity(0, 1, self.input_unit)),),
                    outputs=(OutputYield(_output_key(self, grade),
                                         Quantity(yield_per_batch, 1, self.output_unit),
                                         GRADE_ROLES[grade]),),
                ) for grade, weight, yield_per_batch in self.grades),
        )


def multi_recipe(spec):
    if spec.version != 2:
        raise ValueError("explicit multi-resource production version required")
    return ProductionRecipe(
        key=spec.conversion_ref, conversion_ref=spec.conversion_ref + "-v2",
        minutes_per_batch=spec.minutes_per_batch,
        failure_authorized=spec.failure_authorized,
        outcomes=tuple(BatchOutcome(
            grade=b.grade, weight=b.weight,
            inputs=tuple(InputDebit(x.attribute, Quantity(x.amount, 1, x.unit),
                                    Quantity(x.loss, 1, x.unit)) for x in b.inputs),
            outputs=tuple(OutputYield(x.attribute, Quantity(x.amount, 1, x.unit), x.kind)
                          for x in b.outputs),
        ) for b in spec.outcomes),
    )


def reviewed_plan(spec, attributes):
    """Bind a reviewed spec to the real declared attribute capacities."""
    if spec.version == 1:
        return ProductionPlan(
            conversion_ref=spec.conversion_ref, minutes_per_batch=spec.minutes_per_batch,
            input_key=spec.input_attribute, input_unit=spec.input_unit,
            input_per_batch=spec.input_per_batch, output_key=spec.output_attribute,
            output_unit=spec.output_unit,
            grades=tuple((g.grade, g.weight, g.yield_per_batch) for g in spec.grades),
            failure_authorized=spec.failure_authorized,
        )
    recipe = multi_recipe(spec)
    capacities = []
    for key, unit in sorted(recipe.resources().items()):
        definition = attributes.get(key)
        if (definition is None or definition.kind != "integer" or definition.unit != unit
                or definition.minimum != 0 or type(definition.maximum) is not int
                or not 0 <= definition.maximum <= 10**9):
            raise ValueError("multi-resource production requires bounded compatible integer stock: " + key)
        capacities.append((key, definition.maximum))
    return ProductionPlan(
        conversion_ref=spec.conversion_ref, minutes_per_batch=spec.minutes_per_batch,
        input_key="", input_unit="", input_per_batch=0, output_key="", output_unit="",
        grades=(), failure_authorized=spec.failure_authorized,
        multi=recipe, capacities=tuple(capacities),
    )


def production_inventory(plan, values):
    if plan.multi is not None:
        if any(type(values.get(k)) is not int for k in plan.world_keys()):
            raise ValueError("multi-resource production inventory missing or untyped")
    return {k: values.get(k, 0) for k in plan.world_keys()}


def project_multi_production(plan, bucket, settled):
    """Apply exact reviewed channels, never prefix-match or synthesize stock."""
    if plan.multi is None or settled.before.recipe.resources() != plan.multi.resources():
        raise ValueError("multi-resource production projection mismatch")
    after = {slot.key: slot.balance.mantissa for slot in settled.after}
    if set(after) != set(plan.world_keys()):
        raise ValueError("production result resource mismatch")
    for slot in settled.before.inventory:
        if type(bucket.get(slot.key)) is not int or bucket[slot.key] != slot.balance.mantissa:
            raise ValueError("production baseline changed")
    bucket.update(after)


def _digest(payload):
    return sha256(json.dumps(payload, sort_keys=True, separators=(",", ":"),
                             ensure_ascii=True, allow_nan=False)
                  .encode("ascii")).hexdigest()


def build_replay_identity(*, world_id, scope, attempt_id, actor_key, plan,
                          snapshot_digest, configuration_digest):
    """Assemble the trusted production identity from real execution inputs.

    Every field must come from the actual execution context; the two digests
    bind the exact snapshot and configuration used for this settlement.
    """
    if not isinstance(scope, tuple) or len(scope) != 2:
        raise ValueError("trusted replay scope required")
    if scope[0] not in ("saved", "ephemeral"):
        raise ValueError("unrecognised replay scope kind")
    for name, value in (("world_id", world_id), ("attempt_id", attempt_id),
                        ("actor_key", actor_key),
                        ("snapshot_digest", snapshot_digest),
                        ("configuration_digest", configuration_digest)):
        if type(value) is not str or not value.strip():
            raise ValueError(f"trusted production identity requires {name}")
    if len(snapshot_digest) != 64 or len(configuration_digest) != 64:
        raise ValueError("production digests must be real sha256 hex values")
    return ReplayIdentity(
        world_id, scope[0], scope[1], attempt_id, actor_key,
        PRODUCTION_NODE, PRODUCTION_FORMULA_VERSION,
        snapshot_digest, configuration_digest,
    )


def plan_digest(plan):
    """Configuration digest over the reviewed plan, not over caller input."""
    if plan.multi is not None:
        from dataclasses import asdict
        return _digest({"version": 2, "recipe": asdict(plan.multi), "capacities": plan.capacities})
    return _digest({
        "conversion_ref": plan.conversion_ref,
        "minutes_per_batch": plan.minutes_per_batch,
        "input": [plan.input_key, plan.input_unit, plan.input_per_batch],
        "output": [plan.output_key, plan.output_unit],
        "grades": [list(item) for item in plan.grades],
        "failure_authorized": plan.failure_authorized,
    })


def settle_production(plan, inventory, *, batches, identity):
    """Execute one reviewed production settlement and return the solver result.

    ``inventory`` maps resource key to whole-tick balance; a capacity ceiling is
    taken from the plan digest so the caller cannot inflate room silently.
    """
    if type(plan) is not ProductionPlan:
        raise ValueError("reviewed production plan required")
    if type(identity) is not ReplayIdentity:
        raise ValueError("trusted production replay identity required")
    if type(batches) is not int or not 1 <= batches <= 720:
        raise ValueError("invalid production batch count")
    if plan.multi is not None:
        capacities = dict(plan.capacities)
        units = plan.multi.resources()
        if set(inventory) != set(units) or set(capacities) != set(units):
            raise ValueError("multi-resource inventory/capacity mismatch")
        slots = tuple(InventorySlot(k, Quantity(inventory[k], 1, u),
                                    Quantity(capacities[k], 1, u))
                      for k, u in sorted(units.items()))
        request = ProductionRequest(identity.actor_key, plan.recipe(), slots, batches,
                                    batches, batches * plan.minutes_per_batch, True)
        probe = probe_production(request)
        return (probe, compute_production(request, identity) if probe.status == "ready" else None)
    seen = {}
    for key, unit in ((plan.input_key, plan.input_unit),
                      (plan.output_key, plan.output_unit)):
        seen[key] = unit
    for grade, _weight, _yield in plan.grades:
        extra = _output_key(plan, grade)
        seen.setdefault(extra, plan.output_unit)
    slots = tuple(
        InventorySlot(key, Quantity(inventory.get(key, 0), 1, unit),
                      Quantity(10 ** 6, 1, unit))
        for key, unit in sorted(seen.items()))
    request = ProductionRequest(
        actor_key=identity.actor_key, recipe=plan.recipe(), inventory=slots,
        requested_batches=batches, capacity_batches=batches,
        requested_minutes=batches * plan.minutes_per_batch, admitted=True,
    )
    probe = probe_production(request)
    if probe.status != "ready":
        return probe, None
    return probe, compute_production(request, identity)


def verify_multi_conditions(rule, attributes, values):
    for condition in rule.conditions:
        if condition.role != "actor" or condition.attribute not in values:
            raise ValueError("multi-production condition requires live actor attribute")
        actual = values[condition.attribute]
        attributes[condition.attribute].check(actual)
        expected = condition.value
        passed = (actual == expected if condition.op == "eq" else
                  actual != expected if condition.op == "ne" else
                  actual >= expected if condition.op == "gte" else
                  actual <= expected)
        if not passed:
            raise ValueError("multi-production condition failed")


def probe_reviewed_multi_rule(rule, attributes, values, actor_key):
    """No sampling or writes: exact material and storage-capacity preflight."""
    verify_multi_conditions(rule, attributes, values)
    plan = reviewed_plan(rule.reviewed_production, attributes)
    if plan.multi is None:
        raise ValueError("explicit multi-resource rule required")
    inventory = production_inventory(plan, values)
    slots = tuple(InventorySlot(key, Quantity(inventory[key], 1, unit),
                                Quantity(dict(plan.capacities)[key], 1, unit))
                  for key, unit in sorted(plan.multi.resources().items()))
    batches = rule.reviewed_production.requested_batches
    return probe_production(ProductionRequest(actor_key, plan.recipe(), slots,
        batches, batches, batches * plan.minutes_per_batch, True))


def multi_action_outcome(settled):
    if settled.outcome == "executed_failure":
        return "failure"
    if settled.outcome in ("success", "partial"):
        return settled.outcome
    raise ValueError("production did not execute")


def recompute_multi_action(world, state, package, rule, *, actor_key, scope, attempt_id):
    """Independent F3 settlement of the exact V2 action, without F2 metadata."""
    plan = reviewed_plan(rule.reviewed_production, package.attributes)
    if plan.multi is None:
        raise ValueError("V2 production required")
    values = state.entity_attributes.get(actor_key, {})
    verify_multi_conditions(rule, package.attributes, values)
    inventory = production_inventory(plan, values)
    snapshot = _digest({"world": world.id, "turn": state.turn_index, "values": inventory})
    identity = build_replay_identity(
        world_id=world.id, scope=scope, attempt_id=attempt_id, actor_key=actor_key,
        plan=plan, snapshot_digest=snapshot, configuration_digest=plan_digest(plan),
    )
    probe, settled = settle_production(plan, inventory,
                                      batches=rule.reviewed_production.requested_batches,
                                      identity=identity)
    if probe.status != "ready" or settled is None:
        raise ValueError("production blocked")
    candidate = state.model_copy(deep=True)
    project_multi_production(plan, candidate.entity_attributes[actor_key], settled)
    return candidate, multi_action_outcome(settled), probe.minutes, settled
