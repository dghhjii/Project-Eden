"""F7-E01-A: read-side semantics of retained accepted records, never a fact writer.

The historical ledger is not an invocation receipt store. Typed actor/target
metadata is carried only as recorded v13 identity, not a claim of success.
"""
from collections import Counter
from dataclasses import dataclass

from app.schemas import WorldDefinition, WorldState
from app.services.external_resource_grant import verified_event_ids as verified_grants, event_allowed as grant_event_allowed
from app.services.actor_evidence import eligible_retained_events
from app.services.shared_opportunity_evidence import shared_claim_evidence, shared_event_allowed


@dataclass(frozen=True)
class CausalLink:
    source_event_id: str
    joint_known_by_character_ids: tuple[str, ...]


@dataclass(frozen=True)
class RetainedEventSemantics:
    event_id: str
    event_type: str
    turn_index: int
    day_index: int
    minute_of_day: int
    participant_character_ids: tuple[str, ...]
    known_by_character_ids: tuple[str, ...]
    location_id: str | None
    recorded_actor_key: str | None
    recorded_target_keys: tuple[str, ...]
    recorded_source_action_id: str | None
    causal_links: tuple[CausalLink, ...]


def retained_event_semantics(world: WorldDefinition, state: WorldState) -> tuple[RetainedEventSemantics, ...]:
    """Pure bounded view; unknown/missing/invalid links are omitted, not guessed."""
    bible = world.world_bible
    counts = Counter((kind, item.id)
                     for kind, items in (("character", bible.characters), ("faction", bible.factions),
                                         ("location", bible.locations))
                     for item in items if item.id)
    counts.update((item.ref.kind, item.ref.id) for item in bible.entities)
    known_characters = {key for (kind, key), n in counts.items() if kind == "character" and n == 1}
    known_locations = {key for (kind, key), n in counts.items() if kind == "location" and n == 1}
    verified, _ = shared_claim_evidence(world, state)
    grants = verified_grants(world, state)
    retained = tuple(e for e in eligible_retained_events(state) if shared_event_allowed(world, e, verified)
                     and grant_event_allowed(world, e, grants))
    by_id = {e.id: e for e in retained}
    positions = {e.id: i for i, e in enumerate(retained)}

    def character_ids(ids):
        return tuple(sorted(set(ids) & known_characters))

    def known_ref(ref):
        return ref is not None and counts[(ref.kind, ref.id)] == 1

    rows = []
    for event in retained:
        participants = character_ids(event.participant_character_ids)
        audience = character_ids(event.known_by_character_ids)
        links = []
        for source_id in dict.fromkeys(event.caused_by_event_ids):
            source = by_id.get(source_id)
            if (source is None
                    or (source.turn_index, positions[source.id]) >= (event.turn_index, positions[event.id])
                    or (source.day_index, source.minute_of_day) > (event.day_index, event.minute_of_day)
                    or not set(participants).intersection(character_ids(source.known_by_character_ids))):
                continue
            links.append(CausalLink(source.id, tuple(sorted(
                set(audience).intersection(character_ids(source.known_by_character_ids))
            ))))
        actor_key = None
        targets = ()
        action_id = None
        actor = event.actor_ref
        expected_kind = ("faction" if event.event_type == "faction_action" else "character"
                         if event.event_type in {"npc_action", "npc_interaction", "npc_arrival",
                                                 "npc_schedule", "rule_action"} else None)
        if (state.schema_version >= 13 and expected_kind and known_ref(actor)
                and actor.kind == expected_kind
                and (actor.kind != "character" or actor.id in participants)):
            actor_key = actor.storage_key
            targets = tuple(sorted({ref.storage_key for ref in event.target_refs if known_ref(ref)}))
            action_id = event.source_action_id or None
        rows.append(RetainedEventSemantics(
            event.id, event.event_type, event.turn_index, event.day_index, event.minute_of_day,
            participants, audience, event.location_id if event.location_id in known_locations else None,
            actor_key, targets, action_id, tuple(links),
        ))
    return tuple(rows)
