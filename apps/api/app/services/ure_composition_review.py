"""URE 2.0 U10 content-level composition review (F5).

A v2 recipe is only executable once a trusted manual reviewer has installed a
record that binds *the exact normalized recipe* to the actual reviewed rule,
formula, unit, attribute and dependency definitions it will settle. Pydantic
validation is a syntax check, not a content review: it cannot tell whether the
production yields, evolution rates, contest channels or attribute units the
recipe composes actually agree with the source the world was built from.

This module owns:
- the versioned review record (one reserved system entity component, exactly like
  the U05 contest and U06/U07 initialization records)
- install/prepare/read, reachable only from the trusted manual F5 edit path
- ``validate_composition_review_binding``: the fail-closed gate used at
  creation/edit/confirm and again at execution/resume

v1 recovery: a legacy v1 recipe with no review marker is grandfathered for its
PRE-EXISTING limited behaviour only (production/allocation/evolution, no check,
no contest, no branches, no cursor). It is explicitly *not* content-reviewed and
is labelled as such. A v2 recipe never inherits that exemption: it is refused
until a real record exists. A marker that is present but malformed always fails
closed rather than quietly downgrading to "unreviewed".
"""
from __future__ import annotations

import json
from hashlib import sha256
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.domain.entities import ComponentInstance, EntityDefinition, EntityRef
from app.domain.world_review import WorldReviewReceipt, digest_text, world_digest
from app.schemas import WorldDefinition
from app.services.world_profile import resolve_world_profile

COMPONENT = "eden_ure_composition_review"
RECORD_REF = EntityRef(kind="system", id="ure-composition-review")
SCHEMA_VERSION = 1
MAX_RECIPES = 16
MAX_BINDINGS = 64
MAX_EVIDENCE = 64

Key = str
Digest = str


class CompositionReviewRequired(ValueError):
    """A v2 recipe has no valid content review, or the record is now stale."""


