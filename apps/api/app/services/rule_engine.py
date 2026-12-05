"""Genre-neutral, deterministic RulePackage mechanics.

Trusted world configuration defines rules; callers select a rule and bind roles.
No arbitrary code, model calls, or mutation of the input snapshot. StateEngine
owns the compatibility integration with the existing WorldState.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from hashlib import sha256
import json
from random import Random
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictInt, StrictStr, model_validator

from app.domain.source_provenance import ObjectiveParameterEvidence
from app.services.objective_resolution import (
    MAX_CHECK_VALUE, ObjectiveCheckSpec, ObjectiveCheckResult, compute_check,
    ObjectiveCheckV2Spec, ObjectiveCheckV2Result, MixedObjectiveCheckSpec, LayeredObjectiveCheckSpec, compute_check_v2,
)

from app.services.ure_math import Probability, ReplayIdentity, ReplaySample, sample_replay
from app.services.mixed_attributes import (
    compose_capability, NumericScale, NumericAttributeSpace, compose_layered_capability,
    equipped_contributions, LayeredCapabilityV3Spec, compose_layered_capability_v3,
)
from app.services.objective_work import ObjectiveWorkSpec, ObjectiveWorkResult, compute_work
from app.services.objective_contest import (
    ObjectiveContestSpec, ContestCounters, ContestResult, compute_contest,
)

Scalar = StrictInt | StrictBool | StrictStr
Role = Literal["actor", "target"]
Key = str

# The U01 quantity contract only represents these denominators. A reviewed rate
# scale outside this set could be accepted at load and then fail at settlement,
# so it is rejected where the configuration is authored.
_SUPPORTED_RATE_SCALES = frozenset(10 ** power for power in range(17))


class RuleError(ValueError):
    """Invalid configuration, binding, or state; nothing is committed."""


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class AttributeSpec(StrictModel):
    label: str = Field(min_length=1, max_length=80)
    kind: Literal["integer", "boolean", "label"]
    default: Scalar
    minimum: int | None = None
    maximum: int | None = None
    allowed: list[StrictStr] = Field(default_factory=list, max_length=64)
    unit: str | None = Field(default=None, min_length=1, max_length=24, pattern=r"^[A-Za-z0-9_-]+$")

    @model_validator(mode="after")
    def validate_spec(self):
        if self.kind != "integer" and (self.minimum is not None or self.maximum is not None):
            raise ValueError("numeric bounds require integer attribute")
        if self.minimum is not None and self.maximum is not None and self.minimum > self.maximum:
            raise ValueError("inverted attribute bounds")
        if self.unit is not None and self.kind != "integer":
            raise ValueError("units require integer attributes")
        if self.kind != "label" and self.allowed:
            raise ValueError("allowed values require label attribute")
        self.check(self.default)
        return self

    def check(self, value: Scalar) -> None:
        expected = {"integer": int, "boolean": bool, "label": str}[self.kind]
        if type(value) is not expected:
            raise RuleError(f"invalid type for {self.label}")
        if self.kind == "integer":
            if self.minimum is not None and value < self.minimum:
                raise RuleError(f"{self.label} below minimum")
            if self.maximum is not None and value > self.maximum:
                raise RuleError(f"{self.label} above maximum")
        if self.kind == "label" and self.allowed and value not in self.allowed:
            raise RuleError(f"invalid value for {self.label}")


class TypedAttributeSpec(AttributeSpec):
    """Additive opt-in definition; legacy AttributeSpec serialization unchanged."""

    attribute_scale: NumericScale

    @model_validator(mode="after")
    def validate_reference_space(self):
        if (self.kind != "integer" or self.unit is None or self.minimum is None
                or self.maximum is None or not 0 <= self.minimum <= self.maximum <= MAX_CHECK_VALUE):
            raise ValueError("typed reference space requires bounded integer ticks and unit")
        self.attribute_scale.quantity(self.maximum, self.unit)
        return self


def checked_integer_add(spec: AttributeSpec, old: Scalar, amount: Scalar) -> int:
    """Shared bounded integer arithmetic for ordinary and authorized system effects."""
    spec.check(old)
    if spec.kind != "integer" or type(old) is not int or type(amount) is not int:
        raise RuleError("arithmetic requires integer")
    result = old + amount
    spec.check(result)
    return result


class Condition(StrictModel):
    role: Role = "actor"
    attribute: str = Field(min_length=1, max_length=64)
    op: Literal["eq", "ne", "gte", "lte"]
    value: Scalar


class Effect(StrictModel):
    role: Role = "actor"
    attribute: str = Field(min_length=1, max_length=64)
    op: Literal["set", "add", "transfer"]
    value: Scalar
    # transfer moves a positive integer from role to the other bound role.


class ActionRule(StrictModel):
    label: str = Field(min_length=1, max_length=100)
    requires_target: bool = False
    distinct_target: bool = True
    same_location: bool = False
    conditions: list[Condition] = Field(default_factory=list, max_length=24)
    costs: list[Effect] = Field(default_factory=list, max_length=12)
    success_effects: list[Effect] = Field(default_factory=list, max_length=24)
    failure_effects: list[Effect] = Field(default_factory=list, max_length=24)
    success_percent: int = Field(default=100, ge=0, le=100)
    objective_check: ObjectiveCheckSpec | ObjectiveCheckV2Spec | MixedObjectiveCheckSpec | LayeredObjectiveCheckSpec | None = None
    objective_work: ObjectiveWorkSpec | None = None
    objective_work_gate: ObjectiveCheckSpec | None = None
    objective_allocation_gate: ObjectiveCheckSpec | None = None
    objective_contest: ObjectiveContestSpec | None = None
    objective_parameter_evidence: list[ObjectiveParameterEvidence] = Field(default_factory=list, max_length=32)
    minutes: int = Field(default=0, ge=0, le=720)

    @model_validator(mode="after")
    def validate_bindings(self):
        uses_target = self.same_location or any(
            item.role == "target" or (isinstance(item, Effect) and item.op == "transfer")
            for item in [*self.conditions, *self.costs, *self.success_effects, *self.failure_effects]
        )
        if uses_target and not self.requires_target:
            raise ValueError("target-dependent rule requires a target")
        return self


class GradedChannelSpec(StrictModel):
    source_rule_id: str = Field(pattern=r"^[A-Za-z0-9_-]{1,64}$")
    partial_difficulty_ticks: int = Field(ge=0, le=MAX_CHECK_VALUE)


class GradeSettlementSpec(StrictModel):
    costs: list[Effect] = Field(max_length=12)
    effects: list[Effect] = Field(max_length=24)
    minutes: int = Field(ge=0, le=720)

    @model_validator(mode="after")
    def validate_grade(self):
        if not (self.minutes or self.costs or self.effects):
            raise ValueError("grade settlement must explicitly consume time or change state")
        if any(e.role != "actor" or e.op == "transfer" for e in [*self.costs, *self.effects]):
            raise ValueError("graded settlement is actor-only")
        if any(e.op != "add" or type(e.value) is not int or e.value >= 0 for e in self.costs):
            raise ValueError("graded costs must be negative integer additions")
        return self


class GradedCheckSpec(StrictModel):
    version: Literal[1]
    mode: Literal["deterministic", "stochastic"]
    probability_policy: Literal["correlated-bottleneck-candidate-v1"]
    channels: list[GradedChannelSpec] = Field(min_length=1, max_length=8)
    executed_failure: GradeSettlementSpec
    partial: GradeSettlementSpec
    success: GradeSettlementSpec

    @model_validator(mode="before")
    @classmethod
    def explicit_version(cls, value):
        if isinstance(value, dict) and type(value.get("version")) is not int:
            raise ValueError("explicit integer grade configuration version required")
        return value

    def settlements(self):
        return (self.executed_failure, self.partial, self.success)


class GradedActionRule(ActionRule):
    """Explicit additive opt-in; ordinary ActionRule serialization stays unchanged."""
    graded_check: GradedCheckSpec

    @model_validator(mode="after")
    def validate_graded_action(self):
        if (not isinstance(self.objective_check, ObjectiveCheckV2Spec)
                or self.requires_target or self.same_location or self.success_percent != 100
                or self.costs or self.success_effects or self.failure_effects
                or any((self.objective_work, self.objective_work_gate,
                        self.objective_allocation_gate, self.objective_contest))
                or self.minutes != max(g.minutes for g in self.graded_check.settlements())):
            raise ValueError("graded action requires explicit exclusive actor-only v2 settlement")
        return self


class DirectedContestSpec(StrictModel):
    """Explicit v1 dispatch and dedicated write reservation; never approval."""
    version: Literal[1]
    counter_keys: list[StrictStr] = Field(min_length=1, max_length=50)

    @model_validator(mode="before")
    @classmethod
    def exact_version(cls, value):
        if isinstance(value, dict) and type(value.get("version")) is not int:
            raise ValueError("explicit integer directed contest version required")
        return value

    @model_validator(mode="after")
    def unique_keys(self):
        if len(set(self.counter_keys)) != len(self.counter_keys):
            raise ValueError("duplicate directed contest counters")
        return self


class DirectedContestActionRule(ActionRule):
    """Additive opt-in, exclusively settled by the reviewed U05 runtime."""
    directed_contest: DirectedContestSpec

    @model_validator(mode="after")
    def exclusive_slot(self):
        if (not self.requires_target or not self.distinct_target
                or self.success_percent != 100 or not 1 <= self.minutes <= 60
                or any((self.costs, self.success_effects,
                        self.failure_effects, self.objective_check,
                        self.objective_work, self.objective_work_gate,
                        self.objective_allocation_gate, self.objective_contest,
                        self.objective_parameter_evidence))):
            raise ValueError("directed contest requires exclusive fixed reviewed action slot")
        return self


class ProductionSpec(StrictModel):
    """Reviewed U07 production plan carried on the rule (ADR-URE2-011).

    The recipe is described declaratively so validation can happen at rule-package
    load time, while the actual settlement still runs through
    ``ure_production_batches.compute_production`` with a trusted identity.
    """

    version: Literal[1]
    conversion_ref: Annotated[StrictStr, Field(min_length=1, max_length=64,
                                               pattern=r"^[A-Za-z0-9_-]+$")]
    input_attribute: Annotated[StrictStr, Field(min_length=1, max_length=64,
                                                pattern=r"^[A-Za-z0-9_-]+$")]
    input_unit: Annotated[StrictStr, Field(min_length=1, max_length=16,
                                           pattern=r"^[A-Za-z0-9_-]+$")]
    input_per_batch: Annotated[StrictInt, Field(ge=1, le=10 ** 6)]
    output_attribute: Annotated[StrictStr, Field(min_length=1, max_length=64,
                                                 pattern=r"^[A-Za-z0-9_-]+$")]
    output_unit: Annotated[StrictStr, Field(min_length=1, max_length=16,
                                            pattern=r"^[A-Za-z0-9_-]+$")]
    minutes_per_batch: Annotated[StrictInt, Field(ge=1, le=720)]
    grades: Annotated[list["ProductionGrade"], Field(min_length=1, max_length=3)]
    failure_authorized: StrictBool = False
    # ADR-URE2-014 P1-01: the reviewed batch count must come from configuration,
    # not from an expression that always evaluates to one.
    requested_batches: Annotated[StrictInt, Field(ge=1, le=720)] = 1

    @model_validator(mode="after")
    def validate_plan(self):
        if len({item.grade for item in self.grades}) != len(self.grades):
            raise ValueError("duplicate production grade")
        if sum(item.weight for item in self.grades) > 10000:
            raise ValueError("production weights exceed the basis-point sum")
        if not any(item.grade != "executed_failure" for item in self.grades):
            raise ValueError("production requires a reachable product grade")
        if any(item.grade == "executed_failure" for item in self.grades) \
                and not self.failure_authorized:
            raise ValueError("unapproved executed failure branch")
        return self


class ProductionGrade(StrictModel):
    grade: Literal["standard", "high", "executed_failure"]
    weight: Annotated[StrictInt, Field(ge=0, le=10000)]
    yield_per_batch: Annotated[StrictInt, Field(ge=1, le=MAX_CHECK_VALUE)]



class ProductionInputV2(StrictModel):
    attribute: Annotated[StrictStr, Field(min_length=1, max_length=64,
                                         pattern=r"^[A-Za-z0-9_-]+$")]
    unit: Annotated[StrictStr, Field(min_length=1, max_length=16,
                                    pattern=r"^[A-Za-z0-9_-]+$")]
    amount: Annotated[StrictInt, Field(ge=1, le=10**9)]
    loss: Annotated[StrictInt, Field(ge=0, le=10**9)] = 0


class ProductionOutputV2(StrictModel):
    attribute: Annotated[StrictStr, Field(min_length=1, max_length=64,
                                         pattern=r"^[A-Za-z0-9_-]+$")]
    unit: Annotated[StrictStr, Field(min_length=1, max_length=16,
                                    pattern=r"^[A-Za-z0-9_-]+$")]
    amount: Annotated[StrictInt, Field(ge=1, le=10**9)]
    kind: Literal["primary", "byproduct"]


class ProductionOutcomeV2(StrictModel):
    grade: Literal["standard", "high", "executed_failure"]
    weight: Annotated[StrictInt, Field(ge=1, le=10000)]
    inputs: Annotated[list[ProductionInputV2], Field(min_length=1, max_length=16)]
    outputs: Annotated[list[ProductionOutputV2], Field(max_length=16)]


class ProductionSpecV2(StrictModel):
    """Explicit per-grade material debits and yields; V1 remains wire-compatible."""
    version: Literal[2]
    conversion_ref: Annotated[StrictStr, Field(min_length=1, max_length=61,
                                               pattern=r"^[A-Za-z0-9_-]+$")]
    minutes_per_batch: Annotated[StrictInt, Field(ge=1, le=720)]
    requested_batches: Annotated[StrictInt, Field(ge=1, le=720)] = 1
    outcomes: Annotated[list[ProductionOutcomeV2], Field(min_length=1, max_length=3)]
    failure_authorized: StrictBool = False

    @model_validator(mode="before")
    @classmethod
    def exact_version(cls, value):
        if isinstance(value, dict) and type(value.get("version")) is not int:
            raise ValueError("explicit integer multi-resource production version required")
        return value

    @model_validator(mode="after")
    def validate_recipe(self):
        # The same typed solver contract validates roles, units, duplicate keys,
        # loss bounds, failure output restrictions and total resource count.
        from app.services.ure_production_adapter import multi_recipe
        multi_recipe(self)
        if sum(b.weight for b in self.outcomes) > 10000:
            raise ValueError("production weights exceed the basis-point sum")
        if self.minutes_per_batch * self.requested_batches > 720:
            raise ValueError("production batch interval exceeds turn budget")
        return self


class AllocationSpec(StrictModel):
    """Reviewed U08 allocation plan carried on the rule (ADR-URE2-010).

    Declares the shared stock/capacity source and the claimant list so the plan
    can be validated at load time; settlement still runs through
    ``ure_allocation.resolve_allocation`` with an independent re-derivation.
    """

    version: Literal[1]
    resource_attribute: Annotated[StrictStr, Field(min_length=1, max_length=64,
                                                   pattern=r"^[A-Za-z0-9_-]+$")]
    resource_unit: Annotated[StrictStr, Field(min_length=1, max_length=16,
                                              pattern=r"^[A-Za-z0-9_-]+$")]
    stock_ticks: Annotated[StrictInt, Field(ge=0, le=10 ** 9)]
    capacity_ticks: Annotated[StrictInt, Field(ge=0, le=10 ** 9)]
    policy: Literal["priority", "max_min"]
    claimants: Annotated[list["AllocationClaimant"], Field(min_length=1, max_length=50)]

    @model_validator(mode="after")
    def validate_plan(self):
        keys = [item.claimant_key for item in self.claimants]
        if len(set(keys)) != len(keys):
            raise ValueError("duplicate allocation claimant")
        return self


class AllocationClaimant(StrictModel):
    claimant_key: Annotated[StrictStr, Field(min_length=1, max_length=64,
                                             pattern=r"^(character|faction):[A-Za-z0-9_-]{1,54}$")]
    demand_ticks: Annotated[StrictInt, Field(ge=0, le=10 ** 9)]
    capacity_ticks: Annotated[StrictInt, Field(ge=0, le=10 ** 9)]
    reserved_ticks: Annotated[StrictInt, Field(ge=0, le=10 ** 9)] = 0
    eligible: StrictBool = True
    priority: Annotated[StrictInt, Field(ge=0, le=10 ** 9)] = 0

    @model_validator(mode="after")
    def validate_reservation(self):
        if self.reserved_ticks > min(self.demand_ticks, self.capacity_ticks):
            raise ValueError("allocation reservation exceeds demand or capacity")
        return self


class ReviewedProductionActionRule(ActionRule):
    """Additive opt-in, exclusively settled by the reviewed U07 runtime.

    EDEN-ADR-URE2-011: the enhanced production path is dedicated. This rule has
    no legacy costs/effects of its own; the reviewed recipe owns them. The
    execution layer must build a trusted ReplayIdentity from its real context.
    """

    reviewed_production: ProductionSpec | ProductionSpecV2

    @model_validator(mode="after")
    def exclusive_slot(self):
        if (self.requires_target or self.same_location
                or self.success_percent != 100 or not 1 <= self.minutes <= 720
                or any((self.costs, self.success_effects, self.failure_effects,
                        self.objective_check, self.objective_work,
                        self.objective_work_gate, self.objective_allocation_gate,
                        self.objective_contest,
                        self.objective_parameter_evidence))):
            raise ValueError("reviewed production requires an exclusive fixed action slot")
        return self


class EvolutionSpec(StrictModel):
    """Reviewed U09 evolution plan carried on the rule (ADR-URE2-010).

    Describes one bounded interval change on a reviewed attribute. The clock
    interval itself comes from the executor's trusted time budget, so the plan
    never asserts elapsed minutes of its own.
    """

    version: Literal[1]
    owner_key: Annotated[StrictStr, Field(min_length=1, max_length=64,
                                          pattern=r"^(character|faction):[A-Za-z0-9_-]{1,54}$")]
    attribute: Annotated[StrictStr, Field(min_length=1, max_length=64,
                                          pattern=r"^[A-Za-z0-9_-]+$")]
    unit: Annotated[StrictStr, Field(min_length=1, max_length=16,
                                     pattern=r"^[A-Za-z0-9_-]+$")]
    lower_ticks: Annotated[StrictInt, Field(ge=0, le=10 ** 9)]
    upper_ticks: Annotated[StrictInt, Field(ge=0, le=10 ** 9)]
    rate_ticks_per_minute: Annotated[StrictInt, Field(ge=1, le=10 ** 6)]
    # ADR-URE2-016: a reviewed rate may be genuinely fractional, expressed as
    # rate_ticks_per_minute / rate_scale in the reviewed unit. The denominator is
    # the existing U01 powers-of-ten scale, never an arbitrary float. Omitting the
    # field keeps the historical integer-rate behaviour, so old configuration is
    # unaffected.
    rate_scale: Annotated[StrictInt, Field(ge=1, le=10 ** 16)] = 1
    direction: Literal["increase", "decrease"]

    @model_validator(mode="after")
    def validate_bounds(self):
        if self.lower_ticks > self.upper_ticks:
            raise ValueError("evolution lower bound exceeds the upper bound")
        # The U01 quantity contract only supports powers of ten up to 10**16;
        # accepting anything else would make the reviewed rate unrepresentable
        # at settlement time instead of rejecting the configuration.
        if self.rate_scale not in _SUPPORTED_RATE_SCALES:
            raise ValueError("evolution rate scale must be a supported power of ten")
        return self


class CompositionNodeSpec(StrictModel):
    """Explicit v1 node. Kept byte-for-byte for compatibility with old worlds.

    A v1 recipe binds each stage's ``node_id`` to a sibling action rule of the same
    name. That ambiguity is exactly what v2 fixes, so v1 stays frozen and is
    explicitly labelled legacy at review time.
    """

    node_id: Annotated[StrictStr, Field(min_length=1, max_length=64,
                                        pattern=r"^[A-Za-z0-9_-]+$")]
    # ADR-URE2-015: a contest is a reviewed solver like the other three, so a
    # recipe may include it. The node id names the stage; the bound action rule
    # supplies the actual reviewed rule id.
    operation: Literal["production", "allocation", "evolution", "contest"]
    minutes: Annotated[StrictInt, Field(ge=1, le=720)]
    writes: Annotated[list[StrictStr], Field(max_length=32)] = []
    repeat: Annotated[StrictInt, Field(ge=1, le=16)] = 1


class CompositionNodeSpecV2(StrictModel):
    """Additive v2 node: ``rule_id`` is explicit and distinct from ``node_id``.

    All six reviewed families are reachable (check/contest included), plus an
    explicit time mode. A v2 recipe is content-reviewed before it can run.
    """

    node_id: Annotated[StrictStr, Field(min_length=1, max_length=64,
                                        pattern=r"^[A-Za-z0-9_-]+$")]
    rule_id: Annotated[StrictStr, Field(min_length=1, max_length=64,
                                        pattern=r"^[A-Za-z0-9_-]+$")]
    operation: Literal["production", "allocation", "evolution", "contest",
                       "progress", "check", "recipe"]
    minutes: Annotated[StrictInt, Field(ge=1, le=720)]
    writes: Annotated[list[StrictStr], Field(max_length=32)] = []
    repeat: Annotated[StrictInt, Field(ge=1, le=16)] = 1
    time_mode: Literal["elapsed", "instant", "shared_interval"] | None = None
    interval_source_node_id: StrictStr | None = None

    @model_validator(mode="after")
    def validate_time_mode(self):
        if self.time_mode == "shared_interval":
            if self.interval_source_node_id is None:
                raise ValueError("shared interval requires a parent node id")
            if self.interval_source_node_id == self.node_id:
                raise ValueError("shared interval cannot source itself")
        elif self.interval_source_node_id is not None:
            raise ValueError("only shared intervals may name a parent node")
        return self


class BranchFactSpec(StrictModel):
    """One bounded branch condition over an actually accepted typed result.

    ``fact`` names a typed property of an accepted stage. ``grade``/``outcome``
    compare against the registered family enum, never a free string or an invented
    ordinal. ``minutes``/``writes`` compare integer observations.
    """

    branch_id: Annotated[StrictStr, Field(min_length=1, max_length=64,
                                          pattern=r"^[A-Za-z0-9_-]+$")]
    source_node_id: Annotated[StrictStr, Field(min_length=1, max_length=64,
                                               pattern=r"^[A-Za-z0-9_-]+$")]
    fact: Literal["minutes", "writes", "grade", "outcome"]
    operator: Literal["eq", "ne", "lt", "le", "gt", "ge"]
    threshold: Annotated[StrictInt, Field(ge=0, le=10 ** 6)] | None = None
    enum_value: StrictStr | None = None
    when_true: Annotated[list[StrictStr], Field(max_length=32)] = []
    when_false: Annotated[list[StrictStr], Field(max_length=32)] = []

    @model_validator(mode="after")
    def validate_fact(self):
        if self.fact in ("grade", "outcome"):
            if self.operator not in ("eq", "ne"):
                raise ValueError("enum branch facts support only eq/ne membership")
            if self.threshold is not None:
                raise ValueError("enum branch facts do not use an integer threshold")
            if type(self.enum_value) is not str or not self.enum_value:
                raise ValueError("enum branch facts require an enum value")
        else:
            if self.enum_value is not None:
                raise ValueError("integer branch facts do not use an enum value")
            if self.threshold is None:
                raise ValueError("integer branch facts require a threshold")
        return self


class CompositionSpecV1(StrictModel):
    """Frozen v1 shape (identical fields and validation to the old model)."""

    version: Literal[1]
    recipe_id: Annotated[StrictStr, Field(min_length=1, max_length=64,
                                          pattern=r"^[A-Za-z0-9_-]+$")]
    nodes: Annotated[list[CompositionNodeSpec], Field(min_length=1, max_length=32)]
    edges: Annotated[list[list[StrictStr]], Field(max_length=64)] = []
    max_total_minutes: Annotated[StrictInt, Field(ge=1, le=10 ** 6)] = 720

    @model_validator(mode="after")
    def validate_plan(self):
        ids = [item.node_id for item in self.nodes]
        if len(set(ids)) != len(ids):
            raise ValueError("duplicate composition node")
        known = set(ids)
        for edge in self.edges:
            if len(edge) != 2 or edge[0] not in known or edge[1] not in known:
                raise ValueError("composition edge references an unknown node")
            if edge[0] == edge[1]:
                raise ValueError("composition self dependency rejected")
        # The docstring above promises the execution-time checks also run here.
        # They did not: cycles and parallel write conflicts were only caught when
        # the recipe executed, so an unusable reviewed recipe could be saved.
        from app.services.ure_composition import (
            COMPOSITION_VERSION, RecipeGraph, RecipeNode, StageWrites,
        )
        graph = RecipeGraph(
            COMPOSITION_VERSION, self.recipe_id,
            tuple(RecipeNode(item.node_id, item.operation, item.minutes,
                             StageWrites(tuple(item.writes)), item.repeat)
                  for item in self.nodes),
            tuple((edge[0], edge[1]) for edge in self.edges),
            self.max_total_minutes)
        graph.order()            # rejects a cycle
        graph.parallel_groups()  # rejects a parallel write conflict
        return self


class CompositionSpecV2(StrictModel):
    """Additive v2 recipe: explicit rule binding, all six families, branches."""

    version: Literal[2]
    recipe_id: Annotated[StrictStr, Field(min_length=1, max_length=64,
                                          pattern=r"^[A-Za-z0-9_-]+$")]
    nodes: Annotated[list[CompositionNodeSpecV2], Field(min_length=1, max_length=32)]
    edges: Annotated[list[list[StrictStr]], Field(max_length=64)] = []
    branches: Annotated[list[BranchFactSpec], Field(max_length=16)] = []
    max_total_minutes: Annotated[StrictInt, Field(ge=1, le=10 ** 6)] = 720

    @model_validator(mode="after")
    def validate_plan(self):
        ids = [item.node_id for item in self.nodes]
        if len(set(ids)) != len(ids):
            raise ValueError("duplicate composition node")
        known = set(ids)
        for edge in self.edges:
            if len(edge) != 2 or edge[0] not in known or edge[1] not in known:
                raise ValueError("composition edge references an unknown node")
            if edge[0] == edge[1]:
                raise ValueError("composition self dependency rejected")
        from app.services.ure_composition import (
            COMPOSITION_VERSION, RecipeGraph, RecipeNode, StageWrites,
        )
        nodes = []
        reference_only = False
        for item in self.nodes:
            if item.operation == "recipe":
                # A reference node is expanded into real family nodes at
                # execution; its own shape is validated by the expander, so it is
                # not turned into a RecipeNode here.
                reference_only = True
                continue
            kwargs = {}
            if item.time_mode is not None:
                kwargs["time_mode"] = item.time_mode
            if item.interval_source_node_id is not None:
                kwargs["interval_source_node_id"] = item.interval_source_node_id
            nodes.append(RecipeNode(item.node_id, item.operation, item.minutes,
                                    StageWrites(tuple(item.writes)), item.repeat,
                                    **kwargs))
        if reference_only:
            # Defer class/clock validation to the expanded graph; still reject an
            # obvious self-cycle here.
            if any(edge[0] == edge[1] for edge in self.edges):
                raise ValueError("composition self dependency rejected")
            return self
        graph = RecipeGraph(
            COMPOSITION_VERSION, self.recipe_id, tuple(nodes),
            tuple((edge[0], edge[1]) for edge in self.edges),
            self.max_total_minutes)
        plans = ()
        if self.branches:
            from app.services.ure_composition_branch import BranchOn, BranchPlan
            plans = tuple(
                BranchPlan(
                    item.branch_id,
                    BranchOn(item.source_node_id, item.fact, item.operator,
                             item.threshold if item.threshold is not None else 0,
                             enum_value=item.enum_value),
                    tuple(item.when_true), tuple(item.when_false))
                for item in self.branches)
            from app.services.ure_composition_branch import validate_branches
            validate_branches(graph, plans)
        branch_edges = tuple(
            (plan.condition.source_node_id, target)
            for plan in plans
            for target in (*plan.when_true, *plan.when_false))
        edges = tuple(dict.fromkeys((*graph.edges, *branch_edges)))
        if edges != graph.edges:
            graph = RecipeGraph(graph.version, graph.recipe_id, graph.nodes,
                                edges, graph.max_total_minutes)
        graph.order()
        graph.validate_time_model()
        graph.parallel_groups(plans)
        return self


CompositionSpec = Annotated[
    CompositionSpecV1 | CompositionSpecV2, Field(discriminator="version")]


class ReviewedCompositionActionRule(ActionRule):
    """Additive opt-in: one player action settles a whole reviewed recipe."""

    reviewed_composition: "CompositionSpec"

    @model_validator(mode="after")
    def exclusive_slot(self):
        if (self.requires_target or self.same_location
                or self.success_percent != 100 or not 1 <= self.minutes <= 720
                or any((self.costs, self.success_effects, self.failure_effects,
                        self.objective_check, self.objective_work,
                        self.objective_work_gate, self.objective_allocation_gate,
                        self.objective_contest,
                        self.objective_parameter_evidence))):
            raise ValueError("reviewed composition requires an exclusive fixed action slot")
        return self


class ReviewedEvolutionActionRule(ActionRule):
    """Additive opt-in, exclusively settled by the reviewed U09 runtime."""

    reviewed_evolution: "EvolutionSpec"

    @model_validator(mode="after")
    def exclusive_slot(self):
        if (self.requires_target or self.same_location
                or self.success_percent != 100 or not 1 <= self.minutes <= 720
                or any((self.costs, self.success_effects, self.failure_effects,
                        self.objective_check, self.objective_work,
                        self.objective_work_gate, self.objective_allocation_gate,
                        self.objective_contest,
                        self.objective_parameter_evidence))):
            raise ValueError("reviewed evolution requires an exclusive fixed action slot")
        return self


class ReviewedAllocationActionRule(ActionRule):
    """Additive opt-in, exclusively settled by the reviewed U08 runtime.

    EDEN-ADR-URE2-010: allocation must reach the executor with a real reviewed
    plan. The rule owns no legacy costs/effects; the plan owns the arithmetic.
    """

    reviewed_allocation: "AllocationSpec"

    @model_validator(mode="after")
    def exclusive_slot(self):
        if (self.requires_target or self.same_location
                or self.success_percent != 100 or not 1 <= self.minutes <= 720
                or any((self.costs, self.success_effects, self.failure_effects,
                        self.objective_check, self.objective_work,
                        self.objective_work_gate, self.objective_allocation_gate,
                        self.objective_contest,
                        self.objective_parameter_evidence))):
            raise ValueError("reviewed allocation requires an exclusive fixed action slot")
        return self


def production_review_keys(package):
    return {key for key, rule in package.actions.items()
            if isinstance(rule, ReviewedProductionActionRule)}


def directed_contest_keys(package):
    return {key for rule in package.actions.values() if isinstance(rule, DirectedContestActionRule)
            for key in rule.directed_contest.counter_keys}


def has_contest_review_marker(world):
    return any(e.ref.storage_key == "system:ure-contest-review-binding"
               or "eden_ure_contest_review_binding" in e.components
               for e in world.world_bible.entities)


def has_directed_contest(world):
    """Detect reserved authored marker even in malformed/unvalidated worlds."""
    raw = world.world_bible.mechanics
    actions = raw.get("actions") if isinstance(raw, dict) else None
    return ((isinstance(actions, dict) and any(isinstance(rule, dict) and
             "directed_contest" in rule for rule in actions.values()))
            or has_contest_review_marker(world))


class ContestReviewRequired(ValueError):
    """Reserved contest definition without trusted confirmed runtime review."""


def rule_effects(rule: ActionRule) -> list[Effect]:
    if isinstance(rule, GradedActionRule):
        return [e for g in rule.graded_check.settlements() for e in [*g.costs, *g.effects]]
    return [*rule.costs, *rule.success_effects, *rule.failure_effects]


class RulePackage(StrictModel):
    version: Literal[1] = 1
    attributes: dict[str, AttributeSpec | TypedAttributeSpec] = Field(default_factory=dict, max_length=128)
    actions: dict[str, ActionRule | GradedActionRule | DirectedContestActionRule | ReviewedProductionActionRule | ReviewedAllocationActionRule | ReviewedEvolutionActionRule | ReviewedCompositionActionRule] = Field(default_factory=dict, max_length=128)

    @model_validator(mode="after")
    def validate_references(self):
        for key in [*self.attributes, *self.actions]:
            if not key or len(key) > 64 or not key.isascii() or not all(
                c.isalnum() or c in "_-" for c in key
            ):
                raise ValueError("invalid rule or attribute id")
        contest_keys: set[str] = set()
        for rule_id, rule in self.actions.items():
            if isinstance(rule, ReviewedProductionActionRule) and rule.reviewed_production.version == 2:
                from app.services.ure_production_adapter import reviewed_plan
                plan = reviewed_plan(rule.reviewed_production, self.attributes)
                if set(plan.world_keys()) & protected_layered_keys(self):
                    raise RuleError("production cannot write protected layered attributes")
                if rule.minutes != rule.reviewed_production.minutes_per_batch * rule.reviewed_production.requested_batches:
                    raise RuleError("production interval must match reviewed batch duration")
            if rule.objective_allocation_gate is not None:
                validate_allocation_binding(self, rule_id, rule)
            check = rule.objective_check
            if check is not None:
                spec = self.attributes.get(check.capability_attribute)
                if (spec is None or spec.kind != "integer" or spec.unit != check.unit
                        or spec.minimum is None or spec.maximum is None
                        or not 0 <= spec.minimum <= spec.maximum <= MAX_CHECK_VALUE):
                    raise ValueError("objective check requires a bounded compatible integer capability")
                if rule.requires_target or rule.same_location or rule.success_percent != 100:
                    raise ValueError("objective check requires an actor-only rule without legacy percent RNG")
                if isinstance(check, MixedObjectiveCheckSpec):
                    validate_mixed_binding(self, check)
                if isinstance(check, LayeredObjectiveCheckSpec):
                    validate_layered_binding(self, check)
            if rule.objective_work_gate is not None and rule.objective_work is None:
                raise RuleError("work gate requires an objective work recipe")
            if rule.objective_work is not None:
                validate_work_binding(self, rule)
            if rule.objective_contest is not None:
                validate_contest_binding(self, rule)
                keys = set(rule.objective_contest.counter_keys)
                if contest_keys & keys:
                    raise RuleError("distinct contest rules require dedicated counters")
                contest_keys.update(keys)
            for condition in rule.conditions:
                spec = self.attributes.get(condition.attribute)
                if spec is None:
                    raise ValueError("unknown condition attribute")
                spec.check(condition.value)
                if condition.op in {"gte", "lte"} and spec.kind != "integer":
                    raise ValueError("ordered comparison requires integer")
            for effect in rule_effects(rule):
                spec = self.attributes.get(effect.attribute)
                if spec is None:
                    raise ValueError("unknown effect attribute")
                if effect.op == "set":
                    spec.check(effect.value)
                elif spec.kind != "integer" or type(effect.value) is not int:
                    raise ValueError("arithmetic requires integer")
                elif effect.op == "transfer" and effect.value <= 0:
                    raise ValueError("transfer amount must be positive")
            if rule.objective_parameter_evidence:
                permitted = reviewed_objective_parameters(self, rule)
                paths = [item.parameter_path for item in rule.objective_parameter_evidence]
                if len(paths) != len(set(paths)) or any(
                        item.parameter_path not in permitted
                        or permitted[item.parameter_path] != item.value
                        for item in rule.objective_parameter_evidence):
                    raise RuleError("numeric evidence must identify an exact reviewed parameter value")
            # Costs are debits only; a failed check must never create value.
            for cost in rule.costs:
                if cost.op != "add" or type(cost.value) is not int or cost.value >= 0:
                    raise ValueError("costs must be negative integer additions")
        for rule_id, rule in self.actions.items():
            if not isinstance(rule, GradedActionRule):
                continue
            # F3 uses the normalized action key as its accepted occurrence ID.
            # New graded rules must not collide with any ordinary or graded rule.
            event_key = rule_id.strip("-_")
            if not event_key or sum(k.strip("-_") == event_key for k in self.actions) != 1:
                raise RuleError("ambiguous graded action occurrence identity")
            ids = [c.source_rule_id for c in rule.graded_check.channels]
            if rule_id not in ids or len(ids) != len(set(ids)):
                raise RuleError("unique graded channels must include the action itself")
            seen = set()
            for channel in rule.graded_check.channels:
                source = self.actions.get(channel.source_rule_id)
                if (source is None or not is_v2_check(source)
                        or (isinstance(source, GradedActionRule) and source is not rule)
                        or any((source.objective_work, source.objective_work_gate,
                                source.objective_allocation_gate, source.objective_contest))
                        or channel.partial_difficulty_ticks > source.objective_check.difficulty):
                    raise RuleError("invalid graded channel source")
                space = resolve_attribute_space(self, source.objective_check.capability_attribute, "configuration")
                identity = space.definition.identity
                if identity in seen:
                    raise RuleError("duplicate graded reference space")
                seen.add(identity)
            if contest_keys.intersection(e.attribute for e in rule_effects(rule)):
                raise RuleError("graded settlement cannot change dedicated contest counters")
        reserved = directed_contest_keys(self)
        if reserved:
            owner_keys = [key for rule in self.actions.values()
                          if isinstance(rule, DirectedContestActionRule)
                          for key in rule.directed_contest.counter_keys]
            if len(owner_keys) != len(reserved) or reserved & contest_keys:
                raise RuleError("distinct contests require dedicated counter ownership")
            for key in reserved:
                spec = self.attributes.get(key)
                if (spec is None or spec.kind != "integer" or spec.minimum != 0
                        or spec.maximum is None or not 0 <= spec.maximum <= 10**12-1):
                    raise RuleError("directed contest requires bounded dedicated integer counters")
                if spec.maximum > MAX_CHECK_VALUE and spec.unit != "contest_carry":
                    raise RuleError("only explicit contest carry may exceed ordinary counter bounds")
            for rule_id, rule in self.actions.items():
                if isinstance(rule, DirectedContestActionRule):
                    event_key = rule_id.strip("-_")
                    if not event_key or sum(k.strip("-_") == event_key for k in self.actions) != 1:
                        raise RuleError("ambiguous directed contest occurrence identity")
                writes = {e.attribute for e in rule_effects(rule)}
                if rule.objective_work is not None:
                    writes.add(rule.objective_work.output_attribute)
                    writes.update(i.attribute for i in rule.objective_work.inputs)
                if rule.objective_contest is not None:
                    writes.update(rule.objective_contest.counter_keys)
                if isinstance(rule, ReviewedProductionActionRule) and rule.reviewed_production.version == 2:
                    from app.services.ure_production_adapter import multi_recipe
                    writes.update(multi_recipe(rule.reviewed_production).resources())
                if writes & reserved:
                    raise RuleError("directed contest counters require exclusive U05 settlement")
                check = rule.objective_check
                if check is not None:
                    inputs = {check.capability_attribute}
                    if isinstance(check, LayeredObjectiveCheckSpec):
                        inputs.update(check.layered_attributes.input_keys)
                    elif isinstance(check, MixedObjectiveCheckSpec):
                        inputs.update(check.mixed_attributes.input_keys)
                    if inputs & reserved:
                        raise RuleError("directed contest counters cannot alias check inputs")
        validate_protected_layered_writes(self)
        return self


def reviewed_objective_parameters(package: RulePackage, rule: ActionRule) -> dict[str, int]:
    """Explicit finite numeric leaves, never evaluate an authored path.

    Curated formula constants remain design defaults. Only reviewed-setting
    primitives permit literal source references; related authored attributes
    and action costs/effects are reviewable design choices, not source facts.
    """
    values: dict[str, int] = {}
    related: set[str] = set()

    def add(prefix, obj, names):
        for name in names:
            value = getattr(obj, name)
            if type(value) is int:
                values[f"{prefix}.{name}"] = value

    for name in ("objective_check", "objective_work_gate", "objective_allocation_gate"):
        spec = getattr(rule, name)
        if spec is not None and spec.parameter_source == "reviewed_setting":
            add(name, spec, ("difficulty", "efficiency_bp", "compatibility_bp"))
            if isinstance(spec, ObjectiveCheckV2Spec):
                add(name, spec, ("probability_exponent",))
            related.add(spec.capability_attribute)
    work = rule.objective_work
    if work is not None and work.parameter_source == "reviewed_setting":
        add("objective_work", work, ("base_rate", "efficiency_bp", "compatibility_bp",
            "yield_per_batch", "minutes_per_batch", "requested_batches", "capacity_batches"))
        related.add(work.output_attribute)
        for index, item in enumerate(work.inputs):
            related.add(item.attribute)
            add(f"objective_work.inputs.{index}", item, ("amount",))
    contest = rule.objective_contest
    if contest is not None and contest.parameter_source == "reviewed_setting":
        add("objective_contest", contest, ("objective_points", "round_budget"))
        related.update(contest.counter_keys)
        for side in ("actor", "target"):
            add(f"objective_contest.{side}", getattr(contest, side),
                ("cohort_count", "participation_cap", "points_per_round",
                 "compatibility_bp", "credit_cost", "readiness_debit_bp"))
    if not values:
        return values
    values["minutes"] = rule.minutes
    for group in ("conditions", "costs", "success_effects", "failure_effects"):
        for index, item in enumerate(getattr(rule, group)):
            related.add(item.attribute)
            add(f"{group}.{index}", item, ("value",))
    if isinstance(rule, GradedActionRule):
        # Exact source-linked numeric leaves only when the owning check uses
        # reviewed settings. A path does not itself establish source approval.
        for index, channel in enumerate(rule.graded_check.channels):
            add(f"graded_check.channels.{index}", channel, ("partial_difficulty_ticks",))
        for grade in ("executed_failure", "partial", "success"):
            settlement = getattr(rule.graded_check, grade)
            add(f"graded_check.{grade}", settlement, ("minutes",))
            for group in ("costs", "effects"):
                for index, item in enumerate(getattr(settlement, group)):
                    related.add(item.attribute)
                    add(f"graded_check.{grade}.{group}.{index}", item, ("value",))
    for key in sorted(related):
        attr = package.attributes.get(key)
        if attr is not None:
            add(f"attributes.{key}", attr, ("default", "minimum", "maximum"))
    return values


class EntityState(StrictModel):
    location_id: str | None = None
    attributes: dict[str, Scalar] = Field(default_factory=dict, max_length=128)


class MechanicsState(StrictModel):
    entities: dict[str, EntityState] = Field(default_factory=dict, max_length=512)


class RuleActionRequest(StrictModel):
    """Low-level RulePackage actor/target binding, not the generic domain request."""

    rule_id: str = Field(min_length=1, max_length=64)
    # EntityRef.storage_key allows a 48-character kind plus ":" and a 96-character ID.
    actor_id: str = Field(min_length=1, max_length=145)
    target_id: str | None = Field(default=None, max_length=145)


# Backwards-compatible name for callers using the original mechanics API.
# The generic request contract now lives in app.domain.actions.ActionRequest.
ActionRequest = RuleActionRequest


def validate_mixed_binding(package: RulePackage, check: MixedObjectiveCheckSpec) -> None:
    """Check every role against existing authored attribute definitions."""
    mixed = check.mixed_attributes
    if check.capability_attribute in mixed.input_keys:
        raise RuleError("base capability cannot also be a modifier")
    gear = package.attributes.get(mixed.gear_attribute)
    condition = package.attributes.get(mixed.condition_attribute)
    if (gear is None or gear.kind != "label" or not gear.allowed
            or len(gear.allowed) != len(set(gear.allowed))
            or set(gear.allowed) != set(mixed.gear_contributions)):
        raise RuleError("gear slot must have an exhaustive reviewed label mapping")
    if (condition is None or condition.kind != "integer" or condition.unit != "basis-point"
            or condition.minimum is None or condition.maximum is None
            or not 0 <= condition.minimum <= condition.maximum <= 20000):
        raise RuleError("condition requires bounded basis-point attribute")
    if mixed.interaction_gate is not None:
        gate = mixed.interaction_gate
        definition = package.attributes.get(gate.attribute)
        if (definition is None or definition.kind not in {"boolean", "label"}
                or (definition.kind == "label" and not definition.allowed)):
            raise RuleError("interaction gate requires a typed categorical attribute")
        definition.check(gate.value)


def resolve_attribute_space(package: RulePackage, attribute_key: str, world_id: str) -> NumericAttributeSpace:
    """Exact U03 adapter contract, no initialization or save write authority."""
    attr = package.attributes.get(attribute_key)
    if not isinstance(attr, TypedAttributeSpec):
        raise RuleError("reviewed typed attribute space required")
    if type(world_id) is not str or not 1 <= len(world_id) <= 256 or not world_id.strip():
        raise RuleError("invalid attribute world identity")
    return NumericAttributeSpace(world_id, attribute_key, attr.unit, attr.attribute_scale,
                                 attr.minimum, attr.maximum)


def validate_layered_binding(package: RulePackage, check: LayeredObjectiveCheckSpec) -> None:
    policy = check.layered_attributes
    base = package.attributes.get(check.capability_attribute)
    if (not isinstance(base, TypedAttributeSpec) or base.unit != check.unit
            or base.attribute_scale.identity != policy.scale_identity
            or check.capability_attribute in policy.input_keys):
        raise RuleError("layered base requires same reviewed channel/context/scale")
    for slot, choices in policy.gear_slots.items():
        definition = package.attributes.get(slot)
        if (definition is None or definition.kind != "label"
                or len(definition.allowed) != len(set(definition.allowed))
                or set(definition.allowed) != set(choices)):
            raise RuleError("layered gear slot requires exhaustive label mapping")
    for item in policy.equipment.values():
        definition = package.attributes.get(item.ownership_attribute)
        if definition is None or definition.kind != "boolean":
            raise RuleError("equipment requires a reviewed ownership flag")
    for key in policy.condition_attributes:
        definition = package.attributes.get(key)
        if (definition is None or definition.kind != "integer" or definition.unit != "basis-point"
                or definition.minimum is None or definition.maximum is None
                or not 0 <= definition.minimum <= definition.maximum <= 20000):
            raise RuleError("layered condition requires bounded basis-point attribute")
    for gate in policy.interaction_gates:
        definition = package.attributes.get(gate.attribute)
        if (definition is None or definition.kind not in {"boolean", "label"}
                or (definition.kind == "label" and not definition.allowed)):
            raise RuleError("layered interaction requires categorical attribute")
        definition.check(gate.value)


def protected_layered_keys(package: RulePackage) -> set[str]:
    """Only new opt-in typed/layered fields; never change legacy rule admission."""
    keys = {key for key, attr in package.attributes.items() if isinstance(attr, TypedAttributeSpec)}
    keys.update(directed_contest_keys(package))
    for rule in package.actions.values():
        check = rule.objective_check
        if isinstance(check, LayeredObjectiveCheckSpec):
            keys.add(check.capability_attribute)
            keys.update(check.layered_attributes.input_keys)
    return keys


def validate_layered_values(package: RulePackage, values: dict[str, Scalar]) -> None:
    for key in sorted(protected_layered_keys(package)):
        if key not in values:
            raise RuleError("protected layered input missing")
        package.attributes[key].check(values[key])
    # A repeated reference to the same slot in another capability channel is
    # valid. An item selected in two different slots is not, even when the
    # slots never appear together in an individual channel policy.
    selected_slots: dict[str, str] = {}
    for rule in package.actions.values():
        check = rule.objective_check
        if isinstance(check, LayeredObjectiveCheckSpec):
            for slot, item, _ in equipped_contributions(check.layered_attributes, values):
                previous = selected_slots.setdefault(item, slot)
                if previous != slot:
                    raise RuleError("duplicate equipment across layered channels")


def validate_layered_registry(package: RulePackage) -> None:
    """One scale identity and ownership identity per world, across channels."""
    scales, roles, owners, items = {}, {}, {}, {}
    def bind(registry, key, value):
        if key in registry and registry[key] != value:
            raise RuleError("conflicting layered registry identity")
        registry[key] = value

    for attr in package.attributes.values():
        if isinstance(attr, TypedAttributeSpec):
            scale = attr.attribute_scale
            bind(scales, scale.identity, (attr.unit, scale.dimension,
                 scale.quantum_mantissa, scale.quantum_scale, scale.reference_ticks))
    for rule in package.actions.values():
        check = rule.objective_check
        if not isinstance(check, LayeredObjectiveCheckSpec):
            continue
        policy = check.layered_attributes
        bind(roles, check.capability_attribute, "base")
        for key in policy.gear_slots:
            bind(roles, key, "slot")
        for key in policy.condition_attributes:
            bind(roles, key, "condition")
        for gate in policy.interaction_gates:
            bind(roles, gate.attribute, "gate")
        for item_id, item in policy.equipment.items():
            bind(roles, item.ownership_attribute, "ownership")
            bind(owners, item_id, item.ownership_attribute)
            bind(items, item.ownership_attribute, item_id)


def validate_protected_layered_writes(package: RulePackage) -> None:
    """New protected fields change only via existing explicit v2 checked effects."""
    protected = protected_layered_keys(package)
    if not protected:
        return
    validate_layered_registry(package)
    validate_layered_values(package, {key: attr.default for key, attr in package.attributes.items()})
    for rule in package.actions.values():
        writes = {item.attribute for item in rule_effects(rule)}
        if rule.objective_work is not None:
            writes.add(rule.objective_work.output_attribute)
            writes.update(item.attribute for item in rule.objective_work.inputs)
        if rule.objective_contest is not None:
            writes.update(rule.objective_contest.counter_keys)
        if protected.intersection(writes) and (
                not is_v2_check(rule) or rule.requires_target or rule.same_location
                or any((rule.objective_work, rule.objective_work_gate,
                        rule.objective_contest, rule.objective_allocation_gate))):
            raise RuleError("protected layered writes require explicit actor-only v2 checked effects")


def resolve_layered_projection(package: RulePackage, check: LayeredObjectiveCheckSpec,
                               attributes: dict[str, Scalar], *, location_id: str | None):
    """Read-only typed U04 input. No independent ownership or state mutation."""
    validate_layered_binding(package, check)
    validate_layered_values(package, attributes)
    base = package.attributes[check.capability_attribute]
    if isinstance(check.layered_attributes, LayeredCapabilityV3Spec):
        return compose_layered_capability_v3(
            check.layered_attributes, attributes[check.capability_attribute],
            scale=base.attribute_scale, unit=base.unit, values=attributes,
            location_id=location_id,
        )
    return compose_layered_capability(check.layered_attributes,
                                      attributes[check.capability_attribute],
                                      scale=base.attribute_scale, unit=base.unit,
                                      values=attributes, location_id=location_id)


def resolve_objective_check(package: RulePackage, rule: ActionRule,
                            attributes: dict[str, Scalar], *, location_id: str | None = None) -> ObjectiveCheckResult | ObjectiveCheckV2Result | None:
    """Resolve a configured check from the beginning-of-action actor snapshot."""
    check = rule.objective_check
    if check is None:
        return None
    spec = package.attributes.get(check.capability_attribute)
    if (spec is None or spec.kind != "integer" or spec.unit != check.unit
            or spec.minimum is None or spec.maximum is None
            or not 0 <= spec.minimum <= spec.maximum <= MAX_CHECK_VALUE
            or rule.requires_target or rule.same_location or rule.success_percent != 100):
        raise RuleError("invalid_objective_configuration")
    present = check.capability_attribute in attributes
    if isinstance(check, ObjectiveCheckV2Spec):
        # A v2 attempt must use materialized reviewed values, not reset defaults.
        if not present:
            raise RuleError("v2 check capability missing")
        spec.check(attributes[check.capability_attribute])
        capability = attributes[check.capability_attribute]
        if isinstance(check, MixedObjectiveCheckSpec):
            validate_mixed_binding(package, check)
            for key in check.mixed_attributes.input_keys:
                if key not in attributes:
                    raise RuleError("mixed capability input missing")
                package.attributes[key].check(attributes[key])
            capability = compose_capability(check.mixed_attributes, capability,
                                            unit=spec.unit, values=attributes,
                                            location_id=location_id).capability
            # The U01 math/trace format is unchanged. Its A is the derived
            # pre-efficiency capability; the identity binds all raw inputs.
            check = ObjectiveCheckV2Spec.model_validate(
                check.model_dump(exclude={"mixed_attributes"}))
        elif isinstance(check, LayeredObjectiveCheckSpec):
            capability = resolve_layered_projection(package, check, attributes,
                                                    location_id=location_id).capability
            # Difficulty and capability are ticks in this explicitly bound scale.
            check = ObjectiveCheckV2Spec.model_validate(check.model_dump(exclude={"layered_attributes"}))
        return compute_check_v2(check, capability, unit=spec.unit)
    value = attributes.get(check.capability_attribute, spec.default)
    spec.check(value)
    try:
        return compute_check(check, value, unit=spec.unit,
                             value_source="snapshot" if present else "configured_default")
    except ValueError as exc:
        raise RuleError("invalid_objective_input") from exc


def validate_allocation_binding(package: RulePackage, rule_id: str, rule: ActionRule) -> None:
    """Opt-in eligibility only: existing F7 opportunity owns the slot."""
    gate = rule.objective_allocation_gate
    if gate is None:
        return
    attr = package.attributes.get(gate.capability_attribute)
    if (gate.formula_version != 1 or not rule_id.startswith("opportunity_") or rule.requires_target or rule.same_location
            or rule.minutes != 0 or rule.success_percent != 100 or rule.conditions
            or rule.costs or rule.failure_effects or rule.objective_check is not None
            or rule.objective_work is not None or rule.objective_work_gate is not None
            or rule.objective_contest is not None or len(rule.success_effects) > 1
            or attr is None or attr.kind != "integer" or attr.unit != gate.unit
            or attr.minimum is None or attr.maximum is None
            or not 0 <= attr.minimum <= attr.maximum <= MAX_CHECK_VALUE):
        raise RuleError("allocation gate requires a bounded zero-time opportunity claim")
    for effect in rule.success_effects:
        if (effect.role != "actor" or effect.op != "add" or type(effect.value) is not int
                or not 1 <= effect.value <= 20 or effect.attribute == gate.capability_attribute):
            raise RuleError("allocation gate requires a separate bounded claim reward")


def resolve_present_gate(package: RulePackage, gate: ObjectiveCheckSpec,
                         attributes: dict[str, Scalar]) -> ObjectiveCheckResult:
    key = gate.capability_attribute
    attr = package.attributes.get(key)
    if attr is None or key not in attributes:
        raise RuleError("objective_gate_snapshot_missing")
    attr.check(attributes[key])
    return compute_check(gate, attributes[key], unit=attr.unit, value_source="snapshot")


def resolve_allocation_gate(package: RulePackage, rule_id: str, rule: ActionRule,
                            attributes: dict[str, Scalar]) -> ObjectiveCheckResult | None:
    gate = rule.objective_allocation_gate
    if gate is None:
        return None
    validate_allocation_binding(package, rule_id, rule)
    return resolve_present_gate(package, gate, attributes)


def validate_work_binding(package: RulePackage, rule: ActionRule) -> None:
    work = rule.objective_work
    if work is None:
        return
    if (rule.objective_check is not None or rule.requires_target or rule.same_location
            or rule.success_percent != 100 or rule.costs or rule.success_effects
            or rule.failure_effects or rule.minutes == 0):
        raise RuleError("objective work must own its exact costs, effects and duration")
    bindings = [(work.output_attribute, work.output_unit),
                *((x.attribute, x.unit) for x in work.inputs)]
    for key, unit in bindings:
        attr = package.attributes.get(key)
        if (attr is None or attr.kind != "integer" or attr.unit != unit
                or attr.minimum != 0 or attr.maximum is None
                or not 0 <= attr.maximum <= MAX_CHECK_VALUE):
            raise RuleError("objective work requires bounded compatible nonnegative attributes")
    gate = rule.objective_work_gate
    if gate is not None:
        attr = package.attributes.get(gate.capability_attribute)
        if (gate.formula_version != 1 or attr is None or attr.kind != "integer" or attr.unit != gate.unit
                or attr.minimum is None or attr.maximum is None
                or not 0 <= attr.minimum <= attr.maximum <= MAX_CHECK_VALUE):
            raise RuleError("work gate requires a bounded compatible integer capability")


def resolve_objective_work(package: RulePackage, rule: ActionRule,
                           attributes: dict[str, Scalar]) -> ObjectiveWorkResult | None:
    work = rule.objective_work
    if work is None:
        return None
    validate_work_binding(package, rule)
    keys = [work.output_attribute, *(x.attribute for x in work.inputs)]
    values = {}
    for key in keys:
        attr = package.attributes[key]
        value = attributes.get(key, attr.default)
        attr.check(value)
        values[key] = value
    try:
        # URE-04 fixed two-stage composition: a read-only, zero-time entry
        # Check on the same original snapshot, then the existing Work solver.
        gate_result = None
        gate = rule.objective_work_gate
        if gate is not None:
            gate_result = resolve_present_gate(package, gate, attributes)
            if not gate_result.success:
                raise RuleError("work_gate_not_met")
        result = compute_work(work, values, output_max=package.attributes[work.output_attribute].maximum,
                              requested_minutes=rule.minutes,
                              defaulted=tuple(key for key in keys if key not in attributes))
        if gate_result is not None:
            result = replace(result, entry_gate=gate_result)
            if len(result.public_summary()) > 500:
                raise RuleError("work_gate_report_too_long")
        return result
    except RuleError:
        raise
    except ValueError as exc:
        raise RuleError("invalid_objective_work_input") from exc


def validate_contest_binding(package: RulePackage, rule: ActionRule) -> None:
    contest = rule.objective_contest
    if contest is None:
        return
    if (rule.objective_check is not None or rule.objective_work is not None
            or not rule.requires_target or not rule.distinct_target or not rule.same_location
            or rule.success_percent != 100 or rule.costs or rule.success_effects
            or rule.failure_effects or rule.minutes != contest.round_budget):
        raise RuleError("contest requires fixed co-present target and exclusive counter settlement")
    bindings = [(contest.score_attribute, "contest_point", contest.objective_points),
                (contest.credit_attribute, "contest_credit", None)]
    if contest.readiness_attribute is not None:
        bindings.append((contest.readiness_attribute, "contest_readiness_bp", 10000))
    for key, unit, cap in bindings:
        attr = package.attributes.get(key)
        if (attr is None or attr.kind != "integer" or attr.unit != unit
                or attr.minimum != 0 or attr.maximum is None
                or not 0 <= attr.maximum <= MAX_CHECK_VALUE
                or (cap is not None and attr.maximum != cap)):
            raise RuleError("contest requires bounded dedicated score and credit attributes")


def resolve_objective_contest(package: RulePackage, rule: ActionRule,
                              actor: dict[str, Scalar], target: dict[str, Scalar],
                              *, target_key: str | None) -> ContestResult | None:
    contest = rule.objective_contest
    if contest is None:
        return None
    validate_contest_binding(package, rule)
    if target_key != contest.target_key:
        raise RuleError("contest target identity mismatch")

    try:
        return compute_contest(contest, read_contest_counters(package, contest, actor),
                               read_contest_counters(package, contest, target))
    except ValueError as exc:
        raise RuleError("invalid contest snapshot") from exc


def read_contest_counters(package: RulePackage, contest: ObjectiveContestSpec,
                          values: dict[str, Scalar]) -> ContestCounters:
    result = []
    for key in contest.counter_keys:
        attr = package.attributes[key]
        # Initial world creation materializes these values; later missing or
        # corrupt values must never silently reset a match.
        if key not in values:
            raise RuleError("contest counter missing")
        value = values[key]
        attr.check(value)
        result.append(value)
    return ContestCounters(*result)


@dataclass(frozen=True)
class ActionResult:
    status: Literal["blocked", "success", "failure"]
    state: MechanicsState
    minutes: int
    reason: str = ""
    replay: ReplaySample | None = None


def is_v2_check(rule: ActionRule) -> bool:
    return isinstance(rule.objective_check, ObjectiveCheckV2Spec)


def v2_check_inputs(package: RulePackage, rule: ActionRule,
                    attributes: dict[str, Scalar]) -> dict[str, Scalar]:
    """Exact required actor snapshot: includes gates, costs, both effect branches."""
    if not is_v2_check(rule):
        raise RuleError("expected v2 check")
    keys = {rule.objective_check.capability_attribute}
    if isinstance(rule.objective_check, MixedObjectiveCheckSpec):
        keys.update(rule.objective_check.mixed_attributes.input_keys)
    keys.update(protected_layered_keys(package))
    validate_layered_values(package, attributes)
    for item in [*rule.conditions, *rule_effects(rule)]:
        keys.add(item.attribute)
    values = {}
    for key in sorted(keys):
        if key not in attributes or key not in package.attributes:
            raise RuleError("v2 check input missing")
        package.attributes[key].check(attributes[key])
        values[key] = attributes[key]
    return values


def _check_digest(value) -> str:
    return sha256(json.dumps(value, sort_keys=True, ensure_ascii=True,
                            separators=(",", ":")).encode("ascii")).hexdigest()


def _v2_check_digests(package: RulePackage, rule_id: str, attributes: dict[str, Scalar],
                      location_id: str | None) -> tuple[str, str]:
    rule = package.actions[rule_id]
    values = v2_check_inputs(package, rule, attributes)
    if not location_id:
        raise RuleError("v2 check location missing")
    config = [package.version, rule_id, rule.model_dump(mode="json"),
              rule.objective_check.model_dump(mode="json"),
              {k: package.attributes[k].model_dump(mode="json") for k in values}]
    if protected_layered_keys(package):
        # All post-branch equipment constraints used in validation are bound.
        config.append({key: other.objective_check.model_dump(mode="json")
                       for key, other in sorted(package.actions.items())
                       if isinstance(other.objective_check, LayeredObjectiveCheckSpec)})
    return _check_digest([location_id, values]), _check_digest(config)


def check_replay_identity(package: RulePackage, rule_id: str, attributes: dict[str, Scalar],
                          location_id: str | None, *, world_id: str,
                          scope: tuple[str, str] | None, attempt_id: str,
                          actor_key: str) -> ReplayIdentity:
    """Build from trusted current snapshot/scope, never from model parameters."""
    if not isinstance(scope, tuple) or len(scope) != 2:
        raise RuleError("trusted v2 replay scope required")
    snapshot, config = _v2_check_digests(package, rule_id, attributes, location_id)
    return ReplayIdentity(world_id, scope[0], scope[1], attempt_id, actor_key,
                          "check", 2, snapshot, config)


def _prepare_v2_branches(package: RulePackage, current: MechanicsState, request: RuleActionRequest):
    """Verify every reachable branch via the existing atomic effect interpreter.

    Only detached copies use deterministic branches; never reconfigure the
    actual world/rule. Hard gates/costs/invalid effects fail before sampling.
    """
    rule = package.actions[request.rule_id]
    if (isinstance(rule, GradedActionRule) or not is_v2_check(rule) or rule.requires_target or rule.same_location
            or request.target_id is not None or rule.success_percent != 100
            or any((rule.objective_work, rule.objective_work_gate,
                    rule.objective_allocation_gate, rule.objective_contest))):
        raise RuleError("invalid v2 check binding")
    actor = current.entities[request.actor_id]
    _v2_check_digests(package, request.rule_id, actor.attributes, actor.location_id)
    check = resolve_objective_check(package, rule, actor.attributes, location_id=actor.location_id)
    if not isinstance(check, ObjectiveCheckV2Result):
        raise RuleError("invalid v2 check result")
    outcomes = []
    if check.probability.numerator < check.probability.denominator:
        outcomes.append(False)
    if check.probability.numerator > 0:
        outcomes.append(True)
    candidates = {}
    for success in outcomes:
        branch_rule = rule.model_copy(update={"objective_check": None,
                                             "success_percent": 100 if success else 0})
        branch_package = package.model_copy(update={"actions": {
            **package.actions, request.rule_id: branch_rule}})
        candidate = execute_action(branch_package, current, request, seed=0)
        if candidate.status != ("success" if success else "failure"):
            raise RuleError("v2 check branch blocked:" + candidate.reason)
        validate_layered_values(package, candidate.state.entities[request.actor_id].attributes)
        candidates[success] = candidate
    return check, candidates


def probe_v2_check(package: RulePackage, current: MechanicsState, request: RuleActionRequest) -> bool:
    """Read-only eligibility, never returns an actual chosen result or draws."""
    try:
        _, candidates = _prepare_v2_branches(package, current, request)
        return all(result.minutes > 0 or result.state != current for result in candidates.values())
    except (ValueError, TypeError, KeyError):
        return False


def execute_action(
    package: RulePackage,
    current: MechanicsState,
    request: RuleActionRequest,
    *,
    seed: int,
    replay_identity: ReplayIdentity | None = None,
) -> ActionResult:
    """Apply a configured action to a copy; blocked actions have no effects.

    Randomness is supplied by a trusted caller (not the model).
    Both successful and unsuccessful attempts pay defined costs.
    Invalid effect sequences are rejected atomically, never partially committed.
    """
    rule = package.actions.get(request.rule_id)
    if rule is None:
        return ActionResult("blocked", current.model_copy(deep=True), 0, "unknown_rule")
    if isinstance(rule, GradedActionRule):
        return ActionResult("blocked", current.model_copy(deep=True), 0, "graded settlement requires trusted runtime")
    if isinstance(rule, DirectedContestActionRule):
        return ActionResult("blocked", current.model_copy(deep=True), 0, "directed contest requires trusted reviewed runtime")
    if isinstance(rule, ReviewedProductionActionRule) and rule.reviewed_production.version == 2:
        return ActionResult("blocked", current.model_copy(deep=True), 0, "multi-resource production requires trusted reviewed runtime")
    if request.actor_id not in current.entities:
        return ActionResult("blocked", current.model_copy(deep=True), 0, "unknown_actor")
    if rule.requires_target:
        if request.target_id not in current.entities:
            return ActionResult("blocked", current.model_copy(deep=True), 0, "unknown_target")
        if rule.distinct_target and request.target_id == request.actor_id:
            return ActionResult("blocked", current.model_copy(deep=True), 0, "same_entity")
    elif request.target_id is not None:
        return ActionResult("blocked", current.model_copy(deep=True), 0, "unexpected_target")

    if is_v2_check(rule):
        try:
            if not isinstance(replay_identity, ReplayIdentity):
                raise RuleError("trusted v2 replay identity required")
            actor = current.entities[request.actor_id]
            snapshot, config = _v2_check_digests(package, request.rule_id, actor.attributes, actor.location_id)
            if (replay_identity.actor_key != request.actor_id or replay_identity.node_id != "check"
                    or replay_identity.formula_version != 2 or replay_identity.snapshot_digest != snapshot
                    or replay_identity.configuration_digest != config):
                raise RuleError("v2 check replay identity mismatch")
            check, candidates = _prepare_v2_branches(package, current, request)
            sample = sample_replay(check.probability, replay_identity)
            return replace(candidates[sample.accepted], replay=sample)
        except (ValueError, TypeError, KeyError) as exc:
            return ActionResult("blocked", current.model_copy(deep=True), 0, str(exc))

    state = current.model_copy(deep=True)
    roles = {"actor": request.actor_id, "target": request.target_id}

    def entity(role: Role) -> EntityState:
        entity_id = roles[role]
        if entity_id is None:
            raise RuleError("missing role")
        return state.entities[entity_id]

    def read(role: Role, attribute: str) -> Scalar:
        spec = package.attributes[attribute]
        value = entity(role).attributes.get(attribute, spec.default)
        spec.check(value)
        return value

    def write(role: Role, attribute: str, value: Scalar) -> None:
        package.attributes[attribute].check(value)
        entity(role).attributes[attribute] = value

    def apply(effect: Effect) -> None:
        old = read(effect.role, effect.attribute)
        if effect.op == "set":
            write(effect.role, effect.attribute, effect.value)
        elif effect.op == "add":
            write(effect.role, effect.attribute,
                  checked_integer_add(package.attributes[effect.attribute], old, effect.value))
        else:
            other: Role = "target" if effect.role == "actor" else "actor"
            if roles[effect.role] == roles[other]:
                raise RuleError("cannot transfer to self")
            recipient = read(other, effect.attribute)
            if old < effect.value:
                raise RuleError("insufficient transferable balance")
            write(effect.role, effect.attribute, old - effect.value)
            write(other, effect.attribute, recipient + effect.value)

    try:
        if rule.same_location:
            location = entity("actor").location_id
            if location is None or location != entity("target").location_id:
                raise RuleError("not_co_present")
        for condition in rule.conditions:
            actual = read(condition.role, condition.attribute)
            wanted = condition.value
            if condition.op == "eq":
                passed = actual == wanted
            elif condition.op == "ne":
                passed = actual != wanted
            elif condition.op == "gte":
                passed = actual >= wanted
            else:
                passed = actual <= wanted
            if not passed:
                raise RuleError(f"condition_failed:{condition.attribute}")
        # Compute from pre-cost attributes, after hard conditions. An executed
        # failed check still pays ordinary configured costs; invalid effects
        # and unaffordable costs roll back the whole private candidate.
        if rule.objective_contest is not None:
            contest = resolve_objective_contest(
                package, rule, entity("actor").attributes, entity("target").attributes,
                target_key=request.target_id,
            )
            if not contest.executed:
                raise RuleError(f"objective_contest_blocked:{contest.outcome}")
            for role, counters in (("actor", contest.actor_after), ("target", contest.target_after)):
                for key, value in counters.attributes(contest.spec).items():
                    write(role, key, value)
            # Success here means the reviewed contest interval settled, not a win.
            return ActionResult("success", state, contest.rounds)
        work = resolve_objective_work(package, rule, entity("actor").attributes)
        if work is not None:
            if not work.executed:
                raise RuleError(f"objective_work_blocked:{work.limit}")
            for key, value in work.after:
                write("actor", key, value)
            return ActionResult("success", state, work.minutes)
        allocation = resolve_allocation_gate(package, request.rule_id, rule, entity("actor").attributes)
        if allocation is not None and not allocation.success:
            raise RuleError("allocation_gate_not_met")
        check = resolve_objective_check(package, rule, entity("actor").attributes)
        for cost in rule.costs:
            apply(cost)
        # The endpoints of the probability interval have exactly one reachable
        # outcome. Preserve the existing seed-dependent draw for interior
        # probabilities; deterministic eligibility probes need no draw at all.
        if check is not None:
            success = check.success
        elif rule.success_percent in (0, 100):
            success = rule.success_percent == 100
        else:
            # Preserve the legacy draw domain, generator, seed and threshold.
            chance = Probability(rule.success_percent, 100)
            success = chance.accepts(Random(seed).randrange(chance.denominator))
        for effect in rule.success_effects if success else rule.failure_effects:
            apply(effect)
        return ActionResult("success" if success else "failure", state, rule.minutes)
    except RuleError as exc:
        return ActionResult("blocked", current.model_copy(deep=True), 0, str(exc))
