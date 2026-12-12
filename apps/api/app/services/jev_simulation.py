import json
import logging
import re
from collections import Counter
from typing import Any

from app.schemas import (
    FactionActionProposal,
    NPCActionProposal,
    NPCInteractionProposal,
    NPCRelationshipChangeProposal,
    SimulationDecisionRecord,
    WorldDefinition,
    WorldState,
)
from app.services.jev_client import JevClient
from app.services.event_dispatcher import EventDispatcher
from app.services.runtime_policy import SOCIAL_LIMITS
from app.services.routing_telemetry import record, record_port_error
from app.services.runtime_scheduler import (
    RuntimeScheduler, ordered_window, unique_question_items, schedule_candidates,
)
from app.services.jev_port import JevDecisionPort, read_choice_answer
from app.services.local_npc_behavior import select_local_plan_starts
from app.services.local_opportunity_behavior import select_local_opportunity_claims
from app.services.local_npc_planner import propose_local_task_plans
from app.services.oae_local_decision import select_local_organization_actions, select_local_governance_consents
from app.services.oae_organization import policies as oae_policies
from app.services.actor_evidence import actor_known_events, fresh_plan_evidence
from app.services.state_engine import migrate_world_state, resolve_npc_presence
from app.services.state_transition import (
    SocialSimulationProposal, accepted_action_actors,
)
from app.domain.runtime import SessionRuntimeMetadata
from app.services.usage_tracking import append_runtime_usage
from app.services.budget_manager import check_runtime_budget
from app.services.ure_npc_recipe import (
    NPC_RECIPE_OUTPUT_TOKENS, add_npc_recipe_question, resolve_npc_recipe_plan, select_local_oae_recipe,
    request_oae_creative_recipe,
)

logger = logging.getLogger(__name__)

MAX_DECISIONS_PER_CYCLE = SOCIAL_LIMITS.questions
MAX_FACTION_DECISIONS = SOCIAL_LIMITS.faction_questions
MAX_ENTITY_EVENTS = SOCIAL_LIMITS.entity_events
MIN_AUTONOMOUS_ACTION_CONFIDENCE = 0.75
MIN_AUTONOMOUS_COMPLETION_CONFIDENCE = 0.90
MIN_FACTION_ACTION_CONFIDENCE = 0.80
MAX_AUTONOMOUS_NPC_ACTIONS_PER_CYCLE = SOCIAL_LIMITS.npc_actions
MAX_AUTONOMOUS_NPC_INTERACTIONS_PER_CYCLE = SOCIAL_LIMITS.interactions
MAX_NPC_RELATIONSHIP_DECISIONS_PER_CYCLE = SOCIAL_LIMITS.relationship_questions
MIN_NPC_RELATIONSHIP_CONFIDENCE = 0.75
MAX_AUTONOMOUS_FACTION_ACTIONS_PER_CYCLE = SOCIAL_LIMITS.faction_actions
_AUTONOMOUS_ACTION_TYPES = {"travel", "investigate", "prepare", "protect"}


def _valid_semantic_confidence(answer: object, selected: str) -> bool:
    """Opt-in semantic completion must not turn malformed scores into certainty."""
    if not isinstance(answer, dict):
        return False
    value = answer.get("confidence")
    if value is None and isinstance(answer.get("probabilities"), dict):
        value = answer["probabilities"].get(selected)
    return type(value) in (float, int) and 0 <= value <= 1


def _safe_key(value: str) -> str:
    return re.sub(r"[^a-zA-Z0-9_-]+", "_", value).strip("_")[:48]


def _known_events(state: WorldState, character_id: str) -> list[dict[str, Any]]:
    events = list(actor_known_events(state, character_id))
    events.sort(
        key=lambda event: (event.importance, event.day_index, event.minute_of_day, event.turn_index),
        reverse=True,
    )
    return [
        {
            "id": event.id,
            "summary": event.summary[:160],
            "importance": event.importance,
            "world_time": event.world_time,
        }
        for event in events[:MAX_ENTITY_EVENTS]
    ]




def _eligible_autonomous_plan_action(
    world: WorldDefinition,
    state: WorldState,
    character_id: str,
    presence_by_id: dict[str, Any],
) -> dict[str, Any] | None:
    """Return one low-risk, evidence-backed pending plan step for autonomous execution."""
    character = next(
        (item for item in world.world_bible.characters if item.id == character_id),
        None,
    )
    if (character is None or character.simulation_tier != "supporting"
            or character.psychology is not None):
        # Opt-in starts belong exclusively to the stricter local selector.
        # Wait / cap / no legal source must not fall back to legacy evidence.
        return None
    if character_id in accepted_action_actors(state, "npc_action", "character", state.turn_index):
        return None
    presence = presence_by_id.get(character_id)
    if presence is None:
        return None

    active_goal_ids = {
        item.goal_id for item in state.npc_goals
        if item.character_id == character_id and item.status == "active"
    }
    events_by_id = {item.id: item for item in actor_known_events(state, character_id)}
    known_event_ids = set(events_by_id)
    locations_by_id = {item.id: item for item in world.world_bible.locations}

    plans = sorted(
        (
            plan for plan in state.npc_plans
            if plan.character_id == character_id
            and plan.status == "active"
            and plan.goal_id in active_goal_ids
        ),
        key=lambda item: (item.created_turn, item.id),
    )
    for plan in plans:
        step = next(
            (item for item in plan.steps if item.id == plan.current_step_id),
            None,
        )
        if (
            step is None
            or step.status != "pending"
            or step.action_type not in _AUTONOMOUS_ACTION_TYPES
            or step.target_character_id
        ):
            continue
        if any(
            next((item for item in plan.steps if item.id == dependency), None) is None
            or next(item for item in plan.steps if item.id == dependency).status != "completed"
            for dependency in step.depends_on_step_ids
        ):
            continue
        if step.action_type == "travel":
            if (
                not step.location_id
                or step.location_id not in locations_by_id
                or step.location_id == presence.location_id
            ):
                continue
        elif step.location_id and step.location_id != presence.location_id:
            # Travel is a separate validated step; never teleport an NPC.
            continue

        source_event_id = plan.last_event_id or step.last_event_id
        if source_event_id not in known_event_ids:
            source_event_id = next(
                (
                    event["id"] for event in _known_events(state, character_id)
                    if event["id"] in known_event_ids
                ),
                "",
            )
        source_event = events_by_id.get(source_event_id)
        if source_event is None or character_id not in source_event.known_by_character_ids:
            continue

        destination_name = (
            locations_by_id[step.location_id].name
            if step.location_id in locations_by_id else ""
        )
        if step.action_type == "travel":
            summary = (
                f"{character.name}开始执行计划“{plan.title}”："
                f"前往{destination_name}，以完成“{step.title}”。"
            )
        else:
            summary = (
                f"{character.name}开始执行计划“{plan.title}”中的步骤“{step.title}”。"
            )
            if step.description:
                summary += f"当前行动：{step.description.strip()[:180]}"

        return {
            "plan_id": plan.id,
            "step_id": step.id,
            "action_type": step.action_type,
            "summary": summary[:480],
            "source_event_id": source_event_id,
            "travel_minutes": 60,
            "step_title": step.title,
        }
    return None




