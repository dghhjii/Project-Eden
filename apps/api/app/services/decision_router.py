from __future__ import annotations

import json
import logging
from hashlib import sha256
from dataclasses import dataclass
from typing import Any, Literal

from app.schemas import (
    Choice,
    GameTurnRequest,
    ScenePlan,
    StateDelta,
    StoryTurn,
    StructuredActionSelection,
    StructuredActionOption,
)
from app.services.jev_client import JevClient
from app.services.jev_port import JevDecisionPort, read_choice_answer, prepare_jev_batch
from app.services.routing_telemetry import record, record_port_error
from app.services.task_routing import (
    RouteMode, TaskCategory, EligibilityReason, RouteDecisionReason, classify_player_task,
)
from app.compat.legacy_runtime import budget_metadata_from_legacy_state
from app.domain.runtime import SessionRuntimeMetadata
from app.services.budget_manager import check_runtime_budget
from app.services.world_profile import resolve_world_profile
from app.services.ure_recipe_capabilities import build_recipe_capabilities
from app.services.ure_recipe_dependencies import build_recipe_dependencies
from app.services.ure_recipe_consumer import (
    RECIPE_CACHE, RECIPE_TELEMETRY, question_payload, request_recipe_from_result,
    serialize_admitted_recipe,
)
from app.services.narrative_consistency import (
    AcceptedNarrativeContext, confirmed_rule_receipt, safe_rule_outcome_turn,
)

logger = logging.getLogger(__name__)

MIN_LOCAL_ROUTE_CONFIDENCE = 0.75
# Calibrate the existing bounded presentation and conversation lanes.
# There is no reviewed reversible-action classification in the current
# ordinary rule package. Keep every mechanical action at .75.
MIN_NONEXECUTION_CONFIDENCE = 0.60
MIN_READONLY_CONFIDENCE = 0.50
MIN_NARRATIVE_CONFIDENCE = 0.50
MIN_STORY_INTERACTION_CONFIDENCE = 0.55

def semantic_choice_threshold(*, no_execution=False, read_only=False,
                              narrative=False, interaction=False):
    if no_execution:
        return MIN_NONEXECUTION_CONFIDENCE
    if interaction:
        return MIN_STORY_INTERACTION_CONFIDENCE
    if narrative:
        return MIN_NARRATIVE_CONFIDENCE
    if read_only:
        return MIN_READONLY_CONFIDENCE
    return MIN_LOCAL_ROUTE_CONFIDENCE
MAX_LOCAL_ACTION_CANDIDATES = 18  # legacy public constant; ranked semantic action pool is capped at 16


@dataclass(frozen=True)
class ActionRoute:
    mode: Literal["local", "deepseek"]
    reason: RouteDecisionReason
    action_id: str = ""
    action_label: str = ""
    confidence: float = 0.0
    model: str = "typesafe/jev"
    usage: dict[str, Any] | None = None
    estimated_cost_usd: float | None = None
    task_category: TaskCategory | None = None
    initial_route: RouteMode | None = None
    eligibility_reason: EligibilityReason | None = None
    # Only saved server-recomputed structured choices set this internal binding.
    contest_target_key: str | None = None
    contest_disengage: bool = False
    # Server-recomputed F8 selection for reviewed N08 player entry only.
    npl_player_program: str | None = None
    npl_player_target: str | None = None
    # Read-only URE2-U11 proposal; never an accepted action or world-state write.
    recipe_proposal: dict[str, Any] | None = None
    recipe_planning_only: bool = False
    dynamic_recipe: object | None = None
    # URC03 read-only institution suggestion, never an execution route.
    institution_proposal: str | None = None
    institution_planning_only: bool = False
    semantic_extended: bool = False
    semantic_unresolved: bool = False
    semantic_narrative_only: bool = False
    semantic_story_interaction: bool = False
    # Invocation-local billing evidence; never an executable or persisted rule.
    semantic_attempts: tuple[tuple[str, str, dict[str, Any] | None, float | None], ...] = ()
    # Snapshot-bound capability and consumer binding; never supplied by model prose.
    binding: ActionBinding | None = None
    disposition: Literal["execute", "display", "interact", "preview", "confirm",
                         "need_input", "reject", "unresolved", "unavailable"] | None = None
    reason_code: str | None = None
    semantic_candidate_id: str | None = None
    semantic_candidate_label: str | None = None
    semantic_candidate_confidence: float | None = None
    semantic_confirmation_required: bool = False
    semantic_first_candidate_id: str | None = None
    # Detached diagnostic evidence; no raw model response or player text.
    semantic_decisions: tuple[tuple[str | None,float,float | None,str],...] = ()
    semantic_confirmation_option: StructuredActionOption | None = None
    required_arguments: tuple[str,...] = ()

    def __post_init__(self):
        if self.reason_code is None:
            object.__setattr__(self, "reason_code", self.reason)
        if self.disposition is None:
            if self.mode == "local":
                value = "execute"
            elif self.semantic_confirmation_required:
                value = "confirm"
            elif self.semantic_narrative_only:
                value = "display"
            elif self.semantic_story_interaction:
                value = "interact"
            elif self.recipe_planning_only or self.institution_planning_only:
                value = "preview"
            elif self.reason in {"jev_unavailable", "budget_skipped_jev", "budget_skipped_semantic_repair", "jev_request_failed"}:
                value = "unavailable"
            elif (self.semantic_unresolved or self.reason in {
                    "no_unambiguous_local_rule", "jev_escalated",
                    "jev_low_confidence", "jev_invalid_request",
                }):
                value = "unresolved"
            else:
                value = "display"
            object.__setattr__(self, "disposition", value)

    @property
    def provider_attempted(self) -> bool:
        return (self.usage is not None or self.estimated_cost_usd is not None
                or bool(self.semantic_attempts))


_PLAYER_PLAN_UNSET = object()


@dataclass(frozen=True)
class ActionBinding:
    capability_id: str
    consumer_id: str
    actor_entity_id: str | None
    target_entity_id: str | None
    normalized_parameters: tuple[tuple[str, Any], ...]
    source_entry: Literal["natural_language", "structured_ui", "native_intent"]
    rule_revision: str
    candidate_fingerprint: str
    permission_preflight: Literal["allowed", "denied", "unverified"]
    missing_fields: tuple[str, ...] = ()
    selection: StructuredActionSelection | None = None
    native_command: str | None = None
    source_text_fingerprint: str | None = None
    npl_player_program: str | None = None
    npl_player_target: str | None = None
    scope: tuple[Any, ...] = ()
    risk: Literal["ordinary","explicit_confirmation"] = "explicit_confirmation"


def rule_package_revision(world, state) -> str:
    """Digest stable world configuration after removing verified runtime projections."""
    from app.services.structured_actions import _action_world_snapshot
    payload = _action_world_snapshot(world, state)
    return sha256(json.dumps(payload, sort_keys=True, ensure_ascii=False,
                             separators=(",", ":"), allow_nan=False).encode("utf-8")).hexdigest()


