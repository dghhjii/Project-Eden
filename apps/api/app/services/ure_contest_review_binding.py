"""Private U05 manual review binding and fixed deployment correlation.

Only the trusted F5/repository consumer may supply a saved review receipt
and authoritative original snapshot. This module never confirms a draft,
grants an action/write permission, or executes a contest. A manual plan is
not approval until the existing F5 confirmation binds the final world.
"""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.domain.entities import ComponentInstance, EntityDefinition, EntityRef
from app.domain.world_review import WorldReviewReceipt, digest_text, world_digest
from app.schemas import WorldDefinition, WorldState
from app.services.action_preconditions import build_action_validation_context
from app.services.ure_cohort_initialization import (
    cohort_read_summary, read_cohort_record, validate_cohort_review_binding,
)
from app.services.ure_contest_adapter import ContestBinding, _digest, _present
from app.services.ure_contest_binding_config import (
    ContestConfig, DeploymentEvidence, Digest, Key,
    bind_contest_config, deployment_snapshot_digest, prepare_contest_config,
)

COMPONENT = "eden_ure_contest_review_binding"
RECORD_REF = EntityRef(kind="system", id="ure-contest-review-binding")
DEPLOYMENT_POLICY = "reviewed-fixed-faction-deployment-v1"


class ContestReviewRequired(ValueError):
    pass


