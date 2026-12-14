"""Single-process, bounded, non-persistent WorldBible review workspace.

Only the confirm endpoint can consume a current revision into a saved world.
Recompile/manual edits compare-and-swap the parent even across an awaited model
call. No pending draft is a runtime authority or a durable save.
"""
from __future__ import annotations

import threading
import time
import uuid
from dataclasses import asdict, dataclass
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, StrictBool, model_validator

from app.database import get_database_generation
from app.domain.world_review import (
    MAX_REVIEW_REVISIONS, RevisionIdentity, WorldReviewReceipt, digest_text, world_digest,
)
from app.repositories.sessions import create_session
from app.schemas import StoryTurn, WorldCompileRequest, WorldDefinition
from app.services import world_compiler
from app.services.objective_resolution import has_configured_objective_action
from app.services.world_profile import resolve_world_profile
from app.services.compilation_source import build_compilation_source_input
from app.services.source_evidence import classify_world_provenance, bind_objective_parameter_sources
from app.services.world_review_candidates import build_world_review_candidates
from app.services.ure_cohort_initialization import (
    CohortReviewPlan, read_cohort_record, remove_cohort_record, prepare_cohort_record,
    install_cohort_record,
)
from app.services.ure_initialization import (
    InitializationPlan, read_initialization_record, remove_initialization_record,
    prepare_review_initialization, install_initialization_record,
)

MAX_DRAFTS = 8
DRAFT_TTL_SECONDS = 1800
MAX_WORLD_BYTES = 2_000_000


class ReviewConflict(Exception):
    pass


class RequiredGameplayReviewConflict(ReviewConflict):
    """Explicitly surface unfulfilled WCS obligations without consuming the draft."""
    def __init__(self, gaps):
        super().__init__("当前审核版本仍缺少必需玩法。请返回修改，或明确接受缺失后开局。")
        self.detail = {"code": "required_gameplay_missing", "message": str(self), "gaps": gaps}


class OrganizationReviewConflict(ReviewConflict):
    """Fixed diagnostic labels only; never include entity IDs or validator text."""
    _codes = {
        "OAE organization must reference a unique faction": "organization_faction",
        "OAE parent must be a configured organization": "organization_parent",
        "OAE invalid hierarchy, cycle or depth limit": "organization_hierarchy",
        "OAE resource must belong to the organization": "organization_resource",
        "OAE invalid initial organization roster": "organization_roster",
        "OAE initial office requires unique authored membership": "office_assignment",
        "OAE invalid office identity or duplicate permission": "office_definition",
        "office jurisdiction requires reviewed institution": "office_institution",
        "reporting hierarchy must ascend in rank": "office_reporting",
        "invalid reviewed organization opportunity": "organization_opportunity",
        "invalid reviewed standing purchase opportunity": "organization_purchase",
        "invalid reviewed governance policy": "organization_governance",
        "control requires a unique authorized office": "office_control",
        "jurisdiction cannot grant new actions": "office_jurisdiction",
    }
    allowed_codes = frozenset(_codes.values())

    def __init__(self, error):
        super().__init__("组织层级、初始职位或权限引用无效。")
        reason = error.args[0] if type(error) is ValueError and len(error.args) == 1 else None
        self.code = self._codes.get(reason, "other") if isinstance(reason, str) else "other"


class ReviewCompileRequest(WorldCompileRequest):
    model_config = ConfigDict(extra="forbid")
    draft_id: str | None = Field(default=None, pattern=r"^[0-9a-f]{32}$")
    expected_revision_id: str | None = Field(default=None, pattern=r"^[0-9a-f]{32}$")

    @model_validator(mode="after")
    def pair(self):
        if (self.draft_id is None) != (self.expected_revision_id is None):
            raise ValueError("draft and expected revision must be supplied together")
        return self


class ReviewEditRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expected_revision_id: str = Field(pattern=r"^[0-9a-f]{32}$")
    world: WorldDefinition
    calibration_plan: InitializationPlan | None = None
    cohort_plan: CohortReviewPlan | None = None
    contest_plan: dict[str, Any] | None = None
    composition_plan: dict[str, Any] | None = None


class ReviewVersionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expected_revision_id: str = Field(pattern=r"^[0-9a-f]{32}$")


class ReviewConfirmRequest(ReviewVersionRequest):
    confirmed: StrictBool
    accept_missing_required: StrictBool = False


@dataclass(frozen=True)
class PendingReview:
    draft_id: str
    generation: int
    expires_at: float
    request: WorldCompileRequest
    world: WorldDefinition
    history: tuple[RevisionIdentity, ...]
    candidates: dict[str, Any]
    construction_task_id: str | None = None


def _wcs_review_intent(draft: PendingReview) -> dict:
    # Server-side candidates are data only. Extract just the original goals
    # across an edit; never trust old proposal presence or new client bindings.
    previous = (draft.candidates.get("wcs_readiness")
                or draft.candidates.get("wcs_proposals") or {})
    fields = ("description", "capability", "required", "action_id")
    return {
        "requirements": [{key: row[key] for key in fields if key in row}
                         for row in previous.get("gameplay_requirements", [])],
        "capabilities": [row["capability"] for row in previous.get("capability_coverage", [])],
    }


def _unfulfilled_wcs_requirements(world, state, intent, receipt):
    from app.services.wcr_construction import requirement_coverage
    from app.services.wcs_pipeline import opening_rule_preview

    _, requirements = requirement_coverage(intent, world, state=state)
    gaps = []
    declared_ordinary = False
    for row in requirements:
        if not row["required"]:
            continue
        if row["status"] != "candidate_present":
            gaps.append({key: row.get(key) for key in ("description", "capability", "action_id", "status")})
        elif row.get("action_id"):
            declared_ordinary = True
    # A required role/market (or a deliberately story-only world) need not
    # expose a generic ordinary action. Where ordinary gameplay was required,
    # an entirely empty opening needs explicit consent. An individual action
    # may still legitimately be gated at the start, e.g. rest at full energy.
    if declared_ordinary:
        preview = opening_rule_preview(world, state=state, contest_review=receipt)
        if not preview["count"]:
            gaps.append({"description": "必需普通规则已配置，但开局没有可执行的规则行动。", "capability": None,
                         "action_id": None, "status": "no_initial_action"})
    return gaps


def _request(request: WorldCompileRequest) -> WorldCompileRequest:
    source_text = request.source_text if request.source_text.strip() else ""
    source_name = (request.source_name.strip() or "导入文本") if source_text else ""
    return WorldCompileRequest(prompt=request.prompt, source_text=source_text,
                               source_name=source_name)


def _revision(world, request, parent, origin):
    if len(world.model_dump_json().encode("utf-8")) > MAX_WORLD_BYTES:
        raise ReviewConflict("世界草稿超出审核容量，请缩小输入范围。")
    return RevisionIdentity(
        revision_id=uuid.uuid4().hex,
        parent_revision_id=parent.revision_id if parent else None,
        number=parent.number + 1 if parent else 1,
        origin=origin, world_sha256=world_digest(world),
        source_sha256=digest_text(request.source_text),
        input_sha256=digest_text(request.model_dump_json()),
        source_name=request.source_name,
    )


def _report(candidate):
    # Only occurrence-level candidates; no promotion to truth or canon.
    return {
        "extraction": {"coverage": candidate.extraction.input_coverage,
                       "completeness": candidate.extraction.completeness,
                       "candidate_count": candidate.extraction.candidate_count},
        "entity_groups": asdict(candidate.entity_groups),
        "provenance_bindings": [asdict(item) for item in candidate.provenance_bindings],
        "review_candidates": asdict(candidate.review_candidates),
        "unreviewed_links": asdict(candidate.unreviewed_links),
    }