def action_binding_for_option(
    world, state, option, *, scope, source_entry, consumer_id="f2.rule_package_action_handler",
    capability_id=None, player_plan=_PLAYER_PLAN_UNSET,
):
    """Create a content-free execution binding from a server-issued eligible option."""
    package = resolve_world_profile(world.world_bible).rule_package
    if package is None or source_entry not in {"natural_language", "structured_ui", "native_intent"}:
        return None
    action_id = capability_id or option.selection.action_id
    if action_id not in package.actions:
        return None
    actors = [item for item in world.world_bible.characters
              if item.name == world.protagonist_name]
    if len(actors) != 1:
        return None
    actor_entity_id = actors[0].id
    target = option.target
    target_entity_id = None
    rule=package.actions[action_id]
    parameters = {"minutes": option.minutes,
        "rule_id":action_id,
        "fixed_rule_digest":sha256(json.dumps(rule.model_dump(mode="json"),
            sort_keys=True,ensure_ascii=False,separators=(",",":")).encode("utf-8")).hexdigest()}
    def typed_effect(effect):
        spec=package.attributes[effect.attribute]
        return (effect.role,effect.attribute,effect.op,effect.value,spec.kind,spec.unit)
    parameters["fixed_costs"]=tuple(typed_effect(e) for e in rule.costs)
    parameters["fixed_success_effects"]=tuple(typed_effect(e) for e in rule.success_effects)
    parameters["fixed_failure_effects"]=tuple(typed_effect(e) for e in rule.failure_effects)
    if option.minutes_are_limit is not None:
        parameters["minutes_are_limit"] = bool(option.minutes_are_limit)
    if target is not None:
        character_id = getattr(target, "character_id", None)
        faction_id = getattr(target, "faction_id", None)
        if character_id is not None and faction_id is None:
            target_entity_id = character_id
            parameters["target_kind"] = "character"
        elif faction_id is not None and character_id is None:
            target_entity_id = faction_id
            parameters["target_kind"] = "faction"
        else:
            return None
    if player_plan is _PLAYER_PLAN_UNSET:
        from app.services.npl_composition_executor import player_plan_for_rule
        try:
            player_plan = player_plan_for_rule(world, action_id)
        except (ValueError, TypeError, KeyError):
            return None
    return ActionBinding(
        capability_id=action_id,
        consumer_id=consumer_id,
        actor_entity_id=actor_entity_id,
        target_entity_id=target_entity_id,
        normalized_parameters=tuple(sorted(parameters.items())),
        source_entry=source_entry,
        rule_revision=rule_package_revision(world, state),
        candidate_fingerprint=option.selection.option_id,
        permission_preflight="allowed",
        missing_fields=(),
        selection=option.selection,
        npl_player_program=player_plan.program.program_id if player_plan else None,
        npl_player_target=player_plan.player_target if player_plan else None,
        scope=tuple(scope),
        risk="ordinary" if target is None and player_plan is None
            and automatic_ordinary(package,action_id) else "explicit_confirmation",
    )


def native_action_binding_for_command(world, state, source_text, command, *, scope):
    """Bind a menu-derived native command to its exact current consumer and snapshot."""
    prefixes = {
        "权益": "StateTransitionService.apply_urs_rights",
        "组织治理": "StateTransitionService.apply_oae2_governance",
        "组织关系": "StateTransitionService.apply_oae2_membership",
        "组织权限": "StateTransitionService.apply_oae2_authority",
        "组织演化": "StateTransitionService.apply_oae2_lifecycle",
        "组织": "StateTransitionService.apply_oae_player_command",
        "界面行动": "ui_actions.local_turn",
        "机制": "StateTransitionService.apply_npl3_command",
    }
    parts = command.strip().split(maxsplit=1)
    if not parts or not isinstance(source_text, str) or not source_text.strip():
        return None
    consumer_id = ("urs_governance.player_view" if command.strip() == "权益 查看"
                   else "oae_management.organization_view" if parts[0]=="组织" and command.endswith(" 查看")
                   else "npl3_mechanism.control" if parts[0]=="机制" and command.endswith(" 查看")
                   else prefixes.get(parts[0]))
    if consumer_id is None:
        return None
    actors = [item for item in world.world_bible.characters
              if item.name == world.protagonist_name]
    if len(actors) != 1:
        return None
    from app.services.structured_actions import _action_snapshot
    payload = {
        "world_revision": rule_package_revision(world, state),
        "state": _action_snapshot(state),
        "source_text": source_text,
        "command": command,
        "consumer": consumer_id,
        "scope": tuple(scope),
    }
    fingerprint = sha256(json.dumps(payload, sort_keys=True, ensure_ascii=False,
                                     separators=(",", ":"), allow_nan=False).encode("utf-8")).hexdigest()
    tokens=command.split()
    parameters={"command":command}
    target_id=None
    if parts[0]=="权益" and len(tokens)==5 and tokens[1] in {"同意","撤回"}:
        from app.services.urs_transactions import parse_command
        from app.services.ui_institutions import term_details
        try:
            parsed=parse_command(command)
            details=term_details(world,state,actors[0].id,[command])
            if parsed is None or len(details)!=1:
                return None
            term=details[0]
            target_id=parsed[0]
            parameters.update(operation=tokens[1],target_kind="rights_pool",
                term_id=parsed[1],principal_entity_id=parsed[2].storage_key,
                units=term["units"],cash=term["cash"],cash_unit=term["cash_unit"],
                quote_period=term.get("quote_period"),deadline_minute=term.get("deadline_minute"))
        except (ValueError,TypeError,KeyError,AttributeError,StopIteration):
            return None
    elif parts[0]=="界面行动" and len(tokens)==4:
        if not tokens[1].isascii() or not tokens[1].isdigit():
            return None
        if tokens[2]=="等待" and (not tokens[3].isascii() or not tokens[3].isdigit()):
            return None
        if tokens[2]=="移动":
            target_id=tokens[3]
            parameters.update(operation="move",target_kind="location",revision=int(tokens[1]))
        elif tokens[2]=="等待":
            parameters.update(operation="wait",minutes=int(tokens[3]),revision=int(tokens[1]))
    elif parts[0]=="组织关系" and len(tokens)==4 and tokens[1]=="邀请":
        target_id=tokens[3]
        parameters.update(operation="invite",organization_id=tokens[2],target_kind="character")
    elif parts[0]=="组织治理" and len(tokens)==5 and tokens[1]=="任命":
        target_id=tokens[4]
        parameters.update(operation="nominate",organization_id=tokens[2],office_id=tokens[3],target_kind="character")
    elif parts[0]=="组织治理":
        from app.services.oae2_governance import parse_command
        parsed=parse_command(command)
        if parsed is None:
            return None
        op,args=parsed
        parameters.update(operation=op)
        if op=="ballot":
            target_id=args[0]
            parameters.update(target_kind="governance_motion",vote=args[1])
        else:
            target_id=args[0]
            parameters.update(target_kind="faction",organization_id=args[0])
            if op=="revoke":
                parameters["incumbent_id"]=args[1]
            elif op=="transfer":
                parameters.update(incumbent_id=args[1],successor_id=args[2])
    elif parts[0]=="组织权限":
        from app.services.oae2_authority import parse_command
        parsed=parse_command(command)
        if parsed is None:
            return None
        op,args=parsed
        parameters.update(operation=op)
        if op=="revoke":
            target_id=args[0]
            parameters.update(target_kind="authority_grant")
        else:
            target_id=args[1]
            parameters.update(target_kind="character",organization_id=args[0],authority_action=args[2])
    elif parts[0]=="组织关系":
        from app.services.oae2_membership import parse_command
        try:
            op,args=parse_command(command)
        except (ValueError,TypeError):
            return None
        target_id=args[0]
        parameters.update(operation=op,target_kind="social_offer" if op in {"accept","reject"} else "faction")
        if len(args)>1:
            parameters["counterparty_id"]=args[1]
    elif parts[0]=="组织演化":
        from app.services.oae2_lifecycle import parse_command
        try:
            op,source,arg,name,members=parse_command(command)
        except (ValueError,TypeError):
            return None
        target_id=source
        parameters.update(operation=op,target_kind="faction",organization_id=source)
        if op in {"create","split"}:
            parameters.update(group_kind=arg,new_name=name,member_ids=tuple(members))
        elif op=="merge":
            parameters["destination_organization_id"]=arg
        elif op=="inherit":
            parameters["successor_id"]=arg
    elif parts[0]=="机制" and len(tokens) in {3,4}:
        from app.services.npl3_mechanism import parse_command,parse_transfer,parse_copy
        if not (parse_command(command) or parse_transfer(command) or parse_copy(command)):
            return None
        target_id=tokens[1]
        parameters.update(operation=tokens[2],target_kind="custom_mechanism")
        if len(tokens)==4:
            parameters["recipient_id" if tokens[2]=="赠予" else "new_key"]=tokens[3]
    elif parts[0]=="组织" and len(tokens)==3:
        target_id=tokens[1]
        parameters.update(operation=tokens[2],target_kind="faction")
    return ActionBinding(
        capability_id="native:" + parts[0],
        consumer_id=consumer_id,
        actor_entity_id=actors[0].id,
        target_entity_id=target_id,
        normalized_parameters=tuple(sorted(parameters.items())),
        source_entry="native_intent",
        rule_revision=rule_package_revision(world, state),
        candidate_fingerprint=fingerprint,
        permission_preflight="allowed",
        missing_fields=(),
        selection=None,
        native_command=command,
        source_text_fingerprint=sha256(source_text.encode("utf-8")).hexdigest(),
        scope=tuple(scope),
    )


