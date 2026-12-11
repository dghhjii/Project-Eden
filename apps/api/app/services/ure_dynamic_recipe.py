"""U11 transient dynamic recipe selection and trusted composition preparation.

A model supplies topology only. The bounded offer registry is not the structure
cache or a persistent permission. A player's explicit structured selection must
rebind against the exact current snapshot. Historical replay needs the topology,
not the process-local offer token, and independently reconstructs all semantics.
"""
from __future__ import annotations

from dataclasses import dataclass
from copy import deepcopy
from hashlib import sha256
from secrets import token_hex
import json

from app.schemas import StructuredActionSelection, WorldDefinition, WorldState
from app.services.rule_engine import (
    CompositionSpecV2, ReviewedCompositionActionRule, directed_contest_keys,
)
from app.services.ure_recipe_admission import admit_recipe_proposal
from app.services.ure_recipe_capabilities import build_recipe_capabilities
from app.services.ure_recipe_dependencies import build_recipe_dependencies
from app.services.world_profile import resolve_world_profile

DYNAMIC_PREFIX = "u11-"
DYNAMIC_LABEL = "执行已确认的组合方案"
MAX_OFFERS = 64
MAX_CATALOG = 24
RUNTIME_FIELDS = frozenset({
    "model_usage", "model_usage_total_calls", "total_estimated_cost_usd",
    "unpriced_model_calls", "budget_enabled", "budget_limit_usd",
    "budget_tracking_started_turn", "budget_spent_usd", "budget_unpriced_calls",
})


def _digest(value):
    return sha256(json.dumps(value, sort_keys=True, separators=(",", ":"),
                             ensure_ascii=True, allow_nan=False).encode("ascii")).hexdigest()


def player_actor(world):
    actors = [c for c in world.world_bible.characters if c.name == world.protagonist_name]
    if len(actors) != 1 or sum(c.id == actors[0].id for c in world.world_bible.characters) != 1:
        raise ValueError("unique recipe actor required")
    return "character:" + actors[0].id


def replay_scope_for(scope):
    if type(scope) is not tuple:
        raise ValueError("recipe scope required")
    if len(scope) == 3 and scope[0] == "saved":
        return ("saved", scope[1])
    if scope == ("ephemeral",):
        return ("ephemeral", "ephemeral")
    raise ValueError("unsupported recipe offer scope")


@dataclass(frozen=True)
class DynamicRecipeBinding:
    payload: dict
    rule_id: str
    actor_key: str
    scope: tuple[str, str]
    structure_digest: str
    dependency_digest: str
    rule: ReviewedCompositionActionRule
    npc_plan_id: str | None = None


def _catalog(world, state, package, actor_key):
    from app.services.opportunity_rules import is_opportunity_rule
    from app.services.ure_cohort_initialization import is_cohort_promotion_rule
    caps = build_recipe_capabilities(world, state, package, actor_key=actor_key)
    reserved = directed_contest_keys(package)
    result = {}
    for key, cap in caps.items():
        rule = package.actions[key]
        # Source conditions require an instance-local predicate interpreter.
        # Do not expose such rules via a graph that cannot enforce that gate.
        if (rule.conditions or rule.requires_target or rule.same_location
                or is_opportunity_rule(world, key) or is_cohort_promotion_rule(world, key)):
            continue
        valid = True
        for write in cap.writes:
            owner, attr = write.rsplit(".", 1)
            if (attr in reserved or attr not in package.attributes
                    or attr not in state.entity_attributes.get(owner, {})):
                valid = False
                break
            try:
                package.attributes[attr].check(state.entity_attributes[owner][attr])
            except (ValueError, TypeError, KeyError):
                valid = False
                break
        if valid:
            result[key] = cap
    return dict(list(result.items())[:MAX_CATALOG])


