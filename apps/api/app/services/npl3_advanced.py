"""NPL3 bounded advanced consumers of real F3 location and read-only facts.

Every effect is evaluated twice by the existing mechanism acceptance path.
No new clock, state store, RNG prediction, or model-generated facts.
"""
from app.services.npl3_modifiers import slot_registry, project_package

ADVANCED_STEPS = frozenset({"teleport", "inspect_actor", "inspect_event", "forecast_rule"})


def validate_step(world, package, spec, step):
    from app.services.npl3_mechanism import player
    if (spec.owner_id != player(world) or spec.trigger.kind != "manual"
            or not step.target_id
            or set(step.model_dump(exclude_none=True)) != {"kind", "target_id", "minimum_level"}):
        raise ValueError("advanced effect requires explicit manual player binding")
    target = step.target_id
    if step.kind == "teleport":
        if sum(loc.id == target for loc in world.world_bible.locations) != 1:
            raise ValueError("unknown teleport destination")
    elif step.kind == "inspect_actor":
        if sum(actor.id == target for actor in world.world_bible.characters) != 1:
            raise ValueError("unknown actor")
    elif step.kind == "forecast_rule":
        if "success_percent" not in slot_registry(world, package, target):
            raise ValueError("no supported ordinary rule forecast")
    # Event references are resolved against actual accepted, known facts at execution.


def apply_step(world, baseline, state, owner, step, package):
    from app.services.npl3_mechanism import player, select_refs, ScopeSelector
    from app.services.npl_environment_task import location_available
    if owner != player(world):
        raise ValueError("advanced effect requires player")
    target = step.target_id
    if step.kind == "teleport":
        # Existing destination and previously explored, with the same real entry
        # restriction as ordinary travel; no fabricated locations or access bypass.
        loc = next(loc for loc in world.world_bible.locations if loc.id == target)
        from app.services.npl3_spaces import private_location_owner
        if (private_location_owner(world,state.current_location_id) is not None
                or target == state.current_location_id or target not in baseline.explored_location_ids
                or not location_available(world, state, target)):
            raise ValueError("destination unknown, closed or already occupied")
        state.current_location_id = target
        return "传送至" + loc.name
    if step.kind == "inspect_actor":
        visible = select_refs(world, baseline, owner, ScopeSelector(kind="co_present"))
        if not any(ref.kind == "character" and ref.id == target for ref in visible):
            raise ValueError("actor is not observable")
        actor = next(actor for actor in world.world_bible.characters if actor.id == target)
        # Appearance and name only: role, secret, motivation, internal psychology
        # and private statistics are not implicitly disclosed by physical presence.
        return ("鉴定：" + actor.name + "；外观：" + (actor.appearance or "暂无已定义外观"))[:240]
    if step.kind == "inspect_event":
        from app.services.actor_evidence import actor_known_events
        event = next(event for event in actor_known_events(baseline, owner) if event.id == target)
        return ("已知事实：" + event.summary)[:240]
    if step.kind == "forecast_rule":
        return forecast_rule(world, baseline, owner, target, package)
    raise ValueError("unknown advanced effect")


def forecast_rule(world, state, owner, rule_id, package):
    """Branch-conditional trial using the real ordinary solver, never future RNG."""
    from app.services.rule_engine import MechanicsState, EntityState, RuleActionRequest, execute_action
    from app.services.npl_resource_capabilities import _protected
    from app.services.npl_environment_task import rule_available
    from app.services.npl3_effects import ability_rule_available
    if ("success_percent" not in slot_registry(world, package, rule_id)
            or not rule_available(world, state, rule_id, state.current_location_id)
            or not ability_rule_available(world, state, owner, rule_id)):
        raise ValueError("rule forecast unavailable")
    package = project_package(world, state, package, owner, rule_id)
    rule = package.actions[rule_id]
    if rule.objective_work_gate is not None:
        raise ValueError("unsupported forecast gate")
    key = "character:" + owner
    original = state.entity_attributes[key]
    mechanics = MechanicsState(entities={key: EntityState(
        location_id=state.current_location_id, attributes=dict(original))})
    lines = []
    protected = _protected(package)
    probability = rule.success_percent
    for succeeded, chance in ((True, probability), (False, 100 - probability)):
        if not chance:
            continue
        branch = rule.model_copy(update={"success_percent": 100 if succeeded else 0})
        projected = package.model_copy(update={"actions": {**package.actions, rule_id: branch}})
        result = execute_action(projected, mechanics, RuleActionRequest(rule_id=rule_id, actor_id=key), seed=0)
        label = "成功" if succeeded else "失败"
        if result.status == "blocked":
            lines.append(f"{label}分支受阻")
            continue
        changed = result.state.entities[key].attributes
        deltas = []
        for attribute in sorted(changed):
            old, new = original.get(attribute), changed[attribute]
            if attribute not in protected and type(old) is int and type(new) is int and old != new:
                deltas.append(f"{package.attributes[attribute].label}{new-old:+d}")
        lines.append(f"{label}分支({chance}%)：" + ("、".join(deltas) or "无公开整数变化") + f"，{result.minutes}分钟")
    return ("只读规则试算（不预测随机结果）：" + "；".join(lines))[:400]