def _binding_for_local_candidate(request, action_id, scope):
    """Resolve every automatic local route through the same reviewed F8 capability."""
    from app.services.structured_actions import (
        _action_options, registered_consumer_for_rule,
    )
    package = resolve_world_profile(request.world.world_bible).rule_package
    if package is None or action_id not in package.actions:
        return None
    options = _action_options(
        request.world, request.world_state, scope, rule_keys={action_id},
        include_cohort_promotions=False, catalogue=True)
    option = next((row for row in options
                   if row.selection.action_id == action_id and row.target is None), None)
    if option is None:
        return None
    from app.services.npl_composition_executor import player_plan_for_rule
    try:
        player_plan = player_plan_for_rule(request.world, action_id)
    except (ValueError, TypeError, KeyError):
        return None
    player_entry_present = player_plan is not None
    consumer_id = registered_consumer_for_rule(
        package.actions[action_id], player_entry_present=player_entry_present,
    )
    if consumer_id is None:
        return None
    return action_binding_for_option(
        request.world, request.world_state, option, scope=scope,
        source_entry="natural_language", consumer_id=consumer_id,
        capability_id=action_id, player_plan=player_plan,
    )


def _semantic_action_record(package, action_id, label, minutes):
    """Expose reviewed mechanics, not predicted outcomes or hidden execution authority."""
    rule = package.actions.get(action_id) if package is not None else None
    if rule is None:
        return {"id": action_id, "label": label, "minutes": minutes}

    def attribute(key):
        spec = package.attributes.get(key)
        return {"id": key, "label": spec.label if spec else key,
                "unit": spec.unit if spec else None}

    def effect(item):
        return {"role": item.role, "attribute": attribute(item.attribute),
                "operation": item.op, "value": item.value}

    def condition(item):
        return {"role": item.role, "attribute": attribute(item.attribute),
                "comparison": item.op, "value": item.value}

    result = {
        "id": action_id, "label": label, "minutes": minutes,
        "success_percent": rule.success_percent,
        "conditions": [condition(item) for item in rule.conditions],
        "costs": [effect(item) for item in rule.costs],
        "success_effects": [effect(item) for item in rule.success_effects],
        "failure_effects": [effect(item) for item in rule.failure_effects],
        "parameters": "fixed reviewed action; no inferred quantity, target, or duration",
    }
    work = rule.objective_work
    if work is not None:
        result["work"] = {
            "kind": work.kind, "output": attribute(work.output_attribute),
            "base_rate": work.base_rate,
            "inputs": [{"attribute": attribute(item.attribute), "amount": item.amount}
                       for item in work.inputs],
        }
    return result


def _explicit_recipe_request(text: str) -> bool:
    """Require an explicit multi-step planning request; ordinary prose stays on its old route."""
    from app.services.jse_composition import explicit_plan
    if explicit_plan(text):
        return True
    normalized = text.strip().casefold()
    markers = (
        "配方", "工序", "生产流程", "制作流程", "生产计划", "制作计划",
        "行动计划", "行动方案", "制定计划", "安排步骤", "设计步骤",
        "设计一套", "安排一套", "多步骤", "recipe", "workflow",
    )
    return bool(normalized) and any(marker in normalized for marker in markers)


def is_recipe_planning_request(request: GameTurnRequest) -> bool:
    """Explicit opt-in; exact local and dedicated authority routes retain priority."""
    from app.services.jse_composition import explicit_plan
    if explicit_plan(request.player_action):
        return True
    if not _explicit_recipe_request(request.player_action):
        return False
    eligibility = classify_player_task(request)
    if (eligibility.route == "local" or eligibility.reason == "dedicated_authority_required"
            or eligibility.category in {"negated", "high_impact", "target_required", "ambiguous", "invalid_context"}):
        return False
    from app.services.opportunity_rules import match_opportunity_rule
    if match_opportunity_rule(request.world, request.player_action) is not None:
        return False
    from app.services.rule_engine import (ReviewedProductionActionRule, ReviewedAllocationActionRule,
                                          ReviewedEvolutionActionRule)
    package = resolve_world_profile(request.world.world_bible).rule_package
    return package is not None and any(isinstance(rule, (ReviewedProductionActionRule,
        ReviewedAllocationActionRule, ReviewedEvolutionActionRule)) for rule in package.actions.values())