def _eligible_autonomous_plan_completion(
    world: WorldDefinition,
    state: WorldState,
    character_id: str,
    presence_by_id: dict[str, Any],
    *, trigger_event_ids: frozenset[str] | None = None,
) -> dict[str, Any] | None:
    """Offer completion only when the NPC knows newer evidence after starting a step."""
    character = next(
        (item for item in world.world_bible.characters if item.id == character_id),
        None,
    )
    if character is None or character.simulation_tier != "supporting":
        return None
    if character_id in accepted_action_actors(state, "npc_action", "character", state.turn_index):
        return None
    presence = presence_by_id.get(character_id)
    if presence is None:
        return None
    active_goal_ids = {
        item.goal_id for item in state.npc_goals
        if item.character_id == character_id and item.status == "active"
    }
    plans = sorted(
        (
            plan for plan in state.npc_plans
            if plan.character_id == character_id
            and plan.status == "active"
            and plan.goal_id in active_goal_ids
        ),
        key=lambda item: (item.created_turn, item.id),
    )
    for plan in plans:
        step = next(
            (item for item in plan.steps if item.id == plan.current_step_id),
            None,
        )
        if (
            step is None
            or step.status != "in_progress"
            or step.action_type not in {"investigate", "prepare", "protect"}
            or step.target_character_id
            or (step.location_id and step.location_id != presence.location_id)
        ):
            continue
        if character.psychology is not None:
            definitions = [g for g in character.goals if g.id == plan.goal_id]
            goals = [g for g in state.npc_goals if g.character_id == character_id and g.goal_id == plan.goal_id]
            steps = {s.id: s for s in plan.steps}
            if (sum(c.id == character_id for c in world.world_bible.characters) != 1
                    or sum(p.id == plan.id for p in state.npc_plans) != 1
                    or len(steps) != len(plan.steps) or len(definitions) != 1 or len(goals) != 1
                    or goals[0].status != "active" or goals[0].last_updated_turn > state.turn_index
                    or plan.created_turn > state.turn_index or plan.updated_turn > state.turn_index
                    or step.created_turn > state.turn_index or step.updated_turn > state.turn_index
                    or any(dep not in steps or steps[dep].status != "completed" for dep in step.depends_on_step_ids)):
                continue
        known = actor_known_events(state, character_id)
        anchor = next((e for e in known if e.id == step.last_event_id), None)
        evidence = [
            event for event in known
            if (character.psychology is None or fresh_plan_evidence(
                event, anchor, character_id, step.updated_turn)
                and (trigger_event_ids is None or event.id in trigger_event_ids))
            and event.turn_index > step.updated_turn
            and event.id != step.last_event_id
            and event.importance >= 2
        ]
        evidence.sort(
            key=lambda event: (
                event.importance, event.turn_index, event.day_index, event.minute_of_day
            ),
            reverse=True,
        )
        if not evidence:
            continue
        candidates: dict[str, dict[str, str]] = {}
        for index, event in enumerate(evidence[:2]):
            option = f"complete__{index}__{_safe_key(event.id) or 'event'}"
            candidates[option] = {
                "event_id": event.id,
                "event_summary": event.summary[:180],
            }
        return {
            "plan_id": plan.id,
            "step_id": step.id,
            "step_title": step.title,
            "action_type": step.action_type,
            "character_name": character.name,
            "candidates": candidates,
            **({"semantic_context": {
                "goal_title": definitions[0].title[:100],
                "goal_success_condition": definitions[0].success_condition[:160],
                "step_title": step.title[:100],
                "start_evidence": {"event_id": anchor.id, "event_summary": anchor.summary[:180]},
            }} if character.psychology is not None else {}),
        }
    return None



def _eligible_npc_interactions(
    world: WorldDefinition,
    state: WorldState,
    actor_id: str,
    presence_by_id: dict[str, Any],
) -> dict[str, dict[str, Any]]:
    """Build small, mutual-knowledge interaction options for co-located NPC pairs."""
    actor = next(
        (item for item in world.world_bible.characters if item.id == actor_id),
        None,
    )
    actor_presence = presence_by_id.get(actor_id)
    if (
        actor is None
        or actor.simulation_tier != "supporting"
        or actor.name == world.protagonist_name
        or actor_presence is None
    ):
        return {}

    actor_events = actor_known_events(state, actor_id)
    actor_known = {event.id for event in actor_events}
    candidates: dict[str, dict[str, Any]] = {}
    targets = sorted(
        (
            item for item in world.world_bible.characters
            if item.id > actor_id
            and item.id != actor_id
            and item.name != world.protagonist_name
            and item.id in presence_by_id
            and presence_by_id[item.id].location_id == actor_presence.location_id
        ),
        key=lambda item: item.id,
    )
    for target in targets:
        target_known = {event.id for event in actor_known_events(state, target.id)}
        shared_ids = actor_known.intersection(target_known)
        if not shared_ids:
            continue
        previous_pair_interactions = [
            event.turn_index for event in actor_events
            if event.event_type == "npc_interaction"
            and set(event.participant_character_ids) == {actor_id, target.id}
        ]
        last_pair_interaction_turn = max(previous_pair_interactions, default=0)
        shared_events = [
            event for event in actor_events
            if event.id in shared_ids
            and event.turn_index > last_pair_interaction_turn
            and event.importance >= 2
        ]
        shared_events.sort(
            key=lambda event: (
                event.importance, event.turn_index, event.day_index, event.minute_of_day
            ),
            reverse=True,
        )
        if not shared_events:
            continue
        source = shared_events[0]
        target_index = len(candidates) // 2
        talk_option = f"interact_{target_index}_talk"
        cooperation_option = f"interact_{target_index}_cooperate"
        candidates[talk_option] = {
            "target_character_id": target.id,
            "target_name": target.name,
            "location_id": actor_presence.location_id,
            "location_name": next(
                (
                    location.name for location in world.world_bible.locations
                    if location.id == actor_presence.location_id
                ),
                actor_presence.location_id,
            ),
            "source_event_id": source.id,
            "source_event_summary": source.summary[:180],
            "interaction_type": "conversation",
        }
        candidates[cooperation_option] = {
            "target_character_id": target.id,
            "target_name": target.name,
            "location_id": actor_presence.location_id,
            "location_name": next(
                (
                    location.name for location in world.world_bible.locations
                    if location.id == actor_presence.location_id
                ),
                actor_presence.location_id,
            ),
            "source_event_id": source.id,
            "source_event_summary": source.summary[:180],
            "interaction_type": "cooperation",
        }
        if len(candidates) >= 4:
            break
    return candidates



