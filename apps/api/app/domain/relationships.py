from __future__ import annotations

import math
import re
from typing import Literal

from pydantic import Field, StrictFloat, StrictInt, StrictStr, model_validator

from app.domain.entities import DomainModel, EntityCatalog, EntityRef

RelationshipStrength = StrictInt | StrictFloat
_RELATIONSHIP_TYPE_PATTERN = re.compile(r"^[a-z][a-z0-9_-]{0,63}$")


class Relationship(DomainModel):
    """A typed relationship between any two genre-neutral entities.

    Directionality and relationship_type are explicit so that directional NPC
    opinions, symmetric faction stances, and distinct social dimensions never
    collapse into one ambiguous score.
    """

    source_ref: EntityRef
    target_ref: EntityRef
    relationship_type: StrictStr = Field(min_length=1, max_length=64)
    directionality: Literal["directed", "undirected"] = "directed"
    strength: RelationshipStrength = 0
    minimum_strength: RelationshipStrength = -100
    maximum_strength: RelationshipStrength = 100
    label: StrictStr = Field(default="", max_length=80)
    note: StrictStr = Field(default="", max_length=240)
    evidence_event_ids: list[StrictStr] = Field(default_factory=list, max_length=16)
    last_updated_turn: StrictInt = Field(default=0, ge=0)

    @model_validator(mode="after")
    def validate_relationship(self) -> Relationship:
        if not _RELATIONSHIP_TYPE_PATTERN.fullmatch(self.relationship_type):
            raise ValueError("relationship_type must be a lowercase ASCII identifier")
        if self.source_ref == self.target_ref:
            raise ValueError("a relationship cannot reference the same entity twice")

        for field_name, value in (
            ("strength", self.strength),
            ("minimum_strength", self.minimum_strength),
            ("maximum_strength", self.maximum_strength),
        ):
            if not math.isfinite(float(value)):
                raise ValueError(f"{field_name} must be finite")

        if self.minimum_strength > self.maximum_strength:
            raise ValueError("minimum_strength cannot exceed maximum_strength")
        if not self.minimum_strength <= self.strength <= self.maximum_strength:
            raise ValueError("strength is outside the declared relationship scale")

        if self.directionality == "undirected":
            if self.target_ref.storage_key < self.source_ref.storage_key:
                raise ValueError(
                    "undirected relationships must use canonical reference ordering"
                )

        if any(not event_id.strip() for event_id in self.evidence_event_ids):
            raise ValueError("evidence_event_ids cannot contain blank values")
        if len(self.evidence_event_ids) != len(set(self.evidence_event_ids)):
            raise ValueError("evidence_event_ids cannot contain duplicates")
        return self

    @property
    def identity_key(self) -> str:
        """Stable composite identity; no random or persisted relationship ID is needed."""
        return (
            f"{self.directionality}:{self.source_ref.storage_key}:"
            f"{self.relationship_type}:{self.target_ref.storage_key}"
        )


class RelationshipCatalog(DomainModel):
    """Validated relationship projection for one world/save."""

    relationships: list[Relationship] = Field(default_factory=list, max_length=5_000)

    @model_validator(mode="after")
    def validate_unique_relationships(self) -> RelationshipCatalog:
        keys = [item.identity_key for item in self.relationships]
        if len(keys) != len(set(keys)):
            raise ValueError("relationship catalog contains duplicate relationships")
        return self

    def validate_entity_references(self, entities: EntityCatalog) -> RelationshipCatalog:
        for relationship in self.relationships:
            if entities.get(relationship.source_ref) is None:
                raise ValueError(
                    "relationship references an unknown source entity: "
                    f"{relationship.source_ref.storage_key}"
                )
            if entities.get(relationship.target_ref) is None:
                raise ValueError(
                    "relationship references an unknown target entity: "
                    f"{relationship.target_ref.storage_key}"
                )
        return self
