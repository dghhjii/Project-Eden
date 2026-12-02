"""Bounded deterministic player-task classification; no model or world mutation.

Only the existing player rule facade is authorized here. Natural-language
story tasks remain with StoryDirector. Risk checks are conservative admission
limits, not a general semantic or permission oracle.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from app.schemas import GameTurnRequest
from app.services.rule_engine import ActionRule
from app.services.world_profile import resolve_world_profile

RouteMode = Literal["local", "jev", "deepseek", "fallback"]
TaskCategory = Literal[
    "deterministic_rule", "structured_intent", "ambiguous", "negated",
    "target_required", "high_impact", "unknown", "narrative", "invalid_context",
]
EligibilityReason = Literal[
    "exact_rule", "structured_rule_intent", "no_unambiguous_local_rule",
    "negated_intent", "ambiguous_rule", "target_required", "high_impact",
    "invalid_rule_package", "invalid_actor_context", "unknown_rule",
    "narrative_required",
]
RouteDecisionReason = Literal[
    "deterministic_rule", "no_unambiguous_local_rule", "jev_unavailable",
    "budget_skipped_jev", "jev_request_failed", "jev_escalated", "jev_invalid_request",
    "jev_low_confidence", "jev_confirmed_simple_action",
]
# Entire-input grammar; no substring can authorize a candidate.
_INTENT_PREFIXES = ("我想", "我要", "我选择", "I want to ", "I choose to ")
_NEGATION = ("不", "别", "拒绝", "取消", "停止", "并非", "不要", "don't", "do not", "never")
_AMBIGUITY = ("或者", "还是", "如果", "也许", "可能", "是否", "要不要", "或许", "?", "？", "；", ";")
_HIGH_IMPACT = ("杀死", "杀害", "处决", "自杀", "毁灭", "摧毁", "宣战", "永久", "暗杀",
                "kill", "execute", "destroy", "declare war", "permanent")
# No world-specific risk schema exists. Bound the fast path to small actor-only
# additive effects and short actions; unknown/non-additive effects escalate.
MAX_FAST_PATH_MINUTES = 60
MAX_FAST_PATH_ABSOLUTE_EFFECT = 20


@dataclass(frozen=True)
class RuleCandidate:
    action_id: str
    label: str
    minutes: int


@dataclass(frozen=True)
class TaskEligibility:
    category: TaskCategory
    route: RouteMode
    reason: EligibilityReason
    candidate: RuleCandidate | None = None


def _escalate(category: TaskCategory, reason: EligibilityReason) -> TaskEligibility:
    return TaskEligibility(category, "deepseek", reason)


def _high_impact(rule: ActionRule, text: str) -> bool:
    if any(marker in text for marker in _HIGH_IMPACT):
        return True
    if (rule.objective_work is not None
            and rule.objective_work.effect_bound(rule.minutes) > MAX_FAST_PATH_ABSOLUTE_EFFECT):
        return True
    effects = [*rule.costs, *rule.success_effects, *rule.failure_effects]
    return (
        rule.minutes > MAX_FAST_PATH_MINUTES
        or any(effect.role != "actor" or effect.op != "add"
               or type(effect.value) is not int for effect in effects)
        or sum(abs(effect.value) for effect in effects) > MAX_FAST_PATH_ABSOLUTE_EFFECT
    )


def classify_player_task(request: GameTurnRequest) -> TaskEligibility:
    text = request.player_action.strip().casefold()
    if not text:
        return _escalate("unknown", "unknown_rule")
    if any(marker in text for marker in _NEGATION):
        return _escalate("negated", "negated_intent")
    if any(marker in text for marker in _AMBIGUITY):
        return _escalate("ambiguous", "ambiguous_rule")
    if any(marker in text for marker in _HIGH_IMPACT):
        return _escalate("high_impact", "high_impact")
    package = resolve_world_profile(request.world.world_bible).rule_package
    if package is None:
        return _escalate("invalid_context", "invalid_rule_package")
    # Consider both complete forms before selecting. An exact label that
    # collides with a prefixed different label is ambiguous, not privileged.
    exact = [(key, rule) for key, rule in package.actions.items()
             if rule.label.strip() and rule.label.strip().casefold() == text]
    matches = [(key, rule) for key, rule in package.actions.items()
               if rule.label.strip() and (
                   rule.label.strip().casefold() == text
                   or any(text == prefix.casefold() + rule.label.strip().casefold()
                          for prefix in _INTENT_PREFIXES)
               )]
    if not matches:
        if any(rule.label.strip().casefold() in text for rule in package.actions.values()
               if rule.label.strip()):
            return _escalate("narrative", "narrative_required")
        return _escalate("unknown", "unknown_rule")
    if len(matches) != 1:
        return _escalate("ambiguous", "ambiguous_rule")
    action_id, rule = matches[0]
    if rule.objective_contest is not None:
        # Narrow reviewed fixed-target fictional fixture; never relax ordinary
        # targeted-action admission or allow a model to choose the target.
        contest = rule.objective_contest
        if (not exact or request.player_action.strip() != rule.label.strip()
                or not any(c.id == contest.target_character_id and c.name != request.world.protagonist_name
                           for c in request.world.world_bible.characters)):
            return _escalate("target_required", "target_required")
    elif rule.requires_target or rule.same_location:
        return _escalate("target_required", "target_required")
    if _high_impact(rule, rule.label.casefold()):
        return _escalate("high_impact", "high_impact")
    actors = [character for character in request.world.world_bible.characters
              if character.name == request.world.protagonist_name]
    if len(actors) != 1:
        return _escalate("invalid_context", "invalid_actor_context")
    candidate = RuleCandidate(action_id, rule.label, rule.minutes)
    if exact and rule.success_percent in {0, 100}:
        return TaskEligibility("deterministic_rule", "local", "exact_rule", candidate)
    return TaskEligibility("structured_intent", "jev", "structured_rule_intent", candidate)
