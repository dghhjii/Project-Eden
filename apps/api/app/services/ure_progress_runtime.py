"""U06 trusted-input adapter; no new public rule, write or clock authority.

Only controller-owned reviewed bindings, authoritative checkpoints and
admitted time ceilings may enter this detached candidate interface.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from hashlib import sha256
import json
import re
from typing import Literal

from app.domain.actions import ActionRequest, ActionProposal, RuleActionPayload
from app.schemas import WorldDefinition, WorldState
from app.services.action_preconditions import (
    build_action_validation_context, validate_action_preconditions,
)
from app.services.objective_resolution import LayeredObjectiveCheckSpec
from app.services.opportunity_rules import is_opportunity_rule
from app.services.rule_engine import (
    protected_layered_keys, validate_layered_values, validate_work_binding,
    resolve_attribute_space, resolve_layered_projection, resolve_present_gate,
)
from app.services.ure_cohort_initialization import is_cohort_promotion_rule
from app.services.ure_math import Quantity, MAX_INTERVAL_MINUTES
from app.services.ure_progress import (
    ProgressIdentity, ProgressPlan, ProgressCheckpoint, ProgressRate,
    ProgressRequest, ProgressResult, begin_progress, compute_progress,
    legacy_progress_rate, MAX_ABSOLUTE_MINUTE,
)
from app.services.ure_progress_conditions import evaluate_progress_conditions
from app.services.world_profile import resolve_world_profile

ADAPTER_DOMAIN = "eden/ure2/progress-runtime-candidate-v1"
FIXED_RATE = "work-v1-fixed"
REFERENCE_RATE = "layered-reference-linear-candidate-v1"


def _digest(value):
    return sha256(json.dumps(value, ensure_ascii=True, sort_keys=True,
                             separators=(",", ":"), allow_nan=False).encode("ascii")).hexdigest()


def _identifier(value):
    if type(value) is not str or not 1 <= len(value) <= 256 or not value.strip() or not value.isprintable():
        raise ValueError("invalid progress binding identity")


@dataclass(frozen=True)
class ReviewedProgressBinding:
    """Private explicit reviewed mapping; digest correlates existing review.

    The reference-rate policy is a candidate, not a universal growth rule.
    A caller must obtain the actual approved mapping and review digest from
    the controller's review boundary. Never construct from model parameters.
    """
    world_id: str
    project_id: str
    work_rule_id: str
    location_id: str
    stage_targets: tuple[int, ...]
    carry_scale: int
    rate_policy: Literal["work-v1-fixed", "layered-reference-linear-candidate-v1"]
    projection_rule_id: str | None
    review_digest: str

    def __post_init__(self):
        for value in (self.world_id, self.project_id, self.work_rule_id, self.location_id):
            _identifier(value)
        if type(self.review_digest) is not str or not re.fullmatch(r"[0-9a-f]{64}", self.review_digest):
            raise ValueError("reviewed progress mapping digest required")
        if self.rate_policy == FIXED_RATE:
            if self.projection_rule_id is not None:
                raise ValueError("fixed rate does not consume a projection")
        elif self.rate_policy == REFERENCE_RATE:
            _identifier(self.projection_rule_id)
            if self.projection_rule_id == self.work_rule_id:
                raise ValueError("source projection is read only, not Work execution")
        else:
            raise ValueError("unsupported explicit progress rate policy")
        # Reuse exact core stage/grid validation, no alternate stage model.
        ProgressPlan(ProgressIdentity(self.world_id, "ephemeral", "ephemeral",
                      "character:validation", self.project_id),
                     self.work_rule_id, self.stage_targets, self.carry_scale, self.review_digest)


@dataclass(frozen=True)
class AdmittedProgressLimits:
    """Trusted ceilings from actual scheduler/admission; no default grants."""
    requested_minutes: int
    actor_minutes: int
    capacity_minutes: int
    interruption_minutes: int

    def __post_init__(self):
        for amount, minimum in ((self.requested_minutes, 1), (self.actor_minutes, 0),
                                (self.capacity_minutes, 0), (self.interruption_minutes, 0)):
            if type(amount) is not int or not minimum <= amount <= MAX_INTERVAL_MINUTES:
                raise ValueError("invalid admitted progress interval")


@dataclass(frozen=True)
class RateEvidence:
    policy: str
    work_rate_ticks: int
    source_rule_id: str | None
    source_scale_digest: str | None
    reference_ticks: int | None
    post_cap_ticks: int | None
    post_cap_quantity: Quantity | None
    work_gate_passed: bool
    projection_gate_passed: bool


@dataclass(frozen=True)
class PreparedProgress:
    plan: ProgressPlan
    rate: ProgressRate
    values: tuple[tuple[str, int], ...]
    interval: ProgressRequest
    evidence: RateEvidence
    snapshot_digest: str
    configuration_digest: str


@dataclass(frozen=True)
class RuntimeProgressCandidate:
    prepared: PreparedProgress
    result: ProgressResult
    writes: tuple[tuple[str, str, int, int], ...]
    commitment: str


def _prepare(world: WorldDefinition, state: WorldState, request: ActionRequest,
             proposal: ActionProposal, binding: ReviewedProgressBinding, *,
             scope: tuple[str, str], limits: AdmittedProgressLimits):
    if (not isinstance(world, WorldDefinition) or not isinstance(state, WorldState)
            or not isinstance(request, ActionRequest) or not isinstance(proposal, ActionProposal)
            or type(binding) is not ReviewedProgressBinding
            or type(limits) is not AdmittedProgressLimits):
        raise ValueError("typed trusted progress inputs required")
    binding.__post_init__()
    limits.__post_init__()
    if (world.id != binding.world_id or type(scope) is not tuple or len(scope) != 2
            or request.requested_by != "player" or request.actor_ref.kind != "character"
            or not isinstance(proposal.payload, RuleActionPayload)
            or proposal.payload.rule_id != binding.work_rule_id
            or proposal.payload.parameters or request.target_refs or proposal.target_refs
            or request.participant_refs or proposal.participant_refs):
        raise ValueError("exact current player/actor-only Work binding required")
    identity = ProgressIdentity(world.id, scope[0], scope[1],
                                request.actor_ref.storage_key, binding.project_id)
    context = build_action_validation_context(world, state)
    if not validate_action_preconditions(context, request, proposal).is_valid:
        raise ValueError("progress action preconditions rejected")
    location = context.state.current_location_id
    if (location != binding.location_id or location not in context.locations_by_id
            or request.location_ref is None or request.location_ref.id != location
            or proposal.location_ref is None or proposal.location_ref.id != location):
        raise ValueError("progress location mismatch")
    package = resolve_world_profile(context.world.world_bible).rule_package
    if package is None:
        raise ValueError("invalid reviewed RulePackage")
    base_package = package
    from app.services.npl3_modifiers import project_package
    package = project_package(context.world, context.state, base_package, request.actor_ref.id, binding.work_rule_id)
    rule = package.actions.get(binding.work_rule_id)
    work = None if rule is None else rule.objective_work
    if (work is None or work.kind != "progress" or request.intent != rule.label
            or is_opportunity_rule(context.world, binding.work_rule_id)
            or is_cohort_promotion_rule(context.world, binding.work_rule_id)
            or rule.objective_allocation_gate is not None or rule.objective_contest is not None):
        raise ValueError("exclusive reviewed Progress Work rule required")
    validate_work_binding(package, rule)
    # Read-only early gate over the same typed actor snapshot. This is not
    # authority and does not replace F2's existing execute_action condition
    # check; F2 must still revalidate the reviewed rule at actual execution.
    keys = (work.output_attribute, *(item.attribute for item in work.inputs))
    if protected_layered_keys(package).intersection(keys):
        raise ValueError("protected typed Work writes require explicit controller contract")
    if binding.stage_targets[-1] > package.attributes[work.output_attribute].maximum:
        raise ValueError("stage target exceeds reviewed output capacity")
    raw = context.state.entity_attributes.get(identity.actor_key)
    if raw is None or set(raw) != set(package.attributes):
        raise ValueError("exact materialized actor snapshot required")
    for key, value in raw.items():
        package.attributes[key].check(value)
    validate_layered_values(package, raw)
    values = tuple((key, raw[key]) for key in keys)
    # Original Work gate and reviewed action conditions are deterministic
    # preflight gates. A well-typed false gate must settle as blocked before
    # attempting a rate projection that is irrelevant to a zero-work interval.
    # This remains read-only preflight; F2 revalidates the actual action gate.
    gate = rule.objective_work_gate
    work_gate = gate is None or resolve_present_gate(package, gate, raw).success
    condition_gate = evaluate_progress_conditions(package, binding.work_rule_id, raw)
    if (type(state.day_index) is not int or type(state.minute_of_day) is not int
            or state.day_index < 1 or not 0 <= state.minute_of_day < 1440):
        raise ValueError("invalid authoritative time")
    start = (state.day_index - 1)*1440 + state.minute_of_day
    if start > MAX_ABSOLUTE_MINUTE:
        raise ValueError("progress time outside supported bound")
    # Bind static configuration separately from changing raw values/rate, so
    # an accepted checkpoint can resume when skill or environment changes.
    configuration = _digest([ADAPTER_DOMAIN, asdict(binding),
                             context.world.model_dump(mode="json"),
                             base_package.model_dump(mode="json")])
    plan = ProgressPlan(identity, binding.work_rule_id, binding.stage_targets,
                        binding.carry_scale, configuration)
    legacy = legacy_progress_rate(work, configuration)
    source_scale = reference = post_cap = physical = None
    projected_gate = True
    rate = legacy
    if binding.rate_policy == REFERENCE_RATE:
        source = package.actions.get(binding.projection_rule_id)
        check = None if source is None else source.objective_check
        if not isinstance(check, LayeredObjectiveCheckSpec):
            raise ValueError("actual reviewed layered source rule required")
        # Source action is not executed; its difficulty, costs, conditions,
        # efficiency and compatibility are check-specific, not Work factors.
        # The mapping explicitly uses only the U02 projection before these
        # check factors. Work-v1 rate already includes its own factors once.
        space = resolve_attribute_space(package, check.capability_attribute, world.id)
        if space.definition.dimension != "world_capability":
            raise ValueError("reference-rate source must be a capability scale")
        source_scale = _digest([space.world_id, space.attribute_key, space.unit,
                               space.definition.model_dump(mode="json"), space.minimum, space.maximum])
        reference = space.definition.reference_ticks
        policy = check.layered_attributes
        if location not in policy.environment_factors_bp:
            raise ValueError("unconfigured progress projection environment")
        projected_gate = all(type(raw[g.attribute]) is type(g.value)
                             and raw[g.attribute] == g.value for g in policy.interaction_gates)
        if projected_gate and work_gate and condition_gate:
            projection = resolve_layered_projection(package, check, raw, location_id=location)
            post_cap, physical = projection.capability, projection.effective
            if physical != space.definition.quantity(post_cap, space.unit):
                raise ValueError("post-cap projection scale mismatch")
            # Explicit candidate: legacy raw ticks/min at the reviewed same-
            # scale reference, multiplied by dimensionless capability ratio.
            # No cross-unit conversion or invented output quantum. Reject
            # off-grid exact rate, never round or silently change carry scale.
            mantissa, remainder = divmod(legacy.ticks_per_minute.mantissa * post_cap * binding.carry_scale,
                                       legacy.ticks_per_minute.scale * reference)
            if remainder:
                raise ValueError("reference rate not exactly representable on reviewed carry grid")
            rate = ProgressRate(Quantity(mantissa, binding.carry_scale, work.output_unit), configuration)
        else:
            # No rate is needed when any reviewed gate is false. Preserve the
            # typed/static mapping checks above, but do not let an irrelevant
            # dynamic off-grid rate preempt the deterministic blocked result.
            rate = ProgressRate(Quantity(0, binding.carry_scale, work.output_unit), configuration)
    evidence = RateEvidence(binding.rate_policy, work.rate, binding.projection_rule_id,
                            source_scale, reference, post_cap, physical, work_gate, projected_gate)
    interval = ProgressRequest(request.action_id, start, limits.requested_minutes, limits.actor_minutes,
                               limits.capacity_minutes, limits.interruption_minutes,
                               work_gate and projected_gate and condition_gate)
    snapshot = _digest([ADAPTER_DOMAIN, configuration, asdict(identity),
                        context.state.model_dump(mode="json"), request.model_dump(mode="json"),
                        proposal.model_dump(mode="json"), asdict(limits), asdict(evidence),
                        asdict(rate)])
    return base_package, PreparedProgress(plan, rate, values, interval, evidence, snapshot, configuration)


def prepare_progress_runtime(world, state, request, proposal, binding, *, scope, limits):
    """Actual F2 read-only preflight/conversion; no sampler or effects."""
    _, prepared = _prepare(world, state, request, proposal, binding, scope=scope, limits=limits)
    return prepared


def begin_progress_runtime(world, state, request, proposal, binding, *, scope, limits):
    """Only for newly authorized activity. Caller proves no existing checkpoint.

    This function does not persist a checkpoint or confer project authority.
    A missing resumed checkpoint must not be reconstructed through this entry.
    """
    package, prepared = _prepare(world, state, request, proposal, binding, scope=scope, limits=limits)
    return begin_progress(package, prepared.plan, dict(prepared.values),
                          created_minute=prepared.interval.start_minute)


def compute_progress_runtime(world, state, request, proposal, binding, *,
                             scope, limits, checkpoint: ProgressCheckpoint):
    """Compute detached candidate and exact per-owner raw write set."""
    package, prepared = _prepare(world, state, request, proposal, binding, scope=scope, limits=limits)
    if type(checkpoint) is not ProgressCheckpoint:
        raise ValueError("authoritative checkpoint required; no implicit initialization")
    result = compute_progress(package, prepared.plan, checkpoint, dict(prepared.values),
                              prepared.rate, prepared.interval)
    after = dict(result.after)
    writes = tuple((prepared.plan.identity.actor_key, key, value, after[key])
                   for key, value in result.before if value != after[key])
    commitment = _digest([ADAPTER_DOMAIN, asdict(prepared), asdict(checkpoint),
                          asdict(result), writes])
    return RuntimeProgressCandidate(prepared, result, writes, commitment)


def verify_progress_runtime(candidate, world, state, request, proposal, binding, *,
                            scope, limits, checkpoint: ProgressCheckpoint):
    """F3 recomputes from its original trusted inputs, not candidate fields."""
    actual = compute_progress_runtime(world, state, request, proposal, binding,
                                     scope=scope, limits=limits, checkpoint=checkpoint)
    if type(candidate) is not RuntimeProgressCandidate or candidate != actual:
        raise ValueError("progress runtime candidate mismatch")
    return actual
