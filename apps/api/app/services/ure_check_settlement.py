"""U04 controller-owned actual branch preflight; no state write or draw during planning."""
from hashlib import sha256
import json

from app.domain.actions import ActionRequest, ActionProposal, RuleActionPayload
from app.domain.entities import EntityRef
from app.services.rule_engine import (
    ActionRule, GradedActionRule, EntityState, MechanicsState, RuleActionRequest,
    RuleError, execute_action, validate_layered_values,
)
from app.services.ure_check_runtime import (
    ChannelBinding, ReviewedGradedBinding, ReachableBranch,
    prepare_graded_runtime, resolve_preflighted_graded_runtime,
)
from app.services.world_profile import resolve_world_profile


def _digest(value):
    return sha256(json.dumps(value, sort_keys=True, ensure_ascii=True,
                             separators=(",", ":"), allow_nan=False).encode("ascii")).hexdigest()


def plan_graded_action(world, state, request, proposal, *, scope):
    """Preflight ALL reachable settlements on detached actual F2 mechanics."""
    package = resolve_world_profile(world.world_bible).rule_package
    if package is None or not isinstance(proposal.payload, RuleActionPayload):
        raise RuleError("graded action needs valid configured rule")
    rule_id = proposal.payload.rule_id
    rule = package.actions.get(rule_id)
    if not isinstance(rule, GradedActionRule):
        raise RuleError("graded action not configured")
    from app.services.opportunity_rules import is_opportunity_rule
    from app.services.ure_cohort_initialization import is_cohort_promotion_rule
    if is_opportunity_rule(world, rule_id) or is_cohort_promotion_rule(world, rule_id):
        raise RuleError("graded action cannot compose reserved settlement authorities")
    actors = [c for c in world.world_bible.characters if c.name == world.protagonist_name]
    if (len(actors) != 1 or request.actor_ref != EntityRef(kind="character", id=actors[0].id)
            or request.intent.strip() != rule.label.strip()
            or proposal.rationale.strip() != rule.label.strip()):
        raise RuleError("graded action requires explicit player intent and actor")
    params = proposal.payload.parameters
    if params and not (len(params) == 1 and params[0].key == "importance"
            and type(params[0].value) is int and 1 <= params[0].value <= 5):
        raise RuleError("graded parameters unsupported")
    proposal = proposal.model_copy(update={"payload": RuleActionPayload(rule_id=rule_id)})
    spec = rule.graded_check
    # The existing caller is responsible for authenticating the world and
    # save scope. A config digest binds that input; it does not grant review.
    binding = ReviewedGradedBinding(world.id, rule_id, spec.mode, spec.probability_policy,
        tuple(ChannelBinding(c.source_rule_id, c.partial_difficulty_ticks) for c in spec.channels),
        _digest(package.model_dump(mode="json")))
    prepared = prepare_graded_runtime(world, state, request, proposal, binding,
                                     scope=scope, attempt_id=request.action_id)
    distribution = prepared.probe.distribution
    if distribution is None:
        raise RuleError("graded check blocked or insufficient data")
    actor = request.actor_ref.storage_key
    raw = state.entity_attributes[actor]
    if set(raw) != set(package.attributes):
        raise RuleError("graded actor requires exact materialized attributes")
    for key, value in raw.items():
        package.attributes[key].check(value)
    current = MechanicsState(entities={actor: EntityState(
        attributes=raw, location_id=state.current_location_id)})
    action = RuleActionRequest(rule_id=rule_id, actor_id=actor)
    candidates = {}
    branches = []
    for grade in distribution.reachable():
        settlement = getattr(spec, grade)
        branch_rule = ActionRule.model_validate({
            **rule.model_dump(exclude={"graded_check", "objective_check", "objective_parameter_evidence"}),
            "costs": settlement.costs, "success_effects": settlement.effects,
            "minutes": settlement.minutes,
        })
        detached = package.model_copy(update={"actions": {**package.actions, rule_id: branch_rule}})
        candidate = execute_action(detached, current, action, seed=0)
        if candidate.status != "success" or (candidate.minutes == 0 and candidate.state == current):
            raise RuleError("graded branch rejected: " + grade + ":" + candidate.reason)
        after = candidate.state.entities[actor].attributes
        validate_layered_values(package, after)
        branches.append(ReachableBranch(grade, _digest([
            rule_id, actor, state.current_location_id, raw, after,
            settlement.model_dump(mode="json"), candidate.minutes,
        ])))
        candidates[grade] = candidate
    return binding, prepared, tuple(branches), candidates


def settle_graded_action(world, state, request, proposal, *, scope):
    binding, _, branches, candidates = plan_graded_action(
        world, state, request, proposal, scope=scope)
    proposal = proposal.model_copy(update={"payload": RuleActionPayload(rule_id=binding.action_rule_id)})
    receipt = resolve_preflighted_graded_runtime(world, state, request, proposal, binding,
        scope=scope, attempt_id=request.action_id, branches=branches)
    return candidates[receipt.receipt.grade], receipt


def outcome_for_grade(grade):
    return {"executed_failure": "failure", "partial": "partial", "success": "success"}[grade]


def probe_graded_option(world, state, rule_id, rule, actor_id, scope):
    if scope == ("ephemeral",):
        replay_scope = ("ephemeral", "ephemeral")
    elif isinstance(scope, tuple) and len(scope) >= 2 and scope[0] == "saved":
        replay_scope = ("saved", scope[1])
    else:
        return False
    location = EntityRef(kind="location", id=state.current_location_id)
    request = ActionRequest(action_id="graded-option-probe", intent=rule.label,
        actor_ref=EntityRef(kind="character", id=actor_id), location_ref=location,
        requested_by="player", expected_turn_index=state.turn_index, rule_version=1)
    proposal = ActionProposal(proposal_id="graded-option-probe", action_id=request.action_id,
        action_kind="player.rule", location_ref=location, rationale=rule.label,
        payload=RuleActionPayload(rule_id=rule_id))
    plan_graded_action(world, state, request, proposal, scope=replay_scope)
    return True


def graded_event_summary(receipt, minutes):
    """Bounded public correlation only, never expose raw capability or hidden inputs."""
    i = receipt.identity
    return (f"【URE Check-graded-v1；grade={receipt.receipt.grade}；"
            f"minutes={minutes}；s={i.snapshot_digest}；c={i.configuration_digest}；r={receipt.commitment}】")
