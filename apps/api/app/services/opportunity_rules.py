"""One bounded, explicitly configured director opportunity primitive.

Use the already versioned extension-entity component store, not flags or a
second world-state ledger. No new schema shape, model output field or clock.
The first supported claim is one target-free, deterministic, zero-time player
rule; the slot and any small configured reward settle atomically.
"""
from __future__ import annotations

import re
from hashlib import sha256
from typing import Literal

from pydantic import Field, StrictInt, StrictStr
from app.domain.entities import ComponentInstance, DomainModel, EntityRef, EntityState
from app.schemas import WorldDefinition, WorldEventRecord, WorldState
from app.services.world_profile import resolve_world_profile
from app.services.rule_engine import resolve_allocation_gate, protected_layered_keys

CONFIG = "eden_director_opportunity"
STATE = "eden_director_opportunity_state"
MAX_DEFINITIONS = 8
COOLDOWN_MINUTES = 60
SYSTEM = EntityRef(kind="system", id="runtime")


class OpportunityConfig(DomainModel):
    mode: Literal["optional", "no_intervention"]
    location_id: StrictStr = Field(min_length=1, max_length=64)
    goal_character_id: StrictStr = Field(min_length=1, max_length=64)
    goal_id: StrictStr = Field(min_length=1, max_length=64)
    not_before_turn: StrictInt = Field(ge=1)
    duration_minutes: StrictInt = Field(ge=1, le=1440)


class CompetitiveOpportunityConfig(OpportunityConfig):
    capacity: StrictInt = Field(ge=1, le=1)
    npc_reward_attribute: StrictStr = Field(min_length=1, max_length=64)
    npc_reward_amount: StrictInt = Field(ge=1, le=20)


class PersonalRefusalOpportunityConfig(CompetitiveOpportunityConfig):
    """V4 explicitly opts in to a player-only irreversible waiver."""


class OpportunityRecord(DomainModel):
    opened_turn: StrictInt = Field(ge=1)
    opened_minute: StrictInt = Field(ge=0)
    deadline_minute: StrictInt = Field(ge=1)
    claimed_turn: StrictInt | None = Field(default=None, ge=1)


class DeclinedOpportunityRecord(OpportunityRecord):
    """V2 terminal record; V1 data and its claim representation are unchanged."""
    declined_turn: StrictInt = Field(ge=1)


class NPCClaimedOpportunityRecord(OpportunityRecord):
    npc_claimed_turn: StrictInt = Field(ge=1)
    npc_character_id: StrictStr = Field(min_length=1, max_length=64)


class PlayerWaivedOpportunityRecord(OpportunityRecord):
    player_declined_turn: StrictInt = Field(ge=1)
    npc_claimed_turn: StrictInt | None = Field(default=None, ge=1)
    npc_character_id: StrictStr | None = Field(default=None, min_length=1, max_length=64)


class ClosedOpportunityRecord(OpportunityRecord):
    """N04 issuer closure; not a player refusal or a fabricated expiry."""
    closed_turn: StrictInt = Field(ge=1)
    close_receipt_id: StrictStr = Field(min_length=1, max_length=96)


def closed_turn(record: OpportunityRecord) -> int | None:
    return record.closed_turn if isinstance(record, ClosedOpportunityRecord) else None


class ExpiredOpportunityRecord(OpportunityRecord):
    """V5 state only: an accepted shared-slot clock crossing, not backfill."""
    expired_turn: StrictInt = Field(ge=1)
    crossed_from_minute: StrictInt = Field(ge=0)
    crossed_to_minute: StrictInt = Field(ge=1)
    player_declined_turn: StrictInt | None = Field(default=None, ge=1)


def expired_turn(record: OpportunityRecord) -> int | None:
    return record.expired_turn if isinstance(record, ExpiredOpportunityRecord) else None


def expiry_event_id(key: str, turn: int) -> str:
    return f"turn-{turn}-expire-opportunity-{key}"


def expiry_summary(entity) -> str:
    return f"机会“{entity.name}”已到截止时间，名额未被领取。"[:500]


def player_declined_turn(record: OpportunityRecord) -> int | None:
    return record.player_declined_turn if isinstance(record, (PlayerWaivedOpportunityRecord, ExpiredOpportunityRecord)) else None


def npc_claimed_turn(record: OpportunityRecord) -> int | None:
    return record.npc_claimed_turn if isinstance(record, (NPCClaimedOpportunityRecord, PlayerWaivedOpportunityRecord)) else None


def npc_claim_event_id(key: str, turn: int) -> str:
    return f"turn-{turn}-npc-opportunity-{key}"


