"""F8-INTENT: bounded, snapshot-bound ordinary action options.

No option is stored or issued by a model. Recompute the exact permitted pool
at submission; the existing F2/F3 path, not this preflight, settles effects.
"""
import json
import re
from hashlib import sha256

from app.schemas import GameTurnRequest, StructuredActionOption, StructuredActionSelection, StructuredActionTarget, StructuredFactionActionTarget
from app.services.decision_router import ActionRoute
from app.services.opportunity_rules import (
    is_opportunity_rule, match_opportunity_rule, opportunity_rule_candidate,
)
from app.services.rule_engine import (
    ActionRule, MechanicsState, EntityState as MechanicsEntityState, RuleActionRequest,
    execute_action, resolve_objective_check, is_v2_check, probe_v2_check,
    protected_layered_keys, validate_layered_values, GradedActionRule,
    DirectedContestActionRule, ReviewedProductionActionRule, ReviewedAllocationActionRule,
    ReviewedEvolutionActionRule, ReviewedCompositionActionRule,
)
from app.services.state_engine import resolve_npc_presence
from app.services.state_transition import CURRENT_WORLD_STATE_SCHEMA_VERSION
from app.services.task_routing import classify_player_task
from app.services.world_profile import resolve_world_profile
from app.services.ure_cohort_initialization import validate_cohort_snapshot, is_cohort_promotion_rule, promotion_candidate

MAX_OPTIONS = 18
_ACTION_SNAPSHOT_RUNTIME_FIELDS = frozenset({
    "model_usage", "model_usage_total_calls", "total_estimated_cost_usd",
    "unpriced_model_calls", "budget_enabled", "budget_limit_usd",
    "budget_tracking_started_turn", "budget_spent_usd", "budget_unpriced_calls",
})


def _action_snapshot(state):
    """Bind options to game facts, not provider-usage or budget bookkeeping."""
    payload = state.model_dump(mode="json")
    for field in _ACTION_SNAPSHOT_RUNTIME_FIELDS:
        payload.pop(field, None)
    return payload


def _action_world_snapshot(world, state):
    """Canonicalize the immutable world by removing only verified runtime projections."""
    from app.services.oae2_lifecycle import strip_projection
    from app.services.npl3_spawn import PREFIX as SPAWN_PREFIX, SLOT_PREFIX
    from app.services.oae_organization import CONFIG as OAE
    base = strip_projection(world, state)
    bible = base.world_bible
    keep = lambda item: not item.id.startswith((SPAWN_PREFIX, SLOT_PREFIX))
    mechanics = dict(bible.mechanics)
    organization = mechanics.get(OAE)
    if isinstance(organization, dict):
        rows = dict(organization.get("organizations", {}))
        rows = {key: value for key, value in rows.items()
                if not key.startswith((SPAWN_PREFIX, SLOT_PREFIX))}
        mechanics[OAE] = {**organization, "organizations": rows}
    stable_bible = bible.model_copy(update={
        "characters": [item for item in bible.characters if keep(item)],
        "factions": [item for item in bible.factions if keep(item)],
        "locations": [item for item in bible.locations if keep(item)],
        "mechanics": mechanics,
    })
    return base.model_copy(update={"world_bible": stable_bible}).model_dump(mode="json")


def registered_consumer_for_rule(rule, *, player_entry_present=False):
    """Return the exact existing F2/URE consumer, never a descriptive catalogue-only row."""
    if isinstance(rule, ReviewedAllocationActionRule):
        return "ure_allocation_consumer.settle_allocation"
    if isinstance(rule, ReviewedProductionActionRule):
        return "ure_production_adapter.settle_production"
    if isinstance(rule, ReviewedEvolutionActionRule):
        return "ure_composition_trusted.settle_reviewed_evolution"
    if isinstance(rule, ReviewedCompositionActionRule):
        return ("npl_composition_executor+ure_composition_trusted.settle_reviewed_composition"
                if player_entry_present else "ure_composition_trusted.settle_reviewed_composition")
    if isinstance(rule, GradedActionRule):
        return "f2.rule_package_action_handler.graded_check"
    if isinstance(rule, DirectedContestActionRule):
        return "f2.rule_package_action_handler.directed_contest"
    if type(rule) is ActionRule:
        return ("npl_composition_executor.complete_player_stage" if player_entry_present
                else "f2.rule_package_action_handler")
    return None


def _digest(value):
    return sha256(json.dumps(value, sort_keys=True, ensure_ascii=False,
                             separators=(",", ":")).encode("utf-8")).hexdigest()


def _fixed_target(world, target_key):
    if target_key is None:
        return None
    kind, identifier = target_key.split(":", 1)
    if kind == "character":
        return StructuredActionTarget(character_id=identifier,
            name=next(c.name for c in world.world_bible.characters if c.id == identifier))
    if kind == "faction":
        return StructuredFactionActionTarget(faction_id=identifier,
            name=next(f.name for f in world.world_bible.factions if f.id == identifier))
    raise ValueError("unknown fixed structured target")