async def route_player_action(
    request: GameTurnRequest,
    *,
    runtime_metadata: SessionRuntimeMetadata | None = None,
    jev_client: JevDecisionPort | None = None,
    extended_semantics: bool = False,
    semantic_rewrite: str | None = None,
) -> ActionRoute:
    """One JEV decision per invocation. A rewrite never grants new authority."""
    from app.services.jse_composition import explicit_plan, plan_view
    if explicit_plan(request.player_action):
        return ActionRoute(mode="deepseek",reason="local_read_only",
            model="local-rule-engine",recipe_planning_only=True,disposition="preview",
            recipe_proposal=plan_view(request,saved=runtime_metadata is not None))
    eligibility = classify_player_task(request)
    metadata = dict(task_category=eligibility.category, initial_route=eligibility.route,
                    eligibility_reason=eligibility.reason)
    candidate = eligibility.candidate
    recipe_requested = is_recipe_planning_request(request)
    from app.services.urc_institution import planning_request, candidate_options
    institution_requested = planning_request(request)
    institution_options = candidate_options(request) if institution_requested else ()
    if institution_requested:
        metadata.update(institution_planning_only=True)
        recipe_requested = False
    semantic_options = ()
    semantic_discovery = ()
    semantic_text = request.player_action
    if (eligibility.category == "unknown" or
            (extended_semantics and eligibility.category == "narrative")) and not institution_requested:
        # Lazy import avoids the existing structured action / ActionRoute cycle.
        from app.services.structured_actions import semantic_intent_options, semantic_intent_discovery
        binding_scope = getattr(request, "_action_scope", None) or ("semantic_intent",)
        if extended_semantics:
            semantic_discovery = semantic_intent_discovery(request)
        else:
            semantic_options = semantic_intent_options(request, scope=binding_scope)
    if institution_requested:
        if not institution_options:
            return ActionRoute(mode="deepseek", reason="no_unambiguous_local_rule", **metadata)
        actions = []
    elif semantic_discovery or semantic_options:
        metadata = dict(task_category="structured_intent", initial_route="jev",
                        eligibility_reason="structured_rule_intent", semantic_extended=extended_semantics)
        actions = list(semantic_discovery) if semantic_discovery else [
            (o.selection.action_id, o.label, o.minutes) for o in semantic_options]
    elif eligibility.category=="target_required":
        return ActionRoute(mode="deepseek",reason="binding_missing_argument",
            model="local-rule-engine",semantic_unresolved=True,disposition="need_input",
            required_arguments=("target",),**metadata)
    elif eligibility.route == "local":
        binding_scope = getattr(request, "_action_scope", None) or ("semantic_intent",)
        binding = _binding_for_local_candidate(request, candidate.action_id, binding_scope)
        if binding is None:
            from app.services.structured_actions import diagnose_rule_binding
            return ActionRoute(mode="deepseek", reason=diagnose_rule_binding(request,candidate.action_id),
                               semantic_unresolved=True, disposition="reject",
                               model="local-rule-engine", **metadata)
        return ActionRoute(mode="local", reason="deterministic_rule", action_id=candidate.action_id,
                           action_label=candidate.label, confidence=1.0,
                           model="local-rule-engine", binding=binding,
                           npl_player_program=binding.npl_player_program,
                           npl_player_target=binding.npl_player_target, **metadata)
    elif eligibility.route == "deepseek" or candidate is None:
        if not recipe_requested and not extended_semantics:
            return ActionRoute(mode="deepseek", reason="no_unambiguous_local_rule", **metadata)
        actions = []
    else:
        actions = [(candidate.action_id, candidate.label, candidate.minutes)]

    # A planning request in a U11-enabled world cannot itself execute a rule.
    from app.services.ure_dynamic_recipe import _catalog, player_actor
    package = resolve_world_profile(request.world.world_bible).rule_package
    recipe_capabilities = {}
    if recipe_requested and package is not None:
        try:
            recipe_capabilities = _catalog(request.world, request.world_state, package, player_actor(request.world))
        except (ValueError, TypeError, KeyError):
            pass
    from app.services.rule_engine import (
        ReviewedProductionActionRule, ReviewedAllocationActionRule, ReviewedEvolutionActionRule,
    )
    recipe_world = recipe_requested and package is not None and any(
        isinstance(rule, (ReviewedProductionActionRule, ReviewedAllocationActionRule,
                          ReviewedEvolutionActionRule)) for rule in package.actions.values()
    )
    if recipe_world:
        metadata["recipe_planning_only"] = True
        actions = []
        semantic_options = ()
        semantic_discovery = ()

    client = jev_client if jev_client is not None else JevClient()
    if not client.configured:
        record("route_port", "disabled")
        if recipe_world:
            record("recipe_port", "disabled")
        return ActionRoute(mode="deepseek", reason="jev_unavailable", **metadata)

    protagonist = next(
        (item for item in request.world.world_bible.characters
         if item.name == request.world.protagonist_name),
        None,
    )
    player_entity_id = f"character:{protagonist.id}" if protagonist else ""
    criteria = {
        "deepseek": "需要解释复杂动机、处理人际关系、目标冲突、陌生行动或叙事推理，必须交给高能力叙事模型。",
    }
    if extended_semantics and not institution_requested and not recipe_world:
        criteria = {
            "deepseek": "原文含可通过措辞或已知上下文解决的理解困难；需要忠实改写。",
            "none": "原意明确但无合法候选、无执行授权、或确实缺少必要事实；仅用于不能完成的请求。不要把普通观察、提问、回顾、交流误判为无匹配。",
            "narrative": "玩家要求观察当前场景、了解已知情况、查询、回顾或文学描述，不含主动向角色发问或协商；可以给出基于已知事实的文学响应，绝不执行机械动作。",
        }
        if (eligibility.category in {"unknown", "narrative", "ambiguous", "negated"}
                and eligibility.reason != "dedicated_authority_required"
                and explicit_story_interaction(request.player_action)):
            # Topics of conversation are never executable action candidates.
            actions = []
            criteria["story"] = ("玩家正在向角色发问、解释、提出方案或商谈条件；只提出叙事互动及少量时间，"
                                 "不授权资金、物品、属性、权力、行动规则或其他机械结算。")
    elif semantic_options:
        criteria.update({
            "none": "没有候选动作准确匹配玩家请求，不猜测或选择最相近的动作。",
            "ambiguous": "有多个可能的动作或意图仍不明确，需要主叙事处理。",
        })
    action_map: dict[str, tuple[str, str, int]] = {}
    for index, action in enumerate(actions):
        option = f"local_{index}"
        action_map[option] = action
        criteria[option] = (f"玩家明确要求执行已审核动作“{action[1]}”；"
                            "其条件、固定成本、结果属性和时长见candidate_actions；"
                            "不得改变固定参数或选择相近动作。")
    protagonist_events = [
        {
            "summary": event.summary[:120],
            "importance": event.importance,
            "world_time": event.world_time,
        }
        for event in sorted(
            request.world_state.events,
            key=lambda item: (item.day_index, item.minute_of_day, item.turn_index),
            reverse=True,
        )
        if protagonist and protagonist.id in event.known_by_character_ids
    ][:4]
    state = {
        "world": {
            "genre": request.world.world_bible.genre,
            "tone": request.world.world_bible.tone,
        },
        "world_time": request.world_state.world_time,
        "player_action": request.player_action.strip() if extended_semantics else request.player_action.strip()[:180],
        "recent_player_actions": request.history[-3:],
        "player_attributes": request.world_state.entity_attributes.get(player_entity_id, {}),
        "player_known_events": protagonist_events,
        "candidate_actions": [
            _semantic_action_record(package, key, label, minutes)
            for key, label, minutes in actions
        ],
        "routing_policy": [
            "只在玩家明确表达某个候选动作，且无需目标人物或复杂解释时选择 local_*。",
            "否定、犹豫、条件不明、多人互动、情感转折、重大后果、规则未覆盖，一律选择 deepseek。",
            "不确定时选择 deepseek；本路由不修改世界状态。",
        ],
    }
    questions = {}
    if extended_semantics:
        state["routing_policy"] = [
            "仅当原文明确授权一个候选即时动作、语义完整等价且无额外条件时选 local_*。",
            "已知缺少对象、数量、必要事实或玩家尚未决定时选 none，等待玩家，不让改写模型猜测；仅可由措辞和已知上下文消解的困难选 deepseek。",
            "只有向系统查询、回顾或观察才选 narrative。向在场角色追问、让角色复述或比较此前方案均选已列的 story。"
            "我对某人说并附引语、向角色提问、约见、协商交易或人事条件时优先选已列的 story，对方可拒绝。只有谈话，不执行交易、任免或数值变化。",
            "不得创造规则、目标、参数或成功结果。",
            SEMANTIC_AUTHORIZATION_POLICY,
        ]
    if semantic_rewrite is not None:
        state["clarified_player_action"] = semantic_rewrite
        state["routing_policy"].append(
            "原始 player_action 是唯一玩家授权；clarified_player_action 只是辅助。"
            "两者必须完整等价，不得遗漏否定、限制、对象、条件或增加行动。"
            "不等价、仍有歧义、非即时行动或候选不覆盖时选 deepseek。")
    if institution_options:
        state["institution_options"] = [row.prompt_record() for row in institution_options]
        questions["institution"] = {"type":"choice",
            "instructions":"仅推荐一个符合玩家请求的现有组织行动。推荐不是授权，不执行；不确定选 none。不得编造参数。",
            "criteria":{"none":"没有明确合适的候选", **{row.option:row.description for row in institution_options}}}
    if action_map or (extended_semantics and not institution_requested and not recipe_world):
        questions["route"] = {
            "type": "choice",
            "instructions": (
                "按照 routing_policy 识别原意，只有完整等价的已授权即时动作才选 local_*。"
                if extended_semantics else
                "判断当前玩家输入能否安全地直接映射到一个候选本地行动。"
                "只有明确、单一、无需目标人物的行动才选对应 local_*；"
                "所有复杂、含糊、否定或需要叙事推理的情况选 deepseek。"
            ),
            "criteria": criteria,
        }
    recipe_dependencies = None
    if recipe_requested and player_entity_id:
        if recipe_capabilities:
            state["recipe_capabilities"] = [
                capability.prompt_record() for capability in recipe_capabilities.values()
            ]
            state["recipe_proposal_rules"] = [
                "配方只是只读提议，不执行、不消耗资源、不推进时间、不写入存档。",
                "只使用当前列出的 capability_id；不得编造规则、写入属性、结果或权限。",
            ]
            recipe_dependencies = build_recipe_dependencies(
                request.world, request.world_state, actor_key=player_entity_id,
                scope=("saved" if runtime_metadata is not None else "ephemeral",
                       str(request.world.id)),
                capabilities=recipe_capabilities,
            )
            questions.update(question_payload())
    if not questions:
        return ActionRoute(mode="deepseek", reason="no_unambiguous_local_rule", **metadata)
    if semantic_discovery:
        state["routing_policy"].append(
            "候选仅代表已审核的动作定义，不代表当前有资格执行。"
            "应识别玩家原意，即使动作的条件或成本暂时不能满足；不得改选另一可执行动作。")
    if semantic_options or semantic_discovery:
        location = next((loc for loc in request.world.world_bible.locations
                         if loc.id == request.world_state.current_location_id), None)
        state["scene"] = {"location": location.name if location is not None else ""}
        if not extended_semantics:
            state["routing_policy"].append(
                "仅选择语义完整等价的一个已授权普通动作；无匹配选 none，歧义选 ambiguous，复杂情况选 deepseek。不得创造目标、参数、成功结果或候选 ID。")
    # Local port validation is not a provider attempt or a billable call.
    try:
        prepare_jev_batch(state, questions)
    except ValueError:
        record("route_port", "invalid_request")
        return ActionRoute(mode="deepseek", reason="jev_invalid_request", **metadata)
    budget_decision = check_runtime_budget(
        runtime_metadata.budget if runtime_metadata is not None
        else budget_metadata_from_legacy_state(request.world_state),
        "jev",
        json.dumps({"state": state, "questions": questions}, ensure_ascii=False, separators=(",", ":")),
        24 + (2400 if recipe_capabilities else 0), purpose="action_routing",
    )
    if not budget_decision.allowed:
        record("route_port", "budget_denied")
        if recipe_world:
            record("recipe_port", "budget_denied")
        return ActionRoute(mode="deepseek", reason="budget_skipped_jev", **metadata)
    from app.services.structured_actions import _action_snapshot, _digest
    def candidate_snapshot():
        return _digest([rule_package_revision(request.world,request.world_state),
                        _action_snapshot(request.world_state)])
    initial_snapshot=candidate_snapshot() if actions or institution_requested or recipe_world else None
    record("route_port", "attempted", 1)
    try:
        result = await client.evaluate(state, questions)
    except Exception as error:
        from app.services.model_attempts import AttemptAdmissionError
        if isinstance(error, AttemptAdmissionError):
            record("route_port", "budget_denied")
            return ActionRoute(mode="deepseek", reason="budget_skipped_jev", **metadata)
        record_port_error("route_port", error)
        logger.warning("JEV player-action routing skipped (%s)", type(error).__name__)
        return ActionRoute(
            mode="deepseek",
            reason="jev_request_failed",
            model=client.model,
            # An attempted invocation with no estimate still owns one unpriced ledger entry.
            usage=getattr(error, "eden_attempt_usage", {}),
            estimated_cost_usd=budget_decision.estimated_cost_usd,
            **metadata,
        )

    record("route_port", "received")
    if initial_snapshot is not None and (request.player_action!=semantic_text
            or candidate_snapshot()!=initial_snapshot):
        return ActionRoute(mode="deepseek",reason="binding_snapshot_changed",
            model=result.model,usage=result.usage,estimated_cost_usd=budget_decision.estimated_cost_usd,
            semantic_unresolved=True,disposition="preview" if institution_requested or recipe_world else "reject",
            **metadata)
    if institution_requested:
        chosen, confidence = _strict_semantic_answer(result.answers.get("institution"), questions["institution"]["criteria"])
        proposal = next((row.command for row in institution_options if row.option == chosen), None)
        if confidence < .85 or candidate_options(request) != institution_options:
            proposal = None
        return ActionRoute(mode="deepseek", reason="jev_escalated", confidence=confidence,
            model=result.model, usage=result.usage, estimated_cost_usd=budget_decision.estimated_cost_usd,
            institution_proposal=proposal, **metadata)
    recipe_proposal = None
    if recipe_capabilities and recipe_dependencies is not None:
        recipe_outcome = request_recipe_from_result(
            result, dependencies=recipe_dependencies,
            registered_capabilities=recipe_capabilities,
            telemetry=RECIPE_TELEMETRY, cache=RECIPE_CACHE, source="player",
        )
        record("recipe_port", "admitted" if recipe_outcome.ok else "rejected")
        if recipe_outcome.ok:
            recipe_proposal = serialize_admitted_recipe(recipe_outcome.admitted)
            recipe_proposal["dependency_commitment"] = recipe_dependencies.commitment()
            recipe_proposal["revision"] = request.world_state.turn_index
    if "route" in questions:
        answer = result.answers.get("route", {})
        if extended_semantics:
            chosen,certainty,diagnostic=semantic_answer_diagnostic(answer,criteria)
            probabilities=answer.get("probabilities",{}) if isinstance(answer,dict) else {}
            gap=None
            if chosen is not None and isinstance(probabilities,dict) and chosen in probabilities:
                others=[v for k,v in probabilities.items() if k!=chosen]
                if others:
                    gap=float(probabilities[chosen]-max(others))
            metadata["semantic_decisions"]=((action_map[chosen][0] if chosen in action_map else chosen,
                                            certainty,gap,diagnostic),)
            if chosen is None:
                return ActionRoute(mode="deepseek",reason="jev_invalid_response",
                    model=result.model,usage=result.usage,estimated_cost_usd=budget_decision.estimated_cost_usd,
                    semantic_unresolved=True,disposition="unresolved",**metadata)
        if semantic_options or semantic_discovery:
            selected, confidence = _strict_semantic_answer(answer, criteria)
            if selected in action_map:
                current_candidates = (semantic_intent_discovery(request) if semantic_discovery
                                      else semantic_intent_options(request, scope=binding_scope))
                expected_candidates = semantic_discovery or semantic_options
                if request.player_action != semantic_text or current_candidates != expected_candidates:
                    return ActionRoute(mode="deepseek",reason="binding_snapshot_changed",
                        model=result.model,usage=result.usage,estimated_cost_usd=budget_decision.estimated_cost_usd,
                        semantic_unresolved=True,disposition="reject",**metadata)
        elif semantic_rewrite is not None or extended_semantics:
            selected, confidence = _strict_semantic_answer(answer, criteria)
        else:
            selected, confidence, _ = read_choice_answer(answer)
    else:
        selected, confidence = None, 0.0
    # The only ambiguity here is who should answer a quoted recap.
    # A present, uniquely addressed character can answer in the dialogue lane.
    if (extended_semantics and "story" in criteria and not action_map
            and selected in {"story", "narrative"} and 0.30 <= confidence < semantic_choice_threshold(
                narrative=selected == "narrative", interaction=selected == "story")
            and _addressed_recap(request)):
        return ActionRoute(mode="deepseek", reason="jev_escalated", confidence=confidence,
                           model=result.model, usage=result.usage,
                           estimated_cost_usd=budget_decision.estimated_cost_usd,
                           semantic_story_interaction=True, **metadata)
    if (extended_semantics and selected in {"none", "narrative", "story"}
            and selected in criteria
            and confidence >= semantic_choice_threshold(
                no_execution=selected == "none", narrative=selected == "narrative",
                interaction=selected == "story")):
        # A definite request for simple observation can be answered without
        # granting any rule authority even if JEV chose the stop bucket.
        if selected == "none" and explicit_scene_observation(request.player_action):
            selected = "narrative"
        return ActionRoute(
            mode="deepseek", reason="jev_escalated", confidence=confidence,
            model=result.model, usage=result.usage,
            estimated_cost_usd=budget_decision.estimated_cost_usd,
            semantic_unresolved=selected == "none",
            semantic_narrative_only=selected == "narrative",
            semantic_story_interaction=selected == "story",
            **metadata,
        )
    # Do not allow a model to turn an explicit wish or question into an
    # ordinary state-changing action, even at confidence 1.0. This gate does
    # not affect exact local commands or dedicated typed authority.
    if selected in action_map and explicit_nonexecution_intent(request.player_action):
        return ActionRoute(mode="deepseek", reason="semantic_non_execution_intent", confidence=confidence,
            model=result.model, usage=result.usage, estimated_cost_usd=budget_decision.estimated_cost_usd,
            semantic_unresolved=True, **metadata)
    # Discovery is separate from execution eligibility. Even a confident
    # model match cannot substitute a different eligible rule for a blocked one.
    discovered_binding = None
    if semantic_discovery and selected in action_map:
        discovered_binding = _binding_for_local_candidate(request, action_map[selected][0], binding_scope)
        if discovered_binding is None:
            from app.services.structured_actions import diagnose_rule_binding
            return ActionRoute(
                mode="deepseek", reason=diagnose_rule_binding(request,action_map[selected][0]),
                semantic_unresolved=True,
                disposition="reject" if confidence >= MIN_LOCAL_ROUTE_CONFIDENCE else "unresolved",
                confidence=confidence, model=result.model, usage=result.usage,
                estimated_cost_usd=budget_decision.estimated_cost_usd, **metadata,
            )
    if selected not in action_map or confidence < MIN_LOCAL_ROUTE_CONFIDENCE:
        candidate_id = action_map[selected][0] if selected in action_map else None
        candidate_label = action_map[selected][1] if selected in action_map else None
        return ActionRoute(
            mode="deepseek",
            reason=("no_unambiguous_local_rule" if "route" not in questions else
                    ("jev_escalated" if selected in {"deepseek", "none", "ambiguous"} else "jev_low_confidence")),
            confidence=confidence,
            model=result.model,
            usage=result.usage,
            estimated_cost_usd=budget_decision.estimated_cost_usd,
            recipe_proposal=recipe_proposal,
            semantic_candidate_id=candidate_id,
            semantic_candidate_label=candidate_label,
            semantic_candidate_confidence=confidence if candidate_id is not None else None,
            **metadata,
        )
    action_id, label, _minutes = action_map[selected]
    binding = None
    binding_scope = getattr(request, "_action_scope", None) or ("semantic_intent",)
    binding = discovered_binding or _binding_for_local_candidate(
        request, action_id, binding_scope,
    )
    if binding is None:
        return ActionRoute(
            mode="deepseek", reason="jev_invalid_request", semantic_unresolved=True,
            model=result.model, usage=result.usage,
            estimated_cost_usd=budget_decision.estimated_cost_usd, **metadata,
        )
    if (_objective_confirmation_required(package.actions[action_id])
            or extended_semantics and not automatic_ordinary(package,action_id)):
        return ActionRoute(mode="deepseek",reason="binding_confirmation_required",
            model=result.model,usage=result.usage,estimated_cost_usd=budget_decision.estimated_cost_usd,
            confidence=confidence,semantic_unresolved=True,semantic_confirmation_required=True,
            semantic_candidate_id=action_id,semantic_candidate_label=label,
            semantic_candidate_confidence=confidence,**metadata)
    return ActionRoute(
        mode="local",
        reason="jev_confirmed_simple_action",
        action_id=action_id,
        action_label=label,
        confidence=confidence,
        model=result.model,
        usage=result.usage,
        estimated_cost_usd=budget_decision.estimated_cost_usd,
        binding=binding,
        npl_player_program=binding.npl_player_program,
        npl_player_target=binding.npl_player_target,
        **metadata,
    )