def reserved_competition_event(world, occurrence: str, turn: int) -> bool:
    # Opening IDs belong to the F3 system handler for every supported version.
    # Configured claim IDs also belong to their exact local rule settlement.
    # Refusal IDs belong to opted-in V2/V4 rules; unrelated ordinary rules remain unchanged.
    return any(
        (e.components[CONFIG].schema_version in {1, 2, 3, 4}
         and occurrence in {event_id(e.ref.id, turn), f"turn-{turn}-rule-{rule_id(e.ref.id)}"})
        or (e.components[CONFIG].schema_version in {3, 4} and occurrence in {
            npc_claim_event_id(e.ref.id, turn), expiry_event_id(e.ref.id, turn),
        }) or (e.components[CONFIG].schema_version in {2, 4}
               and occurrence == f"turn-{turn}-rule-{decline_rule_id(e.ref.id)}")
        for e in definitions(world)
    )


def opening_audience(world, spec):
    player = protagonist(world)
    if player is None:
        raise ValueError("missing protagonist")
    return ([player.id, spec.goal_character_id]
            if isinstance(spec, CompetitiveOpportunityConfig) else [player.id])


def declined_turn(record: OpportunityRecord) -> int | None:
    return record.declined_turn if isinstance(record, DeclinedOpportunityRecord) else None


def clock(state: WorldState) -> int:
    return (state.day_index - 1) * 1440 + state.minute_of_day


def snapshot_digest(state: WorldState) -> str:
    return sha256(state.model_dump_json().encode("utf-8")).hexdigest()


def definitions(world: WorldDefinition):
    return tuple(e for e in world.world_bible.entities
                 if e.ref.kind == "opportunity" and CONFIG in e.components)


def rule_id(opportunity_id: str) -> str:
    return "opportunity_" + opportunity_id


def is_claim_rule(world: WorldDefinition, key: str) -> bool:
    return any(rule_id(e.ref.id) == key for e in definitions(world))


def decline_rule_id(opportunity_id: str) -> str:
    return "decline_opportunity_" + opportunity_id


def is_decline_rule(world: WorldDefinition, key: str) -> bool:
    # Explicit V2/V4 (or an unsupported newer version, fail closed) reserves
    # this rule. V1/V3 worlds' similarly named ordinary rules are unchanged.
    return any(e.components[CONFIG].schema_version not in {1, 3} and decline_rule_id(e.ref.id) == key
               for e in definitions(world))


def is_opportunity_rule(world: WorldDefinition, key: str) -> bool:
    return is_claim_rule(world, key) or is_decline_rule(world, key)


def event_id(opportunity_id: str, turn_index: int) -> str:
    return f"turn-{turn_index}-opportunity-{opportunity_id}"


def protagonist(world: WorldDefinition):
    matches = [c for c in world.world_bible.characters if c.name == world.protagonist_name]
    if len(matches) != 1 or sum(c.id == matches[0].id for c in world.world_bible.characters) != 1:
        return None
    return matches[0]


def config_for(world: WorldDefinition, key: str):
    """A reserved component is opt-in; malformed definitions never authorize a claim."""
    matches = [e for e in definitions(world) if e.ref.id == key]
    if len(matches) != 1 or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,47}", key):
        raise ValueError("invalid opportunity identity")
    entity = matches[0]
    component = entity.components[CONFIG]
    if component.schema_version not in {1, 2, 3, 4} or entity.attribute_schema or set(entity.components) != {CONFIG}:
        raise ValueError("unsupported opportunity definition")
    model = {1: OpportunityConfig, 2: OpportunityConfig, 3: CompetitiveOpportunityConfig,
             4: PersonalRefusalOpportunityConfig}[component.schema_version]
    spec = model.model_validate(component.data)
    EntityRef(kind="location", id=spec.location_id)
    EntityRef(kind="character", id=spec.goal_character_id)
    if sum(l.id == spec.location_id for l in world.world_bible.locations) != 1:
        raise ValueError("invalid opportunity location")
    owners = [c for c in world.world_bible.characters if c.id == spec.goal_character_id]
    player = protagonist(world)
    if (player is None or len(owners) != 1 or owners[0].id == player.id
            or sum(g.id == spec.goal_id for g in owners[0].goals) != 1):
        raise ValueError("invalid opportunity goal")
    EntityRef(kind="character", id=player.id)
    package = resolve_world_profile(world.world_bible).rule_package
    rule = package.actions.get(rule_id(key)) if package is not None else None
    if (rule is None or rule.requires_target or rule.same_location or rule.minutes != 0
            or rule.success_percent != 100 or rule.objective_check is not None or rule.objective_work is not None or rule.objective_contest is not None
            or rule.costs or rule.conditions or rule.failure_effects
            or len(rule.success_effects) > 1
            or not rule.label.strip() or rule.label != rule.label.strip()
            or sum(r.label.strip().casefold() == rule.label.casefold()
                   for r in package.actions.values()) != 1):
        raise ValueError("unsupported opportunity claim rule")
    for effect in rule.success_effects:
        attribute = package.attributes.get(effect.attribute)
        if (effect.role != "actor" or effect.op != "add" or type(effect.value) is not int
                or not 1 <= effect.value <= 20 or attribute is None or attribute.kind != "integer"):
            raise ValueError("unsupported opportunity reward")
    if component.schema_version in {2, 4}:
        _decline_rule(package, key)
    if isinstance(spec, CompetitiveOpportunityConfig):
        if owners[0].simulation_tier != "supporting" or owners[0].psychology is None:
            raise ValueError("unsupported competitive NPC profile")
        if key != key.rstrip("-_"):
            raise ValueError("unsupported competitive opportunity identifier")
        attribute = package.attributes.get(spec.npc_reward_attribute)
        if (attribute is None or attribute.kind != "integer"
                or spec.npc_reward_attribute in protected_layered_keys(package)):
            raise ValueError("unsupported NPC opportunity reward")
    return entity, spec, rule