def _reviewed_boolean_gate_transition(world, package, action_id, rule):
    """Admit only bounded, checked actor toggles that gate a reviewed contest.

    This is an explicit F8 button-selection exception, not a free-text routing
    grant. F2/F3 still revalidate the complete rule and commit its effects.
    """
    if (is_cohort_promotion_rule(world, action_id)
            or isinstance(rule, (GradedActionRule, DirectedContestActionRule))
            or not is_v2_check(rule)
            or rule.requires_target or rule.same_location
            or not 1 <= rule.minutes <= 60
            or rule.success_percent != 100
            or rule.conditions or rule.costs or rule.failure_effects
            or rule.objective_work is not None
            or rule.objective_work_gate is not None
            or rule.objective_allocation_gate is not None
            or rule.objective_contest is not None
            or rule.objective_parameter_evidence):
        return False
    if not rule.success_effects:
        return False

    changed = []
    for effect in rule.success_effects:
        attribute = package.attributes.get(effect.attribute)
        if (effect.role != "actor" or effect.op != "set"
                or type(effect.value) is not bool
                or attribute is None or attribute.kind != "boolean"):
            return False
        changed.append(effect.attribute)
    if len(changed) != len(set(changed)):
        return False

    # The boolean must be an actual actor-side condition of a distinct
    # DirectedContestActionRule. Arbitrary boolean writes remain withheld.
    reviewed_gate_attributes = {
        condition.attribute
        for other_id, other in package.actions.items()
        if other_id != action_id and isinstance(other, DirectedContestActionRule)
        for condition in other.conditions
        if condition.role == "actor"
        and condition.op in {"eq", "ne"}
        and type(condition.value) is bool
        and (spec := package.attributes.get(condition.attribute)) is not None
        and spec.kind == "boolean"
    }
    return bool(changed) and set(changed).issubset(reviewed_gate_attributes)


def _reviewed_catalogue_action(world, package, action_id, rule):
    """Allow structured discovery for reviewed rule types with real consumers."""
    if isinstance(rule, (
        GradedActionRule, DirectedContestActionRule, ReviewedAllocationActionRule,
        ReviewedEvolutionActionRule, ReviewedCompositionActionRule, ReviewedProductionActionRule,
    )):
        return True
    return _reviewed_boolean_gate_transition(world, package, action_id, rule)


def _probe_reviewed_allocation(world, state, rule, actor_key):
    """Detached U08 preflight using the same reviewed stock and claim inputs as F2."""
    from app.services.ure_allocation import AllocationClaim, AllocationRequest, resolve_allocation, verify_allocation
    from app.services.ure_math import Quantity
    spec = rule.reviewed_allocation
    actor_values = state.entity_attributes.get(actor_key, {})
    actual = actor_values.get(spec.resource_attribute)
    if type(actual) is not int:
        return False
    effective = min(actual, spec.stock_ticks)
    if effective <= 0:
        return False
    claims = tuple(AllocationClaim(
        item.claimant_key, item.demand_ticks, item.capacity_ticks,
        item.reserved_ticks, item.eligible, item.priority,
    ) for item in spec.claimants)
    request = AllocationRequest(
        spec.resource_attribute,
        Quantity(effective, 1, spec.resource_unit),
        Quantity(min(effective, spec.capacity_ticks), 1, spec.resource_unit),
        claims, spec.policy, 1,
    )
    result = resolve_allocation(request)
    if verify_allocation(request, result) != result:
        return False
    granted = sum(item.granted_ticks for item in result.shares)
    if granted <= 0 or granted > effective or granted > min(effective, spec.capacity_ticks):
        return False
    for share in result.shares:
        values = state.entity_attributes.get(share.claimant_key)
        if values is None or type(values.get(spec.resource_attribute)) is not int:
            return False
        if values[spec.resource_attribute] + share.granted_ticks > 2_147_483_647:
            return False
    return True


def _execution_replay_scope(scope):
    if scope and scope[0] == "saved" and len(scope) >= 2:
        return ("saved", str(scope[1]))
    if scope and scope[0] == "ephemeral":
        return ("ephemeral", "ephemeral")
    raise ValueError("reviewed URE preview requires a saved or ephemeral scope")


def _probe_reviewed_evolution(world, state, package, action_id, rule, scope):
    from app.services.ure_composition_trusted import absolute_minute, settle_reviewed_evolution
    attempt_id = _digest({"preview": "evolution", "scope": scope, "action": action_id,
                          "snapshot": _action_snapshot(state)})
    settlement = settle_reviewed_evolution(
        package, state, action_id, owner_key=rule.reviewed_evolution.owner_key,
        absolute_start_minute=absolute_minute(state), replay_scope=_execution_replay_scope(scope),
        attempt_id=attempt_id,
    )
    return settlement.accepted


