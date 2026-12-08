"""Read-side evidence of configured openings and capacity-one allocations, not rivalry.

Only an exact retained occurrence plus its authoritative slot record supports
attribution. No historical F3 receipts are reconstructed; no new fact writer.
"""
from dataclasses import dataclass
import re
from typing import Literal

from app.schemas import WorldDefinition, WorldEventRecord, WorldState
from app.domain.entities import EntityRef
from app.services.actor_evidence import eligible_retained_events
from app.services.state_transition import CURRENT_WORLD_STATE_SCHEMA_VERSION, STORY_THREAD_SCHEMA_VERSION
from app.services.opportunity_rules import (
    CONFIG, MAX_DEFINITIONS, CompetitiveOpportunityConfig, config_for, definitions,
    read_record, event_id, npc_claim_event_id, npc_claimed_turn, protagonist,
    rule_id, decline_rule_id, player_declined_turn, expired_turn, expiry_event_id,
    canonical_opening_event, declined_turn, decline_rule_for,
)


@dataclass(frozen=True)
class SharedClaimEvidence:
    opportunity_id: str
    actor_id: str
    claimant: Literal["player", "npc"]
    event: WorldEventRecord


def shared_claim_evidence(world: WorldDefinition, state: WorldState):
    """Return verified retained opening IDs and allocations, never implied losers."""
    valid = set()
    claims = []
    entities = definitions(world)
    if (not STORY_THREAD_SCHEMA_VERSION <= state.schema_version <= CURRENT_WORLD_STATE_SCHEMA_VERSION
            or not 1 <= len(entities) <= MAX_DEFINITIONS):
        return frozenset(), ()
    retained = {e.id: e for e in eligible_retained_events(state)}
    for entity in entities:
        if entity.components[CONFIG].schema_version not in {1, 2, 3, 4}:
            continue
        key = entity.ref.id
        try:
            _, spec, rule = config_for(world, key)
            if spec.mode != "optional":
                continue
            record = read_record(world, state, key, spec)
            if record is None:
                continue
            player = protagonist(world)
            if player is None:
                continue
            opening = retained.get(event_id(key, record.opened_turn))
            # Canonical authored label only; retained prose is not authority.
            if opening is not None and opening.summary != f"现在可以选择：{rule.label}。":
                continue
            if not isinstance(spec, CompetitiveOpportunityConfig):
                # Ordinary V1/V2 openings are historical evidence only. Reuse the
                # canonical F3 shape at the recorded numeric clock/revision; the
                # display clock string is retained prose, not an independent fact.
                if opening is not None:
                    at_open = state.model_copy(update={
                        "turn_index": record.opened_turn, "day_index": opening.day_index,
                        "minute_of_day": opening.minute_of_day, "world_time": opening.world_time,
                    })
                    if opening == canonical_opening_event(world, at_open, key):
                        valid.add(opening.id)
                # Ordinary claims are accepted target-free player rule actions.
                # Historical witnesses are recorded at execution; do not
                # reconstruct them from today's presence or infer NPC rivalry.
                if record.claimed_turn is not None:
                    claim = retained.get(f"turn-{record.claimed_turn}-rule-{rule_id(key)}")
                    expected = f"{player.name}尝试{rule.label[:240]}，行动成功。"[:500]
                    if claim is not None:
                        audience = claim.known_by_character_ids
                        known = {c.id for c in world.world_bible.characters}
                        if (claim.summary == expected
                                and claim.participant_character_ids == [player.id]
                                and 1 <= len(audience) <= 12
                                and audience[0] == player.id
                                and len(set(audience)) == len(audience)
                                and set(audience) <= known
                                and claim.participant_refs == [EntityRef(kind="character", id=player.id)]
                                and claim.known_by_refs == [EntityRef(kind="character", id=x) for x in audience]
                                and claim.location_ref == EntityRef(kind="location", id=spec.location_id)
                                and not claim.target_refs and not claim.caused_by_event_ids
                                and not claim.inventory_effects and not claim.flag_effects):
                            valid.add(claim.id)
                # V2 global refusal has its own terminal record. It is not a
                # shared allocation, and never assigns a winner or NPC knowledge.
                if entity.components[CONFIG].schema_version == 2:
                    revision = declined_turn(record)
                    if revision is not None:
                        refusal = retained.get(f"turn-{revision}-rule-{decline_rule_id(key)}")
                        decline_rule = decline_rule_for(world, key)
                        expected = f"{player.name}尝试{decline_rule.label[:240]}，行动成功。"[:500]
                        # read_record already checks ID, actor, type, time,
                        # location, participants, audience and source binding.
                        if (refusal is not None and refusal.summary == expected
                                and refusal.participant_refs == refusal.known_by_refs ==
                                [EntityRef(kind="character", id=player.id)]
                                and refusal.location_ref == EntityRef(kind="location", id=spec.location_id)
                                and not refusal.inventory_effects and not refusal.flag_effects):
                            valid.add(refusal.id)
                continue
            revision = npc_claimed_turn(record)
            if revision is not None:
                occurrence = retained.get(npc_claim_event_id(key, revision))
                actor = next(c for c in world.world_bible.characters if c.id == spec.goal_character_id)
                expected = f"{actor.name}已领取机会“{entity.name}”。"[:500]
                claimant = "npc"
            elif record.claimed_turn is not None:
                occurrence = retained.get(f"turn-{record.claimed_turn}-rule-{rule_id(key)}")
                actor = player
                expected = f"{player.name}尝试{rule.label.strip()[:240]}，行动成功。"[:500]
                claimant = "player"
            else:
                occurrence = None
            if occurrence is not None:
                if (occurrence.summary != expected or player.id not in occurrence.known_by_character_ids
                        or actor.id not in occurrence.known_by_character_ids):
                    continue
                claims.append(SharedClaimEvidence(key, actor.id, claimant, occurrence))
                valid.add(occurrence.id)
            if opening is not None:
                valid.add(opening.id)
            expiry_revision = expired_turn(record)
            if expiry_revision is not None:
                expiry = retained.get(expiry_event_id(key, expiry_revision))
                if expiry is not None:
                    valid.add(expiry.id)
            refusal = player_declined_turn(record)
            if refusal is not None:
                private = retained.get(f"turn-{refusal}-rule-{decline_rule_id(key)}")
                if private is not None:
                    valid.add(private.id)
        except (ValueError, TypeError, KeyError, StopIteration):
            continue
    return frozenset(valid), tuple(claims)