def _decline_rule(package, key):
    action_id = decline_rule_id(key)
    rule = package.actions.get(action_id) if package is not None else None
    if (len(action_id) > 64 or rule is None or rule.requires_target or rule.same_location
            or rule.minutes != 0 or rule.success_percent != 100 or rule.objective_check is not None or rule.objective_work is not None or rule.objective_contest is not None
            or rule.costs or rule.conditions
            or rule.success_effects or rule.failure_effects
            or not rule.label.strip() or rule.label != rule.label.strip()
            or sum(r.label.strip().casefold() == rule.label.casefold()
                   for r in package.actions.values()) != 1):
        raise ValueError("unsupported opportunity decline rule")
    return rule


def decline_rule_for(world: WorldDefinition, key: str):
    entity, _, _ = config_for(world, key)
    if entity.components[CONFIG].schema_version not in {2, 4}:
        raise ValueError("opportunity does not opt in to explicit decline")
    return _decline_rule(resolve_world_profile(world.world_bible).rule_package, key)


def _pruned_occurrence(state: WorldState, revision: int) -> bool:
    # The opening is appended last, after all other same-revision effects.
    # Only a full, strictly newer bounded ledger can establish retention loss.
    # A missing occurrence in a small/recent snapshot is inconsistent, not
    # evidence that a configured opportunity was legitimately opened.
    from app.services.state_transition import MAX_WORLD_EVENTS
    from app.services.npl_constraints_scheduling import retained_n10_fire_ids
    pins = retained_n10_fire_ids(state)
    ordinary = [event for event in state.events if event.id not in pins]
    # A pin consumes a bounded slot, but is not evidence of the age of
    # the ordinary rolling window. With no pins this is the original test.
    return (len(state.events) == MAX_WORLD_EVENTS
            and len(ordinary) == MAX_WORLD_EVENTS - len(pins)
            and all(revision < e.turn_index <= state.turn_index
                    and (e.day_index - 1) * 1440 + e.minute_of_day <= clock(state)
                    for e in ordinary)
            and len({e.id for e in state.events}) == MAX_WORLD_EVENTS)