def _probe_reviewed_composition(world, state, package, action_id, actor_key, scope,
                                 review_receipt=None):
    from app.services.ure_composition_trusted import settle_reviewed_composition
    attempt_id = _digest({"preview": "composition", "scope": scope, "action": action_id,
                          "snapshot": _action_snapshot(state)})
    settlement = settle_reviewed_composition(
        world, package, state, action_id, actor_key=actor_key,
        replay_scope=_execution_replay_scope(scope), attempt_id=attempt_id,
        review_receipt=review_receipt,
    )
    return settlement.accepted


def _probe_reviewed_production_v1(world, state, package, action_id, rule, actor_key, values, scope):
    from hashlib import sha256
    import json
    from app.services.ure_production_adapter import (
        reviewed_plan, production_inventory, build_replay_identity, plan_digest, settle_production,
    )
    plan = reviewed_plan(rule.reviewed_production, package.attributes)
    if plan.multi is not None:
        return False
    inventory = production_inventory(plan, values)
    snapshot = sha256(json.dumps(
        {"world": world.id, "turn": state.turn_index,
         "values": {key: values.get(key) for key in plan.world_keys()}},
        sort_keys=True, separators=(",", ":"), allow_nan=False,
    ).encode("utf-8")).hexdigest()
    attempt_id = _digest({"preview": "production", "scope": scope, "action": action_id,
                          "snapshot": _action_snapshot(state)})
    identity = build_replay_identity(
        world_id=world.id, scope=_execution_replay_scope(scope), attempt_id=attempt_id, actor_key=actor_key,
        plan=plan, snapshot_digest=snapshot, configuration_digest=plan_digest(plan),
    )
    probe, settled = settle_production(
        plan, inventory, batches=rule.reviewed_production.requested_batches,
        identity=identity,
    )
    return probe.status == "ready" and settled is not None


