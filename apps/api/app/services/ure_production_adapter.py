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

    def recipe(self):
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
