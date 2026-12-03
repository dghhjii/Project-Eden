"""U03 actual reviewed cohort initialization and bounded lazy promotion.

WorldBible stores one immutable approved distribution; WorldState.entity_states
stores its only allocation ledger. No full cohort materialization, new DB table,
or independent clock. A reviewed exact checked action allocates the next
ordinal. F2 proposes; F3 independently accepts; F8 only probes. Generic
individuals are read-side projections of accepted immutable initial facts.
"""
from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
import json
import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, StrictInt, StrictStr, model_validator

from app.domain.entities import AttributeDefinition, ComponentInstance, EntityDefinition, EntityRef, EntityState
from app.domain.world_review import WorldReviewReceipt
from app.services.ure_initialization import InitializationReviewRequired
from app.services.ure_calibration import (
    CalibrationSpace, CohortBand, CohortDistribution, cohort_distribution_digest, cohort_member_candidate,
    space_from_reviewed_attribute,
)
from app.services.objective_resolution import ObjectiveCheckV2Spec, ObjectiveCheckV2Result
from app.services.rule_engine import resolve_attribute_space, resolve_objective_check, GradedActionRule
from app.services.world_profile import resolve_world_profile

DEFINITION = "eden_ure_cohort_definition"
LEDGER = "eden_ure_cohort_ledger"
FACT = "ure_cohort_member_fact"
REF = EntityRef(kind="system", id="ure-cohort-initialization")
MAX_PROMOTIONS = 64


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)

    @model_validator(mode="before")
    @classmethod
    def explicit_version(cls, value):
        if "version" in cls.model_fields and isinstance(value, dict) and type(value.get("version")) is not int:
            raise ValueError("explicit integer cohort version required")
        return value


class BandInput(_Strict):
    tick: StrictInt = Field(ge=0, le=10**9)
    count: StrictInt = Field(ge=1, le=10000)