def bind_dynamic_recipe(world, state, payload, *, scope, actor_key=None, npc_plan_id=None):
    """Read-only re-admission from authoritative definitions and live snapshot."""
    if not isinstance(world, WorldDefinition) or not isinstance(state, WorldState):
        raise ValueError("typed recipe snapshot required")
    from app.services.npl3_spawn import project_world
    world=project_world(world,state)
    if npc_plan_id is not None:
        from app.services.ure_npc_recipe import accepted_recipe_plan
        plan, accepted_payload = accepted_recipe_plan(world, state, npc_plan_id)
        if payload != accepted_payload:
            raise ValueError("recipe differs from the accepted NPC plan")
        actor = "character:" + plan.character_id
    else:
        actor = player_actor(world)
        if (not state.current_location_id
                or sum(l.id == state.current_location_id for l in world.world_bible.locations) != 1):
            raise ValueError("valid recipe location required")
    if actor_key is not None and actor_key != actor:
        raise ValueError("recipe actor mismatch")
    package = resolve_world_profile(world.world_bible).rule_package
    if package is None:
        raise ValueError("reviewed rule package required")
    caps = _catalog(world, state, package, actor)
    if npc_plan_id is not None:
        caps = {key: cap for key, cap in caps.items() if all(w.startswith(actor + ".") for w in cap.writes)}
    admitted = admit_recipe_proposal(payload, source="explicit-selection", registered_capabilities=caps)
    deps = build_recipe_dependencies(world, state, actor_key=actor, scope=scope, capabilities=caps)
    dependency = _digest([
        deps.commitment(), world.model_dump(mode="json"),
        state.model_dump(mode="json", exclude=RUNTIME_FIELDS),
    ])
    graph = admitted.graph
    by_node = {b.node_id: b.capability for b in admitted.bindings}
    normalized = {
        "version": 2, "recipe_id": graph.recipe_id,
        "nodes": [{"node_id": n.node_id, "capability_id": by_node[n.node_id].capability_id,
                   "repeat": n.repeat} for n in graph.nodes],
        "edges": [list(edge) for edge in graph.edges],
    }
    rule_id = DYNAMIC_PREFIX + admitted.structure_digest[:48]
    if rule_id in package.actions:
        raise ValueError("dynamic recipe identity collides with a world rule")
    spec = CompositionSpecV2.model_validate({
        "version": 2, "recipe_id": graph.recipe_id,
        "nodes": [{"node_id": n.node_id, "rule_id": by_node[n.node_id].capability_id,
                   "operation": n.operation, "minutes": n.minutes,
                   "writes": sorted({key.rsplit(".", 1)[1] for key in n.writes.keys}),
                   "repeat": n.repeat, "time_mode": n.time_mode} for n in graph.nodes],
        "edges": normalized["edges"], "max_total_minutes": graph.max_total_minutes,
    })
    rule = ReviewedCompositionActionRule(label=DYNAMIC_LABEL,
        minutes=max(1, graph.declared_elapsed_minutes()), reviewed_composition=spec)
    return DynamicRecipeBinding(normalized, rule_id, actor, scope,
                                admitted.structure_digest, dependency, rule, npc_plan_id)


def rebind_dynamic_recipe(world, state, binding):
    if type(binding) is not DynamicRecipeBinding:
        raise ValueError("typed explicit recipe binding required")
    live = bind_dynamic_recipe(world, state, binding.payload, scope=binding.scope,
                               actor_key=binding.actor_key, npc_plan_id=binding.npc_plan_id)
    if live != binding:
        raise ValueError("stale recipe binding")
    return live


def extend_package(package, binding):
    """Invocation-local rule projection; never install it in WorldBible."""
    if package is None or binding.rule_id in package.actions:
        raise ValueError("dynamic recipe package collision")
    return package.model_copy(update={"actions": {**package.actions, binding.rule_id: binding.rule}})


