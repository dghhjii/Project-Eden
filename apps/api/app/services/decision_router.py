from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass
from typing import Any

from app.schemas import (
    Choice,
    GameTurnRequest,
    ScenePlan,
    StateDelta,
    StoryTurn,
)
from app.services.jev_client import JevClient
from app.services.rule_engine import RulePackage
from app.compat.legacy_runtime import budget_metadata_from_legacy_state
from app.domain.runtime import SessionRuntimeMetadata
from app.services.budget_manager import check_runtime_budget
from app.services.narrative_consistency import (
    AcceptedNarrativeContext, newly_accepted_event_ids, safe_outcome_turn,
)
from app.services.state_transition import RuleActionAcceptance

logger = logging.getLogger(__name__)

MIN_LOCAL_ROUTE_CONFIDENCE = 0.75
MAX_LOCAL_ACTION_CANDIDATES = 18
_NEGATION_MARKERS = ("不", "别", "不要", "拒绝", "取消", "停止", "不想", "没有", "并非")


@dataclass(frozen=True)
class ActionRoute:
    mode: str
    reason: str
    action_id: str = ""
    action_label: str = ""
    confidence: float = 0.0
    model: str = "typesafe/jev"
    usage: dict[str, Any] | None = None
    estimated_cost_usd: float | None = None


def _eligible_actions(request: GameTurnRequest) -> list[tuple[str, str, int]]:
    """Only offer explicit, self-contained action labels to the cheap router."""
    action_text = request.player_action.strip()
    if not action_text or any(marker in action_text for marker in _NEGATION_MARKERS):
        return []
    try:
        package = RulePackage.model_validate(request.world.world_bible.mechanics or {})
    except (ValueError, TypeError):
        return []
    actions: list[tuple[str, str, int]] = []
    for action_id, action in package.actions.items():
        if action.requires_target or action.same_location:
            continue
        if action.label and action.label.casefold() in action_text.casefold():
            actions.append((action_id, action.label, action.minutes))
    return actions[:MAX_LOCAL_ACTION_CANDIDATES]


async def route_player_action(
    request: GameTurnRequest,
    *,
    runtime_metadata: SessionRuntimeMetadata | None = None,
) -> ActionRoute:
    """Use JEV to route explicit, safe rule actions; escalate everything else."""
    actions = _eligible_actions(request)
    if not actions:
        return ActionRoute(mode="deepseek", reason="no_unambiguous_local_rule")

    client = JevClient()
    if not client.configured:
        return ActionRoute(mode="deepseek", reason="jev_unavailable")

    protagonist = next(
        (item for item in request.world.world_bible.characters
         if item.name == request.world.protagonist_name),
        None,
    )
    player_entity_id = f"character:{protagonist.id}" if protagonist else ""
    criteria = {
        "deepseek": "需要解释复杂动机、处理人际关系、目标冲突、陌生行动或叙事推理，必须交给高能力叙事模型。",
    }
    action_map: dict[str, tuple[str, str, int]] = {}
    for index, action in enumerate(actions):
        option = f"local_{index}"
        action_map[option] = action
        criteria[option] = f"玩家明确要求执行规则动作“{action[1]}”；它是无需目标人物的单步行动，可直接由本地规则引擎结算。"
    protagonist_events = [
        {
            "summary": event.summary[:120],
            "importance": event.importance,
            "world_time": event.world_time,
        }
        for event in sorted(
            request.world_state.events,
            key=lambda item: (item.day_index, item.minute_of_day, item.turn_index),
            reverse=True,
        )
        if protagonist and protagonist.id in event.known_by_character_ids
    ][:4]
    state = {
        "world": {
            "genre": request.world.world_bible.genre,
            "tone": request.world.world_bible.tone,
        },
        "world_time": request.world_state.world_time,
        "player_action": request.player_action.strip()[:180],
        "recent_player_actions": request.history[-3:],
        "player_attributes": request.world_state.entity_attributes.get(player_entity_id, {}),
        "player_known_events": protagonist_events,
        "candidate_actions": [
            {"id": key, "label": label, "minutes": minutes}
            for key, label, minutes in actions
        ],
        "routing_policy": [
            "只在玩家明确表达某个候选动作，且无需目标人物或复杂解释时选择 local_*。",
            "否定、犹豫、条件不明、多人互动、情感转折、重大后果、规则未覆盖，一律选择 deepseek。",
            "不确定时选择 deepseek；本路由不修改世界状态。",
        ],
    }
    questions = {
        "route": {
            "type": "choice",
            "instructions": (
                "判断当前玩家输入能否安全地直接映射到一个候选本地行动。"
                "只有明确、单一、无需目标人物的行动才选对应 local_*；"
                "所有复杂、含糊、否定或需要叙事推理的情况选 deepseek。"
            ),
            "criteria": criteria,
        }
    }
    budget_decision = check_runtime_budget(
        runtime_metadata.budget if runtime_metadata is not None
        else budget_metadata_from_legacy_state(request.world_state),
        "jev",
        json.dumps({"state": state, "questions": questions}, ensure_ascii=False, separators=(",", ":")),
        24,
    )
    if not budget_decision.allowed:
        return ActionRoute(mode="deepseek", reason="budget_skipped_jev")
    try:
        result = await client.evaluate(state, questions)
    except Exception as error:
        logger.warning("JEV player-action routing skipped (%s)", type(error).__name__)
        return ActionRoute(
            mode="deepseek",
            reason="jev_request_failed",
            model=client.model,
            estimated_cost_usd=budget_decision.estimated_cost_usd,
        )

    answer = result.answers.get("route", {})
    selected = answer.get("choice")
    probabilities = answer.get("probabilities") or {}
    confidence = answer.get("confidence")
    if not isinstance(confidence, (int, float)) or isinstance(confidence, bool):
        confidence = probabilities.get(selected, 0.0) if isinstance(probabilities, dict) else 0.0
    if not isinstance(confidence, (int, float)) or isinstance(confidence, bool):
        confidence = 0.0
    confidence = min(1.0, max(0.0, float(confidence)))
    if selected not in action_map or confidence < MIN_LOCAL_ROUTE_CONFIDENCE:
        return ActionRoute(
            mode="deepseek",
            reason="jev_escalated" if selected == "deepseek" else "jev_low_confidence",
            confidence=confidence,
            model=result.model,
            usage=result.usage,
            estimated_cost_usd=budget_decision.estimated_cost_usd,
        )
    action_id, label, _minutes = action_map[selected]
    return ActionRoute(
        mode="local",
        reason="jev_confirmed_simple_action",
        action_id=action_id,
        action_label=label,
        confidence=confidence,
        model=result.model,
        usage=result.usage,
        estimated_cost_usd=budget_decision.estimated_cost_usd,
    )


