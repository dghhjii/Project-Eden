"""Post-transition reconciliation of StoryDirector prose against accepted state."""

from dataclasses import dataclass

from app.schemas import Choice, ScenePlan, StateDelta, StoryTurn, WorldDefinition, WorldState
from app.services.inventory_transition import inventory_proposal_json
from app.services.flag_transition import flag_proposal_json
from app.services.state_transition import (
    EventAcceptance, FlagAcceptance, InventoryAcceptance, NPCPlanActionAcceptance, PlayerRelationshipAcceptance, PostEventAcceptance,
    ProposalAcceptance, RuleActionAcceptance,
)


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
            accepted_state.current_location_id == proposed_location_id
            and any(item.id == proposed_location_id for item in world.world_bible.locations)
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
    accepted_state: WorldState, proposal,
) -> bool:
    # Compatibility for isolated legacy guard callers with explicit eligible IDs.
    # Both API paths always provide receipts, including an empty tuple.
    if receipts is None:
        return identity in accepted.values()
    matches = [receipt for receipt in receipts
               if isinstance(receipt, EventAcceptance) and receipt.kind == kind
               and receipt.proposal_index == proposal_index
               and accepted.get(receipt.event_id) == identity
               and receipt.proposal_json == proposal.model_dump_json()
               and receipt.claims_complete]
    if len(matches) != 1:
        return False
    receipt = matches[0]
    def exact_event(event_id, snapshot):
        records = [event for event in accepted_state.events if event.id == event_id]
        return len(records) == 1 and records[0].model_dump_json() == snapshot
    return (exact_event(receipt.event_id, receipt.event_json)
            and all(exact_event(event_id, snapshot)
                    for event_id, snapshot in receipt.source_events))



def _unconfirmed_story_event_summaries(
    proposed_delta: StateDelta, accepted_state: WorldState,
    eligible_event_ids: frozenset[str],
    proposal_receipts: tuple[ProposalAcceptance, ...] | None,
) -> list[str]:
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
    return [
        proposal.summary.strip()[:500]
        for proposal_index, proposal in enumerate(proposed_delta.events)
        if not _has_matching_receipt(accepted_story_events, (
            proposal.summary.strip()[:500],
            proposal.location_id,
            frozenset(proposal.participant_character_ids),
        ), proposal_index, "story_event", proposal_receipts, accepted_state, proposal)
    ]