def _action_options(world, state, scope, *, contest_review=None, include_cohort_promotions: bool, rule_keys=None, catalogue=False):
    """Build one bounded option pool; F5 promotion admission is explicitly opt-in."""
    if (state.schema_version != CURRENT_WORLD_STATE_SCHEMA_VERSION
            or not state.current_location_id
            or sum(l.id == state.current_location_id for l in world.world_bible.locations) != 1):
        return ()
    actors = [c for c in world.world_bible.characters if c.name == world.protagonist_name]
    if len(actors) != 1 or sum(c.id == actors[0].id for c in world.world_bible.characters) != 1:
        return ()
    package = resolve_world_profile(world.world_bible).rule_package
    if package is None:
        return ()
    actor_key = "character:" + actors[0].id
    values = state.entity_attributes.get(actor_key, {})
    if set(values) != set(package.attributes):
        return ()
    try:
        validate_cohort_snapshot(world, state)
        for key, value in values.items():
            package.attributes[key].check(value)
        # Match F2/F3's pre-sanitization contract for opt-in protected
        # attributes. Do not issue a pool from a corrupt NPC/faction snapshot.
        if protected_layered_keys(package):
            entity_keys = {
                *(f"character:{item.id}" for item in world.world_bible.characters),
                *(f"faction:{item.id}" for item in world.world_bible.factions),
            }
            for key in sorted(entity_keys):
                validate_layered_values(package, state.entity_attributes.get(key, {}))
    except (ValueError, TypeError, KeyError):
        return ()
    from app.services import npl_dsl_compiler as npl_compiler
    from app.services.npl_composition_executor import probe_player_entry
    try:
        player_entries = {p.player_rule: p for p in npl_compiler.activation_plans(world) if p.player_rule}
    except (ValueError, TypeError, KeyError):
        return ()
    eligible = []
    withdrawal = None
    from app.services.npl_constraints_scheduling import rule_available as n05_rule_available
    from app.services.npl_environment_task import rule_available
    from app.services.npl3_effects import ability_rule_available
    for key, rule in sorted(package.actions.items()):
        if rule_keys is not None and key not in rule_keys:
            continue
        if registered_consumer_for_rule(rule, player_entry_present=key in player_entries) is None:
            continue
        try:
            if not ability_rule_available(world,state,actors[0].id,key):
                continue
        except (ValueError,TypeError,KeyError,StopIteration):
            continue
        if (not rule_available(world, state, key, state.current_location_id)
                or not n05_rule_available(world, state, key, state.current_location_id)):
            continue
        if key in player_entries:
            # The explicit reviewed transfer target is not arbitrary free
            # text or an inferred JEV target. Only actual structured choices.
            if scope[0] == "semantic_intent":
                continue
            plan = player_entries[key]
            try:
                probe_player_entry(world, state, plan)
            except (ValueError, TypeError, KeyError):
                continue
            eligible.append((key, rule, plan.player_target))
            if len(eligible) > MAX_OPTIONS:
                return ()
            continue
        if isinstance(rule, DirectedContestActionRule):
            from app.services.ure_contest_public_runtime import probe_contest_option
            target_key = probe_contest_option(world, state, contest_review, scope, key)
            if target_key is not None:
                eligible.append((key, rule, target_key))
                if len(eligible) > MAX_OPTIONS:
                    return ()
            exit_target = probe_contest_option(world, state, contest_review, scope, key, disengage=True)
            if exit_target is not None:
                withdrawal = exit_target
            continue
        # F7 owns reserved opportunities, including zero-time refusal and
        # gated claims. Its exact lifecycle validation is mandatory, not a
        # bypass through the ordinary label or effect policy.
        if is_opportunity_rule(world, key):
            try:
                match = match_opportunity_rule(world, rule.label)
                if match is None or match[0] != key or rule.label != rule.label.strip():
                    continue
                lifecycle = opportunity_rule_candidate(world, state, key, state.turn_index + 1)
                if lifecycle.entity_states == state.entity_states:
                    continue
                mechanics = MechanicsState(entities={actor_key: MechanicsEntityState(
                    location_id=state.current_location_id, attributes=dict(values))})
                probe = execute_action(package, mechanics,
                    RuleActionRequest(rule_id=key, actor_id=actor_key), seed=0)
                if probe.status != "success":
                    continue
            except (ValueError, TypeError, KeyError):
                continue
            eligible.append((key, rule, None))
            if len(eligible) > MAX_OPTIONS:
                return ()
            continue
        # Cohort promotion is a distinct F5 authority. It may be shown as a
        # public option only through its own reviewed candidate validator and
        # deterministic V2 probe; never let the generic F8 candidate route admit it.
        if is_cohort_promotion_rule(world, key):
            if not include_cohort_promotions:
                continue
            try:
                if not is_v2_check(rule):
                    continue
                promotion_candidate(world, state, key, state.turn_index + 1)
                mechanics = MechanicsState(entities={actor_key: MechanicsEntityState(
                    location_id=state.current_location_id, attributes=dict(values))})
                if not probe_v2_check(package, mechanics, RuleActionRequest(
                        rule_id=key, actor_id=actor_key)):
                    continue
            except (ValueError, TypeError, KeyError):
                continue
            eligible.append((key, rule, None))
            if len(eligible) > MAX_OPTIONS:
                return ()
            continue

        # General target selection and arbitrary parameters remain withheld.
        contest = rule.objective_contest
        if ((contest is None and (rule.requires_target or rule.same_location))
                or rule.objective_allocation_gate is not None
                or rule.label != rule.label.strip() or not (isinstance(rule, GradedActionRule) or rule.minutes or rule.costs or rule.success_effects or rule.failure_effects)):
            continue
        # Defensive invariant: promotion actions were handled only by the
        # dedicated F5 branch above, never by generic local/JEV admission.
        if is_cohort_promotion_rule(world, key):
            continue
        policy = classify_player_task(GameTurnRequest(world=world, world_state=state, player_action=rule.label))
        ordinary_candidate = (
            policy.route in {"local", "jev"} and policy.candidate is not None
            and policy.candidate.action_id == key
        )
        reviewed_gate_transition = _reviewed_catalogue_action(world, package, key, rule)
        if not ordinary_candidate and not reviewed_gate_transition:
            continue
        # JEV is unnecessary for interpreting an exact server-authored option;
        # the player explicitly selected it, not an ambiguous natural-language intent.
        if ordinary_candidate and policy.route == "jev" and not 0 < rule.success_percent < 100:
            continue
        try:
            # Deterministic detached eligibility probe only. The executor
            # repeats the actual legality and commits via F3, not this result.
            mechanics = MechanicsState(entities={actor_key: MechanicsEntityState(
                location_id=state.current_location_id, attributes=dict(values))})
            target_key = None
            if contest is not None:
                target_key = contest.target_key
                if (target_key == actor_key
                        or sum(c.id == contest.target_character_id for c in world.world_bible.characters) != 1
                        or not any(p.character_id == contest.target_character_id
                                   and p.location_id == state.current_location_id
                                   for p in resolve_npc_presence(world, state.day_index,
                                                                state.minute_of_day, state.npc_travel))):
                    continue
                target_values = state.entity_attributes.get(target_key, {})
                if set(target_values) != set(package.attributes):
                    continue
                for attr, value in target_values.items():
                    package.attributes[attr].check(value)
                mechanics.entities[target_key] = MechanicsEntityState(
                    location_id=state.current_location_id, attributes=dict(target_values))
            # Force each reachable branch only on a detached eligibility
            # package. Never preview the real F3 seed, expose a predicted
            # outcome, or pass this altered rule into actual execution.
            if isinstance(rule, ReviewedCompositionActionRule):
                if not _probe_reviewed_composition(
                        world, state, package, key, actor_key, scope, contest_review):
                    continue
            if isinstance(rule, ReviewedEvolutionActionRule):
                if not _probe_reviewed_evolution(world, state, package, key, rule, scope):
                    continue
            if isinstance(rule, ReviewedAllocationActionRule):
                if not _probe_reviewed_allocation(world, state, rule, actor_key):
                    continue
            if isinstance(rule, ReviewedProductionActionRule) and rule.reviewed_production.version == 1:
                if not _probe_reviewed_production_v1(
                        world, state, package, key, rule, actor_key, values, scope):
                    continue
            if isinstance(rule, GradedActionRule):
                from app.services.ure_check_settlement import probe_graded_option
                if not probe_graded_option(world, state, key, rule, actors[0].id, scope):
                    continue
                eligible.append((key, rule, None))
                if len(eligible) > MAX_OPTIONS:
                    return ()
                continue
            if isinstance(rule, ReviewedProductionActionRule) and rule.reviewed_production.version == 2:
                from app.services.ure_production_adapter import probe_reviewed_multi_rule
                if probe_reviewed_multi_rule(rule, package.attributes, values, actor_key).status != "ready":
                    continue
                eligible.append((key, rule, None))
                if len(eligible) > MAX_OPTIONS:
                    return ()
                continue
            if is_v2_check(rule):
                if not probe_v2_check(package, mechanics, RuleActionRequest(rule_id=key, actor_id=actor_key)):
                    continue
                eligible.append((key, rule, None))
                if len(eligible) > MAX_OPTIONS:
                    return ()
                continue
            check = resolve_objective_check(package, rule, values)
            outcomes = ([100 if check.success else 0] if check is not None else
                        [0, 100] if 0 < rule.success_percent < 100 else [rule.success_percent])
            legal = True
            for chance in outcomes:
                # Reviewed objective checks own their deterministic outcome;
                # do not replace their authored parameters or probability.
                branch_package = package
                if check is None and contest is None and rule.objective_work is None:
                    branch_rule = rule.model_copy(update={"success_percent": chance})
                    branch_package = package.model_copy(update={"actions": {
                        **package.actions, key: branch_rule}})
                probe = execute_action(branch_package, mechanics,
                    RuleActionRequest(rule_id=key, actor_id=actor_key, target_id=target_key), seed=0)
                expected = "success" if chance == 100 else "failure"
                if probe.status != expected or (probe.minutes == 0 and probe.state == mechanics):
                    legal = False
                    break
            if not legal:
                continue
        except (ValueError, TypeError, KeyError):
            continue
        eligible.append((key, rule, target_key))
        if len(eligible) > MAX_OPTIONS:
            return ()
    if len(eligible) + (withdrawal is not None) > MAX_OPTIONS:
        return ()
    if not eligible and withdrawal is None:
        return ()
    bound = _digest({"version": 1, "scope": scope, "world": _action_world_snapshot(world, state),
                     "snapshot": _action_snapshot(state), **({"catalogue":1} if catalogue else {})})
    options = tuple(StructuredActionOption(
        selection=StructuredActionSelection(action_id=key, revision=state.turn_index,
            option_id=_digest({"bound": bound, "action_id": key,
                               **({"target": target_key} if target_key is not None else {})})),
        label=rule.label + "（剧情组合）" if key in player_entries else rule.label,
        minutes=rule.minutes,
        target=_fixed_target(world, target_key),
        minutes_are_limit=True if (isinstance(rule, GradedActionRule) or rule.objective_work is not None
                                  or target_key is not None or (isinstance(rule, ReviewedProductionActionRule)
                                  and rule.reviewed_production.version == 2)) else None,
    ) for key, rule, target_key in eligible)
    if withdrawal is not None:
        from app.services.ure_contest_disengagement import withdrawal_identity
        withdrawal_id, withdrawal_label = withdrawal_identity(package)
        options += (StructuredActionOption(
            selection=StructuredActionSelection(action_id=withdrawal_id, revision=state.turn_index,
                option_id=_digest({"bound": bound, "action_id": withdrawal_id, "target": withdrawal})),
            label=withdrawal_label, minutes=0, target=_fixed_target(world, withdrawal)),)
    return options


