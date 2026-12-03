"""Controller-owned U05 public authority boundary, not a numerical solver.

Review plan is submitted only through the existing manual F5 revision.
A saved receipt must already be verified against the actual SQL world/source.
No client snapshot, model, option digest, or detached binding grants permission.
"""
from app.services.rule_engine import (
    ContestReviewRequired, DirectedContestActionRule, directed_contest_keys,
    has_directed_contest, has_contest_review_marker, validate_layered_values,
)
from app.services.world_profile import resolve_world_profile


def validate_contest_plan_reservation(world, config):
    package = resolve_world_profile(world.world_bible).rule_package
    if package is None:
        raise ContestReviewRequired("invalid directed contest rule package")
    rules = {k: r for k, r in package.actions.items()
             if isinstance(r, DirectedContestActionRule)}
    if set(rules) != {config.rule_id}:
        raise ContestReviewRequired("exactly one explicitly reserved reviewed contest required")
    rule = rules[config.rule_id]
    expected = {side.credits for side in (config.actor, config.target)}
    for side in (config.actor, config.target):
        for channel in side.channels:
            expected.update((channel.progress, channel.protection, channel.carry))
    if (expected != directed_contest_keys(package)
            or set(rule.directed_contest.counter_keys) != expected
            or rule.minutes != config.minutes or rule.label != rule.label.strip()
            or sum(r.label.strip().casefold() == rule.label.casefold()
                   for r in package.actions.values()) != 1):
        raise ContestReviewRequired("reviewed contest reservation/interval/label mismatch")
    from app.services.ure_initialization import read_initialization_record
    from app.services.ure_cohort_initialization import read_cohort_record
    for record in (read_initialization_record(world), read_cohort_record(world)):
        if record is not None and record.plan.attribute_id in expected:
            raise ContestReviewRequired("contest counters must not alias calibration ownership")
    from app.services.opportunity_rules import is_opportunity_rule
    from app.services.ure_cohort_initialization import is_cohort_promotion_rule
    if is_opportunity_rule(world, config.rule_id) or is_cohort_promotion_rule(world, config.rule_id):
        raise ContestReviewRequired("contest must not share another action authority")
    return rule


def validate_contest_world_binding(world, receipt):
    if not has_directed_contest(world):
        return None
    if receipt is None or not has_contest_review_marker(world):
        raise ContestReviewRequired("contest requires confirmed reviewed binding")
    # Local import keeps this public fence usable before the frozen worker
    # dependency is integrated. No fallback or inferred authority.
    try:
        from app.services.ure_contest_review_binding import validate_contest_review_binding
        record = validate_contest_review_binding(world, receipt)
        if record is None:
            raise ContestReviewRequired("missing reviewed contest record")
        validate_contest_plan_reservation(world, record.plan.config)
        return record
    except (ImportError, ValueError, TypeError, KeyError) as exc:
        raise ContestReviewRequired("invalid confirmed contest binding") from None


def validate_contest_snapshot(world, state):
    if not has_directed_contest(world):
        return
    package = resolve_world_profile(world.world_bible).rule_package
    if package is None:
        raise ContestReviewRequired("invalid reviewed contest snapshot")
    # Check raw original counters before legacy sanitation can replenish.
    for kind, entities in (("character", world.world_bible.characters),
                           ("faction", world.world_bible.factions)):
        for entity in entities:
            validate_layered_values(package, state.entity_attributes.get(f"{kind}:{entity.id}", {}))


def bind_public_contest(world, state, receipt, scope, rule_id):
    record = validate_contest_world_binding(world, receipt)
    if (record is None or record.plan.config.rule_id != rule_id
            or not record.plan.config.target.entity_key.startswith("character:")
            or type(scope) is not tuple or len(scope) != 2 or scope[0] != "saved"):
        raise ContestReviewRequired("fixed reviewed saved contest required")
    from app.services.ure_contest_review_binding import bind_reviewed_contest
    return bind_reviewed_contest(world, state, receipt=receipt, scope=scope, rule_id=rule_id)


def probe_contest_option(world, state, receipt, scope, rule_id):
    """Probe actual reviewed fixed-target settlement without a draw or mutation."""
    if type(scope) is not tuple or len(scope) != 3 or scope[0] != "saved":
        return None
    try:
        from app.services.ure_contest_settlement import settle_reviewed_contest
        # No offer until the historical evidence codec is available. The
        # actual repository gate still owns durable commit.
        from app.services.ure_contest_audit_evidence import encode_contest_audit
        from app.services.action_preconditions import build_action_validation_context
        from app.compat.legacy_actions import adapt_rule_action_proposal
        from app.domain.actions import ActionRequest
        from app.domain.entities import EntityRef
        from app.schemas import RuleActionProposal
        binding = bind_public_contest(world, state, receipt, scope[:2], rule_id)
        rule = resolve_world_profile(world.world_bible).rule_package.actions[rule_id]
        request = ActionRequest(action_id=f"turn-{state.turn_index+1}-rule-{rule_id.strip('-_')}"[:96],
            intent=rule.label, actor_ref=EntityRef(kind="character", id=binding.actor.entity_key.split(":",1)[1]),
            target_refs=[EntityRef(kind="character", id=binding.target.entity_key.split(":",1)[1])],
            location_ref=EntityRef(kind="location", id=binding.location_id),
            requested_by="player", expected_turn_index=state.turn_index, rule_version=1)
        legacy = RuleActionProposal(action_id=rule_id, summary=rule.label, importance=2,
            target_entity_id=binding.target.entity_key, location_id=binding.location_id)
        context = build_action_validation_context(world, state)
        proposal = adapt_rule_action_proposal(legacy, request, context.entity_catalog)
        settle_reviewed_contest(world, state, binding, request, proposal, scope=scope[:2])
        return binding.target.entity_key
    except (ImportError, ValueError, TypeError, KeyError):
        return None


def contest_action_outcome(candidate):
    # A completed stage is not necessarily a won contest.
    return ("success" if candidate.result.outcome == "actor_objective" else
            "failure" if candidate.result.outcome == "target_objective" else "partial")


def contest_event_label(candidate):
    return {"actor_objective": "已达成玩家方目标", "target_objective": "对方达成目标",
            "mutual_objective": "双方均达成目标", "partial": "取得部分进展",
            "ongoing": "对抗仍在进行", "stalemate": "对抗暂时停滞"}[candidate.result.outcome]


def contest_event_summary(candidate):
    # Deliberately no private numeric rates, hidden parameters or full trace.
    return f"【URE Contest-v2；{contest_event_label(candidate)}；minutes={candidate.result.minutes}；receipt={candidate.commitment()}】"
