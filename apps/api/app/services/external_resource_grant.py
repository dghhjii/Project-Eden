"""F7 E05/E06: one authored, one-shot external integer-resource grant.

The existing RulePackage owns the balance and the later consuming action.
The extension record is only the once-only occurrence identity, not another
balance. No arbitrary NPC effects, transfer, deadline, model input or clock.
"""
from __future__ import annotations

import json
import re
from hashlib import sha256
from typing import Literal

from pydantic import Field, StrictInt, StrictStr

from app.domain.actions import ActionProposal, ActionRequest, ResourceGrantPayload
from app.domain.narrative_program import NarrativeProgram
from app.domain.entities import ComponentInstance, DomainModel, EntityRef, EntityState
from app.schemas import WorldEventRecord
from app.services.opportunity_rules import (
    SYSTEM, MAX_DEFINITIONS, COOLDOWN_MINUTES, clock, snapshot_digest,
    protagonist, definitions as opportunities, config_for as opportunity_config,
    read_record as opportunity_record, is_active, declined_turn, player_declined_turn,
    npc_claimed_turn, expired_turn, is_opportunity_rule, _pruned_occurrence,
)
from app.services.rule_engine import (
    MechanicsState, EntityState as MechanicsEntityState, RuleActionRequest,
    execute_action, checked_integer_add, protected_layered_keys,
)
from app.services.world_profile import resolve_world_profile
from app.services.state_transition import CURRENT_WORLD_STATE_SCHEMA_VERSION

CONFIG = "eden_external_resource_grant"
STATE = "eden_external_resource_grant_state"


class ResourceGrantConfig(DomainModel):
    mode: Literal["optional", "no_intervention"]
    location_id: StrictStr = Field(min_length=1, max_length=64)
    beneficiary_character_id: StrictStr = Field(min_length=1, max_length=64)
    attribute_id: StrictStr = Field(min_length=1, max_length=64)
    amount: StrictInt = Field(ge=1, le=20)
    consumer_rule_id: StrictStr = Field(min_length=1, max_length=64)
    not_before_turn: StrictInt = Field(ge=1)


class ResourceDebitConfig(ResourceGrantConfig):
    """NPL-01 V4: explicit one-shot loss, never a negative legacy grant."""
    operation: Literal["debit"]


def resource_delta(spec):
    return -spec.amount if isinstance(spec, ResourceDebitConfig) else spec.amount


def crosses_consumer_threshold(spec, rule, before, after):
    cost = -rule.costs[0].value
    return (after < cost <= before if isinstance(spec, ResourceDebitConfig)
            else before < cost <= after)


class PairedResourceGrantConfig(ResourceGrantConfig):
    """V2 explicit pair-only activation; V1 independent definitions unchanged."""
    paired_opportunity_id: StrictStr = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]{0,47}$")


class ComposableResourceGrantConfig(ResourceGrantConfig):
    """V3: one one-shot grant, a bounded list of authorized alternative legs."""
    paired_opportunity_ids: list[StrictStr] = Field(min_length=1, max_length=MAX_DEFINITIONS - 1)


class ComposableResourceDebitConfig(ResourceDebitConfig):
    """V5: reviewed programs referencing only one debit and existing slots."""
    programs: list[NarrativeProgram] = Field(min_length=1, max_length=MAX_DEFINITIONS - 1)


def is_composable(spec):
    return isinstance(spec, (ComposableResourceGrantConfig, ComposableResourceDebitConfig))


