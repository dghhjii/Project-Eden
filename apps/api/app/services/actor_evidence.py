"""Read-side F6 evidence eligibility, not a second fact or belief ledger.

Existing accepted event/knowledge lists remain authoritative. Memories are
owner-specific recollections, not verified propositions or new knowledge.
"""
from collections import Counter
from dataclasses import dataclass

from app.schemas import NPCMemoryRecord, WorldEventRecord, WorldState


@dataclass(frozen=True)
class ActorEvidence:
    actor_id: str
    events: tuple[WorldEventRecord, ...]
    recollections: tuple[NPCMemoryRecord, ...]
    previous_timeline: tuple[dict, ...] = ()


def eligible_retained_events(state: WorldState) -> tuple[WorldEventRecord, ...]:
    """Read existing records, excluding duplicate identities and future clocks."""
    counts = Counter(event.id for event in state.events)
    now = (state.day_index, state.minute_of_day)
    return tuple(e for e in state.events if e.id and counts[e.id] == 1
                 and e.turn_index <= state.turn_index
                 and (e.day_index, e.minute_of_day) <= now)


def actor_known_events(state: WorldState, actor_id: str) -> tuple[WorldEventRecord, ...]:
    """Internal read-only view; do not mutate returned source records."""
    if not actor_id:
        return ()
    return tuple(e for e in eligible_retained_events(state)
                 if actor_id in e.known_by_character_ids)


def eligible_recollections(state: WorldState, owners: set[str]) -> tuple[NPCMemoryRecord, ...]:
    """Filter once over existing bounded memory/event lists, before truncation."""
    sources = {e.id: e for e in eligible_retained_events(state)}
    counts = Counter(m.id for m in state.npc_memories)
    memories = [m for m in state.npc_memories
                if m.character_id in owners and m.character_id and m.id and counts[m.id] == 1
                and m.source_event_id in sources
                and m.character_id in sources[m.source_event_id].known_by_character_ids
                and sources[m.source_event_id].turn_index <= m.turn_index <= state.turn_index]
    memories.sort(key=lambda m: (-m.importance, -m.turn_index, m.id))
    return tuple(memories)


def actor_evidence(state: WorldState, actor_id: str) -> ActorEvidence:
    """Detached actor-specific evidence and bounded subjective recollections."""
    from app.services.npl3_loop_memory import private_recollections
    return ActorEvidence(actor_id,
                         tuple(e.model_copy(deep=True) for e in actor_known_events(state, actor_id)),
                         tuple(m.model_copy(deep=True) for m in eligible_recollections(state, {actor_id})[:12]),
                         tuple(private_recollections(state,actor_id)))


def plan_trigger_matches(event: WorldEventRecord, actor_id: str, source_id: str) -> bool:
    """Exact plan evidence or its direct accepted causal successor, known to owner."""
    return bool(source_id and actor_id in event.known_by_character_ids
                and (event.id == source_id or source_id in event.caused_by_event_ids))


def fresh_plan_evidence(event: WorldEventRecord, anchor: WorldEventRecord | None,
                        actor_id: str, updated_turn: int) -> bool:
    """Require a newer, directly linked known occurrence, not stale or unrelated evidence.

    Callers independently resolve trusted retained records and clock eligibility.
    Causal relevance is not by itself proof of semantic success.
    """
    return bool(anchor is not None and actor_id in anchor.known_by_character_ids
                and anchor.turn_index <= updated_turn < event.turn_index
                and event.id != anchor.id and anchor.id in event.caused_by_event_ids
                and actor_id in event.known_by_character_ids
                and (anchor.day_index, anchor.minute_of_day) <= (event.day_index, event.minute_of_day))