def _read_record(world: WorldDefinition, state: WorldState, key: str, spec: OpportunityConfig, *,
                 paired_opening_pruned: bool = False):
    ref = EntityRef(kind="opportunity", id=key)
    records = [e for e in state.entity_states if e.ref == ref]
    if not records:
        if isinstance(spec, CompetitiveOpportunityConfig) and any(
                e.id in {event_id(key, e.turn_index), npc_claim_event_id(key, e.turn_index),
                         f"turn-{e.turn_index}-rule-{rule_id(key)}"}
                or re.fullmatch(r"turn-[0-9]+-expire-opportunity-" + re.escape(key), e.id)
                or (isinstance(spec, PersonalRefusalOpportunityConfig)
                    and e.id == f"turn-{e.turn_index}-rule-{decline_rule_id(key)}")
                for e in state.events):
            raise ValueError("missing competitive opportunity record")
        return None
    if len(records) != 1:
        raise ValueError("duplicate opportunity state")
    stored = records[0]
    if (stored.attributes or set(stored.components) != {STATE}
            or stored.location_ref != EntityRef(kind="location", id=spec.location_id)):
        raise ValueError("invalid opportunity state")
    component = stored.components[STATE]
    if component.schema_version == 1:
        record = OpportunityRecord.model_validate(component.data)
    elif component.schema_version == 2:
        if isinstance(spec, CompetitiveOpportunityConfig):
            raise ValueError("global decline requires non-shared config")
        decline_rule_for(world, key)
        record = DeclinedOpportunityRecord.model_validate(component.data)
        if (record.claimed_turn is not None
                or not record.opened_turn < record.declined_turn <= state.turn_index):
            raise ValueError("invalid decline chronology")
    elif component.schema_version == 3:
        if not isinstance(spec, CompetitiveOpportunityConfig):
            raise ValueError("NPC claim requires competitive config")
        record = NPCClaimedOpportunityRecord.model_validate(component.data)
        if (record.claimed_turn is not None or record.npc_character_id != spec.goal_character_id
                or not record.opened_turn < record.npc_claimed_turn <= state.turn_index):
            raise ValueError("invalid NPC claim chronology")
    elif component.schema_version == 4:
        if not isinstance(spec, PersonalRefusalOpportunityConfig):
            raise ValueError("personal waiver requires V4 config")
        record = PlayerWaivedOpportunityRecord.model_validate(component.data)
        if (record.claimed_turn is not None
                or not record.opened_turn < record.player_declined_turn <= state.turn_index
                or ((record.npc_claimed_turn is None) != (record.npc_character_id is None))
                or (record.npc_claimed_turn is not None and (
                    record.npc_character_id != spec.goal_character_id
                    or not record.player_declined_turn < record.npc_claimed_turn <= state.turn_index))):
            raise ValueError("invalid personal waiver chronology")
    elif component.schema_version == 6:
        if isinstance(spec, CompetitiveOpportunityConfig) or spec.mode != "optional":
            raise ValueError("N04 closure requires ordinary optional opportunity")
        record = ClosedOpportunityRecord.model_validate(component.data)
        from app.services.npl_environment_task import closed_receipt_valid
        if (record.claimed_turn is not None
                or not record.opened_turn < record.closed_turn <= state.turn_index
                or not closed_receipt_valid(world, state, key, record.closed_turn,
                                            record.close_receipt_id,
                                            record.opened_minute, record.deadline_minute)):
            raise ValueError("invalid reviewed N04 closure")
    elif component.schema_version == 5:
        if not isinstance(spec, CompetitiveOpportunityConfig) or spec.mode != "optional":
            raise ValueError("expiry requires optional shared config")
        record = ExpiredOpportunityRecord.model_validate(component.data)
        if (record.claimed_turn is not None
                or not record.opened_turn < record.expired_turn <= state.turn_index
                or not record.opened_minute <= record.crossed_from_minute < record.deadline_minute
                <= record.crossed_to_minute <= clock(state)
                or record.crossed_to_minute - record.crossed_from_minute > 720
                or (record.expired_turn == state.turn_index and record.crossed_to_minute != clock(state))
                or (record.player_declined_turn is not None and (
                    not isinstance(spec, PersonalRefusalOpportunityConfig)
                    or not record.opened_turn < record.player_declined_turn < record.expired_turn))):
            raise ValueError("invalid shared expiry chronology")
    else:
        raise ValueError("unsupported opportunity state")
    if (record.opened_turn > state.turn_index or record.opened_turn < spec.not_before_turn
            or record.opened_minute > clock(state)
            or record.deadline_minute != record.opened_minute + spec.duration_minutes
            or (record.claimed_turn is not None
                and not record.opened_turn < record.claimed_turn <= state.turn_index)):
        raise ValueError("invalid opportunity chronology")
    # The component is authoritative after retention. If the original occurrence
    # still exists, do not accept a contradictory source identity or time.
    opens = [e for e in state.events if e.id == event_id(key, record.opened_turn)]
    if not opens and not paired_opening_pruned and not _pruned_occurrence(state, record.opened_turn):
        raise ValueError("missing opening occurrence")
    player = protagonist(world)
    if opens and (len(opens) != 1 or player is None or opens[0].actor_ref != SYSTEM
                  or opens[0].event_type != "story_event"
                  or opens[0].known_by_character_ids != opening_audience(world, spec)
                  or opens[0].participant_character_ids or opens[0].caused_by_event_ids
                  or opens[0].source_action_id != opens[0].id
                  or opens[0].target_refs != [ref] or opens[0].location_id != spec.location_id
                  or opens[0].turn_index != record.opened_turn
                  or (opens[0].day_index - 1) * 1440 + opens[0].minute_of_day != record.opened_minute):
        raise ValueError("contradictory opening occurrence")
    if record.claimed_turn is not None:
        claims = [e for e in state.events
                  if e.id == f"turn-{record.claimed_turn}-rule-{rule_id(key)}"]
        if not claims and not _pruned_occurrence(state, record.claimed_turn):
            raise ValueError("missing claim occurrence")
        player = protagonist(world)
        if claims and (len(claims) != 1 or player is None
                       or claims[0].actor_ref != EntityRef(kind="character", id=player.id)
                       or claims[0].source_action_id != claims[0].id
                       or claims[0].event_type != "rule_action"
                       or claims[0].turn_index != record.claimed_turn
                       or claims[0].location_id != spec.location_id
                       or not record.opened_minute <= ((claims[0].day_index - 1) * 1440
                                                        + claims[0].minute_of_day) < record.deadline_minute):
            raise ValueError("contradictory claim occurrence")
    refusal = declined_turn(record) or player_declined_turn(record)
    refusal_occurrence = None
    if refusal is not None:
        player = protagonist(world)
        decline_id = f"turn-{refusal}-rule-{decline_rule_id(key)}"
        occurrences = [e for e in state.events if e.id == decline_id]
        if not occurrences and not _pruned_occurrence(state, refusal):
            raise ValueError("missing decline occurrence")
        if occurrences and (len(occurrences) != 1 or player is None
                            or occurrences[0].actor_ref != EntityRef(kind="character", id=player.id)
                            or occurrences[0].source_action_id != decline_id
                            or occurrences[0].event_type != "rule_action"
                            or occurrences[0].turn_index != refusal
                            or occurrences[0].location_id != spec.location_id
                            or occurrences[0].known_by_character_ids != [player.id]
                            or occurrences[0].participant_character_ids != [player.id]
                            or occurrences[0].target_refs or occurrences[0].caused_by_event_ids
                            or not record.opened_minute <= ((occurrences[0].day_index - 1) * 1440
                                                            + occurrences[0].minute_of_day) < record.deadline_minute
                            or (occurrences[0].day_index - 1) * 1440 + occurrences[0].minute_of_day > clock(state)):
            raise ValueError("contradictory decline occurrence")
        if occurrences:
            refusal_occurrence = occurrences[0]
    # A retained authoritative terminal occurrence cannot coexist with a
    # different terminal record or an allegedly active V2-configured slot.
    entity, _, _ = config_for(world, key)
    if entity.components[CONFIG].schema_version in {2, 4}:
        player = protagonist(world)
        for e in state.events:
            if (e.event_type != "rule_action" or player is None
                    or e.actor_ref != EntityRef(kind="character", id=player.id)
                    or e.source_action_id != e.id):
                continue
            if (e.id == f"turn-{e.turn_index}-rule-{decline_rule_id(key)}"
                    and e.turn_index != refusal):
                raise ValueError("unbound decline occurrence")
            if (e.id == f"turn-{e.turn_index}-rule-{rule_id(key)}"
                    and e.turn_index != record.claimed_turn):
                raise ValueError("unbound claim occurrence")
    if isinstance(spec, PersonalRefusalOpportunityConfig):
        # A private waiver cannot be synthesized from a generic story event,
        # a claimed slot, or another actor's receipt.
        expected = f"turn-{refusal}-rule-{decline_rule_id(key)}" if refusal is not None else None
        pattern = r"turn-[0-9]+-rule-" + re.escape(decline_rule_id(key))
        rows = [e for e in state.events if re.fullmatch(pattern, e.id)]
        if any(e.id != expected or e.turn_index != refusal for e in rows):
            raise ValueError("unbound personal waiver occurrence")
        if rows:
            rule = decline_rule_for(world, key)
            if player is None or rows[0].summary != f"{player.name}尝试{rule.label[:240]}，行动成功。"[:500]:
                raise ValueError("contradictory personal waiver summary")
    if isinstance(spec, CompetitiveOpportunityConfig):
        if any(e.id == event_id(key, e.turn_index) and e.turn_index != record.opened_turn
               for e in state.events):
            raise ValueError("unbound competitive opening")
        if record.claimed_turn is not None and claims and (
                claims[0].target_refs or claims[0].participant_character_ids != [player.id]
                or player.id not in claims[0].known_by_character_ids
                or (claims[0].day_index - 1) * 1440 + claims[0].minute_of_day > clock(state)):
            raise ValueError("contradictory competitive player claim")
        revision = npc_claimed_turn(record)
        npc_events = [e for e in state.events if e.id == npc_claim_event_id(key, e.turn_index)]
        if revision is not None:
            if not npc_events and not _pruned_occurrence(state, revision):
                raise ValueError("missing NPC claim occurrence")
            if npc_events:
                event = npc_events[0]
                source = event_id(key, record.opened_turn)
                stamp = (event.day_index - 1) * 1440 + event.minute_of_day
                if (len(npc_events) != 1 or event.turn_index != revision
                        or event.event_type != "npc_action" or event.source_action_id != event.id
                        or event.actor_ref != EntityRef(kind="character", id=spec.goal_character_id)
                        or event.target_refs != [ref] or event.location_id != spec.location_id
                        or event.participant_character_ids != [spec.goal_character_id]
                        or event.known_by_character_ids != opening_audience(world, spec)
                        or event.caused_by_event_ids != ([source] if opens else [])
                        or not record.opened_minute <= stamp < record.deadline_minute or stamp > clock(state)
                        or (refusal_occurrence is not None and
                            (event.day_index, event.minute_of_day) <
                            (refusal_occurrence.day_index, refusal_occurrence.minute_of_day))):
                    raise ValueError("contradictory NPC claim occurrence")
        elif npc_events:
            raise ValueError("unbound NPC claim occurrence")
        if any(e.id == f"turn-{e.turn_index}-rule-{rule_id(key)}"
               and e.turn_index != record.claimed_turn for e in state.events):
            raise ValueError("unbound player claim occurrence")
    if isinstance(spec, CompetitiveOpportunityConfig):
        from app.services.state_transition import _format_world_time
        expiry_revision = expired_turn(record)
        expiry_rows = [e for e in state.events if re.fullmatch(
            r"turn-[0-9]+-expire-opportunity-" + re.escape(key), e.id)]
        if expiry_revision is None:
            if expiry_rows:
                raise ValueError("unbound shared expiry occurrence")
        else:
            # No retained claim may contradict an unclaimed expiry, even if
            # its canonical ID and declared revision have been made inconsistent.
            if any(re.fullmatch(r"turn-[0-9]+-(?:npc-opportunity-|rule-opportunity_)"
                                + re.escape(key), e.id) for e in state.events):
                raise ValueError("claim contradicts shared expiry")
            if not expiry_rows and not _pruned_occurrence(state, expiry_revision):
                raise ValueError("missing shared expiry occurrence")
            if expiry_rows:
                expiry = expiry_rows[0]
                day, minute = divmod(record.deadline_minute, 1440)
                if (len(expiry_rows) != 1 or expiry.id != expiry_event_id(key, expiry_revision)
                        or expiry.turn_index != expiry_revision or expiry.event_type != "story_event"
                        or expiry.actor_ref != SYSTEM or expiry.source_action_id != expiry.id
                        or expiry.target_refs != [ref] or expiry.location_id != spec.location_id
                        or expiry.participant_character_ids or expiry.participant_refs
                        or expiry.known_by_character_ids != opening_audience(world, spec)
                        or expiry.known_by_refs != [EntityRef(kind="character", id=x) for x in opening_audience(world, spec)]
                        or expiry.location_ref != EntityRef(kind="location", id=spec.location_id)
                        or expiry.caused_by_event_ids != ([event_id(key, record.opened_turn)] if opens else [])
                        or expiry.day_index != day + 1 or expiry.minute_of_day != minute
                        or expiry.world_time != _format_world_time(day + 1, minute)
                        or expiry.summary != expiry_summary(entity) or expiry.importance != 2
                        or expiry.inventory_effects or expiry.flag_effects
                        or (refusal_occurrence is not None and
                            (refusal_occurrence.day_index - 1) * 1440 + refusal_occurrence.minute_of_day
                            > record.crossed_from_minute)):
                    raise ValueError("contradictory shared expiry occurrence")
    return record