class _Strict(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", frozen=True)

    @model_validator(mode="before")
    @classmethod
    def explicit_version(cls, value):
        if "version" in cls.model_fields and isinstance(value, dict):
            if type(value.get("version")) is not int or value["version"] != 1:
                raise ValueError("explicit integer composition review version required")
        return value


class RuleBinding(_Strict):
    """One node instance bound to the exact reviewed sibling rule definition."""

    node_id: Key
    rule_id: Key
    operation: Literal["production", "allocation", "evolution", "contest",
                       "progress", "check"]
    rule_digest: Digest


class AttributeBinding(_Strict):
    """One written/read attribute's exact definition digest (unit + bounds)."""

    owner: Key
    attribute: Key
    definition_digest: Digest


class EvidenceNote(_Strict):
    """One bounded authored note; never a free-form capability grant."""

    note: str = Field(min_length=1, max_length=240)
    source_span_start: int | None = None
    source_span_end: int | None = None


class ReviewedRecipeEntry(_Strict):
    rule_id: Key                       # ReviewedCompositionActionRule action key
    recipe_id: Key
    spec_version: Literal[1, 2]
    recipe_digest: Digest
    dependency_digest: Digest
    bindings: list[RuleBinding] = Field(max_length=MAX_BINDINGS)
    attributes: list[AttributeBinding] = Field(max_length=MAX_BINDINGS)
    evidence: list[EvidenceNote] = Field(min_length=1, max_length=MAX_EVIDENCE)
    initialization_revision: Digest | None = None
    contest_review_revision: Digest | None = None


class CompositionReviewPlan(_Strict):
    version: Literal[1]
    source_revision: Digest
    recipes: list[ReviewedRecipeEntry] = Field(min_length=1, max_length=MAX_RECIPES)

    @model_validator(mode="after")
    def unique(self):
        keys = [item.rule_id for item in self.recipes]
        if len(keys) != len(set(keys)):
            raise ValueError("duplicate reviewed composition recipe")
        return self


class CompositionReviewRecord(_Strict):
    version: Literal[1]
    plan: CompositionReviewPlan
    status: Literal["review_required", "optimal"]


def _require(condition, reason):
    if not condition:
        raise CompositionReviewRequired(reason)


def _digest(value):
    return sha256(json.dumps(value, ensure_ascii=True, sort_keys=True,
                             separators=(",", ":"), allow_nan=False)
                  .encode("ascii")).hexdigest()


def _reserved(entity):
    return entity.ref == RECORD_REF or COMPONENT in entity.components


def has_composition_review_marker(world: WorldDefinition) -> bool:
    """Detect the reserved marker even in a malformed/unvalidated world."""
    return any(_reserved(item) for item in world.world_bible.entities)


def read_composition_review_record(world):
    records = [item for item in world.world_bible.entities if _reserved(item)]
    if not records:
        return None
    _require(len(records) == 1 and records[0].ref == RECORD_REF
             and set(records[0].components) == {COMPONENT}
             and not records[0].attribute_schema,
             "invalid reserved composition review definition")
    component = records[0].components[COMPONENT]
    _require(component.type_id == COMPONENT and type(component.schema_version) is int
             and component.schema_version == SCHEMA_VERSION,
             "unsupported composition review record schema")
    return CompositionReviewRecord.model_validate(component.data)


def remove_composition_review_record(world: WorldDefinition) -> None:
    world.world_bible.entities = [item for item in world.world_bible.entities
                                 if not _reserved(item)]


def _rule_digest(rule) -> str:
    """Digest the mechanical definition of one sibling rule, not its label."""
    return _digest(rule.model_dump(mode="json"))


def _attribute_digest(package, attribute) -> str:
    spec = package.attributes.get(attribute)
    _require(spec is not None, "composition reviews an unknown attribute")
    return _digest(spec.model_dump(mode="json"))


def _recipe_spec(rule):
    spec = rule.reviewed_composition
    return spec


def normalize_recipe_entry(world, rule_id, *, source_revision) -> ReviewedRecipeEntry:
    """Build the *expected* normalized review entry for one composition rule.

    This is what a genuine review record must match. It derives every digest from
    the actual reviewed package, so a record binding a different formula, unit,
    rate, channel or attribute definition cannot be installed or validated.
    """
    package = resolve_world_profile(world.world_bible).rule_package
    _require(package is not None, "composition review requires a reviewed package")
    rule = package.actions.get(rule_id)
    _require(rule is not None, "composition review names an unknown rule")
    spec = _recipe_spec(rule)
    version = spec.version
    from app.services.ure_composition_expand import expand_for_package
    expanded = expand_for_package(spec, package)
    bindings = []
    attributes = []
    written = set()
    for node in expanded.nodes:
        bound_id = getattr(node, "rule_id", None) or node.node_id
        bound = package.actions.get(bound_id)
        _require(bound is not None, "composition node binds a missing rule")
        from app.services.rule_engine import ReviewedProductionActionRule
        if isinstance(bound, ReviewedProductionActionRule) and bound.reviewed_production.version == 2:
            from app.services.ure_production_adapter import reviewed_plan
            plan = reviewed_plan(bound.reviewed_production, package.attributes)
            _require(version == 2 and node.operation == "production" and not bound.conditions
                     and set(node.writes) == set(plan.world_keys())
                     and node.minutes == bound.reviewed_production.minutes_per_batch * bound.reviewed_production.requested_batches
                     and getattr(node, "time_mode", None) in (None, "elapsed"),
                     "multi-resource production requires exact reviewed v2 composition binding")
        bindings.append(RuleBinding(
            node_id=node.node_id, rule_id=bound_id, operation=node.operation,
            rule_digest=_rule_digest(bound)))
        written.update(node.writes)
    for attribute in sorted(written):
        for owner in ("character", "faction"):
            # The attribute definition digest is owner-independent; store the
            # single reviewed definition keyed by attribute for stability.
            if owner == "character":
                attributes.append(AttributeBinding(
                    owner="*", attribute=attribute,
                    definition_digest=_attribute_digest(package, attribute)))
    contest_revision = None
    from app.services.rule_engine import DirectedContestActionRule
    if any(isinstance(package.actions.get(getattr(n, "rule_id", None) or n.node_id),
                     DirectedContestActionRule) for n in expanded.nodes):
        from app.services.ure_contest_review_binding import (
            read_contest_review_record,
        )
        contest = read_contest_review_record(world)
        _require(contest is not None,
                 "composition with a contest node requires a contest review")
        contest_revision = contest.source_revision
    return ReviewedRecipeEntry(
        rule_id=rule_id, recipe_id=spec.recipe_id, spec_version=version,
        recipe_digest=_digest(spec.model_dump(mode="json")),
        dependency_digest=_dependencies_digest(world, rule_id),
        bindings=bindings, attributes=attributes,
        evidence=[EvidenceNote(note="manual composition review")],
        contest_review_revision=contest_revision)


def _dependencies_digest(world, rule_id) -> str:
    """Digest of every reviewed definition this recipe depends on."""
    package = resolve_world_profile(world.world_bible).rule_package
    _require(package is not None, "composition dependencies require a package")
    rule = package.actions.get(rule_id)
    _require(rule is not None, "composition dependencies name an unknown rule")
    spec = _recipe_spec(rule)
    from app.services.ure_composition_expand import expand_for_package
    expanded = expand_for_package(spec, package)
    parts = []
    for node in expanded.nodes:
        bound_id = getattr(node, "rule_id", None) or node.node_id
        bound = package.actions.get(bound_id)
        _require(bound is not None, "composition node binds a missing rule")
        attrs = {}
        for attribute in sorted(node.writes):
            spec_attr = package.attributes.get(attribute)
            if spec_attr is not None:
                attrs[attribute] = spec_attr.model_dump(mode="json")
        parts.append([node.node_id, bound_id, node.operation,
                      bound.model_dump(mode="json"), attrs])
    if expanded is not spec:
        # Bind every transitive wrapper and the exact flattened topology as
        # well as every leaf rule and its declared attribute definitions.
        references = [
            [node_id, bound_id, child.model_dump(mode="json"),
             _rule_digest(package.actions[bound_id])]
            for node_id, bound_id, child in expanded.references
        ]
        return _digest(["eden/ure2/u10-composition-dependencies-nested-v1",
                        parts, references, list(expanded.edges)])
    return _digest(["eden/ure2/u10-composition-dependencies-v1", parts])


def composition_review_digest(world, rule_id) -> str:
    """Stable digest of the current normalized recipe and its dependencies."""
    return _digest([
        normalize_recipe_entry(world, rule_id, source_revision="").model_dump(
            mode="json", exclude={"evidence", "initialization_revision",
                                  "contest_review_revision"}),
    ])


def prepare_composition_review_record(world, raw_plan, source_text):
    """Validate proposed manual review data; return an unconfirmed record."""
    _require(isinstance(world, WorldDefinition) and type(raw_plan) is dict
             and type(source_text) is str,
             "explicit typed composition review proposal required")
    plan = CompositionReviewPlan.model_validate(raw_plan)
    revision = digest_text(source_text)
    for entry in plan.recipes:
        _validate_entry(world, entry, revision)
    return CompositionReviewRecord(version=1, plan=plan, status="optimal")


def _validate_entry(world, entry, source_revision):
    expected = normalize_recipe_entry(world, entry.rule_id,
                                      source_revision=source_revision)
    # A record may only bind definitions that still match the reviewed world.
    _require(entry.recipe_id == expected.recipe_id
             and entry.spec_version == expected.spec_version
             and entry.recipe_digest == expected.recipe_digest
             and entry.dependency_digest == expected.dependency_digest
             and entry.contest_review_revision == expected.contest_review_revision,
             "composition review record does not match the current recipe")
    _require([b.model_dump() for b in entry.bindings]
             == [b.model_dump() for b in expected.bindings],
             "composition review bindings do not match the reviewed rules")
    _require([a.model_dump() for a in entry.attributes]
             == [a.model_dump() for a in expected.attributes],
             "composition review attributes do not match the reviewed definitions")


def install_composition_review_record(world, record):
    """Install only in the manual draft before F5 hashes the final revision."""
    _require(type(record) is CompositionReviewRecord
             and not has_composition_review_marker(world),
             "duplicate or invalid composition review record")
    record = CompositionReviewRecord.model_validate(record.model_dump(mode="python"))
    for entry in record.plan.recipes:
        _validate_entry(world, entry, record.plan.source_revision)
    definition = EntityDefinition(
        ref=RECORD_REF, name="URE 组合内容审核",
        components={COMPONENT: ComponentInstance(
            type_id=COMPONENT, schema_version=SCHEMA_VERSION,
            data=record.model_dump(mode="json"))})
    world.world_bible.entities.append(definition)


def validate_composition_review_binding(world, receipt=None):
    """Return the review record, or None when there is genuinely none.

    A record's mere presence in a *persisted* world already implies it passed the
    manual F5 confirm gate, so at execution (where only the world is available) the
    binding is verified structurally: every claimed recipe must still match the
    current reviewed definitions. When a receipt is supplied (creation/edit/
    confirm/start) it must additionally be the exact confirmed manual world/source.
    Any mismatch raises so both F5 and execution fail closed rather than downgrade
    to "unreviewed".
    """
    record = read_composition_review_record(world)
    if record is None:
        return None
    if receipt is not None:
        _require(type(receipt) is WorldReviewReceipt,
                 "composition review requires a saved manual F5 review")
        receipt = WorldReviewReceipt.model_validate_json(receipt.model_dump_json())
        current = receipt.history[-1]
        _require(current.origin == "manual_edit"
                 and current.world_sha256 == world_digest(world)
                 and current.source_sha256 == record.plan.source_revision,
                 "composition review is not the exact confirmed manual world/source")
    for entry in record.plan.recipes:
        _validate_entry(world, entry, record.plan.source_revision)
    return record


def reviewed_recipe_entry(world, rule_id, *, receipt=None):
    """Resolve the exact reviewed entry for one rule, or None if unreviewed.

    This is the execution-time gate. It never fabricates a review: a v2 recipe
    with no record returns None, and the caller refuses it.
    """
    record = validate_composition_review_binding(world, receipt)
    if record is None:
        return None
    for entry in record.plan.recipes:
        if entry.rule_id == rule_id:
            return entry
    return None