def _build_npc_relationship_items(
    world: WorldDefinition,
    state: WorldState,
    characters: dict[str, Any],
) -> list[tuple[str, int, dict[str, Any], dict[str, Any]]]:
    """Create one directional relationship evaluation per pair with unprocessed shared interaction evidence."""
    existing_by_pair = {
        (item.source_character_id, item.target_character_id): item
        for item in state.npc_relationships
    }
    protagonist_ids = {
        item.id for item in world.world_bible.characters
        if item.name == world.protagonist_name
    }
    items: list[tuple[str, int, dict[str, Any], dict[str, Any]]] = []
    for source in world.world_bible.characters:
        if source.simulation_tier != "supporting" or source.id in protagonist_ids:
            continue
        source_events = actor_known_events(state, source.id)
        for target in world.world_bible.characters:
            if target.id == source.id or target.id in protagonist_ids:
                continue
            existing = existing_by_pair.get((source.id, target.id))
            last_updated_turn = existing.last_updated_turn if existing else 0
            pending_events = [
                event for event in source_events
                if event.event_type == "npc_interaction"
                and source.id in event.participant_character_ids
                and target.id in event.participant_character_ids
                and source.id in event.known_by_character_ids
                and target.id in event.known_by_character_ids
                and event.turn_index > last_updated_turn
            ]
            if not pending_events:
                continue
            pending_events.sort(
                key=lambda event: (
                    event.turn_index, event.day_index, event.minute_of_day, event.id
                )
            )
            evidence = pending_events[0]
            current = {
                "familiarity": existing.familiarity if existing else 0,
                "affinity": existing.affinity if existing else 0,
                "trust": existing.trust if existing else 0,
                "respect": existing.respect if existing else 0,
                "tension": existing.tension if existing else 0,
            }
            key = (
                f"npc_rel_{_safe_key(source.id)[:20]}_"
                f"{_safe_key(target.id)[:20]}"
            )
            criteria = {
                "familiarity_increase": "这次互动让双方更加熟悉，但不必然代表信任或好感增加。",
                "affinity_increase": "这次互动有明确依据使此人对对方的好感或亲近感增加。",
                "affinity_decrease": "这次互动有明确依据使此人对对方的好感或亲近感降低。",
                "trust_increase": "这次互动有明确依据使此人更加信任对方。",
                "trust_decrease": "这次互动有明确依据使此人对对方的信任下降。",
                "respect_increase": "这次互动有明确依据使此人更加尊重对方。",
                "respect_decrease": "这次互动有明确依据使此人对对方的尊重下降。",
                "tension_increase": "这次互动有明确依据使双方之间的紧张程度上升。",
                "tension_decrease": "这次互动有明确依据使双方之间的紧张程度下降。",
                "unchanged": "这次互动不足以证明任何关系维度发生实质变化，保持现状。",
            }
            question = {
                "type": "choice",
                "instructions": (
                    f"你只评估人物“{source.name}”对“{target.name}”的主观关系，"
                    f"依据仅限这次双方都参与且都知晓的互动：“{evidence.summary[:180]}”。"
                    f"当前状态：熟悉度 {current['familiarity']}，好感 {current['affinity']}，"
                    f"信任 {current['trust']}，尊重 {current['respect']}，紧张 {current['tension']}。"
                    "选择这次互动造成的最明显、且有直接依据的一个维度变化；"
                    "证据不足时必须选择 unchanged。关系是单向主观状态，不得推断对方的感受，"
                    "不得把一次普通交流夸大为信任、好感或敌意。"
                ),
                "criteria": criteria,
            }
            metadata = {
                "entity_type": "npc",
                "entity_id": source.id,
                "decision_type": "npc_relationship",
                "source_event_ids": [evidence.id],
                "relationship_target_id": target.id,
                "relationship_event_id": evidence.id,
            }
            priority = evidence.importance * 10 + (5 if existing is None else 0)
            items.append((key, priority, question, metadata))
    items.sort(key=lambda item: (-item[1], item[0]))
    return items