def _preview(draft):
    return {
        "draft_id": draft.draft_id, "status": "pending_review",
        "revision": draft.history[-1], "history": draft.history,
        "world": draft.world, "candidates": draft.candidates,
    }


class ReviewWorkspace:
    def __init__(self):
        self.lock = threading.RLock()
        self.drafts: dict[str, PendingReview] = {}

    def _prune(self):
        now, generation = time.monotonic(), get_database_generation()
        for key, item in list(self.drafts.items()):
            if item.expires_at <= now or item.generation != generation:
                del self.drafts[key]
        return generation

    def _current(self, draft_id, expected):
        self._prune()
        draft = self.drafts.get(draft_id)
        if draft is None or draft.history[-1].revision_id != expected:
            raise ReviewConflict("审核版本已过期、被修订或已确认。若刚提交确认，请先检查存档列表，再开始新的审核。")
        return draft

    def _install(self, request, world, candidates, generation, draft_id, expected, origin, construction_task_id=None):
        with self.lock:
            from app.services.wcs_pipeline import validate_opening
            try:
                validate_opening(world)
            except ValueError as error:
                raise ReviewConflict("地点层级或开局引用无效。") from error
            if self._prune() != generation:
                raise ReviewConflict("数据库已恢复，请重新构筑世界。")
            prior = self._current(draft_id, expected) if draft_id else None
            if prior is not None and len(prior.history) >= MAX_REVIEW_REVISIONS:
                raise ReviewConflict("已达到本次审核的修订上限，请开始新的构筑。")
            if prior is None and len(self.drafts) >= MAX_DRAFTS:
                raise ReviewConflict("待审核草稿过多，请等待旧草稿过期或完成审核。")
            from app.services.rule_engine import has_contest_review_marker
            from app.services.ure_composition_review import (
                has_composition_review_marker,
            )
            if origin != "manual_edit" and (world.initial_relations or world.initial_accounts):
                raise ReviewConflict("初始关系与账户必须由玩家明确修订。")
            if origin != "manual_edit" and (has_contest_review_marker(world)
                                            or has_composition_review_marker(world)):
                raise ReviewConflict("模型不能提交已审核的竞赛/组合绑定记录。")
            from app.services.npl3_mechanism import validate_definitions as validate_npl3_definitions
            try:
                from app.repositories.npl3_checkpoints import policies as rewind_policies
                if origin!="manual_edit" and any(p.reset_trigger is not None for p in rewind_policies(world).values()):
                    raise ValueError("automatic loop requires explicit manual review")
                from app.services.oae2_lifecycle import CONFIG as LIFECYCLE_CONFIG
                if origin!="manual_edit" and LIFECYCLE_CONFIG in world.world_bible.mechanics:
                    raise ValueError("organization lifecycle requires explicit review")
                from app.services.urs_rights import configurations as rights
                if origin != "manual_edit" and rights(world):
                    raise ValueError("rights pools require explicit manual review")
                validate_npl3_definitions(world)
                from app.services.ame_market import configurations as validate_markets, uses_evolution
                markets=validate_markets(world)
                if origin!="manual_edit" and any(spec.formation_traders or uses_evolution(spec) for _,spec,_,_ in markets.values()):
                    raise ValueError("world evolution and formation market admission require explicit manual review")
            except (ValueError, TypeError, KeyError) as error:
                raise ReviewConflict("机制、权益和市场配置须绑定合法的审核对象、触发与效果。") from error
            from app.services.oae_organization import policies as validate_oae_policies
            try:
                validate_oae_policies(world)
            except (ValueError, TypeError, KeyError) as error:
                raise OrganizationReviewConflict(error) from error
            history = prior.history if prior else ()
            revision = _revision(world, request, history[-1] if history else None, origin)
            draft = PendingReview(draft_id or uuid.uuid4().hex, generation,
                                  time.monotonic() + DRAFT_TTL_SECONDS, request,
                                  world.model_copy(deep=True), (*history, revision), candidates,
                                  prior.construction_task_id if prior else construction_task_id)
            self.drafts[draft.draft_id] = draft
            return _preview(draft)

    def start_blueprint(self, request):
        from app.services import assistant_blueprint as local
        config = local.Blueprint.model_validate(request.model_dump(include=set(local.Blueprint.model_fields)))
        req = _request(request)
        with self.lock:
            generation = self._prune()
            prior = self._current(request.draft_id,request.expected_revision_id) if request.draft_id else None
            if prior and "blueprint" not in prior.candidates:
                raise ReviewConflict("旧草稿只能通过旧审核入口继续验证。")
            try:
                world = local.world(config,req,prior.world.id if prior else "blueprint-"+uuid.uuid4().hex)
                report = local.candidates(world,req,config)
            except (ValueError, TypeError, KeyError) as error:
                raise ReviewConflict("本地蓝图的名称、规则或地点无效。") from error
            return self._install(req,world,report,generation,request.draft_id,request.expected_revision_id,
                                 "recompile" if prior else "compile")

    def blueprint_current(self, draft_id, revision_id):
        with self.lock:
            draft = self._current(draft_id,revision_id)
            if not draft.candidates.get("blueprint",{}).get("editable"):
                raise ReviewConflict("该草稿不支持助手继续编辑。")
            return draft

    def change_blueprint(self,draft_id,revision_id,*,patch=None,undo=False):
        from app.services import assistant_blueprint as local
        with self.lock:
            draft = self.blueprint_current(draft_id,revision_id)
            data = draft.candidates["blueprint"]
            if undo and data["previous"] is None:
                raise ReviewConflict("没有可以撤回的蓝图修改。")
            fields = data["previous"] if undo else {**data["fields"],**(patch or {})}
            if fields == data["fields"]:
                return _preview(draft)
            try:
                config = local.Blueprint.model_validate(fields)
                world = local.world(config,draft.request,draft.world.id)
                report = local.candidates(world,draft.request,config,data["fields"] if not undo else None)
            except (ValueError, TypeError, KeyError) as error:
                raise ReviewConflict("更改不能通过本地规则校验。") from error
            return self._install(draft.request,world,report,draft.generation,draft_id,revision_id,"manual_edit")

    async def compile(self, request: ReviewCompileRequest):
        with self.lock:
            generation = self._prune()
            if not request.draft_id and len(self.drafts) >= MAX_DRAFTS:
                raise ReviewConflict("待审核草稿过多，请等待旧草稿过期或完成审核。")
            if request.draft_id:
                prior = self._current(request.draft_id, request.expected_revision_id)
                if prior.construction_task_id:
                    raise ReviewConflict("构筑工作台草稿不得通过旧接口重新调用模型。")
                if prior.candidates.get("blueprint"):
                    raise ReviewConflict("本地蓝图草稿不能改走旧模型构筑入口。")
                if len(prior.history) >= MAX_REVIEW_REVISIONS:
                    raise ReviewConflict("已达到本次审核的修订上限。")
        compiled_request = _request(request)
        candidate = await world_compiler.compile_world_candidate(compiled_request)
        return self._install(compiled_request, candidate.world, _report(candidate), generation,
                             request.draft_id, request.expected_revision_id,
                             "recompile" if request.draft_id else "compile")

    def edit(self, draft_id, request: ReviewEditRequest):
        with self.lock:
            prior = self._current(draft_id, request.expected_revision_id)
            if request.world.id != prior.world.id:
                raise ReviewConflict("不能在修订中更改世界身份。")
            world = request.world.model_copy(deep=True)
            # The local edit may propose a graph, but may not submit an
            # already-approved record or a forged backend candidate digest.
            try:
                incoming = read_initialization_record(world)
                previous = read_initialization_record(prior.world)
                if incoming is not None and incoming != previous:
                    raise ValueError("foreign initialization record")
                plan = request.calibration_plan or (incoming.plan if incoming is not None else None)
                remove_initialization_record(world)
                incoming_cohort = read_cohort_record(world)
                previous_cohort = read_cohort_record(prior.world)
                if incoming_cohort is not None and incoming_cohort != previous_cohort:
                    raise ValueError("foreign cohort record")
                cohort_plan = request.cohort_plan or (incoming_cohort.plan if incoming_cohort else None)
                remove_cohort_record(world)
                from app.services.rule_engine import has_directed_contest, has_contest_review_marker
                contest_plan = request.contest_plan
                if (contest_plan is not None or has_contest_review_marker(world)
                        or has_contest_review_marker(prior.world)):
                    from app.services.ure_contest_review_binding import (
                        read_contest_review_record, remove_contest_review_record,
                    )
                    incoming_contest = read_contest_review_record(world)
                    previous_contest = read_contest_review_record(prior.world)
                    if incoming_contest is not None and incoming_contest != previous_contest:
                        raise ValueError("foreign contest review record")
                    if contest_plan is None and incoming_contest is not None:
                        contest_plan = incoming_contest.plan.model_dump(mode="json")
                    remove_contest_review_record(world)
                if has_directed_contest(world) != (contest_plan is not None):
                    raise ValueError("directed contest requires explicit manual review plan")
                # U10 composition content review. A v1 recipe with no marker keeps
                # its legacy exemption; a v2 recipe requires an explicit manual
                # plan, and any present marker must be updated, never silently
                # ignored.
                from app.services.ure_composition_review import (
                    has_composition_review_marker, read_composition_review_record,
                    remove_composition_review_record,
                )
                composition_plan = request.composition_plan
                if (composition_plan is not None or has_composition_review_marker(world)
                        or has_composition_review_marker(prior.world)):
                    incoming_composition = read_composition_review_record(world)
                    previous_composition = read_composition_review_record(prior.world)
                    if (incoming_composition is not None
                            and incoming_composition != previous_composition):
                        raise ValueError("foreign composition review record")
                    if composition_plan is None and incoming_composition is not None:
                        composition_plan = incoming_composition.plan.model_dump(mode="json")
                    remove_composition_review_record(world)
            except (ImportError, ValueError, TypeError, KeyError) as error:
                raise ReviewConflict("初始数值审核记录无效，请提交校准方案而非已确认数值。") from error
            # User-edited record semantics are no longer the original model
            # proposal. Recheck literal provenance without stale coordinates;
            # extraction/group/opposition reports do not carry over.
            source = build_compilation_source_input(prior.request.source_text)
            bindings = classify_world_provenance(world, source)
            report = build_world_review_candidates(source, world)
            # Normalization can sanitize/truncate/deduplicate IDs. A reviewed
            # link or ending must not silently switch to a different definition.
            bible = world.world_bible
            from app.services.npl_dsl_compiler import validate_definitions as validate_n06_definitions
            from app.services.npl_dsl_compiler import normalize_reviewed_definitions
            try:
                validate_n06_definitions(world)
            except (ValueError, TypeError, KeyError) as error:
                raise ReviewConflict("N06 剧情程序必须使用合法的类型化结构、范围和审阅能力引用。") from error
            from app.services.npl_constraints_scheduling import validate_definitions as validate_n05_definitions
            try:
                validate_n05_definitions(world)
            except (ValueError, TypeError, KeyError) as error:
                raise ReviewConflict("N05 约束和调度必须绑定合法负责人、游戏时间及审阅范围。") from error
            from app.services.npl_environment_task import validate_definitions as validate_n04_definitions
            try:
                validate_n04_definitions(world)
            except (ValueError, TypeError, KeyError) as error:
                raise ReviewConflict("N04 环境、任务与目标效果必须绑定审核过的合法来源和范围。") from error
            from app.services.oae_organization import policies as validate_oae_policies
            try:
                validate_oae_policies(world)
            except (ValueError, TypeError, KeyError) as error:
                raise OrganizationReviewConflict(error) from error
            from app.services.npl_social_information import validate_definitions as validate_n03_definitions
            try:
                validate_n03_definitions(world)
            except (ValueError, TypeError, KeyError) as error:
                raise ReviewConflict("N03 社会关系与信息授权必须绑定合法角色决策和审阅过的因果证据。") from error
            from app.services.npl_entity_capabilities import validate_lifecycle_definitions
            try:
                validate_lifecycle_definitions(world)
            except (ValueError, TypeError, KeyError) as error:
                raise ReviewConflict("N02 物品生命周期必须绑定唯一审核定义和独立因果事件。") from error
            from app.services.external_resource_grant import validate_debit_definitions
            try:
                validate_debit_definitions(world)
            except (ValueError, TypeError, KeyError) as error:
                raise ReviewConflict("外部损耗必须绑定唯一的有效资源、地点和现有消耗行动。") from error
            owner_ids = {link.character_id for link in bible.story_anchor_links}
            owner_ids.update(cond.character_id for rule in bible.story_result_rules
                             for cond in rule.conditions)
            anchor_keys = {(link.kind, link.anchor_id) for link in bible.story_anchor_links}
            bound_records = [(record, record.id) for record in bible.characters
                             if record.id in owner_ids]
            if plan is not None:
                keys = {variable.key for variable in plan.variables}
                records = [(kind + ':' + item.id, item) for kind, items in (
                    ('character', bible.characters), ('faction', bible.factions)) for item in items]
                if any(sum(key == wanted for key, _ in records) != 1 for wanted in keys):
                    raise ReviewConflict('校准对象必须是唯一且明确的角色或势力。')
                bound_records.extend((item, item.id) for key, item in records if key in keys)
            if cohort_plan is not None:
                locations = [item for item in bible.locations if item.id == cohort_plan.location_id]
                if len(locations) != 1:
                    raise ReviewConflict("群体提升必须绑定唯一的审核地点。")
                bound_records.append((locations[0], locations[0].id))
            bound_records.extend((record, record.id) for kind, records in (
                ("story_hook", bible.story_hooks), ("conflict", bible.conflicts)
            ) for record in records if (kind, record.id) in anchor_keys)
            if (has_configured_objective_action(bible.mechanics)
                    and resolve_world_profile(bible).rule_package is None):
                raise ReviewConflict("客观推演数值配置无效，请修订后重新审核。")
            # For staged construction, an explicit candidate review must never
            # quietly turn an invalid executable package into a story-only world.
            # Unselected detached proposals remain optional, as before.
            if prior.construction_task_id and bible.mechanics and resolve_world_profile(bible).rule_package is None:
                raise ReviewConflict("构筑候选行动规则无效，请修订后重新审核；未停用或替换规则。")
            # Fixed contest counterpart is reviewed by canonical identity,
            # never silently retargeted by normalization.
            package = resolve_world_profile(bible).rule_package
            if package is not None:
                from app.services.opportunity_rules import config_for, definitions, rule_id
                gated_ids = [key for key, rule in package.actions.items()
                             if rule.objective_allocation_gate is not None]
                try:
                    for key in gated_ids:
                        matches = [e.ref.id for e in definitions(world) if rule_id(e.ref.id) == key]
                        if len(matches) != 1:
                            raise ValueError("missing allocation definition")
                        config_for(world, matches[0])
                except (ValueError, TypeError, KeyError) as error:
                    raise ReviewConflict("数值分配门槛必须绑定唯一且有效的既有机会。") from error
            contests = [r.objective_contest for r in package.actions.values()
                        if r.objective_contest is not None] if package is not None else []
            for contest in contests:
                matches = [c for c in bible.characters if c.id == contest.target_character_id]
                if len(matches) != 1 or matches[0].name == world.protagonist_name:
                    raise ReviewConflict("竞赛对手必须是明确且唯一的非玩家角色。")
                bound_records.append((matches[0], matches[0].id))
            world = world_compiler._normalize_world(world)
            if any(record.id != original_id for record, original_id in bound_records):
                raise ReviewConflict("剧情关联或结局规则引用的 ID 在规范化后发生变化，请先使用稳定且唯一的 ID。")
            # Revalidate final allocation identities and literal parameter
            # evidence after normalization. The source is the same F5 manifest.
            try:
                final_package = resolve_world_profile(world.world_bible).rule_package
                if has_configured_objective_action(world.world_bible.mechanics) and final_package is None:
                    raise ValueError("invalid normalized objective profile")
                if final_package is not None:
                    for key, rule in final_package.actions.items():
                        if rule.objective_allocation_gate is not None:
                            matches = [e.ref.id for e in definitions(world) if rule_id(e.ref.id) == key]
                            if len(matches) != 1:
                                raise ValueError("normalized allocation identity mismatch")
                            config_for(world, matches[0])
                validate_debit_definitions(world)
                validate_lifecycle_definitions(world)
                validate_oae_policies(world)
                validate_n03_definitions(world)
                validate_n04_definitions(world)
                validate_n05_definitions(world)
                objective_parameters = bind_objective_parameter_sources(world, source)
                calibration_report = None
                if plan is not None:
                    record, candidate = prepare_review_initialization(world, plan, prior.request.source_text)
                    install_initialization_record(world, record)
                    calibration_report = asdict(candidate.result)
                cohort_report = None
                if cohort_plan is not None:
                    cohort_record = prepare_cohort_record(world, cohort_plan, prior.request.source_text)
                    install_cohort_record(world, cohort_record)
                    cohort_report = {"cohort_id": cohort_plan.cohort_id, "size": sum(b.count for b in cohort_plan.bands),
                                     "distribution_digest": cohort_record.distribution_digest,
                                     "promotion_limit": cohort_plan.promotion_limit, "inferred": True}
                contest_report = None
                if contest_plan is not None:
                    from app.services.ure_contest_review_binding import (
                        prepare_contest_review_record, install_contest_review_record,
                    )
                    from app.services.ure_contest_public_runtime import validate_contest_plan_reservation
                    contest_record = prepare_contest_review_record(world, contest_plan, prior.request.source_text)
                    validate_contest_plan_reservation(world, contest_record.plan.config)
                    install_contest_review_record(world, contest_record)
                    contest_report = {"rule_id": contest_record.plan.config.rule_id,
                                      "policy": contest_record.plan.config.policy,
                                      "review_required": True}
                composition_report = None
                if composition_plan is not None:
                    from app.services.ure_composition_review import (
                        prepare_composition_review_record,
                        install_composition_review_record,
                    )
                    composition_record = prepare_composition_review_record(
                        world, composition_plan, prior.request.source_text)
                    install_composition_review_record(world, composition_record)
                    composition_report = {
                        "recipes": [entry.rule_id
                                    for entry in composition_record.plan.recipes],
                        "review_required": True}
                # Rebind after all ordinary world normalization and review records.
                # A compiled DSL is read-only metadata, never an execution grant.
                normalize_reviewed_definitions(world)
                world = WorldDefinition.model_validate_json(world.model_dump_json())
                validate_n06_definitions(world)
            except (ImportError, ValueError, TypeError, KeyError) as error:
                raise ReviewConflict("规范化后的世界关联、数值来源或定义无效，请修订。") from error
            wcs_readiness = None
            if prior.construction_task_id:
                # Model proposals are invalidated on edit. Preserve only the
                # requested goals; recompute the readiness data from this
                # exact normalized revision, never the earlier proposal.
                from app.services.wcr_construction import requirement_coverage
                from app.services.wcs_pipeline import opening_rule_preview
                coverage, requirements = requirement_coverage(_wcs_review_intent(prior), world, opening=True)
                wcs_readiness = {"capability_coverage": coverage,
                                 "gameplay_requirements": requirements,
                                 "opening_rule_preview": opening_rule_preview(world)}

            blueprint = prior.candidates.get("blueprint")
            if blueprint:
                from app.services import assistant_blueprint as local
                try:
                    wcs_readiness = local.readiness(world,local.Blueprint.model_validate(blueprint["fields"]),
                                                    prompt=prior.request.prompt)
                except (ValueError,TypeError,KeyError) as error:
                    raise ReviewConflict("修改后的蓝图无法验证有效开局。") from error
                blueprint = {**blueprint,"editable":False,"previous":None}

            return self._install(prior.request, world, {
                "extraction": None, "entity_groups": None,
                **({"blueprint": blueprint} if blueprint else {}),
                **({"wcs_readiness": wcs_readiness} if wcs_readiness is not None else {}),
                "provenance_bindings": [asdict(item) for item in bindings],
                "review_candidates": asdict(report),
                "unreviewed_links": None,
                "previous_model_candidates_invalidated": True,
                "objective_parameters": objective_parameters,
                **({"calibration": calibration_report} if calibration_report is not None else {}),
                **({"cohort": cohort_report} if cohort_report is not None else {}),
                **({"contest": contest_report} if contest_report is not None else {}),
                **({"composition": composition_report} if composition_report is not None else {}),
            }, prior.generation, draft_id, request.expected_revision_id, "manual_edit")

    def discard(self, draft_id, expected_revision_id):
        with self.lock:
            draft=self._current(draft_id, expected_revision_id)
            if draft.construction_task_id:
                from app.services.wcs_tasks import discard
                discard(draft.construction_task_id)
            del self.drafts[draft_id]
            return {"discarded": True}

    def confirm(self, draft_id, request: ReviewConfirmRequest):
        if request.confirmed is not True:
            raise ReviewConflict("必须明确确认当前审核版本。")
        with self.lock:
            draft = self._current(draft_id, request.expected_revision_id)
            receipt = WorldReviewReceipt(draft_id=draft_id,
                                         confirmed_revision_id=request.expected_revision_id,
                                         history=draft.history)
            world = draft.world
            from app.services.wcs_pipeline import opening_turn
            opening = opening_turn(world)
            gaps = []
            intent = _wcs_review_intent(draft) if draft.construction_task_id else None

            def validate_opening_gameplay(state):
                gaps.extend(_unfulfilled_wcs_requirements(world, state, intent, receipt))
                if gaps and request.accept_missing_required is not True:
                    raise RequiredGameplayReviewConflict(gaps)

            construction = {}
            if draft.candidates.get("equity_candidate"):
                raise ReviewConflict("请先核对并载入投资方案，或手动修订本次开局。")
            if blueprint := draft.candidates.get("blueprint"):
                from app.services import assistant_blueprint as local

                def validate_blueprint(state):
                    gaps = local.readiness(world,local.Blueprint.model_validate(blueprint["fields"]),state,
                                           prompt=draft.request.prompt)["gaps"]
                    if gaps:
                        raise ReviewConflict("当前蓝图不能开局：" + "；".join(gap["detail"] for gap in gaps))

                construction["opening_validator"] = validate_blueprint
            if draft.construction_task_id:
                construction["construction_task_id"] = draft.construction_task_id
                if intent["requirements"]:
                    construction["opening_validator"] = validate_opening_gameplay
            # The database epoch is checked again inside the DB transaction.
            # Leave the draft retryable on failure, consume only after commit.
            try:
                created = create_session(world, opening, world.title,
                                         draft.request.source_text, draft.request.source_name,
                                         review_receipt=receipt,
                                         expected_database_generation=draft.generation,
                                         **construction)
            except ValueError as error:
                raise ReviewConflict("审核存档未提交，请重新检查当前版本。") from error
            del self.drafts[draft_id]
            return {**created, "world": world, "opening_turn": opening, "review": receipt,
                    **({"accepted_missing_required": gaps} if gaps else {})}


review_workspace = ReviewWorkspace()
