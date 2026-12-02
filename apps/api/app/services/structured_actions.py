"""F8-INTENT-01A: bounded, snapshot-bound ordinary action options.

No option is stored or issued by a model. Recompute the exact permitted pool
at submission; the existing F2/F3 path, not this preflight, settles effects.
"""
import json
from hashlib import sha256

from app.schemas import GameTurnRequest, StructuredActionOption, StructuredActionSelection
from app.services.decision_router import ActionRoute
from app.services.opportunity_rules import is_opportunity_rule
from app.services.rule_engine import (
    MechanicsState, EntityState as MechanicsEntityState, RuleActionRequest, execute_action,
)
from app.services.state_transition import CURRENT_WORLD_STATE_SCHEMA_VERSION
from app.services.task_routing import classify_player_task
from app.services.world_profile import resolve_world_profile

MAX_OPTIONS = 18


def _digest(value):
    return sha256(json.dumps(value, sort_keys=True, ensure_ascii=False,
                             separators=(",", ":")).encode("utf-8")).hexdigest()


def action_options(world, state, scope):
    """Return an entire eligible pool or no options on overflow; no truncation."""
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
        for key, value in values.items():
            package.attributes[key].check(value)
    except (ValueError, TypeError, KeyError):
        return ()
    eligible = []
    for key, rule in sorted(package.actions.items()):
        # This first batch intentionally excludes all parameterized, stochastic,
        # objective and reserved opportunity actions. Their own later admission
        # must preserve the already accepted URE/F7 authority.
        if (rule.success_percent != 100 or rule.requires_target or rule.same_location
                or rule.objective_check is not None or rule.objective_work is not None
                or rule.objective_work_gate is not None or rule.objective_allocation_gate is not None
                or rule.objective_contest is not None or is_opportunity_rule(world, key)
                or rule.label != rule.label.strip() or not (rule.minutes or rule.costs or rule.success_effects)):
            continue
        policy = classify_player_task(GameTurnRequest(world=world, world_state=state, player_action=rule.label))
        if policy.route != "local" or policy.candidate is None or policy.candidate.action_id != key:
            continue
        try:
            # Deterministic detached eligibility probe only. The executor
            # repeats the actual legality and commits via F3, not this result.
            mechanics = MechanicsState(entities={actor_key: MechanicsEntityState(
                location_id=state.current_location_id, attributes=dict(values))})
            probe = execute_action(package, mechanics, RuleActionRequest(rule_id=key, actor_id=actor_key), seed=0)
            if probe.status != "success" or (probe.minutes == 0 and probe.state == mechanics):
                continue
        except (ValueError, TypeError, KeyError):
            continue
        eligible.append((key, rule))
        if len(eligible) > MAX_OPTIONS:
            return ()
    if not eligible:
        return ()
    bound = _digest({"version": 1, "scope": scope, "world": world.model_dump(mode="json"),
                     "snapshot": state.model_dump(mode="json")})
    return tuple(StructuredActionOption(
        selection=StructuredActionSelection(action_id=key, revision=state.turn_index,
            option_id=_digest({"bound": bound, "action_id": key})),
        label=rule.label, minutes=rule.minutes,
    ) for key, rule in eligible)


def resolve_selection(world, state, selection, scope):
    if selection.revision != state.turn_index:
        return None
    matches = [o for o in action_options(world, state, scope) if o.selection == selection]
    if len(matches) != 1:
        return None
    selected = matches[0]
    return ActionRoute(mode="local", reason="deterministic_rule",
        action_id=selected.selection.action_id, action_label=selected.label,
        confidence=1.0, model="local-rule-engine", task_category="structured_intent",
        initial_route="local", eligibility_reason="structured_rule_intent")