class CohortReviewPlan(_Strict):
    version: Literal[1]
    cohort_id: StrictStr = Field(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")
    attribute_id: StrictStr = Field(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")
    template_ref: StrictStr = Field(min_length=1, max_length=160)
    promotion_rule_id: StrictStr = Field(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")
    location_id: StrictStr = Field(min_length=1, max_length=64)
    promotion_limit: StrictInt = Field(ge=1, le=MAX_PROMOTIONS)
    bands: list[BandInput] = Field(min_length=1, max_length=64)


class CohortRecord(_Strict):
    version: Literal[1]
    plan: CohortReviewPlan
    source_revision: StrictStr = Field(pattern=r"^[0-9a-f]{64}$")
    initialization_seed: StrictStr = Field(pattern=r"^[0-9a-f]{64}$")
    distribution_digest: StrictStr = Field(pattern=r"^[0-9a-f]{64}$")
    rule_digest: StrictStr = Field(pattern=r"^[0-9a-f]{64}$")


class MemberFact(_Strict):
    ordinal: StrictInt = Field(ge=0, le=9999)
    member_key: StrictStr = Field(pattern=r"^character:ure-cohort-[0-9a-f]{36}$")
    tick: StrictInt = Field(ge=0, le=10**9)
    promoted_turn: StrictInt = Field(ge=1)


class CohortLedger(_Strict):
    version: Literal[1]
    distribution_digest: StrictStr = Field(pattern=r"^[0-9a-f]{64}$")
    members: list[MemberFact] = Field(default_factory=list, max_length=MAX_PROMOTIONS)


def _reserved(entity):
    # Do not retroactively reserve a generic entity kind in old worlds.
    return (entity.ref == REF or DEFINITION in entity.components
            or LEDGER in entity.components or FACT in entity.components)


def has_cohort_record(world):
    return any(_reserved(item) for item in world.world_bible.entities)


def read_cohort_record(world):
    records = [item for item in world.world_bible.entities if _reserved(item)]
    if not records:
        return None
    if (len(records) != 1 or records[0].ref != REF
            or set(records[0].components) != {DEFINITION} or records[0].attribute_schema):
        raise ValueError("invalid reserved cohort configuration")
    component = records[0].components[DEFINITION]
    if component.schema_version != 1:
        raise ValueError("unknown cohort definition version")
    return CohortRecord.model_validate(component.data)


def remove_cohort_record(world):
    world.world_bible.entities = [item for item in world.world_bible.entities if not _reserved(item)]


def install_cohort_record(world, record):
    if has_cohort_record(world):
        raise ValueError("duplicate cohort definition")
    if any(item.ref.kind == "cohort_member" and item.ref.id.startswith("ure-cohort-")
           for item in world.world_bible.entities):
        raise ValueError("authored entity overlaps lazy cohort identity namespace")
    world.world_bible.entities.append(EntityDefinition(ref=REF, name="URE 审核群体分布",
        components={DEFINITION: ComponentInstance(type_id=DEFINITION, schema_version=1,
                                                   data=record.model_dump(mode="json"))}))


def _distribution(world, plan, revision):
    package = resolve_world_profile(world.world_bible).rule_package
    if package is None:
        raise ValueError("invalid cohort rule package")
    bridge = resolve_attribute_space(package, plan.attribute_id, world.id)
    space = space_from_reviewed_attribute(world, plan.attribute_id)
    if bridge.quantum != space.quantum:
        raise ValueError("cohort scale mismatch")
    seed = sha256((world.id + ":" + revision + ":" + plan.cohort_id).encode("utf-8")).hexdigest()
    distribution = CohortDistribution(space, plan.attribute_id, plan.cohort_id, plan.template_ref,
        revision, seed, tuple(CohortBand(b.tick, b.count) for b in plan.bands))
    if plan.promotion_limit > distribution.size:
        raise ValueError("promotion cap exceeds cohort size")
    if any(item.ref.kind == "cohort_member" and item.ref.id.startswith("ure-cohort-")
           for item in world.world_bible.entities):
        raise ValueError("authored entity overlaps lazy cohort identity namespace")
    # Ensure the generic F2 read model fits the existing entity catalog cap
    # even at the approved promotion limit, not just at initialization.
    if (len(world.world_bible.characters) + len(world.world_bible.factions)
            + len(world.world_bible.locations) + len(world.world_bible.entities)
            + (0 if has_cohort_record(world) else 1) + plan.promotion_limit > 2000):
        raise ValueError("cohort generic entity catalog capacity exceeded")
    rule = package.actions.get(plan.promotion_rule_id)
    from app.services.opportunity_rules import is_opportunity_rule
    check = rule.objective_check if rule else None
    # One exact actor-only certain-success check; no independent RNG or
    # overlapping F7/F6/other URE action authority. Conditions/costs remain
    # existing authored and F2/F3-validated. No hidden member number input.
    if (rule is None or isinstance(rule, GradedActionRule) or type(check) is not ObjectiveCheckV2Spec or check.difficulty != 0
            or check.efficiency_bp == 0 or check.compatibility_bp == 0
            or rule.requires_target or rule.same_location or rule.success_percent != 100
            or not 1 <= rule.minutes <= 60 or rule.failure_effects
            or any((rule.objective_work, rule.objective_work_gate, rule.objective_contest,
                    rule.objective_allocation_gate))
            or is_opportunity_rule(world, plan.promotion_rule_id)
            or rule.label != rule.label.strip()
            or sum(other.label.strip().casefold() == rule.label.casefold()
                   for other in package.actions.values()) != 1
            or sum(loc.id == plan.location_id for loc in world.world_bible.locations) != 1):
        raise ValueError("invalid reviewed cohort promotion action")
    rule_digest = sha256(json.dumps(rule.model_dump(mode="json"), sort_keys=True,
                                   ensure_ascii=False, separators=(",", ":")).encode("utf-8")).hexdigest()
    digest = cohort_distribution_digest(world, space, distribution)
    # Cross-check all band ticks through actual U02 physical scale.
    for band in distribution.bands:
        if bridge.ticks_from_quantity(space.quantity(band.tick)) != band.tick:
            raise ValueError("cohort inverse quantization mismatch")
    return package, distribution, digest, rule_digest


def prepare_cohort_record(world, plan, source_text):
    revision = sha256(source_text.encode("utf-8")).hexdigest()
    _, distribution, digest, rule_digest = _distribution(world, plan, revision)
    return CohortRecord(version=1, plan=plan, source_revision=revision,
        initialization_seed=distribution.initialization_seed, distribution_digest=digest,
        rule_digest=rule_digest)


def _bound(world, record):
    package, distribution, digest, rule_digest = _distribution(world, record.plan, record.source_revision)
    if (distribution.initialization_seed != record.initialization_seed
            or digest != record.distribution_digest or rule_digest != record.rule_digest):
        raise ValueError("stale cohort definition")
    return package, distribution


def _ledger_state(ledger):
    return EntityState(ref=REF, components={LEDGER: ComponentInstance(
        type_id=LEDGER, schema_version=1, data=ledger.model_dump(mode="json"))})


def validate_cohort_review_binding(world, receipt):
    record = read_cohort_record(world)
    if record is not None and (not isinstance(receipt, WorldReviewReceipt)
            or receipt.history[-1].origin != "manual_edit"
            or receipt.history[-1].source_sha256 != record.source_revision):
        raise InitializationReviewRequired("cohort requires current explicit review")
    return record


def apply_reviewed_cohort(world, state, source_text, receipt):
    record = validate_cohort_review_binding(world, receipt)
    if record is None:
        return
    if state.turn_index != 0 or len(state.entity_states) >= 2000 or any(_reserved(item) for item in state.entity_states):
        raise ValueError("cohort already initialized")
    if prepare_cohort_record(world, record.plan, source_text) != record:
        raise ValueError("stale cohort review")
    state.entity_states = [*state.entity_states, _ledger_state(CohortLedger(
        version=1, distribution_digest=record.distribution_digest))]
    validate_cohort_snapshot(world, state)


def _promotion_event_id(record, turn_index):
    safe_rule = re.sub(r"[^A-Za-z0-9_-]+", "-", record.plan.promotion_rule_id.strip()).strip("-_")[:64]
    return f"turn-{turn_index}-rule-{safe_rule}"[:96]


def _valid_promotion_event(world, state, record, turn_index):
    event_id = _promotion_event_id(record, turn_index)
    matches = [event for event in state.events if event.id == event_id]
    actors = [item for item in world.world_bible.characters if item.name == world.protagonist_name]
    return (len(matches) == len(actors) == 1 and matches[0].turn_index == turn_index
            and matches[0].event_type == "rule_action" and matches[0].source_action_id == event_id
            and matches[0].actor_ref == EntityRef(kind="character", id=actors[0].id)
            and not matches[0].target_refs and matches[0].location_id == record.plan.location_id)


def cohort_ledger(world, state, *, accepted_same_turn_event_ids=frozenset(), application_turn_index=None):
    """Validate canonical prefix and prior facts; only trusted in-flight reads may see a future turn."""
    record = read_cohort_record(world)
    stored = [item for item in state.entity_states if _reserved(item)]
    if record is None:
        if stored:
            raise ValueError("unconfigured cohort ledger")
        return None
    if (len(stored) != 1 or stored[0].ref != REF or set(stored[0].components) != {LEDGER}
            or stored[0].attributes or stored[0].location_ref is not None):
        raise ValueError("missing or invalid cohort ledger")
    component = stored[0].components[LEDGER]
    if component.schema_version != 1:
        raise ValueError("unknown cohort ledger version")
    ledger = CohortLedger.model_validate(component.data)
    _, distribution = _bound(world, record)
    if (ledger.distribution_digest != record.distribution_digest
            or len(ledger.members) > min(record.plan.promotion_limit, distribution.size)):
        raise ValueError("cohort allocation scope mismatch")
    previous_turn = 0
    for ordinal, fact in enumerate(ledger.members):
        if fact.ordinal != ordinal or fact.promoted_turn <= previous_turn:
            raise ValueError("noncanonical cohort allocation prefix")
        event_id = _promotion_event_id(record, fact.promoted_turn)
        if fact.promoted_turn > state.turn_index:
            if (fact.promoted_turn != state.turn_index + 1
                    or fact.promoted_turn != application_turn_index
                    or event_id not in accepted_same_turn_event_ids
                    or not _valid_promotion_event(world, state, record, fact.promoted_turn)):
                raise ValueError("unaccepted future cohort fact")
        elif (fact.promoted_turn == state.turn_index or any(event.id == event_id for event in state.events)):
            if not _valid_promotion_event(world, state, record, fact.promoted_turn):
                raise ValueError("cohort fact lacks valid retained acceptance")
        member = cohort_member_candidate(world, distribution.space, distribution, ordinal,
                    approved_digest=ledger.distribution_digest, prior_fact_tick=fact.tick)
        if member.member_key != fact.member_key:
            raise ValueError("cohort member identity mismatch")
        previous_turn = fact.promoted_turn
    return ledger


def validate_cohort_snapshot(world, state):
    cohort_ledger(world, state)


def is_cohort_promotion_rule(world, rule_id):
    record = read_cohort_record(world)
    return record is not None and record.plan.promotion_rule_id == rule_id


def promotion_candidate(world, state, rule_id, turn_index):
    record = read_cohort_record(world)
    if record is None or record.plan.promotion_rule_id != rule_id:
        raise ValueError("unconfigured cohort promotion")
    ledger = cohort_ledger(world, state)
    package, distribution = _bound(world, record)
    if (type(turn_index) is not int or turn_index != state.turn_index + 1
            or state.current_location_id != record.plan.location_id
            or len(ledger.members) >= min(record.plan.promotion_limit, distribution.size)):
        raise ValueError("cohort promotion not currently eligible")
    actors = [item for item in world.world_bible.characters if item.name == world.protagonist_name]
    if len(actors) != 1:
        raise ValueError("ambiguous promotion actor")
    rule = package.actions[rule_id]
    report = resolve_objective_check(package, rule, state.entity_attributes.get("character:" + actors[0].id, {}),
                                     location_id=state.current_location_id)
    if not isinstance(report, ObjectiveCheckV2Result) or report.probability.numerator != report.probability.denominator:
        raise ValueError("cohort promotion must have certain lawful outcome")
    ordinal = len(ledger.members)
    member = cohort_member_candidate(world, distribution.space, distribution, ordinal,
                                      approved_digest=ledger.distribution_digest)
    fact = MemberFact(ordinal=ordinal, member_key=member.member_key, tick=member.tick,
                      promoted_turn=turn_index)
    next_ledger = ledger.model_copy(update={"members": [*ledger.members, fact]})
    result = state.model_copy(deep=True)
    result.entity_states = [_ledger_state(next_ledger) if item.ref == REF else item
                            for item in result.entity_states]
    return result


def validate_cohort_continuation(world, before, after):
    """Repository CAS guard: immutable facts, at most one append on accepted turn."""
    previous, current = cohort_ledger(world, before), cohort_ledger(world, after)
    if previous is None:
        return
    prefix = len(previous.members)
    if current.members[:prefix] != previous.members or len(current.members) not in (prefix, prefix + 1):
        raise ValueError("cohort prior fact changed or duplicate allocation")
    if len(current.members) == prefix + 1:
        record = read_cohort_record(world)
        expected = promotion_candidate(world, before, record.plan.promotion_rule_id, after.turn_index)
        expected.turn_index = after.turn_index
        expected.events = list(after.events)
        if cohort_ledger(world, expected) != current:
            raise ValueError("cohort accepted allocation mismatch")
        if not _valid_promotion_event(world, after, record, after.turn_index):
            raise ValueError("cohort allocation lacks accepted action evidence")


@dataclass(frozen=True)
class CohortReadSummary:
    cohort_id: str
    attribute_id: str
    distribution_digest: str
    space: CalibrationSpace
    population: int
    remaining_bands: tuple[CohortBand, ...]
    promoted: tuple[MemberFact, ...]

    @property
    def remaining(self):
        return sum(band.count for band in self.remaining_bands)


def cohort_read_summary(world, state, *, accepted_same_turn_event_ids=frozenset(), application_turn_index=None):
    """One conserved aggregate + individually promoted facts; no second balance.

    This is the explicit downstream U05 read contract. No implicit
    conversions to combat capability, no population-size multiplier here.
    """
    ledger = cohort_ledger(world, state, accepted_same_turn_event_ids=accepted_same_turn_event_ids,
                           application_turn_index=application_turn_index)
    if ledger is None:
        return None
    record = read_cohort_record(world)
    _, distribution = _bound(world, record)
    counts = {band.tick: band.count for band in distribution.bands}
    for fact in ledger.members:
        counts[fact.tick] -= 1
        if counts[fact.tick] < 0:
            raise ValueError("cohort histogram depleted twice")
    bands = tuple(CohortBand(tick, count) for tick, count in sorted(counts.items()) if count)
    if sum(band.count for band in bands) + len(ledger.members) != distribution.size:
        raise ValueError("cohort population not conserved")
    return CohortReadSummary(record.plan.cohort_id, record.plan.attribute_id,
                             record.distribution_digest, distribution.space, distribution.size,
                             bands, tuple(ledger.members))


def cohort_member_projections(world, state, *, accepted_same_turn_event_ids=frozenset(), application_turn_index=None):
    """Actual F2 context consumer: one individually indexed generic entity per fact.

    Not an autonomous legacy NPC or writable second state store. Later U05
    can consume these stable initial facts and remaining histogram. No
    implicit legacy target admission.
    """
    summary = cohort_read_summary(world, state, accepted_same_turn_event_ids=accepted_same_turn_event_ids,
                                  application_turn_index=application_turn_index)
    if summary is None:
        return ()
    record = read_cohort_record(world)
    package, distribution = _bound(world, record)
    attr = package.attributes[record.plan.attribute_id]
    result = []
    for fact in summary.promoted:
        ref = EntityRef(kind="cohort_member", id=fact.member_key.split(":", 1)[1])
        definition = EntityDefinition(ref=ref, name=f"群体成员 {fact.ordinal + 1}",
            tags=["inferred", "cohort_member"],
            attribute_schema={record.plan.attribute_id: AttributeDefinition(
                key=record.plan.attribute_id, label=attr.label, value_type="integer",
                default=fact.tick, minimum=attr.minimum, maximum=attr.maximum)},
            components={FACT: ComponentInstance(type_id=FACT,
                data={"member_key": fact.member_key, "ordinal": fact.ordinal, "cohort_id": record.plan.cohort_id,
                      "distribution_digest": summary.distribution_digest,
                      "template_ref": distribution.template_ref, "inferred": True})})
        result.append((definition, EntityState(ref=ref, attributes={record.plan.attribute_id: fact.tick})))
    return tuple(result)
