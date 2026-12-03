"""Controller-owned U03 F5 review adapter; named initial values only.

The world extension is immutable configuration, not a second dynamic ledger.
The local explicit F5 confirm transaction is the sole persistent admission;
the compiler and legacy save creation cannot issue review records. Source
coordinates and digests bind literal evidence, not semantic truth.
"""
from __future__ import annotations

from hashlib import sha256
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictInt, StrictStr, model_validator

from app.domain.entities import ComponentInstance, EntityDefinition, EntityRef
from app.domain.source_provenance import SourceSpan
from app.domain.world_review import WorldReviewReceipt
from app.services.compilation_source import build_compilation_source_input
from app.services.rule_engine import resolve_attribute_space, validate_layered_values
from app.services.ure_calibration import (
    Constraint, Evidence, Template, Variable, prepare_initialization,
    approved_initial_values, space_from_reviewed_attribute,
)
from app.services.world_profile import resolve_world_profile

COMPONENT = "eden_ure_initialization"
RECORD_REF = EntityRef(kind="system", id="ure-initialization")


class InitializationReviewRequired(ValueError):
    pass


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)

    @model_validator(mode="before")
    @classmethod
    def explicit_version(cls, value):
        if "version" in cls.model_fields and isinstance(value, dict) and type(value.get("version")) is not int:
            raise ValueError("explicit integer initialization version required")
        return value


class TemplateInput(_Strict):
    reference: StrictStr = Field(min_length=1, max_length=160)
    lower: StrictInt = Field(ge=0, le=10**9)
    upper: StrictInt = Field(ge=0, le=10**9)


class VariableInput(_Strict):
    key: StrictStr = Field(min_length=1, max_length=145)
    lower: StrictInt = Field(ge=0, le=10**9)
    upper: StrictInt = Field(ge=0, le=10**9)
    template: TemplateInput | None = None
    critical: StrictBool = False


class ConstraintInput(_Strict):
    reference: StrictStr = Field(min_length=1, max_length=160)
    kind: Literal["fact", "feat", "claim", "rumor", "curated"]
    confidence_bp: StrictInt = Field(ge=1, le=10000)
    left: StrictStr = Field(min_length=1, max_length=145)
    right: StrictStr | None = Field(default=None, max_length=145)
    lower: StrictInt | None = Field(default=None, ge=-10**9, le=10**9)
    upper: StrictInt | None = Field(default=None, ge=-10**9, le=10**9)
    hard: StrictBool = False
    span: SourceSpan | None = None