def read_record(world: WorldDefinition, state: WorldState, key: str, spec: OpportunityConfig):
    from app.services.external_resource_grant import paired_keys, definitions as grants
    if key in paired_keys(world):
        from app.services.external_pair import read_pair_records
        entries = grants(world)
        if len(entries) != 1:
            raise ValueError("ambiguous paired opportunity")
        return read_pair_records(world, state, entries[0].ref.id, key)[0]
    return _read_record(world, state, key, spec)


def is_active(record: OpportunityRecord, state: WorldState) -> bool:
    return (record.claimed_turn is None and declined_turn(record) is None and npc_claimed_turn(record) is None
            and expired_turn(record) is None and closed_turn(record) is None
            and record.opened_minute <= clock(state) < record.deadline_minute)


def reward_possible(world: WorldDefinition, state: WorldState, rule) -> bool:
    player = protagonist(world)
    package = resolve_world_profile(world.world_bible).rule_package
    if player is None or package is None:
        return False
    try:
        # Gated rules are admitted only as real configured claims. Check the
        # player snapshot both at opening and again at claim; NPC autonomy
        # and all retained historical records remain independent.
        gate = rule.objective_allocation_gate
        if gate is not None:
            keys = [key for key, candidate in package.actions.items() if candidate == rule]
            if len(keys) != 1 or not is_claim_rule(world, keys[0]):
                return False
            report = resolve_allocation_gate(package, keys[0], rule,
                state.entity_attributes.get(f"character:{player.id}", {}))
            if report is None or not report.success:
                return False
        for effect in rule.success_effects:
            attribute = package.attributes[effect.attribute]
            old = state.entity_attributes.get(f"character:{player.id}", {}).get(effect.attribute, attribute.default)
            attribute.check(old)
            attribute.check(old + effect.value)
        return True
    except (ValueError, TypeError, KeyError):
        return False