class _Strict(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", frozen=True)

    @model_validator(mode="before")
    @classmethod
    def explicit_version(cls, value):
        if "version" in cls.model_fields and isinstance(value, dict):
            if type(value.get("version")) is not int or value["version"] != 1:
                raise ValueError("explicit integer contest review version required")
        return value


class FixedDeploymentPlan(_Strict):
    """Explicit fixed reviewed roster/location, not an inferred deployment.

    A non-null cohort denotes its *whole remaining* single-attribute
    histogram, exclusively associated to this owner at this location.
    No dynamic orders, joint distributions or inferred faction membership.
    """
    policy: Literal["reviewed-fixed-faction-deployment-v1"]
    owner_key: Key
    location_id: Key
    named_keys: list[Key] = Field(max_length=12)
    cohort_id: Key | None
    distribution_digest: Digest | None


class ContestReviewPlan(_Strict):
    version: Literal[1]
    config: ContestConfig
    deployment: FixedDeploymentPlan | None


class ContestReviewRecord(_Strict):
    version: Literal[1]
    plan: ContestReviewPlan
    source_revision: Digest


def _require(condition, reason):
    if not condition:
        raise ContestReviewRequired(reason)


def _reserved(entity):
    return entity.ref == RECORD_REF or COMPONENT in entity.components


def has_contest_review_record(world: WorldDefinition) -> bool:
    return any(_reserved(item) for item in world.world_bible.entities)


def read_contest_review_record(world: WorldDefinition) -> ContestReviewRecord | None:
    records = [item for item in world.world_bible.entities if _reserved(item)]
    if not records:
        return None
    _require(len(records) == 1 and records[0].ref == RECORD_REF
             and set(records[0].components) == {COMPONENT}
             and not records[0].attribute_schema,
             "invalid reserved contest review definition")
    component = records[0].components[COMPONENT]
    _require(component.type_id == COMPONENT and type(component.schema_version) is int
             and component.schema_version == 1,
             "unsupported contest review record schema")
    return ContestReviewRecord.model_validate(component.data)


def remove_contest_review_record(world: WorldDefinition) -> None:
    """Controller rejects foreign records before removing old revision data."""
    world.world_bible.entities = [item for item in world.world_bible.entities
                                 if not _reserved(item)]


def _validate_plan(world, plan, source_revision):
    config, fingerprint = prepare_contest_config(world, plan.config.model_dump(mode="python"))
    deployment = plan.deployment
    # The current adapter only permits a player character actor and one
    # explicit target. Do not invent faction actor authority here.
    _require(config.actor.entity_key.startswith("character:"),
             "contest review requires fixed player actor")
    faction = config.target.entity_key.startswith("faction:")
    _require((deployment is not None) == faction,
             "explicit faction deployment required only for faction target")
    if deployment is None:
        return config, fingerprint
    _require(deployment.policy == DEPLOYMENT_POLICY,
             "unsupported fixed contest deployment policy")
    side = config.target
    names = sorted(item.entity_key for item in side.named)
    cohort = side.cohort
    _require((deployment.owner_key, deployment.location_id, deployment.named_keys,
              deployment.cohort_id, deployment.distribution_digest)
             == (side.entity_key, config.location_id, names,
                 cohort.cohort_id if cohort else None,
                 cohort.distribution_digest if cohort else None),
             "reviewed deployment does not match exact contest side")
    fid = deployment.owner_key.split(":", 1)[1]
    chars = {"character:" + c.id: c for c in world.world_bible.characters}
    _require(all(k in chars and fid in chars[k].faction_ids for k in names)
             and fid not in chars[config.actor.entity_key].faction_ids,
             "reviewed named faction affiliation mismatch")
    if cohort is not None:
        record = read_cohort_record(world)
        _require(record is not None and record.source_revision == source_revision
                 and record.plan.cohort_id == deployment.cohort_id
                 and record.distribution_digest == deployment.distribution_digest
                 and record.plan.location_id == deployment.location_id,
                 "reviewed cohort source, identity or location mismatch")
    return config, fingerprint


def prepare_contest_review_record(world: WorldDefinition, raw_plan: dict,
                                  source_text: str) -> ContestReviewRecord:
    """Validate proposed manual data; return unconfirmed record for F5 edit."""
    _require(isinstance(world, WorldDefinition) and type(raw_plan) is dict
             and type(source_text) is str, "explicit typed contest review proposal required")
    plan = ContestReviewPlan.model_validate(raw_plan)
    revision = digest_text(source_text)
    _validate_plan(world, plan, revision)
    return ContestReviewRecord(version=1, plan=plan, source_revision=revision)


def install_contest_review_record(world: WorldDefinition, record: ContestReviewRecord) -> None:
    """Install only in manual draft before F5 hashes final revision, not approval."""
    _require(type(record) is ContestReviewRecord and not has_contest_review_record(world),
             "duplicate or invalid contest review record")
    record = ContestReviewRecord.model_validate(record.model_dump(mode="python"))
    _validate_plan(world, record.plan, record.source_revision)
    # Generic immutable definition uses existing bounded component schema.
    # No new public model or per-save deployment ledger is created.
    definition = EntityDefinition(
        ref=RECORD_REF, name="URE 审核对抗绑定",
        components={COMPONENT: ComponentInstance(
            type_id=COMPONENT, schema_version=1, data=record.model_dump(mode="json"))})
    world.world_bible.entities.append(definition)


def validate_contest_review_binding(world: WorldDefinition,
                                    receipt: WorldReviewReceipt | None) -> ContestReviewRecord | None:
    """Validate immutable manual F5 binding; legacy worlds have no record.

    Receipt must be loaded from the authoritative saved review row, already
    checked with its stored source by the repository. A client-provided
    receipt or self-computed world/config hash is not acceptable authority.
    """
    record = read_contest_review_record(world)
    if record is None:
        return None
    _require(type(receipt) is WorldReviewReceipt, "contest requires saved manual F5 review")
    receipt = WorldReviewReceipt.model_validate_json(receipt.model_dump_json())
    current = receipt.history[-1]
    _require(current.origin == "manual_edit"
             and current.world_sha256 == world_digest(world)
             and current.source_sha256 == record.source_revision,
             "contest review is not the exact confirmed manual world/source")
    _validate_plan(world, record.plan, record.source_revision)
    if record.plan.config.target.cohort is not None:
        validate_cohort_review_binding(world, receipt)
    return record


def require_structural_contest_review(world: WorldDefinition) -> ContestReviewRecord:
    """Validate an in-world review record without a stored F5 receipt.

    A stateless (ephemeral) turn has no database row to hold the receipt, so the
    review is validated structurally: the reserved record must exist exactly once,
    be well typed, and still match the current reviewed world/config/cohort. The
    record itself can only be written by the trusted manual F5 edit path, so this
    does not let a client invent a review. It is explicitly NOT an anti-replay or
    durable-evidence claim.
    """
    record = read_contest_review_record(world)
    _require(record is not None, "contest requires a reviewed contest record")
    _validate_plan(world, record.plan, record.source_revision)
    # The in-world record must also satisfy the same exclusive-reservation and
    # interval checks the saved receipt path enforces, so a client-edited minutes
    # or counter reservation inside the supplied world is refused.
    from app.services.ure_contest_public_runtime import validate_contest_plan_reservation
    validate_contest_plan_reservation(world, record.plan.config)
    return record


def bind_reviewed_contest(world: WorldDefinition, state: WorldState, *,
                          receipt: WorldReviewReceipt | None,
                          scope: tuple[str, str], rule_id: str) -> ContestBinding:
    """Convert actual reviewed record + current authoritative state.

    Controller supplies trusted scope, original state and (for a saved turn) the
    immutable receipt, not external evidence strings. Fixed deployment is
    explicitly reviewed immutable policy; dynamic orders/disengagement and legal
    writes remain separate actual F2/F3 authority. A stateless ephemeral turn
    validates the review record structurally and claims no private audit.
    """
    if (type(scope) is not tuple or len(scope) != 2
            or scope[0] not in ("saved", "ephemeral")
            or type(scope[1]) is not str or not 1 <= len(scope[1]) <= 256
            or not scope[1].strip() or not scope[1].isprintable()
            or (scope[0] == "ephemeral" and scope[1] != "ephemeral")
            or not isinstance(state, WorldState)):
        raise ContestReviewRequired(
            "contest review requires authoritative save scope and state")
    if scope[0] == "saved":
        record = validate_contest_review_binding(world, receipt)
    else:
        record = require_structural_contest_review(world)
    _require(record is not None and record.plan.config.rule_id == rule_id,
             "missing exact reviewed contest rule")
    config, fingerprint = _validate_plan(world, record.plan, record.source_revision)
    ctx = build_action_validation_context(world, state)
    _require(state.current_location_id == config.location_id,
             "reviewed contest location is not current")
    for side in (config.actor, config.target):
        for member in side.named:
            _present(ctx, member.entity_key, config.location_id)
    evidence = ()
    deployment = record.plan.deployment
    if deployment is not None:
        fid = deployment.owner_key.split(":", 1)[1]
        rows = [f for f in ctx.state.faction_states if f.faction_id == fid]
        _require(len(rows) == 1, "missing actual reviewed faction membership")
        members = rows[0].member_character_ids
        authored = {c.id for c in world.world_bible.characters if fid in c.faction_ids}
        selected = {k.split(":", 1)[1] for k in deployment.named_keys}
        _require(len(members) == len(set(members)) and set(members) <= authored
                 and selected <= set(members)
                 and config.actor.entity_key.split(":", 1)[1] not in members,
                 "actual faction membership does not support reviewed deployment")
        if deployment.cohort_id is not None:
            summary = cohort_read_summary(world, state)
            _require(summary is not None and summary.cohort_id == deployment.cohort_id
                     and summary.distribution_digest == deployment.distribution_digest
                     and summary.remaining + len(selected) >= 1,
                     "missing or stale reviewed cohort remainder")
        # Stable correlation for this reviewed plan and save, not a signed
        # deployment credential. Current state digest is separately bound; no new
        # reference based on names or per-turn arbitrary identities. A saved turn
        # anchors on its immutable receipt; a stateless turn anchors on the
        # reviewed world/source revision it carries.
        anchor = ([receipt.confirmed_revision_id, receipt.history[-1].world_sha256,
                   scope[1], config.rule_id, deployment.model_dump(mode="json")]
                  if scope[0] == "saved" else
                  [record.source_revision, world_digest(world),
                   scope[1], config.rule_id, deployment.model_dump(mode="json")])
        ref = _digest(["eden/ure2/fixed-deployment-v1", anchor])
        cohort_ref = (_digest(["eden/ure2/fixed-cohort-deployment-v1", anchor])
                      if deployment.cohort_id is not None else None)
        evidence = (DeploymentEvidence(
            world.id, deployment.owner_key, deployment.location_id,
            tuple(deployment.named_keys), deployment.cohort_id,
            deployment.distribution_digest, scope, fingerprint,
            deployment_snapshot_digest(state), ref, cohort_ref),)
    return bind_contest_config(world, state, config, reviewed_digest=fingerprint,
                               scope=scope, deployment_evidence=evidence)