def reconcile_rejected_story_event_claims(
    turn: StoryTurn,
    proposed_delta: StateDelta,
    accepted_state: WorldState,
    *,
    eligible_event_ids: frozenset[str],
    proposal_receipts: tuple[ProposalAcceptance, ...] | None = None,
) -> StoryTurn:
    """Compatibility exact-claim guard for isolated callers."""
    rejected_summaries = [
        summary for summary in _unconfirmed_story_event_summaries(
            proposed_delta, accepted_state, eligible_event_ids, proposal_receipts,
        )
        if summary and (summary in turn.chapter or summary in turn.narration
                        or summary in turn.dialogue)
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


def _unconfirmed_npc_interaction_summaries(
    proposed_delta: StateDelta, accepted_state: WorldState,
    eligible_event_ids: frozenset[str],
    proposal_receipts: tuple[ProposalAcceptance, ...] | None,
) -> list[str]:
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
    return [
        proposal.summary.strip()[:500]
        for proposal_index, proposal in enumerate(proposed_delta.npc_interactions)
        if not _has_matching_receipt(accepted_interactions, (
            proposal.summary.strip()[:500],
            _normalized_location_id(proposal.location_id),
            frozenset({
                proposal.actor_character_id.strip(),
                proposal.target_character_id.strip(),
            }),
        ), proposal_index, "npc_interaction", proposal_receipts, accepted_state, proposal)
    ]


def reconcile_rejected_npc_interaction_claims(
    turn: StoryTurn,
    proposed_delta: StateDelta,
    accepted_state: WorldState,
    *,
    eligible_event_ids: frozenset[str],
    proposal_receipts: tuple[ProposalAcceptance, ...] | None = None,
) -> StoryTurn:
    """Compatibility exact-claim guard for isolated callers."""
    rejected_summaries = [
        summary for summary in _unconfirmed_npc_interaction_summaries(
            proposed_delta, accepted_state, eligible_event_ids, proposal_receipts,
        )
        if summary and (summary in turn.chapter or summary in turn.narration
                        or summary in turn.dialogue)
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


def _unconfirmed_faction_action_summaries(
    proposed_delta: StateDelta, accepted_state: WorldState,
    eligible_event_ids: frozenset[str],
    proposal_receipts: tuple[ProposalAcceptance, ...] | None,
) -> list[str]:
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
                                     "faction_action", proposal_receipts, accepted_state, proposal):
            rejected_summaries.append(summary)
    return rejected_summaries


def reconcile_rejected_faction_action_claims(
    turn: StoryTurn,
    proposed_delta: StateDelta,
    accepted_state: WorldState,
    *,
    eligible_event_ids: frozenset[str],
    proposal_receipts: tuple[ProposalAcceptance, ...] | None = None,
) -> StoryTurn:
    """Compatibility exact-claim guard for isolated callers."""
    rejected_summaries = [
        summary for summary in _unconfirmed_faction_action_summaries(
            proposed_delta, accepted_state, eligible_event_ids, proposal_receipts,
        )
        if summary and (summary in turn.chapter or summary in turn.narration
                        or summary in turn.dialogue)
    ]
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

def safe_outcome_turn(
    state: WorldState, *, chapter: str, narration: str, dialogue: str,
) -> StoryTurn:
    """Shared deterministic fallback; no unconfirmed draft fields survive."""
    return StoryTurn(
        chapter=chapter, narration=narration,
        speaker_name="旁白", speaker_role="状态结算", dialogue=dialogue,
        choices=[Choice(id="observe-after-unconfirmed", label="观察当前情况", intent="observe")],
        scene=ScenePlan(background_location_id=state.current_location_id),
    )


def confirmed_rule_receipt(
    context: AcceptedNarrativeContext, proposal_index: int,
) -> RuleActionAcceptance | None:
    """The same receipt validation serves local and model-authored rule proposals."""
    state = context.accepted_state
    eligible = newly_accepted_event_ids(context.current_state, state)
    if context.accepted_proposal_event_ids is not None:
        eligible &= context.accepted_proposal_event_ids
    proposals = context.proposed_delta.rule_actions
    if not 0 <= proposal_index < len(proposals):
        return None
    proposal = proposals[proposal_index]
    receipt = None
    matches = [
        item for item in (context.proposal_receipts or ())
        if isinstance(item, RuleActionAcceptance)
        and item.kind == "rule_action"
        and item.proposal_index == proposal_index
        and item.rule_id == proposal.action_id
        and item.proposal_json == proposal.model_dump_json()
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
                and event.model_dump_json() == candidate.event_json
            ):
                receipt = candidate
    return receipt


def safe_rule_outcome_turn(
    state: WorldState, receipt: RuleActionAcceptance | None,
) -> StoryTurn:
    if receipt is not None and receipt.outcome == "failure":
        return safe_outcome_turn(
            state, chapter="行动未达成预期",
            narration="行动已经结算，但未达成预期。已接受的世界变化仍然保留。",
            dialogue="请根据实际结算结果决定下一步。",
        )
    return safe_outcome_turn(
        state, chapter="规则行动待确认",
        narration="本次行动没有得到有效的接受证据，不能确认执行成功。请检查当前状态。",
        dialogue="我需要先确认限制条件，再决定是否重新尝试。",
    )


def reconcile_rule_action_outcome(
    turn: StoryTurn, context: AcceptedNarrativeContext,
) -> StoryTurn:
    """Discard untrusted prose on rejected, failed or no-longer-evidenced rules."""
    for index, _proposal in enumerate(context.proposed_delta.rule_actions):
        receipt = confirmed_rule_receipt(context, index)
        if receipt is None or receipt.outcome != "success":
            return safe_rule_outcome_turn(context.accepted_state, receipt)
    return turn


def _unconfirmed_player_relationships(
    proposed_delta: StateDelta, accepted_state: WorldState,
    eligible_event_ids: frozenset[str],
    proposal_receipts: tuple[ProposalAcceptance, ...] | None,
) -> list[int]:
    """Require the exact accepted effect and retained source in the final snapshot."""
    receipts = [
        receipt for receipt in (proposal_receipts or ())
        if isinstance(receipt, PlayerRelationshipAcceptance)
    ]
    last_by_character: dict[str, PlayerRelationshipAcceptance] = {}
    for receipt in receipts:
        # Receipts are emitted in actual settlement order. Mixed source
        # actions settle before independent post-event relationship effects.
        last_by_character[receipt.character_id] = receipt
    rejected: list[int] = []
    for index, proposal in enumerate(proposed_delta.relationship_changes):
        matches = [
            receipt for receipt in receipts
            if receipt.proposal_index == index
            and receipt.character_id == proposal.character_id.strip()
            and receipt.proposal_json == proposal.model_dump_json()
            and receipt.event_id in eligible_event_ids
        ]
        if len(matches) == 1:
            receipt = matches[0]
            events = [event for event in accepted_state.events if event.id == receipt.event_id]
            records = [
                record for record in accepted_state.relationships
                if record.character_id == receipt.character_id
            ]
            latest = last_by_character[receipt.character_id]
            if (
                len(events) == 1 and events[0].model_dump_json() == receipt.source_event_json
                and len(records) == 1
                and receipt.event_id in records[0].evidence_event_ids
                and records[0].last_updated_turn == accepted_state.turn_index
                and (records[0].score, records[0].label, records[0].note)
                    == (latest.score_after, latest.label_after, latest.note_after)
            ):
                continue
        rejected.append(index)
    return rejected


def _unconfirmed_inventory_effects(
    proposed_delta: StateDelta, accepted_state: WorldState,
    eligible_event_ids: frozenset[str],
    proposal_receipts: tuple[ProposalAcceptance, ...] | None,
) -> list[int]:
    receipts = [r for r in (proposal_receipts or ()) if isinstance(r, InventoryAcceptance)]
    last_by_item: dict[str, InventoryAcceptance] = {}
    for receipt in receipts:
        prior = last_by_item.get(receipt.item_id)
        if prior is None or receipt.source_proposal_index > prior.source_proposal_index:
            last_by_item[receipt.item_id] = receipt
    rejected: list[int] = []
    for kind, proposals in (
        ("inventory_addition", proposed_delta.inventory_additions),
        ("inventory_removal", proposed_delta.inventory_removals),
    ):
        for index, proposal in enumerate(proposals):
            matches = [
                r for r in receipts if r.kind == kind and r.proposal_index == index
                and r.proposal_json == inventory_proposal_json(proposal)
                and r.event_id in eligible_event_ids
            ]
            if len(matches) == 1:
                receipt = matches[0]
                events = [event for event in accepted_state.events if event.id == receipt.event_id]
                items = [item for item in accepted_state.inventory if item.item_id == receipt.item_id]
                latest = last_by_item[receipt.item_id]
                final_matches = (
                    not items if latest.after_item_json is None else
                    len(items) == 1 and items[0].model_dump_json() == latest.after_item_json
                )
                if (
                    len(events) == 1 and events[0].model_dump_json() == receipt.source_event_json
                    and final_matches
                ):
                    continue
            rejected.append(index)
    return rejected


def _unconfirmed_flag_effects(
    proposed_delta: StateDelta, accepted_state: WorldState,
    eligible_event_ids: frozenset[str],
    proposal_receipts: tuple[ProposalAcceptance, ...] | None,
) -> list[int]:
    receipts = [r for r in (proposal_receipts or ()) if isinstance(r, FlagAcceptance)]
    last_by_key: dict[str, FlagAcceptance] = {}
    for receipt in receipts:
        prior = last_by_key.get(receipt.key)
        if prior is None or receipt.source_proposal_index > prior.source_proposal_index:
            last_by_key[receipt.key] = receipt
    rejected: list[int] = []
    for kind, proposals in (("flag_set", proposed_delta.flags_set), ("flag_remove", proposed_delta.flags_remove)):
        for index, proposal in enumerate(proposals):
            matches = [
                r for r in receipts if r.kind == kind and r.proposal_index == index
                and r.proposal_json == flag_proposal_json(proposal) and r.event_id in eligible_event_ids
            ]
            if len(matches) == 1:
                receipt = matches[0]
                events = [event for event in accepted_state.events if event.id == receipt.event_id]
                latest = last_by_key[receipt.key]
                final_matches = (
                    receipt.key not in accepted_state.flags if latest.after_value is None else
                    accepted_state.flags.get(receipt.key) == latest.after_value
                )
                if len(events) == 1 and events[0].model_dump_json() == receipt.source_event_json and final_matches:
                    continue
            rejected.append(index)
    return rejected


def _unconfirmed_post_event_effects(
    context: AcceptedNarrativeContext, eligible_event_ids: frozenset[str],
    kind: str, proposals: list,
) -> list[int]:
    """An old source is valid evidence, not proof that a new effect happened.

    Require a receipt for the exact occurrence plus the retained source and
    the final record. Later accepted updates may supersede the same record.
    """
    receipts = [r for r in (context.proposal_receipts or ())
                if isinstance(r, PostEventAcceptance) and r.kind == kind]
    plan_kinds = {"npc_plan_creation", "npc_plan_status", "npc_plan_action"}
    related_receipts = (
        [r for r in (context.proposal_receipts or ())
         if isinstance(r, PostEventAcceptance) and r.kind in plan_kinds]
        if kind in plan_kinds else receipts
    )
    last_by_key = {r.record_key: r for r in related_receipts}
    accepted = context.accepted_state
    historical = {event.id for event in context.current_state.events
                  if event.turn_index <= context.current_state.turn_index}
    rejected = []
    for index, proposal in enumerate(proposals):
        matches = [r for r in receipts if r.proposal_index == index
                   and r.proposal_json == proposal.model_dump_json()]
        if len(matches) == 1:
            receipt = matches[0]
            latest = last_by_key[receipt.record_key]
            events = [event for event in accepted.events if event.id == receipt.event_id]
            if kind == "npc_memory":
                records = [item for item in accepted.npc_memories
                           if (item.character_id, item.source_event_id, item.content) == receipt.record_key]
            elif kind == "npc_goal_update":
                records = [item for item in accepted.npc_goals
                           if (item.character_id, item.goal_id) == receipt.record_key]
            elif kind == "task_update":
                records = [item for item in accepted.tasks if (item.id,) == receipt.record_key]
            else:
                records = [item for item in accepted.npc_plans if (item.id,) == receipt.record_key]
            source_ok = receipt.event_id in historical or receipt.event_id in eligible_event_ids
            if isinstance(receipt, NPCPlanActionAcceptance):
                evidence = [e for e in accepted.events if e.id == receipt.evidence_event_id]
                source_ok = (
                    receipt.event_id in eligible_event_ids
                    and (receipt.evidence_event_id in historical
                         or receipt.evidence_event_id in eligible_event_ids)
                    and len(evidence) == 1
                    and evidence[0].model_dump_json() == receipt.evidence_event_json
                )
                if receipt.travel_json is not None:
                    journeys = [item for item in accepted.npc_travel
                                if item.departure_event_id == receipt.event_id]
                    source_ok = source_ok and len(journeys) == 1 and (
                        journeys[0].model_dump_json() == receipt.travel_json
                    )
            if (
                source_ok
                and len(events) == 1 and events[0].model_dump_json() == receipt.source_event_json
                and len(records) == 1 and records[0].model_dump_json() == latest.record_json
            ):
                continue
        rejected.append(index)
    return rejected


def _safe_rejected_outcome_turn(
    context: AcceptedNarrativeContext, eligible_event_ids: frozenset[str],
    location_result: StoryTurn, location_rejected: bool,
) -> StoryTurn | None:
    """A failed or altered proposal cannot be made safe by substring substitution.

    Do not carry over any model-authored draft fields (including choices/stage).
    The only prose retained on a rejected move is the existing deterministic
    location reconciliation, not the original draft.
    """
    receipts = context.proposal_receipts
    if receipts is None:
        return None  # compatibility for old isolated guard callers
    args = (context.proposed_delta, context.accepted_state, eligible_event_ids, receipts)
    rejected = [
        (label, len(unconfirmed))
        for label, unconfirmed in (
            ("事件", _unconfirmed_story_event_summaries(*args)),
            ("互动", _unconfirmed_npc_interaction_summaries(*args)),
            ("势力行动", _unconfirmed_faction_action_summaries(*args)),
            ("关系变化", _unconfirmed_player_relationships(*args)),
            ("物品变化", _unconfirmed_inventory_effects(*args)),
            ("世界标记", _unconfirmed_flag_effects(*args)),
            ("NPC 记忆", _unconfirmed_post_event_effects(
                context, eligible_event_ids, "npc_memory", context.proposed_delta.npc_memories)),
            ("NPC 目标", _unconfirmed_post_event_effects(
                context, eligible_event_ids, "npc_goal_update", context.proposed_delta.npc_goal_updates)),
            ("任务", _unconfirmed_post_event_effects(
                context, eligible_event_ids, "task_update", context.proposed_delta.task_updates)),
            ("NPC 计划创建", _unconfirmed_post_event_effects(
                context, eligible_event_ids, "npc_plan_creation", context.proposed_delta.npc_plan_creations)),
            ("NPC 计划状态", _unconfirmed_post_event_effects(
                context, eligible_event_ids, "npc_plan_status", context.proposed_delta.npc_plan_status_updates)),
            ("NPC 行动", _unconfirmed_post_event_effects(
                context, eligible_event_ids, "npc_plan_action", context.proposed_delta.npc_actions)),
            # StoryDirector has no authority to write NPC-NPC relationships;
            # background JEV acceptance cannot retroactively authorize its draft.
            ("NPC 关系", context.proposed_delta.npc_relationship_changes),
            ("探索地点", [location_id for location_id in context.proposed_delta.explored_location_ids
                           if location_id.strip() not in context.accepted_state.explored_location_ids
                           or not any(item.id == location_id.strip()
                                      for item in context.world.world_bible.locations)]),
        )
        if unconfirmed
    ]
    if not rejected and not location_rejected:
        if any(item.status == "blocked" for item in context.proposed_delta.npc_actions):
            # A confirmed blocked step is a settled attempt, not success.
            return safe_outcome_turn(
                context.accepted_state, chapter="NPC 行动受阻",
                narration="NPC 行动已结算，但未达成预期。已接受的事件与状态仍然保留。",
                dialogue="请根据实际结算结果决定下一步。",
            )
        return None
    if location_rejected:
        chapter = location_result.chapter
        narration = location_result.narration
        dialogue = location_result.dialogue
    else:
        chapter = rejected[0][0] + "待确认" if len(rejected) == 1 else "行动结果待确认"
        narration = ""
        dialogue = "请根据已经确认的状态决定下一步。"
    if rejected:
        parts = "、".join(f"{count} 项{label}" for label, count in rejected)
        narration += f"本回合有{parts}尚未得到确认。已接受的世界变化仍然保留。"
    return safe_outcome_turn(
        context.accepted_state, chapter=chapter, narration=narration, dialogue=dialogue,
    )



def reconcile_story_turn(
    turn: StoryTurn,
    context: AcceptedNarrativeContext,
) -> StoryTurn:
    """Apply all deterministic post-transition narrative consistency guards."""
    original_turn = turn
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
    safe = _safe_rejected_outcome_turn(context, eligible_event_ids, turn, turn is not original_turn)
    if safe is not None:
        return safe
    turn = reconcile_rule_action_outcome(turn, context)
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
