import pytest
from pydantic import ValidationError

from app.domain.entities import EntityCatalog, EntityDefinition, EntityRef
from app.domain.relationships import Relationship, RelationshipCatalog


def make_entities() -> EntityCatalog:
    return EntityCatalog(definitions=[
        EntityDefinition(ref=EntityRef(kind="character", id="pilot"), name="飞行员"),
        EntityDefinition(ref=EntityRef(kind="device", id="reactor"), name="聚变反应堆"),
        EntityDefinition(ref=EntityRef(kind="faction", id="guild-a"), name="公会甲"),
        EntityDefinition(ref=EntityRef(kind="faction", id="guild-b"), name="公会乙"),
        EntityDefinition(ref=EntityRef(kind="item", id="moon-key"), name="月钥"),
    ])


def test_relationship_supports_arbitrary_entity_kinds_and_explicit_directionality() -> None:
    character = EntityRef(kind="character", id="pilot")
    device = EntityRef(kind="device", id="reactor")
    item = EntityRef(kind="item", id="moon-key")

    directed = Relationship(
        source_ref=character,
        target_ref=device,
        relationship_type="operator_access",
        directionality="directed",
        strength=1,
        minimum_strength=0,
        maximum_strength=1,
    )
    possession = Relationship(
        source_ref=character,
        target_ref=item,
        relationship_type="ownership",
        directionality="directed",
        strength=1,
        minimum_strength=0,
        maximum_strength=1,
    )
    assert directed.relationship_type != possession.relationship_type
    assert directed.directionality == "directed"


def test_undirected_relationship_requires_canonical_entity_order() -> None:
    first = EntityRef(kind="faction", id="guild-a")
    second = EntityRef(kind="faction", id="guild-b")

    relationship = Relationship(
        source_ref=first,
        target_ref=second,
        relationship_type="faction_stance",
        directionality="undirected",
    )
    assert relationship.identity_key == (
        "undirected:faction:guild-a:faction_stance:faction:guild-b"
    )

    with pytest.raises(ValidationError):
        Relationship(
            source_ref=second,
            target_ref=first,
            relationship_type="faction_stance",
            directionality="undirected",
        )


def test_relationship_validates_identity_scale_and_evidence() -> None:
    character = EntityRef(kind="character", id="pilot")
    device = EntityRef(kind="device", id="reactor")

    with pytest.raises(ValidationError):
        Relationship(
            source_ref=character,
            target_ref=character,
            relationship_type="trust",
        )
    with pytest.raises(ValidationError):
        Relationship(
            source_ref=character,
            target_ref=device,
            relationship_type="Trust",
        )
    with pytest.raises(ValidationError):
        Relationship(
            source_ref=character,
            target_ref=device,
            relationship_type="trust",
            strength=101,
            minimum_strength=-100,
            maximum_strength=100,
        )
    with pytest.raises(ValidationError):
        Relationship(
            source_ref=character,
            target_ref=device,
            relationship_type="trust",
            evidence_event_ids=["event-1", "event-1"],
        )


def test_relationship_catalog_rejects_duplicate_and_unknown_references() -> None:
    first = EntityRef(kind="faction", id="guild-a")
    second = EntityRef(kind="faction", id="guild-b")
    relation = Relationship(
        source_ref=first,
        target_ref=second,
        relationship_type="faction_stance",
        directionality="undirected",
    )

    with pytest.raises(ValidationError):
        RelationshipCatalog(relationships=[relation, relation.model_copy(deep=True)])

    unknown = Relationship(
        source_ref=EntityRef(kind="character", id="missing"),
        target_ref=EntityRef(kind="device", id="reactor"),
        relationship_type="controls",
    )
    with pytest.raises(ValueError, match="unknown source entity"):
        RelationshipCatalog(relationships=[unknown]).validate_entity_references(
            make_entities()
        )


@pytest.mark.parametrize(
    ("source_kind", "target_kind", "relationship_type"),
    [
        ("character", "artifact", "attunement"),
        ("crew_member", "starship", "command_access"),
        ("employee", "office", "building_access"),
        ("student", "club", "membership"),
        ("survivor", "shelter", "occupancy"),
    ],
)
def test_relationship_contract_is_genre_neutral(
    source_kind: str, target_kind: str, relationship_type: str
) -> None:
    relationship = Relationship(
        source_ref=EntityRef(kind=source_kind, id="source"),
        target_ref=EntityRef(kind=target_kind, id="target"),
        relationship_type=relationship_type,
        directionality="directed",
        strength=1,
        minimum_strength=0,
        maximum_strength=1,
    )
    assert relationship.source_ref.kind == source_kind
    assert relationship.target_ref.kind == target_kind
    assert relationship.relationship_type == relationship_type
