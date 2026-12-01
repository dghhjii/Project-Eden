"""Post-transition reconciliation of StoryDirector prose against accepted state."""

from dataclasses import dataclass

from app.schemas import StateDelta, StoryTurn, WorldDefinition, WorldState
from app.services.state_transition import ProposalAcceptance


@dataclass(frozen=True)
class AcceptedNarrativeContext:
    """Immutable internal view of a proposal and the state accepted by the backend."""

    world: WorldDefinition
    current_state: WorldState
    proposed_delta: StateDelta
    accepted_state: WorldState
    # Actual API callers capture this set before background social simulation.
    accepted_proposal_event_ids: frozenset[str] | None = None
    proposal_receipts: tuple[ProposalAcceptance, ...] | None = None



def newly_accepted_event_ids(
    current_state: WorldState, accepted_state: WorldState,
) -> frozenset[str]:
    """Only new records from an advancing transition can prove its outcome."""
    if accepted_state.turn_index <= current_state.turn_index:
        return frozenset()
    prior_ids = {event.id for event in current_state.events}
    return frozenset(
        event.id for event in accepted_state.events
        if event.turn_index == accepted_state.turn_index
        and event.id not in prior_ids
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


def _has_matching_receipt(
    accepted: dict[str, tuple], identity: tuple, proposal_index: int,
    kind: str, receipts: tuple[ProposalAcceptance, ...] | None,
) -> bool:
    # Compatibility for isolated legacy guard callers with explicit eligible IDs.
    # Both API paths always provide receipts, including an empty tuple.
    if receipts is None:
        return identity in accepted.values()
    return any(
        receipt.kind == kind and receipt.proposal_index == proposal_index
        and accepted.get(receipt.event_id) == identity
        for receipt in receipts
    )



def reconcile_rejected_story_event_claims(
    turn: StoryTurn,
    proposed_delta: StateDelta,
    accepted_state: WorldState,
    *,
    eligible_event_ids: frozenset[str],
    proposal_receipts: tuple[ProposalAcceptance, ...] | None = None,
) -> StoryTurn:
    """Qualify verbatim story-event claims without a matching accepted event identity.

    StateDelta.events are proposals. A matching accepted story_event must preserve the
    exact summary, raw location ID, and participant-character set. This intentionally
    handles exact identity matches, not fuzzy paraphrases.
    """
    accepted_story_events = {
        event.id: (
            event.summary.strip()[:500],
            event.location_id,
            frozenset(event.participant_character_ids),
        )
        for event in accepted_state.events
        if event.id in eligible_event_ids
        and event.turn_index == accepted_state.turn_index
        if event.event_type == "story_event" and event.summary and event.summary.strip()
    }
    rejected_summaries = [
        proposal.summary.strip()[:500]
        for proposal_index, proposal in enumerate(proposed_delta.events)
        if proposal.summary.strip()[:500]
        and not _has_matching_receipt(accepted_story_events, (
            proposal.summary.strip()[:500],
            proposal.location_id,
            frozenset(proposal.participant_character_ids),
        ), proposal_index, "story_event", proposal_receipts)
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
    *,
    eligible_event_ids: frozenset[str],
    proposal_receipts: tuple[ProposalAcceptance, ...] | None = None,
) -> StoryTurn:
    """Require matching summary, location and participants for NPC interaction claims."""
    accepted_interactions = {
        event.id: (
            event.summary.strip()[:500],
            _normalized_location_id(event.location_id),
            frozenset(event.participant_character_ids),
        )
        for event in accepted_state.events
        if event.id in eligible_event_ids
        and event.turn_index == accepted_state.turn_index
        if (
            event.event_type == "npc_interaction"
            and event.summary
            and event.summary.strip()
        )
    }
    rejected_summaries = [
        proposal.summary.strip()[:500]
        for proposal_index, proposal in enumerate(proposed_delta.npc_interactions)
        if proposal.summary.strip()[:500]
        and not _has_matching_receipt(accepted_interactions, (
            proposal.summary.strip()[:500],
            _normalized_location_id(proposal.location_id),
            frozenset({
                proposal.actor_character_id.strip(),
                proposal.target_character_id.strip(),
            }),
        ), proposal_index, "npc_interaction", proposal_receipts)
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
    *,
    eligible_event_ids: frozenset[str],
    proposal_receipts: tuple[ProposalAcceptance, ...] | None = None,
) -> StoryTurn:
    """Qualify faction-action claims unless a matching typed event was accepted."""
    accepted_actions = {
        event.id: (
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
        if event.id in eligible_event_ids
        and event.turn_index == accepted_state.turn_index
        if (
            event.event_type == "faction_action"
            and event.summary
            and event.summary.strip()
        )
    }
    rejected_summaries = []
    for proposal_index, proposal in enumerate(proposed_delta.faction_actions):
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
        if not _has_matching_receipt(accepted_actions, identity, proposal_index,
                                     "faction_action", proposal_receipts) and (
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
    eligible_event_ids = newly_accepted_event_ids(
        context.current_state, context.accepted_state,
    )
    if context.accepted_proposal_event_ids is not None:
        eligible_event_ids &= context.accepted_proposal_event_ids
    turn = reconcile_rejected_story_event_claims(
        turn, context.proposed_delta, context.accepted_state,
        eligible_event_ids=eligible_event_ids,
        proposal_receipts=context.proposal_receipts,
    )
    turn = reconcile_rejected_npc_interaction_claims(
        turn, context.proposed_delta, context.accepted_state,
        eligible_event_ids=eligible_event_ids,
        proposal_receipts=context.proposal_receipts,
    )
    turn = reconcile_rejected_faction_action_claims(
        turn, context.proposed_delta, context.accepted_state,
        eligible_event_ids=eligible_event_ids,
        proposal_receipts=context.proposal_receipts,
    )
    return turn
