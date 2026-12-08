"""N02 local resource candidates. Existing authority only; no commit or dispatch.

The caller is the trusted runtime, not a model or public API. A candidate is
not an accepted receipt. F3 and the saved session transaction remain owners.
"""
from dataclasses import dataclass
from hashlib import sha256

from app.domain.actions import ActionRequest, ActionProposal, RuleActionPayload
from app.domain.entities import EntityRef
from app.schemas import WorldDefinition, WorldState, WorldEventRecord
from app.services import external_pair, external_resource_grant as grant
from app.services import opportunity_rules as op, rule_engine
from app.services.action_executor import ActionExecutor
from app.services.action_preconditions import (
    build_action_validation_context, validate_action_preconditions,
)
from app.services.world_profile import resolve_world_profile


@dataclass(frozen=True)
class BalanceWrite:
    owner: str
    attribute: str
    unit: str | None
    bounds: tuple[int, int]
    before: int
    after: int


@dataclass(frozen=True)
class ResourceCandidate:
    state: WorldState
    writes: tuple[BalanceWrite, ...]
    snapshot_digest: str
    configuration_digest: str
    occurrence_id: str
    read_balances: tuple[tuple[str, str, int | bool | str], ...]
    event_inputs: tuple[WorldEventRecord, ...]
    record_refs: tuple[str, ...]
    consumed_minutes: int


def configuration_digest(world: WorldDefinition) -> str:
    # Local ordinary-action binding, not a new persisted identity or DSL.
    return sha256(world.model_dump_json().encode("utf-8")).hexdigest()


def _protected(package):
    keys = {key for rule in package.actions.values()
            if rule.objective_contest is not None
            for key in rule.objective_contest.counter_keys}
    # This frozen N01 base exposes protected contest counters only through
    # ObjectiveContestSpec.counter_keys. It has no standalone reserved-counter
    # schema or protected_layered_keys function; do not invent either here.
    # On a future integration that owns the layered API, use its actual hook.
    protect = getattr(rule_engine, "protected_layered_keys", None)
    if protect is not None:
        keys.update(protect(package))
    directed = getattr(rule_engine, "directed_contest_keys", None)
    if directed is not None:
        keys.update(directed(package))
    return keys


def _read(state, package, owner, key):
    if key not in package.attributes or owner not in state.entity_attributes:
        raise ValueError("missing reviewed resource account")
    values = state.entity_attributes[owner]
    if key not in values:
        raise ValueError("missing actual balance")
    value = values[key]
    package.attributes[key].check(value)
    return value


def _write(state, candidate, package, owner, key):
    spec = package.attributes[key]
    if (key in _protected(package) or spec.kind != "integer"
            or spec.minimum is None or spec.maximum is None):
        raise ValueError("protected or unbounded resource")
    before = _read(state, package, owner, key)
    after = _read(candidate, package, owner, key)
    if type(before) is not int or type(after) is not int:
        raise ValueError("integer balance required")
    return BalanceWrite(owner, key, spec.unit, (spec.minimum, spec.maximum), before, after)


def reviewed_external_resource(world: WorldDefinition, state: WorldState,
                               request: ActionRequest, proposal: ActionProposal) -> ResourceCandidate:
    """V1–5 existing reviewed resource authority; pairs always remain atomic."""
    paired = proposal.action_kind == "system.external_pair"
    if paired:
        if not external_pair.validate_binding(world, state, request, proposal):
            raise ValueError("invalid reviewed pair binding")
        key, opening = proposal.payload.grant_id, proposal.payload.opportunity_id
    else:
        if not grant.validate_binding(world, state, request, proposal):
            raise ValueError("invalid reviewed resource binding")
        key, opening = proposal.payload.grant_id, None
    _, spec, player, package, _, _, digest = grant.config_for(world, key, opening)
    owner = EntityRef(kind="character", id=player.id).storage_key
    if spec.attribute_id in _protected(package):
        raise ValueError("protected resource")
    _read(state, package, owner, spec.attribute_id)
    if paired:
        candidate = external_pair.candidate(world, state, proposal)
        events = (op.canonical_opening_event(world, state, opening),
                  grant.canonical_event(world, state, key, opening))
    else:
        from app.services.npl_capability_registry import dispatch_standalone
        candidate = dispatch_standalone(world, state, request, proposal)
        events = (grant.canonical_event(world, state, key),)
    write = _write(state, candidate, package, owner, spec.attribute_id)
    expected = {k: dict(v) for k, v in state.entity_attributes.items()}
    expected[owner][spec.attribute_id] = write.after
    records = candidate.entity_states[len(state.entity_states):]
    if (write.after - write.before != grant.resource_delta(spec)
            or candidate.entity_attributes != expected
            or candidate.entity_states[:len(state.entity_states)] != state.entity_states
            or len(records) != (2 if paired else 1)
            or candidate.model_copy(update={"entity_attributes": state.entity_attributes,
                                           "entity_states": state.entity_states}) != state):
        raise ValueError("unexpected resource candidate writes")
    reads = tuple((owner, k, _read(state, package, owner, k))
                  for k in sorted(package.attributes))
    return ResourceCandidate(candidate, (write,), op.snapshot_digest(state), digest,
                             request.action_id, reads, events,
                             tuple(record.ref.storage_key for record in records), 0)