def action_options(world, state, scope, *, contest_review=None):
    """Return ordinary F8 options only; Cohort Promotion has its own response group."""
    return _action_options(
        world, state, scope, contest_review=contest_review,
        include_cohort_promotions=False,
    )


def action_option_groups(world, state, scope, *, contest_review=None):
    """Return ordinary F8 options and the dedicated F5 Cohort Promotion pool."""
    combined = _action_options(
        world, state, scope, contest_review=contest_review,
        include_cohort_promotions=True,
    )
    ordinary = []
    cohort_promotions = []
    for option in combined:
        if is_cohort_promotion_rule(world, option.selection.action_id):
            cohort_promotions.append(option)
        else:
            ordinary.append(option)
    return tuple(ordinary), tuple(cohort_promotions)


def catalogue_page(world,state,scope,*,page=0,query="",contest_review=None):
    """Bounded page of reviewed definitions, using the same preflight.
    Empty windows can still have a next page. No guessed target or outcome.
    """
    package=resolve_world_profile(world.world_bible).rule_package
    if package is None:
        return (),(),None
    query=query.strip().casefold()
    keys=[k for k,r in sorted(package.actions.items()) if not query or query in r.label.casefold() or query in k.casefold()]
    size=16
    subset=keys[page*size:(page+1)*size]
    combined=_action_options(world,state,scope,contest_review=contest_review,include_cohort_promotions=True,
                             rule_keys=set(subset),catalogue=True)
    ordinary=tuple(o for o in combined if not is_cohort_promotion_rule(world,o.selection.action_id))
    promotions=tuple(o for o in combined if is_cohort_promotion_rule(world,o.selection.action_id))
    return ordinary,promotions,page+1 if (page+1)*size<len(keys) else None


