"""Strict read-only admission for a trusted, reviewed U05 positive contest.

The caller owns review, role authorization and withdrawal routing. This helper
does not authorize an action, settle effects or repair missing state.
"""
from __future__ import annotations

from typing import TYPE_CHECKING

from app.domain.entities import EntityRef
from app.schemas import WorldState
from app.services.rule_engine import ActionRule, AttributeSpec, Condition, RulePackage

if TYPE_CHECKING:
    from app.services.ure_contest_adapter import ContestBinding


def evaluate_contest_admission(
    package: RulePackage, state: WorldState, binding: ContestBinding,
) -> bool | None:
    """True for all satisfied conditions, False for a known mismatch.

    Unknown or invalid input takes precedence over a known mismatch, regardless
    of condition order. Never use an AttributeSpec default as a live fact.
    """
    # Local import permits the adapter to import this helper without a cycle.
    from app.services.ure_contest_adapter import ContestBinding, SideBinding

    try:
        if not isinstance(package, RulePackage) or not isinstance(state, WorldState):
            return None
        if type(binding) is not ContestBinding:
            return None
        rule = package.actions.get(binding.rule_id)
        if not isinstance(rule, ActionRule):
            return None
        conditions = rule.conditions
        if type(conditions) is not list or len(conditions) > 24:
            return None
        if not conditions:
            return True

        roles = {}
        for role, side in (("actor", binding.actor), ("target", binding.target)):
            if type(side) is not SideBinding or type(side.entity_key) is not str:
                return None
            kind, identifier = side.entity_key.split(":", 1)
            ref = EntityRef(kind=kind, id=identifier)
            if kind not in ("character", "faction"):
                return None
            roles[role] = ref.storage_key
        if roles["actor"] == roles["target"]:
            return None

        satisfied = True
        for condition in conditions:
            if type(condition) is not Condition:
                return None
            # Revalidate mutable nested model fields, including the operator.
            condition = Condition.model_validate(condition.model_dump(mode="python"))
            spec = package.attributes.get(condition.attribute)
            if not isinstance(spec, AttributeSpec):
                return None
            values = state.entity_attributes.get(roles[condition.role])
            if type(values) is not dict or condition.attribute not in values:
                return None
            actual = values[condition.attribute]
            wanted = condition.value
            spec.check(actual)
            spec.check(wanted)
            if condition.op == "eq":
                passed = actual == wanted
            elif condition.op == "ne":
                passed = actual != wanted
            elif condition.op in ("gte", "lte"):
                if spec.kind != "integer":
                    return None
                passed = actual >= wanted if condition.op == "gte" else actual <= wanted
            else:
                return None
            satisfied = satisfied and passed
        return satisfied
    except (ValueError, TypeError, KeyError, AttributeError):
        return None