def build_local_action_turn(
    request: GameTurnRequest, route: ActionRoute
) -> tuple[StoryTurn, StateDelta]:
    """Build a deliberately concise, non-speculative turn without a prose-model call."""
    turn = StoryTurn(
        chapter=f"行动 · {route.action_label}",
        narration=f"你决定{route.action_label}。",
        speaker_name=request.world.protagonist_name,
        speaker_role=request.world.protagonist_role,
        dialogue="行动结果将由这个世界的既定规则决定。",
        choices=[
            Choice(id="continue-action", label="继续当前行动", intent="continue"),
            Choice(id="observe-change", label="观察周围的变化", intent="observe"),
            Choice(id="pause-action", label="暂时停下来", intent="pause"),
        ],
        scene=ScenePlan(
            background_location_id=request.world_state.current_location_id,
            mood="serene",
            transition="cut",
        ),
    )
    delta = StateDelta(
        time_advance_minutes=0,
        rule_actions=[{
            "action_id": route.action_id,
            "summary": route.action_label,
            "importance": 2,
        }],
    )
    return turn, delta


def finalize_local_action_turn(
    turn: StoryTurn,
    route: ActionRoute,
    context: AcceptedNarrativeContext,
) -> StoryTurn:
    """Render local success only from a retained, invocation-local acceptance."""
    state = context.accepted_state
    eligible = newly_accepted_event_ids(context.current_state, state)
    if context.accepted_proposal_event_ids is not None:
        eligible &= context.accepted_proposal_event_ids
    proposals = context.proposed_delta.rule_actions
    receipt = None
    if len(proposals) == 1 and proposals[0].action_id == route.action_id:
        matches = [
            item for item in (context.proposal_receipts or ())
            if isinstance(item, RuleActionAcceptance)
            and item.kind == "rule_action"
            and item.proposal_index == 0
            and item.rule_id == route.action_id
            and item.proposal_json == proposals[0].model_dump_json()
            and item.event_id in eligible
            and item.action_id == item.event_id
            and item.execution_proposal_id
        ]
        if len(matches) == 1:
            candidate = matches[0]
            events = [event for event in state.events if event.id == candidate.event_id]
            if len(events) == 1:
                event = events[0]
                if (
                    event.event_type == "rule_action"
                    and event.turn_index == state.turn_index
                    and event.source_action_id == candidate.action_id
                    and event.summary == candidate.event_summary
                    and event.actor_ref is not None
                    and event.actor_ref.storage_key == candidate.actor_key
                    and tuple(ref.storage_key for ref in event.target_refs) == candidate.target_keys
                    and event.location_id == candidate.location_id
                ):
                    receipt = candidate
    if receipt is not None and receipt.outcome == "success":
        return turn.model_copy(update={
            "chapter": f"行动结算 · {route.action_label}",
            "narration": receipt.event_summary,
            "dialogue": "这次行动已经完成。我可以根据结果决定接下来怎么做。",
        })
    if receipt is not None and receipt.outcome == "failure":
        return safe_outcome_turn(
            state, chapter="行动未达成预期",
            narration="行动已经结算，但未达成预期。已接受的世界变化仍然保留。",
            dialogue="请根据实际结算结果决定下一步。",
        )
    return safe_outcome_turn(
        state, chapter=f"行动受阻 · {route.action_label}",
        narration="本次行动没有得到有效的接受证据，不能确认执行成功。请检查当前状态。",
        dialogue="我需要先确认限制条件，再决定是否重新尝试。",
    )
