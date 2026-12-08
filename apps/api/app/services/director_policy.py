"""N12 bounded narrative-director policy over accepted evidence and legal proposals.

This module ranks only backend-admitted candidates. Styles alter selection priority,
never action authority, URE formulas, NPC decisions, or accepted outcomes.
"""
from __future__ import annotations

from app.domain.actions import ExternalPairPayload, OpportunityOpenPayload, ResourceGrantPayload
from app.schemas import (
    NplEventRelationRecord, NplProgramInstanceRecord, NplProgramWaitBoundaryRecord,
    WorldState,
)
from app.services.story_patterns import GoalExecutionObstruction
from app.services.opportunity_rules import COOLDOWN_MINUTES, CompetitiveOpportunityConfig, config_for

STRATEGIES = (
    "observe", "foreshadow", "advance_existing_story",
    "raise_pressure", "alleviate", "resolve",
)
CATEGORIES = (
    "threat", "opportunity", "relationship", "discovery",
    "turning_point", "recovery",
)
FAMILIES = (
    "opportunity", "competition", "decline",
    "obstruction", "revelation", "foreshadow",
)
DIRECTOR_COOLDOWN_MINUTES = COOLDOWN_MINUTES
STYLE_GUIDANCE = {
    "natural_simulation": "Prefer observing and allowing ordinary actor/world processes to continue; intervene only for verified competition or obstruction.",
    "daily_life": "Prefer relationship context, modest lawful opportunities and recovery; do not escalate ordinary peaceful play into crisis.",
    "balanced": "Balance existing opportunities, relationships, discoveries and recovery without favoring artificial escalation.",
    "epic": "Emphasize evidence-backed discoveries and genuine turning points; never invent stakes, threats or terminal outcomes.",
    "high_pressure": "Foreground only already verified competition or obstruction; never manufacture scarcity, conflict, loss or hardship.",
}


def absolute_minute(state: WorldState) -> int:
    return (state.day_index - 1) * 1440 + state.minute_of_day


def director_cooldown_active(state: WorldState) -> bool:
    """Only director-created interventions consume this clock; natural events do not."""
    return absolute_minute(state) < state.director_cooldown_until_minute


def record_director_intervention(state: WorldState) -> None:
    """F3-only mutation after a matching intervention receipt has been accepted."""
    now = absolute_minute(state)
    state.director_last_intervention_minute = now
    state.director_last_intervention_turn = state.turn_index
    state.director_cooldown_until_minute = now + DIRECTOR_COOLDOWN_MINUTES


def _is_competitive_opening(world, proposal) -> bool:
    payload = getattr(proposal, "payload", None)
    if world is None or not isinstance(payload, OpportunityOpenPayload):
        return False
    try:
        _, spec, _ = config_for(world, payload.opportunity_id)
        return isinstance(spec, CompetitiveOpportunityConfig)
    except (ValueError, TypeError, KeyError):
        return False


def _family(world, state: WorldState, patterns, candidates) -> str | None:
    if (any(isinstance(getattr(p, "payload", None), ExternalPairPayload) for p in candidates)
            or any(_is_competitive_opening(world, p) for p in candidates)):
        return "competition"
    if any(isinstance(p, GoalExecutionObstruction) for p in patterns):
        return "obstruction"
    if any(isinstance(getattr(p, "payload", None), (OpportunityOpenPayload, ResourceGrantPayload))
           for p in candidates):
        return "opportunity"
    if any("decline_opportunity_" in (event.source_action_id or "") for event in state.events[-32:]):
        return "decline"
    if any(isinstance(row, NplEventRelationRecord) for row in state.npl_event_relations):
        return "revelation"
    if any(
        isinstance(row, NplProgramInstanceRecord)
        and row.status == "active"
        and isinstance(row.wait_boundary, NplProgramWaitBoundaryRecord)
        for row in state.npl_program_instances
    ):
        return "foreshadow"
    return None


def _terminal_work_clear(state: WorldState) -> bool:
    for goal in state.npc_goals:
        if goal.status not in {"completed", "failed"}:
            continue
        if any(p.character_id == goal.character_id and p.goal_id == goal.goal_id
               and p.status == "active" for p in state.npc_plans):
            continue
        if any(t.goal_character_id == goal.character_id and t.goal_id == goal.goal_id
               and t.status in {"open", "in_progress", "blocked"} for t in state.tasks):
            continue
        return True
    return False


