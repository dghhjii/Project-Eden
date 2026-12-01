"""Bounded actor-owned local claim in the existing daily social dispatch."""
from app.domain.actions import ActionProposal, ActionRequest, OpportunityNpcClaimPayload
from app.domain.entities import ComponentInstance, EntityRef
from app.services.actor_evidence import actor_known_events
from app.services.opportunity_rules import (
    STATE, MAX_DEFINITIONS, CompetitiveOpportunityConfig, NPCClaimedOpportunityRecord,
    PlayerWaivedOpportunityRecord,
    config_for, definitions, read_record, is_active, event_id, npc_claim_event_id,
    snapshot_digest, protagonist, player_declined_turn,
)
from app.services.state_engine import resolve_npc_presence
from app.services.runtime_policy import SOCIAL_LIMITS
from app.services.world_profile import resolve_world_profile


def _eligible(world, state, key):
    if (state.last_jev_evaluation_day >= state.day_index
            or state.last_jev_evaluation_turn >= state.turn_index or len(state.events) >= 200
            or not 1 <= len(definitions(world)) <= MAX_DEFINITIONS):
        return None
    if sum(e.event_type == "npc_action" and e.turn_index == state.turn_index
           for e in state.events) >= SOCIAL_LIMITS.npc_actions:
        return None
    entity, spec, _ = config_for(world, key)
    if (not isinstance(spec, CompetitiveOpportunityConfig) or spec.mode != "optional"
            or state.current_location_id != spec.location_id):
        return None
    record = read_record(world, state, key, spec)
    if (record is None or not is_active(record, state) or record.opened_turn >= state.turn_index
            or player_declined_turn(record) == state.turn_index):
        return None
    active = []
    for item in definitions(world):
        _, other_spec, _ = config_for(world, item.ref.id)
        other = read_record(world, state, item.ref.id, other_spec)
        if other is not None and is_active(other, state):
            active.append(item.ref.id)
    if active != [key]:
        return None
    actors = [c for c in world.world_bible.characters if c.id == spec.goal_character_id]
    player = protagonist(world)
    if len(actors) != 1 or player is None or actors[0].id == player.id:
        return None
    actor = actors[0]
    # Authored fictional preference: neutral/low achievement chooses wait.
    if (actor.simulation_tier != "supporting" or actor.psychology is None
            or actor.psychology.value("achievement") < 60):
        return None
    goals = [g for g in state.npc_goals if (g.character_id, g.goal_id) == (actor.id, spec.goal_id)]
    if len(goals) != 1 or goals[0].status != "active" or goals[0].last_updated_turn > state.turn_index:
        return None
    if any(p.character_id == actor.id and p.status == "active"
           and any(step.status == "in_progress" for step in p.steps) for p in state.npc_plans):
        return None
    if any(e.turn_index == state.turn_index
           and e.event_type in {"npc_action", "npc_interaction", "faction_action", "rule_action"}
           and (actor.id in e.participant_character_ids or e.actor_ref == EntityRef(kind="character", id=actor.id))
           for e in state.events):
        return None
    if not any(p.character_id == actor.id and p.location_id == spec.location_id
               for p in resolve_npc_presence(world, state.day_index, state.minute_of_day, state.npc_travel)):
        return None
    source_id = event_id(key, record.opened_turn)
    sources = [e for e in actor_known_events(state, actor.id) if e.id == source_id]
    if len(sources) != 1:
        return None
    occurrence = npc_claim_event_id(key, state.turn_index)
    if len(occurrence) > 96 or any(e.id == occurrence for e in state.events):
        return None
    package = resolve_world_profile(world.world_bible).rule_package
    attribute = package.attributes[spec.npc_reward_attribute]
    old = state.entity_attributes.get(f"character:{actor.id}", {}).get(spec.npc_reward_attribute, attribute.default)
    attribute.check(old)
    attribute.check(old + spec.npc_reward_amount)
    return entity, spec, record, actor, sources[0], old


def select_local_opportunity_claims(world, state, *, evidence=None):
    selected = []
    for item in definitions(world):
        try:
            eligibility = _eligible(world, state, item.ref.id)
            if eligibility is None:
                continue
            entity, spec, _, actor, source, _ = eligibility
            if evidence is not None and source not in actor_known_events(evidence, actor.id):
                continue
            action_id = npc_claim_event_id(entity.ref.id, state.turn_index)
            selected.append(ActionProposal(
                action_id=action_id, proposal_id=action_id, action_kind="npc.opportunity_claim",
                target_refs=[entity.ref], location_ref=EntityRef(kind="location", id=spec.location_id),
                payload=OpportunityNpcClaimPayload(opportunity_id=entity.ref.id,
                                                   opening_event_id=source.id,
                                                   base_digest=snapshot_digest(state)),
            ))
        except (ValueError, TypeError, KeyError):
            return ()
    return tuple(selected) if len(selected) == 1 else ()


def claim_request(world, state, proposal):
    if not isinstance(proposal.payload, OpportunityNpcClaimPayload):
        raise ValueError("unsupported NPC claim")
    eligibility = _eligible(world, state, proposal.payload.opportunity_id)
    if eligibility is None:
        raise ValueError("NPC claim not eligible")
    entity, spec, _, actor, source, _ = eligibility
    return ActionRequest(
        action_id=npc_claim_event_id(entity.ref.id, state.turn_index), intent="apply for configured shared opportunity",
        actor_ref=EntityRef(kind="character", id=actor.id), requested_by="npc",
        target_refs=[entity.ref], location_ref=EntityRef(kind="location", id=spec.location_id),
        evidence_event_ids=[source.id], expected_turn_index=state.turn_index,
    )


def validate_npc_claim_binding(world, state, request, proposal):
    try:
        return (select_local_opportunity_claims(world, state) == (proposal,)
                and request == claim_request(world, state, proposal))
    except (ValueError, TypeError, KeyError):
        return False


def npc_claim_candidate(world, state, key):
    eligibility = _eligible(world, state, key)
    if eligibility is None:
        raise ValueError("NPC claim not eligible")
    entity, spec, record, actor, _, old = eligibility
    candidate = state.model_copy(deep=True)
    stored = next(e for e in candidate.entity_states if e.ref == entity.ref)
    if isinstance(record, PlayerWaivedOpportunityRecord):
        terminal = PlayerWaivedOpportunityRecord.model_validate({
            **record.model_dump(), "npc_claimed_turn": state.turn_index, "npc_character_id": actor.id,
        })
        version = 4
    else:
        terminal = NPCClaimedOpportunityRecord(**record.model_dump(), npc_claimed_turn=state.turn_index,
                                               npc_character_id=actor.id)
        version = 3
    stored.components[STATE] = ComponentInstance(type_id=STATE, schema_version=version,
                                                  data=terminal.model_dump(mode="json"))
    candidate.entity_attributes.setdefault(f"character:{actor.id}", {})[spec.npc_reward_attribute] = (
        old + spec.npc_reward_amount)
    return candidate