def authorized_keys(spec):
    if isinstance(spec, ComposableResourceDebitConfig):
        return tuple(sorted(p.opening_id for p in spec.programs))
    if isinstance(spec, PairedResourceGrantConfig):
        return (spec.paired_opportunity_id,)
    if isinstance(spec, ComposableResourceGrantConfig):
        return tuple(sorted({key for key in spec.paired_opportunity_ids
                             if re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,47}$", key)}))
    return ()


class ResourceGrantRecord(DomainModel):
    applied_turn: StrictInt = Field(ge=1)
    applied_minute: StrictInt = Field(ge=0)
    world_time: StrictStr = Field(max_length=120)
    before: StrictInt = Field(ge=0)
    after: StrictInt = Field(ge=0)
    config_digest: StrictStr = Field(pattern=r"^[a-f0-9]{64}$")


def definitions(world):
    return tuple(e for e in world.world_bible.entities
                 if e.ref.kind == "external_effect" and CONFIG in e.components)


def event_id(key, turn):
    return f"turn-{turn}-resource-grant-{key}"


def reserved_event(world, value):
    return bool(value and any(
        re.fullmatch(r"turn-[0-9]+-resource-grant-" + re.escape(e.ref.id), value)
        for e in definitions(world)
    ))


def config_for(world, key, opportunity_id=None):
    # This first slice permits one explicit source per world, not a renewable
    # grant registry or an unrestricted money/resource creation mechanism.
    entries = definitions(world)
    if (len(entries) != 1 or len(entries) + len(opportunities(world)) > MAX_DEFINITIONS
            or entries[0].ref.id != key or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,47}", key)
            or key != key.rstrip("-_")):
        raise ValueError("unsupported resource grant identity or capacity")
    entity = entries[0]
    component = entity.components[CONFIG]
    if (component.schema_version not in {1, 2, 3, 4, 5} or entity.attribute_schema or set(entity.components) != {CONFIG}):
        raise ValueError("unsupported resource grant definition")
    model = {1: ResourceGrantConfig, 2: PairedResourceGrantConfig,
             3: ComposableResourceGrantConfig, 4: ResourceDebitConfig,
             5: ComposableResourceDebitConfig}[component.schema_version]
    spec = model.model_validate(component.data)
    player = protagonist(world)
    if (player is None or spec.beneficiary_character_id != player.id
            or sum(l.id == spec.location_id for l in world.world_bible.locations) != 1):
        raise ValueError("invalid beneficiary or scope")
    EntityRef(kind="location", id=spec.location_id)
    EntityRef(kind="character", id=player.id)
    package = resolve_world_profile(world.world_bible).rule_package
    if package is None or is_opportunity_rule(world, spec.consumer_rule_id):
        raise ValueError("grant requires an ordinary existing rule")
    if spec.attribute_id in protected_layered_keys(package):
        raise ValueError("external resource cannot write protected layered attribute")
    attr = package.attributes.get(spec.attribute_id)
    rule = package.actions.get(spec.consumer_rule_id)
    if (attr is None or attr.kind != "integer" or attr.minimum != 0
            or attr.maximum is None or rule is None or rule.requires_target or rule.same_location
            or rule.success_percent != 100 or rule.conditions or rule.failure_effects
            or len(rule.costs) != 1 or not rule.label.strip() or rule.label != rule.label.strip()
            or sum(r.label.strip().casefold() == rule.label.casefold() for r in package.actions.values()) != 1):
        raise ValueError("unsupported grant consumer")
    cost = rule.costs[0]
    if (cost.role != "actor" or cost.op != "add" or cost.attribute != spec.attribute_id
            or type(cost.value) is not int or not 1 <= -cost.value <= 20
            or any(e.attribute == spec.attribute_id for e in rule.success_effects)):
        raise ValueError("consumer must debit the granted resource")
    if isinstance(spec, ResourceDebitConfig) and any((
            rule.objective_check, rule.objective_work, rule.objective_work_gate,
            rule.objective_allocation_gate, rule.objective_contest)):
        raise ValueError("debit requires ordinary non-URE consumer")
    if isinstance(spec, ComposableResourceDebitConfig):
        keys = authorized_keys(spec)
        if len(keys) != len(set(keys)) or any(
                p.debit_id != key or p.when.value > attr.maximum for p in spec.programs):
            raise ValueError("invalid or duplicate narrative capability binding")
        # Verify every configured leg, even if no candidate is currently due.
        for slot_key in keys:
            if sum(e.ref.id == slot_key for e in opportunities(world)) != 1:
                raise ValueError("missing authorized opportunity")
    # The authored source and its ordinary consumer are bound to the record.
    bound = {
        "definition": entity.model_dump(mode="json"),
        "attribute": attr.model_dump(mode="json"), "rule": rule.model_dump(mode="json"),
        "package_version": package.version,
    }
    if isinstance(spec, ResourceDebitConfig):
        # Bind every ordinary consumer attribute on which the detached
        # before/after success test depends. Preserve legacy V1–3 digests.
        bound["debit_consumer_attributes"] = {
            effect.attribute: package.attributes[effect.attribute].model_dump(mode="json")
            for effect in rule.success_effects}
    if isinstance(spec, PairedResourceGrantConfig):
        if opportunity_id is not None and opportunity_id != spec.paired_opportunity_id:
            raise ValueError("unauthorized static pair")
        opportunity_id = spec.paired_opportunity_id
    if opportunity_id is not None:
        if opportunity_id not in authorized_keys(spec):
            raise ValueError("unauthorized pair")
        from app.services.opportunity_rules import CONFIG as OP_CONFIG
        slot, opening, claim = opportunity_config(world, opportunity_id)
        writes = {effect.attribute for effect in claim.success_effects}
        if (slot.components[OP_CONFIG].schema_version != 1
                or opening.location_id != spec.location_id or opening.mode != spec.mode
                or writes.intersection({spec.attribute_id, *(e.attribute for e in rule.success_effects)})
                or (isinstance(spec, ComposableResourceDebitConfig)
                    and claim.objective_allocation_gate is not None
                    and claim.objective_allocation_gate.capability_attribute == spec.attribute_id)):
            raise ValueError("incompatible paired opportunity")
        bound["paired_opportunity"] = {
            "definition": slot.model_dump(mode="json"), "rule": claim.model_dump(mode="json"),
            "reward_attributes": {key: package.attributes[key].model_dump(mode="json") for key in sorted(writes)},
            "consumer_attributes": {key: package.attributes[key].model_dump(mode="json")
                                    for key in sorted({e.attribute for e in rule.success_effects})},
        }
        if isinstance(spec, ComposableResourceDebitConfig) and claim.objective_allocation_gate is not None:
            gate_key = claim.objective_allocation_gate.capability_attribute
            bound["paired_opportunity"]["allocation_attribute"] = package.attributes[gate_key].model_dump(mode="json")
    digest = sha256(json.dumps(bound, ensure_ascii=False, sort_keys=True,
                              separators=(",", ":")).encode("utf-8")).hexdigest()
    return entity, spec, player, package, attr, rule, digest


def _event(entity, spec, player, attr, rule, record):
    occurrence = event_id(entity.ref.id, record.applied_turn)
    summary = (f"外部损耗“{entity.name}”：{attr.label}减少{spec.amount}。{rule.label}所需资源不足。"
               if isinstance(spec, ResourceDebitConfig)
               else f"补给“{entity.name}”：{attr.label}增加{spec.amount}。现在可尝试：{rule.label}。")
    return WorldEventRecord(
        id=occurrence, turn_index=record.applied_turn, event_type="story_event",
        summary=summary[:500],
        location_id=spec.location_id, known_by_character_ids=[player.id],
        participant_character_ids=[], importance=2, world_time=record.world_time,
        day_index=record.applied_minute // 1440 + 1,
        minute_of_day=record.applied_minute % 1440,
        actor_ref=SYSTEM, target_refs=[entity.ref, EntityRef(kind="character", id=player.id)],
        source_action_id=occurrence,
    )


def _read_record(world, state, key, opportunity_id=None):
    entity, spec, player, _, attr, rule, digest = config_for(world, key, opportunity_id)
    stored = [e for e in state.entity_states if e.ref == entity.ref]
    occurrences = [e for e in state.events if reserved_event(world, e.id)
                   or reserved_event(world, e.source_action_id)]
    if not stored:
        if occurrences:
            raise ValueError("missing grant record")
        return None
    if len(stored) != 1:
        raise ValueError("duplicate grant record")
    item = stored[0]
    if (item.attributes or set(item.components) != {STATE}
            or item.location_ref != EntityRef(kind="location", id=spec.location_id)
            or item.components[STATE].schema_version != 1):
        raise ValueError("invalid grant record")
    record = ResourceGrantRecord.model_validate(item.components[STATE].data)
    if (record.config_digest != digest or spec.mode != "optional"
            or not spec.not_before_turn <= record.applied_turn <= state.turn_index
            or record.applied_minute > clock(state)
            or checked_integer_add(attr, record.before, resource_delta(spec)) != record.after
            or not crosses_consumer_threshold(spec, rule, record.before, record.after)):
        raise ValueError("invalid grant arithmetic or chronology")
    if isinstance(spec, ComposableResourceDebitConfig):
        guards = [p.when.value for p in spec.programs if p.opening_id == opportunity_id]
        if len(guards) != 1 or record.before < guards[0]:
            raise ValueError("invalid recorded narrative guard")
    expected = _event(entity, spec, player, attr, rule, record)
    if occurrences != [expected] and (occurrences or not _pruned_occurrence(state, record.applied_turn)):
        raise ValueError("invalid or missing accepted grant occurrence")
    return record


def paired_keys(world):
    """All declared existing pair-only legs, even if the list is invalid."""
    keys = set()
    for entity in definitions(world):
        component = entity.components[CONFIG]
        if component.schema_version == 2:
            values = [component.data.get("paired_opportunity_id")]
        elif component.schema_version == 3:
            raw = component.data.get("paired_opportunity_ids")
            values = raw if isinstance(raw, list) else []
        elif component.schema_version == 5:
            # Fail closed even when a declared program is malformed. Do not
            # promote its referenced slot into a standalone authorization.
            raw = component.data.get("programs")
            values = [e.get("capability_id") for p in raw if isinstance(p, dict)
                      for e in p.get("effects", []) if isinstance(e, dict)
                      and e.get("kind") == "opportunity_open"] if isinstance(raw, list) and 1 <= len(raw) < MAX_DEFINITIONS and all(
                          isinstance(p, dict) and isinstance(p.get("effects"), list)
                          and len(p["effects"]) == 2 for p in raw) else [
                              e.ref.id for e in opportunities(world)]
        else:
            continue
        keys.update(value for value in values if isinstance(value, str)
                    and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,47}$", value))
    return frozenset(keys)


def pair_only(world, key):
    return any(e.ref.id == key and e.components[CONFIG].schema_version in {2, 3, 5}
               for e in definitions(world))


def read_record(world, state, key):
    if pair_only(world, key):
        from app.services.external_pair import read_pair_records
        return read_pair_records(world, state, key)[1]
    return _read_record(world, state, key)


def blocks_opportunity_opening(world, state):
    """Share the existing intervention cap/cooldown; fail closed on bad records."""
    entries = definitions(world)
    if not entries:
        return False
    try:
        record = read_record(world, state, entries[0].ref.id)
        return record is not None and (
            record.applied_turn == state.turn_index or clock(state) - record.applied_minute < COOLDOWN_MINUTES)
    except (ValueError, TypeError, KeyError):
        return True


def _eligible(world, state, key, opportunity_id=None):
    entity, spec, player, package, attr, rule, digest = config_for(world, key, opportunity_id)
    if is_composable(spec) and opportunity_id is None:
        raise ValueError("selection required for composable grant")
    if (state.schema_version != CURRENT_WORLD_STATE_SCHEMA_VERSION or spec.mode != "optional"
            or state.turn_index < spec.not_before_turn or state.current_location_id != spec.location_id
            or len(state.events) >= 200 or len(state.entity_states) >= 2000
            or len(event_id(key, state.turn_index)) > 96
            or read_record(world, state, key) is not None):
        raise ValueError("grant unavailable")
    for item in opportunities(world):
        _, other, _ = opportunity_config(world, item.ref.id)
        record = opportunity_record(world, state, item.ref.id, other)
        if record is not None and (
            is_active(record, state) or clock(state) - record.opened_minute < COOLDOWN_MINUTES
            or state.turn_index in {declined_turn(record), player_declined_turn(record),
                                    npc_claimed_turn(record), expired_turn(record), record.claimed_turn}
        ):
            raise ValueError("existing opportunity occupies intervention capacity")
    actor = EntityRef(kind="character", id=player.id).storage_key
    values = state.entity_attributes[actor]
    # This path runs after F3 normalizes attributes. Never invent a missing
    # balance or overwrite an invalid saved value as part of a grant.
    if set(values) != set(package.attributes):
        raise ValueError("non-normalized resource owner")
    for name, value in values.items():
        package.attributes[name].check(value)
    before = values[spec.attribute_id]
    if isinstance(spec, ComposableResourceDebitConfig):
        program, = [p for p in spec.programs if p.opening_id == opportunity_id]
        if before < program.when.value:
            raise ValueError("reviewed resource guard not satisfied")
    after = checked_integer_add(attr, before, resource_delta(spec))
    if not crosses_consumer_threshold(spec, rule, before, after):
        raise ValueError("resource effect does not cross the actual consumer threshold")
    # Dry-run the actual existing DSL against a detached target-free player
    # projection. Neither the debit nor any success effects are applied here.
    mechanics = MechanicsState(entities={actor: MechanicsEntityState(
        location_id=spec.location_id, attributes=dict(values))})
    action = RuleActionRequest(rule_id=spec.consumer_rule_id, actor_id=actor)
    debit = isinstance(spec, ResourceDebitConfig)
    if execute_action(package, mechanics, action, seed=0).status != ("success" if debit else "blocked"):
        raise ValueError("invalid initial consumer eligibility")
    mechanics.entities[actor].attributes[spec.attribute_id] = after
    if execute_action(package, mechanics, action, seed=0).status != ("blocked" if debit else "success"):
        raise ValueError("resource effect does not change actual consumer eligibility")
    record = ResourceGrantRecord(applied_turn=state.turn_index, applied_minute=clock(state),
                                 world_time=state.world_time, before=before, after=after, config_digest=digest)
    return entity, spec, player, attr, rule, record


def grant_legal(world, state, key, opportunity_id=None):
    try:
        _eligible(world, state, key, opportunity_id)
        return True
    except (ValueError, TypeError, KeyError):
        return False


def grant_candidate(world, state, key, opportunity_id=None):
    entity, spec, player, _, _, record = _eligible(world, state, key, opportunity_id)
    candidate = state.model_copy(deep=True)
    candidate.entity_attributes[f"character:{player.id}"][spec.attribute_id] = record.after
    candidate.entity_states.append(EntityState(
        ref=entity.ref, location_ref=EntityRef(kind="location", id=spec.location_id),
        components={STATE: ComponentInstance(type_id=STATE, data=record.model_dump(mode="json"))},
    ))
    return candidate


def canonical_event(world, state, key, opportunity_id=None):
    return _event(*_eligible(world, state, key, opportunity_id))


def grant_proposals(world, state):
    entries = definitions(world)
    if (len(entries) != 1 or pair_only(world, entries[0].ref.id)
            or not grant_legal(world, state, entries[0].ref.id)):
        return ()
    entity, spec, player, _, _, _, digest = config_for(world, entries[0].ref.id)
    occurrence = event_id(entity.ref.id, state.turn_index)
    return (ActionProposal(
        action_id=occurrence, proposal_id=occurrence, action_kind="system.resource_grant",
        target_refs=[entity.ref, EntityRef(kind="character", id=player.id)],
        location_ref=EntityRef(kind="location", id=spec.location_id),
        payload=ResourceGrantPayload(grant_id=entity.ref.id, base_digest=snapshot_digest(state),
                                     config_digest=digest),
    ),)


def debit_definitions(world):
    return tuple(e for e in definitions(world) if e.components[CONFIG].schema_version in {4, 5})


def validate_debit_definitions(world):
    """Reuse the actual configured consumer and canonical scope checks."""
    for entity in debit_definitions(world):
        _, spec, *_ = config_for(world, entity.ref.id)
        for key in authorized_keys(spec):
            config_for(world, entity.ref.id, key)


def validate_debit_snapshot(world, state):
    """Do not let legacy normalization repair a missing/corrupt debit balance."""
    for entity in debit_definitions(world):
        try:
            _, spec, player, package, _, _, _ = config_for(world, entity.ref.id)
        except (ValueError, TypeError, KeyError):
            continue  # malformed/unsupported opt-in never becomes a proposal
        if spec.mode != "optional":
            continue
        values = state.entity_attributes.get(f"character:{player.id}", {})
        if spec.attribute_id not in values:
            raise ValueError("missing debit owner balance")
        package.attributes[spec.attribute_id].check(values[spec.attribute_id])
        rule = package.actions[spec.consumer_rule_id]
        for effect in rule.success_effects:
            if effect.attribute in values:
                package.attributes[effect.attribute].check(values[effect.attribute])


def grant_request(world, state, proposal):
    if grant_proposals(world, state) != (proposal,):
        raise ValueError("invalid grant proposal")
    _, spec, _, _, _, _, _ = config_for(world, proposal.payload.grant_id)
    return ActionRequest(
        action_id=proposal.action_id,
        intent=("apply configured external resource debit" if isinstance(spec, ResourceDebitConfig)
                else "apply configured external resource grant"),
        actor_ref=SYSTEM, requested_by="system", target_refs=proposal.target_refs,
        location_ref=proposal.location_ref, expected_turn_index=state.turn_index,
    )


def validate_binding(world, state, request, proposal):
    try:
        return request == grant_request(world, state, proposal)
    except (ValueError, TypeError, KeyError):
        return False


def verified_event_ids(world, state):
    entries = definitions(world)
    if len(entries) != 1:
        return frozenset()
    try:
        record = read_record(world, state, entries[0].ref.id)
        if record is not None:
            occurrence = event_id(entries[0].ref.id, record.applied_turn)
            if any(event.id == occurrence for event in state.events):
                return frozenset({occurrence})
    except (ValueError, TypeError, KeyError):
        pass
    return frozenset()


def event_allowed(world, event, verified):
    if reserved_event(world, event.id) or reserved_event(world, event.source_action_id):
        return event.id in verified and event.source_action_id == event.id
    return True