def _mechanism_key(entity, spec: OpportunityConfig, rule) -> tuple:
    """Exact supported mechanism, not a textual or general story fingerprint.

    Call only with config_for's validated, target-free deterministic rules.
    The configuration version distinguishes refusal and NPC allocation policy.
    Names, labels, opportunity IDs and not-before admission dates do not
    distinguish otherwise identical mechanics. No persistent novelty ledger.
    """
    player_reward = tuple((effect.attribute, effect.value) for effect in rule.success_effects)
    npc_allocation = ((spec.capacity, spec.npc_reward_attribute, spec.npc_reward_amount)
                      if isinstance(spec, CompetitiveOpportunityConfig) else ())
    return (entity.components[CONFIG].schema_version, spec.mode, spec.location_id,
            spec.goal_character_id, spec.goal_id, spec.duration_minutes,
            player_reward, npc_allocation)


def open_legal(world: WorldDefinition, state: WorldState, key: str) -> bool:
    """Hard legality independent of the existence/absence of a story pattern."""
    try:
        from app.services.external_resource_grant import blocks_opportunity_opening
        if blocks_opportunity_opening(world, state):
            return False
        entities = definitions(world)
        if not 1 <= len(entities) <= MAX_DEFINITIONS or len(state.events) >= 200 or len(state.entity_states) >= 2000:
            return False
        definition, spec, rule = config_for(world, key)
        from app.services.npl_environment_task import task_offer_available
        if not task_offer_available(world, state, key):
            return False
        mechanism = _mechanism_key(definition, spec, rule)
        if (spec.mode != "optional" or state.turn_index < spec.not_before_turn
                or state.current_location_id != spec.location_id or not reward_possible(world, state, rule)
                or len(event_id(key, state.turn_index)) > 96
                or any(e.id == event_id(key, state.turn_index) for e in state.events)):
            return False
        if isinstance(spec, CompetitiveOpportunityConfig):
            from app.services.state_engine import resolve_npc_presence
            if not any(p.character_id == spec.goal_character_id and p.location_id == spec.location_id
                       for p in resolve_npc_presence(world, state.day_index, state.minute_of_day, state.npc_travel)):
                return False
        goals = [g for g in state.npc_goals
                 if (g.character_id, g.goal_id) == (spec.goal_character_id, spec.goal_id)]
        if len(goals) != 1 or goals[0].status != "active" or goals[0].last_updated_turn > state.turn_index:
            return False
        for entity in entities:
            other_definition, other_spec, other_rule = config_for(world, entity.ref.id)
            rec = read_record(world, state, entity.ref.id, other_spec)
            # Only an actual validated opening consumes its mechanism. An
            # unopened, not-due or opted-out definition cannot reserve it.
            # Reuse this hard gate in local selection and F2/F3 revalidation;
            # existing claims/refusals and old terminal records stay readable.
            if rec is not None and (entity.ref.id == key
                                    or mechanism == _mechanism_key(other_definition, other_spec, other_rule)
                                    or is_active(rec, state)
                                    or declined_turn(rec) == state.turn_index
                                    or player_declined_turn(rec) == state.turn_index
                                    or npc_claimed_turn(rec) == state.turn_index
                                    or expired_turn(rec) == state.turn_index
                                    or closed_turn(rec) == state.turn_index
                                    or clock(state) - rec.opened_minute < COOLDOWN_MINUTES):
                return False
        return True
    except (ValueError, TypeError, KeyError):
        return False