def shared_event_allowed(world, event, verified_ids):
    """Reserve configured openings, shared terminals and opted-in refusals."""
    openings = [e.ref.id for e in definitions(world) if e.components[CONFIG].schema_version in {1, 2, 3, 4}]
    keys = [e.ref.id for e in definitions(world) if e.components[CONFIG].schema_version in {3, 4}]
    refusals = [e.ref.id for e in definitions(world) if e.components[CONFIG].schema_version in {2, 4}]
    if not openings:
        return True
    # Match the canonical ID independently of a potentially forged row revision.
    def reserved(value):
        if not value:
            return False
        return (any(re.fullmatch(r"turn-[0-9]+-opportunity-" + re.escape(key), value)
                    for key in openings)
                or any(re.fullmatch(r"turn-[0-9]+-rule-" + re.escape(rule_id(key)), value)
                       for key in openings)
                or any(re.fullmatch(r"turn-[0-9]+-(?:npc-opportunity-|expire-opportunity-)"
                                + re.escape(key), value) for key in keys)
                or any(re.fullmatch(r"turn-[0-9]+-rule-" + re.escape(decline_rule_id(key)), value)
                       for key in refusals))
    if reserved(event.id) or reserved(event.source_action_id):
        return event.id in verified_ids and event.source_action_id == event.id
    return True


def recent_shared_claim_context(claims, event_ids):
    """Use the actual existing prompt window, no history search or replay."""
    return [
        {"opportunity_id": claim.opportunity_id, "claimant_character_id": claim.actor_id,
         "claimant": claim.claimant, "event_id": claim.event.id,
         "turn_index": claim.event.turn_index, "remaining_capacity": 0,
         "known_by_character_ids": claim.event.known_by_character_ids}
        for claim in claims if claim.event.id in event_ids
    ]


def recent_shared_expiry_context(world, state, recent_events):
    """Only verified, retained expiry events in the existing prompt window."""
    verified, _ = shared_claim_evidence(world, state)
    return [
        {"opportunity_id": item.ref.id, "event_id": event.id,
         "turn_index": event.turn_index, "deadline_day": event.day_index,
         "deadline_minute_of_day": event.minute_of_day,
         "known_by_character_ids": event.known_by_character_ids}
        for item in definitions(world) if item.components[CONFIG].schema_version in {3, 4}
        for event in recent_events if event.id in verified
        and event.id == expiry_event_id(item.ref.id, event.turn_index)
    ]
