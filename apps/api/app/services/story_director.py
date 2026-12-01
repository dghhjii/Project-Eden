import json
import logging

from app.schemas import (
    CacheMetrics, Choice, GameTurnRequest, ScenePlan, StateDelta, StoryTurn,
    StoryDirectorOutput, WorldDefinition, WorldState,
)
from app.services.budget_manager import check_budget, load_budget_config, estimate_usage_cost
from app.services.llm_client import OpenAICompatibleClient, cache_metrics_from_usage, parse_json_content
from app.services.prompt_builder import build_story_messages
from app.services.state_engine import build_fallback_state_delta
from app.services.scene_director import normalize_scene_plan

logger = logging.getLogger(__name__)


async def direct_story_turn(
    request: GameTurnRequest,
) -> tuple[StoryTurn, StateDelta, str, CacheMetrics]:
    client = OpenAICompatibleClient()
    if client.configured:
        messages = build_story_messages(request)
        budget_config = load_budget_config()
        budget_decision = check_budget(
            request.world_state,
            "primary",
            json.dumps(messages, ensure_ascii=False, separators=(",", ":")),
            budget_config.max_primary_output_tokens,
        )
        if not budget_decision.allowed:
            logger.info("Primary story call skipped by session budget guard")
            fallback_turn = normalize_scene_plan(
                request.world, request.world_state, build_fallback_turn(request)
            )
            return (
                fallback_turn,
                build_fallback_state_delta(request),
                "budget-fallback",
                CacheMetrics(
                    budget_blocked=True,
                    estimated_cost_usd=budget_decision.estimated_cost_usd,
                ),
            )
        try:
            if request.world_state.budget_enabled:
                result = await client.complete(
                    messages, max_tokens=budget_config.max_primary_output_tokens
                )
            else:
                result = await client.complete(messages)
            payload = parse_json_content(result.content)
            if isinstance(payload.get("turn"), dict):
                output = StoryDirectorOutput.model_validate(payload)
            else:
                output = StoryDirectorOutput(
                    turn=StoryTurn.model_validate(payload),
                    state_delta=StateDelta.model_validate(payload.get("state_delta") or {}),
                )
            normalized_turn = normalize_scene_plan(
                request.world,
                request.world_state,
                output.turn,
            )
            actual_cost = estimate_usage_cost("primary", result.usage)
            if actual_cost is None:
                actual_cost = budget_decision.estimated_cost_usd
            return (
                normalized_turn,
                output.state_delta,
                result.model,
                CacheMetrics(
                    **cache_metrics_from_usage(result.usage),
                    estimated_cost_usd=actual_cost,
                ),
            )
        except Exception as error:
            logger.warning("Story direction fell back to local turn (%s)", type(error).__name__)

    fallback_turn = normalize_scene_plan(
        request.world,
        request.world_state,
        build_fallback_turn(request),
    )
    return (
        fallback_turn,
        build_fallback_state_delta(request),
        "local-fallback",
        CacheMetrics(),
    )


def build_fallback_turn(request: GameTurnRequest) -> StoryTurn:
    action = request.player_action.strip()[:180]
    if any(word in action for word in ("相信", "跟随", "帮助", "一起", "保护", "陪")):
        intent = "trust"
        narration = "你选择与她并肩。原本沉寂的星图亮起一条细长的蓝色路径，通向档案馆从未开放过的第七层。"
        dialogue = "谢谢你愿意相信我。接下来看到的东西，可能会改变你对这个世界的全部认识。"
    elif any(word in action for word in ("拒绝", "离开", "质疑", "警惕", "停止")):
        intent = "cautious"
        narration = "你没有立刻靠近。警示灯在墙面上缓慢闪烁，档案封面上的符号却因此变得更加清晰。"
        dialogue = "你比我想象得谨慎。也许这是好事——这座档案馆并不总是欢迎活人。"
    elif any(word in action for word in ("观察", "检查", "星图", "记录", "查看", "研究")):
        intent = "observe"
        narration = "你仔细观察那些光点，发现它们并非随机闪烁，而是在重复一个尚未被破译的坐标。"
        dialogue = "等等……这个坐标不在任何星图上。它指向的地方，应该早就不存在了。"
    elif any(word in action for word in ("问", "询问", "为什么", "是谁", "来历", "解释")):
        intent = "ask"
        narration = "莉雅沉默片刻。她将手放在档案边缘，像是在确认某段不愿回忆的往事。"
        dialogue = "三百年前，我的导师也见过这道光。第二天，他和那颗星球一起从所有记录中消失了。"
    else:
        intent = "investigate"
        narration = "你的行动让档案产生了新的变化。纸页无风自动，一行陌生文字浮现在空白处。"
        dialogue = "我会记住你的决定：“" + action + "”。也许它会成为我们找到答案的关键。"

    if len(request.history) >= 3 and intent == "investigate":
        narration = "蓝色路径穿过层层书架，尽头是一扇从未出现在建筑图纸上的门。门后传来熟悉的声音。"
        dialogue = "门后面……有人在叫我的名字。可那个人，已经不可能还在这里了。"

    if intent == "trust":
        choices = [
            Choice(id="follow-light", label="跟随走廊尽头的蓝色微光", intent="investigate"),
            Choice(id="ask-past", label="问她是否曾见过这颗星球", intent="ask"),
            Choice(id="keep-record", label="先记录眼前发生的一切", intent="observe"),
        ]
    elif intent == "cautious":
        choices = [
            Choice(id="stand-ground", label="留在原地，等待档案回应", intent="observe"),
            Choice(id="leave-room", label="带莉雅离开档案室", intent="cautious"),
            Choice(id="open-together", label="和莉雅一起打开档案", intent="trust"),
        ]
    else:
        choices = [
            Choice(id="follow-thread", label="沿着光线寻找源头", intent="investigate"),
            Choice(id="question-record", label="追问档案中缺失的部分", intent="ask"),
            Choice(id="wait-and-see", label="暂时不行动，观察变化", intent="observe"),
        ]

    mood = {
        "trust": "warm",
        "cautious": "tension",
        "ask": "somber",
        "observe": "mystery",
        "investigate": "mystery",
    }.get(intent, "serene")
    return StoryTurn(
        chapter="第一章 · 档案馆苏醒",
        narration=narration,
        speaker_name=request.world.protagonist_name,
        speaker_role=request.world.protagonist_role,
        dialogue=dialogue,
        choices=choices,
        scene=ScenePlan(
            background_location_id=request.world_state.current_location_id,
            mood=mood,
            transition="fade",
        ),
    )



