"""URE 2.0 U06: detached stage-limited progress candidates.

Extend the actual URE1 ObjectiveWorkSpec/compute_work (integer specialization)
and U01 Quantity/integrate_rate. No scheduler, state writes, RNG, provider,
authorization, or second clock. Only trusted F2/F3 consumers may bind the
reviewed plan, actual source values, rate mapping, gates and accepted interval.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, replace
from hashlib import sha256
import json
import re
from typing import Literal

from app.domain.entities import EntityRef
from app.services.objective_resolution import MAX_CHECK_VALUE
from app.services.objective_work import ObjectiveWorkSpec, compute_work
from app.services.rule_engine import RulePackage, validate_work_binding
from app.services.ure_math import Quantity, integrate_rate, MAX_INTERVAL_MINUTES, MAX_SCALE

PROGRESS_FORMULA_VERSION = 2
PROGRESS_CANDIDATE_DOMAIN = "eden/ure2/progress-candidate-v2"
MAX_STAGES = 32
MAX_ABSOLUTE_MINUTE = 2**53 - 1


def _int(value: int, lo: int, hi: int) -> None:
    if type(value) is not int or not lo <= value <= hi:
        raise ValueError("invalid bounded progress integer")


def _id(value: str, limit: int = 256) -> None:
    if (type(value) is not str or not 1 <= len(value) <= limit
            or not value.strip() or not value.isprintable()):
        raise ValueError("invalid progress identity")


def _digest_string(value: str) -> None:
    if type(value) is not str or not re.fullmatch(r"[0-9a-f]{64}", value):
        raise ValueError("invalid progress binding digest")


def _hash(value) -> str:
    return sha256(json.dumps(value, ensure_ascii=True, sort_keys=True,
                             separators=(",", ":")).encode("ascii")).hexdigest()


@dataclass(frozen=True)
class ProgressIdentity:
    """Stable project identity in an existing trusted saved/ephemeral scope."""
    world_id: str
    scope_kind: Literal["saved", "ephemeral"]
    scope_id: str
    actor_key: str
    project_id: str

    def __post_init__(self):
        for value in (self.world_id, self.scope_id, self.project_id):
            _id(value)
        _id(self.actor_key, 145)
        if (self.scope_kind not in ("saved", "ephemeral")
                or self.scope_kind == "ephemeral" and self.scope_id != "ephemeral"):
            raise ValueError("invalid progress scope")
        kind, sep, entity_id = self.actor_key.partition(":")
        if not sep or kind not in ("character", "faction"):
            raise ValueError("canonical actor identity required")
        if EntityRef(kind=kind, id=entity_id).storage_key != self.actor_key:
            raise ValueError("invalid actor identity")


@dataclass(frozen=True)
class ProgressPlan:
    """Private reviewed adapter inputs, not a new RulePackage or public schema.

    stage_targets are cumulative integer ticks of the existing Work output.
    The final target may be below its reviewed attribute maximum.
    rate_binding is the backend-owned digest of the reviewed mapping from
    capability/skill/labor/efficiency to output ticks per minute, including
    world-relative scale and output quantum. It is not a permission token.
    """
    identity: ProgressIdentity
    rule_id: str
    stage_targets: tuple[int, ...]
    carry_scale: int
    rate_binding: str

    def __post_init__(self):
        if not isinstance(self.identity, ProgressIdentity):
            raise ValueError("typed progress identity required")
        if type(self.rule_id) is not str or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", self.rule_id):
            raise ValueError("invalid work rule identity")
        if (type(self.stage_targets) is not tuple
                or not 1 <= len(self.stage_targets) <= MAX_STAGES):
            raise ValueError("bounded progress stages required")
        previous = 0
        for target in self.stage_targets:
            _int(target, previous+1, MAX_CHECK_VALUE)
            previous = target
        # Reuse U01's exact decimal scale validation (including bool rejection).
        Quantity(0, self.carry_scale, "tick")
        _digest_string(self.rate_binding)


@dataclass(frozen=True)
class ProgressRate:
    """Already-projected output raw ticks/minute; never a physical unit guess.

    U02/U03/controller must convert a physical effect rate through the exact
    approved output quantum and apply each modifier once before this call.
    The quantity unit is the existing Work output_unit; time basis is minute.
    """
    ticks_per_minute: Quantity
    binding_digest: str

    def __post_init__(self):
        if not isinstance(self.ticks_per_minute, Quantity):
            raise ValueError("typed progress rate required")
        _digest_string(self.binding_digest)


@dataclass(frozen=True)
class ProgressCheckpoint:
    """Candidate checkpoint metadata, never the authoritative progress store.

    progress_witness is compared to the real raw attribute, not used as a
    source of progress. Carry belongs to the bound plan/output scale only.
    The controller must persist the checkpoint with the same atomic accepted
    state/time transaction, and never manufacture it from a stale snapshot.
    """
    identity: ProgressIdentity
    configuration_digest: str
    progress_witness: int
    carry: int
    last_end_minute: int
    last_attempt_id: str | None = None
    version: int = PROGRESS_FORMULA_VERSION

    def __post_init__(self):
        if not isinstance(self.identity, ProgressIdentity):
            raise ValueError("typed progress checkpoint required")
        _digest_string(self.configuration_digest)
        _int(self.progress_witness, 0, MAX_CHECK_VALUE)
        _int(self.carry, 0, MAX_SCALE-1)
        _int(self.last_end_minute, 0, MAX_ABSOLUTE_MINUTE)
        _int(self.version, PROGRESS_FORMULA_VERSION, PROGRESS_FORMULA_VERSION)
        if self.last_attempt_id is not None:
            _id(self.last_attempt_id)


@dataclass(frozen=True)
class ProgressRequest:
    """Time ceilings already admitted by the controller, not extra time grants.

    interruption_minutes is time until a known interruption, 0 when paused.
    actor_minutes and capacity_minutes are reviewed permitted interval caps;
    labor/skill affect the supplied rate, not an extra hidden multiplier.
    eligible is the trusted result of the existing entry/precondition gates.
    """
    attempt_id: str
    start_minute: int
    requested_minutes: int
    actor_minutes: int
    capacity_minutes: int
    interruption_minutes: int
    eligible: bool

    def __post_init__(self):
        _id(self.attempt_id)
        _int(self.start_minute, 0, MAX_ABSOLUTE_MINUTE)
        _int(self.requested_minutes, 1, MAX_INTERVAL_MINUTES)
        for amount in (self.actor_minutes, self.capacity_minutes, self.interruption_minutes):
            _int(amount, 0, MAX_INTERVAL_MINUTES)
        if type(self.eligible) is not bool:
            raise ValueError("trusted eligibility must be boolean")


@dataclass(frozen=True)
class ProgressResult:
    status: Literal["blocked", "ongoing", "stage_complete", "complete"]
    before: tuple[tuple[str, int], ...]
    after: tuple[tuple[str, int], ...]
    checkpoint_before: ProgressCheckpoint
    checkpoint_after: ProgressCheckpoint
    stage_index: int | None
    stage_target: int | None
    gain_ticks: int
    minutes: int
    requested_minutes: int
    start_minute: int
    end_minute: int
    rate: Quantity
    limits: tuple[str, ...]
    clipped_subticks: int
    commitment: str
    version: int = PROGRESS_FORMULA_VERSION


def _bind(package: RulePackage, plan: ProgressPlan):
    """Validate the real Work recipe and bounds via existing RulePackage."""
    if not isinstance(package, RulePackage) or not isinstance(plan, ProgressPlan):
        raise ValueError("reviewed RulePackage and progress plan required")
    package = RulePackage.model_validate(package.model_dump())
    rule = package.actions.get(plan.rule_id)
    if rule is None or rule.objective_work is None:
        raise ValueError("reviewed work rule missing")
    validate_work_binding(package, rule)
    spec = rule.objective_work
    if not isinstance(spec, ObjectiveWorkSpec) or spec.kind != "progress":
        raise ValueError("U06 cannot run production or arbitrary effects")
    keys = (spec.output_attribute, *(x.attribute for x in spec.inputs))
    bounds = {key: package.attributes[key] for key in keys}
    if plan.stage_targets[-1] > bounds[spec.output_attribute].maximum:
        raise ValueError("stage target exceeds reviewed progress capacity")
    # Include full reviewed package config: conditions/gates and related
    # capability/source changes must not silently reuse an old checkpoint.
    config = _hash([PROGRESS_CANDIDATE_DOMAIN, asdict(plan), package.model_dump(mode="json")])
    return rule, spec, keys, bounds, config


def _values(keys, bounds, values: dict[str, int]) -> tuple[tuple[str, int], ...]:
    if type(values) is not dict or set(values) != set(keys):
        raise ValueError("exact materialized work snapshot required; no defaults")
    for key in keys:
        _int(values[key], 0, MAX_CHECK_VALUE)
        bounds[key].check(values[key])
    return tuple((key, values[key]) for key in keys)


def begin_progress(package: RulePackage, plan: ProgressPlan, values: dict[str, int],
                   *, created_minute: int) -> ProgressCheckpoint:
    """Create only for a newly authorized activity, never resume/migrate a save.

    The caller must establish absence of an existing activity/checkpoint.
    Any reviewed initial progress comes from the actual raw output attribute.
    """
    _int(created_minute, 0, MAX_ABSOLUTE_MINUTE)
    _, spec, keys, bounds, config = _bind(package, plan)
    before = dict(_values(keys, bounds, values))
    current = before[spec.output_attribute]
    if current > plan.stage_targets[-1]:
        raise ValueError("progress outside project target")
    return ProgressCheckpoint(plan.identity, config, current, 0, created_minute)


def legacy_progress_rate(spec: ObjectiveWorkSpec, binding_digest: str) -> ProgressRate:
    """Exact original reviewed v1 rate, with its original factors applied once."""
    if not isinstance(spec, ObjectiveWorkSpec):
        raise ValueError("typed work specification required")
    spec = ObjectiveWorkSpec.model_validate(spec.model_dump())
    if spec.kind != "progress":
        raise ValueError("expected progress recipe")
    return ProgressRate(Quantity(spec.rate, 1, spec.output_unit), binding_digest)


def _rate(plan: ProgressPlan, spec: ObjectiveWorkSpec, rate: ProgressRate) -> Quantity:
    if not isinstance(rate, ProgressRate) or rate.binding_digest != plan.rate_binding:
        raise ValueError("progress rate mapping mismatch")
    q = rate.ticks_per_minute
    if q.unit != spec.output_unit:
        raise ValueError("progress output rate unit mismatch")
    # Normalize without rounding. All allowed carries stay in one approved
    # denominator even when a later effective rate uses a different scale.
    mantissa, rest = divmod(q.mantissa * plan.carry_scale, q.scale)
    if rest or mantissa > MAX_CHECK_VALUE * plan.carry_scale:
        raise ValueError("rate not representable on reviewed progress grid")
    return Quantity(mantissa, plan.carry_scale, q.unit)


def compute_progress(package: RulePackage, plan: ProgressPlan,
                     checkpoint: ProgressCheckpoint, values: dict[str, int],
                     rate: ProgressRate, request: ProgressRequest) -> ProgressResult:
    """Compute one stage-limited, contiguous productive interval.

    A gap after last_end is idle (no free work); no overlap/repeated last
    attempt. A blocked proposal returns the original checkpoint and balances.
    Partial fractional work may lawfully consume time/material and accumulate
    carry without a whole tick. At a stage boundary clip excess and discard
    it explicitly; another authorized attempt is required for the next stage.
    Deterministic result can be recomputed by F3 from original inputs.
    """
    rule, spec, keys, bounds, config = _bind(package, plan)
    before = _values(keys, bounds, values)
    current = values[spec.output_attribute]
    if (not isinstance(checkpoint, ProgressCheckpoint)
            or checkpoint.identity != plan.identity
            or checkpoint.configuration_digest != config
            or checkpoint.progress_witness != current
            or not 0 <= checkpoint.carry < plan.carry_scale
            or current > plan.stage_targets[-1]
            or current == plan.stage_targets[-1] and checkpoint.carry):
        raise ValueError("stale or incompatible progress checkpoint")
    if (not isinstance(request, ProgressRequest)
            or request.start_minute < checkpoint.last_end_minute
            or request.attempt_id == checkpoint.last_attempt_id):
        raise ValueError("overlapping or repeated progress attempt")
    q = _rate(plan, spec, rate)
    stage = next((i for i, target in enumerate(plan.stage_targets) if target > current), None)
    target = None if stage is None else plan.stage_targets[stage]
    after = dict(before)
    minutes, gain, clipped = 0, 0, 0
    next_checkpoint = checkpoint
    if not request.eligible:
        status, reasons = "blocked", ("entry_gate",)
    elif stage is None:
        status, reasons = "blocked", ("project_complete",)
    elif q.mantissa == 0:
        status, reasons = "blocked", ("zero_rate",)
    else:
        # Whole-minute policy inherited from Work-v1: last used minute is
        # charged in full; clip only at reviewed stage/target boundary.
        needed = (target-current)*q.scale - checkpoint.carry
        until_stage = (needed + q.mantissa-1)//q.mantissa
        time_limits = (
            ("requested_time", request.requested_minutes),
            ("rule_time", rule.minutes),
            ("actor_time", request.actor_minutes),
            ("capacity", request.capacity_minutes),
            ("interruption", request.interruption_minutes),
            ("stage_target", until_stage),
        )
        resource_limits = tuple(("resource:"+x.attribute, values[x.attribute]//x.amount)
                                for x in spec.inputs)
        ceilings = time_limits + resource_limits
        minutes = min(amount for _, amount in ceilings)
        reasons = tuple(reason for reason, amount in ceilings if amount == minutes)
        if minutes == 0:
            status = "blocked"
        else:
            _int(request.start_minute+minutes, 0, MAX_ABSOLUTE_MINUTE)
            integral = integrate_rate(q, minutes, remainder=checkpoint.carry)
            gain = min(target-current, integral.whole)
            # Reuse the actual v1 Work calculator for integer rate slices,
            # with the already-composed effective rate and no second factors.
            # Fractional extension retains its exact per-used-minute inputs.
            if q.mantissa % q.scale == 0:
                effective = ObjectiveWorkSpec.model_validate({
                    **spec.model_dump(), "base_rate": q.mantissa//q.scale,
                    "efficiency_bp": 10000, "compatibility_bp": 10000,
                })
                legacy = compute_work(effective, dict(before), output_max=target,
                                      requested_minutes=min(amount for _, amount in time_limits))
                if legacy.minutes != minutes or dict(legacy.after)[spec.output_attribute] != current+gain:
                    raise ValueError("integer progress specialization mismatch")
                after = dict(legacy.after)
            else:
                after[spec.output_attribute] = current+gain
                for item in spec.inputs:
                    after[item.attribute] -= minutes*item.amount
            for key, value in after.items():
                bounds[key].check(value)
            carry = integral.remainder
            if current+gain == target:
                clipped = (integral.whole-gain)*q.scale+integral.remainder
                carry = 0
                status = "complete" if stage == len(plan.stage_targets)-1 else "stage_complete"
            else:
                status = "ongoing"
            next_checkpoint = ProgressCheckpoint(plan.identity, config, current+gain,
                                                  carry, request.start_minute+minutes,
                                                  request.attempt_id)
    # Commitment binds the detached proposal, not a signature or persistent
    # replay ledger. F3 must reconstruct trusted request, plan, rate and state.
    candidate = ProgressResult(
        status, before, tuple((key, after[key]) for key in keys), checkpoint, next_checkpoint,
        stage, target, gain, minutes, request.requested_minutes, request.start_minute,
        request.start_minute+minutes, q, reasons, clipped, "",
    )
    digest = _hash([PROGRESS_CANDIDATE_DOMAIN, config, asdict(request),
                    asdict(rate), asdict(candidate)])
    return replace(candidate, commitment=digest)


def verify_progress_candidate(candidate: ProgressResult, package: RulePackage,
                              plan: ProgressPlan, checkpoint: ProgressCheckpoint,
                              values: dict[str, int], rate: ProgressRate,
                              request: ProgressRequest) -> ProgressResult:
    """Recompute and compare, not authorization or persistence."""
    actual = compute_progress(package, plan, checkpoint, values, rate, request)
    if not isinstance(candidate, ProgressResult) or candidate != actual:
        raise ValueError("progress candidate does not match authoritative inputs")
    return actual
