"""URE-02: pure, bounded progress and production calculations.

Integer effect units (authors may choose fixed-point ticks), whole minutes and
whole batches. No state writes, scheduling, provider or hidden input.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictInt, model_validator

from app.services.objective_resolution import DENOMINATOR, MAX_CHECK_VALUE, ObjectiveCheckResult
from app.services.ure_math import Quantity, integrate_rate


class WorkInput(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)
    attribute: str = Field(min_length=1, max_length=24, pattern=r"^[A-Za-z0-9_-]+$")
    unit: str = Field(min_length=1, max_length=16, pattern=r"^[A-Za-z0-9_-]+$")
    amount: StrictInt = Field(gt=0, le=MAX_CHECK_VALUE)


class GradedOutput(BaseModel):
    """One reviewed production grade with its own bounded yield."""

    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)
    grade: str = Field(min_length=1, max_length=24, pattern=r"^[A-Za-z0-9_-]+$")
    weight: StrictInt = Field(ge=0, le=10000)
    yield_per_batch: StrictInt = Field(gt=0, le=MAX_CHECK_VALUE)


class ObjectiveWorkSpec(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)
    kind: Literal["progress", "production"]
    formula_version: Literal[1] = 1
    profile_version: str = Field(min_length=1, max_length=32, pattern=r"^[A-Za-z0-9_-]+$")
    output_attribute: str = Field(min_length=1, max_length=24, pattern=r"^[A-Za-z0-9_-]+$")
    output_unit: str = Field(min_length=1, max_length=16, pattern=r"^[A-Za-z0-9_-]+$")
    inputs: list[WorkInput] = Field(default_factory=list, max_length=3)
    base_rate: StrictInt | None = Field(default=None, ge=0, le=MAX_CHECK_VALUE)
    efficiency_bp: StrictInt = Field(default=10000, ge=0, le=20000)
    compatibility_bp: StrictInt = Field(default=10000, ge=0, le=20000)
    yield_per_batch: StrictInt | None = Field(default=None, gt=0, le=MAX_CHECK_VALUE)
    minutes_per_batch: StrictInt | None = Field(default=None, gt=0, le=720)
    requested_batches: StrictInt | None = Field(default=None, gt=0, le=720)
    capacity_batches: StrictInt | None = Field(default=None, gt=0, le=720)
    parameter_source: Literal["curated_default", "reviewed_setting"]
    source_note: str = Field(min_length=1, max_length=120)
    public_trace: StrictBool
    # U07 enrichment (ADR-URE2-009): optional multi-grade production plan.
    # Absent keeps the historical single-output behaviour byte-identically.
    graded_outputs: list["GradedOutput"] | None = None
    failure_authorized: StrictBool = False

    @model_validator(mode="after")
    def validate_graded_outputs(self):
        if self.graded_outputs is None:
            return self
        if self.kind != "production":
            raise ValueError("graded outputs require a production work spec")
        if not 1 <= len(self.graded_outputs) <= 3:
            raise ValueError("graded outputs must be one to three entries")
        grades = [item.grade for item in self.graded_outputs]
        if len(set(grades)) != len(grades):
            raise ValueError("duplicate graded output")
        if sum(item.weight for item in self.graded_outputs) > 10000:
            raise ValueError("graded output weights exceed the basis-point sum")
        return self

    @model_validator(mode="after")
    def validate_contract(self):
        ids = [self.output_attribute, *(x.attribute for x in self.inputs)]
        if len(ids) != len(set(ids)) or not self.public_trace or not self.source_note.strip():
            raise ValueError("work requires distinct attributes and public reviewed inputs")
        batch_fields = (self.yield_per_batch, self.minutes_per_batch,
                        self.requested_batches, self.capacity_batches)
        if self.kind == "progress":
            if self.base_rate is None or any(x is not None for x in batch_fields):
                raise ValueError("progress fields conflict")
            if Quantity(self.base_rate, 1, self.output_unit).scaled(
                    self.efficiency_bp, self.compatibility_bp).mantissa % DENOMINATOR:
                raise ValueError("choose finer integer progress units for exact per-minute rate")
        elif (self.base_rate is not None or any(x is None for x in batch_fields)
              or self.efficiency_bp != 10000 or self.compatibility_bp != 10000):
            raise ValueError("production requires fixed integer batch fields")
        return self

    @property
    def rate(self) -> int:
        return Quantity(self.base_rate or 0, 1, self.output_unit).scaled(
            self.efficiency_bp, self.compatibility_bp).floor()

    def effect_bound(self, minutes: int) -> int:
        # Conservative legacy routing guard, not arithmetic across resource units.
        if self.kind == "progress":
            return minutes * (self.rate + sum(x.amount for x in self.inputs))
        n = min(self.requested_batches, self.capacity_batches, minutes // self.minutes_per_batch)
        return n * (self.yield_per_batch + sum(x.amount for x in self.inputs))


@dataclass(frozen=True)
class ObjectiveWorkResult:
    spec: ObjectiveWorkSpec
    before: tuple[tuple[str, int], ...]
    after: tuple[tuple[str, int], ...]
    defaulted: tuple[str, ...]
    minutes: int
    requested_minutes: int
    batches: int
    limit: str
    entry_gate: ObjectiveCheckResult | None = None
    graded: tuple[dict, ...] = ()

    @property
    def executed(self) -> bool:
        return self.minutes > 0

    def public_summary(self) -> str:
        before = dict(self.before)
        units = {self.spec.output_attribute: self.spec.output_unit,
                 **{x.attribute: x.unit for x in self.spec.inputs}}
        changes = "；".join(
            f"{key}={before[key]}→{value} {units[key]}"
            + ("(初值)" if key in self.defaulted else "")
            for key, value in self.after
        )
        detail = (f"速率={self.spec.rate}/分钟" if self.spec.kind == "progress"
                  else f"批次={self.batches}/{self.spec.requested_batches}")
        source = "设计默认" if self.spec.parameter_source == "curated_default" else "审核设定"
        gate_trace = self.entry_gate.public_summary() if self.entry_gate is not None else ""
        return gate_trace + (f"【URE Work-v1/{self.spec.profile_version}；{self.spec.kind}；{source}；"
                f"{detail}；时间={self.minutes}/{self.requested_minutes}分钟；"
                f"{self.limit}；{changes}】")


def compute_work(spec: ObjectiveWorkSpec, values: dict[str, int], *,
                 output_max: int, requested_minutes: int,
                 defaulted: tuple[str, ...] = ()) -> ObjectiveWorkResult:
    spec = ObjectiveWorkSpec.model_validate(spec.model_dump())
    keys = [spec.output_attribute, *(x.attribute for x in spec.inputs)]
    if (set(values) != set(keys) or any(type(v) is not int or not 0 <= v <= MAX_CHECK_VALUE
                                        for v in values.values())
            or type(output_max) is not int or not values[keys[0]] <= output_max <= MAX_CHECK_VALUE
            or type(requested_minutes) is not int or not 1 <= requested_minutes <= 720
            or not set(defaulted) <= set(keys)):
        raise ValueError("invalid work snapshot or time budget")
    before = tuple((key, values[key]) for key in keys)
    room = output_max - values[keys[0]]
    resource_caps = [values[x.attribute] // x.amount for x in spec.inputs]
    if spec.kind == "progress":
        rate = spec.rate
        limits = [(requested_minutes, "time_budget"), *[(n, "resource_limit") for n in resource_caps],
                  ((room + rate - 1) // rate if rate else 0, "target_capacity" if rate else "zero_rate")]
        minutes, limit = min(limits, key=lambda item: item[0])
        gain = min(room, integrate_rate(Quantity(rate, 1, spec.output_unit), minutes).whole)
        batches = 0
        debit_units = minutes
    else:
        limits = [(spec.requested_batches, "requested_batches"), (spec.capacity_batches, "batch_capacity"),
                  (requested_minutes // spec.minutes_per_batch, "time_budget"),
                  (room // spec.yield_per_batch, "target_capacity"),
                  *[(n, "resource_limit") for n in resource_caps]]
        batches, limit = min(limits, key=lambda item: item[0])
        gain = batches * spec.yield_per_batch
        minutes = batches * spec.minutes_per_batch
        debit_units = batches
    after = dict(before)
    graded = None
    if spec.graded_outputs is not None:
        # U07 multi-grade production (ADR-URE2-009): every batch lands on one
        # reviewed grade. Selection is deterministic over the batch index using
        # the reviewed weights, so a replay reproduces the same grades exactly;
        # no RNG and no provider involvement.
        graded = _select_grades(spec.graded_outputs, batches)
        after[keys[0]] += sum(item["amount"] for item in graded)
    else:
        after[keys[0]] += gain
    for item in spec.inputs:
        after[item.attribute] -= debit_units * item.amount
    return ObjectiveWorkResult(spec, before, tuple(after.items()), defaulted,
                               minutes, requested_minutes, batches, limit,
                               graded=tuple(graded) if graded is not None else ())


def _select_grades(outputs, batches):
    """Deterministic weighted grade assignment over a batch index.

    ``weight`` is expressed in basis points of a 10000 sum. Batch ``i`` selects
    the grade whose cumulative weight first exceeds the rotating position
    ``(i * 10000 // batches) % 10000``; with a single grade every batch uses it.
    """
    total = sum(item.weight for item in outputs)
    if total <= 0:
        raise ValueError("graded outputs require a positive total weight")
    cumulative = []
    running = 0
    for item in outputs:
        running += item.weight
        cumulative.append((running, item))
    picks = []
    for index in range(batches):
        point = (index * 10000 // batches) % total
        for edge, item in cumulative:
            if point < edge:
                picks.append({"grade": item.grade,
                              "amount": item.yield_per_batch})
                break
    return picks
