"""F4-A application-level candidate turn execution.

No persistence, HTTP errors, request identity or database lifecycle ownership.
The caller supplies the existing route policy and (for saved turns) captured
runtime metadata. Only StateTransitionService accepts world facts.
"""
from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import asdict, dataclass, field, replace
from typing import Literal

from app.compat.legacy_runtime import (
    project_runtime_metadata_to_legacy_state, runtime_metadata_from_legacy_state,
)
from app.domain.runtime import SessionRuntimeMetadata
from app.domain.actions import ResourceGrantPayload, ExternalPairPayload
from app.schemas import (CacheMetrics, Choice, GameTurnRequest, StateDelta, StoryTurn, WorldState,
                         NplCompositionObservation, NplWaitObservation)
from app.services.budget_manager import prepare_budget_state, prepare_runtime_budget
from app.services.decision_router import (
    ActionRoute, build_local_action_turn, finalize_local_action_turn, _explicit_recipe_request,
    rule_package_revision,
)
from app.services.narrative_consistency import (
    AcceptedNarrativeContext, newly_accepted_event_ids, reconcile_story_turn, reconcile_market_readback,
    reconcile_shared_opportunity_result, reconcile_shared_opportunity_expiry,
    reconcile_director_opening, reconcile_director_grant, reconcile_director_pair,
)
from app.services.scene_director import normalize_scene_plan
from app.services.state_transition import (
    CURRENT_WORLD_STATE_SCHEMA_VERSION, StateTransitionService, migrate_world_state, GradedAuditCapture, ContestAuditCapture,
)
from app.services.story_patterns import StoryPattern, detect_story_patterns
from app.services.director_opportunities import ranked_opportunity_candidates, select_opportunity, select_jev_opportunity
from app.services.jev_port import JevDecisionPort
from app.services.opportunity_rules import (
    CONFIG, claim_available, config_for, definitions, is_opportunity_rule, match_opportunity_rule,
    decline_available, decline_rule_for, opportunity_rule_available,
)
from app.services.world_profile import resolve_world_profile
from app.services.event_dispatcher import EventDispatcher
from app.services.story_director import StoryCompletionMetrics
from app.services.creative_pair_proposals import resolve_creative_pair
from app.services.task_routing import RouteMode, classify_player_task
from app.services.rule_engine import GradedActionRule, DirectedContestActionRule
from app.services.structured_actions import semantic_intent_options
from app.services.semantic_repair import runtime_semantics_enabled
from app.services.urc_institution import planning_request as institution_planning_request
from app.services.routing_telemetry import record
from app.services.usage_tracking import append_model_usage, append_runtime_usage

# Existing async adapter signatures are intentionally preserved. Formal
# provider ports and escalation contracts belong to later F4 slices.
StoryCall = Callable[..., Awaitable[tuple[StoryTurn, StateDelta, str, CacheMetrics]]]
RouteCall = Callable[..., Awaitable[ActionRoute]]
SocialCall = Callable[..., Awaitable[tuple[WorldState, list[str]]]]


@dataclass(frozen=True)
class CandidateTurn:
    turn: StoryTurn
    world_state: WorldState
    state_warnings: list[str]
    model: str
    cache: CacheMetrics
    runtime_metadata: SessionRuntimeMetadata | None
    route_decision: ActionRoute | None = None
    final_route: RouteMode = "deepseek"
    story_patterns: tuple[StoryPattern, ...] = ()
    graded_audits: tuple[GradedAuditCapture, ...] = field(default=(), repr=False)
    contest_audits: tuple[ContestAuditCapture, ...] = field(default=(), repr=False)
    composition_audits: tuple = field(default=(), repr=False)
    npl_composition_observations: tuple[NplCompositionObservation, ...] = ()
    # A semantic clarification/observation is a response, not a committed game turn.
    semantic_read_only: bool = False


def _route_usage(route):
    if route.semantic_attempts:
        return route.semantic_attempts
    if route.usage is not None or route.estimated_cost_usd is not None:
        return (("jev", route.model, route.usage, route.estimated_cost_usd),)
    return ()


def _observe_n08_attempt(plan, before, result):
    """Consume exact detached executor outcome without accepting a wait as history."""
    boundary = result.boundary
    if result.status == "waiting":
        if (boundary is None or result.state != before or result.receipt_ids
                or result.director_steps):
            raise TurnRejected("primary_rejected")
        # Active root and nested scope/audience were checked by the compiler.
        # A boundary can name a nested program; root identity stays separate.
        try:
            waiting = NplWaitObservation(**asdict(boundary))
        except (ValueError, TypeError):
            raise TurnRejected("primary_rejected") from None
    else:
        if boundary is not None:
            raise TurnRejected("primary_rejected")
        waiting = None
    return NplCompositionObservation(program_id=plan.program.program_id,
                                     status=result.status, boundary=waiting)


class TurnRejected(Exception):
    """A whole-turn acceptance or final revision fence rejected the candidate."""

    def __init__(self, reason: Literal["primary_rejected", "revision_mismatch"]):
        self.reason = reason
        super().__init__(reason)


def _npl_waiting_schedule_fire_sources(
    world, state, completed_instance_ids: frozenset[str] = frozenset(),
) -> frozenset[str]:
    """Keep N05 FIRE stages owned by still-waiting N10 cursors out of the generic queue.

    A due process can be deferred because another process on the same F7 thread
    already consumed this turn's N10 attempt. Its exact N05 schedule must remain
    pending for that cursor's later N10 turn, not be fired by the unrelated
    general N05 queue in the meantime. Processes whose N10 patch completed their
    cursor in this turn no longer own a pending schedule continuation.
    """
    waiting = tuple(
        instance for instance in state.npl_program_instances
        if instance.id not in completed_instance_ids
        and instance.status == "active"
        and instance.execution_status == "active"
        and instance.wait_boundary is not None
    )
    if not waiting:
        return frozenset()

    from app.services import npl_dsl_compiler as compiler

    compiled = {row.program_id: row for row in compiler.compile_world_programs(world)}
    reserved: set[str] = set()

    def collect(program_id: str, visited: set[str]) -> None:
        if program_id in visited:
            return
        visited.add(program_id)
        program = compiled.get(program_id)
        if program is None:
            return
        for dependency in program.dependencies:
            if (dependency.family == "scheduling"
                    and dependency.operation in {"schedule", "condition_watch"}):
                reserved.add(dependency.source_key)
        for nested_id, _fingerprint in program.nested_dependencies:
            collect(nested_id, visited)

    for instance in waiting:
        collect(instance.program_id, set())
    return frozenset(reserved)


def _explicit_graded_intent(request: GameTurnRequest) -> bool:
    """Only exact, low-risk, opt-in graded labels enter ephemeral local routing.

    Even an unaffordable or hard-gated attempt must reach the same local
    authority as a saved turn; never let a model reinterpret its outcome.
    Other legacy ephemeral free text retains the original story route.
    """
    eligibility = classify_player_task(request)
    candidate = eligibility.candidate
    if (eligibility.route != "local" or candidate is None
            or request.player_action.strip() != candidate.label.strip()):
        return False
    package = resolve_world_profile(request.world.world_bible).rule_package
    return package is not None and isinstance(package.actions.get(candidate.action_id), GradedActionRule)


def _story_director_request(request: GameTurnRequest, promotion_rule_id: str | None) -> GameTurnRequest:
    """Hide the F5-only promotion rule from ordinary StoryDirector candidates.

    This is a detached prompt projection only. The canonical WorldDefinition
    remains intact for F2/F3 and the separately validated structured F5 route.
    """
    if not promotion_rule_id:
        return request
    mechanics = request.world.world_bible.mechanics
    actions = mechanics.get("actions")
    if not isinstance(actions, dict) or promotion_rule_id not in actions:
        return request
    filtered_actions = dict(actions)
    filtered_actions.pop(promotion_rule_id, None)
    filtered_mechanics = dict(mechanics)
    filtered_mechanics["actions"] = filtered_actions
    filtered_bible = request.world.world_bible.model_copy(update={"mechanics": filtered_mechanics})
    filtered_world = request.world.model_copy(update={"world_bible": filtered_bible})
    from app.services.prompt_builder import director_preflight_ids
    projection = request.model_copy(update={"world": filtered_world})
    projection._director_preflight_ids = director_preflight_ids(
        request.world, request.world_state) & frozenset(filtered_actions)
    return projection


def _interaction_only_delta(request: GameTurnRequest, proposed: StateDelta) -> StateDelta:
    """Conversation proposals have no authority over mechanical actions.

    Reuse F3 for location, participants, knowledge and event validation.
    Retain only ordinary player-present events without inventory/flag claims;
    never copy a model's rule action, movement, assets, plans or attributes.
    """
    actor = next((c for c in request.world.world_bible.characters
                  if c.name == request.world.protagonist_name), None)
    events = []
    if actor is not None:
        events = [e for e in proposed.events
                  if actor.id in e.participant_character_ids
                  and e.location_id == request.world_state.current_location_id
                  and not e.inventory_effects and not e.flag_effects][:2]
    return StateDelta(time_advance_minutes=min(15, proposed.time_advance_minutes), events=events)


def _revalidate_native_action_binding(request, current_state, binding, original_text):
    from app.services.decision_router import native_action_binding_for_command
    from app.services.native_intent import resolve_bound_native_intent
    from hashlib import sha256
    if (binding.source_entry != "native_intent" or binding.selection is not None
            or binding.native_command != request.player_action
            or binding.permission_preflight != "allowed"
            or binding.missing_fields
            or binding.scope != tuple(getattr(request, "_action_scope", None) or ())
            or binding.rule_revision != rule_package_revision(request.world, current_state)
            or binding.actor_entity_id != next((c.id for c in request.world.world_bible.characters
                                                if c.name == request.world.protagonist_name), None)
            or binding.source_text_fingerprint != sha256(original_text.encode("utf-8")).hexdigest()):
        raise TurnRejected("primary_rejected") from None
    command = resolve_bound_native_intent(request.world, current_state, original_text)
    if command != binding.native_command:
        raise TurnRejected("primary_rejected") from None
    expected = native_action_binding_for_command(
        request.world, current_state, original_text, command, scope=binding.scope)
    if expected != binding:
        raise TurnRejected("primary_rejected") from None


def _revalidate_action_binding(request, current_state, route, contest_review, *, submitted_selection=False):
    binding = route.binding
    if binding is None:
        return
    if (binding.permission_preflight != "allowed" or binding.missing_fields
            or binding.selection is None
            or binding.candidate_fingerprint != binding.selection.option_id
            or binding.capability_id != route.action_id
            or not binding.scope
            or (binding.actor_entity_id is not None and binding.actor_entity_id !=
                next((c.id for c in request.world.world_bible.characters
                      if c.name == request.world.protagonist_name), None))
            or tuple(getattr(request, "_action_scope", None) or ()) != binding.scope):
        raise TurnRejected("primary_rejected") from None
    package = resolve_world_profile(request.world.world_bible).rule_package
    if package is None or binding.rule_revision != rule_package_revision(request.world, current_state):
        raise TurnRejected("primary_rejected") from None
    from app.services.structured_actions import resolve_selection
    # An explicit confirmation of a reviewed directed contest carries the
    # same original F8 selection and review as its ordinary UI button.
    review = (contest_review if route.contest_target_key or binding.source_entry=="structured_ui"
              or (submitted_selection and binding.source_entry=="natural_language") else None)
    try:
        verified = resolve_selection(
            request.world, current_state, binding.selection, binding.scope,
            contest_review=review, source_entry=binding.source_entry,
        )
    except (ValueError, TypeError, KeyError, StopIteration, IndexError):
        raise TurnRejected("primary_rejected") from None
    if (verified is None or verified.binding != binding
            or verified.action_id != route.action_id
            or verified.action_label != route.action_label
            or verified.contest_target_key != route.contest_target_key
            or verified.contest_disengage != route.contest_disengage
            or verified.npl_player_program != route.npl_player_program
            or verified.npl_player_target != route.npl_player_target):
        raise TurnRejected("primary_rejected") from None


