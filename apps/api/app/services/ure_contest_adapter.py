"""Read-only U05 runtime adapter for controller-owned integration.

No authorization, public schema, inventory/clock, mutation or persistence.
Bindings and deployment attestations are PRIVATE reviewed backend inputs,
never model payloads. Current scope is legacy named entities, plus one approved
U03 histogram remainder on a faction side; no inferred anonymous membership.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from hashlib import sha256
import json
import re

from app.domain.actions import ActionProposal, ActionRequest, RuleActionPayload
from app.schemas import WorldDefinition, WorldState
from app.services.action_preconditions import (
    build_action_validation_context, validate_action_preconditions,
)
from app.services.objective_resolution import LayeredObjectiveCheckSpec
from app.services.rule_engine import (
    DirectedContestActionRule, RuleError, resolve_attribute_space, resolve_layered_projection,
    validate_layered_values,
)
from app.services.ure_cohort_initialization import cohort_ledger, read_cohort_record
from app.services.ure_contest_channels import (
    BASIS_POINTS, CONTEST_FORMULA_VERSION, CONTEST_NODE, MAX_COUNTER,
    MAX_MEMBERS, MAX_POOLS, RATE_SCALE, ChannelRate, ChannelState, ContestRequest,
    ContestSide, ContestStageResult, PopulationSpan, compute_contest_stage,
)
from app.services.ure_math import Quantity, ReplayIdentity
from app.services.world_profile import resolve_world_profile

POLICY = "u05-canonical-protection-first-all-goals-minute-v1"


def _require(condition, reason):
    if not condition:
        raise RuleError(reason)


def _key(value):
    _require(type(value) is str and bool(re.fullmatch(r"[A-Za-z0-9_:-]{1,64}", value)),
             "invalid contest adapter key")


def _integer(value, lower, upper):
    _require(type(value) is int and lower <= value <= upper,
             "invalid bounded contest adapter integer")


def _tuple(items, cls, maximum, *, minimum=0):
    _require(type(items) is tuple and minimum <= len(items) <= maximum
             and all(type(x) is cls for x in items), "invalid contest adapter collection")


def _digest(value):
    return sha256(json.dumps(value, ensure_ascii=True, sort_keys=True,
                             separators=(",", ":"), allow_nan=False).encode("ascii")).hexdigest()


@dataclass(frozen=True)
class ChannelBinding:
    key: str
    progress: str
    protection: str
    carry: str
    coverage: str
    attenuation: str
    immunity: str
    goal: int


@dataclass(frozen=True)
class RateBinding:
    channel: str
    projection_rule: str
    ticks_per_minute_bp: int


@dataclass(frozen=True)
class NamedBinding:
    entity_key: str
    rates: tuple[RateBinding, ...]


@dataclass(frozen=True)
class CohortBinding:
    """Private reviewed association to the actual U03 cohort, not a roster claim.

    Controller must verify the cohort is deployed and belongs exclusively to
    this side, excluding all promoted members. Current U03 record has no
    faction/deployment authority; a caller-supplied ref is correlation only.
    """
    cohort_id: str
    distribution_digest: str
    deployment_ref: str
    channel: str
    ticks_per_minute_bp: int


@dataclass(frozen=True)
class ReviewedContestFactor:
    """One reviewed U05 contest factor binding (EDEN-ADR-URE2-005/006).

    A binding names *which owner* and *which reviewed attribute* to read; it is
    not a frozen multiplier. The effective coefficient is always read from
    current world state at settlement time, so a unit whose morale fell can
    still fight at the lower value.

    ``coefficient_bp`` is an optional review-time snapshot assertion. ``None``
    (the normal case) trusts the live attribute; a concrete value additionally
    requires the live attribute to still equal it.
    """

    attribute: str
    owner: str
    coefficient_bp: int | None = None


@dataclass(frozen=True)
class ContestFactorBindings:
    """Private reviewed four-factor binding for one contest side.

    Unbound factors stay neutral (10000 bp) so historical configurations keep
    their previous settlement exactly. A bound but invalid or unowned source is
    rejected by the caller, never silently neutralised.
    """

    organization: ReviewedContestFactor | None = None
    command: ReviewedContestFactor | None = None
    morale: ReviewedContestFactor | None = None
    supply: ReviewedContestFactor | None = None

    def entries(self):
        return tuple(
            (name, factor) for name, factor in (
                ("organization", self.organization), ("command", self.command),
                ("morale", self.morale), ("supply", self.supply),
            ) if factor is not None
        )


@dataclass(frozen=True)
class SideBinding:
    entity_key: str
    channels: tuple[ChannelBinding, ...]
    named: tuple[NamedBinding, ...]
    participation: str
    credits: str
    credit_per_minute: int
    cohort: CohortBinding | None = None
    # Explicit reviewed deployment evidence for abstract faction owner, even
    # when only named members participate. Not inferred from faction name.
    deployment_ref: str | None = None
    # EDEN-ADR-URE2-004 independent contest factors; neutral when absent.
    factors: "ContestFactorBindings | None" = None
    # EDEN-ADR-URE2-004 independent contest factors; neutral when absent.
    factors: ContestFactorBindings | None = None



@dataclass(frozen=True)
class ContestBinding:
    world_id: str
    rule_id: str
    location_id: str
    policy: str
    actor: SideBinding
    target: SideBinding
    minutes: int


@dataclass(frozen=True)
class CounterWrite:
    entity_key: str
    attribute: str
    before: int
    after: int


@dataclass(frozen=True)
class RateEvidence:
    entity_key: str
    channel: str
    source: str
    effective: Quantity
    rate: Quantity


@dataclass(frozen=True)
class ContestCandidate:
    identity: ReplayIdentity
    result: ContestStageResult
    writes: tuple[CounterWrite, ...]
    rates: tuple[RateEvidence, ...]

    def commitment(self):
        # The entire mechanical candidate is correlated; not an authorization.
        return _digest(["eden/ure2/u05-adapter-v1", asdict(self)])


def _values(package, state, key):
    _require(key in state.entity_attributes, "missing authoritative contest entity attributes")
    values = state.entity_attributes[key]
    validate_layered_values(package, values)
    return values


def _read(package, values, key, unit, maximum, *, boolean=False):
    _key(key)
    attr = package.attributes.get(key)
    _require(attr is not None and key in values, "missing reviewed contest attribute")
    attr.check(values[key])
    if boolean:
        _require(attr.kind == "boolean", "contest immunity must be categorical")
    else:
        _require(attr.kind == "integer" and attr.unit == unit and attr.minimum == 0
                 and type(attr.maximum) is int and 0 <= attr.maximum <= maximum,
                 "invalid reviewed contest counter bounds or unit")
    return values[key]


def _space(package, key, world_id):
    space = resolve_attribute_space(package, key, world_id)
    _require(space.minimum == 0, "contest requires zero-based typed counter")
    return space


def _signature(space):
    return (space.world_id, space.unit, space.definition.dimension,
            space.definition.identity, space.quantum, space.definition.reference_ticks)


U05_INTERMEDIATE_MAX_SCALE = 10 ** 20


def _side_factor_bp(package,state,binding,relevant,*,world=None,rule_id=None,side=None,player_ids=()):
    """Read the four independent U05 factors from current world state.

    EDEN-ADR-URE2-006: this returns the exact review operands, never a value
    collapsed onto the basis-point grid. Unbound factors are simply absent, so
    a historical configuration reproduces the previous settlement exactly.
    """
    factors = binding.factors
    entries = factors.entries() if factors is not None else ()
    base_values = {}
    for name, factor in entries:
        _key(factor.attribute)
        _key(factor.owner)
        if factor.coefficient_bp is not None:
            _integer(factor.coefficient_bp, 0, 2 * BASIS_POINTS)
        if factor.owner in relevant:
            owner_values = relevant[factor.owner]
        else:
            owner_values = _values(package, state, factor.owner)
            relevant[factor.owner] = owner_values
        actual = owner_values.get(factor.attribute)
        _require(type(actual) is int and 0 <= actual <= 2 * BASIS_POINTS,
                 f"contest {name} factor must resolve to a reviewed basis-point integer")
        if factor.coefficient_bp is not None:
            # Optional snapshot assertion only; dynamic attributes may legally
            # differ from the value recorded at review time.
            _require(actual == factor.coefficient_bp,
                     f"contest {name} factor snapshot assertion does not match current state")
        base_values[name]=actual
    # Legacy/private ordinary action slots have no NPL3 contest authority.
    # An explicit reviewed U05 action may modify a neutral, otherwise unbound
    # factor without inventing a live attribute source. Preserve the exact
    # historical operand tuple when no active modifier changes a neutral slot.
    if (world is not None and side is not None and player_ids
            and type(package.actions.get(rule_id)) is DirectedContestActionRule):
        from app.services.npl3_modifiers import project_contest_factors
        factor_names = ("organization", "command", "morale", "supply")
        bases = {name: base_values.get(name, BASIS_POINTS) for name in factor_names}
        effective, evidence = project_contest_factors(
            world, state, package, player_ids, rule_id, side, bases)
        if evidence:
            relevant.setdefault("__npl3_contest_modifier_evidence__", {}).update(evidence)
        return tuple(effective[name] for name in factor_names
                     if name in base_values or effective[name] != BASIS_POINTS)
    return tuple(base_values[name] for name, _ in entries)


def _exact_decimal_rescale(numerator, scale, max_scale):
    """Reduce a decimal fraction to ``max_scale`` or less, exactly first.

    ADR-URE2-006 layer 2: the denominator is always a power of ten, so trailing
    decimal zeroes are cancelled before any lossy step. Returns the reduced
    pair and whether a lossy rounding was required.
    """
    while scale > 1 and numerator % 10 == 0:
        numerator //= 10
        scale //= 10
    if scale <= max_scale:
        return numerator, scale, False
    # Layer 3: a single ROUND_HALF_UP step, never more than once.
    divisor = scale // max_scale
    quotient, remainder = divmod(numerator, divisor)
    if remainder * 2 >= divisor:
        quotient += 1
    return quotient, max_scale, True


def _rate(effective, source, counter, factor, factor_operands=()):
    """Reviewed per-minute rate with the independent U05 side factors applied.

    ADR-URE2-006 four-layer scheme:
      1. reviewed per-minute factor and side factors multiply as exact integers
         with scale 10000**n (private U05 intermediate up to 10**20)
      2. trailing decimal zeroes are cancelled first, so most cases stay exact
      3. only if still too precise, one ROUND_HALF_UP step onto the contest
         rate grid (MAX_RATE_SCALE)
      4. the public Quantity, solver, counter and persistence contracts are then
         used unchanged - no integer-tick shortcut
    """
    from app.services.ure_math import MAX_MANTISSA
    # The contest rate consumer is stricter than plain Quantity: it requires
    # scale <= MAX_RATE_SCALE (10**8). That is the grid we must land on.
    from app.services.ure_contest_channels import MAX_RATE_SCALE

    _integer(factor, 0, BASIS_POINTS)
    _require(type(factor_operands) is tuple and len(factor_operands) <= 4
             and all(type(bp) is int and 0 <= bp <= 2 * BASIS_POINTS
                     for bp in factor_operands),
             "invalid contest factor operands")
    _require(_signature(source) == _signature(counter)
             and effective.unit == source.unit, "contest rate reference-space mismatch")
    quantum = counter.quantum
    n, d = effective.mantissa * quantum.scale, effective.scale * quantum.mantissa
    ticks, remainder = divmod(n, d)
    _require(remainder == 0, "contest effective quantity not representable in ticks")

    operands = (factor,) + tuple(factor_operands)
    scale = BASIS_POINTS ** len(operands)
    _require(scale <= U05_INTERMEDIATE_MAX_SCALE,
             "contest factor scale exceeds the authorised U05 intermediate bound")
    numerator = ticks
    for bp in operands:
        numerator *= bp
    numerator, scale, _rounded = _exact_decimal_rescale(numerator, scale, MAX_RATE_SCALE)
    _require(0 <= numerator <= MAX_MANTISSA,
             "contest factor product exceeds the URE mantissa bound")
    return Quantity(numerator, scale, counter.unit)


def _present(ctx, key, location):
    _, cid = key.split(":", 1)
    _require(key in ctx.entities_by_key and cid in ctx.characters_by_id,
             "unknown contest named entity")
    if cid in ctx.protagonist_character_ids:
        actual = ctx.state.current_location_id if len(ctx.protagonist_character_ids) == 1 else None
    else:
        presence = ctx.npc_presence_by_id.get(cid)
        actual = presence.location_id if presence else None
    _require(actual == location, "named contest participant not co-present")


def _side(ctx,package,binding,location,rates,fields,relevant,*,rule_id,side):
    _key(binding.entity_key)
    kind, _, identifier = binding.entity_key.partition(":")
    _require(kind in ("character", "faction") and binding.entity_key in ctx.entities_by_key,
             "contest side must be canonical character or faction")
    _tuple(binding.channels, ChannelBinding, 8, minimum=1)
    _tuple(binding.named, NamedBinding, 12)
    _integer(binding.credit_per_minute, 0, MAX_COUNTER)
    named_keys = tuple(n.entity_key for n in binding.named)
    _require(len(set(named_keys)) == len(named_keys), "duplicate named contest participant")
    if kind == "character":
        _require(named_keys == (binding.entity_key,) and binding.cohort is None
                 and binding.deployment_ref is None, "individual side must bind itself only")
    else:
        _key(binding.deployment_ref)
        records = [f for f in ctx.state.faction_states if f.faction_id == identifier]
        _require(len(records) == 1, "missing or ambiguous faction membership")
        ids = records[0].member_character_ids
        _require(len(set(ids)) == len(ids) and all(i in ctx.characters_by_id for i in ids),
                 "invalid faction membership snapshot")
        _require(set(named_keys) <= {"character:" + i for i in ids},
                 "named participant not in authoritative faction")
    owner = _values(package, ctx.state, binding.entity_key)
    relevant[binding.entity_key] = owner
    # Membership is not deployment: an absent player must not strengthen an
    # entire faction, especially an opposing faction with overlapping rosters.
    player_ids = tuple(pid for pid in ctx.protagonist_character_ids
                       if "character:" + pid in named_keys)
    factor_bp = _side_factor_bp(package,ctx.state,binding,relevant,world=ctx.world,
        rule_id=rule_id,side=side,player_ids=player_ids)
    channel_keys = [c.key for c in binding.channels]
    _require(len(set(channel_keys)) == len(channel_keys), "duplicate contest channel")
    all_keys = [binding.participation, binding.credits]
    writes = [binding.credits]
    states, spaces = [], {}
    for c in sorted(binding.channels, key=lambda x: x.key):
        _key(c.key)
        _integer(c.goal, 1, MAX_COUNTER)
        all_keys += [c.progress, c.protection, c.carry, c.coverage, c.attenuation, c.immunity]
        writes += [c.progress, c.protection, c.carry]
        progress, protection = (_space(package, k, ctx.world.id) for k in (c.progress, c.protection))
        _require(_signature(progress) == _signature(protection)
                 and progress.maximum >= c.goal, "contest counter scale or goal mismatch")
        p = _read(package, owner, c.progress, progress.unit, MAX_COUNTER)
        shield = _read(package, owner, c.protection, progress.unit, MAX_COUNTER)
        carry = _read(package, owner, c.carry, "contest_carry", RATE_SCALE - 1)
        _require(package.attributes[c.carry].maximum == RATE_SCALE - 1,
                 "contest carry denominator not representable")
        states.append(ChannelState(c.key, progress.unit, c.goal, p, shield,
                    _read(package, owner, c.coverage, "contest_member", MAX_MEMBERS),
                    _read(package, owner, c.attenuation, "basis-point", BASIS_POINTS),
                    _read(package, owner, c.immunity, None, 0, boolean=True), carry))
        spaces[c.key] = progress
    _require(len(all_keys) == len(set(all_keys)), "aliased contest counter roles")
    cap = _read(package, owner, binding.participation, "contest_member", MAX_MEMBERS)
    credit = _read(package, owner, binding.credits, "contest_credit", MAX_COUNTER)
    fields[binding.entity_key] = {key: owner[key] for key in writes}
    population = []
    for member in sorted(binding.named, key=lambda n: n.entity_key):
        _key(member.entity_key)
        _require(member.entity_key.startswith("character:"), "named contest member must be character")
        _present(ctx, member.entity_key, location)
        values = _values(package, ctx.state, member.entity_key)
        relevant[member.entity_key] = values
        _tuple(member.rates, RateBinding, 8, minimum=1)
        _require(len(member.rates) == len(spaces)
                 and set(rb.channel for rb in member.rates) == set(spaces),
                 "named contest member requires exact channel mapping")
        member_rates = []
        for rb in sorted(member.rates, key=lambda x: x.channel):
            _key(rb.projection_rule)
            rule = package.actions.get(rb.projection_rule)
            check = rule.objective_check if rule else None
            _require(isinstance(check, LayeredObjectiveCheckSpec), "reviewed layered rate source required")
            if member.entity_key == binding.entity_key:
                _require(not (set(writes) & ({check.capability_attribute} | set(check.layered_attributes.input_keys))),
                         "contest writes alias capability projection inputs")
            source = _space(package, check.capability_attribute, ctx.world.id)
            projected = resolve_layered_projection(package, check, values, location_id=location)
            rate = _rate(projected.effective, source, spaces[rb.channel],
                         rb.ticks_per_minute_bp, factor_bp)
            rates.append(RateEvidence(member.entity_key, rb.channel, rb.projection_rule,
                                      projected.effective, rate))
            member_rates.append(ChannelRate(rb.channel, rate))
        population.append(PopulationSpan(member.entity_key, 0, 1, tuple(member_rates), True))
    if binding.cohort is not None:
        c = binding.cohort
        _require(type(c) is CohortBinding and kind == "faction" and len(spaces) == 1
                 and c.channel in spaces, "cohort requires approved single-channel faction binding")
        _key(c.cohort_id)
        _key(c.deployment_ref)
        record = read_cohort_record(ctx.world)
        ledger = cohort_ledger(ctx.world, ctx.state)
        _require(record is not None and ledger is not None
                 and record.plan.cohort_id == c.cohort_id
                 and record.distribution_digest == c.distribution_digest == ledger.distribution_digest
                 and record.plan.location_id == location,
                 "stale or mismatched reviewed cohort scope")
        source = _space(package, record.plan.attribute_id, ctx.world.id)
        promoted = {}
        for fact in ledger.members:
            promoted[fact.tick] = promoted.get(fact.tick, 0) + 1
            _require(fact.member_key not in named_keys, "promoted cohort member is read-only")
        # Actual immutable histogram minus the validated allocation ledger.
        # These are band quota slots, NOT U03 individual ordinal identities.
        # No per-member instantiation, no alias across bands, no second ledger.
        for i, band in enumerate(record.plan.bands):
            removed = promoted.get(band.tick, 0)
            _require(removed <= band.count, "cohort quota underflow")
            if removed == band.count:
                continue
            effective = source.quantity(band.tick)
            rate = _rate(effective, source, spaces[c.channel], c.ticks_per_minute_bp, factor_bp)
            band_key = f"cohort:{record.distribution_digest[:48]}:{i:02d}"
            rates.append(RateEvidence(band_key, c.channel, record.plan.attribute_id, effective, rate))
            population.append(PopulationSpan(band_key, removed, band.count - removed,
                                             (ChannelRate(c.channel, rate),)))
    _require(1 <= len(population) <= MAX_POOLS, "contest population exceeds independent span contract")
    return ContestSide(binding.entity_key, tuple(population), tuple(states), cap,
                       credit, binding.credit_per_minute), spaces


def build_contest_candidate(world: WorldDefinition, state: WorldState, binding: ContestBinding,
                            action: ActionRequest, proposal: ActionProposal, *,
                            scope: tuple[str, str], attempt_id: str,
                            disengage: bool = False) -> ContestCandidate:
    """Re-derive private candidate from original authoritative context.

    Caller must first authorize reviewed binding, F6 decision/deployment, legal
    write sets and interval, never accept this helper as authority. Actual
    existing action preconditions are independently rerun, not supplied flags.
    """
    _require(type(binding) is ContestBinding and type(binding.actor) is SideBinding
             and type(binding.target) is SideBinding and binding.world_id == world.id
             and binding.policy == POLICY, "unreviewed contest binding or world")
    _integer(binding.minutes, 1, 60)
    _require(type(disengage) is bool and type(scope) is tuple and len(scope) == 2,
             "invalid trusted contest scope or decision")
    ctx = build_action_validation_context(world, state)
    package = resolve_world_profile(ctx.world.world_bible).rule_package
    _require(package is not None and binding.location_id in ctx.locations_by_id,
             "invalid contest world or location")
    rule = package.actions.get(binding.rule_id)
    # Until controller introduces an explicit reviewed U05 action field, use
    # only an exclusive generic action slot supplied by PRIVATE binding.
    # This does not turn an ordinary action into an authorized contest.
    _require(rule is not None and rule.requires_target and rule.distinct_target
             and rule.minutes >= binding.minutes and rule.success_percent == 100
             and not any((rule.objective_check, rule.objective_contest, rule.objective_work,
                          rule.objective_work_gate, rule.objective_allocation_gate,
                          rule.costs, rule.success_effects, rule.failure_effects)),
             "contest requires exclusive reviewed action slot")
    _require(action.rule_version == package.version and action.intent == rule.label
             and action.actor_ref.storage_key == binding.actor.entity_key
             and [r.storage_key for r in action.target_refs] == [binding.target.entity_key]
             and binding.actor.entity_key != binding.target.entity_key
             and action.location_ref is not None and action.location_ref.id == binding.location_id
             and isinstance(proposal.payload, RuleActionPayload)
             and proposal.payload.rule_id == binding.rule_id and not proposal.payload.parameters
             and proposal.location_ref == action.location_ref
             and proposal.target_refs == action.target_refs,
             "contest action/target/location binding mismatch")
    validation = validate_action_preconditions(ctx, action, proposal)
    _require(validation.is_valid, "actual contest action preconditions failed")
    names_a = {n.entity_key for n in binding.actor.named}
    names_b = {n.entity_key for n in binding.target.named}
    _require(not names_a & names_b and not (binding.actor.cohort and binding.target.cohort),
             "duplicate contest population ownership")
    # Faction membership can overlap: do not count a member of opposing
    # faction as an independent opposing-side participant.
    for side, other_names in ((binding.actor, names_b), (binding.target, names_a)):
        if side.entity_key.startswith("faction:"):
            fid = side.entity_key.split(":", 1)[1]
            for f in ctx.state.faction_states:
                if f.faction_id == fid:
                    _require(not (other_names & {"character:" + i for i in f.member_character_ids}),
                             "opposing faction membership overlap")
    extras = (names_a | names_b) - {binding.actor.entity_key, binding.target.entity_key}
    _require({r.storage_key for r in action.participant_refs} == extras
             and {r.storage_key for r in proposal.participant_refs} == extras,
             "contest named participants not bound to action")
    # Admission is a read-only predicate, not a grant of review or actor authority.
    # The separately authorized zero-time withdrawal retains its existing contract.
    # Replay calls this same builder with the original archived snapshot.
    if not disengage:
        from app.services.ure_contest_admission import evaluate_contest_admission
        _require(evaluate_contest_admission(package, state, binding) is True,
                 "contest admission conditions not satisfied")
    rates, fields, relevant = [], {}, {}
    actor, a_spaces = _side(ctx,package,binding.actor,binding.location_id,rates,fields,relevant,
                            rule_id=binding.rule_id,side="actor")
    target, b_spaces = _side(ctx,package,binding.target,binding.location_id,rates,fields,relevant,
                             rule_id=binding.rule_id,side="target")
    _require(set(a_spaces) == set(b_spaces) and all(
        _signature(a_spaces[k]) == _signature(b_spaces[k]) for k in a_spaces),
        "opposing contest channel reference-space mismatch")
    request = ContestRequest(actor, target, binding.minutes, True, disengage)
    # Bind actual original input values, verified action context, membership,
    # cohort ledger, and time. Only digests leave this helper as correlation.
    snapshot = _digest([state.schema_version, state.turn_index, state.day_index, state.minute_of_day,
        state.current_location_id, relevant,
        [f.model_dump(mode="json") for f in state.faction_states],
        [e.model_dump(mode="json") for e in state.entity_states],
        {k: v.model_dump(mode="json") for k, v in ctx.npc_presence_by_id.items()},
        action.model_dump(mode="json"), proposal.model_dump(mode="json"), disengage])
    record = read_cohort_record(ctx.world)
    config = _digest([asdict(binding), package.model_dump(mode="json"),
                      record.model_dump(mode="json") if record else None])
    identity = ReplayIdentity(world.id, scope[0], scope[1], attempt_id, actor.key,
                              CONTEST_NODE, CONTEST_FORMULA_VERSION, snapshot, config)
    result = compute_contest_stage(request, identity)
    writes = []
    for side, after in ((binding.actor, result.actor_after), (binding.target, result.target_after)):
        values = {side.credits: after.credits}
        by_channel = {c.key: c for c in after.channels}
        for c in side.channels:
            updated = by_channel[c.key]
            values.update({c.progress: updated.progress, c.protection: updated.protection,
                           c.carry: updated.carry})
        for key, value in sorted(values.items()):
            package.attributes[key].check(value)
            writes.append(CounterWrite(side.entity_key, key, fields[side.entity_key][key], value))
    return ContestCandidate(identity, result, tuple(sorted(writes, key=lambda w: (w.entity_key, w.attribute))),
                            tuple(sorted(rates, key=lambda e: (e.entity_key, e.channel))))


def verify_contest_candidate(candidate: ContestCandidate, world: WorldDefinition, state: WorldState,
                             binding: ContestBinding, action: ActionRequest, proposal: ActionProposal,
                             *, scope: tuple[str, str], attempt_id: str,
                             disengage: bool = False) -> ContestCandidate:
    """F3 helper: independently rebuild; compare full detached evidence, not hash alone."""
    expected = build_contest_candidate(world, state, binding, action, proposal,
                                       scope=scope, attempt_id=attempt_id, disengage=disengage)
    _require(type(candidate) is ContestCandidate and candidate == expected
             and candidate.commitment() == expected.commitment(),
             "contest candidate mismatch against original authoritative snapshot")
    return expected