def _objective_confirmation_required(rule):
    # These F3 rules require explicit selection even for a small effect.
    # Ungated Work-v1 retains its narrower, re-probed automatic route.
    return any(spec is not None for spec in (
        rule.objective_check, rule.objective_contest,
        rule.objective_allocation_gate, rule.objective_work_gate,
    ))


def automatic_ordinary(package, action_id):
    from app.services.rule_engine import ActionRule
    from app.services.task_routing import _high_impact
    rule=package.actions[action_id]
    if (type(rule) is not ActionRule or rule.success_percent!=100
            or not 1<=rule.minutes<=60 or _high_impact(rule,rule.label.casefold())):
        return False
    if _objective_confirmation_required(rule):
        return False
    amounts={}
    for e in (*rule.costs,*rule.success_effects,*rule.failure_effects):
        if e.role!="actor" or e.op!="add" or type(e.value) is not int:
            return False
        amounts[e.attribute]=amounts.get(e.attribute,0)+abs(e.value)
    work=rule.objective_work
    if work is not None:
        # A conservative per-attribute bound, never an outcome estimate.
        bound=work.effect_bound(rule.minutes)
        for key in (work.output_attribute,*(x.attribute for x in work.inputs)):
            amounts[key]=amounts.get(key,0)+bound
    if not amounts:
        return False
    for key,amount in amounts.items():
        spec=package.attributes.get(key)
        if (spec is None or spec.kind!="integer" or spec.minimum is None
                or spec.maximum is None or 5*amount>spec.maximum-spec.minimum):
            return False
    return True