def resolve_selection(world, state, selection, scope, *, contest_review=None,
                      source_entry="structured_ui"):
    if selection.revision != state.turn_index:
        return None
    package = resolve_world_profile(world.world_bible).rule_package
    if package is None:
        return None
    # Determine which snapshot-bound identity namespace was supplied before
    # probing eligibility. A rejected shortcut must not be probed a second
    # time as a catalogue action. These candidate hashes grant no authority:
    # the selected namespace must still produce the exact eligible option.
    bound = _digest({"version": 1, "scope": scope, "world": _action_world_snapshot(world, state),
                     "snapshot": _action_snapshot(state), "catalogue": 1})
    targets = [None, *(f"character:{c.id}" for c in world.world_bible.characters),
               *(f"faction:{f.id}" for f in world.world_bible.factions)]
    catalogue = any(selection.option_id == _digest({
        "bound": bound, "action_id": selection.action_id,
        **({"target": target} if target is not None else {}),
    }) for target in targets)
    keys = None
    if catalogue:
        from app.services.ure_contest_disengagement import withdrawal_identity
        withdraw, _ = withdrawal_identity(package)
        keys = ({k for k, r in package.actions.items() if isinstance(r, DirectedContestActionRule)}
                if selection.action_id == withdraw else {selection.action_id})
    matches = [o for o in _action_options(
        world, state, scope, contest_review=contest_review,
        include_cohort_promotions=True, rule_keys=keys, catalogue=catalogue,
    ) if o.selection == selection]
    if len(matches) != 1:
        return None
    selected = matches[0]
    from app.services.ure_contest_disengagement import withdrawal_identity
    withdrawal_id, _ = withdrawal_identity(package)
    disengage = selection.action_id == withdrawal_id
    action_id = selection.action_id
    if disengage:
        from app.services.ure_contest_public_runtime import validate_contest_world_binding
        record = validate_contest_world_binding(world, contest_review)
        action_id = record.plan.config.rule_id
    directed = isinstance(package.actions.get(action_id), DirectedContestActionRule)
    from app.services.npl_composition_executor import player_plan_for_rule
    plan = player_plan_for_rule(world, action_id)
    rule = package.actions.get(action_id)
    consumer_id = registered_consumer_for_rule(rule, player_entry_present=plan is not None)
    if consumer_id is None:
        return None
    from app.services.decision_router import action_binding_for_option
    binding = action_binding_for_option(
        world, state, selected, scope=scope, source_entry=source_entry,
        consumer_id=consumer_id, capability_id=action_id, player_plan=plan,
    )
    if binding is None:
        return None
    return ActionRoute(mode="local", reason="deterministic_rule",
        action_id=action_id, action_label=selected.label, contest_disengage=disengage,
        confidence=1.0, model="local-rule-engine", task_category="structured_intent",
        initial_route="local", eligibility_reason="structured_rule_intent",
        npl_player_program=plan.program.program_id if plan else None,
        npl_player_target=plan.player_target if plan else None,
        contest_target_key=(("faction:" + selected.target.faction_id if isinstance(selected.target, StructuredFactionActionTarget)
                            else "character:" + selected.target.character_id) if directed and selected.target else None),
        binding=binding)


# 01C first finite slice: only affirmative, short, single-intent paraphrases
# outside the old exact grammar. No arbitrary target or parameter is offered.
# This lexical fence is conservative admission, not a general language parser.
_SEMANTIC_PREFIXES = ("我想", "我要", "我选择", "i want to ", "i choose to ")
_SEMANTIC_UNSAFE = (
    "不", "别", "拒绝", "取消", "停止", "如果", "假如", "除非", "是否", "怎么",
    "为何", "为什么", "什么", "能否", "可否", "能不能", "可不可以", "会不会",
    "先", "再", "然后", "接着", "同时", "并且", "或者", "还是", "和", "以及",
    "分钟", "小时", "天", "次", "份", "全部", "一半", "杀", "毁", "攻击", "宣战",
    " if ", " unless ", " and ", " or ", " then ", " before ", " after ",
    " not ", " never ", " how ", " why ", " what ", " whether ", " can ",
    " kill ", " attack ", " destroy ", " all ", " half ", " minute ", " hour ",
)


