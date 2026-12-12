"""Bounded deterministic player-task classification; no model or world mutation.

Only the existing player rule facade is authorized here. Natural-language
story tasks remain with StoryDirector. Risk checks are conservative admission
limits, not a general semantic or permission oracle.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from app.schemas import GameTurnRequest
from app.services.rule_engine import ActionRule, RulePackage, is_v2_check, GradedActionRule, DirectedContestActionRule, rule_effects
from app.services.objective_resolution import LayeredObjectiveCheckSpec
from app.services.world_profile import resolve_world_profile

RouteMode = Literal["local", "jev", "deepseek", "fallback"]
TaskCategory = Literal[
    "deterministic_rule", "structured_intent", "ambiguous", "negated",
    "target_required", "high_impact", "unknown", "narrative", "invalid_context",
    "dedicated_authority",
]
EligibilityReason = Literal[
    "exact_rule", "structured_rule_intent", "no_unambiguous_local_rule",
    "negated_intent", "ambiguous_rule", "target_required", "high_impact",
    "invalid_rule_package", "invalid_actor_context", "unknown_rule",
    "narrative_required", "dedicated_authority_required",
]
RouteDecisionReason = Literal[
    "deterministic_rule", "no_unambiguous_local_rule", "jev_unavailable",
    "budget_skipped_jev", "jev_request_failed", "jev_escalated", "jev_invalid_request",
    "jev_low_confidence", "jev_confirmed_simple_action", "semantic_non_execution_intent",
    "local_read_only", "binding_preflight_failed", "native_parameters_unbound",
    "binding_configuration_unavailable", "binding_rule_not_found", "binding_consumer_unavailable",
    "binding_permission_or_ability_required", "binding_condition_failed",
    "binding_insufficient_resource", "binding_missing_argument", "binding_confirmation_required",
    "binding_snapshot_changed", "jev_invalid_response",
    "binding_invalid_argument", "binding_target_unavailable", "budget_skipped_semantic_repair",
]
# Normalize only terminal punctuation before applying the entire-input grammar.
# This keeps punctuation variants from falling through to StoryDirector as narrative.
_PROMOTION_TERMINAL_PUNCTUATION = "。.!！"


def _normalize_task_text(value: str) -> str:
    """Normalize whitespace/case only; retain punctuation for ambiguity checks."""
    return " ".join(value.split()).casefold()


def _normalize_promotion_intent_text(value: str) -> str:
    """Ignore only terminal sentence stops for the dedicated Promotion grammar."""
    return _normalize_task_text(value).rstrip(_PROMOTION_TERMINAL_PUNCTUATION).strip()


# Entire-input grammar; no substring can authorize a candidate.
_INTENT_PREFIXES = ("我想", "我要", "我选择", "I want to ", "I choose to ")
_DIRECT_DEDICATED_AUTHORITY_PREFIXES = (
    "执行", "请执行", "请执行一下", "请执行一下：", "请执行一下:", "请执行：", "请执行:", "执行：", "执行:",
    "帮我执行", "请帮我执行",
    "完成", "请完成", "帮我完成", "请帮我完成",
    "我决定执行", "我决定完成", "我选择执行", "我选择完成",
    "我要执行", "我要完成", "我想执行", "我想完成",
    "execute", "please execute", "help me execute", "please help me execute",
    "complete", "please complete", "help me complete", "please help me complete",
    "carry out", "please carry out", "help me carry out", "please help me carry out",
)

def _direct_dedicated_authority_command(text: str, label: str) -> bool:
    """Match only a complete imperative/request naming the F5-only label."""
    normalized_text = _normalize_promotion_intent_text(text)
    normalized_label = _normalize_promotion_intent_text(label)
    if not normalized_label:
        return False
    return any(
        normalized_text == prefix + normalized_label
        or normalized_text == prefix + " " + normalized_label
        for prefix in _DIRECT_DEDICATED_AUTHORITY_PREFIXES
    )

_NEGATION = ("不", "别", "拒绝", "取消", "停止", "并非", "不要", "don't", "do not", "never")


def _contains_negation_outside_label(text: str, label: str) -> bool:
    """Do not treat a negation marker inside the registered F5 label as negation."""
    normalized_text = _normalize_task_text(text)
    normalized_label = _normalize_task_text(label)
    if normalized_label:
        normalized_text = normalized_text.replace(normalized_label, " ")
    return any(marker in normalized_text for marker in _NEGATION)


_AMBIGUITY = ("或者", "还是", "如果", "也许", "可能", "是否", "要不要", "或许", "?", "？", "；", ";")
_HIGH_IMPACT = ("杀死", "杀害", "处决", "自杀", "毁灭", "摧毁", "宣战", "永久", "暗杀",
                "kill", "execute", "destroy", "declare war", "permanent")
# No world-specific risk schema exists. Bound the fast path to small actor-only
# additive effects and short actions; unknown/non-additive effects escalate.
MAX_FAST_PATH_MINUTES = 60
MAX_FAST_PATH_ABSOLUTE_EFFECT = 20
MAX_LAYERED_CONDITION_DELTA_BP = 2000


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
    effects = rule_effects(rule)
    return (
        rule.minutes > MAX_FAST_PATH_MINUTES
        or any(effect.role != "actor" or effect.op != "add"
               or type(effect.value) is not int for effect in effects)
        or sum(abs(effect.value) for effect in effects) > MAX_FAST_PATH_ABSOLUTE_EFFECT
    )


def _reviewed_layered_transition(package: RulePackage, rule: ActionRule) -> bool:
    """Narrow exception for exact opt-in slot/condition changes only.

    Do not grant ownership, alter categorical permissions or relax ordinary
    effect limits. F8 probes all reachable branches and F3 still owns intent,
    costs, state invariants and replay.
    """
    if (isinstance(rule, GradedActionRule) or not is_v2_check(rule) or rule.requires_target or rule.same_location
            or rule.minutes > MAX_FAST_PATH_MINUTES or any((
                rule.objective_work, rule.objective_work_gate,
                rule.objective_contest, rule.objective_allocation_gate))):
        return False
    slots, conditions = set(), set()
    for other in package.actions.values():
        check = other.objective_check
        if isinstance(check, LayeredObjectiveCheckSpec):
            slots.update(check.layered_attributes.gear_slots)
            conditions.update(check.layered_attributes.condition_attributes)
    if not (slots or conditions):
        return False
    ordinary_total, condition_total, slot_changes = 0, 0, 0
    for effect in [*rule.costs, *rule.success_effects, *rule.failure_effects]:
        if effect.role != "actor":
            return False
        if effect.attribute in slots:
            if effect.op != "set" or type(effect.value) is not str:
                return False
            slot_changes += 1
        elif effect.attribute in conditions:
            if effect.op != "add" or type(effect.value) is not int:
                return False
            condition_total += abs(effect.value)
        elif effect.op != "add" or type(effect.value) is not int:
            return False
        else:
            ordinary_total += abs(effect.value)
    return (bool(slot_changes or condition_total) and slot_changes <= 4
            and condition_total <= MAX_LAYERED_CONDITION_DELTA_BP
            and ordinary_total <= MAX_FAST_PATH_ABSOLUTE_EFFECT)


def classify_player_task(request: GameTurnRequest) -> TaskEligibility:
    text = _normalize_task_text(request.player_action)
    promotion_text = _normalize_promotion_intent_text(request.player_action)
    if not text:
        return _escalate("unknown", "unknown_rule")
    package = resolve_world_profile(request.world.world_bible).rule_package
    if package is None:
        if any(marker in text for marker in _NEGATION):
            return _escalate("negated", "negated_intent")
        if any(marker in text for marker in _AMBIGUITY):
            return _escalate("ambiguous", "ambiguous_rule")
        if any(marker in text for marker in _HIGH_IMPACT):
            return _escalate("high_impact", "high_impact")
        return _escalate("invalid_context", "invalid_rule_package")
    try:
        from app.services.ure_cohort_initialization import read_cohort_record
        cohort_record = read_cohort_record(request.world)
    except (ValueError, TypeError, KeyError):
        return _escalate("invalid_context", "invalid_rule_package")
    promotion_rule_id = (
        cohort_record.plan.promotion_rule_id if cohort_record is not None else None
    )
    promotion_rule = package.actions.get(promotion_rule_id) if promotion_rule_id is not None else None
    promotion_label = _normalize_promotion_intent_text(promotion_rule.label) if promotion_rule is not None else ""
    promotion_intent = bool(promotion_label) and (
        promotion_text == promotion_label
        or any(promotion_text == prefix.casefold() + promotion_label for prefix in _INTENT_PREFIXES)
        or _direct_dedicated_authority_command(text, promotion_label)
    )
    if promotion_intent:
        # A normal rule may itself be labelled "我想" + the promotion label.
        # That collision is ambiguous, never a grant of the dedicated F5 route.
        conflicting_label = any(
            key != promotion_rule_id and _normalize_task_text(rule.label) == promotion_text
            for key, rule in package.actions.items()
        )
        if conflicting_label:
            # Preserve the ambiguity classification, but do not let this F5/F8
            # label collision fall through to StoryDirector as an ordinary turn.
            return _escalate("ambiguous", "dedicated_authority_required")
        return _escalate("dedicated_authority", "dedicated_authority_required")
    if _contains_negation_outside_label(text, promotion_label):
        return _escalate("negated", "negated_intent")
    if any(marker in text for marker in _AMBIGUITY):
        # Exact action-label queries are ambiguous, never deterministic commands.
        # The existing pre-route fence rejects them without time or persistence.
        query_suffixes = ("?", "？", ";", "；")
        if any(
            (label := _normalize_task_text(rule.label))
            and text in {label + suffix for suffix in query_suffixes}
            for rule in package.actions.values()
        ):
            return _escalate("ambiguous", "dedicated_authority_required")
        return _escalate("ambiguous", "ambiguous_rule")
    if any(marker in text for marker in _HIGH_IMPACT):
        return _escalate("high_impact", "high_impact")
    # Consider both complete forms before selecting. An exact label that
    # collides with a prefixed different label is ambiguous, not privileged.
    exact = [(key, rule) for key, rule in package.actions.items()
             if rule.label.strip() and _normalize_task_text(rule.label) == text]
    matches = [(key, rule) for key, rule in package.actions.items()
               if rule.label.strip() and (
                   _normalize_task_text(rule.label) == text
                   or any(text == prefix.casefold() + _normalize_task_text(rule.label)
                          for prefix in _INTENT_PREFIXES)
               )]
    if not matches:
        if any(_normalize_task_text(rule.label) in text for rule in package.actions.values()
               if rule.label.strip()):
            return _escalate("narrative", "narrative_required")
        return _escalate("unknown", "unknown_rule")
    if len(matches) != 1:
        return _escalate("ambiguous", "ambiguous_rule")
    action_id, rule = matches[0]
    if promotion_rule_id is not None and action_id == promotion_rule_id:
        # The F5 rule remains selectable only through its reviewed dedicated option.
        return _escalate("dedicated_authority", "dedicated_authority_required")
    if isinstance(rule, DirectedContestActionRule):
        # The trusted reviewed saved-option path will own this new action.
        # Ordinary free-text/model routing cannot choose its target or authority.
        return _escalate("target_required", "target_required")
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
        # Exact label only; negation/ambiguity/high-impact text markers were
        # already excluded. Prefixed/free-text intent keeps the old fence.
        if not (exact and request.player_action.strip() == rule.label.strip()
                and _reviewed_layered_transition(package, rule)):
            return _escalate("high_impact", "high_impact")
    actors = [character for character in request.world.world_bible.characters
              if character.name == request.world.protagonist_name]
    if len(actors) != 1:
        return _escalate("invalid_context", "invalid_actor_context")
    candidate = RuleCandidate(action_id, rule.label, rule.minutes)
    if exact and rule.success_percent in {0, 100}:
        return TaskEligibility("deterministic_rule", "local", "exact_rule", candidate)
    return TaskEligibility("structured_intent", "jev", "structured_rule_intent", candidate)