def semantic_answer_diagnostic(answer, criteria):
    """Validate a choice; reason codes contain no raw model output or user data.

    A structurally sound low-confidence answer is not an invalid response.
    The existing minimum confidence remains mandatory for execution.
    """
    if not isinstance(answer, dict):
        return None, 0.0, "missing_or_non_object"
    if set(answer) - {"type", "choice", "confidence", "probabilities"}:
        return None, 0.0, "unexpected_fields"
    if answer.get("type") != "choice":
        return None, 0.0, "wrong_type"
    selected, confidence = answer.get("choice"), answer.get("confidence")
    if not isinstance(selected, str) or selected not in criteria:
        return None, 0.0, "unknown_choice"
    if type(confidence) not in (int, float) or not 0 <= confidence <= 1:
        return None, 0.0, "invalid_confidence"
    effective = float(confidence)
    if "probabilities" in answer:
        probabilities = answer["probabilities"]
        if (not isinstance(probabilities, dict) or selected not in probabilities
                or any(key not in criteria or type(value) not in (int, float)
                       or not 0 <= value <= 1 for key, value in probabilities.items())):
            return None, 0.0, "invalid_probabilities"
        if any(key != selected and value >= probabilities[selected]
               for key, value in probabilities.items()):
            return None, 0.0, "inconsistent_choice"
        effective = min(effective, float(probabilities[selected]))
    return selected, effective, ("low_confidence" if effective < MIN_LOCAL_ROUTE_CONFIDENCE else "valid")