def _semantic_intent_keys(request, *, extended=False):
    """Read-only ordinary candidates for an affirmative unrecognized phrase.

    Preserve all old exact, ambiguous, complex and narrative classifications.
    Do not promote special actions, even if they are selectable by an explicit
    trusted button. The pool uses the same complete snapshot and detached F2
    eligibility as structured submission. Large pools are relevance-ranked;
    an empty or tied cutoff is withheld for player clarification.
    """
    from app.services.decision_router import explicit_nonexecution_intent, explicit_scene_observation
    category = classify_player_task(request).category
    if explicit_nonexecution_intent(request.player_action) or explicit_scene_observation(request.player_action):
        return ()
    if category != "unknown" and not (extended and category == "narrative"):
        return ()
    text = request.player_action.strip().casefold()
    if extended:
        # Widen only the surface grammar, not authority or the candidate pool.
        text = text.rstrip("。.!！").strip()
        prefixes = (*_SEMANTIC_PREFIXES, "我准备", "我打算", "帮我", "请帮我", "请", "去", "开始")
        prefix = next((p for p in prefixes if text.startswith(p)), None)
        if len(text) > 180:
            return ()
        phrase = text[len(prefix):].strip() if prefix else text
        if not re.fullmatch(r"[\u4e00-\u9fff]{1,80}|[\u4e00-\u9fff]{1,40}[，,][\u4e00-\u9fff]{1,40}|[a-z]+(?: [a-z]+){0,23}", phrase):
            return ()
    else:
        prefix = next((p for p in _SEMANTIC_PREFIXES if text.startswith(p)), None)
        if prefix is None:
            return ()
        phrase = text[len(prefix):].strip()
        if not re.fullmatch(r"[\u4e00-\u9fff]{1,24}|[a-z]+(?: [a-z]+){0,7}", phrase):
            return ()
    lexical_phrase=phrase[1:] if extended and phrase.startswith("先") else phrase
    padded = " " + lexical_phrase + " "
    if any(marker in padded for marker in _SEMANTIC_UNSAFE):
        return ()
    if any(c.name.strip() and c.name.strip().casefold() in phrase
           for c in request.world.world_bible.characters):
        return ()
    package = resolve_world_profile(request.world.world_bible).rule_package
    if package is None:
        return ()
    # A two-clause paraphrase can name a single action twice, but distinct
    # reviewed rule labels across its clauses are evidence of multiple actions.
    if extended and re.search("[，,]",phrase):
        clauses=re.split("[，,]",phrase)
        named={key for key,rule in package.actions.items()
               if any(rule.label.casefold() in clause for clause in clauses)}
        if len(named)>1:
            return ()
    # Filter semantic authority before the shared bounded F8 preflight. An
    # otherwise valid special-purpose button must not crowd ordinary rules out
    # of this pool, nor become an implicitly authorized model selection.
    keys = _semantic_rule_keys(request, package)
    if not keys:
        return ()
    ranked_keys = _rank_semantic_rule_keys(package, keys, phrase.casefold(), limit=16)
    return tuple(sorted(ranked_keys)) if ranked_keys is not None else ()


def semantic_intent_discovery(request):
    """WP1: discover reviewed ordinary intent before testing current eligibility.

    Only the existing conservative actor-only semantic authority is considered.
    A discovered row is never a capability grant or an executable F8 selection.
    """
    keys = _semantic_intent_keys(request, extended=True)
    if not keys:
        return ()
    package = resolve_world_profile(request.world.world_bible).rule_package
    if package is None:
        return ()
    return tuple((key, package.actions[key].label, package.actions[key].minutes)
                 for key in keys)


def semantic_intent_options(request, *, extended=False, scope=None):
    """Eligible, snapshot-bound ordinary options; preserve legacy F8 callers."""
    keys = set(_semantic_intent_keys(request, extended=extended))
    if not keys:
        return ()
    scope = tuple(scope or getattr(request, "_action_scope", None) or ("semantic_intent",))
    options = tuple(option for option in _action_options(
        request.world, request.world_state, scope,
        include_cohort_promotions=False, rule_keys=keys)
        if option.target is None and option.selection.action_id in keys)
    # JEV permits at most 20 criteria. Reserve four slots in the extended
    # route for stop, semantic repair, presentation and bounded interaction.
    return options if len(options) <= (16 if extended else 17) else ()


def _semantic_relevance_score(package, action_id, phrase):
    """Deterministic label/effect/attribute retrieval before the finite JEV choice."""
    rule = package.actions[action_id]
    corpus = [action_id, rule.label]
    for item in [*rule.conditions, *rule.costs, *rule.success_effects, *rule.failure_effects]:
        corpus.append(item.attribute)
        spec = package.attributes.get(item.attribute)
        if spec is not None:
            corpus.extend([spec.label, spec.unit or ""])
    if rule.objective_work is not None:
        for key in (rule.objective_work.output_attribute,
                    *(item.attribute for item in rule.objective_work.inputs)):
            corpus.append(key)
            spec = package.attributes.get(key)
            if spec is not None:
                corpus.extend([spec.label, spec.unit or ""])
    normalized = " ".join(corpus).casefold()
    if not phrase:
        return 0
    label = rule.label.casefold()
    if phrase == label:
        return 1000
    if phrase in label:
        return 200
    if phrase in normalized:
        return 150
    def grams(value):
        result = set()
        for part in re.findall(r"[\u4e00-\u9fff]+|[a-z0-9_]+", value):
            if re.fullmatch(r"[\u4e00-\u9fff]+", part):
                result.update(part[i:i+2] for i in range(max(1, len(part)-1)))
                if len(part) == 1:
                    result.add(part)
            else:
                result.update(part.split("_"))
        return result
    query_terms = grams(phrase)
    corpus_terms = grams(normalized)
    if not query_terms:
        return 0
    return int(100 * len(query_terms & corpus_terms) / len(query_terms))


