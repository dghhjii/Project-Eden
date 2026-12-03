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
