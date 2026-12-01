from __future__ import annotations

import math
import re
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictFloat, StrictInt, StrictStr, model_validator
from app.domain.source_provenance import SourceSpan

AttributeValue = StrictInt | StrictFloat | StrictBool | StrictStr
AttributeType = Literal["integer", "number", "boolean", "string", "enum"]
LEGACY_ENTITY_KINDS = frozenset({"character", "faction", "location"})

_KIND_PATTERN = re.compile(r"^[a-z][a-z0-9_-]{0,47}$")
_ID_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,95}$")


class DomainModel(BaseModel):
    """Strict base for genre-neutral domain contracts."""

    model_config = ConfigDict(extra="forbid", strict=True)


class EntityRef(DomainModel):
    """Stable, type-qualified identity; equal IDs in different kinds never collide."""

    kind: str = Field(min_length=1, max_length=48)
    id: str = Field(min_length=1, max_length=96)

    @model_validator(mode="after")
    def validate_identity(self) -> EntityRef:
        if not _KIND_PATTERN.fullmatch(self.kind):
            raise ValueError("entity kind must be a lowercase identifier")
        if not _ID_PATTERN.fullmatch(self.id):
            raise ValueError("entity id contains unsupported characters")
        return self

    @property
    def storage_key(self) -> str:
        """Stable key compatible with the existing '<kind>:<id>' convention."""
        return f"{self.kind}:{self.id}"


class AttributeDefinition(DomainModel):
    """Typed attribute schema shared by any entity kind."""

    key: str = Field(min_length=1, max_length=64)
    label: str = Field(min_length=1, max_length=80)
    value_type: AttributeType
    default: AttributeValue
    minimum: StrictInt | StrictFloat | None = None
    maximum: StrictInt | StrictFloat | None = None
    allowed_values: list[StrictStr] = Field(default_factory=list, max_length=64)

    @model_validator(mode="after")
    def validate_definition(self) -> AttributeDefinition:
        if not self.key.isascii() or not all(
            character.isalnum() or character in "_-" for character in self.key
        ):
            raise ValueError("attribute key must be an ASCII identifier")

        if self.value_type == "integer":
            valid_default = type(self.default) is int
        elif self.value_type == "number":
            valid_default = type(self.default) in (int, float) and math.isfinite(self.default)
        elif self.value_type == "boolean":
            valid_default = type(self.default) is bool
        else:
            valid_default = type(self.default) is str

        if not valid_default:
            raise ValueError(f"default value does not match {self.value_type}")

        numeric = self.value_type in {"integer", "number"}
        if not numeric and (self.minimum is not None or self.maximum is not None):
            raise ValueError("numeric bounds require an integer or number attribute")
        if self.minimum is not None and self.maximum is not None:
            if self.minimum > self.maximum:
                raise ValueError("minimum cannot exceed maximum")

        if self.value_type == "enum":
            if not self.allowed_values:
                raise ValueError("enum attributes require allowed_values")
            if self.default not in self.allowed_values:
                raise ValueError("enum default must be one of allowed_values")
        elif self.allowed_values:
            raise ValueError("allowed_values are only valid for enum attributes")

        self.validate_value(self.default)
        return self

    def validate_value(self, value: AttributeValue) -> None:
        if self.value_type == "integer":
            valid_type = type(value) is int
        elif self.value_type == "number":
            valid_type = type(value) in (int, float) and math.isfinite(value)
        elif self.value_type == "boolean":
            valid_type = type(value) is bool
        else:
            valid_type = type(value) is str

        if not valid_type:
            raise ValueError(f"attribute '{self.key}' requires {self.value_type}")

        if self.value_type == "enum" and value not in self.allowed_values:
            raise ValueError(f"attribute '{self.key}' has an unsupported enum value")

        if self.value_type in {"integer", "number"}:
            if self.minimum is not None and value < self.minimum:
                raise ValueError(f"attribute '{self.key}' is below its minimum")
            if self.maximum is not None and value > self.maximum:
                raise ValueError(f"attribute '{self.key}' exceeds its maximum")


def _validate_json_value(
    value: Any,
    path: str = "data",
    *,
    depth: int = 0,
    budget: list[int] | None = None,
) -> None:
    if budget is None:
        budget = [0]
    budget[0] += 1
    if budget[0] > 4_096:
        raise ValueError(f"{path} exceeds the component node limit")
    if depth > 16:
        raise ValueError(f"{path} exceeds the component nesting limit")

    if value is None or type(value) in (bool, int):
        return
    if type(value) is str:
        if len(value) > 20_000:
            raise ValueError(f"{path} exceeds the component string limit")
        return
    if type(value) is float:
        if not math.isfinite(value):
            raise ValueError(f"{path} contains a non-finite number")
        return
    if isinstance(value, list):
        if len(value) > 256:
            raise ValueError(f"{path} exceeds the component array limit")
        for index, item in enumerate(value):
            _validate_json_value(
                item, f"{path}[{index}]", depth=depth + 1, budget=budget
            )
        return
    if isinstance(value, dict):
        if len(value) > 128:
            raise ValueError(f"{path} exceeds the component object limit")
        for key, item in value.items():
            if type(key) is not str:
                raise ValueError(f"{path} contains a non-string object key")
            _validate_json_value(
                item, f"{path}.{key}", depth=depth + 1, budget=budget
            )
        return
    raise ValueError(f"{path} contains a non-JSON value")


