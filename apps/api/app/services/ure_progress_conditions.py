"""Pure preflight for reviewed, actor-only U06 Progress Work conditions.

This module deliberately evaluates only the existing ActionRule.conditions
contract. It does not authorize an action or mutate the supplied snapshot.
"""
from __future__ import annotations

from collections.abc import Mapping

from app.services.rule_engine import RulePackage


def evaluate_progress_conditions(
    package: RulePackage,
    rule_id: str,
    actor_values: Mapping[str, object],
) -> bool:
    """Return whether the actual actor snapshot satisfies a Progress rule.

    Missing or malformed inputs fail closed. A well-typed condition mismatch
    returns False. Every referenced value is validated before any mismatch is
    returned, so an earlier false condition cannot hide a later invalid input.
    The caller remains responsible for F2/F3 authority and full snapshot
    validation.
    """
    if not isinstance(package, RulePackage) or type(rule_id) is not str or not rule_id:
        return False
    if not isinstance(actor_values, Mapping):
        return False

    rule = package.actions.get(rule_id)
    if (rule is None or rule.objective_work is None
            or rule.objective_work.kind != "progress"
            or rule.requires_target or rule.same_location):
        return False

    checked: list[tuple[str, str, object, object]] = []
    for condition in rule.conditions:
        if condition.role != "actor" or condition.op not in {"eq", "ne", "gte", "lte"}:
            return False
        spec = package.attributes.get(condition.attribute)
        if spec is None or condition.attribute not in actor_values:
            return False
        if condition.op in {"gte", "lte"} and spec.kind != "integer":
            return False
        actual = actor_values[condition.attribute]
        try:
            spec.check(condition.value)
            spec.check(actual)
        except (TypeError, ValueError):
            return False
        checked.append((condition.op, condition.attribute, actual, condition.value))

    # Evaluate only after every referenced input has passed strict validation.
    for op, _attribute, actual, expected in checked:
        if op == "eq" and actual != expected:
            return False
        if op == "ne" and actual == expected:
            return False
        if op == "gte" and actual < expected:
            return False
        if op == "lte" and actual > expected:
            return False
    return True