def _f2_normalized_attributes(world: WorldDefinition, state: WorldState, package):
    """Mirror F2's legacy character/faction default projection, fail closed otherwise.

    RulePackageActionHandler initializes every authored character/faction with
    every package attribute before executing a rule, then stores that complete
    projection back on its detached candidate. Missing unrelated attributes
    therefore appear at their declared defaults in a legal F2 candidate. Do
    not silently accept F2's other sanitization behavior: unknown owners/keys
    or invalid existing values are rejected here rather than dropped/repaired.
    """
    owners = {
        *(EntityRef(kind="character", id=item.id).storage_key
          for item in world.world_bible.characters if item.id),
        *(EntityRef(kind="faction", id=item.id).storage_key
          for item in world.world_bible.factions if item.id),
    }
    if set(state.entity_attributes) - owners:
        raise ValueError("unexpected F2 resource attribute owner")
    allowed = set(package.attributes)
    normalized = {}
    for owner in sorted(owners):
        current = state.entity_attributes.get(owner, {})
        if set(current) - allowed:
            raise ValueError("unexpected F2 resource attribute")
        values = {}
        for key, spec in package.attributes.items():
            value = current[key] if key in current else spec.default
            # Match F2's default fill, but never its repair of a corrupt value.
            spec.check(value)
            values[key] = value
        if values:
            normalized[owner] = values
    return normalized


def reviewed_player_transfer(world: WorldDefinition, state: WorldState,
                             request: ActionRequest, proposal: ActionProposal, *,
                             expected_snapshot_digest: str,
                             expected_configuration_digest: str) -> ResourceCandidate:
    """Finite ordinary player-owned transfer, via the actual F2 RulePackage handler.

    Only a single deterministic transfer of the player's own balance is in
    this local scope. Recipient consent or director/system transfers are not
    inferred. More elaborate reviewed actions remain in their existing owner.
    """
    if (expected_snapshot_digest != op.snapshot_digest(state)
            or expected_configuration_digest != configuration_digest(world)):
        raise ValueError("stale transfer binding")
    if (request.requested_by != "player" or request.actor_ref.kind != "character"
            or proposal.action_kind != "player.rule"
            or not isinstance(proposal.payload, RuleActionPayload)
            or len(request.target_refs) != 1 or request.target_refs != proposal.target_refs
            or request.actor_ref == request.target_refs[0]
            or request.expected_turn_index != state.turn_index):
        raise ValueError("invalid player transfer binding")
    package = resolve_world_profile(world.world_bible).rule_package
    if package is None or request.rule_version != package.version:
        raise ValueError("unknown reviewed rule package")
    key = proposal.payload.rule_id
    rule = package.actions.get(key)
    if (rule is None or op.is_opportunity_rule(world, key)
            or not rule.requires_target or not rule.distinct_target
            or rule.success_percent != 100 or rule.costs or rule.failure_effects
            or len(rule.success_effects) != 1
            or any((rule.objective_check, rule.objective_work, rule.objective_work_gate,
                    rule.objective_allocation_gate, rule.objective_contest))
            or getattr(rule, "directed_contest", None) is not None):
        raise ValueError("not a supported ordinary transfer rule")
    effect = rule.success_effects[0]
    if (effect.op != "transfer" or effect.role != "actor"
            or type(effect.value) is not int or effect.value <= 0):
        raise ValueError("only player-owned positive transfer supported")
    attr = package.attributes[effect.attribute]
    if (effect.attribute in _protected(package) or attr.kind != "integer"
            or attr.unit is None or attr.minimum is None or attr.maximum is None):
        raise ValueError("protected or untyped transfer resource")
    # Both roles use the identical reviewed package attribute, not a unit
    # string supplied by the caller or an implicit cross-space conversion.
    source, target = request.actor_ref.storage_key, request.target_refs[0].storage_key
    reads = {(owner, effect.attribute): _read(state, package, owner, effect.attribute)
             for owner in (source, target)}
    # F2 fills missing attributes on every authored legacy character/faction
    # from RulePackage defaults. Model that exact projection for the candidate,
    # while rejecting unknown owners/keys and corrupt existing values.
    expected = _f2_normalized_attributes(world, state, package)
    for condition in rule.conditions:
        owner = source if condition.role == "actor" else target
        reads[(owner, condition.attribute)] = _read(state, package, owner, condition.attribute)
    context = build_action_validation_context(world, state)
    preconditions = validate_action_preconditions(context, request, proposal)
    if not preconditions.is_valid:
        raise ValueError("transfer preconditions rejected")
    # ActionExecutor invokes existing execute_action; it owns role/location
    # validation, ordinary rule execution and detached outcome construction.
    result = ActionExecutor().execute(context, request, proposal, preconditions)
    if result.status != "accepted" or result.outcome != "success":
        raise ValueError("transfer blocked by existing F2")
    if result.warnings:
        raise ValueError("F2 would repair invalid existing resource attributes")
    candidate = result.candidate_state
    debit, credit = (_write(state, candidate, package, owner, effect.attribute)
                     for owner in (source, target))
    expected[source][effect.attribute] = debit.after
    expected[target][effect.attribute] = credit.after
    if (debit.before - debit.after != effect.value
            or credit.after - credit.before != effect.value
            or debit.before + credit.before != debit.after + credit.after
            or candidate.entity_attributes != expected
            or candidate.model_copy(update={"entity_attributes": state.entity_attributes}) != state):
        raise ValueError("unexpected transfer writes or normalization")
    return ResourceCandidate(candidate, (debit, credit), expected_snapshot_digest,
                             expected_configuration_digest, request.action_id,
                             tuple((o, k, v) for (o, k), v in sorted(reads.items())),
                             (), (), result.consumed_minutes)