def settle_dynamic_recipe(world, state, binding, *, attempt_id, composition_event_id=None):
    """Run the same U10 trusted solvers, atomically, with no F5 review forgery."""
    from app.services.ure_composition_trusted import (
        CompositionSettlement, _build_requests, _assert_authoritative_effects, absolute_minute,
    )
    from app.services.ure_composition_rule import CompositionStage, prepare_plan, settle_composition
    from app.services.npl3_spawn import project_world
    world=project_world(world,state)
    live = rebind_dynamic_recipe(world, state, binding)
    package = resolve_world_profile(world.world_bible).rule_package
    spec = live.rule.reviewed_composition
    baseline = state.model_copy(deep=True)
    start = absolute_minute(baseline)
    activity_id = "u11-act:" + _digest([live.rule_id, live.scope, attempt_id])[:64]
    stages = tuple(CompositionStage(n.node_id, n.operation, n.minutes, tuple(n.writes),
                                    n.repeat, n.time_mode, None, n.rule_id) for n in spec.nodes)
    requests = _build_requests(world, baseline, package, spec, actor_key=live.actor_key,
                               replay_scope=live.scope, attempt_id=attempt_id, spec_version=2)
    plan = prepare_plan(recipe_id=spec.recipe_id, stages=stages,
                        edges=tuple(tuple(e) for e in spec.edges), requests=requests,
                        max_total_minutes=spec.max_total_minutes, spec_version=2)
    composed = settle_composition(
        plan, baseline, world=world, checkpoint_scope=live.scope,
        interval_start_minute=start, budget_minutes=720, allow_chunking=False,
        composition_event_id=composition_event_id, activity_id=activity_id)
    if composed.status != "completed" or composed.stopped:
        raise ValueError("dynamic recipe must settle atomically")
    _assert_authoritative_effects(baseline, composed.candidate_state)
    # U10 declares attribute keys; U11 additionally proves each actual owner.
    caps = _catalog(world, baseline, package, live.actor_key)
    authorized = {n["node_id"]: set(caps[n["capability_id"]].writes) for n in live.payload["nodes"]}
    for receipt in composed.receipts:
        if any(f"{owner}.{key}" not in authorized[receipt.node_id]
               for owner, key, _, _ in receipt.writes):
            raise ValueError("dynamic recipe wrote outside its owner-bound capability")
    for owner, values in composed.candidate_state.entity_attributes.items():
        old = baseline.entity_attributes.get(owner, {})
        for key, value in values.items():
            if old.get(key) != value:
                package.attributes[key].check(value)
    return CompositionSettlement(
        candidate_state=composed.candidate_state, baseline_state=baseline,
        elapsed_minutes=int(composed.result.elapsed_minutes), baseline_minute=start,
        lineage=tuple(composed.lineage), composed=composed, activity_id=activity_id,
        cursor_after=composed.cursor, status=composed.status)


# A bounded, ephemeral offer registry. A restart invalidates pending selections.
# No outcomes, world mutations, or permanent execution authorization are cached.
_OFFERS = {}


def issue_recipe_offer(world, state, view, *, scope):
    if not isinstance(view, dict):
        return None
    try:
        payload = {"version": view["version"], "recipe_id": view["recipe_id"],
                   "nodes": [{"node_id": n["node_id"], "capability_id": n["capability_id"],
                              "repeat": n["repeat"]} for n in view["nodes"]],
                   "edges": view["edges"]}
        if "dependency_commitment" in view:
            # The original F4 proposal uses world identity, while its issued
            # execution binding uses the exact save/ephemeral scope below.
            actor=player_actor(world)
            package=resolve_world_profile(world.world_bible).rule_package
            caps=_catalog(world,state,package,actor)
            deps=build_recipe_dependencies(world,state,actor_key=actor,
                scope=(scope[0],str(world.id)),capabilities=caps)
            if view.get("revision")!=state.turn_index or view["dependency_commitment"]!=deps.commitment():
                return None
        live = bind_dynamic_recipe(world, state, payload, scope=replay_scope_for(scope))
        # A changed capability fingerprint is a stale proposal, not permission
        # to silently substitute another graph after the initial model call.
        if live.structure_digest != view["structure_digest"]:
            return None
        token = token_hex(32)
        if len(_OFFERS) >= MAX_OFFERS:
            _OFFERS.pop(next(iter(_OFFERS)), None)
        _OFFERS[token] = (scope, live)
        selection = StructuredActionSelection(action_id=live.rule_id,
                                              revision=state.turn_index, option_id=token)
        return {**deepcopy(view), "revision": state.turn_index,
                "dependency_commitment": live.dependency_digest,
                "selection": selection.model_dump(mode="json")}
    except (ValueError, KeyError, TypeError, AttributeError):
        return None


def resolve_recipe_offer(world, state, selection, *, scope):
    item = _OFFERS.get(selection.option_id)
    if item is None or item[0] != scope or selection.revision != state.turn_index:
        return None
    binding = item[1]
    if selection.action_id != binding.rule_id:
        return None
    try:
        rebound = rebind_dynamic_recipe(world, state, binding)
    except (ValueError, KeyError, TypeError):
        return None
    # Consume only a valid explicit selection; a retry needs a new offer.
    if _OFFERS.pop(selection.option_id, None) != item:
        return None
    return rebound
