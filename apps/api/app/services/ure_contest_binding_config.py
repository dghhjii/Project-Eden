"""Private U05 config parsing; no public schema, approval or execution.

The controller supplies the reviewed digest and trusted deployment evidence.
Fingerprints correlate inputs, never prove authorization. This module merely
validates and converts the existing adapter's explicit inputs.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StrictInt, StrictStr, field_validator

from app.schemas import WorldDefinition, WorldState
from app.services.objective_resolution import LayeredObjectiveCheckSpec
from app.services.rule_engine import RuleError, validate_layered_binding
from app.services.ure_cohort_initialization import (
    cohort_read_summary, is_cohort_promotion_rule, read_cohort_record,
)
from app.services.opportunity_rules import is_opportunity_rule
from app.services.ure_contest_adapter import (
    POLICY, ChannelBinding, RateBinding, NamedBinding, CohortBinding, SideBinding,
    ContestBinding, ContestFactorBindings, ReviewedContestFactor,
    _digest, _space, _signature, _key,
)
from app.services.ure_contest_channels import (
    BASIS_POINTS, MAX_CHANNELS, MAX_COUNTER, MAX_MEMBERS, MAX_MINUTES, MAX_POOLS,
    RATE_SCALE,
)
from app.services.world_profile import resolve_world_profile

Key = Annotated[StrictStr, Field(pattern=r"^[A-Za-z0-9_:-]{1,64}$")]
Digest = Annotated[StrictStr, Field(pattern=r"^[0-9a-f]{64}$")]
Bp = Annotated[StrictInt, Field(ge=0, le=BASIS_POINTS)]


class _Config(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", frozen=True)


class ChannelConfig(_Config):
    key: Key
    progress: Key
    protection: Key
    carry: Key
    coverage: Key
    attenuation: Key
    immunity: Key
    goal: Annotated[StrictInt, Field(ge=1, le=MAX_COUNTER)]


class RateConfig(_Config):
    channel: Key
    projection_rule: Key
    ticks_per_minute_bp: Bp


class NamedConfig(_Config):
    entity_key: Key
    rates: list[RateConfig] = Field(min_length=1, max_length=MAX_CHANNELS)


class CohortConfig(_Config):
    cohort_id: Key
    distribution_digest: Digest
    channel: Key
    ticks_per_minute_bp: Bp


class FactorConfig(_Config):
    """One reviewed U05 contest factor binding (EDEN-ADR-URE2-005/006).

    ``coefficient_bp`` is optional: null means the live reviewed attribute is
    authoritative at settlement time, which is the normal case. An explicit
    value additionally asserts a pinned review-time snapshot.
    """

    attribute: Key
    owner: Key
    coefficient_bp: Annotated[StrictInt, Field(ge=0, le=2 * BASIS_POINTS)] | None = None


class SideFactorsConfig(_Config):
    organization: FactorConfig | None
    command: FactorConfig | None
    morale: FactorConfig | None
    supply: FactorConfig | None


class SideConfig(_Config):
    entity_key: Key
    channels: list[ChannelConfig] = Field(min_length=1, max_length=MAX_CHANNELS)
    named: list[NamedConfig] = Field(max_length=12)
    participation: Key
    credits: Key
    credit_per_minute: Annotated[StrictInt, Field(ge=0, le=MAX_COUNTER)]
    cohort: CohortConfig | None  # explicit null, never infer an anonymous group
    # Null keeps historical configurations exactly neutral.
    factors: SideFactorsConfig | None = None


class ContestConfig(_Config):
    version: Literal[1]
    world_id: Annotated[StrictStr, Field(min_length=1, max_length=256)]
    rule_id: Key
    location_id: Key
    policy: Literal["u05-canonical-protection-first-all-goals-minute-v1"]
    actor: SideConfig
    target: SideConfig
    minutes: Annotated[StrictInt, Field(ge=1, le=MAX_MINUTES)]

    @field_validator("version", mode="before")
    @classmethod
    def exact_version(cls, value):
        if type(value) is not int or value != 1:
            raise ValueError("unsupported contest config version")
        return value


@dataclass(frozen=True)
class DeploymentEvidence:
    """External trusted controller result, NOT a parseable approval object.

    Caller owns verification against authoritative deployment and association.
    This helper verifies exact correlation only, not whether a reference is true.
    Nothing in raw config can create this evidence or choose its references.
    """
    world_id: str
    owner_key: str
    location_id: str
    named_keys: tuple[str, ...]
    cohort_id: str | None
    distribution_digest: str | None
    scope: tuple[str, str]
    configuration_digest: str
    snapshot_digest: str
    deployment_ref: str
    cohort_deployment_ref: str | None


def _require(ok, reason):
    if not ok:
        raise RuleError(reason)


def _counter(package, key, unit, limit, *, exact_max=False):
    attr = package.attributes.get(key)
    _require(attr is not None and attr.kind == "integer" and attr.unit == unit
             and attr.minimum == 0 and type(attr.maximum) is int
             and 0 <= attr.maximum <= limit and (not exact_max or attr.maximum == limit),
             "invalid contest counter definition or unit")


def _unique(items, reason):
    _require(len(items) == len(set(items)), reason)


def _static_side(world, package, side, location, identities):
    _require(side.entity_key in identities, "unknown contest owner")
    kind = side.entity_key.split(":", 1)[0]
    named = [n.entity_key for n in side.named]
    _unique(named, "duplicate contest named member")
    _require(all(k in identities and k.startswith("character:") for k in named),
             "unknown contest named participant")
    if kind == "character":
        _require(named == [side.entity_key] and side.cohort is None,
                 "individual contest must bind itself")
    else:
        _require(bool(named or side.cohort), "empty faction contest population")
    _unique([c.key for c in side.channels], "duplicate contest channel")
    roles = [side.participation, side.credits]
    writes = {side.credits}
    spaces = {}
    _counter(package, side.participation, "contest_member", MAX_MEMBERS)
    _counter(package, side.credits, "contest_credit", MAX_COUNTER)
    for ch in side.channels:
        roles.extend((ch.progress, ch.protection, ch.carry, ch.coverage, ch.attenuation, ch.immunity))
        writes.update((ch.progress, ch.protection, ch.carry))
        progress, protection = (_space(package, k, world.id) for k in (ch.progress, ch.protection))
        _require(_signature(progress) == _signature(protection) and progress.maximum >= ch.goal,
                 "contest goal or protection reference-space mismatch")
        _counter(package, ch.progress, progress.unit, MAX_COUNTER)
        _counter(package, ch.protection, progress.unit, MAX_COUNTER)
        _counter(package, ch.carry, "contest_carry", RATE_SCALE - 1, exact_max=True)
        _counter(package, ch.coverage, "contest_member", MAX_MEMBERS)
        _counter(package, ch.attenuation, "basis-point", BASIS_POINTS)
        immunity = package.attributes.get(ch.immunity)
        _require(immunity is not None and immunity.kind == "boolean",
                 "contest immunity requires reviewed boolean")
        spaces[ch.key] = progress
    _unique(roles, "aliased contest counter roles")
    for member in side.named:
        channels = [rate.channel for rate in member.rates]
        _unique(channels, "duplicate contest member rate")
        _require(set(channels) == set(spaces), "missing explicit contest channel rate")
        for rate in member.rates:
            rule = package.actions.get(rate.projection_rule)
            check = rule.objective_check if rule else None
            _require(isinstance(check, LayeredObjectiveCheckSpec),
                     "contest rate requires existing layered projection")
            validate_layered_binding(package, check)
            source = _space(package, check.capability_attribute, world.id)
            _require(_signature(source) == _signature(spaces[rate.channel]),
                     "contest rate reference-space mismatch")
            if member.entity_key == side.entity_key:
                _require(not writes & ({check.capability_attribute} | set(check.layered_attributes.input_keys)),
                         "contest writes alias projection inputs")
    if side.cohort is not None:
        c = side.cohort
        _require(kind == "faction" and set(spaces) == {c.channel},
                 "cohort requires explicit single-channel faction binding")
        record = read_cohort_record(world)
        _require(record is not None and record.plan.cohort_id == c.cohort_id
                 and record.distribution_digest == c.distribution_digest
                 and record.plan.location_id == location,
                 "missing or stale reviewed cohort definition")
        source = _space(package, record.plan.attribute_id, world.id)
        _require(_signature(source) == _signature(spaces[c.channel]),
                 "cohort reference-space mismatch")
    return spaces


def prepare_contest_config(world: WorldDefinition, raw: dict) -> tuple[ContestConfig, str]:
    """Strict candidate validation for review. No state access, draw or approval."""
    _require(isinstance(world, WorldDefinition) and type(raw) is dict,
             "typed world and explicit config mapping required")
    config = ContestConfig.model_validate(raw)
    _require(config.world_id == world.id and config.policy == POLICY, "contest world or policy mismatch")
    bible = world.world_bible
    package = resolve_world_profile(bible).rule_package
    _require(package is not None and sum(l.id == config.location_id for l in bible.locations) == 1,
             "missing reviewed contest package or location")
    rule = package.actions.get(config.rule_id)
    _require(rule is not None and rule.requires_target and rule.distinct_target
             and rule.minutes >= config.minutes and rule.success_percent == 100
             and not any((rule.objective_check, rule.objective_contest, rule.objective_work,
                          rule.objective_work_gate, rule.objective_allocation_gate,
                          rule.costs, rule.success_effects, rule.failure_effects))
             and not is_opportunity_rule(world, config.rule_id)
             and not is_cohort_promotion_rule(world, config.rule_id),
             "contest requires exclusive reviewed action slot")
    # Conditions have already been type/reference checked by RulePackage.
    # Their actual values are evaluated by the adapter on each original snapshot.
    # Existing adapter accepts only the player.rule path. Do not extend it.
    protagonists = ["character:" + c.id for c in bible.characters
                    if c.name.strip() == world.protagonist_name.strip()]
    _require(protagonists == [config.actor.entity_key], "contest actor must be unique player")
    ids = ["character:" + c.id for c in bible.characters]
    ids += ["faction:" + f.id for f in bible.factions]
    _unique(ids, "ambiguous contest entity identity")
    _require(config.actor.entity_key != config.target.entity_key
             and not (rule.same_location and config.target.entity_key.startswith("faction:")),
             "invalid contest target or location policy")
    a = _static_side(world, package, config.actor, config.location_id, set(ids))
    b = _static_side(world, package, config.target, config.location_id, set(ids))
    _require(set(a) == set(b) and all(_signature(a[k]) == _signature(b[k]) for k in a),
             "opposing contest channel reference-space mismatch")
    names_a, names_b = ({m.entity_key for m in side.named} for side in (config.actor, config.target))
    _require(not names_a & names_b and not (config.actor.cohort and config.target.cohort),
             "duplicate contest population ownership")
    # F5 confirmation/public storage remain external. Hash binds entire world
    # and explicit config, so any source definition/identity/policy edit stales it.
    fingerprint = _digest(["eden/ure2/u05-binding-config-v1", world.model_dump(mode="json"),
                           config.model_dump(mode="json")])
    return config, fingerprint


def deployment_snapshot_digest(state: WorldState) -> str:
    _require(isinstance(state, WorldState), "typed contest state required")
    return _digest(["eden/ure2/u05-deployment-snapshot-v1", state.model_dump(mode="json")])


def bind_contest_config(world: WorldDefinition, state: WorldState, config: ContestConfig, *,
                        reviewed_digest: str, scope: tuple[str, str],
                        deployment_evidence: tuple[DeploymentEvidence, ...]) -> ContestBinding:
    """Convert an externally reviewed config; caller must prove authority.

    This function never accepts approvals, roster names or deployment claims
    from raw config. Revalidate nested mutable lists against actual world;
    never infer missing values. Existing adapter owns actual F2 preconditions,
    mechanical snapshot/identity and recomputation; controller owns execution.
    """
    _require(type(config) is ContestConfig, "typed contest config required")
    config, digest = prepare_contest_config(world, config.model_dump(mode="python"))
    _require(type(reviewed_digest) is str and reviewed_digest == digest,
             "missing or stale external contest review digest")
    _require(type(scope) is tuple and len(scope) == 2
             and scope[0] in ("saved", "ephemeral") and type(scope[1]) is str
             and 1 <= len(scope[1]) <= 256 and scope[1].isprintable() and scope[1].strip()
             and (scope[0] != "ephemeral" or scope[1] == "ephemeral"),
             "invalid trusted contest save scope")
    snap = deployment_snapshot_digest(state)
    sides = (config.actor, config.target)
    factions = {s.entity_key for s in sides if s.entity_key.startswith("faction:")}
    _require(type(deployment_evidence) is tuple and len(deployment_evidence) == len(factions)
             and all(type(e) is DeploymentEvidence for e in deployment_evidence),
             "exact external faction deployment evidence required")
    evidence = {e.owner_key: e for e in deployment_evidence}
    _require(set(evidence) == factions and len(evidence) == len(deployment_evidence),
             "unexpected or duplicate deployment owner")
    summary = cohort_read_summary(world, state)
    result = []
    for side, other in ((config.actor, config.target), (config.target, config.actor)):
        cohort = None
        ref = None
        if side.entity_key in factions:
            e = evidence[side.entity_key]
            c = side.cohort
            names = tuple(sorted(m.entity_key for m in side.named))
            _require((e.world_id, e.location_id, e.named_keys, e.cohort_id,
                      e.distribution_digest, e.scope, e.configuration_digest, e.snapshot_digest)
                     == (world.id, config.location_id, names, c.cohort_id if c else None,
                         c.distribution_digest if c else None, scope, digest, snap),
                     "stale or mismatched deployment evidence")
            _key(e.deployment_ref)
            ref = e.deployment_ref
            records = [f for f in state.faction_states
                       if "faction:" + f.faction_id == side.entity_key]
            _require(len(records) == 1, "missing or ambiguous faction membership")
            members = ["character:" + cid for cid in records[0].member_character_ids]
            _unique(members, "duplicate faction membership")
            actual_chars = {"character:" + ch.id for ch in world.world_bible.characters}
            _require(set(members) <= actual_chars and set(names) <= set(members)
                     and not set(members) & {n.entity_key for n in other.named},
                     "contest faction membership mismatch")
            if c is not None:
                _key(e.cohort_deployment_ref)
                _require(summary is not None and summary.cohort_id == c.cohort_id
                         and summary.distribution_digest == c.distribution_digest
                         and 1 <= summary.remaining + len(names) <= MAX_MEMBERS
                         and 1 <= len(summary.remaining_bands) + len(names) <= MAX_POOLS
                         and not {f.member_key for f in summary.promoted} & set(names),
                         "missing, stale or unrepresentable cohort remainder")
                cohort = CohortBinding(c.cohort_id, c.distribution_digest, e.cohort_deployment_ref,
                                       c.channel, c.ticks_per_minute_bp)
            else:
                _require(e.cohort_deployment_ref is None, "unexpected cohort deployment")
        factors = None
        if side.factors is not None:
            entries = {name: getattr(side.factors, name)
                       for name in ("organization", "command", "morale", "supply")
                       if getattr(side.factors, name) is not None}
            if entries:
                factors = ContestFactorBindings(**{
                    name: ReviewedContestFactor(item.attribute, item.owner, item.coefficient_bp)
                    for name, item in entries.items()})
        result.append(SideBinding(side.entity_key,
            tuple(ChannelBinding(**ch.model_dump()) for ch in side.channels),
            tuple(NamedBinding(n.entity_key, tuple(RateBinding(**rb.model_dump()) for rb in n.rates))
                  for n in side.named),
            side.participation, side.credits, side.credit_per_minute, cohort, ref, factors))
    return ContestBinding(config.world_id, config.rule_id, config.location_id, config.policy,
                          result[0], result[1], config.minutes)
