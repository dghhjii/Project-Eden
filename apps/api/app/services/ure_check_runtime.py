"""Trusted-input U04 adapter candidate, not an action handler or public schema.

Use the actual WorldDefinition/WorldState, RulePackage and existing F2
preconditions. F2 owns authorization and every reachable effect/cost/time
branch; F3 owns independent recomputation and atomic acceptance. No provider,
database, state write, clock advance or new permission in this module.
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
from app.services.objective_resolution import (
    ObjectiveCheckV2Spec, LayeredObjectiveCheckSpec, MixedObjectiveCheckSpec,
)
from app.services.rule_engine import (
    check_replay_identity, v2_check_inputs, resolve_attribute_space,
    resolve_layered_projection, resolve_objective_check, RuleError,
)
from app.services.ure_initialization import read_initialization_record
from app.services.ure_check_grades import (
    CheckChannel, CheckGate, GradedCheck, CheckProbe, GradedCheckReceipt, Grade,
    MAX_CHANNELS, CHECK_NODE, CHECK_FORMULA_VERSION, probe_graded_check,
    resolve_graded_check,
)
from app.services.ure_math import Quantity, ReplayIdentity
from app.services.world_profile import resolve_world_profile

ADAPTER_VERSION = 1
ADAPTER_DOMAIN = "eden/ure2/check-runtime-candidate-v1"
# Explicit opt-in candidate only; not a universal policy or approved public rule.
BOTTLENECK_POLICY = "correlated-bottleneck-candidate-v1"


def _key(value):
    if type(value) is not str or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", value):
        raise ValueError("invalid reviewed graded rule/channel key")


def _digest(value):
    if type(value) is not str or not re.fullmatch(r"[0-9a-f]{64}", value):
        raise ValueError("invalid trusted binding digest")


def _hash(value):
    return sha256(json.dumps(value, sort_keys=True, ensure_ascii=True,
                             separators=(",", ":"), allow_nan=False).encode("ascii")).hexdigest()


@dataclass(frozen=True)
class ChannelBinding:
    """Reference an actual existing v2 source rule, not a second capability.

    Partial threshold is a reviewed raw tick threshold; success difficulty
    and exponent come from that rule, never a separate caller-supplied value.
    """
    source_rule_id: str
    partial_difficulty_ticks: int

    def __post_init__(self):
        _key(self.source_rule_id)
        if type(self.partial_difficulty_ticks) is not int or not 0 <= self.partial_difficulty_ticks <= 10**9:
            raise ValueError("invalid reviewed partial difficulty")


@dataclass(frozen=True)
class ReviewedGradedBinding:
    """Private controller-supplied reviewed mapping, NOT a wire input.

    review_digest must identify the authorized graded configuration/revision
    at the caller's existing review boundary. It is correlation, not proof
    that a reviewer approved this policy. No public graded schema exists yet.
    """
    world_id: str
    action_rule_id: str
    mode: Literal["deterministic", "stochastic"]
    probability_policy: str
    channels: tuple[ChannelBinding, ...]
    review_digest: str

    def __post_init__(self):
        if (type(self.world_id) is not str or not 1 <= len(self.world_id) <= 256
                or not self.world_id.strip() or not self.world_id.isprintable()):
            raise ValueError("invalid world identity")
        _key(self.action_rule_id)
        _digest(self.review_digest)
        if self.mode not in ("deterministic", "stochastic") or self.probability_policy != BOTTLENECK_POLICY:
            raise ValueError("explicit candidate grade policy required")
        if (type(self.channels) is not tuple or not 1 <= len(self.channels) <= MAX_CHANNELS
                or any(type(c) is not ChannelBinding for c in self.channels)):
            raise ValueError("bounded typed graded channel references required")
        keys = {c.source_rule_id for c in self.channels}
        if len(keys) != len(self.channels) or self.action_rule_id not in keys:
            raise ValueError("unique channels must include action rule")


@dataclass(frozen=True)
class BoundChannel:
    source_rule_id: str
    attribute_id: str
    scale_digest: str
    source_identity: ReplayIdentity
    post_cap: Quantity | None
    efficiency_bp: int
    compatibility_bp: int
    evidence_digest: str


@dataclass(frozen=True)
class PreparedGradedCheck:
    check: GradedCheck
    probe: CheckProbe
    channels: tuple[BoundChannel, ...]
    identity: ReplayIdentity
    binding_digest: str
    version: int = ADAPTER_VERSION


@dataclass(frozen=True)
class ReachableBranch:
    """Digest of one *actual F2-validated* reachable grade settlement.

    Controller must derive from complete legal write set, costs, time and
    original snapshot. A digest alone never establishes that this was done.
    """
    grade: Grade
    settlement_digest: str

    def __post_init__(self):
        if self.grade not in ("executed_failure", "partial", "success"):
            raise ValueError("invalid grade branch")
        _digest(self.settlement_digest)


@dataclass(frozen=True)
class RuntimeGradedReceipt:
    prepared: PreparedGradedCheck
    branches: tuple[ReachableBranch, ...]
    identity: ReplayIdentity
    receipt: GradedCheckReceipt
    commitment: str
    version: int = ADAPTER_VERSION


def _gate_outcome(check, attributes, location_id):
    """Inspect typed prerequisites only after existing raw snapshot validation.

    Known false is blocked; bad/missing values are rejected by v2_check_inputs,
    not inferred from exception strings. Location must exist in the policy.
    """
    gates = []
    if isinstance(check, LayeredObjectiveCheckSpec):
        policy = check.layered_attributes
        if location_id not in policy.environment_factors_bp:
            raise RuleError("unconfigured graded environment")
        gates.extend(policy.interaction_gates)
    elif isinstance(check, MixedObjectiveCheckSpec):
        policy = check.mixed_attributes
        if location_id not in policy.environment_factors_bp:
            raise RuleError("unconfigured graded environment")
        if policy.interaction_gate is not None:
            gates.append(policy.interaction_gate)
    return check.compatibility_bp != 0 and all(
        type(attributes[g.attribute]) is type(g.value) and attributes[g.attribute] == g.value
        for g in gates
    )


def prepare_graded_runtime(
    world: WorldDefinition, state: WorldState, request: ActionRequest,
    proposal: ActionProposal, binding: ReviewedGradedBinding, *,
    scope: tuple[str, str], attempt_id: str,
) -> PreparedGradedCheck:
    """Read-only real conversion and no-draw probe from original state.

    The trusted application must supply the world and raw snapshot from the
    same authorized save/scope, the approved graded binding and actual
    request/attempt. This adapter cannot authenticate that external boundary.
    Current real RulePackage v2 is player/actor-only: target/participant
    presence fails closed; do not invent opponent/target permissions.
    """
    if (not isinstance(world, WorldDefinition) or not isinstance(state, WorldState)
            or not isinstance(request, ActionRequest) or not isinstance(proposal, ActionProposal)
            or type(binding) is not ReviewedGradedBinding):
        raise ValueError("typed trusted world/state/action and reviewed binding required")
    binding.__post_init__()
    if world.id != binding.world_id:
        raise ValueError("graded world mismatch")
    if (not isinstance(proposal.payload, RuleActionPayload)
            or proposal.payload.rule_id != binding.action_rule_id
            or proposal.payload.parameters or request.target_refs or proposal.target_refs
            or request.participant_refs or proposal.participant_refs):
        raise ValueError("graded adapter requires exact actor-only rule binding")
    # Existing F2 validation binds actual actor, location, rule version,
    # evidence/target roles, turn and proposal correlation.
    context = build_action_validation_context(world, state)
    precondition = validate_action_preconditions(context, request, proposal)
    if not precondition.is_valid:
        raise ValueError("graded action preconditions rejected")
    if request.requested_by != "player" or request.actor_ref.kind != "character":
        raise ValueError("current graded adapter supports existing player rule only")
    actor_key = request.actor_ref.storage_key
    if actor_key not in context.entities_by_key:
        raise ValueError("graded actor not in world")
    location = context.state.current_location_id
    if (not location or location not in context.locations_by_id
            or request.location_ref is None or request.location_ref.id != location):
        raise ValueError("graded location mismatch")
    package = resolve_world_profile(context.world.world_bible).rule_package
    if package is None:
        raise ValueError("invalid reviewed RulePackage")
    raw = context.state.entity_attributes.get(actor_key)
    if raw is None:
        raise ValueError("materialized actor attributes required")
    initialization = read_initialization_record(context.world)
    if initialization is not None and initialization.status not in ("optimal", "review_required"):
        raise ValueError("unresolved initialization record")
    # Never re-run U03 on resume, nor replace actual current values with
    # calibration results. The existing trusted load/review boundary must
    # authenticate any record, including explicit critical review.
    init_data = None if initialization is None else initialization.model_dump(mode="json")
    ordered = tuple(sorted(binding.channels, key=lambda item: item.source_rule_id))
    binding_digest = _hash([ADAPTER_DOMAIN, binding.world_id, binding.action_rule_id,
                            binding.mode, binding.probability_policy, binding.review_digest,
                            [asdict(c) for c in ordered]])
    channels, gates, details = [], [], []
    seen_spaces = set()
    for item in ordered:
        # The reviewed grade binding and settlements remain immutable. Each
        # source independently projects authorized outer check parameters;
        # source replay identities bind the exact effective configuration.
        from app.services.npl3_modifiers import project_package
        effective_package=project_package(context.world,context.state,package,
            request.actor_ref.id,item.source_rule_id,graded_source=True)
        rule = effective_package.actions.get(item.source_rule_id)
        check = None if rule is None else rule.objective_check
        if (not isinstance(check, ObjectiveCheckV2Spec) or rule.requires_target or rule.same_location
                or rule.success_percent != 100):
            raise ValueError("channel requires real reviewed actor-only v2 source rule")
        if item.partial_difficulty_ticks > check.difficulty:
            raise ValueError("inverted reviewed difficulty")
        values = v2_check_inputs(effective_package, rule, raw)
        space = resolve_attribute_space(package, check.capability_attribute, world.id)
        # Distinct mandatory channels, not duplicate aliases of one scale.
        scale_id = (space.world_id, space.definition.identity)
        if scale_id in seen_spaces:
            raise ValueError("duplicate graded reference space")
        seen_spaces.add(scale_id)
        scale_data = space.definition.model_dump(mode="json")
        scale_digest = _hash([space.world_id, space.attribute_key, space.unit, scale_data,
                              space.minimum, space.maximum])
        source_identity = check_replay_identity(
            effective_package, item.source_rule_id, raw, location, world_id=world.id,
            scope=scope, attempt_id=attempt_id, actor_key=actor_key,
        )
        # Thresholds are not stored attribute values: may exceed base
        # attribute max but must satisfy existing reviewed v2 difficulty bound.
        partial = space.definition.quantity(item.partial_difficulty_ticks, space.unit)
        success = space.definition.quantity(check.difficulty, space.unit)
        evidence = _hash([ADAPTER_DOMAIN, binding_digest, scale_digest,
                          source_identity.configuration_digest, init_data])
        passed = _gate_outcome(check, values, location)
        post_cap = effective = None
        if passed:
            if isinstance(check, LayeredObjectiveCheckSpec):
                projection = resolve_layered_projection(effective_package, check, raw, location_id=location)
                post_cap = projection.effective
                if post_cap != space.definition.quantity(projection.capability, space.unit):
                    raise ValueError("layered projection scale mismatch")
            elif isinstance(check, MixedObjectiveCheckSpec):
                projection = resolve_objective_check(effective_package, rule, raw, location_id=location)
                post_cap = space.definition.quantity(projection.capability, space.unit)
            else:
                post_cap = space.quantity(values[check.capability_attribute])
            # U02 post-floor/post-cap, then U01 factors ONCE, no float.
            effective = post_cap.scaled(check.efficiency_bp, check.compatibility_bp)
        channels.append(CheckChannel(item.source_rule_id, effective, partial, success,
                                     check.probability_exponent, evidence))
        gates.append(CheckGate(item.source_rule_id, passed))
        details.append(BoundChannel(item.source_rule_id, check.capability_attribute,
                                    scale_digest, source_identity, post_cap,
                                    check.efficiency_bp, check.compatibility_bp, evidence))
    graded = GradedCheck(binding.mode, tuple(channels), tuple(gates))
    probe = probe_graded_check(graded)
    # Bind original action context (including absence of target), actual raw
    # attributes/cost dependencies via each existing U01 identity, turn and
    # time. Full RulePackage binds all protected definitions and branch config.
    snapshot_digest = _hash([
        ADAPTER_DOMAIN, world.id, request.model_dump(mode="json"),
        {"proposal_id": proposal.proposal_id, "action_id": proposal.action_id,
         "action_kind": proposal.action_kind, "payload": proposal.payload.model_dump(mode="json"),
         "location": None if proposal.location_ref is None else proposal.location_ref.storage_key,
         "targets": [], "participants": []},
        context.state.schema_version, context.state.turn_index,
        context.state.day_index, context.state.minute_of_day, location,
        [d.source_identity.snapshot_digest for d in details],
    ])
    config_digest = _hash([ADAPTER_DOMAIN, binding_digest,
                           package.model_dump(mode="json"), init_data,
                           [asdict(d) for d in details]])
    identity = ReplayIdentity(world.id, scope[0], scope[1], attempt_id, actor_key,
                              CHECK_NODE, CHECK_FORMULA_VERSION, snapshot_digest, config_digest)
    return PreparedGradedCheck(graded, probe, tuple(details), identity, binding_digest)


def resolve_preflighted_graded_runtime(
    world: WorldDefinition, state: WorldState, request: ActionRequest,
    proposal: ActionProposal, binding: ReviewedGradedBinding, *,
    scope: tuple[str, str], attempt_id: str, branches: tuple[ReachableBranch, ...],
) -> RuntimeGradedReceipt:
    """Rebuild original inputs, require exact reachable F2 branch commitments.

    Caller must independently execute legal preflight and supply its actual
    settlement digests. No permission is created by this helper; F3 must
    recompute those digests from the original authoritative snapshot too.
    No sampling for blocked/invalid or deterministic singleton outcomes.
    """
    prepared = prepare_graded_runtime(world, state, request, proposal, binding,
                                      scope=scope, attempt_id=attempt_id)
    if type(branches) is not tuple or any(type(b) is not ReachableBranch for b in branches):
        raise ValueError("typed reachable branch evidence required")
    for branch in branches:
        branch.__post_init__()
    reachable = () if prepared.probe.distribution is None else prepared.probe.distribution.reachable()
    if len(branches) != len(reachable) or {b.grade for b in branches} != set(reachable):
        raise ValueError("all and only reachable branches must be preflighted")
    by_grade = {b.grade: b for b in branches}
    canonical = tuple(by_grade[g] for g in reachable)
    # Bind preflight plan evidence as part of the same replay identity; only
    # trusted deterministic F2/F3 settlement can supply these digests.
    i = prepared.identity
    identity = ReplayIdentity(i.world_id, i.scope_kind, i.scope_id, i.attempt_id, i.actor_key,
        i.node_id, i.formula_version, i.snapshot_digest,
        _hash([ADAPTER_DOMAIN, i.configuration_digest, [asdict(b) for b in canonical]]))
    receipt = resolve_graded_check(prepared.check, identity)
    commitment = _hash([ADAPTER_DOMAIN, asdict(prepared), asdict(identity),
                        [asdict(b) for b in canonical], receipt.commitment()])
    return RuntimeGradedReceipt(prepared, canonical, identity, receipt, commitment)


def verify_graded_runtime(
    candidate: RuntimeGradedReceipt, world: WorldDefinition, state: WorldState,
    request: ActionRequest, proposal: ActionProposal, binding: ReviewedGradedBinding, *,
    scope: tuple[str, str], attempt_id: str, branches: tuple[ReachableBranch, ...],
) -> RuntimeGradedReceipt:
    """Independent F3 recomputation entry; never trust candidate inputs."""
    actual = resolve_preflighted_graded_runtime(world, state, request, proposal, binding,
                 scope=scope, attempt_id=attempt_id, branches=branches)
    if type(candidate) is not RuntimeGradedReceipt or candidate != actual:
        raise ValueError("graded runtime receipt mismatch")
    return actual
