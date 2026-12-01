from __future__ import annotations

from app.compat.legacy_entities import build_legacy_entity_catalog
from app.domain.entities import EntityRef
from app.domain.relationships import Relationship, RelationshipCatalog
from app.schemas import WorldDefinition, WorldState


_NPC_RELATIONSHIP_DIMENSIONS = (
    ("familiarity", 0, 100),
    ("affinity", -100, 100),
    ("trust", -100, 100),
    ("respect", -100, 100),
    ("tension", 0, 100),
)


def build_legacy_relationship_catalog(
    world: WorldDefinition,
    state: WorldState,
) -> RelationshipCatalog:
    """Project legacy player, NPC, and faction relations without changing either source.

    The legacy player score has no explicit semantic dimension, so it remains
    'legacy_player_relation_score' rather than being silently relabelled as trust
    or affinity. NPC dimensions remain separate directed relationships; faction
    relations remain symmetric.
    """
    entities = build_legacy_entity_catalog(world)
    protagonist_id = next(
        (
            character.id
            for character in world.world_bible.characters
            if character.name == world.protagonist_name
        ),
        None,
    )
    if state.relationships and not protagonist_id:
        raise ValueError(
            "cannot project legacy player relationships without a protagonist entity"
        )

    relationships: list[Relationship] = []
    protagonist_ref = (
        EntityRef(kind="character", id=protagonist_id) if protagonist_id else None
    )

    for record in state.relationships:
        assert protagonist_ref is not None
        relationships.append(
            Relationship(
                source_ref=protagonist_ref,
                target_ref=EntityRef(kind="character", id=record.character_id),
                relationship_type="legacy_player_relation_score",
                directionality="directed",
                strength=record.score,
                minimum_strength=-100,
                maximum_strength=100,
                label=record.label,
                note=record.note,
                evidence_event_ids=list(record.evidence_event_ids),
                last_updated_turn=record.last_updated_turn,
            )
        )

    for record in state.npc_relationships:
        source_ref = EntityRef(kind="character", id=record.source_character_id)
        target_ref = EntityRef(kind="character", id=record.target_character_id)
        for dimension, minimum, maximum in _NPC_RELATIONSHIP_DIMENSIONS:
            evidence = [record.last_event_id] if record.last_event_id else []
            relationships.append(
                Relationship(
                    source_ref=source_ref,
                    target_ref=target_ref,
                    relationship_type=dimension,
                    directionality="directed",
                    strength=getattr(record, dimension),
                    minimum_strength=minimum,
                    maximum_strength=maximum,
                    note=record.note,
                    evidence_event_ids=evidence,
                    last_updated_turn=record.last_updated_turn,
                )
            )

    for record in state.faction_relations:
        first = EntityRef(kind="faction", id=record.faction_a_id)
        second = EntityRef(kind="faction", id=record.faction_b_id)
        source_ref, target_ref = sorted(
            (first, second), key=lambda ref: ref.storage_key
        )
        relationships.append(
            Relationship(
                source_ref=source_ref,
                target_ref=target_ref,
                relationship_type="faction_stance",
                directionality="undirected",
                strength=record.score,
                minimum_strength=-100,
                maximum_strength=100,
                label=record.label,
                evidence_event_ids=(
                    [record.last_event_id] if record.last_event_id else []
                ),
                last_updated_turn=record.last_updated_turn,
            )
        )

    return RelationshipCatalog(
        relationships=relationships
    ).validate_entity_references(entities)