class InitializationPlan(_Strict):
    """Bounded explicit local reviewer proposal; no review/digest input flags."""
    version: Literal[1]
    attribute_id: StrictStr = Field(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")
    variables: list[VariableInput] = Field(min_length=1, max_length=16)
    constraints: list[ConstraintInput] = Field(default_factory=list, max_length=32)


class InitialValueEvidence(_Strict):
    key: StrictStr
    tick: StrictInt
    lower: StrictInt
    upper: StrictInt
    evidence_refs: list[StrictStr] = Field(max_length=32)
    template_ref: StrictStr | None = None
    confidence_bp: StrictInt | None = None
    inferred: StrictBool
    review_required: StrictBool


class InitializationRecord(_Strict):
    version: Literal[1]
    plan: InitializationPlan
    source_revision: StrictStr = Field(pattern=r"^[0-9a-f]{64}$")
    initialization_seed: StrictStr = Field(pattern=r"^[0-9a-f]{64}$")
    candidate_digest: StrictStr = Field(pattern=r"^[0-9a-f]{64}$")
    status: Literal["optimal", "review_required", "underdetermined", "infeasible", "budget_exhausted"]
    values: list[InitialValueEvidence] | None = Field(default=None, max_length=16)


def has_initialization_record(world):
    return any(item.ref == RECORD_REF or COMPONENT in item.components
               for item in world.world_bible.entities)


def read_initialization_record(world):
    records = [item for item in world.world_bible.entities
               if item.ref == RECORD_REF or COMPONENT in item.components]
    if not records:
        return None
    if len(records) != 1 or records[0].ref != RECORD_REF or set(records[0].components) != {COMPONENT}:
        raise ValueError("invalid initialization configuration identity")
    component = records[0].components[COMPONENT]
    if component.schema_version != 1:
        raise ValueError("invalid initialization configuration version")
    return InitializationRecord.model_validate(component.data)


def remove_initialization_record(world):
    world.world_bible.entities = [item for item in world.world_bible.entities
                                 if item.ref != RECORD_REF and COMPONENT not in item.components]


def install_initialization_record(world, record):
    if has_initialization_record(world):
        raise ValueError("duplicate initialization record")
    world.world_bible.entities.append(EntityDefinition(
        ref=RECORD_REF, name="URE 初始数值审核配置",
        components={COMPONENT: ComponentInstance(
            type_id=COMPONENT, schema_version=1, data=record.model_dump(mode="json"))},
    ))


def _inputs(world, plan, text):
    package = resolve_world_profile(world.world_bible).rule_package
    if package is None:
        raise ValueError("invalid reviewed rule package")
    bridge = resolve_attribute_space(package, plan.attribute_id, world.id)
    space = space_from_reviewed_attribute(world, plan.attribute_id)
    if bridge.quantum != space.quantum or bridge.world_id != space.world_id:
        raise ValueError("calibration scale bridge mismatch")
    source = build_compilation_source_input(text)
    revision = sha256(text.encode("utf-8")).hexdigest()
    seed = sha256((world.id + ":" + revision + ":" + plan.attribute_id).encode("utf-8")).hexdigest()
    variables = tuple(Variable(v.key, space, v.lower, v.upper,
                      Template(v.template.reference, v.template.lower, v.template.upper)
                      if v.template else None, v.critical) for v in plan.variables)
    constraints = []
    for item in plan.constraints:
        digest = None
        if item.span is not None:
            if item.span.char_end > len(text):
                raise ValueError("evidence outside retained source")
            digest = sha256(text[item.span.char_start:item.span.char_end].encode("utf-8")).hexdigest()
        # Only the explicit manual F5 review edit invokes this adapter. The
        # reviewer authors the semantic interpretation; this does not certify
        # a source fact. Final exact-revision confirmation is still required.
        evidence = Evidence(item.reference, space, item.kind, item.confidence_bp,
                            True, item.span, digest)
        constraints.append(Constraint(evidence, item.left, item.right,
                                      item.lower, item.upper, item.hard))
    return bridge, space, variables, tuple(constraints), source, revision, seed


def prepare_review_initialization(world, plan, text):
    if not isinstance(plan, InitializationPlan):
        raise ValueError("explicit typed initialization plan required")
    bridge, space, variables, constraints, source, revision, seed = _inputs(world, plan, text)
    candidate = prepare_initialization(world, space, plan.attribute_id, variables, constraints,
                                       source, source_revision=revision, initialization_seed=seed)
    record = InitializationRecord(version=1, plan=plan, source_revision=revision,
        initialization_seed=seed, candidate_digest=candidate.candidate_digest,
        status=candidate.result.status, values=[InitialValueEvidence(
            key=value.key, tick=space.ticks(value.value), lower=space.ticks(value.optimal_lower),
            upper=space.ticks(value.optimal_upper), evidence_refs=list(value.evidence_refs),
            template_ref=value.template_ref, confidence_bp=value.confidence_bp,
            inferred=value.inferred, review_required=value.review_required)
            for value in candidate.result.values])
    return record, candidate


def validate_initialization_review_binding(world, receipt):
    record = read_initialization_record(world)
    if record is not None and (not isinstance(receipt, WorldReviewReceipt)
            or receipt.history[-1].origin != "manual_edit"
            or receipt.history[-1].source_sha256 != record.source_revision):
        raise InitializationReviewRequired("initialization must bind the current manual source revision")
    return record


def apply_reviewed_initialization(world, state, source_text, receipt):
    """Only called during repository creation, never during reload or turn."""
    record = validate_initialization_review_binding(world, receipt)
    if record is None:
        return
    if state.turn_index != 0:
        raise ValueError("cannot initialize an advanced save")
    actual, candidate = prepare_review_initialization(world, record.plan, source_text)
    if (actual if record.values is not None else actual.model_copy(update={"values": None})) != record:
        raise ValueError("stale initialization candidate")
    bridge, space, variables, constraints, source, revision, seed = _inputs(world, record.plan, source_text)
    approved = approved_initial_values(candidate, world, space, record.plan.attribute_id,
        variables, constraints, source, source_revision=revision, initialization_seed=seed,
        reviewed_digest=candidate.candidate_digest)
    for value in candidate.result.values:
        if bridge.ticks_from_quantity(value.value) != approved[value.key][record.plan.attribute_id]:
            raise ValueError("initialization inverse quantization mismatch")
    package = resolve_world_profile(world.world_bible).rule_package
    values = {key: dict(attrs) for key, attrs in state.entity_attributes.items()}
    for key, changes in approved.items():
        if key not in values or not set(changes).issubset(values[key]):
            raise ValueError("initialization target not materialized")
        if any(values[key][attr] != package.attributes[attr].default for attr in changes):
            raise ValueError("cannot reinitialize non-default materialized value")
        values[key].update(changes)
    for attrs in values.values():
        validate_layered_values(package, attrs)
    state.entity_attributes = values