async def coordinate_turn(
    request: GameTurnRequest,
    *,
    direct_story: StoryCall,
    run_social: SocialCall,
    route_player: RouteCall | None = None,
    runtime_metadata: SessionRuntimeMetadata | None = None,
    ephemeral_semantic_route: RouteCall | None = None,
    director_port: JevDecisionPort | None = None,
    recipe_port: JevDecisionPort | None = None,
    structured_route: ActionRoute | None = None,
    replay_scope: tuple[str, str] | None = None,
    contest_review=None,
    world_review=None,
) -> CandidateTurn:
    """Execute one detached candidate; returning it does not commit a save.

    The ephemeral compatibility path owns legacy usage projections and calls
    StoryDirector directly except for the admitted 01C semantic candidate pool. Saved turns own a detached typed ledger and retain
    the existing player route. Both share the authoritative acceptance and
    final narrative pipeline. Adapter exceptions propagate to the caller.
    """
    if (route_player is None) != (runtime_metadata is None):
        raise ValueError("Saved turn routing and runtime metadata must be supplied together")
    if runtime_metadata is not None and ephemeral_semantic_route is not None:
        raise ValueError("Ephemeral semantic routing cannot use a saved runtime ledger")

    # Capture the validated caller preference, then remove it from the model-facing
    # request. Neither player prose, model output nor history can set this gate.
    director_preference = request.director_preference
    current_state = request.world_state
    # Saved snapshots are migrated on load; ephemeral legacy input must use
    # the same canonical snapshot before prompts, receipts and F3 comparisons.
    if current_state.schema_version < CURRENT_WORLD_STATE_SCHEMA_VERSION:
        try:
            current_state, _ = migrate_world_state(request.world, current_state)
        except (ValueError, TypeError):
            raise TurnRejected("primary_rejected") from None
    from app.services.npl3_spawn import project_world
    try:
        request=request.model_copy(update={"world":project_world(request.world,current_state)})
    except (ValueError,TypeError,KeyError):
        raise TurnRejected("primary_rejected") from None
    from app.services.ure_cohort_initialization import read_cohort_record, validate_cohort_snapshot
    try:
        validate_cohort_snapshot(request.world, current_state)
        cohort_record = read_cohort_record(request.world)
    except (ValueError, TypeError, KeyError):
        raise TurnRejected("primary_rejected") from None
    cohort_promotion_rule_id = (
        cohort_record.plan.promotion_rule_id if cohort_record is not None else None
    )
    if (structured_route is None and cohort_promotion_rule_id is not None
            and not request.player_action.strip().startswith("机制 ")):
        # Reject ordinary text before F8/JEV routing or StoryDirector. A reviewed
        # F5 option arrives only as the server-recomputed structured_route above.
        from app.services.task_routing import classify_player_task
        eligibility = classify_player_task(request.model_copy(update={"world_state": current_state}))
        if (eligibility.reason == "dedicated_authority_required"
                or (eligibility.candidate is not None
                    and eligibility.candidate.action_id == cohort_promotion_rule_id)):
            raise TurnRejected("primary_rejected") from None
    runtime = None
    if runtime_metadata is None:
        current_state = prepare_budget_state(current_state)
    else:
        runtime = prepare_runtime_budget(runtime_metadata, current_state.turn_index)
        current_state = project_runtime_metadata_to_legacy_state(current_state, runtime)
    action_scope = getattr(request, "_action_scope", None) or tuple(replay_scope or ("semantic_intent",))
    request = request.model_copy(update={"world_state": current_state, "director_preference": None})
    request._action_scope = action_scope
    turn_index = current_state.turn_index + 1

    from app.services.npl3_life import dead, revival_command
    if dead(request.world,current_state) and (structured_route is not None or not revival_command(request.world,current_state,request.player_action)):
        raise TurnRejected("primary_rejected")
    from app.services.npl3_mechanism import definitions as mechanism_definitions, notices as mechanism_notices
    # Read-only reviewed action lookup; confirm a unique scoped F8 option.
    from app.services.jse_discovery import requested as discovery_requested, discover, preview, diagnose_request
    if structured_route is None and discovery_requested(request.player_action):
        options=discover(request.world,current_state,request.player_action,
            scope=request._action_scope,contest_review=contest_review or world_review)
        option=options[0] if len(options)==1 else None
        turn=preview(request.world,options)
        reason,required="local_read_only",()
        disposition="confirm"
        if len(options)>1:
            reason,required="no_unambiguous_local_rule",("action","target")
            disposition="need_input"
            turn=turn.model_copy(update={"dialogue":"存在多个匹配行动；请指定更精确的规则名称及对象，再确认。"})
        elif option is None:
            reason,required=diagnose_request(request)
            disposition="need_input" if required else ("unavailable" if reason in {
                "binding_configuration_unavailable","binding_consumer_unavailable"} else "reject")
            messages={
                "binding_configuration_unavailable":"当前世界没有可用的审核规则配置。",
                "binding_rule_not_found":"没有找到名称完全一致的已审核规则。",
                "binding_consumer_unavailable":"该配置没有可用的本地执行入口。",
                "binding_missing_argument":"请指定行动所需的对象。",
                "binding_target_unavailable":"指定对象未能唯一绑定到当前可用行动。",
                "binding_invalid_argument":"指定时长、数量或单位不符合该审核规则，请核对。",
                "binding_permission_or_ability_required":"当前角色的能力、权限或空间要求未满足。",
                "binding_condition_failed":"当前行动的前置条件尚未满足。",
                "binding_insufficient_resource":"当前角色的资源不足以支付行动成本。",
                "binding_preflight_failed":"该行动未通过当前执行预检。",
            }
            turn=turn.model_copy(update={"dialogue":messages.get(reason,"请明确规则名称或对象后重试。")})
        route=ActionRoute(mode="deepseek",reason=reason,model="local-rule-engine",
            semantic_unresolved=True,disposition=disposition,required_arguments=required,
            semantic_confirmation_required=option is not None,semantic_confirmation_option=option,
            semantic_candidate_id=option.selection.action_id if option else None,
            semantic_candidate_label=option.label if option else None)
        turn=turn.model_copy(update={"story_result":StateTransitionService.project_story_result(request.world,current_state)})
        turn=normalize_scene_plan(request.world,current_state,turn)
        record("reason_code",route.reason_code)
        record("disposition",route.disposition)
        record("provider_attempted","not_attempted")
        record("execution_status","read_only")
        record("final_route","local")
        return CandidateTurn(turn,current_state,[],"local-rule-engine",CacheMetrics(),runtime,
            route_decision=route,final_route="local",semantic_read_only=True)
    # Bind a named mechanism before entering the existing NPL command branch.
    if structured_route is None and not request.player_action.strip().startswith("机制 "):
        from app.services.jse_native_binding import resolve_mechanism
        from app.services.decision_router import native_action_binding_for_command
        original=request.player_action
        command=resolve_mechanism(request.world,current_state,original)
        if command is not None:
            binding=native_action_binding_for_command(request.world,current_state,original,command,
                scope=request._action_scope)
            if binding is None:
                raise TurnRejected("primary_rejected") from None
            request=request.model_copy(update={"player_action":command})
            request._action_scope=binding.scope
            _revalidate_native_action_binding(request,current_state,binding,original)
            record("native_intent","bound")
    # Explicit auto-action commands are player opt-in for one real turn, not
    # a background clock or an extra action layered on ordinary player intent.
    submitted_structured_route = structured_route
    automation_key=None
    if structured_route is None and request.player_action.strip().startswith("机制 "):
        from app.services.npl3_mechanism import parse_command,configs
        from app.services.npl3_automation import select
        command=parse_command(request.player_action)
        try:
            if command is not None and command[1]=="使用":
                item=configs(request.world,current_state).get(command[0])
                if item is not None and item[1].authority=="automation":
                    automation_key=command[0]
                    # Use the same option namespace as binding revalidation.
                    # Replay/settlement identity is a separate namespace.
                    structured_route=select(request.world,current_state,automation_key,action_scope)
                    request=request.model_copy(update={"player_action":structured_route.action_label})
        except (ValueError,TypeError,KeyError,StopIteration):
            raise TurnRejected("primary_rejected") from None
    # Exact reserved namespace: malformed configuration must never fall
    # through to narrative/model execution.
    if structured_route is None and request.player_action.strip().startswith("机制 "):
        from app.services.npl3_mechanism import parse_command as parse_mechanism_command, control
        view_command=parse_mechanism_command(request.player_action)
        if view_command is not None and view_command[1]=="查看":
            try:
                _, view=control(request.world,current_state,view_command[0],"查看")
            except (ValueError,TypeError,KeyError,StopIteration):
                raise TurnRejected("primary_rejected") from None
            turn=StoryTurn(chapter="自定义机制",narration=view,speaker_name=request.world.protagonist_name,
                speaker_role=request.world.protagonist_role,dialogue="机制信息已核实。",choices=[])
            turn=turn.model_copy(update={"story_result":StateTransitionService.project_story_result(request.world,current_state)})
            turn=normalize_scene_plan(request.world,current_state,turn)
            route=ActionRoute(mode="local",reason="local_read_only",model="local-rule-engine",
                action_label=request.player_action,disposition="display")
            record("reason_code",route.reason_code)
            record("disposition","display")
            record("execution_status","read_only")
            record("final_route","local")
            return CandidateTurn(turn,current_state,[],"local-rule-engine",CacheMetrics(),runtime,
                route_decision=route,final_route="local",semantic_read_only=True)
        state, view = StateTransitionService.apply_npl3_command(
            request.world, current_state, request.player_action,
            scope=replay_scope or ("ephemeral", "ephemeral"))
        if view is None:
            raise TurnRejected("primary_rejected")
        if runtime is not None:
            state = project_runtime_metadata_to_legacy_state(state, runtime)
        turn = StoryTurn(chapter="自定义机制", narration="\n".join([view, *mechanism_notices(request.world, state)]),
                         speaker_name=request.world.protagonist_name,
                         speaker_role=request.world.protagonist_role, dialogue="机制状态已核实。", choices=[])
        from app.services.world_integration import reconcile_local_command
        state, command_warnings = reconcile_local_command(request.world,current_state,state)
        turn = turn.model_copy(update={"story_result": StateTransitionService.project_story_result(request.world, state)})
        turn = normalize_scene_plan(request.world, state, turn)
        record("selected_route", "local")
        record("primary_acceptance", "accepted")
        record("final_route", "local")
        record("candidate", "ready")
        return CandidateTurn(turn, state, command_warnings, "local-rule-engine", CacheMetrics(), runtime, final_route="local")

    # Bind explicit native aliases to their current menu entry, save scope and
    # exact command consumer before entering the existing domain handler.
    reviewed_alias_route = None
    native_original_action = request.player_action
    if structured_route is None:
        from app.services.native_intent import (
            resolve_bound_native_intent, resolve_reviewed_ordinary_intent, resolve_exact_reviewed_duration,
        )
        command_alias=resolve_bound_native_intent(request.world,current_state,native_original_action)
        if command_alias is not None:
            from app.services.decision_router import native_action_binding_for_command
            native_binding = native_action_binding_for_command(
                request.world, current_state, native_original_action, command_alias,
                scope=request._action_scope,
            )
            if native_binding is None:
                raise TurnRejected("primary_rejected") from None
            request=request.model_copy(update={"player_action":command_alias})
            request._action_scope = native_binding.scope
            _revalidate_native_action_binding(request, current_state, native_binding, native_original_action)
            record("native_intent","bound")
        else:
            label=(resolve_reviewed_ordinary_intent(
                request.world,current_state,native_original_action,scope=request._action_scope)
                or resolve_exact_reviewed_duration(
                    request.world,current_state,native_original_action,scope=request._action_scope))
            if label is not None:
                from app.services.task_routing import classify_player_task
                from app.services.structured_actions import _action_options, resolve_selection
                canonical=request.model_copy(update={"player_action":label})
                eligibility=classify_player_task(canonical)
                if eligibility.route=="local" and eligibility.candidate is not None:
                    options=_action_options(
                        request.world,current_state,request._action_scope,
                        rule_keys={eligibility.candidate.action_id},
                        include_cohort_promotions=False,catalogue=True)
                    selected=next((o for o in options
                                   if o.selection.action_id==eligibility.candidate.action_id
                                   and o.target is None and o.label==label),None)
                    reviewed_alias_route=(resolve_selection(
                        request.world,current_state,selected.selection,request._action_scope,
                        source_entry="native_intent") if selected is not None else None)
                    if reviewed_alias_route is None:
                        raise TurnRejected("primary_rejected") from None
                    request=canonical
                    request._action_scope = action_scope
                    record("native_intent","bound")
    # A failed explicit JSE parameter form must never become a nearby ordinary
    # action or a story proposal. Keep exact reviewed rule labels valid.
    if structured_route is None and reviewed_alias_route is None and request.player_action==native_original_action:
        from app.services.jse_native_binding import reserved_input
        from app.services.native_intent import split_duration, _norm, duration_form_requested
        package=resolve_world_profile(request.world.world_bible).rule_package
        exact_label=package is not None and any(_norm(rule.label)==_norm(native_original_action)
                                                for rule in package.actions.values())
        if not exact_label and (reserved_input(native_original_action) or split_duration(native_original_action) is not None
                or duration_form_requested(request.world,native_original_action)):
            route=ActionRoute(mode="deepseek",reason="native_parameters_unbound",
                model="local-rule-engine",semantic_unresolved=True,disposition="need_input")
            turn=StoryTurn(chapter="行动待明确",
                narration="无法将原文中的对象、数量、单位或时间准确绑定到当前已审核行动，本次没有执行。",
                speaker_name=request.world.protagonist_name,speaker_role=request.world.protagonist_role,
                dialogue="请核对当前可用行动及完整参数，不会自动改选其他行动。",choices=[])
            turn=turn.model_copy(update={"story_result":StateTransitionService.project_story_result(request.world,current_state)})
            turn=normalize_scene_plan(request.world,current_state,turn)
            record("reason_code",route.reason_code)
            record("disposition","need_input")
            record("provider_attempted","not_attempted")
            record("execution_status","read_only")
            record("final_route","local")
            return CandidateTurn(turn,current_state,[],"local-rule-engine",CacheMetrics(),runtime,
                route_decision=route,final_route="local",semantic_read_only=True)
    from app.services.oae_management import parse_command, render_view, command_choices, visible_shift_notices
    if structured_route is None and (request.player_action.strip()=="组织权限" or request.player_action.strip().startswith("组织权限 ")):
        baseline=StateTransitionService.apply_with_outcome(request.world,current_state,
            StateDelta(time_advance_minutes=0),turn_index,player_action=request.player_action,
            replay_scope=replay_scope)
        if baseline.status!="accepted":
            raise TurnRejected("primary_rejected")
        state,event=StateTransitionService.apply_oae2_authority(request.world,current_state,baseline.state,
            player_action=request.player_action)
        if event is None:
            raise TurnRejected("primary_rejected")
        if runtime is not None:
            state=project_runtime_metadata_to_legacy_state(state,runtime)
        turn=StoryTurn(chapter="组织权限",narration=event.summary,
            speaker_name=request.world.protagonist_name,speaker_role=request.world.protagonist_role,
            dialogue="组织授权已结算。",choices=command_choices(request.world,state))
        from app.services.world_integration import reconcile_local_command
        state, command_warnings = reconcile_local_command(request.world,current_state,state)
        turn=turn.model_copy(update={"story_result":StateTransitionService.project_story_result(request.world,state)})
        turn=normalize_scene_plan(request.world,state,turn)
        return CandidateTurn(turn,state,command_warnings,"local-rule-engine",CacheMetrics(),runtime,final_route="local")
    if structured_route is None and request.player_action.strip()=="权益 查看":
        # A direct or menu-bound view is a read, not a zero-minute F3 turn.
        from app.services.urs_governance import player_view
        from app.services.urs_transactions import player_choices as rights_choices
        lines=player_view(request.world,current_state)
        turn=StoryTurn(chapter="权益",
            narration="\n".join(lines) if lines else "当前没有直接持有的权益。",
            speaker_name=request.world.protagonist_name,speaker_role=request.world.protagonist_role,
            dialogue="权益信息已核实。",choices=command_choices(request.world,current_state)+rights_choices(request.world,current_state))
        turn=turn.model_copy(update={"story_result": StateTransitionService.project_story_result(request.world,current_state)})
        turn=normalize_scene_plan(request.world,current_state,turn)
        route=ActionRoute(mode="local",reason="local_read_only",
            action_label="权益 查看",model="local-rule-engine",disposition="display")
        record("selected_route","local")
        record("reason_code",route.reason_code)
        record("disposition","display")
        record("provider_attempted","not_attempted")
        record("primary_acceptance","not_applicable",0)
        record("execution_status","read_only")
        record("final_route","local")
        record("candidate","ready")
        return CandidateTurn(turn,current_state,[],"local-rule-engine",CacheMetrics(),runtime,
            route_decision=route,final_route="local",semantic_read_only=True)
    if structured_route is None and (request.player_action.strip()=="权益" or request.player_action.strip().startswith("权益 ")):
        baseline=StateTransitionService.apply_with_outcome(request.world,current_state,
            StateDelta(time_advance_minutes=0),turn_index,player_action=request.player_action,
            replay_scope=replay_scope)
        if baseline.status!="accepted":
            raise TurnRejected("primary_rejected")
        state,event=StateTransitionService.apply_urs_rights(request.world,current_state,baseline.state,
            player_action=request.player_action)
        if event is None:
            raise TurnRejected("primary_rejected")
        narration=event.summary
        if runtime is not None:
            state=project_runtime_metadata_to_legacy_state(state,runtime)
        from app.services.urs_transactions import player_choices as rights_choices
        turn=StoryTurn(chapter="权益",narration=narration,
            speaker_name=request.world.protagonist_name,speaker_role=request.world.protagonist_role,
            dialogue="权益事项已处理。",choices=command_choices(request.world,state)+rights_choices(request.world,state))
        from app.services.world_integration import reconcile_local_command
        state, command_warnings = reconcile_local_command(request.world,current_state,state)
        turn=turn.model_copy(update={"story_result":StateTransitionService.project_story_result(request.world,state)})
        from app.services.organization_briefing import briefing_notices
        turn, extra = briefing_notices(request.world,current_state,state,turn,
                                       request.player_action,False,turn.choices)
        if extra:
            turn=turn.model_copy(update={"narration":"\n\n".join([turn.narration,*extra])})
        turn=normalize_scene_plan(request.world,state,turn)
        return CandidateTurn(turn,state,command_warnings,"local-rule-engine",CacheMetrics(),runtime,final_route="local")
    if structured_route is None and (request.player_action.strip()=="组织治理" or request.player_action.strip().startswith("组织治理 ")): 
        baseline=StateTransitionService.apply_with_outcome(request.world,current_state,
            StateDelta(time_advance_minutes=0),turn_index,player_action=request.player_action,
            replay_scope=replay_scope)
        if baseline.status!="accepted":
            raise TurnRejected("primary_rejected")
        state,event=StateTransitionService.apply_oae2_governance(request.world,current_state,baseline.state,
            player_action=request.player_action,scope=replay_scope or ("ephemeral","ephemeral"))
        if event is None:
            raise TurnRejected("primary_rejected")
        if runtime is not None:
            state=project_runtime_metadata_to_legacy_state(state,runtime)
        turn=StoryTurn(chapter="组织治理",narration=event.summary,
            speaker_name=request.world.protagonist_name,speaker_role=request.world.protagonist_role,
            dialogue="治理行动已结算。",choices=command_choices(request.world,state))
        from app.services.world_integration import reconcile_local_command
        state, command_warnings = reconcile_local_command(request.world,current_state,state)
        turn=turn.model_copy(update={"story_result":StateTransitionService.project_story_result(request.world,state)})
        turn=normalize_scene_plan(request.world,state,turn)
        return CandidateTurn(turn,state,command_warnings,"local-rule-engine",CacheMetrics(),runtime,final_route="local")
    if structured_route is None and (request.player_action.strip()=="组织关系" or request.player_action.strip().startswith("组织关系 ")):
        baseline=StateTransitionService.apply_with_outcome(request.world,current_state,
            StateDelta(time_advance_minutes=0),turn_index,player_action=request.player_action,
            replay_scope=replay_scope)
        if baseline.status!="accepted":
            raise TurnRejected("primary_rejected")
        state,event=StateTransitionService.apply_oae2_membership(request.world,current_state,baseline.state,
            player_action=request.player_action)
        if event is None:
            raise TurnRejected("primary_rejected")
        if runtime is not None:
            state=project_runtime_metadata_to_legacy_state(state,runtime)
        turn=StoryTurn(chapter="组织关系",narration=event.summary,
            speaker_name=request.world.protagonist_name,speaker_role=request.world.protagonist_role,
            dialogue="组织关系已结算。",choices=command_choices(request.world,state))
        from app.services.world_integration import reconcile_local_command
        state, command_warnings = reconcile_local_command(request.world,current_state,state)
        turn=turn.model_copy(update={"story_result":StateTransitionService.project_story_result(request.world,state)})
        turn=normalize_scene_plan(request.world,state,turn)
        return CandidateTurn(turn,state,command_warnings,"local-rule-engine",CacheMetrics(),runtime,final_route="local")
    if structured_route is None and request.player_action.strip().startswith("组织演化 "):
        baseline=StateTransitionService.apply_with_outcome(request.world,current_state,
            StateDelta(time_advance_minutes=0),turn_index,player_action=request.player_action,
            replay_scope=replay_scope)
        if baseline.status!="accepted":
            raise TurnRejected("primary_rejected")
        state,event=StateTransitionService.apply_oae2_lifecycle(request.world,current_state,baseline.state,
            player_action=request.player_action)
        if event is None:
            raise TurnRejected("primary_rejected")
        if runtime is not None:
            state=project_runtime_metadata_to_legacy_state(state,runtime)
        turn=StoryTurn(chapter="组织演化",narration=event.summary,
            speaker_name=request.world.protagonist_name,speaker_role=request.world.protagonist_role,
            dialogue="组织状态已结算。",choices=command_choices(request.world,state))
        from app.services.world_integration import reconcile_local_command
        state, command_warnings = reconcile_local_command(request.world,current_state,state)
        turn=turn.model_copy(update={"story_result":StateTransitionService.project_story_result(request.world,state)})
        turn=normalize_scene_plan(request.world,state,turn)
        return CandidateTurn(turn,state,command_warnings,"local-rule-engine",CacheMetrics(),runtime,final_route="local")
    command = (parse_command(request.player_action) if structured_route is None
               and request.world.world_bible.mechanics.get("eden_oae_organizations") is not None else None)
    if command is not None:
        if command[1]=="查看":
            from app.services.oae_management import organization_view
            view=organization_view(request.world,current_state,command[0])
            if view is None:
                raise TurnRejected("primary_rejected") from None
            turn=StoryTurn(chapter="组织管理",narration=render_view(view),
                speaker_name=request.world.protagonist_name,speaker_role=request.world.protagonist_role,
                dialogue="组织信息已核实。",choices=command_choices(request.world,current_state,faction_id=command[0]))
            turn=turn.model_copy(update={"story_result":StateTransitionService.project_story_result(request.world,current_state)})
            turn=normalize_scene_plan(request.world,current_state,turn)
            route=ActionRoute(mode="local",reason="local_read_only",model="local-rule-engine",
                action_label=request.player_action,disposition="display")
            record("reason_code",route.reason_code)
            record("disposition","display")
            record("execution_status","read_only")
            record("final_route","local")
            return CandidateTurn(turn,current_state,[],"local-rule-engine",CacheMetrics(),runtime,
                route_decision=route,final_route="local",semantic_read_only=True)
        state, view = StateTransitionService.apply_oae_player_command(
            request.world, current_state, request.player_action,
            scope=replay_scope or ("ephemeral", "ephemeral"))
        if view is None:
            raise TurnRejected("primary_rejected")
        if runtime is not None:
            state = project_runtime_metadata_to_legacy_state(state, runtime)
        turn = StoryTurn(chapter="组织管理", narration=render_view(view),
                         speaker_name=request.world.protagonist_name,
                         speaker_role=request.world.protagonist_role, dialogue="组织信息已核实。",
                         choices=command_choices(request.world, state, faction_id=command[0]))
        from app.services.world_integration import reconcile_local_command
        state, command_warnings = reconcile_local_command(request.world,current_state,state)
        turn = turn.model_copy(update={"story_result": StateTransitionService.project_story_result(request.world, state)})
        turn = normalize_scene_plan(request.world, state, turn)
        record("selected_route", "local")
        record("primary_acceptance", "accepted")
        record("final_route", "local")
        record("candidate", "ready")
        return CandidateTurn(turn, state, command_warnings, "local-rule-engine", CacheMetrics(), runtime, final_route="local")

    route = None
    package = resolve_world_profile(request.world.world_bible).rule_package
    directed_rules = ({key: rule for key, rule in package.actions.items()
                      if isinstance(rule, DirectedContestActionRule)} if package else {})
    contest_rule_id = None
    contest_disengage = False
    from app.services.ure_contest_disengagement import withdrawal_identity
    withdrawal_label = withdrawal_identity(package)[1] if directed_rules else None
    if structured_route is not None and structured_route.action_id in directed_rules:
        if not structured_route.contest_target_key or replay_scope is None:
            raise TurnRejected("primary_rejected")
        ephemeral = replay_scope == ("ephemeral", "ephemeral")
        if not ephemeral and (runtime_metadata is None or contest_review is None
                              or replay_scope[0] != "saved"):
            raise TurnRejected("primary_rejected")
        if ephemeral:
            # A stateless contest carries no durable receipt; the reserved
            # in-world review record must still be structurally valid.
            from app.services.ure_contest_review_binding import (
                require_structural_contest_review,
            )
            require_structural_contest_review(request.world)
        contest_rule_id = structured_route.action_id
        contest_disengage = structured_route.contest_disengage
        if contest_disengage and request.player_action != withdrawal_label:
            raise TurnRejected("primary_rejected")
    elif (any(r.label.strip().casefold() == request.player_action.strip().casefold()
             for r in directed_rules.values())
          or (withdrawal_label is not None and request.player_action.strip().casefold() == withdrawal_label.casefold())):
        # Reserved exact text does not authorize a target or a reviewed action.
        raise TurnRejected("primary_rejected")
    interface_turn = None
    if structured_route is None and request.player_action.strip().split(maxsplit=1)[:1]==["界面行动"]:
        from app.services.ui_actions import local_turn
        try:
            interface_turn=local_turn(request.world,current_state,request.player_action)
        except (ValueError,TypeError,KeyError,StopIteration):
            raise TurnRejected("primary_rejected") from None
    explicit_claim = match_opportunity_rule(request.world, request.player_action)
    # A player wait grants the ordinary bounded local scheduling interval.
    # Never displace an exact reviewed player action or a dedicated choice.
    from app.services.ure_npc_recipe import WAIT_ACTIONS, select_due_recipe_plan
    if (structured_route is None and explicit_claim is None and replay_scope is not None
            and request.player_action.strip().casefold() in WAIT_ACTIONS):
        from app.services.task_routing import classify_player_task
        wait_eligibility = classify_player_task(request)
        if wait_eligibility.route != "local" and wait_eligibility.reason != "dedicated_authority_required":
            plan_id = select_due_recipe_plan(request.world, current_state)
            if plan_id is not None:
                outcome = StateTransitionService.apply_npc_recipe_turn(
                    request.world, current_state, plan_id, scope=replay_scope)
                if outcome.status != "accepted":
                    raise TurnRejected("primary_rejected")
                settled = outcome.state
                if runtime is not None:
                    settled = project_runtime_metadata_to_legacy_state(settled, runtime)
                # Do not reveal off-screen NPC identity or private plan contents.
                turn = StoryTurn(chapter="等待", narration="你等待了一段时间，世界继续运行。",
                    speaker_name=request.world.protagonist_name, speaker_role=request.world.protagonist_role,
                    dialogue="时间已经推进。", choices=command_choices(request.world, settled))
                from app.services.ame_market import visible_notices as market_notices
                notices = visible_shift_notices(request.world, settled) + mechanism_notices(request.world, settled) + market_notices(request.world,settled)
                if notices:
                    turn = turn.model_copy(update={"narration": turn.narration + "\n\n" + "\n".join(notices)})
                turn = turn.model_copy(update={"story_result": StateTransitionService.project_story_result(
                    request.world, settled)})
                turn = normalize_scene_plan(request.world, settled, turn)
                record("selected_route", "local")
                record("primary_acceptance", "accepted")
                record("final_route", "local")
                record("candidate", "ready")
                return CandidateTurn(turn, settled, list(outcome.warnings), "local-rule-engine",
                    CacheMetrics(), runtime, final_route="local", composition_audits=outcome.composition_audits)
    if structured_route is not None:
        # Only the API supplies an exact server-recomputed route. Reserved
        # opportunities must also match F7's exact explicit label and remain
        # available on the authoritative turn-start snapshot.
        if (structured_route.mode != "local" or structured_route.reason != "deterministic_rule"
                or structured_route.action_label != request.player_action):
            raise TurnRejected("primary_rejected")
        if explicit_claim is not None or is_opportunity_rule(request.world, structured_route.action_id):
            if (explicit_claim is None or explicit_claim[0] != structured_route.action_id
                    or explicit_claim[1].label != structured_route.action_label
                    or not opportunity_rule_available(request.world, current_state, structured_route.action_id)):
                raise TurnRejected("primary_rejected")
        route = structured_route
    elif interface_turn is not None:
        route=ActionRoute(mode="local",reason="deterministic_rule",action_label=request.player_action,
            confidence=1.0,model="local-rule-engine",task_category="deterministic_rule",
            initial_route="local",eligibility_reason="exact_rule")
    elif explicit_claim is not None:
        action_id, action_rule = explicit_claim
        route = ActionRoute(mode="local", reason="deterministic_rule", action_id=action_id,
                            action_label=action_rule.label, confidence=1.0, model="local-rule-engine",
                            task_category="deterministic_rule", initial_route="local",
                            eligibility_reason="exact_rule")
    elif reviewed_alias_route is not None:
        route=reviewed_alias_route
    elif route_player is not None and runtime is not None:
        route = await route_player(request, runtime_metadata=runtime)
        if (route.eligibility_reason == "dedicated_authority_required"
                or (cohort_promotion_rule_id is not None
                    and route.action_id == cohort_promotion_rule_id)):
            raise TurnRejected("primary_rejected") from None
        for provider, route_model, route_usage, cost in _route_usage(route):
            append_runtime_usage(
                runtime, turn_index=turn_index, provider=provider,
                task_type="action_routing", model=route_model,
                usage=route_usage, estimated_cost_usd=cost,
            )
        current_state = project_runtime_metadata_to_legacy_state(current_state, runtime)
        request.world_state = current_state
    elif ephemeral_semantic_route is not None and (
            institution_planning_request(request)
            or _explicit_graded_intent(request) or semantic_intent_options(request)
            or runtime_semantics_enabled()
            or _explicit_recipe_request(request.player_action)):
        # Configured runtime uses the same JEV-first policy as saved turns.
        # With both providers disabled, preserve the offline demo route.
        route = await ephemeral_semantic_route(request, runtime_metadata=None)
        if (route.eligibility_reason == "dedicated_authority_required"
                or (cohort_promotion_rule_id is not None
                    and route.action_id == cohort_promotion_rule_id)):
            raise TurnRejected("primary_rejected") from None
        for provider, route_model, route_usage, cost in _route_usage(route):
            append_model_usage(
                current_state, turn_index=turn_index, provider=provider,
                task_type="action_routing", model=route_model,
                usage=route_usage, estimated_cost_usd=cost,
            )
        request.world_state = current_state

    from app.services.decision_router import explicit_scene_observation
    # A verified observation does not become a story-advance merely because
    # the model is offline, unavailable or a legacy adapter has no candidate.
    if (structured_route is None and interface_turn is None and reviewed_alias_route is None
            and explicit_scene_observation(request.player_action)
            and (route is None or route.mode!="local" or route.reason!="deterministic_rule")
            and not (route and (route.recipe_planning_only or route.institution_planning_only))):
        if route is None:
            route=ActionRoute(mode="deepseek",reason="local_read_only",model="local-rule-engine",
                semantic_unresolved=True,disposition="display")
        elif not route.semantic_narrative_only:
            unavailable=route.disposition=="unavailable"
            reason=route.reason if unavailable else "local_read_only"
            route=replace(route,mode="deepseek",action_id="",action_label="",binding=None,
                reason=reason,reason_code=reason,
                semantic_unresolved=True,semantic_story_interaction=False,
                semantic_confirmation_required=False,semantic_confirmation_option=None,
                semantic_candidate_id=None,semantic_candidate_label=None,
                semantic_candidate_confidence=None,required_arguments=(),
                disposition="unavailable" if unavailable else "display")
    if route is not None and route.semantic_confirmation_required:
        # A suggestion carries no execution authority. Recompute the exact
        # F8 option in this save/snapshot namespace before giving it to UI.
        from app.services.structured_actions import _action_options, resolve_selection
        key=route.semantic_candidate_id
        options=(_action_options(request.world,current_state,request._action_scope,
            rule_keys={key},include_cohort_promotions=False,catalogue=True) if key else ())
        matches=[o for o in options if o.selection.action_id==key and o.target is None
                 and o.label==route.semantic_candidate_label]
        option=matches[0] if len(matches)==1 else None
        if option is not None and resolve_selection(request.world,current_state,option.selection,
                request._action_scope) is not None:
            route=replace(route,semantic_confirmation_option=option)
        else:
            route=replace(route,semantic_confirmation_required=False,
                semantic_unresolved=True,disposition="unresolved",semantic_confirmation_option=None)

    if route is not None:
        if route.reason_code is not None:
            record("reason_code", route.reason_code)
        if route.disposition is not None:
            record("disposition", route.disposition)
        record("provider_attempted", "attempted" if route.provider_attempted else "not_attempted")
        if route.initial_route is not None:
            record("initial_route", route.initial_route)
        if route.task_category is not None:
            record("task_category", route.task_category)
        if route.eligibility_reason is not None:
            record("eligibility", route.eligibility_reason)
        record("route_decision", route.reason)
        record("selected_route", route.mode)
    else:
        record("initial_route", "direct_story")
        record("selected_route", "deepseek")

    if route is not None and (
            route.semantic_unresolved or route.semantic_narrative_only
            or route.disposition in {"unresolved", "unavailable", "confirm", "reject", "need_input"}
    ):
        # Clarification and observation are responses, not simulation turns.
        # Keep incurred model usage, but do not enter F3, advance clocks, or run NPC dispatch.
        turn = None
        model = (route.model if route.provider_attempted else "local-fallback")
        cache = CacheMetrics()
        read_only_warnings=[]
        if route.reason in {"budget_skipped_jev","budget_skipped_semantic_repair"}:
            read_only_warnings.append("当前预算不足以继续识别行动，未执行行动。")
            model="budget-fallback"
            cache=CacheMetrics(budget_blocked=True)
        if route.semantic_narrative_only and not route.semantic_unresolved:
            director_request = _story_director_request(request, cohort_promotion_rule_id)
            if runtime is None:
                turn, proposed, model, cache = await direct_story(director_request, narrative_only=True)
            else:
                turn, proposed, model, cache = await direct_story(
                    director_request, runtime_metadata=runtime, narrative_only=True)
            attempts = cache.attempts if isinstance(cache, StoryCompletionMetrics) else ()
            if attempts or model not in {"local-fallback", "budget-fallback"}:
                for attempt in attempts or (None,):
                    usage = dict(turn_index=turn_index, provider="primary", task_type="story_turn",
                        model=attempt.model if attempt is not None else model,
                        usage=attempt.usage if attempt is not None else cache.model_dump(),
                        estimated_cost_usd=attempt.estimated_cost_usd if attempt is not None else cache.estimated_cost_usd)
                    if runtime is None:
                        append_model_usage(current_state, **usage)
                    else:
                        append_runtime_usage(runtime, **usage)
            if runtime is not None:
                current_state = project_runtime_metadata_to_legacy_state(current_state, runtime)
            context = AcceptedNarrativeContext(
                world=request.world, current_state=current_state, proposed_delta=proposed,
                accepted_state=current_state, accepted_proposal_event_ids=frozenset(), proposal_receipts=())
            turn = reconcile_story_turn(turn, context)
            turn = reconcile_market_readback(turn, context, request.player_action).model_copy(update={"choices": []})
        else:
            reason = str(route.reason)
            messages = {
                "no_unambiguous_local_rule": "当前没有找到与原意完全一致的可执行规则，本次未执行行动。",
                "jev_escalated": "当前请求需要进一步解释，但尚未得到可安全执行的规则，本次未执行行动。",
                "jev_unavailable": "JEV 暂不可用，未执行行动。",
                "budget_skipped_jev": "当前预算不足以判断这个行动，未执行行动。",
                "budget_skipped_semantic_repair": "当前预算不足以进行语义改写，未执行行动。",
                "local_read_only": "当前观察不会推进时间或改变世界状态。",
                "jev_request_failed": "JEV 请求未成功，未执行行动。",
                "jev_invalid_request": "当前候选规则超出可安全判断的范围，未执行行动。",
                "binding_preflight_failed": "已识别的行动未通过当前条件或绑定预检；没有执行，也不会改为其他行动。",
                "binding_configuration_unavailable": "当前世界缺少有效的规则配置，未执行行动。",
                "binding_rule_not_found": "当前规则配置中没有该已识别规则，未执行行动。",
                "binding_consumer_unavailable": "该规则没有可绑定的运行消费者，未执行行动。",
                "binding_permission_or_ability_required": "当前角色的能力、权限或空间要求未满足，未执行行动。",
                "binding_condition_failed": "当前行动前置条件未满足，未执行行动。",
                "binding_insufficient_resource": "当前角色的资源不足以支付已审核行动成本，未执行行动。",
                "binding_missing_argument": "当前行动缺少必要对象，未执行行动。",
                "binding_confirmation_required": "已识别行动，但其效果超出普通自动执行的保守范围，需要明确确认。",
                "binding_snapshot_changed": "识别期间行动配置或当前状态已变化，旧选择无效，请重新提交。",
                "jev_invalid_response": "模型返回的选择或置信度结构无效，本次未执行，也不会猜测替代行动。",
                "jev_low_confidence": "尚不能确认行动与可用规则完全一致，未执行行动。",
                "semantic_non_execution_intent": "原文表达的是愿望或信息请求，不代表已经授权执行行动；本次没有改变世界状态。",
            }
            if route.semantic_confirmation_required and route.semantic_candidate_label:
                chapter = "行动待确认"
                narration = (f"可能匹配到已审核行动“{route.semantic_candidate_label}”，"
                             "但识别置信度不足，本次没有执行，也没有改变世界状态。")
                dialogue = "请核对该行动的固定条件和参数，再点击确认；系统不会自动替你执行。"
            else:
                chapter = "行动待明确"
                narration = messages.get(reason, "尚未找到与原意一致且可执行的规则，本次请求没有执行。")
                dialogue = "请明确行动、对象和必要参数，或选择已有行动；本次没有改变世界状态。"
            turn = StoryTurn(
                chapter=chapter, narration=narration,
                speaker_name=request.world.protagonist_name,
                speaker_role=request.world.protagonist_role,
                dialogue=dialogue, choices=[],
            )
        if runtime is not None:
            current_state = project_runtime_metadata_to_legacy_state(current_state, runtime)
        turn = turn.model_copy(update={
            "story_result": StateTransitionService.project_story_result(request.world, current_state),
            "choices": [],
        })
        turn = normalize_scene_plan(request.world, current_state, turn)
        if route.semantic_narrative_only:
            final_route = "fallback" if model in {"local-fallback", "budget-fallback"} else "deepseek"
        elif not route.provider_attempted:
            final_route = "fallback"
        else:
            providers = {attempt[0] for attempt in route.semantic_attempts}
            final_route = "deepseek" if "primary" in providers else "jev"
        record("primary_acceptance", "not_applicable", 0)
        record("execution_status", "read_only")
        record("final_route", final_route)
        record("candidate", "ready")
        return CandidateTurn(
            turn, current_state, read_only_warnings, model, cache, runtime,
            route_decision=route, final_route=final_route, semantic_read_only=True,
        )

    if route is not None and route.mode == "local" and route.binding is not None:
        # A structured composite can depend on nested reviewed contests
        # even when the outer route has no direct contest target.
        _revalidate_action_binding(request,current_state,route,contest_review or world_review,
                                   submitted_selection=route is submitted_structured_route)
    narrative_proposed_delta = None
    institution_planning = route is not None and route.institution_planning_only
    planning_only = route is not None and (route.recipe_planning_only or institution_planning)
    dynamic_execution = route is not None and route.dynamic_recipe is not None
    if institution_planning:
        # Read-only HTTP preview owns usage and never enters F3.
        raise TurnRejected("primary_rejected")
    elif planning_only:
        turn = StoryTurn(chapter="组合方案", narration="已检查可用规则，尚未执行任何组合。",
                         speaker_name=request.world.protagonist_name,
                         speaker_role=request.world.protagonist_role,
                         dialogue="请确认方案后再执行。" if route.recipe_proposal else "目前没有可确认的组合方案。",
                         choices=[])
        delta = StateDelta(time_advance_minutes=0)
        model, cache = "local-fallback", CacheMetrics()
    elif interface_turn is not None:
        turn,delta=interface_turn
        model,cache="local-rule-engine",CacheMetrics()
    elif route is not None and route.mode == "local":
        turn, delta = build_local_action_turn(request, route)
        model = ("local-rule-engine" if route.reason == "deterministic_rule"
                 else f"{route.model} + local-rule-engine")
        cache = CacheMetrics()
    else:
        # The StoryDirector receives a detached world projection with the F5
        # promotion rule removed; its accepted F3 write still uses the canonical
        # request.world below.
        director_request = _story_director_request(request, cohort_promotion_rule_id)
        interaction_only = route is not None and route.semantic_story_interaction
        story_kwargs = {"interaction_only": True} if interaction_only else {}
        if runtime is None:
            turn, delta, model, cache = await direct_story(director_request, **story_kwargs)
        else:
            turn, delta, model, cache = await direct_story(
                director_request, runtime_metadata=runtime, **story_kwargs,
            )
        if interaction_only:
            # Keep the rejected proposal for narrative reconciliation, but
            # only the bounded narrative projection may reach F3.
            narrative_proposed_delta = delta
            delta = _interaction_only_delta(request, delta)
            if isinstance(cache, StoryCompletionMetrics):
                cache._creative_pair = None

    # N08 player-owned transfer is never inferred from prose or a model delta.
    # The existing F8 selection is the only authority for the entire reviewed
    # action entry and fixed recipient. Reject before F3 can settle a lone leg.
    from app.services import npl_dsl_compiler as npl_compiler
    from app.services import npl_composition_executor as composition
    try:
        activation = npl_compiler.activation_plans(request.world)
        # Keep every reviewed source reservation even when an N09 process is
        # already started and its N08 root must not be replayed this turn.
        reservation_activation = activation
        from app.services.npl_program_lifecycle import filter_started_activations
        activation = filter_started_activations(request.world, current_state, activation)
        player_entries = {p.player_rule: p for p in activation if p.player_rule}
        player_plan = player_entries.get(route.action_id) if route is not None else None
        if player_plan is not None:
            if (structured_route is None or route != structured_route
                    or route.npl_player_program != player_plan.program.program_id
                    or route.npl_player_target != player_plan.player_target
                    or route.mode != "local"
                    or len(delta.rule_actions) != 1
                    or delta.rule_actions[0].action_id != player_plan.player_rule
                    or delta.rule_actions[0].target_entity_id != player_plan.player_target):
                raise ValueError("N08 transfer requires actual structured selection")
            composition.probe_player_entry(request.world, current_state, player_plan)
        elif any(item.action_id in player_entries for item in delta.rule_actions):
            raise ValueError("N08 reserved transfer cannot execute separately")
    except (ValueError, TypeError, KeyError):
        raise TurnRejected("primary_rejected") from None

    dedicated_f5_selection = (
        structured_route is not None
        and cohort_promotion_rule_id is not None
        and structured_route.action_id == cohort_promotion_rule_id
        and route is not None
        and route.mode == "local"
        and route.action_id == cohort_promotion_rule_id
    )
    if (cohort_promotion_rule_id is not None and not dedicated_f5_selection
            and any(item.action_id == cohort_promotion_rule_id for item in delta.rule_actions)):
        # Prompt omission is defense in depth; never accept a model-authored
        # ordinary StoryDirector rule_action for the dedicated F5 authority.
        raise TurnRejected("primary_rejected") from None

    # URC03: a JEV-selected Work-v1 action may cross the explicit F3
    # label gate only after recomputing its restricted semantic pool against
    # the actual execution snapshot. Keep original player text in request,
    # story history, and all other command/permission consumers.
    execution_label = request.player_action
    if (route is not None and route.mode == "local"
            and route.reason == "jev_confirmed_simple_action"):
        package = resolve_world_profile(request.world.world_bible).rule_package
        rule = package.actions.get(route.action_id) if package else None
        if rule is not None and rule.objective_work is not None:
            probe_request = request.model_copy(update={"world_state": current_state})
            fresh_options = (semantic_intent_options(probe_request, extended=True)
                             if route.semantic_extended else semantic_intent_options(probe_request))
            matches = [o for o in fresh_options
                       if o.selection.action_id == route.action_id and o.label == route.action_label
                       and o.target is None]
            if (len(matches) != 1 or not 0.75 <= route.confidence <= 1
                    or delta != StateDelta(time_advance_minutes=0, rule_actions=delta.rule_actions)
                    or len(delta.rule_actions) != 1
                    or delta.rule_actions[0].action_id != route.action_id
                    or delta.rule_actions[0].summary != rule.label
                    or delta.rule_actions[0].target_entity_id is not None):
                raise TurnRejected("primary_rejected")
            execution_label = rule.label

    outcome = StateTransitionService.apply_with_outcome(
        request.world, current_state, delta, turn_index, player_action=execution_label,
        **({"replay_scope": replay_scope} if replay_scope is not None else {}),
        **({"contest_review": contest_review, "contest_rule_id": contest_rule_id,
            **({"contest_disengage": True} if contest_disengage else {})} if contest_rule_id else {}),
        **({"world_review": world_review} if world_review is not None else {}),
        **({"n08_player_plan": player_plan} if player_plan is not None else {}),
        **({"dynamic_recipe": route.dynamic_recipe} if dynamic_execution else {}),
        **({"recipe_planning_only": True} if planning_only else {}),
    )
    if outcome.status == "rejected":
        record("primary_acceptance", "rejected")
        raise TurnRejected("primary_rejected")
    next_state, warnings = outcome.state, list(outcome.warnings)
    if interface_turn is not None and delta.current_location_id is not None and next_state.current_location_id!=delta.current_location_id:
        raise TurnRejected("primary_rejected")
    accepted_proposal_event_ids = newly_accepted_event_ids(current_state, next_state)
    if automation_key is not None:
        from app.services.npl3_automation import settle
        try:
            next_state=settle(request.world,current_state,next_state,automation_key,
                outcome.receipts,action_scope)
        except (ValueError,TypeError,KeyError,StopIteration):
            raise TurnRejected("primary_rejected") from None
    composed_director_step = None
    n08_receipts = {}
    n08_observations = []
    n08_director_ids = set()
    director_runtime = None
    if player_plan is not None:
        # No social/provider dispatch observes the isolated transfer candidate
        # until the entire required group has passed. A player-authorized
        # composition can use the existing local director slot when permitted.
        director_ctx = None
        if (player_plan.needs_director and director_port is None
                and not cache.budget_blocked and director_preference != "no_intervention"):
            primary_patterns = detect_story_patterns(request.world, current_state, next_state,
                delta, outcome.receipts, accepted_proposal_event_ids)
            director_ctx = composition.DirectorContext(current_state, primary_patterns,
                frozenset(accepted_proposal_event_ids), delta, outcome.receipts,
                style=request.director_style)
        completed = composition.complete_player_stage(request.world, current_state,
            outcome, player_plan, delta, director=director_ctx)
        if completed.status != "accepted":
            record("primary_acceptance", "rejected")
            raise TurnRejected("primary_rejected")
        n08_observations.append(_observe_n08_attempt(player_plan, next_state, completed))
        next_state = completed.state
        n08_receipts.update({e.id: e.model_dump_json() for e in next_state.events
                             if e.id in completed.receipt_ids})
        if completed.director_steps:
            composed_director_step, = completed.director_steps
            n08_director_ids.update(e.id for e in composed_director_step.events)
        # Do not turn secondary owner receipts into model-origin primary facts.
        # The normal narrative and F7 consumers still see all retained effects.
    record("primary_acceptance", "accepted", len(accepted_proposal_event_ids))
    record("primary_receipts", "accepted", len(outcome.receipts))

    if route is not None and route.mode != "local" and not planning_only:
        if route.reason == "jev_unavailable":
            warnings.append("JEV 决策路由不可用，已交由主叙事模型处理本回合。")
        elif route.reason == "budget_skipped_jev":
            warnings.append("预算保护已跳过 JEV 行动路由，继续检查主叙事模型预算。")

    # Raw attempt evidence is independent of the displayed fallback model.
    # Legacy injected StoryCall adapters still use their original metrics seam.
    attempts = cache.attempts if isinstance(cache, StoryCompletionMetrics) else ()
    if (route is None or route.mode != "local") and (
        attempts or model not in {"local-fallback", "budget-fallback"}
    ):
        # Each actual provider invocation gets an independent runtime row.
        # Failed output is never a fictional event; its cost is not erased
        # by a successful repair or a second unusable completion.
        for attempt in attempts or (None,):
            usage = dict(
                turn_index=turn_index, provider="primary", task_type="story_turn",
                model=attempt.model if attempt is not None else model,
                usage=attempt.usage if attempt is not None else cache.model_dump(),
                estimated_cost_usd=attempt.estimated_cost_usd if attempt is not None else cache.estimated_cost_usd,
            )
            if runtime is None:
                append_model_usage(next_state, **usage)
            else:
                append_runtime_usage(runtime, **usage)
    if runtime is not None:
        next_state = project_runtime_metadata_to_legacy_state(next_state, runtime)

    # Capture the actual post-primary snapshot before the existing social pass.
    # The new read-side result consumer must distinguish primary from social events.
    shared_enabled = any(e.components[CONFIG].schema_version in {3, 4} for e in definitions(request.world))
    post_primary = next_state.model_copy(deep=True) if shared_enabled else next_state
    accepted_npc_claim_events: list[str] = []
    social_options = {"accepted_npc_claim_events": accepted_npc_claim_events} if shared_enabled else {}
    if cache.budget_blocked:
        record("dispatch", "budget_denied")
        warnings.append("本存档预算不足，已跳过主模型调用并使用本地剧情回退。")
        jev_warnings = ["主剧情预算保护已触发，本轮同时暂停后台 JEV 社会模拟。"]
    elif contest_disengage or dynamic_execution or planning_only:
        # Isolated composition or a zero-time explicit decision is not an NPC scheduling interval.
        jev_warnings = []
    else:
        # Only the post-primary accepted occurrence set may trigger this
        # invocation's social task. Background output is never redispatched.
        dispatcher = EventDispatcher(
            request.world, current_state, next_state, turn_index,
            accepted_event_ids=outcome.dispatch_event_ids,
        )
        if runtime is None:
            next_state, jev_warnings = await run_social(
                request.world, current_state, next_state, turn_index, dispatcher=dispatcher, **social_options,
            )
        else:
            next_state, jev_warnings = await run_social(
                request.world, current_state, next_state, turn_index,
                runtime_metadata=runtime, dispatcher=dispatcher, **social_options,
            )
    # Saved-turn facts cannot replace independent runtime authority.
    if runtime is not None:
        next_state = project_runtime_metadata_to_legacy_state(next_state, runtime)
    if next_state.turn_index != turn_index:
        record("candidate", "revision_mismatch")
        raise TurnRejected("revision_mismatch")
    warnings.extend(jev_warnings)

    # N08: only explicitly reviewed activation owns a composition stage.
    # Legacy V2 definitions remain preview-only. Reserve exact source/operation
    # before any old owner loop so a failed atomic group cannot leak one leg.
    reserved = frozenset(pair for plan in reservation_activation for pair in plan.reserved)
    handled_programs = set()
    if not (planning_only or contest_disengage or dynamic_execution):
        for plan in activation:
            if plan.player_rule is not None:
                continue
            # Do not prematurely omit an optional director leg when the
            # actual local director slot is available later in this turn.
            if (plan.needs_director and director_port is None
                    and not cache.budget_blocked and director_preference != "no_intervention"):
                continue
            # Without that slot, a purely natural branch can still settle.
            composed = composition.execute_activated(request.world, next_state, plan)
            n08_observations.append(_observe_n08_attempt(plan, next_state, composed))
            if composed.status == "accepted":
                next_state = composed.state
                n08_receipts.update({e.id: e.model_dump_json() for e in next_state.events
                                     if e.id in composed.receipt_ids})
            handled_programs.add(plan.program.program_id)

    # N13 is considered after primary/social acceptance but before natural N03-N05
    # consumers. A selected graph owns its exact primitive receipts; a refused
    # graph leaves the natural consumers free to settle them normally.
    if (not (planning_only or contest_disengage or dynamic_execution)
            and composed_director_step is None
            and not cache.budget_blocked
            and director_preference != "no_intervention"
            and not any(plan.needs_director and plan.player_rule is None for plan in activation)):
        from app.services import npl_dynamic_recipe as n13
        from app.services.director_policy import director_cooldown_active, director_policy_context
        from app.services.runtime_scheduler import background_jev_attempted

        pre_patterns = detect_story_patterns(
            request.world, current_state, next_state, delta, outcome.receipts,
            accepted_proposal_event_ids,
        )
        pre_candidates = ranked_opportunity_candidates(
            request.world, current_state, next_state, pre_patterns,
            accepted_proposal_event_ids, delta=delta, receipts=outcome.receipts,
            director_style=request.director_style,
        )
        pre_candidates = tuple(
            p for p in pre_candidates if not composition.proposal_reserved(p, reserved)
        )
        pre_policy = director_policy_context(
            next_state, patterns=pre_patterns, candidates=pre_candidates,
            style=request.director_style, world=request.world,
        )
        if (not pre_candidates
                and pre_policy.get("strategy") in {"foreshadow", "advance_existing_story", "resolve"}
                and request.director_style not in {"natural_simulation", "high_pressure"}
                and not director_cooldown_active(next_state)):
            director_runtime = (
                runtime if runtime is not None
                else runtime_metadata_from_legacy_state(next_state)
            )
            scope = replay_scope or ("ephemeral", str(request.world.id))
            intent = "npl2-director:" + ":".join(
                str(pre_policy.get(key) or "-")
                for key in ("strategy", "category", "evidence_family")
            ) + ":" + request.director_style
            admitted_recipe_port = (
                None if background_jev_attempted(director_runtime, next_state.turn_index)
                else recipe_port if recipe_port is not None else director_port
            )
            recipe_outcome = await n13.request_dynamic_recipe(
                request.world, next_state, intent, admitted_recipe_port,
                scope=scope, runtime_metadata=director_runtime,
            )
            # Keep the exact admission snapshot for N08/F3 on both paths.
            # The detached director_runtime already owns the JEV usage and
            # budget accounting. Project it at final acceptance below, after
            # all exact snapshot comparisons, even if the recipe is refused.
            if recipe_outcome.ok:
                recipe_director = composition.DirectorContext(
                    current_state, pre_patterns, frozenset(accepted_proposal_event_ids),
                    delta, outcome.receipts, style=request.director_style,
                )
                composed_recipe = composition.execute_dynamic_recipe(
                    request.world, next_state, recipe_outcome.binding,
                    n13._protagonist_key(request.world).split(":", 1)[1],
                    director=recipe_director,
                )
                if composed_recipe.status == "accepted":
                    next_state = composed_recipe.state
                    composed_director_step, = composed_recipe.director_steps
                    n08_receipts.update({
                        e.id: e.model_dump_json() for e in next_state.events
                        if e.id in composed_recipe.receipt_ids
                    })
                    n13.remember_verified_recipe(intent, recipe_outcome.binding)
                else:
                    n13.invalidate_recipe(intent)

    # NPL3 reviewed social/environment legs must see the same just-accepted
    # actor occurrence before the default N03/N04 fallback consumes it.
    # Existing authored composition reservations retain priority.
    if not (planning_only or contest_disengage or dynamic_execution):
        from app.services.npl3_mechanism import apply_due as apply_reviewed_mechanisms
        next_state = apply_reviewed_mechanisms(request.world,current_state,next_state,
            receipts=outcome.receipts,scope=replay_scope or ("ephemeral","ephemeral"),phase="reviewed")

    # N03: only derive consequences of independently accepted F6 actor choices.
    # The director cannot manufacture social loyalty, membership or knowledge.
    # F2 and F3 rebind each stage to the new exact accepted snapshot. These
    # writes travel in the existing single Saved Turn SQLite transaction.
    if not (planning_only or contest_disengage or dynamic_execution):
        from app.services.npl_social_information import proposals_for as n03_proposals
        for _ in range(8):
            legal = [p for p in n03_proposals(request.world, next_state)
                     if not composition.proposal_reserved(p, reserved)]
            if not legal:
                break
            revised, accepted = StateTransitionService.apply_reviewed_social_information(
                request.world, next_state, legal[0],
            )
            if accepted is None:
                break
            next_state = revised
    # N04 consequences are derived from accepted actor actions, not a new
    # discretionary director slot. Rebind after each accepted effect.
    if not (planning_only or contest_disengage or dynamic_execution):
        from app.services.npl_environment_task import proposals_for as n04_proposals
        for _ in range(8):
            legal = [p for p in n04_proposals(request.world, next_state)
                     if not composition.proposal_reserved(p, reserved)]
            if not legal:
                break
            updated, occurrence = StateTransitionService.apply_reviewed_environment_task(
                request.world, next_state, legal[0],
            )
            if occurrence is None:
                break
            next_state = updated
    # N10 due processes run after a preliminary F7 projection but before
    # N05's general due queue. This lets an NPL continuation consume its exact
    # reviewed N05 FIRE stage first; ordinary due schedules still fall through
    # to the existing F4 scheduler below. Final F7/N09 reconciliation follows
    # both sets of accepted events, then F3 commits the N10 cursor patch.
    n10_patches = ()
    n10_receipt_ids = ()
    if not planning_only:
        from app.services.opportunity_rules import clock as game_clock
        due_n10 = any(
            row.status == "active" and row.execution_status == "active"
            and row.wait_boundary is not None
            and row.wait_boundary.due_minute <= game_clock(next_state)
            for row in next_state.npl_program_instances
        )
        if due_n10:
            try:
                pre_events = newly_accepted_event_ids(current_state, next_state)
                next_state, pre_thread_warnings = StateTransitionService.apply_story_thread_reconciliation(
                    request.world, current_state, next_state, delta, outcome.receipts,
                    accepted_proposal_event_ids, pre_events,
                    defer_npl_reconciliation=True,
                )
                if pre_thread_warnings:
                    raise TurnRejected("primary_rejected")
                from app.services.npl_program_scheduler import resume_due_processes
                n10 = resume_due_processes(request.world, next_state)
                warnings.extend(n10.warnings)
                next_state = n10.state
                n10_patches = n10.patches
                n10_receipt_ids = n10.receipt_ids
            except (ValueError, TypeError, KeyError, AttributeError):
                raise TurnRejected("primary_rejected") from None
    # N05 uses the accepted game-time boundary of the existing F4 turn
    # coordinator, including time spent in reviewed composition. No provider
    # call, extra time advancement or real-world scheduler is introduced.
    if not planning_only:
        from app.services.npl_constraints_scheduling import proposals_for as n05_proposals, MAX_DEFINITIONS
        completed_n10_instances = frozenset(
            patch.instance_id for patch in n10_patches
            if patch.next_boundary is None
        )
        npl_waiting_schedule_fires = _npl_waiting_schedule_fire_sources(
            request.world, next_state, completed_n10_instances,
        )
        for _ in range(2 * MAX_DEFINITIONS):
            legal = [
                p for p in n05_proposals(request.world, next_state)
                if not composition.proposal_reserved(p, reserved)
                and not (
                    getattr(p.payload, "stage", None) == "fire"
                    and any(ref.storage_key in npl_waiting_schedule_fires
                            for ref in p.target_refs)
                )
            ]
            if not legal:
                break
            for candidate in legal:
                updated, occurrence = StateTransitionService.apply_reviewed_constraint_schedule(
                    request.world, next_state, candidate,
                )
                if occurrence is not None:
                    next_state = updated
                    break
            else:
                warnings.append("已审核的游戏时间计划暂未结算：当前快照或事件保留条件不满足。")
                break
    # Recurring OAE work consumes only the accepted game's elapsed interval,
    # including provider-budget fallback. No independent clock or model call.
    if not planning_only:
        from app.services.oae_operations import apply_due
        next_state = apply_due(request.world, current_state, next_state,
                               scope=replay_scope or ("ephemeral", "ephemeral"))
        from app.services.npl3_mechanism import apply_due as apply_mechanisms
        next_state = apply_mechanisms(request.world, current_state, next_state, receipts=outcome.receipts,
            scope=replay_scope or ("ephemeral","ephemeral"),phase="regular")
        from app.services.world_integration import apply_organization_tail
        next_state=apply_organization_tail(request.world,current_state,next_state,
            scope=replay_scope or ("ephemeral","ephemeral"))

    # Derive E02 only from the final post-social primary evidence. A local
    # director may select a legally configured opportunity, never a character
    # action. F3 revalidates the exact same-revision proposal before appending.
    patterns = detect_story_patterns(request.world, current_state, next_state,
                                     delta, outcome.receipts, accepted_proposal_event_ids)
    record("story_patterns", "retained", len(patterns))
    before_opening = None
    opening_key = None
    accepted_opening = None
    before_grant = None
    grant_key = None
    accepted_grant = None
    before_pair = None
    selected_pair = None
    accepted_pair = ()
    if director_runtime is None and director_port is not None:
        director_runtime = runtime if runtime is not None else runtime_metadata_from_legacy_state(next_state)

    # Opt-in only suppresses NEW director interventions. Existing accepted facts,
    # claim/refusal choices, primary/social settlement and clocks remain unchanged.
    if not (contest_disengage or dynamic_execution or planning_only) and not cache.budget_blocked and director_preference != "no_intervention":
        if director_port is None:
            # An activated composition may consume the existing single local
            # director slot, never create an additional one. Rejected groups
            # leave the whole stage untouched and their legs stay reserved.
            dctx = composition.DirectorContext(
                current_state, patterns, frozenset(accepted_proposal_event_ids),
                delta, outcome.receipts)
            for plan in activation:
                if (composed_director_step is not None or plan.player_rule is not None
                        or plan.program.program_id in handled_programs or not plan.needs_director):
                    continue
                composed = composition.execute_activated(request.world, next_state, plan, director=dctx)
                n08_observations.append(_observe_n08_attempt(plan, next_state, composed))
                if composed.status != "accepted":
                    continue
                next_state = composed.state
                n08_receipts.update({e.id: e.model_dump_json() for e in next_state.events
                                     if e.id in composed.receipt_ids})
                if composed.director_steps:
                    composed_director_step, = composed.director_steps
                    n08_director_ids.update(e.id for e in composed_director_step.events)
                    break
            if composed_director_step is not None:
                proposal = None
            elif reserved:
                candidates = ranked_opportunity_candidates(
                    request.world, current_state, next_state, patterns, accepted_proposal_event_ids,
                    delta=delta, receipts=outcome.receipts,
                    director_style=request.director_style)
                proposal = next((p for p in candidates
                                 if not composition.proposal_reserved(p, reserved)), None)
            else:
                # Preserve the legacy selection seam for worlds without activation.
                proposal = select_opportunity(request.world, current_state, next_state,
                                              patterns, accepted_proposal_event_ids,
                                              delta=delta, receipts=outcome.receipts,
                                              director_style=request.director_style)
        else:
            # Explicit injection is exercised only by fake ports in this slice.
            candidates = ranked_opportunity_candidates(
                request.world, current_state, next_state, patterns, accepted_proposal_event_ids,
                delta=delta, receipts=outcome.receipts, director_style=request.director_style,
            )
            candidates = tuple(p for p in candidates if not composition.proposal_reserved(p, reserved))
            creative_pair = resolve_creative_pair(
                cache.creative_pair if isinstance(cache, StoryCompletionMetrics) else None,
                current_state, next_state, candidates,
            )
            if composed_director_step is not None or not candidates:
                proposal = None
            else:
                proposal = await select_jev_opportunity(
                    request.world, next_state, candidates, director_runtime, director_port,
                    style=request.director_style, patterns=patterns,
                    **({"creative_pair": creative_pair} if creative_pair is not None else {}),
                )
        # N02 ordinary reviewed item lifecycle shares the one-intervention slot.
        # Do not override explicit JEV no-intervention or an existing selection.
        if proposal is None and director_port is None and composed_director_step is None:
            from app.services.npl_entity_capabilities import proposals_for as lifecycle_proposals
            from app.services.npl_entity_capabilities import capacity_available
            if capacity_available(request.world, next_state):
                proposals = [p for p in lifecycle_proposals(request.world, next_state)
                             if not composition.proposal_reserved(p, reserved)]
                proposal = proposals[0] if proposals else None
        from app.domain.actions import EntityLifecyclePayload
        if composed_director_step is not None:
            # Use the real F3 pre/post evidence rather than reconstructing a
            # proposal from the AST or treating a detached candidate as history.
            step = composed_director_step
            payload = step.proposal.payload
            from app.services.npl_dynamic_recipe import NplRecipeActionPayload
            if isinstance(payload, NplRecipeActionPayload):
                # N13 already reconciles the complete multi-receipt stage through
                # N08/F3; it is not a legacy single opening/grant/pair proposal.
                pass
            elif isinstance(payload, ExternalPairPayload):
                before_pair = step.before
                selected_pair = step.proposal
                accepted_pair = tuple(e.model_dump_json() for e in step.events)
            elif isinstance(payload, ResourceGrantPayload):
                before_grant = step.before
                grant_key = payload.grant_id
                accepted_grant = step.events[0].model_dump_json()
            elif not isinstance(payload, EntityLifecyclePayload):
                before_opening = step.before
                opening_key = payload.opportunity_id
                accepted_opening = step.events[0].model_dump_json()
        elif isinstance(getattr(proposal, "payload", None), EntityLifecyclePayload):
            next_state, lifecycle_event = StateTransitionService.apply_director_entity_lifecycle(
                request.world, next_state, proposal,
            )
        elif isinstance(getattr(proposal, "payload", None), ExternalPairPayload):
            before_pair = next_state.model_copy(deep=True)
            selected_pair = proposal
            next_state, pair_events = StateTransitionService.apply_director_external_pair(
                request.world, next_state, proposal,
            )
            accepted_pair = tuple(event.model_dump_json() for event in pair_events)
        elif isinstance(getattr(proposal, "payload", None), ResourceGrantPayload):
            before_grant = next_state.model_copy(deep=True)
            grant_key = proposal.payload.grant_id
            next_state, grant = StateTransitionService.apply_director_resource_grant(
                request.world, next_state, proposal,
            )
            if grant is not None:
                accepted_grant = grant.model_dump_json()
        elif proposal is not None:
            before_opening = next_state.model_copy(deep=True)
            opening_key = proposal.payload.opportunity_id
            next_state, opening = StateTransitionService.apply_director_opportunity(
                request.world, next_state, proposal,
            )
            if opening is not None:
                accepted_opening = opening.model_dump_json()

    context = AcceptedNarrativeContext(
        world=request.world,
        current_state=current_state,
        proposed_delta=narrative_proposed_delta if narrative_proposed_delta is not None else delta,
        accepted_state=next_state,
        accepted_proposal_event_ids=accepted_proposal_event_ids,
        proposal_receipts=outcome.receipts,
    )
    if route is not None and route.mode == "local" and interface_turn is None:
        turn = finalize_local_action_turn(turn, route, context)
    turn = reconcile_story_turn(turn, context)
    if model not in {"local-rule-engine", "local-fallback", "budget-fallback"} and not (route is not None and route.mode == "local"):
        from app.services.director_system_context import annotate_unbound_finance, annotate_unsettled_finance
        turn = reconcile_market_readback(turn, context, request.player_action,
                    speaker_may_report=bool(route is not None and route.semantic_story_interaction))
        turn = annotate_unbound_finance(request.world,turn)
        turn = annotate_unsettled_finance(request.world,turn)
    if shared_enabled:
        turn = reconcile_shared_opportunity_result(turn, context, post_primary, tuple(accepted_npc_claim_events))
        turn = reconcile_shared_opportunity_expiry(turn, context, post_primary, outcome.accepted_expiry_events)
    director_context = (replace(context, accepted_state=composed_director_step.after)
                        if composed_director_step is not None else context)
    turn, unconfirmed_openings = reconcile_director_opening(
        turn, director_context, before_opening, opening_key, accepted_opening,
    )
    turn = reconcile_director_grant(turn, director_context, before_grant, grant_key, accepted_grant)
    turn, denied_pair = reconcile_director_pair(turn, director_context, before_pair, selected_pair, accepted_pair)
    # Do not expose a generated grant choice from an intermediate snapshot if
    # later composition effects changed the final eligibility. The normal
    # F8 options consumer still computes authoritative choices from final state.
    if composed_director_step is not None and composed_director_step.after != next_state:
        turn = turn.model_copy(update={"choices": [c for c in turn.choices
            if not c.id.startswith("director-resource-grant-")]})
    unconfirmed_openings |= denied_pair
    # Economic writers precede read-derived F7/N09 projections.
    # AME remains the final economic writer on a normal accepted turn.
    if not planning_only:
        from app.services.world_integration import settle_economic_tail
        next_state,rights_event=settle_economic_tail(request.world,current_state,next_state)
        if rights_event is not None:
            from app.services.oae2_lifecycle import _player
            if _player(request.world) in rights_event.known_by_character_ids:
                turn=turn.model_copy(update={"narration":turn.narration+"\n\n"+rights_event.summary})
    # Durable thread reconciliation is a separate F3 write. Preserve the exact
    # pre/post intervention snapshots used by narrative settlement above.
    accepted_thread_events = newly_accepted_event_ids(current_state, next_state)
    if not planning_only:
        next_state, thread_warnings = StateTransitionService.apply_story_thread_reconciliation(
            request.world, current_state, next_state, delta, outcome.receipts,
            accepted_proposal_event_ids, accepted_thread_events,
            defer_npl_reconciliation=True,
        )
        if n10_receipt_ids and thread_warnings:
            raise TurnRejected("primary_rejected")
        warnings.extend(thread_warnings)
        # N09 process identity is written only after F7 has reconciled the exact
        # accepted goal-thread evidence in this same candidate revision.
        try:
            next_state, process_warnings = StateTransitionService.apply_npl_program_instance_reconciliation(
                request.world, current_state, next_state, tuple(n08_observations),
            )
        except (ValueError, TypeError, KeyError):
            raise TurnRejected("primary_rejected") from None
        warnings.extend(process_warnings)
        if n10_receipt_ids and process_warnings:
            raise TurnRejected("primary_rejected")
        try:
            next_state = StateTransitionService.apply_npl_program_execution_patches(
                request.world, current_state, next_state, n10_patches,
            )
            if any(receipt_id not in {event.id for event in next_state.events}
                   for receipt_id in n10_receipt_ids):
                raise TurnRejected("primary_rejected")
            if n10_receipt_ids:
                from app.services.opportunity_rules import protagonist
                player = protagonist(request.world)
                if player is not None:
                    notices = [event.summary for event in next_state.events
                               if event.id in n10_receipt_ids
                               and event.event_type == "story_event"
                               and player.id in event.known_by_character_ids
                               and event.summary not in turn.narration]
                    if notices:
                        turn = turn.model_copy(update={"narration": (
                            turn.narration + "\n\n" + "\n".join(dict.fromkeys(notices))
                        ).strip()})
        except (ValueError, TypeError, KeyError, AttributeError):
            raise TurnRejected("primary_rejected") from None
    # A composed receipt cannot silently disappear or be rewritten before
    # the owning Saved/Ephemeral final acceptance. Present only the visible
    # non-director receipts; existing F7 notices still own director output.
    if n08_receipts:
        final_receipts = {e.id: e for e in next_state.events if e.id in n08_receipts}
        if ({k: e.model_dump_json() for k, e in final_receipts.items()} != n08_receipts):
            raise TurnRejected("primary_rejected")
        from app.services.opportunity_rules import protagonist
        player = protagonist(request.world)
        if player is not None:
            notices = [e.summary for e in next_state.events
                       if e.id in n08_receipts and e.id not in n08_director_ids
                       and e.event_type == "story_event" and player.id in e.known_by_character_ids
                       and e.summary not in turn.narration]
            if notices:
                turn = turn.model_copy(update={"narration": (turn.narration + "\n\n" +
                    "\n".join(dict.fromkeys(notices))).strip()})
    # A voluntary report is a new accepted event, not an automatic grant of
    # knowledge of its underlying lifecycle receipt. Present the exact report
    # only after all settlement stages, without another model request.
    if not planning_only:
        from app.services.director_system_context import REPORT_PREFIX, accepted_visible_receipt_notices
        if any(e.id.startswith(f"turn-{e.turn_index}-{REPORT_PREFIX}")
               and e.turn_index == next_state.turn_index for e in next_state.events):
            from app.services.event_semantics import retained_event_semantics
            report_notices = accepted_visible_receipt_notices(
                request.world, current_state, next_state,
                retained_event_semantics(request.world, next_state),
            )
            additions = [notice for notice in report_notices if notice not in turn.narration]
            if additions:
                turn = turn.model_copy(update={"narration": turn.narration + "\n\n" + "\n".join(additions)})
    if not planning_only and any(e.turn_index==next_state.turn_index
            and e.source_action_id==e.id and e.id.startswith(("urs-","oae2-work-","oae2-gov-"))
            for e in next_state.events):
        from app.services.director_system_context import current_settlement_notices
        from app.services.event_semantics import retained_event_semantics
        additions=[n for n in current_settlement_notices(request.world,current_state,next_state,
            retained_event_semantics(request.world,next_state)) if n not in turn.narration]
        if additions:
            turn=turn.model_copy(update={"narration":turn.narration+"\n\n"+"\n".join(additions)})
    # Replace any model-supplied result with the authoritative F3 projection.
    turn = turn.model_copy(update={"story_result": StateTransitionService.project_story_result(
        request.world, next_state,
    )})
    # F3 and the intervention reconciliation compare complete snapshots. Project
    # the detached runtime ledger only after that exact comparison.
    if director_runtime is not None:
        next_state = project_runtime_metadata_to_legacy_state(next_state, director_runtime)
    turn = normalize_scene_plan(request.world, next_state, turn)
    # Present only actually claimable, player-scoped configured choices.
    # Never expose private goal/pattern IDs or replace ordinary player choices.
    opportunity_entities = definitions(request.world)
    from app.services.director_system_context import INSTITUTION_PREFIXES,PROPOSAL_PREFIX,confirmed_suggestions
    native_suggestions=confirmed_suggestions(request.world,current_state,next_state,turn.choices)
    from app.services.director_system_context import confirmed_ordinary_suggestions
    ordinary_suggestions=confirmed_ordinary_suggestions(request.world,current_state,next_state,turn.choices)
    choices = [choice for choice in turn.choices if not choice.label.strip().startswith(INSTITUTION_PREFIXES)
               and not choice.id.startswith((PROPOSAL_PREFIX,"ordinary-proposal-"))]
    from app.services.urs_transactions import player_choices as rights_choices
    choices.extend(rights_choices(request.world,next_state))
    if opportunity_entities:
        package = resolve_world_profile(request.world.world_bible).rule_package
        reserved_labels = ({rule.label.strip().casefold() for key, rule in package.actions.items()
                            if is_opportunity_rule(request.world, key)} if package is not None else set())
        # Generated choice IDs/labels are not proof of admission. Only the
        # backend may expose the configured claim label, after final settlement.
        choices = [c for c in choices if not c.id.startswith("director-opportunity-")
                   and c.label.strip().casefold() not in reserved_labels]
    for entity in opportunity_entities:
        key = entity.ref.id
        if key in unconfirmed_openings:
            continue
        if claim_available(request.world, next_state, key):
            _, _, rule = config_for(request.world, key)
            choices.append(Choice(id="director-opportunity-" + key, label=rule.label, intent="opportunity"))
        if decline_available(request.world, next_state, key):
            rule = decline_rule_for(request.world, key)
            choices.append(Choice(id="director-opportunity-decline-" + key, label=rule.label,
                                  intent="opportunity"))
    # Preserve ordinary and F7 choices, but model text may not mint a
    # reserved organization command. The local server supplies discoverable
    # entries only for actual members.
    if request.world.world_bible.mechanics.get("eden_oae_organizations") is not None:
        choices = [choice for choice in choices if not choice.id.startswith("oae-command-")
                   and parse_command(choice.label) is None and not choice.label.strip().startswith(("组织演化 ","组织关系 ","组织治理 ","组织权限 "))]
        choices.extend(command_choices(request.world, next_state))
        from app.services.oae2_lifecycle import visible_notices
        from app.services.oae2_membership import visible_notices as social_notices
        from app.services.oae2_governance import visible_notices as governance_notices
        from app.services.oae2_opportunity import PREFIX as WORK_PREFIX
        from app.services.oae2_order_opportunity import PREFIX as ORDER_WORK_PREFIX
        from app.services.oae2_authority import PREFIX as AUTHORITY_PREFIX
        from app.services.oae2_lifecycle import _player
        work_notices=[e.summary for e in next_state.events if e.turn_index==next_state.turn_index
                      and e.id.startswith((WORK_PREFIX,ORDER_WORK_PREFIX,AUTHORITY_PREFIX)) and _player(request.world) in e.known_by_character_ids]
        from app.services.organization_briefing import briefing_notices
        turn,briefing_lines=briefing_notices(request.world,current_state,next_state,turn,
                                             request.player_action,bool(route and route.semantic_story_interaction),choices)
        work_notices.extend(briefing_lines)
        notices = [notice for notice in visible_shift_notices(request.world, next_state)+visible_notices(request.world,next_state)+social_notices(request.world,next_state)+governance_notices(request.world,next_state)+work_notices
                   if notice not in turn.narration]
        if notices:
            turn = turn.model_copy(update={"narration": turn.narration + "\n\n" + "\n".join(notices)})
    from app.services.ame_market import visible_notices as market_notices
    market_reports=[n for n in market_notices(request.world,next_state) if n not in turn.narration]
    if market_reports:
        turn=turn.model_copy(update={"narration":turn.narration+"\n\n"+"\n".join(market_reports)})
    if mechanism_definitions(request.world, next_state):
        private_notices = [notice for notice in mechanism_notices(request.world, next_state)
                           if notice not in turn.narration]
        if private_notices:
            turn = turn.model_copy(update={"narration": turn.narration + "\n\n" + "\n".join(private_notices)})
    if automation_key is not None:
        # Offer another explicit automatic turn only while a current legal
        # candidate exists; do not queue hidden work or overwrite player input.
        from app.services.npl3_automation import select
        try:
            select(request.world,next_state,automation_key,action_scope)
            choices.insert(0,Choice(id="npl3-auto-continue",label="机制 "+automation_key+" 使用",intent="continue"))
        except (ValueError,TypeError,KeyError,StopIteration):
            pass
    for suggestion in [*native_suggestions,*ordinary_suggestions]:
        # Preserve the validated suggestion's identity even when the ordinary
        # rights menu already contains this identical command. Deduplicate the
        # command, not the evidence that the model selected it.
        choices=[c for c in choices if c.label!=suggestion.label]
        choices.append(suggestion)
    # Pacing is a director hint, not persisted narrative authority. Saved
    # history may contain more presentation evidence than ephemeral requests.
    # Keep revision-bound waits in the existing UI clock controls, and legal
    # recovery suggestions in the ordinary catalogue / director prompt.
    # Never append history-dependent control choices to the accepted turn.
    choices=[c for c in choices if not c.id.startswith(("wcr-wait-","wcr-recovery-"))
             and not c.label.strip().startswith("界面行动 ")]
    if choices != turn.choices:
        turn = turn.model_copy(update={"choices": choices})
    final_route: RouteMode = (
        "local" if route is not None and route.mode == "local"
        else "fallback" if model in {"local-fallback", "budget-fallback"}
        else "deepseek"
    )
    record("final_route", final_route)
    record("final_events", "retained", len(newly_accepted_event_ids(current_state, next_state)))
    record("candidate", "ready")
    return CandidateTurn(turn, next_state, warnings, model, cache, runtime,
                         route_decision=route, final_route=final_route, story_patterns=patterns,
                         graded_audits=outcome.graded_audits, contest_audits=outcome.contest_audits,
                         composition_audits=outcome.composition_audits,
                         npl_composition_observations=tuple(n08_observations))