def open_candidate(world: WorldDefinition, state: WorldState, key: str) -> WorldState:
    if not open_legal(world, state, key):
        raise ValueError("opportunity not eligible")
    _, spec, _ = config_for(world, key)
    record = OpportunityRecord(opened_turn=state.turn_index, opened_minute=clock(state),
                               deadline_minute=clock(state) + spec.duration_minutes)
    candidate = state.model_copy(deep=True)
    candidate.entity_states.append(EntityState(
        ref=EntityRef(kind="opportunity", id=key),
        location_ref=EntityRef(kind="location", id=spec.location_id),
        components={STATE: ComponentInstance(type_id=STATE, data=record.model_dump(mode="json"))},
    ))
    return candidate


def canonical_opening_event(world: WorldDefinition, state: WorldState, key: str) -> WorldEventRecord:
    """Pure occurrence shape; only F3 may accept and append it."""
    entity, spec, rule = config_for(world, key)
    occurrence = event_id(key, state.turn_index)
    return WorldEventRecord(
        id=occurrence, turn_index=state.turn_index, event_type="story_event",
        summary=f"现在可以选择：{rule.label}。", location_id=spec.location_id,
        known_by_character_ids=opening_audience(world, spec),
        participant_character_ids=[], importance=2,
        world_time=state.world_time, day_index=state.day_index,
        minute_of_day=state.minute_of_day, actor_ref=SYSTEM,
        target_refs=[entity.ref], source_action_id=occurrence,
    )


def claim_available(world: WorldDefinition, state: WorldState, key: str) -> bool:
    try:
        if not 1 <= len(definitions(world)) <= MAX_DEFINITIONS:
            return False
        _, spec, rule = config_for(world, key)
        from app.services.npl_environment_task import task_offer_available
        if not task_offer_available(world, state, key):
            return False
        rec = read_record(world, state, key, spec)
        if (rec is None or not is_active(rec, state) or player_declined_turn(rec) is not None
                or state.current_location_id != spec.location_id
                or (isinstance(spec, CompetitiveOpportunityConfig) and spec.mode != "optional")
                or not reward_possible(world, state, rule)):
            return False
        # A malformed multi-active snapshot must not grant a second legal slot.
        active = []
        for entity in definitions(world):
            _, other_spec, _ = config_for(world, entity.ref.id)
            other = read_record(world, state, entity.ref.id, other_spec)
            if other is not None and is_active(other, state):
                active.append(entity.ref.id)
        return active == [key]
    except (ValueError, TypeError, KeyError):
        return False


def decline_available(world: WorldDefinition, state: WorldState, key: str) -> bool:
    """Refusal need not have room for the claim reward."""
    try:
        if not 1 <= len(definitions(world)) <= MAX_DEFINITIONS:
            return False
        _, spec, _ = config_for(world, key)
        decline_rule_for(world, key)
        rec = read_record(world, state, key, spec)
        if (spec.mode != "optional" or rec is None or not is_active(rec, state)
                or player_declined_turn(rec) is not None or state.current_location_id != spec.location_id):
            return False
        active = []
        for entity in definitions(world):
            _, other_spec, _ = config_for(world, entity.ref.id)
            other = read_record(world, state, entity.ref.id, other_spec)
            if other is not None and is_active(other, state):
                active.append(entity.ref.id)
        return active == [key]
    except (ValueError, TypeError, KeyError):
        return False