def derive_director_direction(state: WorldState, patterns=(), candidates=(), world=None) -> tuple[str | None, str, str | None]:
    """Return (evidence family, strategy, intervention category) from typed evidence only."""
    family = _family(world, state, patterns, candidates)
    if family in {"competition", "obstruction"}:
        return family, "raise_pressure", "threat"
    if family == "opportunity":
        if any(isinstance(getattr(p, "payload", None), ResourceGrantPayload) for p in candidates):
            return family, "alleviate", "recovery"
        if candidates:
            return family, "alleviate", "opportunity"
    if family == "decline":
        return family, "advance_existing_story", "turning_point"
    if family == "revelation":
        return family, "foreshadow", "discovery"
    if family == "foreshadow":
        return family, "foreshadow", "discovery"
    if _terminal_work_clear(state):
        return family, "resolve", "turning_point"
    if any(goal.status == "active" for goal in state.npc_goals):
        category = "relationship" if state.relationships or state.npc_relationships else "turning_point"
        return family, "advance_existing_story", category
    return family, "observe", None


def director_policy_context(state: WorldState, patterns=(), candidates=(),
                            style: str = "balanced", world=None) -> dict[str, object]:
    family, strategy, category = derive_director_direction(state, patterns, candidates, world)
    return {
        "style": style,
        "style_guidance": STYLE_GUIDANCE.get(style, STYLE_GUIDANCE["balanced"]),
        "strategy": strategy,
        "evidence_family": family,
        "category": category,
        "available_strategies": list(STRATEGIES),
        "intervention_categories": list(CATEGORIES),
        "evidence_families": list(FAMILIES),
        "cooldown_active": director_cooldown_active(state),
        "cooldown_minutes": DIRECTOR_COOLDOWN_MINUTES,
        "policy": (
            "Observe is always valid. Foreshadow and advance-existing-story may only use accepted "
            "events, current F7 threads and N11 direct relations. Raise-pressure never invents a "
            "threat or forces hardship. Alleviate may select only an already legal opportunity or "
            "resource proposal. Resolve applies only to a genuinely terminal goal with no active "
            "work; it is never a global ending. Style changes ranking/presentation only."
        ),
    }


def _candidate_kind(proposal, world=None) -> str:
    payload = getattr(proposal, "payload", None)
    if isinstance(payload, ExternalPairPayload) or _is_competitive_opening(world, proposal):
        return "competition"
    if isinstance(payload, ResourceGrantPayload):
        return "recovery"
    if isinstance(payload, OpportunityOpenPayload):
        return "opportunity"
    return "unknown"


def order_director_candidates(style: str, candidates: tuple, world=None) -> tuple:
    """Stable style-aware ranking; preserves the existing order within each class."""
    priorities = {
        "natural_simulation": {"competition": 0, "opportunity": 1, "recovery": 2, "unknown": 3},
        "daily_life": {"recovery": 0, "opportunity": 1, "competition": 2, "unknown": 3},
        "balanced": {"opportunity": 0, "competition": 1, "recovery": 2, "unknown": 3},
        "epic": {"competition": 0, "recovery": 1, "opportunity": 2, "unknown": 3},
        "high_pressure": {"competition": 0, "opportunity": 1, "recovery": 2, "unknown": 3},
    }.get(style, {"opportunity": 0, "competition": 1, "recovery": 2, "unknown": 3})
    return tuple(item for _, item in sorted(
        enumerate(candidates),
        key=lambda pair: (priorities[_candidate_kind(pair[1], world)], pair[0]),
    ))


def local_director_choice_allowed(style: str, patterns, candidates, world=None) -> bool:
    """Natural-simulation style declines routine interventions absent verified tension."""
    if not candidates:
        return False
    if style not in {"natural_simulation", "high_pressure"}:
        return True
    return any(isinstance(p, GoalExecutionObstruction) for p in patterns) or any(
        isinstance(getattr(p, "payload", None), ExternalPairPayload) or _is_competitive_opening(world, p)
        for p in candidates
    )