def build_social_decision_batch(
    world: WorldDefinition,
    state: WorldState,
    *,
    local_actions: tuple[NPCActionProposal, ...] = (),
    trigger_event_ids: frozenset[str] | None = None,
) -> tuple[dict[str, Any], dict[str, dict[str, Any]], dict[str, dict[str, Any]]]:
    """Build a bounded residual batch after local physical-action reservations."""
    local_actors = {action.character_id for action in local_actions}
    remaining_plan_slots = max(0, MAX_AUTONOMOUS_NPC_ACTIONS_PER_CYCLE - len(local_actions))
    from app.services.npl3_life import dead_ids
    unavailable=dead_ids(world,state)
    characters = {item.id: item for item in world.world_bible.characters if item.id not in unavailable}
    faction_definitions = {item.id: item for item in world.world_bible.factions}
    faction_states = {item.faction_id: item for item in state.faction_states}
    faction_key_counts = Counter(_safe_key(key) for key in faction_definitions)
    entities: dict[str, Any] = {}
    questions: dict[str, dict[str, Any]] = {}
    metadata: dict[str, dict[str, Any]] = {}

    from app.services.oae_organization import policies as oae_policies, permitted, power_profile
    configured_organizations = oae_policies(world)
    organization_actions = ("internal_reform", "mobilization", "diplomacy", "trade", "intelligence")
    faction_items: list[tuple[str, dict[str, Any], dict[str, Any]]] = []
    for faction_id, faction in faction_definitions.items():
        # Configured organizations decide locally, not in the legacy model.
        if faction_id in configured_organizations:
            continue
        faction_state = faction_states.get(faction_id)
        if faction_state is None or not faction_state.member_character_ids:
            continue
        member_ids = [
            character_id for character_id in faction_state.member_character_ids
            if character_id in characters
        ]
        if not member_ids:
            continue
        leader_id = next(
            (
                character_id for character_id in member_ids
                if faction.leader.strip() in {character_id, characters[character_id].name}
            ),
            None,
        )
        if leader_id:
            member_ids = [leader_id] + [item for item in member_ids if item != leader_id]
        allowed_actions = {}
        if faction_id in configured_organizations:
            # Local authorization and current office rank select eligible
            # representatives before the existing bounded semantic batch.
            # Never send hidden power/relationship aggregates to the model.
            for character_id in member_ids:
                if characters[character_id].name == world.protagonist_name:
                    continue
                eligible = tuple(action for action in organization_actions
                                 if permitted(world, state, faction_id, character_id, action))
                if eligible:
                    allowed_actions[character_id] = eligible
            member_ids = sorted(member_ids, key=lambda character_id: (
                character_id not in allowed_actions,
                -(power_profile(world, state, faction_id, character_id,
                   allowed_actions[character_id][0])["office_rank"] or 0)
                if character_id in allowed_actions else 0,
                character_id,
            ))
        member_knowledge: dict[str, list[dict[str, Any]]] = {}
        fresh_evidence_by_member: dict[str, list[Any]] = {}
        for character_id in member_ids[:2]:
            known = _known_events(state, character_id)
            fresh = [
                event for event in actor_known_events(state, character_id)
                if event.turn_index > faction_state.last_updated_turn
            ]
            fresh.sort(
                key=lambda event: (event.turn_index, event.day_index, event.minute_of_day),
                reverse=True,
            )
            fresh_evidence_by_member[character_id] = fresh
            if fresh and all(item["id"] != fresh[0].id for item in known):
                known = [{
                    "id": fresh[0].id,
                    "summary": fresh[0].summary[:160],
                    "importance": fresh[0].importance,
                    "world_time": fresh[0].world_time,
                }, *known[:1]]
            member_knowledge[character_id] = known[:2]
        source_ids = list(dict.fromkeys(
            event["id"]
            for events in member_knowledge.values()
            for event in events
        ))[:8]
        # A faction may act only through a member who personally knows evidence
        # created after its previous action; stale evidence cannot trigger loops.
        action_actor_id = next(
            (
                character_id for character_id in member_ids[:2]
                if fresh_evidence_by_member.get(character_id)
                and (faction_id not in configured_organizations or character_id in allowed_actions)
            ),
            None,
        )
        action_source_event_id = (
            fresh_evidence_by_member[action_actor_id][0].id
            if action_actor_id else ""
        )
        action_candidates: dict[str, dict[str, Any]] = {}
        if action_actor_id:
            source_state = faction_state
            source_member = characters[action_actor_id]
            for target_id, target_definition in faction_definitions.items():
                if target_id == faction_id:
                    continue
                target_state = faction_states.get(target_id)
                target_members = [
                    item for item in world.world_bible.characters
                    if (item.id in target_state.member_character_ids
                        if target_id in configured_organizations and target_state is not None
                        else target_id in item.faction_ids)
                    and item.name != world.protagonist_name
                ]
                if target_state is None or not target_members:
                    continue
                target_rep = target_members[0]
                safe_target = _safe_key(target_id)
                if faction_key_counts[safe_target] != 1:
                    continue  # ambiguous option identity cannot authorize a target
                action_candidates[f"diplomacy__{safe_target}"] = {
                    "action_type": "diplomacy",
                    "target_faction_id": target_id,
                    "target_character_ids": [target_rep.id],
                    "summary": (
                        f"{faction.name}由{source_member.name}代表，向"
                        f"{target_definition.name}提出沟通与合作倡议。"
                    ),
                    "relation_delta": 4,
                    "influence_delta": 1,
                    "cohesion_delta": 0,
                }
                common_resources = list(dict.fromkeys(
                    resource for resource in faction.resources
                    if (
                        resource in source_state.resource_levels
                        and resource in target_state.resource_levels
                        and resource in target_definition.resources
                    )
                ))
                trade_index = 0
                for give_resource in common_resources:
                    for receive_resource in common_resources:
                        if give_resource == receive_resource:
                            continue
                        if (
                            source_state.resource_levels.get(give_resource, 0) <= 0
                            or source_state.resource_levels.get(receive_resource, 100) >= 100
                            or target_state.resource_levels.get(receive_resource, 0) <= 0
                            or target_state.resource_levels.get(give_resource, 100) >= 100
                        ):
                            continue
                        action_candidates[
                            f"trade__{safe_target}__exchange_{trade_index}"
                        ] = {
                            "action_type": "trade",
                            "target_faction_id": target_id,
                            "target_character_ids": [target_rep.id],
                            "summary": (
                                f"{faction.name}与{target_definition.name}开始以一单位"
                                f"{give_resource}交换一单位{receive_resource}。"
                            ),
                            "resource_deltas": {
                                give_resource: -1,
                                receive_resource: 1,
                            },
                            "target_resource_deltas": {
                                give_resource: 1,
                                receive_resource: -1,
                            },
                            "resource_exchange_label": f"{give_resource} ↔ {receive_resource}",
                            "influence_delta": 1,
                            "cohesion_delta": 0,
                        }
                        trade_index += 1
                        if trade_index >= 2:
                            break
                    if trade_index >= 2:
                        break
                action_candidates[f"intelligence__{safe_target}"] = {
                    "action_type": "intelligence",
                    "target_faction_id": target_id,
                    "target_character_ids": [],
                    "summary": (
                        f"{faction.name}由{source_member.name}发起对"
                        f"{target_definition.name}的情报观察行动；尚未获得可确认的新情报。"
                    ),
                    "influence_delta": 0,
                    "cohesion_delta": 0,
                }
        # Seven existing strategy choices precede bounded concrete actions.
        # Never send a question the JEV port must reject for >20 choices.
        if faction_id in configured_organizations:
            action_candidates = {key: value for key, value in action_candidates.items()
                                 if value["action_type"] in allowed_actions.get(action_actor_id, ())}
        action_candidates = dict(list(action_candidates.items())[:SOCIAL_LIMITS.choice_options - 7])
        entity_key = "faction:" + faction_id
        entities[entity_key] = {
            "name": faction.name,
            "goal": faction.goal[:220],
            "methods": faction.methods[:160],
            "members": [characters[item].name for item in member_ids[:6]],
            "member_knowledge": member_knowledge,
            "influence": faction_state.influence,
            "cohesion": faction_state.cohesion,
            "resources": faction_state.resource_levels,
            "last_action_turn": faction_state.last_updated_turn,
            "has_fresh_member_evidence": bool(action_actor_id),
            "relations": [
                {
                    "other_faction_id": relation.faction_b_id
                    if relation.faction_a_id == faction_id else relation.faction_a_id,
                    "score": relation.score,
                    "label": relation.label,
                }
                for relation in state.faction_relations
                if faction_id in {relation.faction_a_id, relation.faction_b_id}
            ][:4],
        }
        key = "faction_" + _safe_key(faction_id)
        faction_items.append((
            key,
            {
                "type": "choice",
                "instructions": (
                    f"只根据 state.entities['{entity_key}'] 中该势力成员实际知晓的信息，"
                    "判断其当前最可能采取的组织策略。member_knowledge 是分角色的知识，不得假定全体成员共享所有信息。"
                    "这是概率倾向，不代表行动已经发生。"
                ),
                "criteria": {
                    "maintain_status_quo": "维持现状，暂不采取新的组织行动",
                    "diplomacy": "倾向通过外交处理局势，但尚未选择目标或发起实际谈判",
                    "trade": "倾向通过贸易改善局势，但尚未选择目标或执行资源交换",
                    "intelligence": "倾向收集情报，但尚未选择目标或开始具体行动",
                    "mobilization": "动员成员、加强内部准备或防御",
                    "internal_reform": "调整组织内部制度、分工或资源配置",
                    "conflict": "采取对抗性策略，争夺利益或施加压力；这里只记录倾向，不自动发动冲突",
                    **{
                        option: (
                            f"对{faction_definitions[candidate['target_faction_id']].name}执行"
                            + {
                                "diplomacy": "一次有限的外交沟通",
                                "trade": (
                                    "一次双边以物易物交换："
                                    + candidate.get("resource_exchange_label", "资源交换")
                                ),
                                "intelligence": "一次观察/情报收集行动（不代表已获得情报）",
                            }[candidate["action_type"]]
                        )
                        for option, candidate in action_candidates.items()
                    },
                },
            },
            {
                "entity_type": "faction",
                "entity_id": faction_id,
                "decision_type": "faction_strategy",
                "source_event_ids": source_ids,
                "autonomous_action": (
                    {
                        "actor_character_id": action_actor_id,
                        "source_event_id": action_source_event_id,
                        "actor_name": characters[action_actor_id].name,
                        "faction_name": faction.name,
                        "candidates": action_candidates,
                        "permitted_operations": allowed_actions.get(action_actor_id, ())
                        if faction_id in configured_organizations else organization_actions,
                    }
                    if action_actor_id else None
                ),
            },
        ))

    current_presence = resolve_npc_presence(
        world, state.day_index, state.minute_of_day, state.npc_travel,life_state=state
    )
    presence_by_id = {item.character_id: item for item in current_presence}
    npc_items: list[tuple[str, int, dict[str, Any], dict[str, Any]]] = []
    from app.services.npl3_loop_memory import private_recollections
    for character in world.world_bible.characters:
        if character.id in unavailable or character.name == world.protagonist_name:
            continue
        previous_timeline=private_recollections(state,character.id,limit=4)
        if character.simulation_tier!="supporting" and not previous_timeline:
            continue
        known_events = _known_events(state, character.id)
        goals = [
            goal for goal in state.npc_goals
            if goal.character_id == character.id and goal.status in {"active", "suspended"}
        ]
        if not known_events and not goals and not previous_timeline:
            continue
        goal_definitions = {goal.id: goal for goal in character.goals}
        own_goals = [
            {
                "goal_id": goal.goal_id,
                "title": goal_definitions[goal.goal_id].title,
                "description": goal_definitions[goal.goal_id].description[:160],
                "status": goal.status,
                "progress": goal.progress,
                "current_step": goal.current_step,
            }
            for goal in goals if goal.goal_id in goal_definitions
        ][:2]
        autonomous_action = _eligible_autonomous_plan_action(
            world, state, character.id, presence_by_id
        )
        autonomous_completion = _eligible_autonomous_plan_completion(
            world, state, character.id, presence_by_id, trigger_event_ids=trigger_event_ids
        )
        autonomous_interactions = (
            _eligible_npc_interactions(world, state, character.id, presence_by_id)
            if not autonomous_action and not autonomous_completion else {}
        )
        entity_key = "npc:" + character.id
        entities[entity_key] = {
            "name": character.name,
            "role": character.role[:100],
            "personality": character.personality[:4],
            "motivation": character.motivation[:160],
            "faction_ids": character.faction_ids,
            "known_events": known_events,
            **({"previous_timeline_recollections":previous_timeline} if previous_timeline else {}),
            "own_goals": own_goals,
            "current_plan_step": (
                {
                    "title": (
                        autonomous_completion["step_title"]
                        if autonomous_completion else autonomous_action["step_title"]
                    ),
                    "action_type": (
                        autonomous_completion["action_type"]
                        if autonomous_completion else autonomous_action["action_type"]
                    ),
                    "status": "in_progress" if autonomous_completion else "pending",
                    "summary": (
                        "正在执行该步骤，等待新证据验证结果。"
                        if autonomous_completion else autonomous_action["summary"]
                    ),
                }
                if autonomous_completion or autonomous_action else None
            ),
            "completion_evidence": (
                list(autonomous_completion["candidates"].values())
                if autonomous_completion else []
            ),
            **({"completion_context": autonomous_completion["semantic_context"]}
               if autonomous_completion and "semantic_context" in autonomous_completion else {}),
            "possible_interactions": [
                {
                    "target": candidate["target_name"],
                    "type": candidate["interaction_type"],
                    "shared_event": candidate["source_event_summary"],
                    "location": candidate["location_name"],
                }
                for candidate in autonomous_interactions.values()
            ],
            "relationship_states": [
                {
                    "target_character_id": item.target_character_id,
                    "target_name": characters[item.target_character_id].name,
                    "familiarity": item.familiarity,
                    "affinity": item.affinity,
                    "trust": item.trust,
                    "respect": item.respect,
                    "tension": item.tension,
                    "last_note": item.note,
                }
                for item in sorted(
                    (
                        relation for relation in state.npc_relationships
                        if relation.source_character_id == character.id
                        and relation.target_character_id in characters
                    ),
                    key=lambda relation: relation.last_updated_turn,
                    reverse=True,
                )[:6]
            ],
        }
        # Locally resolved starts do not need another intent judgment. Keep
        # the entity projection for independent directional relationship questions.
        if character.id in local_actors:
            continue
        key = "npc_" + _safe_key(character.id)
        priority = max((event["importance"] for event in known_events), default=0) * 10
        priority += max((goal.priority for goal in character.goals), default=0) * 3
        if previous_timeline:
            priority+=max(item["importance"] for item in previous_timeline)*10
        criteria = {
            "continue_routine": "继续当前日常安排，不主动改变局势",
            "advance_goal": "在现有能力和已知信息范围内推进自己的长期目标",
            "seek_information": "针对自己已知的事件进一步调查或收集信息",
            "strengthen_relationship": "尝试改善与已认识人物的关系",
            "support_faction": "在自身职责和已知信息范围内支持所属势力",
            "avoid_risk": "暂时回避风险，保护自身利益或安全",
        }
        if autonomous_action:
            criteria["execute_current_step"] = (
                "执行当前计划中已经满足前置条件、无需与其他人物互动的单一步骤。"
                "这只表示开始该步骤，不代表已经完成或取得调查结果。"
            )
        if autonomous_completion:
            if "semantic_context" in autonomous_completion:
                # An explicit abstention is preferable to guessing success.
                criteria["wait_for_evidence"] = "相关事件仅说明情况变化、尝试、失败或不确定；保持步骤进行中，等待足以证明完成的新证据。"
            for option, evidence in autonomous_completion["candidates"].items():
                criteria[option] = (
                    f"判断已知事件“{evidence['event_summary']}”是否足以证明"
                    f"当前计划步骤“{autonomous_completion['step_title']}”已经完成。"
                    "只有事件内容直接支持完成时才选择；否则选择其他倾向。"
                    + ("结合 completion_context 的起始证据和目标条件；不要把相关性、尝试或部分进展当作完成。"
                       if "semantic_context" in autonomous_completion else "")
                )
        for option, candidate in autonomous_interactions.items():
            interaction_label = (
                "围绕双方都知道的事件进行交流"
                if candidate["interaction_type"] == "conversation"
                else "就双方都知道的事件商量协作处理"
            )
            criteria[option] = (
                f"在{candidate['location_name']}与{candidate['target_name']}"
                f"{interaction_label}；共同依据是“{candidate['source_event_summary']}”。"
                "只能描述这次互动，不得虚构后续调查结果、承诺或关系变化。"
            )
        npc_metadata = {
            "entity_type": "npc",
            "entity_id": character.id,
            "entity_name": character.name,
            "decision_type": "npc_intent",
            "source_event_ids": [event["id"] for event in known_events][:8],
        }
        if autonomous_action:
            npc_metadata["autonomous_plan_action"] = autonomous_action
        if autonomous_completion:
            npc_metadata["autonomous_plan_completions"] = {
                "plan_id": autonomous_completion["plan_id"],
                "step_id": autonomous_completion["step_id"],
                "action_type": autonomous_completion["action_type"],
                "step_title": autonomous_completion["step_title"],
                "character_name": autonomous_completion["character_name"],
                "candidates": autonomous_completion["candidates"],
                "semantic_bound": "semantic_context" in autonomous_completion,
            }
        if autonomous_interactions:
            npc_metadata["autonomous_interactions"] = autonomous_interactions
        npc_items.append((
            key,
            priority,
            {
                "type": "choice",
                "instructions": (
                    f"只根据 state.entities['{entity_key}'] 中该人物自己知道的事件和目标，"
                    "判断此人当前最合理的行为倾向。不要使用其他人物的私人信息；所选倾向不是已发生的行动。"
                    "若有该人物自己的 previous_timeline_recollections，只用于推测风险及调整意图，不能证明当前事件发生或任务完成。"
                    "若选择 execute_current_step，只能表示开始所提供的当前步骤，不得虚构完成结果。"
                    "若选择 complete__ 开头的选项，必须依据该选项绑定的、人物本人知晓的新事件判断；"
                    "事件没有直接证明步骤完成时，不得选择完成。"
                    "possible_interactions 只包含双方都知晓的共同事件和同地点人物；"
                    "若选择互动，只能选择已给出的候选对象和互动类型，不得臆造双方掌握的信息。"
                ),
                "criteria": criteria,
            },
            npc_metadata,
        ))

    relationship_items = _build_npc_relationship_items(world, state, characters)

    faction_items, npc_items, relationship_items = unique_question_items(
        faction_items, npc_items, relationship_items,
    )
    faction_items.sort(key=lambda item: item[0])
    selected_factions = ordered_window(faction_items, state.day_index, MAX_FACTION_DECISIONS)
    questions.update({key: question for key, question, _ in selected_factions})
    metadata.update({key: meta for key, _, meta in selected_factions})
    remaining = max(0, MAX_DECISIONS_PER_CYCLE - len(questions))
    reserved_relationship_slots = min(
        MAX_NPC_RELATIONSHIP_DECISIONS_PER_CYCLE,
        len(relationship_items),
        remaining,
    )
    npc_capacity = max(0, remaining - reserved_relationship_slots)
    if npc_items and npc_capacity:
        npc_items.sort(key=lambda item: (-item[1], item[0]))
        autonomous_budget = 0
        for key, _, question, meta in ordered_window(npc_items, state.day_index, npc_capacity):
            if meta.get("autonomous_plan_action") or meta.get("autonomous_plan_completions"):
                if autonomous_budget >= remaining_plan_slots:
                    # StateDelta intentionally caps NPC actions at four per turn.
                    # Do not expose choices that the backend cannot apply.
                    meta.pop("autonomous_plan_action", None)
                    meta.pop("autonomous_plan_completions", None)
                    question["criteria"].pop("execute_current_step", None)
                    question["criteria"].pop("wait_for_evidence", None)
                    for option in list(question["criteria"]):
                        if option.startswith("complete__"):
                            question["criteria"].pop(option, None)
                    entity_key = "npc:" + meta["entity_id"]
                    if entity_key in entities:
                        entities[entity_key]["current_plan_step"] = None
                        entities[entity_key]["completion_evidence"] = []
                        entities[entity_key].pop("completion_context", None)
                else:
                    autonomous_budget += 1
            questions[key] = question
            metadata[key] = meta

    remaining = max(0, MAX_DECISIONS_PER_CYCLE - len(questions))
    if relationship_items and remaining:
        relationship_slots = min(
            MAX_NPC_RELATIONSHIP_DECISIONS_PER_CYCLE, remaining, len(relationship_items)
        )
        for key, _, question, meta in ordered_window(
            relationship_items, state.day_index, relationship_slots,
        ):
            questions[key] = question
            metadata[key] = meta

    payload = {
        "world": {
            "title": world.title,
            "genre": world.world_bible.genre,
            "era": world.world_bible.era,
            "tone": world.world_bible.tone,
        },
        "world_time": state.world_time,
        "day_index": state.day_index,
        "turn_index": state.turn_index,
        "entities": {
            entity_key: entities[entity_key]
            for entity_key in dict.fromkeys(
                ("faction:" if meta["entity_type"] == "faction" else "npc:") + meta["entity_id"]
                for meta in metadata.values()
            )
            if entity_key in entities
        },
        "decision_rules": [
            "所有答案只表示概率倾向，不是已经发生的事件。",
            "NPC 只能依据各自 known_events、own_goals 和本人 previous_timeline_recollections 作判断；上一时间线回忆并非当前事实。",
            "势力只能依据 member_knowledge 中成员各自掌握的信息作判断。",
            "没有足够依据时，优先选择维持现状或继续日常安排。",
        ],
    }
    while len(json.dumps(payload, ensure_ascii=False, separators=(",", ":"))) > SOCIAL_LIMITS.state_characters and questions:
        last_key = next(reversed(questions))
        removed_meta = metadata.pop(last_key)
        questions.pop(last_key)
        entity_prefix = "faction:" if removed_meta["entity_type"] == "faction" else "npc:"
        if not any(meta["entity_type"] == removed_meta["entity_type"]
                   and meta["entity_id"] == removed_meta["entity_id"] for meta in metadata.values()):
            payload["entities"].pop(entity_prefix + removed_meta["entity_id"], None)
    return payload, questions, metadata