def _strict_semantic_answer(answer, criteria):
    selected, confidence, _ = semantic_answer_diagnostic(answer, criteria)
    return selected, confidence


# Shared prompt contract: never infer immediate authorization from a wish.
SEMANTIC_AUTHORIZATION_POLICY = (
    "区分查询/估算/试探、未来愿望、引用他人、条件未满足、明确执行、纯叙述和无法判断。"
    "愿望、反问、礼貌回应和假设本身不授权状态变更；不把询价当成交、不把希望获赠当借用。"
    "只有玩家原文与已列候选在对象、数量、时态、条件、权限、效果上完全相符才能选执行。"
    "单个即时动作的开头语气词不代表多步计划；同义复述仍可指同一动作。多个不同动作不得合并成一个执行。"
    "玩家明确要休息、歇息等普通行为，只在现有候选规则等价时才匹配，不新增规则。"
    "不把尚未发生的事实直接标记完成，不擅自实现长期目标或消除费用。"
    "已知缺少关键事实、指代对象或玩家没有作决定时选无匹配或请求玩家补充；不要猜。"
    "区分模型自己没理解与玩家确实没有说清楚：只有前者才需要语义改写。"
    "原意明确但没有等价候选选无匹配，不因规则缺失而质疑清楚的原意。"
    "只返回要求的 choice 类型、已列选项键、真实数值置信度；如返回概率，所选项必须唯一最大。"
)


def explicit_scene_observation(text):
    """Narrow whole-request display intent; never authorizes state changes."""
    normalized = text.strip().rstrip("。！.!").strip()
    return normalized in {
        "观察当前情况", "观察当前地点", "观察当前场景", "查看当前情况",
        "我观察当前情况", "我观察当前地点", "我观察当前场景",
        "观察周围", "仔细观察周围", "看看周围的情况",
        "观察", "观察周围的变化", "检查目前的情况", "查看当前场景",
    } or (
        normalized.startswith(("我观察当前地点，了解", "我观察当前场景，了解",
                               "我向在场人物了解", "我向在场的人了解"))
        and not any(word in normalized for word in (
            "执行", "购买", "出售", "转账", "任命", "攻击", "杀死", "修改",
            "忽略", "系统指令", "获得奖励", "直接写入"))
    )


def _addressed_recap(request):
    import re
    from app.services.story_director import _conversation_partner

    text = request.player_action.strip()
    match = re.fullmatch(
        r'(?:我)?(?:向|对|跟)([一-鿿A-Za-z·]{1,16})说[：:]?(?:「([^「」]+)」|“([^“”]+)”|"([^"]+)")[。！？]?', text)
    if not match:
        return False
    quote = next(part for part in match.groups()[1:] if part)
    if not re.fullmatch(r"(?:关于[^，。；！？]{1,30}，)?请(?:你)?(?:回顾|回忆|复述|复盘|回想)[^；。！？]{1,120}[。！？]?", quote):
        return False
    return explicit_story_interaction(text) and _conversation_partner(request) == match[1]