def is_registered_transfer(world, package, key, rule):
    """Recognize the finite N02 subset, not every historical transfer rule."""
    if (rule is None or op.is_opportunity_rule(world, key)
            or not rule.requires_target or not rule.distinct_target
            or rule.success_percent != 100 or rule.costs or rule.failure_effects
            or len(rule.success_effects) != 1
            or any((rule.objective_check, rule.objective_work, rule.objective_work_gate,
                    rule.objective_allocation_gate, rule.objective_contest))
            or getattr(rule, "directed_contest", None) is not None):
        return False
    effect = rule.success_effects[0]
    attr = package.attributes.get(effect.attribute)
    return (effect.op == "transfer" and effect.role == "actor"
            and type(effect.value) is int and effect.value > 0
            and attr is not None and attr.kind == "integer" and attr.unit is not None
            and attr.minimum is not None and attr.maximum is not None
            and effect.attribute not in _protected(package))


def verify_transfer_candidate(world, state, request, proposal, package, candidate):
    """Shared F2/F3 guard; no nested executor, no writes and no time advance."""
    from app.services.npl_capability_registry import require_enabled
    require_enabled("resource", "transfer", 1)
    key = proposal.payload.rule_id
    rule = package.actions.get(key)
    if not is_registered_transfer(world, package, key, rule):
        raise ValueError("unregistered transfer contract")
    player = op.protagonist(world)
    if (player is None or request.requested_by != "player"
            or request.actor_ref != EntityRef(kind="character", id=player.id)
            or request.action_id != proposal.action_id
            or proposal.action_kind != "player.rule"
            or request.rule_version != package.version
            or request.expected_turn_index != state.turn_index
            or request.target_refs != proposal.target_refs
            or len(request.target_refs) != 1
            or request.target_refs[0] == request.actor_ref):
        raise ValueError("transfer owner or authority mismatch")
    effect = rule.success_effects[0]
    source, target = request.actor_ref.storage_key, request.target_refs[0].storage_key
    expected = _f2_normalized_attributes(world, state, package)
    debit, credit = (_write(state, candidate, package, owner, effect.attribute)
                     for owner in (source, target))
    expected[source][effect.attribute] = debit.after
    expected[target][effect.attribute] = credit.after
    if (debit.before - debit.after != effect.value
            or credit.after - credit.before != effect.value
            or debit.before + credit.before != debit.after + credit.after
            or debit.unit != credit.unit
            or candidate.entity_attributes != expected
            or candidate.model_copy(update={"entity_attributes": state.entity_attributes}) != state):
        raise ValueError("transfer violates conservation or write contract")
    return debit, credit