class ComponentInstance(DomainModel):
    """Versioned optional component payload; data must remain JSON-serializable."""

    type_id: str = Field(min_length=1, max_length=64)
    schema_version: int = Field(default=1, ge=1)
    data: dict[str, Any] = Field(default_factory=dict, max_length=64)

    @model_validator(mode="after")
    def validate_component(self) -> ComponentInstance:
        if not self.type_id.isascii() or not all(
            character.isalnum() or character in "_-" for character in self.type_id
        ):
            raise ValueError("component type_id must be an ASCII identifier")
        _validate_json_value(self.data)
        return self


class EntityProvenance(DomainModel):
    """Source traceability for a world entity, independent of genre."""

    source_kind: Literal["source_fact", "inference", "creative_addition"] = "creative_addition"
    source_excerpt: StrictStr = Field(default="", max_length=360)
    note: StrictStr = Field(default="", max_length=500)
    source_span: SourceSpan | None = None


class EntityDefinition(DomainModel):
    """Relatively stable entity definition owned by a world definition."""

    ref: EntityRef
    name: str = Field(min_length=1, max_length=160)
    description: str = Field(default="", max_length=2_000)
    provenance: EntityProvenance = Field(default_factory=EntityProvenance)
    tags: list[StrictStr] = Field(default_factory=list, max_length=32)
    attribute_schema: dict[str, AttributeDefinition] = Field(default_factory=dict, max_length=128)
    components: dict[str, ComponentInstance] = Field(default_factory=dict, max_length=64)

    @model_validator(mode="after")
    def validate_component_keys(self) -> EntityDefinition:
        for key, definition in self.attribute_schema.items():
            if key != definition.key:
                raise ValueError("attribute schema key must match AttributeDefinition.key")
        for key, component in self.components.items():
            if key != component.type_id:
                raise ValueError("component key must match ComponentInstance.type_id")
        return self


class EntityState(DomainModel):
    """Mutable per-save state for one entity, separate from its definition."""

    ref: EntityRef
    attributes: dict[str, AttributeValue] = Field(default_factory=dict, max_length=128)
    components: dict[str, ComponentInstance] = Field(default_factory=dict, max_length=64)
    location_ref: EntityRef | None = None

    @model_validator(mode="after")
    def validate_component_keys(self) -> EntityState:
        for key, component in self.components.items():
            if key != component.type_id:
                raise ValueError("component key must match ComponentInstance.type_id")
        return self


class EntityCatalog(DomainModel):
    """A validated collection of entity definitions for one world."""

    definitions: list[EntityDefinition] = Field(default_factory=list, max_length=2_000)

    @model_validator(mode="after")
    def validate_unique_refs(self) -> EntityCatalog:
        keys = [definition.ref.storage_key for definition in self.definitions]
        if len(keys) != len(set(keys)):
            raise ValueError("entity catalog contains duplicate entity references")
        return self

    def get(self, ref: EntityRef) -> EntityDefinition | None:
        return next(
            (definition for definition in self.definitions if definition.ref == ref),
            None,
        )

    def validate_state(self, state: EntityState) -> EntityState:
        definition = self.get(state.ref)
        if definition is None:
            raise ValueError(f"entity state references an unknown entity: {state.ref.storage_key}")
        if state.location_ref is not None:
            if state.location_ref.kind != "location":
                raise ValueError("entity location_ref must reference a location entity")
            if self.get(state.location_ref) is None:
                raise ValueError(
                    f"entity state references an unknown location: {state.location_ref.storage_key}"
                )
        return materialize_entity_state(definition, state)

    def validate_states(self, states: list[EntityState]) -> list[EntityState]:
        keys = [state.ref.storage_key for state in states]
        if len(keys) != len(set(keys)):
            raise ValueError("entity states contain duplicate entity references")
        return [self.validate_state(state) for state in states]


def materialize_entity_state(
    definition: EntityDefinition,
    state: EntityState,
) -> EntityState:
    """Validate a state against its definition and fill declared attribute defaults."""
    if definition.ref != state.ref:
        raise ValueError("entity state reference does not match its definition")

    unknown = set(state.attributes) - set(definition.attribute_schema)
    if unknown:
        raise ValueError(f"entity state contains undeclared attributes: {sorted(unknown)}")

    values: dict[str, AttributeValue] = {}
    for key, spec in definition.attribute_schema.items():
        value = state.attributes.get(key, spec.default)
        spec.validate_value(value)
        values[key] = value

    return state.model_copy(update={"attributes": values}, deep=True)