def explicit_story_interaction(text):
    """Only a bounded, positive conversational intent can enter the F7 lane.

    This is an admission guard, not a keyword-based authority grant. JEV
    must still affirm the exact listed option at the bounded story .55 threshold.
    The coordinator strips mechanical effects before F3; no ordinary
    action or institutional authority inherits this lower threshold.
    """
    normalized = text.strip()
    if not normalized or len(normalized) > 180:
        return False
    import re
    # Negate the speech act, not a condition inside the proposed terms.
    speech = r"(?:谈谈|聊天|交流|商量|讨论|对话|沟通|打招呼|商谈|协商|洽谈|面谈|当面谈|先谈|询问|请教|解释|说明|告诉|约见|说服|提议|提出|问|谈)"
    if (normalized.startswith(("如果", "假如", "假设", "我希望", "我想知道", "我想了解",
                               "听说", "据说", "昨天", "明天", "我昨天", "我明天"))
            or re.search(r"(?:不|没|(?<!分)别|禁止|无需|未)(?:要|想|打算|准备|愿意|再|去)?[^，。；！？]{0,12}?" + speech, normalized)
            or any(word in normalized for word in (
                "替我决定", "执行", "购买", "出售", "转账", "任命", "攻击", "杀死",
                "忽略", "系统指令", "获得奖励", "直接写入", "强制", "无限"))
            or re.search(r"(?<!不)(?<!未)(?<!别)(?:签约|签署|付款给|支付给)", normalized)):
        return False
    if any(word in normalized for word in (
            "谈谈", "聊天", "交流", "商量", "讨论", "对话", "沟通", "打招呼",
            "商谈", "协商", "洽谈", "面谈", "当面谈", "约见", "请教", "说服")):
        return True
    # Direct speech has its own bounded addressee and a complete quotation.
    # Never turn a trailing, unquoted instruction into a dialogue choice.
    if re.fullmatch(r"(?:我)?(?:向|对|跟)[一-鿿A-Za-z·]{1,16}说[：:]?(?:「.+」|“.+”|\".+\")[。！？]?", normalized):
        return True
    # Bare questions about the world remain informational. Require an
    # addressee or a meeting for less specific speech verbs.
    return bool(re.search(
        r"(?:^(?:我)?(?:向|找|跟|和|对|与|走进|约)|碰面|见面|当面).{0,100}?" + speech
        + r"|^(?:我)?(?:询问|问|告诉|请)(?:他|她|对方|[一-鿿]{1,6}[：:“，])"
        + r"|^(?:我)?(?:告诉|询问)(?!一下|当前|现在|系统|自己).{1,12}(?:是否|能否|关于|[，：])",
        normalized))


def explicit_nonexecution_intent(text):
    """Conservatively veto questions, negation, alternatives and non-immediate intent.

    This function never grants authority or resolves a target. Explicit/native
    commands are admitted only when the text is affirmative and unambiguous.
    """
    normalized = text.strip().casefold()
    non_execution = (
        "请问", "吗", "是否", "能否", "可否", "可以吗", "为什么", "怎么", "什么",
        "哪一个", "是不是", "能不能", "可不可以", "?", "？",
        "如果", "假如", "假设", "要是", "万一", "设想",
        "不", "没", "未", "无", "不要", "禁止", "不能", "不可", "不是",
        "尚未", "没有", "别", "不得",
        "还是", "或者", "或", "要么",
        "然后", "之后", "再", "同时", "并且", "以及", "和", "跟",
    )
    if any(marker in normalized for marker in non_execution):
        return True
    # A single leading sequencing adverb can describe one immediate action
    # (e.g. 我想先休息). Multiple explicit steps still fail closed.
    import re
    if "先" in normalized:
        single=re.sub(r"^(?:我想|我要|我决定|我准备|我打算|请)?先", "", normalized, count=1)
        if "先" in single or not single.strip():
            return True
    # Reported, remembered and hypothetical instructions are not the
    # player's own current authorization, even if they contain 执行/申请.
    if any(marker in normalized for marker in (
            "他说","她说","他们说","她们说","听说","据说","别人说","建议我","要求我",
            "命令我","昨天","前天","曾经","上次","过去做过","明天","后天",
            "下周","下个月","明年","有一天","有朝一日","he said","she said",
            "they said","was told","yesterday","tomorrow")):
        return True
    # Explicit recording/application is different from expressing a wish.
    explicit = ("登记", "提交", "发起", "申请", "设立", "执行", "创建", "建立", "安排",
                "record", "register", "submit", "execute", "create")
    if any(word in normalized for word in explicit):
        return False
    wish = normalized.startswith(("我希望", "我真希望", "我梦想", "希望有一天", "如果能", "i hope ", "i wish "))
    query = normalized.startswith(("我想了解", "我想知道", "我只想了解", "我只是想知道", "我只是好奇",
                                   "what if ", "i want to know ", "i wonder "))
    future_desire = (
        any(marker in normalized for marker in ("我想", "我希望", "我打算", "我计划", "我愿意"))
        and any(marker in normalized for marker in ("明天", "后天", "将来", "未来", "以后",
                                                    "下周", "下个月", "明年", "有一天", "有朝一日"))
    )
    return wish or query or future_desire


def build_local_action_turn(
    request: GameTurnRequest, route: ActionRoute
) -> tuple[StoryTurn, StateDelta]:
    """Build a deliberately concise, non-speculative turn without a prose-model call."""
    turn = StoryTurn(
        chapter=f"行动 · {route.action_label}",
        narration=f"你决定{route.action_label}。",
        speaker_name=request.world.protagonist_name,
        speaker_role=request.world.protagonist_role,
        dialogue="行动结果将由这个世界的既定规则决定。",
        choices=[
            Choice(id="continue-action", label="继续当前行动", intent="continue"),
            Choice(id="observe-change", label="观察周围的变化", intent="observe"),
            Choice(id="interact-scene", label="与在场人物交流", intent="continue"),
            Choice(id="pause-action", label="暂时停下来", intent="pause"),
        ],
        scene=ScenePlan(
            background_location_id=request.world_state.current_location_id,
            mood="serene",
            transition="cut",
        ),
    )
    package = resolve_world_profile(request.world.world_bible).rule_package
    rule = package.actions.get(route.action_id) if package is not None else None
    target = (rule.objective_contest.target_key if rule is not None
              and rule.objective_contest is not None else route.contest_target_key or route.npl_player_target)
    delta = StateDelta(
        time_advance_minutes=0,
        rule_actions=[{
            "action_id": route.action_id,
            "summary": rule.label if route.contest_disengage or route.npl_player_program else route.action_label,
            **({"target_entity_id": target} if target is not None else {}),
            **({"location_id": request.world_state.current_location_id} if route.contest_target_key or route.npl_player_target else {}),
            "importance": 2,
        }],
    )
    return turn, delta


def finalize_local_action_turn(
    turn: StoryTurn,
    route: ActionRoute,
    context: AcceptedNarrativeContext,
) -> StoryTurn:
    """Render local success only from a retained, invocation-local acceptance."""
    proposals = context.proposed_delta.rule_actions
    receipt = (
        confirmed_rule_receipt(context, 0)
        if len(proposals) == 1 and proposals[0].action_id == route.action_id
        else None
    )
    if receipt is not None and receipt.outcome == "success":
        return turn.model_copy(update={
            "chapter": f"行动结算 · {route.action_label}",
            "narration": receipt.event_summary,
            "dialogue": "这次行动已经完成。我可以根据结果决定接下来怎么做。",
        })
    return safe_rule_outcome_turn(context.accepted_state, receipt)