async def propose_jev_social_simulation(
    world: WorldDefinition,
    previous_state: WorldState,
    next_state: WorldState,
    turn_index: int,
    *,
    runtime_metadata: SessionRuntimeMetadata,
    jev_client: JevDecisionPort | None = None,
    dispatcher: EventDispatcher | None = None,
) -> SocialSimulationProposal | None:
    """Generate bounded intents and record call telemetry; never accept world changes."""
    from app.services.npl3_spawn import project_world
    world=project_world(world,next_state)
    client = jev_client if jev_client is not None else JevClient()
    if not client.configured:
        record("social_port", "disabled")
        # Keep all old worlds on the legacy disabled path. Opted-in authored
        # profiles use the same one-shot dispatch and batch acceptance, without
        # creating a provider attempt, decision confidence or usage entry.
        if not oae_policies(world) and not any(c.psychology is not None for c in world.world_bible.characters):
            record("schedule", "disabled")
            return None
        if dispatcher is None:
            dispatcher = EventDispatcher(world, previous_state, next_state, turn_index)
        scheduler = RuntimeScheduler(dispatcher, next_state, turn_index, runtime_metadata)
        task = scheduler.task
        if task is None:
            return None
        evidence = scheduler.evidence_view(next_state)
        triggers = (frozenset(source.event_id for source in task.sources)
                    if task.reason == "major_event" else None)
        actions = select_local_plan_starts(world, evidence, trigger_event_ids=triggers)
        # Reserve against the original accepted state too: a filtered event
        # must not free an occupied physical-action slot.
        actions = schedule_candidates(actions, (), (), (), accepted_state=next_state).npc_actions
        consents = select_local_governance_consents(world, evidence, local_actions=actions, accepted_state=next_state)
        groups = select_local_organization_actions(world, evidence, local_actions=actions,
            local_consents=consents, trigger_event_ids=triggers, accepted_state=next_state)
        plans = propose_local_task_plans(world, evidence, trigger_event_ids=triggers)
        local_recipe = select_local_oae_recipe(world, evidence, plans)
        if local_recipe is None and task.reason != 'reviewed_governance':
            _, local_recipe = await request_oae_creative_recipe(world, evidence, plans,
                scheduler=scheduler, accepted_state=next_state, runtime_metadata=runtime_metadata,
                turn_index=turn_index)
        if local_recipe is not None:
            plans = tuple(local_recipe if p.id == local_recipe.id else p for p in plans)
        record("scheduled_candidates", "faction_action", len(groups))
        record("scheduled_candidates", "npc_action", len(actions))
        # An admitted local evaluation with no start is explicit wait: only
        # the existing evaluation watermark is accepted, not an action/event.
        return SocialSimulationProposal(
            evaluated_turn=task.turn_index, evaluated_day=next_state.day_index,
            evaluated_minute=next_state.minute_of_day, base_digest=task.base_digest,
            npc_actions=actions, faction_actions=groups, npc_interactions=consents,
            npc_plan_creations=plans, npc_recipe_admissions=(local_recipe,) if local_recipe is not None else (),
            npc_opportunity_claims=(select_local_opportunity_claims(world, next_state, evidence=evidence)
                                    if task.reason in {"daily_boundary", "both"} else ()),
        )

    # Direct legacy callers retain snapshot-based admission. The coordinator
    # supplies actual accepted occurrence eligibility for both APIs.
    if dispatcher is None:
        dispatcher = EventDispatcher(world, previous_state, next_state, turn_index)
    scheduler = RuntimeScheduler(dispatcher, next_state, turn_index, runtime_metadata)
    task = scheduler.task
    if task is None:
        return None

    evidence = scheduler.evidence_view(next_state)
    triggers = (frozenset(source.event_id for source in task.sources)
                if task.reason == "major_event" else None)
    local_actions = schedule_candidates(
        select_local_plan_starts(world, evidence, trigger_event_ids=triggers), (), (), (), accepted_state=next_state,
    ).npc_actions
    local_plans = propose_local_task_plans(world, evidence, trigger_event_ids=triggers)
    local_consents = select_local_governance_consents(world, evidence, local_actions=local_actions, accepted_state=next_state)
    local_groups = select_local_organization_actions(world, evidence, local_actions=local_actions,
        local_consents=local_consents, trigger_event_ids=triggers, accepted_state=next_state)
    state, _ = migrate_world_state(world, evidence)
    payload, questions, metadata = build_social_decision_batch(world, state, local_actions=local_actions, trigger_event_ids=triggers)
    local_recipe = select_local_oae_recipe(world, state, local_plans)
    creative_slot = False
    if local_recipe is None and task.reason != 'reviewed_governance':
        creative_slot, local_recipe = await request_oae_creative_recipe(world, state, local_plans,
            scheduler=scheduler, accepted_state=next_state, runtime_metadata=runtime_metadata,
            turn_index=turn_index)
    local_recipe_admissions = (local_recipe,) if local_recipe is not None else ()
    if local_recipe is not None:
        local_plans = tuple(local_recipe if p.id == local_recipe.id else p for p in local_plans)
    recipe_candidate = None if local_recipe is not None or creative_slot else add_npc_recipe_question(
        world, state, local_plans, payload, questions, metadata,
        max_questions=SOCIAL_LIMITS.questions,
        max_state_characters=SOCIAL_LIMITS.state_characters,
    )
    evaluation = {
        "evaluated_turn": task.turn_index,
        "evaluated_day": state.day_index,
        "evaluated_minute": state.minute_of_day,
        "base_digest": task.base_digest,
        "npc_opportunity_claims": (select_local_opportunity_claims(world, next_state, evidence=evidence)
                                   if task.reason in {"daily_boundary", "both"} else ()),
    }
    if task.reason == 'reviewed_governance' or creative_slot:
        # An exact reviewed local opportunity is not a reason to wake JEV.
        return SocialSimulationProposal(**evaluation, npc_actions=local_actions,
            faction_actions=local_groups, npc_interactions=local_consents,
            npc_plan_creations=local_plans, npc_recipe_admissions=local_recipe_admissions)
    if not questions:
        scheduler.admit_batch(next_state, payload, questions, metadata, budget_allowed=False)
        record("scheduled_candidates", "npc_action", len(local_actions))
        return SocialSimulationProposal(**evaluation, npc_actions=local_actions, faction_actions=local_groups, npc_interactions=local_consents, npc_plan_creations=local_plans, npc_recipe_admissions=local_recipe_admissions)

    runtime = runtime_metadata
    budget_decision = check_runtime_budget(
        runtime.budget,
        "jev",
        json.dumps({"state": payload, "questions": questions}, ensure_ascii=False, separators=(",", ":")),
        64 + len(questions) * 32 + (NPC_RECIPE_OUTPUT_TOKENS if recipe_candidate else 0),
        reserve_story_budget=True, purpose="social_simulation",
    )
    admission = scheduler.admit_batch(
        next_state, payload, questions, metadata, budget_allowed=budget_decision.allowed,
    )
    if admission.reason == "budget_denied":
        return SocialSimulationProposal(
            **evaluation, npc_actions=local_actions, faction_actions=local_groups, npc_interactions=local_consents, npc_plan_creations=local_plans, npc_recipe_admissions=local_recipe_admissions,
            warnings=("预算保护已跳过本轮 JEV 后台社会模拟，优先保留预算用于玩家剧情。",)
        )
    if not admission.allowed:
        return SocialSimulationProposal(
            **{**evaluation, "npc_opportunity_claims": ()}, warnings=("后台社会任务未通过本回合调度上限或来源校验，已跳过。",)
        )

    record("social_port", "attempted", 1)
    try:
        result = await client.evaluate(payload, questions)
    except Exception as error:
        from app.services.model_attempts import AttemptAdmissionError
        if isinstance(error, AttemptAdmissionError):
            record("social_port", "budget_denied")
            return None
        record_port_error("social_port", error)
        append_runtime_usage(
            runtime,
            turn_index=turn_index,
            provider="jev",
            task_type="social_simulation",
            model=client.model,
            usage=getattr(error, "eden_attempt_usage", None),
            estimated_cost_usd=budget_decision.estimated_cost_usd,
        )
        logger.warning("JEV social simulation skipped (%s)", type(error).__name__)
        return SocialSimulationProposal(
            **evaluation, npc_actions=local_actions, faction_actions=local_groups, npc_interactions=local_consents, npc_plan_creations=local_plans, npc_recipe_admissions=local_recipe_admissions,
            warnings=("JEV 背景决策暂不可用，本回合剧情和存档不受影响。",)
        )

    record("social_port", "received")
    append_runtime_usage(
        runtime,
        turn_index=turn_index,
        provider="jev",
        task_type="social_simulation",
        model=result.model,
        usage=result.usage,
        estimated_cost_usd=budget_decision.estimated_cost_usd,
    )

    recipe_admissions = local_recipe_admissions
    if recipe_candidate is not None:
        proposed_plan = resolve_npc_recipe_plan(world, state, recipe_candidate, result)
        record("recipe_port", "admitted" if proposed_plan is not None else "rejected")
        if proposed_plan is not None:
            local_plans = tuple(proposed_plan if p.id == proposed_plan.id else p for p in local_plans)
            recipe_admissions = (proposed_plan,)
    decisions: list[SimulationDecisionRecord] = []
    autonomous_actions: list[NPCActionProposal] = list(local_actions)
    autonomous_interactions: list[NPCInteractionProposal] = list(local_consents)
    autonomous_faction_actions: list[FactionActionProposal] = list(local_groups)
    npc_relationship_changes: list[NPCRelationshipChangeProposal] = []
    simulation_warnings: list[str] = []
    for key, meta in metadata.items():
        if meta.get("decision_type") == "npc_recipe":
            continue
        raw_answer = result.answers.get(key, {})
        selected, confidence, probabilities = read_choice_answer(raw_answer)
        allowed_options = questions.get(key, {}).get("criteria", {})
        if selected is None or selected not in allowed_options:
            continue
        # The provider may legally return all 2–20 option probabilities (the
        # relationship question alone has ten). WorldState retains at most
        # eight. Keep the selected option if reported, then the strongest
        # remaining admitted options, with deterministic tie-breaking. Never
        # renormalize or invent confidence, and never store unasked options.
        admitted_probabilities = {key: value for key, value in probabilities.items()
                                  if key in allowed_options}
        probability_keys = sorted(admitted_probabilities,
            key=lambda key: (key != selected, -admitted_probabilities[key], key))[:8]
        probabilities = {key: admitted_probabilities[key] for key in probability_keys}
        entity_id = meta["entity_id"]
        decision_id = f"jev-{turn_index}-{meta['entity_type']}-{_safe_key(entity_id)}"
        if meta["decision_type"] == "npc_relationship":
            decision_id = (
                f"jev-{turn_index}-npc-rel-{_safe_key(entity_id)[:12]}-"
                f"{_safe_key(meta['relationship_target_id'])[:12]}-"
                f"{_safe_key(meta['relationship_event_id'])[:12]}"
            )
        decisions.append(SimulationDecisionRecord(
            id=decision_id[:96],
            entity_type=meta["entity_type"],
            entity_id=entity_id,
            decision_type=meta["decision_type"],
            selected_option=selected[:64],
            confidence=confidence,
            probabilities=probabilities,
            source_event_ids=meta["source_event_ids"],
            evaluated_day=state.day_index,
            evaluated_turn=turn_index,
        ))

        if (
            meta["decision_type"] == "npc_relationship"
            and meta.get("relationship_target_id")
            and meta.get("relationship_event_id")
            and selected in {
                "familiarity_increase",
                "affinity_increase", "affinity_decrease",
                "trust_increase", "trust_decrease",
                "respect_increase", "respect_decrease",
                "tension_increase", "tension_decrease",
                "unchanged",
            }
            and confidence >= MIN_NPC_RELATIONSHIP_CONFIDENCE
            and len(npc_relationship_changes) < SOCIAL_LIMITS.relationship_changes
        ):
            npc_relationship_changes.append(NPCRelationshipChangeProposal(
                source_character_id=entity_id,
                target_character_id=meta["relationship_target_id"],
                change=selected,
                source_event_id=meta["relationship_event_id"],
            ))

        faction_action = meta.get("autonomous_action")
        if (
            meta["entity_type"] == "faction"
            and selected in {"mobilization", "internal_reform"}
            and faction_action
            and selected in faction_action.get("permitted_operations", ("mobilization", "internal_reform"))
            and len(autonomous_faction_actions) < MAX_AUTONOMOUS_FACTION_ACTIONS_PER_CYCLE
            and confidence >= MIN_FACTION_ACTION_CONFIDENCE
        ):
            action_type = selected
            if action_type == "mobilization":
                summary = (
                    f"{faction_action['faction_name']}在{faction_action['actor_name']}的倡议下，"
                    "开始动员成员并加强内部准备。"
                )
                influence_delta, cohesion_delta = 1, 1
            else:
                summary = (
                    f"{faction_action['faction_name']}在{faction_action['actor_name']}的倡议下，"
                    "开始调整内部制度与分工。"
                )
                influence_delta, cohesion_delta = 0, 2
            autonomous_faction_actions.append(FactionActionProposal(
                id=f"jev-{_safe_key(entity_id)}-{turn_index}"[:64],
                faction_id=entity_id,
                action_type=action_type,
                actor_character_ids=[faction_action["actor_character_id"]],
                summary=summary,
                source_event_id=faction_action["source_event_id"],
                influence_delta=influence_delta,
                cohesion_delta=cohesion_delta,
            ))

        if (
            meta["entity_type"] == "faction"
            and faction_action
            and selected in faction_action.get("candidates", {})
            and len(autonomous_faction_actions) < MAX_AUTONOMOUS_FACTION_ACTIONS_PER_CYCLE
            and confidence >= MIN_FACTION_ACTION_CONFIDENCE
        ):
            candidate = faction_action["candidates"][selected]
            autonomous_faction_actions.append(FactionActionProposal(
                id=f"jev-{_safe_key(entity_id)}-{turn_index}"[:64],
                faction_id=entity_id,
                target_faction_id=candidate["target_faction_id"],
                action_type=candidate["action_type"],
                actor_character_ids=[faction_action["actor_character_id"]],
                target_character_ids=candidate["target_character_ids"],
                summary=candidate["summary"],
                source_event_id=faction_action["source_event_id"],
                influence_delta=candidate.get("influence_delta", 0),
                cohesion_delta=candidate.get("cohesion_delta", 0),
                resource_deltas=candidate.get("resource_deltas", {}),
                target_resource_deltas=candidate.get("target_resource_deltas", {}),
                relation_delta=candidate.get("relation_delta", 0),
            ))

        interaction_candidates = meta.get("autonomous_interactions")
        if (
            meta["entity_type"] == "npc"
            and interaction_candidates
            and selected in interaction_candidates
            and len(autonomous_interactions) < MAX_AUTONOMOUS_NPC_INTERACTIONS_PER_CYCLE
            and confidence >= MIN_AUTONOMOUS_ACTION_CONFIDENCE
        ):
            candidate = interaction_candidates[selected]
            interaction_type = candidate["interaction_type"]
            if interaction_type == "conversation":
                summary = (
                    f"{meta['entity_name']}与{candidate['target_name']}在"
                    f"{candidate['location_name']}围绕双方共同知晓的事件"
                    f"“{candidate['source_event_summary']}”进行了交流。"
                )
            else:
                summary = (
                    f"{meta['entity_name']}与{candidate['target_name']}在"
                    f"{candidate['location_name']}就双方共同知晓的事件"
                    f"“{candidate['source_event_summary']}”商量协作处理。"
                )
            autonomous_interactions.append(NPCInteractionProposal(
                id=f"jev-{_safe_key(entity_id)}-{_safe_key(candidate['target_character_id'])}-{turn_index}"[:64],
                actor_character_id=entity_id,
                target_character_id=candidate["target_character_id"],
                location_id=candidate["location_id"],
                interaction_type=interaction_type,
                summary=summary[:500],
                caused_by_event_ids=[candidate["source_event_id"]],
                importance=2,
            ))

        completion = meta.get("autonomous_plan_completions")
        if (
            meta["entity_type"] == "npc"
            and completion
            and selected in completion.get("candidates", {})
            and len(autonomous_actions) < MAX_AUTONOMOUS_NPC_ACTIONS_PER_CYCLE
            and confidence >= MIN_AUTONOMOUS_COMPLETION_CONFIDENCE
            and (not completion.get("semantic_bound") or _valid_semantic_confidence(raw_answer, selected))
        ):
            evidence = completion["candidates"][selected]
            autonomous_actions.append(NPCActionProposal(
                id=(
                    f"jev-complete-{_safe_key(entity_id)}-"
                    f"{_safe_key(completion['step_id'])}-{turn_index}"
                )[:64],
                character_id=entity_id,
                plan_id=completion["plan_id"],
                step_id=completion["step_id"],
                action_type=completion["action_type"],
                status="completed",
                progress=100,
                summary=(
                    f"{completion['character_name']}依据其知晓的新事件"
                    f"“{evidence['event_summary']}”，完成了计划步骤"
                    f"“{completion['step_title']}”。"
                )[:500],
                source_event_id=evidence["event_id"],
            ))

        action = meta.get("autonomous_plan_action")
        if (
            meta["entity_type"] == "npc"
            and selected == "execute_current_step"
            and action
            and len(autonomous_actions) < MAX_AUTONOMOUS_NPC_ACTIONS_PER_CYCLE
            and confidence >= MIN_AUTONOMOUS_ACTION_CONFIDENCE
        ):
            action_id = (
                f"jev-{_safe_key(entity_id)}-{_safe_key(action['plan_id'])}-"
                f"{_safe_key(action['step_id'])}"
            )[:64]
            autonomous_actions.append(NPCActionProposal(
                id=action_id,
                character_id=entity_id,
                plan_id=action["plan_id"],
                step_id=action["step_id"],
                action_type=action["action_type"],
                status="in_progress",
                progress=0,
                summary=action["summary"],
                source_event_id=action["source_event_id"],
                travel_minutes=action["travel_minutes"],
            ))

    scheduled = schedule_candidates(
        autonomous_actions, autonomous_faction_actions, autonomous_interactions,
        npc_relationship_changes, accepted_state=next_state,
    )

    record("scheduled_candidates", "npc_action", len(scheduled.npc_actions))
    record("scheduled_candidates", "faction_action", len(scheduled.faction_actions))
    record("scheduled_candidates", "npc_interaction", len(scheduled.interactions))
    record("scheduled_candidates", "npc_relationship", len(scheduled.relationships))
    return SocialSimulationProposal(
        **evaluation,
        decisions=tuple(decisions),
        npc_actions=scheduled.npc_actions,
        npc_plan_creations=local_plans,
        npc_recipe_admissions=recipe_admissions,
        faction_actions=scheduled.faction_actions,
        npc_interactions=scheduled.interactions,
        npc_relationship_changes=scheduled.relationships,
        warnings=tuple(simulation_warnings),
    )
