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


def actor_evidence(state: WorldState, actor_id: str) -> ActorEvidence:
    """Detached actor-specific evidence and bounded subjective recollections."""
    events = actor_known_events(state, actor_id)
    sources = {e.id: e for e in events}
    counts = Counter(m.id for m in state.npc_memories)
    memories = [m for m in state.npc_memories
                if m.character_id == actor_id and m.id and counts[m.id] == 1
                and m.source_event_id in sources
                and sources[m.source_event_id].turn_index <= m.turn_index <= state.turn_index]
    memories.sort(key=lambda m: (-m.importance, -m.turn_index, m.id))
    return ActorEvidence(actor_id, tuple(e.model_copy(deep=True) for e in events),
                         tuple(m.model_copy(deep=True) for m in memories[:12]))
