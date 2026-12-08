"""Invocation-local dispatch for the existing background social consumer.

The coordinator supplies the authoritative post-primary snapshot, never a
StateDelta or model draft. A dispatch describes a candidate task, not a fact.
No persistent queue, recurring worker, mutation, or recursive dispatch.
"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from typing import Literal

from app.schemas import WorldDefinition, WorldState
from app.services.state_transition import MAX_WORLD_EVENTS, social_proposal_base_digest
from app.services.runtime_policy import SOCIAL_LIMITS
from app.services.routing_telemetry import record
from app.services.actor_evidence import plan_trigger_matches


@dataclass(frozen=True)
class AcceptedEventSource:
    event_id: str
    event_json: str
    known_by: tuple[str, ...]
    participants: tuple[str, ...]


@dataclass(frozen=True)
class SocialDispatchTask:
    kind: Literal["social_simulation"]
    turn_index: int
    reason: Literal["major_event", "daily_boundary", "both", "reviewed_governance"]
    sources: tuple[AcceptedEventSource, ...]
    base_digest: str


def _social_audience(world: WorldDefinition, state: WorldState) -> set[str]:
    """Match current consumer eligibility without granting knowledge."""
    characters = {character.id: character for character in world.world_bible.characters}
    audience = {
        character.id for character in characters.values()
        if character.simulation_tier == "supporting"
        and character.name != world.protagonist_name
    }
    from app.services.oae_organization import policies, organization_roster
    configured = policies(world)
    factions = {faction.id: faction for faction in world.world_bible.factions}
    for faction_state in state.faction_states:
        faction = factions.get(faction_state.faction_id)
        if faction is None:
            continue
        members = [key for key in faction_state.member_character_ids if key in characters]
        if faction.id in configured:
            _, offices = organization_roster(world, state, faction.id)
            audience.update(key for key in members if key in offices
                            and characters[key].name != world.protagonist_name
                            and characters[key].simulation_tier != 'background')
            continue
        leader = next((key for key in members
                       if faction.leader.strip() in {key, characters[key].name}), None)
        if leader:
            members = [leader, *[key for key in members if key != leader]]
        audience.update(members[:2])
    return audience


class EventDispatcher:
    """One bounded claim for one accepted primary snapshot.

    Capture at the real social entry, claim against the same candidate before
    building a provider batch. A new invocation owns a new dispatcher; the
    accepted evaluation watermark prevents re-dispatch of a completed turn.
    """

    def __init__(self, world: WorldDefinition, previous: WorldState,
                 accepted: WorldState, turn_index: int, *,
                 accepted_event_ids: frozenset[str] | None = None):
        self._claimed = False
        self._task: SocialDispatchTask | None = None
        self._invalid_event_ids: frozenset[str] = frozenset()
        if (accepted.turn_index != turn_index or previous.turn_index >= turn_index
                or accepted.last_jev_evaluation_turn >= turn_index
                or len(previous.events) > MAX_WORLD_EVENTS
                or len(accepted.events) > MAX_WORLD_EVENTS):
            record("dispatch", "invalid_snapshot")
            return
        prior = {event.id: event for event in previous.events}
        prior_counts = Counter(event.id for event in previous.events)
        counts = Counter(event.id for event in accepted.events)
        if any(count != 1 for count in prior_counts.values()):
            record("dispatch", "invalid_snapshot")
            return
        invalid = set()
        sources = []
        audience = _social_audience(world, accepted)
        # Only an opted-in core's own active plan evidence can independently
        # trigger the existing major-event dispatch. Other core events remain
        # outside the background audience (legacy faction policy unchanged).
        core_ids = {c.id for c in world.world_bible.characters
                    if c.simulation_tier == "core" and c.psychology is not None
                    and c.name != world.protagonist_name}
        core_sources = [(p.character_id, step.last_event_id or p.last_event_id)
                        for p in accepted.npc_plans if p.character_id in core_ids and p.status == "active"
                        for step in p.steps if step.id == p.current_step_id and step.status == "pending"]
        clock = (accepted.day_index, accepted.minute_of_day)
        for event in accepted.events:
            if (not event.id or counts[event.id] != 1
                    or event.turn_index > turn_index
                    or (event.day_index, event.minute_of_day) > clock):
                invalid.add(event.id)
                continue
            historical = prior.get(event.id)
            if historical is not None:
                # Pruning may legitimately remove historical causal edges; never
                # treat a retained historical record as a new trigger.
                old = historical.model_copy(deep=True)
                old.sync_legacy_event_refs(legacy_only=previous.schema_version < 13)
                old.caused_by_event_ids = [key for key in old.caused_by_event_ids if key in counts]
                current = event.model_copy(deep=True)
                current.sync_legacy_event_refs(legacy_only=accepted.schema_version < 13)
                if event.turn_index == turn_index or current != old:
                    invalid.add(event.id)
                continue
            if event.turn_index != turn_index:
                # Existing legacy direct bridge callers can supply historical
                # evidence in the accepted snapshot. It is never a new trigger.
                continue
            if accepted_event_ids is not None and event.id not in accepted_event_ids:
                invalid.add(event.id)
                continue
            if event.importance >= SOCIAL_LIMITS.major_importance and (
                audience.intersection(event.known_by_character_ids)
                or any(plan_trigger_matches(event, actor_id, source_id)
                       for actor_id, source_id in core_sources)
            ):
                sources.append(AcceptedEventSource(
                    event.id, event.model_dump_json(),
                    tuple(event.known_by_character_ids),
                    tuple(event.participant_character_ids),
                ))
        self._invalid_event_ids = frozenset(invalid)
        daily = (accepted.day_index > previous.day_index
                 and accepted.last_jev_evaluation_day < accepted.day_index)
        major = bool(sources) and (
            accepted.last_jev_evaluation_turn == 0
            or turn_index - accepted.last_jev_evaluation_turn >= SOCIAL_LIMITS.major_cooldown_turns
        )
        from app.services.oae_local_decision import local_governance_due
        governance = local_governance_due(world, accepted)
        if daily or major or governance:
            reason = ("both" if daily and major else "daily_boundary" if daily else
                      "reviewed_governance" if governance else "major_event")
            self._task = SocialDispatchTask(
                "social_simulation", turn_index, reason,
                tuple(sources) if major else (), social_proposal_base_digest(accepted),
            )
            record("dispatch", reason, len(self._task.sources))
        else:
            record("dispatch", "cooldown" if sources else "no_relevant_event")

    def claim(self, accepted: WorldState) -> SocialDispatchTask | None:
        """Consume once, including a stale claim; never retry in this invocation."""
        if self._claimed:
            record("claim", "duplicate_claim")
            return None
        self._claimed = True
        task = self._task
        if task is None or task.base_digest != social_proposal_base_digest(accepted):
            record("claim", "not_due_or_stale")
            return None
        record("claim", "claimed", len(task.sources))
        return task

    def evidence_view(self, accepted: WorldState, task: SocialDispatchTask) -> WorldState:
        """Detached input for the existing batch; no expansion of known-by lists."""
        if task is not self._task or not self._claimed or (
            task.base_digest != social_proposal_base_digest(accepted)
        ):
            raise ValueError("stale social dispatch snapshot")
        state = accepted.model_copy(deep=True)
        state.events = [event for event in state.events if event.id not in self._invalid_event_ids]
        return state