def opportunity_rule_available(world: WorldDefinition, state: WorldState, action_id: str) -> bool:
    if is_decline_rule(world, action_id):
        keys = [e.ref.id for e in definitions(world)
                if e.components[CONFIG].schema_version not in {1, 3} and decline_rule_id(e.ref.id) == action_id]
        return len(keys) == 1 and decline_available(world, state, keys[0])
    return claim_rule_available(world, state, action_id)


def claim_rule_available(world: WorldDefinition, state: WorldState, action_id: str) -> bool:
    keys = [e.ref.id for e in definitions(world) if rule_id(e.ref.id) == action_id]
    return not keys or (len(keys) == 1 and claim_available(world, state, keys[0]))


def match_opportunity_rule(world: WorldDefinition, player_action: str):
    """Only an explicit entire label, never a model-authored lifecycle decision."""
    if not definitions(world):
        return None
    package = resolve_world_profile(world.world_bible).rule_package
    if package is None:
        return None
    matches = [(key, rule) for key, rule in package.actions.items()
               if rule.label.strip().casefold() == player_action.strip().casefold()]
    if len(matches) == 1 and is_opportunity_rule(world, matches[0][0]):
        return matches[0]
    return None


def match_claim_rule(world: WorldDefinition, player_action: str):
    match = match_opportunity_rule(world, player_action)
    return match if match is not None and is_claim_rule(world, match[0]) else None


def claim_candidate(world: WorldDefinition, state: WorldState, action_id: str,
                    application_turn: int) -> WorldState:
    keys = [e.ref.id for e in definitions(world) if rule_id(e.ref.id) == action_id]
    if len(keys) != 1 or application_turn != state.turn_index + 1 or not claim_available(world, state, keys[0]):
        raise ValueError("opportunity claim not eligible")
    key = keys[0]
    _, spec, _ = config_for(world, key)
    record = read_record(world, state, key, spec)
    candidate = state.model_copy(deep=True)
    stored = next(e for e in candidate.entity_states if e.ref == EntityRef(kind="opportunity", id=key))
    record.claimed_turn = application_turn
    stored.components[STATE] = ComponentInstance(type_id=STATE, data=record.model_dump(mode="json"))
    return candidate


def opportunity_rule_candidate(world: WorldDefinition, state: WorldState, action_id: str,
                               application_turn: int) -> WorldState:
    if not is_decline_rule(world, action_id):
        return claim_candidate(world, state, action_id, application_turn)
    keys = [e.ref.id for e in definitions(world)
            if e.components[CONFIG].schema_version not in {1, 3} and decline_rule_id(e.ref.id) == action_id]
    if (len(keys) != 1 or application_turn != state.turn_index + 1
            or not decline_available(world, state, keys[0])):
        raise ValueError("opportunity decline not eligible")
    key = keys[0]
    _, spec, _ = config_for(world, key)
    record = read_record(world, state, key, spec)
    if isinstance(spec, PersonalRefusalOpportunityConfig):
        terminal = PlayerWaivedOpportunityRecord(**record.model_dump(), player_declined_turn=application_turn)
        version = 4
    else:
        terminal = DeclinedOpportunityRecord(**record.model_dump(), declined_turn=application_turn)
        version = 2
    candidate = state.model_copy(deep=True)
    stored = next(e for e in candidate.entity_states if e.ref == EntityRef(kind="opportunity", id=key))
    stored.components[STATE] = ComponentInstance(type_id=STATE, schema_version=version,
                                                  data=terminal.model_dump(mode="json"))
    return candidate


def validate_open_binding(world: WorldDefinition, state: WorldState, request, proposal) -> bool:
    """Recheck the exact typed source, target, location, identity and snapshot."""
    from app.domain.actions import OpportunityOpenPayload
    if not isinstance(proposal.payload, OpportunityOpenPayload):
        return False
    key = proposal.payload.opportunity_id
    from app.services.external_resource_grant import paired_keys
    if key in paired_keys(world):
        return False
    try:
        entity, spec, _ = config_for(world, key)
        occurrence = event_id(key, state.turn_index)
        location = EntityRef(kind="location", id=spec.location_id)
        return (
            request.requested_by == "system" and request.actor_ref == SYSTEM
            and request.expected_turn_index == state.turn_index
            and request.action_id == proposal.action_id == proposal.proposal_id == occurrence
            and proposal.action_kind == "system.opportunity_open"
            and request.target_refs == proposal.target_refs == [entity.ref]
            and request.location_ref == proposal.location_ref == location
            and not request.participant_refs and not proposal.participant_refs
            and not request.evidence_event_ids and request.rule_version is None
            and proposal.payload.base_digest == snapshot_digest(state)
            and open_legal(world, state, key)
        )
    except (ValueError, TypeError, KeyError):
        return False