def reconcile_rejected_location_change(
    turn: StoryTurn,
    world: WorldDefinition,
    current_state: WorldState,
    proposed_delta: StateDelta,
    accepted_state: WorldState,
) -> StoryTurn:
    """Keep the player-facing narrative aligned with an accepted location state.

    A model-proposed destination is not a fact. If StateTransition did not
    accept that exact destination, replace outcome-claiming prose with a
    deterministic description of the accepted location.
    """
    raw_proposed_location_id = proposed_delta.current_location_id
    if not raw_proposed_location_id:
        return turn
    proposed_location_id = raw_proposed_location_id.strip()
    if (
        proposed_location_id
        and (
            proposed_location_id == current_state.current_location_id
            or accepted_state.current_location_id == proposed_location_id
        )
    ):
        return turn

    target_location = next(
        (
            item for item in world.world_bible.locations
            if item.id == proposed_location_id
        ),
        None,
    )
    current_location = next(
        (
            item for item in world.world_bible.locations
            if item.id == accepted_state.current_location_id
        ),
        None,
    )
    target_name = target_location.name if target_location else "目的地"
    current_name = current_location.name if current_location else "当前位置"
    return turn.model_copy(
        update={
            "chapter": f"行动受阻 · 前往{target_name}",
            "narration": (
                f"你尝试前往{target_name}，但这次移动未能确认。"
                f"当前地点仍是{current_name}。"
            ),
            "dialogue": (
                f"目的地还没有确认。我们先确认当前位置，再决定下一步。"
            ),
        }
    )


def reconcile_rejected_story_event_claims(
    turn: StoryTurn,
    proposed_delta: StateDelta,
    accepted_state: WorldState,
) -> StoryTurn:
    """Qualify verbatim story-event claims that have no accepted event record.

    StateDelta.events are proposals. Only a matching summary in the accepted
    WorldState can support presenting that proposed event as an established fact.
    This intentionally handles exact summary matches, not fuzzy paraphrases.
    """
    accepted_summaries = {
        event.summary.strip()[:500]
        for event in accepted_state.events
        if event.summary and event.summary.strip()
    }
    rejected_summaries = [
        proposal.summary.strip()[:500]
        for proposal in proposed_delta.events
        if proposal.summary.strip()[:500]
        and proposal.summary.strip()[:500] not in accepted_summaries
        and (
            proposal.summary.strip()[:500] in turn.chapter
            or proposal.summary.strip()[:500] in turn.narration
            or proposal.summary.strip()[:500] in turn.dialogue
        )
    ]
    if not rejected_summaries:
        return turn

    chapter = turn.chapter
    narration = turn.narration
    dialogue = turn.dialogue
    for summary in dict.fromkeys(rejected_summaries):
        if summary in chapter:
            chapter = chapter.replace(summary, "事件待确认")
        if summary in narration:
            narration = narration.replace(
                summary, f"关于“{summary}”的情况尚未得到确认"
            )
        if summary in dialogue:
            dialogue = dialogue.replace(summary, "这件事还没有得到确认")

    return turn.model_copy(
        update={
            "chapter": chapter,
            "narration": narration,
            "dialogue": dialogue,
        }
    )


def reconcile_rejected_npc_interaction_claims(
    turn: StoryTurn,
    proposed_delta: StateDelta,
    accepted_state: WorldState,
) -> StoryTurn:
    """Qualify exact NPC-interaction claims that lack an accepted interaction event."""
    accepted_interactions = {
        (
            event.summary.strip()[:500],
            frozenset(event.participant_character_ids),
        )
        for event in accepted_state.events
        if (
            event.event_type == "npc_interaction"
            and event.summary
            and event.summary.strip()
        )
    }
    rejected_summaries = [
        proposal.summary.strip()[:500]
        for proposal in proposed_delta.npc_interactions
        if proposal.summary.strip()[:500]
        and (
            proposal.summary.strip()[:500],
            frozenset({
                proposal.actor_character_id.strip(),
                proposal.target_character_id.strip(),
            }),
        ) not in accepted_interactions
        and (
            proposal.summary.strip()[:500] in turn.chapter
            or proposal.summary.strip()[:500] in turn.narration
            or proposal.summary.strip()[:500] in turn.dialogue
        )
    ]
    if not rejected_summaries:
        return turn

    chapter = turn.chapter
    narration = turn.narration
    dialogue = turn.dialogue
    for summary in dict.fromkeys(rejected_summaries):
        if summary in chapter:
            chapter = chapter.replace(summary, "互动待确认")
        if summary in narration:
            narration = narration.replace(
                summary, f"关于“{summary}”的互动尚未得到确认"
            )
        if summary in dialogue:
            dialogue = dialogue.replace(summary, "这段互动还没有得到确认")

    return turn.model_copy(
        update={
            "chapter": chapter,
            "narration": narration,
            "dialogue": dialogue,
        }
    )
