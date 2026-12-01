"""Post-transition reconciliation of StoryDirector prose against accepted state."""

from dataclasses import dataclass

from app.schemas import StateDelta, StoryTurn, WorldDefinition, WorldState


@dataclass(frozen=True)
class AcceptedNarrativeContext:
    """Immutable internal view of a proposal and the state accepted by the backend."""

    world: WorldDefinition
    current_state: WorldState
    proposed_delta: StateDelta
    accepted_state: WorldState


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
    """Qualify verbatim story-event claims without a matching accepted event identity.

    StateDelta.events are proposals. A matching accepted story_event must preserve the
    exact summary, raw location ID, and participant-character set. This intentionally
    handles exact identity matches, not fuzzy paraphrases.
    """
    accepted_story_events = {
        (
            event.summary.strip()[:500],
            event.location_id,
            frozenset(event.participant_character_ids),
        )
        for event in accepted_state.events
        if event.event_type == "story_event" and event.summary and event.summary.strip()
    }
    rejected_summaries = [
        proposal.summary.strip()[:500]
        for proposal in proposed_delta.events
        if proposal.summary.strip()[:500]
        and (
            proposal.summary.strip()[:500],
            proposal.location_id,
            frozenset(proposal.participant_character_ids),
        ) not in accepted_story_events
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


def _normalized_location_id(value: str | None) -> str | None:
    normalized = value.strip() if value else ""
    return normalized or None


def reconcile_rejected_npc_interaction_claims(
    turn: StoryTurn,
    proposed_delta: StateDelta,
    accepted_state: WorldState,
) -> StoryTurn:
    """Require matching summary, location and participants for NPC interaction claims."""
    accepted_interactions = {
        (
            event.summary.strip()[:500],
            _normalized_location_id(event.location_id),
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
            _normalized_location_id(proposal.location_id),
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


def reconcile_rejected_faction_action_claims(
    turn: StoryTurn,
    proposed_delta: StateDelta,
    accepted_state: WorldState,
) -> StoryTurn:
    """Qualify faction-action claims unless a matching typed event was accepted."""
    accepted_actions = {
        (
            event.summary.strip()[:500],
            (
                (event.actor_ref.kind, event.actor_ref.id)
                if event.actor_ref is not None
                else None
            ),
            frozenset((ref.kind, ref.id) for ref in event.target_refs),
            frozenset(event.participant_character_ids),
            _normalized_location_id(event.location_id),
        )
        for event in accepted_state.events
        if (
            event.event_type == "faction_action"
            and event.summary
            and event.summary.strip()
        )
    }
    rejected_summaries = []
    for proposal in proposed_delta.faction_actions:
        summary = proposal.summary.strip()[:500]
        if not summary:
            continue
        faction_id = proposal.faction_id.strip()
        target_faction_id = (proposal.target_faction_id or "").strip() or None
        actor_ids = list(dict.fromkeys(
            character_id.strip() for character_id in proposal.actor_character_ids
            if character_id.strip()
        ))
        target_ids = list(dict.fromkeys(
            character_id.strip() for character_id in proposal.target_character_ids
            if character_id.strip()
        ))
        target_refs = set()
        if target_faction_id:
            target_refs.add(("faction", target_faction_id))
        target_refs.update(
            ("character", character_id) for character_id in target_ids
        )
        identity = (
            summary,
            ("faction", faction_id),
            frozenset(target_refs),
            frozenset(actor_ids + target_ids),
            _normalized_location_id(proposal.location_id),
        )
        if identity not in accepted_actions and (
            summary in turn.chapter
            or summary in turn.narration
            or summary in turn.dialogue
        ):
            rejected_summaries.append(summary)

    if not rejected_summaries:
        return turn

    chapter = turn.chapter
    narration = turn.narration
    dialogue = turn.dialogue
    for summary in dict.fromkeys(rejected_summaries):
        if summary in chapter:
            chapter = chapter.replace(summary, "势力行动待确认")
        if summary in narration:
            narration = narration.replace(
                summary, f"关于“{summary}”的势力行动尚未得到确认"
            )
        if summary in dialogue:
            dialogue = dialogue.replace(summary, "这项势力行动还没有得到确认")

    return turn.model_copy(
        update={
            "chapter": chapter,
            "narration": narration,
            "dialogue": dialogue,
        }
    )



def reconcile_rejected_npc_action_claims(
    turn: StoryTurn,
    proposed_delta: StateDelta,
    accepted_state: WorldState,
) -> StoryTurn:
    """Qualify NPC-action claims unless this exact plan step was accepted this turn."""
    accepted_events_by_id = {
        event.id: event
        for event in accepted_state.events
        if event.event_type == "npc_action" and event.id and event.summary
    }
    accepted_plans_by_id = {plan.id: plan for plan in accepted_state.npc_plans}
    rejected_summaries = []
    for proposal in proposed_delta.npc_actions:
        summary = proposal.summary.strip()[:500]
        if not summary:
            continue
        character_id = proposal.character_id.strip()
        event_id = (
            f"turn-{accepted_state.turn_index}-npc-action-{proposal.id.strip()}"
        )[:96]
        event = accepted_events_by_id.get(event_id)
        plan = accepted_plans_by_id.get(proposal.plan_id.strip())
        step = (
            next((item for item in plan.steps if item.id == proposal.step_id), None)
            if plan is not None
            else None
        )
        accepted_identity_matches = (
            event is not None
            and event.turn_index == accepted_state.turn_index
            and event.summary.strip()[:500] == summary
            and event.actor_ref is not None
            and event.actor_ref.kind == "character"
            and event.actor_ref.id == character_id
            and event.source_action_id in {None, event_id}
            and plan is not None
            and plan.character_id == character_id
            and plan.last_event_id == event_id
            and step is not None
            and step.last_event_id == event_id
        )
        if not accepted_identity_matches and (
            summary in turn.chapter
            or summary in turn.narration
            or summary in turn.dialogue
        ):
            rejected_summaries.append(summary)

    if not rejected_summaries:
        return turn

    chapter = turn.chapter
    narration = turn.narration
    dialogue = turn.dialogue
    for summary in dict.fromkeys(rejected_summaries):
        if summary in chapter:
            chapter = chapter.replace(summary, "NPC 行动待确认")
        if summary in narration:
            narration = narration.replace(
                summary, f"关于“{summary}”的 NPC 行动尚未得到确认"
            )
        if summary in dialogue:
            dialogue = dialogue.replace(summary, "这项 NPC 行动还没有得到确认")

    return turn.model_copy(
        update={
            "chapter": chapter,
            "narration": narration,
            "dialogue": dialogue,
        }
    )

def reconcile_story_turn(
    turn: StoryTurn,
    context: AcceptedNarrativeContext,
) -> StoryTurn:
    """Apply all deterministic post-transition narrative consistency guards."""
    turn = reconcile_rejected_location_change(
        turn,
        context.world,
        context.current_state,
        context.proposed_delta,
        context.accepted_state,
    )
    turn = reconcile_rejected_story_event_claims(
        turn, context.proposed_delta, context.accepted_state
    )
    turn = reconcile_rejected_npc_interaction_claims(
        turn, context.proposed_delta, context.accepted_state
    )
    turn = reconcile_rejected_faction_action_claims(
        turn, context.proposed_delta, context.accepted_state
    )
    turn = reconcile_rejected_npc_action_claims(
        turn, context.proposed_delta, context.accepted_state
    )
    return turn