def _rank_semantic_rule_keys(package, keys, phrase, *, limit=16):
    """Return a finite relevance-ranked pool; refuse a tied/empty overflow boundary."""
    ordered = tuple(sorted(set(keys)))
    if len(ordered) <= limit:
        return ordered
    ranked = sorted(
        ((key, _semantic_relevance_score(package, key, phrase)) for key in ordered),
        key=lambda item: (-item[1], item[0]),
    )
    positive = [(key, score) for key, score in ranked if score > 0]
    if not positive:
        return None
    if len(positive) > limit and positive[limit - 1][1] == positive[limit][1]:
        return None
    return tuple(key for key, _ in positive[:limit])


def _semantic_rule_keys(request, package):
    """URC03: finite actor-only ordinary and URE work-v1 candidates.

    Reuse F4 classification, F8 detached legality and F3 settlement. No
    guessed quantities, target, special composition, gated check, or permission.
    The work plan is already authored in the reviewed rule, not in JEV output.
    """
    from app.services.rule_engine import ActionRule, protected_layered_keys
    protected=protected_layered_keys(package)
    keys=set()
    for key,rule in package.actions.items():
        if (type(rule) is not ActionRule or rule.requires_target or rule.same_location
                or is_opportunity_rule(request.world,key)
                or is_cohort_promotion_rule(request.world,key)
                or any(getattr(rule,field) is not None for field in (
                    "objective_check","objective_work_gate","objective_allocation_gate","objective_contest"))
                or rule.objective_parameter_evidence
                or any(e.role!="actor" or e.op!="add" or type(e.value) is not int
                       or e.attribute in protected
                       for e in (*rule.costs,*rule.success_effects,*rule.failure_effects))):
            continue
        work=rule.objective_work
        if work is not None:
            if (rule.success_percent!=100 or not 1<=rule.minutes<=60
                    or {work.output_attribute,*(x.attribute for x in work.inputs)} & protected):
                continue
        canonical=request.model_copy(update={"player_action":rule.label})
        policy=classify_player_task(canonical)
        if policy.route not in {"local","jev"} or policy.candidate is None or policy.candidate.action_id!=key:
            continue
        keys.add(key)
    return keys


def diagnose_rule_binding(request, action_id):
    """Explain only verified public preflight failures; never infer hidden facts."""
    world,state=request.world,request.world_state
    package=resolve_world_profile(world.world_bible).rule_package
    if package is None:
        return "binding_configuration_unavailable"
    rule=package.actions.get(action_id)
    if rule is None:
        return "binding_rule_not_found"
    if registered_consumer_for_rule(rule) is None:
        return "binding_consumer_unavailable"
    actor=next((c for c in world.world_bible.characters if c.name==world.protagonist_name),None)
    if actor is None:
        return "binding_preflight_failed"
    try:
        from app.services.npl3_effects import ability_rule_available
        if not ability_rule_available(world,state,actor.id,action_id):
            return "binding_permission_or_ability_required"
        from app.services.npl_environment_task import rule_available
        from app.services.npl_constraints_scheduling import rule_available as scheduled_available
        if not rule_available(world,state,action_id,state.current_location_id) or not scheduled_available(
                world,state,action_id,state.current_location_id):
            return "binding_condition_failed"
        # Only the ordinary actor-only contract is diagnosed here. Specialized
        # consumers keep their own guards, and unknown failures stay generic.
        if type(rule) is not ActionRule or rule.requires_target or rule.same_location:
            return "binding_preflight_failed"
        values=state.entity_attributes.get("character:"+actor.id,{})
        if set(values)!=set(package.attributes):
            return "binding_preflight_failed"
        for condition in rule.conditions:
            if condition.role!="actor":
                continue
            actual=values[condition.attribute]
            passed={"eq":lambda:actual==condition.value,"ne":lambda:actual!=condition.value,
                    "gte":lambda:actual>=condition.value,"lte":lambda:actual<=condition.value}[condition.op]()
            if not passed:
                return "binding_condition_failed"
        # Check only explicit negative integer actor costs against the reviewed
        # lower bound; do not predict probabilistic effects or disclose values.
        trial=dict(values)
        for cost in rule.costs:
            if cost.role=="actor" and cost.op=="add" and type(cost.value) is int:
                minimum=package.attributes[cost.attribute].minimum
                trial[cost.attribute]+=cost.value
                if cost.value<0 and minimum is not None and trial[cost.attribute]<minimum:
                    return "binding_insufficient_resource"
    except (ValueError,TypeError,KeyError,AttributeError,StopIteration):
        return "binding_preflight_failed"
    return "binding_preflight_failed"
