"""Post-transition reconciliation of StoryDirector prose against accepted state."""

from dataclasses import dataclass

from app.schemas import Choice, ScenePlan, StateDelta, StoryTurn, WorldDefinition, WorldState
from app.domain.entities import EntityRef
from app.services.accepted_effects import accepted_effect_links
from app.services.inventory_transition import inventory_proposal_json
from app.services.flag_transition import flag_proposal_json
from app.services.state_transition import (
    EventAcceptance, FlagAcceptance, InventoryAcceptance, PlayerRelationshipAcceptance,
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
    if receipt is not None and "【URE Contest-v2；" in receipt.event_summary:
        return safe_outcome_turn(state, chapter="竞赛阶段结算", narration=receipt.event_summary,
                                 dialogue="本次只确认已经结算的对抗阶段。")
    if receipt is not None and receipt.outcome == "partial":
        return safe_outcome_turn(state, chapter="行动部分达成",
                                 narration=receipt.event_summary,
                                 dialogue="本次只确认已结算的部分成果。")
    if (receipt is not None and receipt.outcome == "failure"
            and "【URE Check-graded-v1；" in receipt.event_summary):
        return safe_outcome_turn(state, chapter="行动未达成预期",
                                 narration=receipt.event_summary,
                                 dialogue="本次尝试已结算失败成本与耗时。")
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
    for index, proposal in enumerate(context.proposed_delta.rule_actions):
        receipt = confirmed_rule_receipt(context, index)
        if receipt is None or receipt.outcome != "success":
            return safe_rule_outcome_turn(context.accepted_state, receipt)
        from app.services.world_profile import resolve_world_profile
        package = resolve_world_profile(context.world.world_bible).rule_package
        rule = package.actions.get(proposal.action_id) if package is not None else None
        from app.services.rule_engine import GradedActionRule
        if isinstance(rule, GradedActionRule):
            return safe_outcome_turn(context.accepted_state, chapter="多等级检定结算",
                                     narration=receipt.event_summary,
                                     dialogue="请根据实际结算结果决定下一步。")
        if rule is not None and rule.objective_work is not None:
            return safe_outcome_turn(context.accepted_state, chapter="客观工作结算",
                                     narration=receipt.event_summary,
                                     dialogue="本次只完成已结算的工作量；请根据实际状态决定下一步。")
        if rule is not None and rule.objective_contest is not None:
            return safe_outcome_turn(context.accepted_state, chapter="客观竞赛结算",
                                     narration=receipt.event_summary,
                                     dialogue="本次只确认已结算的竞赛区间；请根据实际结果决定下一步。")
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


def _accepted_visible_record_summaries(context, eligible_event_ids):
    """Render only exact current player-visible receipts, never rejected draft prose."""
    from app.services.opportunity_rules import protagonist
    from app.services.director_system_context import unsettled_completed_finance
    player=protagonist(context.world)
    if player is None:
        return []
    events={e.id:e for e in context.accepted_state.events}
    rows=[]
    for receipt in context.proposal_receipts or ():
        if not isinstance(receipt,EventAcceptance) or not receipt.claims_complete:
            continue
        event=events.get(receipt.event_id)
        if (event is None or event.id not in eligible_event_ids
                or player.id not in event.known_by_character_ids
                or event.model_dump_json()!=receipt.event_json
                or any(key not in events or events[key].model_dump_json()!=source
                       for key,source in receipt.source_events)
                or unsettled_completed_finance(context.world,event.summary)):
            continue
        summary=event.summary.strip()
        if summary and summary not in rows:
            rows.append(summary[:180])
        if len(rows)==3:
            break
    return rows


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
    # One typed read-side projection for all accepted post-event effects;
    # existing F3 guard is its first actual consumer.
    links = accepted_effect_links(context.current_state, context.accepted_state,
                                  context.proposed_delta, receipts, eligible_event_ids)
    confirmed = {(link.kind, link.proposal_index) for link in links}

    def unconfirmed(kind, proposals):
        return [index for index in range(len(proposals)) if (kind, index) not in confirmed]

    rejected = [
        (label, len(unconfirmed))
        for label, unconfirmed in (
            ("事件", _unconfirmed_story_event_summaries(*args)),
            ("互动", _unconfirmed_npc_interaction_summaries(*args)),
            ("势力行动", _unconfirmed_faction_action_summaries(*args)),
            ("关系变化", _unconfirmed_player_relationships(*args)),
            ("物品变化", _unconfirmed_inventory_effects(*args)),
            ("世界标记", _unconfirmed_flag_effects(*args)),
            ("NPC 记忆", unconfirmed("npc_memory", context.proposed_delta.npc_memories)),
            ("NPC 目标", unconfirmed("npc_goal_update", context.proposed_delta.npc_goal_updates)),
            ("任务", unconfirmed("task_update", context.proposed_delta.task_updates)),
            ("NPC 计划创建", unconfirmed("npc_plan_creation", context.proposed_delta.npc_plan_creations)),
            ("NPC 计划状态", unconfirmed("npc_plan_status", context.proposed_delta.npc_plan_status_updates)),
            ("NPC 行动", unconfirmed("npc_plan_action", context.proposed_delta.npc_actions)),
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
    summaries=_accepted_visible_record_summaries(context,eligible_event_ids)
    if summaries:
        narration+="\n\n已记录且玩家知情的本轮事件（不代替其他结算回执）：\n"+"\n".join(summaries)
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


def reconcile_market_readback(turn, context, player_action, *, speaker_may_report=False):
    """Replace only scoped market-receipt assertions with authoritative facts.

    Do not infer that the most recent sale is the one the prose describes.
    This is presentation-only and cannot authorize or disclose a settlement.
    """
    import re
    from app.services.ame_market import KIND, known_market_trades

    world,state=context.world,context.current_state
    actor=next((c for c in world.world_bible.characters if c.name==world.protagonist_name),None)
    if actor is None:
        return turn
    market=r"市场|买入|购入|卖出|售出|成交|这笔货|货款"
    ledger=r"账|回执|结算|复核|实际|货款|入账|到账|进项|净额|利润|收款|现金"
    if not any(re.search(market,t) for t in (player_action,turn.narration,turn.dialogue)):
        return turn

    hypothetical=r"如果|假如|设想|报价|拟议|打算|希望|申请|预计|将来"
    older=r"昨天|前天|上周|上月|去年|上一笔|前一笔|另一笔|更早|挑出旧账"
    recent=r"最近|刚才|刚结算|刚成交|经手那笔|本笔|这笔|最新|现在"
    amount=r"[+-]?(?:[0-9]+|[零〇一二两三四五六七八九十百千万]+)"
    monetary=r"买入|购入|卖出|售出|成交量|单价|货款|到账|入账|回款|实收|实付|净额|净收益|盈利|利润|进账|进项|收款"
    no_cash=r"(?:没有|没见|未见|并无|尚无|没|未)[^，。；！？]{0,14}(?:入账|到账|进账|进项|收款|回款|盈利)"
    measured=(r"(?:"+monetary+r")[^，。；！？\d]{0,7}?"+amount+
              r"(?=\s*(?:[，。；！？]|$|[件箱袋斤斗升元钱两文份单位个块银枚条]|[A-Za-z]))")
    # An accepted report must explain a quantity of 1–100; never interpret
    # an arbitrary narrative number or an unrelated price as a binding.
    filled=re.compile(r"(卖出|售出|买入|购入)\s*([0-9]{1,3}|[一二两三四五六七八九十百]{1,4})"
                      r"(?=\s*(?:[件箱袋斤斗升份个文枚]|[，、。；！？]|$))")

    def claims(text):
        return not re.search(hypothetical,text) and bool(re.search(no_cash,text) or re.search(measured,text)
            or (re.search(monetary,text) and re.search(r"已经结算|已到账|已入账|为零|两清",text)))

    speaker=actor if turn.speaker_name==actor.name else None
    if speaker_may_report and speaker is None:
        people=[c for c in world.world_bible.characters if c.name==turn.speaker_name]
        if (len(people)==1 and people[0].name in player_action and
                any(p.character_id==people[0].id and p.location_id==state.current_location_id
                    for p in state.npc_presence)):
            speaker=people[0]

    reports=known_market_trades(world,state)
    market_names={e.name for e in world.world_bible.entities if e.ref.kind==KIND and e.name}
    factions={f.id:f.name for f in world.world_bible.factions if f.name}
    latest_claims=[]

    def quantity_words(n):
        if not 1<=n<=100:
            return {str(n)} if 1<=n<=999 else set()
        digits="零一二三四五六七八九"
        if n<10:
            return {str(n),digits[n],*({"两"} if n==2 else set())}
        if n==100:
            return {"100","一百"}
        tens,ones=divmod(n,10)
        return {str(n),("" if tens==1 else digits[tens])+"十"+(digits[ones] if ones else "")}

    def facts_for(viewer,text):
        if viewer is None:
            return None
        subject=player_action+" "+text
        visible=[r for r in reports if viewer.id in r.known_by_character_ids]
        explicit=[r for r in visible if r.event_id in subject]
        if len(explicit)==1:
            return explicit[0]
        if not re.search(recent,subject) or re.search(older,subject):
            return None
        named_markets={name for name in market_names if name in subject}
        named_factions={key for key,name in factions.items() if name in subject}
        fills=set(filled.findall(text))
        if len(fills)!=1:
            return None
        confirmed=[r for r in visible if 0<=state.turn_index-r.turn<=2
            and (not named_markets or r.market_name in named_markets)
            and (not named_factions or r.faction_id in named_factions)
            and any((verb in {"卖出","售出"})==(r.side=="sell") and value in quantity_words(r.quantity)
                    for verb,value in fills)
            and (named_markets or named_factions or "回执" in subject or "经手" in text)]
        return confirmed[0] if len(confirmed)==1 else None

    def line(row):
        if row is None:
            return "这笔交易的实际货款和经营评价，须核对可查的结算回执"
        operation="卖出" if row.side=="sell" else "买入"
        balance="收入" if row.side=="sell" else "付出"
        unit=(" "+row.cash_unit) if row.cash_unit else "（账户计量单位）"
        evaluation=(f"按审核价值计算的经营净额为 {row.net_evaluation}，并非会计利润"
                    if row.net_evaluation is not None else "未提供审核价值依据，不能据此判断利润")
        return (f"回执确认已{operation} {row.quantity}，成交单价 {row.unit_price}，"
                f"本笔交易{balance} {row.settled_gross_cash}{unit}；{evaluation}")

    def checked(text,viewer):
        sentences=re.split(r"([。！？；;\n])",text)
        for pos in range(0,len(sentences),2):
            sentence=sentences[pos]
            if not (re.search(market,sentence) or re.search(r"净额|进项|进账|货款",sentence)
                    and re.search(market,player_action)):
                continue
            subject=player_action+" "+sentence
            if not re.search(ledger,subject) or re.search(older,subject):
                continue
            if not re.search(recent,subject) and "回执" not in subject and "经手" not in sentence:
                continue
            pieces=re.split(r"([，,])",sentence)
            matched=[i for i in range(0,len(pieces),2) if claims(pieces[i])]
            if not matched:
                continue
            row=facts_for(viewer,sentence)
            latest_claims.append(row is not None)
            pieces[matched[0]]=line(row)
            for i in matched[1:]:
                pieces[i]=""
                if i: pieces[i-1]=""
            sentences[pos]="".join(pieces).strip("，, ")
        return "".join(sentences)

    narration=checked(turn.narration,actor)
    dialogue=checked(turn.dialogue,speaker)
    # Only suppress freshly generated choices that assert this same fill's
    # numbers. Other historical, hypothetical or ordinary choices are intact.
    choices=[c for c in turn.choices if not (any(latest_claims) and re.search(r"这笔|刚才|本笔",c.label)
                                            and not re.search(older,c.label) and claims(c.label))]
    if narration==turn.narration and dialogue==turn.dialogue and choices==turn.choices:
        return turn
    return turn.model_copy(update={"narration":narration,"dialogue":dialogue,"choices":choices})


def reconcile_shared_opportunity_result(
    turn: StoryTurn, context: AcceptedNarrativeContext, post_primary: WorldState,
    accepted_npc_claim_events: tuple[str, ...],
) -> StoryTurn:
    """Present only a newly settled shared allocation; no rivalry is inferred.

    Primary player claim is already presented by the existing local rule
    receipt consumer. NPC allocation is sourced from the trusted post-social
    state and the exact actual F3 return occurrence captured in this invocation:
    require the prior open record, exact post-primary local candidate,
    newly retained terminal occurrence and settled actor reward.
    """
    from app.services.shared_opportunity_evidence import shared_claim_evidence
    from app.services.opportunity_rules import (
        config_for, read_record, is_active, npc_claimed_turn,
    )
    from app.services.local_opportunity_behavior import select_local_opportunity_claims
    from app.services.world_profile import resolve_world_profile

    world, previous, final = context.world, context.current_state, context.accepted_state
    if final.turn_index != previous.turn_index + 1 or post_primary.turn_index != final.turn_index:
        return turn
    _, claims = shared_claim_evidence(world, final)
    fresh_ids = newly_accepted_event_ids(previous, final)
    fresh = [claim for claim in claims if claim.event.id in fresh_ids and claim.claimant == "npc"]
    if not fresh and not accepted_npc_claim_events:
        return turn

    def unconfirmed():
        return safe_outcome_turn(final, chapter="机会结果待确认",
                                 narration="本回合无法核验名额领取结果。已接受的世界变化仍然保留。",
                                 dialogue="请根据当前情况决定下一步。")

    if (len(fresh) != 1 or accepted_npc_claim_events != (fresh[0].event.model_dump_json(),)):
        return unconfirmed()
    claim = fresh[0]
    try:
        entity, spec, rule = config_for(world, claim.opportunity_id)
        before = read_record(world, previous, claim.opportunity_id, spec)
        after = read_record(world, final, claim.opportunity_id, spec)
        if (before is None or not is_active(before, previous) or after is None
                or (before.opened_turn, before.opened_minute, before.deadline_minute)
                != (after.opened_turn, after.opened_minute, after.deadline_minute)):
            return unconfirmed()
        if (claim.event.id in {e.id for e in post_primary.events}
                or previous.day_index >= post_primary.day_index
                or final.current_location_id != spec.location_id
                or final.day_index != post_primary.day_index
                or final.minute_of_day != post_primary.minute_of_day
                or npc_claimed_turn(after) != final.turn_index):
            return unconfirmed()
        original = select_local_opportunity_claims(world, post_primary)
        if len(original) != 1 or original[0].action_id != claim.event.id:
            return unconfirmed()
        package = resolve_world_profile(world.world_bible).rule_package
        attribute = package.attributes[spec.npc_reward_attribute]
        actor_key = f"character:{claim.actor_id}"
        old = post_primary.entity_attributes.get(actor_key, {}).get(spec.npc_reward_attribute, attribute.default)
        new = final.entity_attributes.get(actor_key, {}).get(spec.npc_reward_attribute, attribute.default)
        if new != old + spec.npc_reward_amount:
            return unconfirmed()
    except (ValueError, TypeError, KeyError, AttributeError):
        return unconfirmed()
    # No second model call. Replace speculative pre-social prose/stage/choices
    # with a bounded neutral notice; the coordinator adds legal opportunities.
    # Never trust a model-authored speaker role as proof of safe narration.
    notice = claim.event.summary + "该名额已不可领取。已接受的其他世界变化仍然保留。"
    return safe_outcome_turn(final, chapter="机会结算", narration=notice,
                             dialogue="请根据当前情况决定下一步。")


def reconcile_shared_opportunity_expiry(turn, context, post_primary, accepted_expiry_events):
    """Present this invocation's accepted expiry, without closing any story."""
    from app.services.opportunity_expiry import confirmed_expiry
    from app.services.opportunity_rules import CONFIG, STATE, definitions, expiry_event_id
    final = context.accepted_state
    shared = [item for item in definitions(context.world) if item.components[CONFIG].schema_version in {3, 4}]
    fresh = any(event.id == expiry_event_id(item.ref.id, final.turn_index)
                and event.turn_index == final.turn_index
                for item in shared for event in final.events)
    # A contradictory current terminal marker only warrants an unconfirmed
    # notice; it cannot establish an expiry without the actual accepted event.
    terminal = any(stored.ref == item.ref and STATE in stored.components
                   and stored.components[STATE].schema_version == 5
                   and stored.components[STATE].data.get("expired_turn") == final.turn_index
                   for item in shared for stored in final.entity_states)
    if not fresh and not terminal and not accepted_expiry_events:
        return turn
    event = confirmed_expiry(context.world, context.current_state, post_primary, final, accepted_expiry_events)
    if event is None:
        return safe_outcome_turn(final, chapter="机会结果待确认",
                                 narration="本回合无法核验名额到期事件。已接受的世界变化仍然保留。",
                                 dialogue="请根据当前情况决定下一步。")
    return safe_outcome_turn(final, chapter="机会到期", narration=event.summary,
                             dialogue="请根据当前情况决定下一步。")



def reconcile_director_opening(
    turn: StoryTurn, context: AcceptedNarrativeContext,
    before_opening: WorldState | None, opening_key: str | None,
    accepted_opening: str | None,
) -> tuple[StoryTurn, frozenset[str]]:
    """Append only this invocation's exact F3 opening, preserving prior prose.

    The second result contains newly opened keys whose presentation cannot
    be verified; the actual choice consumer must not expose them this turn.
    An unconfirmed notice does not roll back or grant any world fact.
    """
    from app.services.opportunity_rules import (
        STATE, MAX_DEFINITIONS, definitions, event_id, open_candidate,
        canonical_opening_event, claim_available,
    )
    from app.services.state_transition import (
        CURRENT_WORLD_STATE_SCHEMA_VERSION as OPPORTUNITY_SCHEMA_CEILING,
        STORY_THREAD_SCHEMA_VERSION as OPPORTUNITY_SCHEMA_FLOOR,
    )

    world, previous, final = context.world, context.current_state, context.accepted_state
    from app.services.external_resource_grant import paired_keys
    entities = tuple(e for e in definitions(world) if e.ref.id not in paired_keys(world))
    if not entities:
        return turn, frozenset()
    prior_refs = {stored.ref.storage_key for stored in previous.entity_states}
    new_ids = newly_accepted_event_ids(previous, final)
    fresh = frozenset(
        entity.ref.id for entity in entities
        if event_id(entity.ref.id, final.turn_index) in new_ids
        or any(stored.ref == entity.ref and STATE in stored.components
               and (stored.ref.storage_key not in prior_refs
                    or stored.components[STATE].data.get("opened_turn") == final.turn_index)
               for stored in final.entity_states)
    )
    if not fresh and accepted_opening is None:
        # Ordinary no-selection or a genuine rejected F3 proposal is silent.
        return turn, frozenset()

    notice = None
    if (before_opening is not None and opening_key is not None
            and accepted_opening is not None and fresh == {opening_key}
            and 1 <= len(entities) <= MAX_DEFINITIONS
            and previous.schema_version == before_opening.schema_version == final.schema_version
            and OPPORTUNITY_SCHEMA_FLOOR <= final.schema_version <= OPPORTUNITY_SCHEMA_CEILING
            and final.turn_index == before_opening.turn_index == previous.turn_index + 1):
        try:
            # Re-derive the exact detached F2 candidate, not a second action.
            # The canonical event and complete candidate must match the actual
            # F3 returned occurrence and final state, including the absence of
            # unrelated writes, reward, clock advance or disclosure.
            expected = open_candidate(world, before_opening, opening_key)
            event = canonical_opening_event(world, before_opening, opening_key)
            expected.events.append(event)
            # N12's F3 opening receipt also starts the director's game-time
            # cooldown. Rebuild that same accepted policy state here so the
            # reconciliation candidate matches F3 exactly; natural events do
            # not pass through this director-only receipt path.
            from app.services.director_policy import record_director_intervention
            record_director_intervention(expected)
            if (event.id in new_ids and event.id not in {e.id for e in before_opening.events}
                    and accepted_opening == event.model_dump_json()
                    and expected == final and claim_available(world, final, opening_key)):
                notice = event.summary
        except (ValueError, TypeError, KeyError, AttributeError):
            pass
    denied = frozenset() if notice is not None else fresh
    if notice is None:
        notice = "本回合无法核验新机会的开立结果。"
    # Preserve the already reconciled player result, chapter, dialogue, scene
    # and ordinary choices. The final legal-choice consumer runs next.
    narration = turn.narration + "\n\n" + notice if turn.narration else notice
    return turn.model_copy(update={"narration": narration}), denied


def reconcile_director_grant(turn, context, before, key, accepted_event):
    """Only exact accepted same-invocation grant can announce or add its choice."""
    from app.services.external_resource_grant import (
        STATE, definitions, event_id, grant_candidate, canonical_event, config_for, ResourceDebitConfig,
    )
    world, previous, final = context.world, context.current_state, context.accepted_state
    from app.services.external_resource_grant import pair_only
    entries = tuple(e for e in definitions(world) if not pair_only(world, e.ref.id))
    if not entries:
        return turn
    # The ordinary consumer is not reserved. Only the backend-owned generated
    # choice ID is reserved, so the model cannot impersonate this presentation.
    choices = [c for c in turn.choices if not c.id.startswith("director-resource-grant-")]
    prior_refs = {e.ref.storage_key for e in previous.entity_states}
    ids = newly_accepted_event_ids(previous, final)
    fresh = {e.ref.id for e in entries if event_id(e.ref.id, final.turn_index) in ids
             or any(stored.ref == e.ref and STATE in stored.components
                    and (stored.ref.storage_key not in prior_refs
                         or stored.components[STATE].data.get("applied_turn") == final.turn_index)
                    for stored in final.entity_states)}
    if not fresh and accepted_event is None:
        return turn.model_copy(update={"choices": choices}) if choices != turn.choices else turn
    notice = None
    if (before is not None and key is not None and accepted_event is not None
            and fresh == {key} and final.turn_index == before.turn_index == previous.turn_index + 1):
        try:
            expected = grant_candidate(world, before, key)
            event = canonical_event(world, before, key)
            expected.events.append(event)
            # F3 stamps the accepted Director intervention after the resource
            # write. Mirror that exact policy-owned cooldown before comparing
            # the complete snapshot; otherwise valid grant/debit receipts fail.
            from app.services.director_policy import record_director_intervention
            record_director_intervention(expected)
            if (expected == final and event.id in ids
                    and not any(e.id == event.id for e in before.events)
                    and event.model_dump_json() == accepted_event):
                _, spec, _, _, _, rule, _ = config_for(world, key)
                notice = event.summary
                if isinstance(spec, ResourceDebitConfig):
                    # Loss removes the now-ineligible ordinary action from the
                    # current choices, but cannot force another player action.
                    choices = [c for c in choices if c.label != rule.label]
                elif not any(c.label == rule.label for c in choices):
                    choices.append(Choice(id="director-resource-grant-" + key, label=rule.label, intent="opportunity"))
        except (ValueError, TypeError, KeyError, AttributeError):
            pass
    if notice is None:
        notice = ("本回合无法核验外部损耗的结算结果。" if any(e.components["eden_external_resource_grant"].schema_version == 4 for e in entries)
                  else "本回合无法核验外部补给的结算结果。")
    narration = turn.narration + "\n\n" + notice if turn.narration else notice
    return turn.model_copy(update={"narration": narration, "choices": choices})


def reconcile_director_pair(turn, context, before, proposal, accepted_events):
    """Both actual occurrence receipts and the complete final snapshot or no notice."""
    from app.services import external_resource_grant as grant, opportunity_rules as op
    from app.services.external_pair import settled_candidate
    world, previous, final = context.world, context.current_state, context.accepted_state
    entries = tuple(e for e in grant.definitions(world) if grant.pair_only(world, e.ref.id))
    if not entries:
        return turn, frozenset()
    keys = grant.paired_keys(world)
    choices = [c for c in turn.choices if not c.id.startswith("director-resource-grant-")]
    ids = newly_accepted_event_ids(previous, final)
    old_refs = {e.ref.storage_key for e in previous.entity_states}
    fresh_slots = frozenset(key for key in keys
        if op.event_id(key, final.turn_index) in ids
        or any(e.ref == EntityRef(kind="opportunity", id=key) and op.STATE in e.components
               and (e.ref.storage_key not in old_refs
                    or e.components[op.STATE].data.get("opened_turn") == final.turn_index)
               for e in final.entity_states))
    fresh_grants = frozenset(e.ref.id for e in entries
        if grant.event_id(e.ref.id, final.turn_index) in ids
        or any(stored.ref == e.ref and grant.STATE in stored.components
               and (stored.ref.storage_key not in old_refs
                    or stored.components[grant.STATE].data.get("applied_turn") == final.turn_index)
               for stored in final.entity_states))
    if not fresh_slots and not fresh_grants and not accepted_events:
        return turn.model_copy(update={"choices": choices}), frozenset()
    notice = None
    if (before is not None and proposal is not None and len(accepted_events) == 2
            and final.turn_index == before.turn_index == previous.turn_index + 1
            and fresh_slots == {proposal.payload.opportunity_id}
            and fresh_grants == {proposal.payload.grant_id}):
        try:
            expected, events = settled_candidate(world, before, proposal)
            # F3 records one cooldown for the accepted pair as a single
            # Director intervention. Include that same owned mutation in the
            # read-side reconstruction, without relaxing the snapshot check.
            from app.services.director_policy import record_director_intervention
            record_director_intervention(expected)
            if (expected == final and all(e.id in ids for e in events)
                    and tuple(e.model_dump_json() for e in events) == accepted_events):
                notice = "\n".join(e.summary for e in events)
                _, spec, _, _, _, rule, _ = grant.config_for(world, proposal.payload.grant_id)
                if isinstance(spec, grant.ResourceDebitConfig):
                    choices = [c for c in choices if c.label != rule.label]
                elif not any(c.label == rule.label for c in choices):
                    choices.append(Choice(id="director-resource-grant-" + proposal.payload.grant_id,
                                          label=rule.label, intent="opportunity"))
        except (ValueError, TypeError, KeyError, AttributeError):
            pass
    denied = frozenset() if notice is not None else fresh_slots | keys
    if notice is None:
        notice = "本回合无法核验组合外部事件的完整结算结果。"
    narration = turn.narration + "\n\n" + notice if turn.narration else notice
    return turn.model_copy(update={"narration": narration, "choices": choices}), denied
