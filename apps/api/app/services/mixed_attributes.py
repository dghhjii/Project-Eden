"""U02-A: reviewed, bounded mixed-scale capability, no independent dynamic state.

An authored slot label identifies one configured contribution, not physical
inventory ownership. WorldState holds base/slot/condition/gate values;
environment comes from the authoritative location. Derived values never persist.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictInt, StrictStr, model_validator

from app.services.ure_math import Quantity

MAX_CAPABILITY = 1_000_000_000


class InteractionGate(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)
    attribute: str = Field(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")
    value: StrictBool | StrictStr


class MixedCapabilitySpec(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)
    version: Literal[1]
    gear_attribute: str = Field(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")
    gear_contributions: dict[StrictStr, StrictInt] = Field(min_length=1, max_length=32)
    condition_attribute: str = Field(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")
    environment_factors_bp: dict[StrictStr, StrictInt] = Field(min_length=1, max_length=64)
    capability_cap: StrictInt = Field(ge=1, le=MAX_CAPABILITY)
    interaction_gate: InteractionGate | None = None
    source_note: str = Field(min_length=1, max_length=120)

    @model_validator(mode="after")
    def validate_configuration(self):
        if type(self.version) is not int or not self.source_note.strip():
            raise ValueError("invalid mixed capability version or source")
        if any(not k.strip() or len(k) > 64 or not 0 <= v <= MAX_CAPABILITY
               for k, v in self.gear_contributions.items()):
            raise ValueError("invalid gear contribution")
        if any(not k.strip() or len(k) > 64 or not 0 <= v <= 20000
               for k, v in self.environment_factors_bp.items()):
            raise ValueError("invalid environment factor")
        if len(self.input_keys) != (3 if self.interaction_gate is not None else 2):
            raise ValueError("duplicate mixed attribute role")
        return self

    @property
    def input_keys(self) -> frozenset[str]:
        return frozenset([self.gear_attribute, self.condition_attribute]
                         + ([self.interaction_gate.attribute] if self.interaction_gate else []))


@dataclass(frozen=True)
class MixedCapabilityResult:
    base: int
    gear: int
    condition_bp: int
    environment_bp: int
    exact: Quantity
    capability: int


def compose_capability(spec: MixedCapabilitySpec, base: int, *, unit: str,
                       values: dict, location_id: str | None) -> MixedCapabilityResult:
    """Add one reviewed gear contribution, multiply each distinct factor once.

    Explicit floor at the final capability boundary, then explicit cap. The
    categorical gate blocks rather than giving an extreme numeric multiplier.
    """
    spec = MixedCapabilitySpec.model_validate(spec.model_dump())
    if type(base) is not int or not 0 <= base <= MAX_CAPABILITY:
        raise ValueError("invalid base capability")
    if not spec.input_keys.issubset(values):
        raise ValueError("mixed capability input missing")
    if spec.interaction_gate is not None:
        gate = spec.interaction_gate
        actual = values[gate.attribute]
        if type(actual) is not type(gate.value) or actual != gate.value:
            raise ValueError("categorical interaction gate not met")
    gear = values[spec.gear_attribute]
    if type(gear) is not str or gear not in spec.gear_contributions:
        raise ValueError("unconfigured gear reference")
    condition = values[spec.condition_attribute]
    if type(condition) is not int or not 0 <= condition <= 20000:
        raise ValueError("invalid condition factor")
    if location_id is None or location_id not in spec.environment_factors_bp:
        raise ValueError("unconfigured capability environment")
    contribution = spec.gear_contributions[gear]
    environment = spec.environment_factors_bp[location_id]
    exact = Quantity(base + contribution, 1, unit).scaled(condition, environment)
    return MixedCapabilityResult(base, contribution, condition, environment, exact,
                                 min(spec.capability_cap, exact.floor()))


# Additive v2 layered policy. The first one-slot v1 API above is frozen.
class NumericScale(BaseModel):
    """Reviewed reference space; stored integer values are ticks, not floats."""

    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)
    version: Literal[1]
    dimension: Literal["world_capability", "effect_rate", "resistance", "efficiency",
                       "capacity", "cost", "recovery", "range"]
    channel: str = Field(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")
    context: str = Field(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")
    scale_version: StrictInt = Field(ge=1, le=2**31-1)
    quantum_mantissa: StrictInt = Field(ge=1, le=1_000_000)
    quantum_scale: StrictInt
    reference_ticks: StrictInt = Field(ge=1, le=MAX_CAPABILITY)
    source_note: str = Field(min_length=1, max_length=120)

    @model_validator(mode="before")
    @classmethod
    def explicit_version(cls, value):
        if isinstance(value, dict) and type(value.get("version")) is not int:
            raise ValueError("explicit integer scale version required")
        return value

    @model_validator(mode="after")
    def validate_quantum(self):
        # Reserve exact precision for up to three layered factors and
        # subsequent solver operations; no implicit rescaling.
        if self.quantum_scale not in {1, 10, 100, 1000, 10000} or not self.source_note.strip():
            raise ValueError("invalid numeric reference scale")
        return self

    def quantum(self, unit: str) -> Quantity:
        return Quantity(self.quantum_mantissa, self.quantum_scale, unit)

    def quantity(self, ticks: int, unit: str) -> Quantity:
        if type(ticks) is not int or not 0 <= ticks <= MAX_CAPABILITY:
            raise ValueError("invalid numeric ticks")
        return Quantity(ticks * self.quantum_mantissa, self.quantum_scale, unit)

    @property
    def identity(self) -> tuple[str, str, int]:
        return self.channel, self.context, self.scale_version


@dataclass(frozen=True)
class NumericAttributeSpace:
    """Read-only bridge to U03; callers also bind the reviewed world and key."""

    world_id: str
    attribute_key: str
    unit: str
    definition: NumericScale
    minimum: int
    maximum: int

    @property
    def quantum(self) -> Quantity:
        return self.definition.quantum(self.unit)

    def quantity(self, ticks: int) -> Quantity:
        if type(ticks) is not int or not self.minimum <= ticks <= self.maximum:
            raise ValueError("attribute ticks outside reviewed bounds")
        return self.definition.quantity(ticks, self.unit)

    def ticks_from_quantity(self, value: Quantity) -> int:
        if not isinstance(value, Quantity) or value.unit != self.unit:
            raise ValueError("attribute quantity unit mismatch")
        numerator = value.mantissa * self.quantum.scale
        denominator = value.scale * self.quantum.mantissa
        ticks, remainder = divmod(numerator, denominator)
        if remainder or not self.minimum <= ticks <= self.maximum:
            raise ValueError("quantity not representable in reviewed ticks")
        return ticks


class EquipmentContribution(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)
    ownership_attribute: str = Field(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")
    contribution_ticks: StrictInt = Field(ge=0, le=MAX_CAPABILITY)


class LayeredCapabilitySpec(BaseModel):
    """Reviewed capability channel: multiple distinct owned item references."""

    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)
    version: Literal[2]
    base_channel: str = Field(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")
    base_context: str = Field(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")
    base_scale_version: StrictInt = Field(ge=1, le=2**31-1)
    gear_slots: dict[StrictStr, list[StrictStr]] = Field(default_factory=dict, max_length=4)
    equipment: dict[StrictStr, EquipmentContribution] = Field(default_factory=dict, max_length=32)
    condition_attributes: list[StrictStr] = Field(default_factory=list, max_length=2)
    environment_factors_bp: dict[StrictStr, StrictInt] = Field(min_length=1, max_length=64)
    capability_cap: StrictInt = Field(ge=1, le=MAX_CAPABILITY)
    interaction_gates: list[InteractionGate] = Field(default_factory=list, max_length=4)
    source_note: str = Field(min_length=1, max_length=120)

    @model_validator(mode="before")
    @classmethod
    def explicit_version(cls, value):
        if isinstance(value, dict) and type(value.get("version")) is not int:
            raise ValueError("explicit integer layered version required")
        return value

    @model_validator(mode="after")
    def validate_roles(self):
        import re
        roles = [*self.gear_slots, *self.condition_attributes,
                 *(item.ownership_attribute for item in self.equipment.values()),
                 *(gate.attribute for gate in self.interaction_gates)]
        if (len(set(roles)) != len(roles)
                or any(not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", key) for key in roles)):
            raise ValueError("duplicate or invalid layered role")
        if (not self.source_note.strip() or "none" in self.equipment
                or any(not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", key) for key in self.equipment)):
            raise ValueError("invalid equipment identity or source")
        referenced = set()
        for choices in self.gear_slots.values():
            if (not 1 <= len(choices) <= 33 or len(set(choices)) != len(choices)
                    or "none" not in choices):
                raise ValueError("gear slot needs unique exhaustive choices and none")
            referenced.update(set(choices) - {"none"})
        if referenced != set(self.equipment):
            raise ValueError("undefined or unused equipment")
        if any(not key.strip() or len(key) > 64 or not 0 <= factor <= 20000
               for key, factor in self.environment_factors_bp.items()):
            raise ValueError("invalid layered environment")
        return self

    @property
    def input_keys(self) -> frozenset[str]:
        return frozenset([*self.gear_slots, *self.condition_attributes,
                          *(item.ownership_attribute for item in self.equipment.values()),
                          *(gate.attribute for gate in self.interaction_gates)])

    @property
    def scale_identity(self) -> tuple[str, str, int]:
        return self.base_channel, self.base_context, self.base_scale_version



class LayeredModifierBinding(BaseModel):
    """Authored mapping of one existing member attribute, not a live value."""

    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)
    attribute: StrictStr = Field(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")
    role: Literal["organization", "command", "morale", "supply", "condition"]
    operator: Literal["multiply_bp"]
    scope: Literal["member"]
    source_note: StrictStr = Field(min_length=1, max_length=120)

    @model_validator(mode="after")
    def validate_source(self):
        if not self.source_note.strip():
            raise ValueError("modifier source note required")
        return self


class LayeredCapabilityV3Spec(BaseModel):
    """Explicit opt-in reviewed modifier policy; v2 serialization is unchanged."""

    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)
    version: Literal[3]
    base_channel: str = Field(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")
    base_context: str = Field(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")
    base_scale_version: StrictInt = Field(ge=1, le=2**31-1)
    gear_slots: dict[StrictStr, list[StrictStr]] = Field(default_factory=dict, max_length=4)
    equipment: dict[StrictStr, EquipmentContribution] = Field(default_factory=dict, max_length=32)
    modifier_bindings: list[LayeredModifierBinding] = Field(max_length=4)
    environment_factors_bp: dict[StrictStr, StrictInt] = Field(min_length=1, max_length=64)
    capability_cap: StrictInt = Field(ge=1, le=MAX_CAPABILITY)
    interaction_gates: list[InteractionGate] = Field(default_factory=list, max_length=4)
    source_note: str = Field(min_length=1, max_length=120)

    @model_validator(mode="before")
    @classmethod
    def explicit_version(cls, value):
        if isinstance(value, dict) and type(value.get("version")) is not int:
            raise ValueError("explicit integer layered version required")
        return value

    @model_validator(mode="after")
    def validate_roles(self):
        import re
        semantic_roles = [item.role for item in self.modifier_bindings if item.role != "condition"]
        if len(set(semantic_roles)) != len(semantic_roles):
            raise ValueError("duplicate named modifier role")
        roles = [*self.gear_slots, *self.condition_attributes,
                 *(item.ownership_attribute for item in self.equipment.values()),
                 *(gate.attribute for gate in self.interaction_gates)]
        if (len(set(roles)) != len(roles)
                or any(not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", key) for key in roles)):
            raise ValueError("duplicate or invalid layered role")
        if (not self.source_note.strip() or "none" in self.equipment
                or any(not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", key) for key in self.equipment)):
            raise ValueError("invalid equipment identity or source")
        referenced = set()
        for choices in self.gear_slots.values():
            if (not 1 <= len(choices) <= 33 or len(set(choices)) != len(choices)
                    or "none" not in choices):
                raise ValueError("gear slot needs unique exhaustive choices and none")
            referenced.update(set(choices) - {"none"})
        if referenced != set(self.equipment):
            raise ValueError("undefined or unused equipment")
        if any(not key.strip() or len(key) > 64 or not 0 <= factor <= 20000
               for key, factor in self.environment_factors_bp.items()):
            raise ValueError("invalid layered environment")
        return self

    @property
    def condition_attributes(self) -> list[str]:
        return [item.attribute for item in self.modifier_bindings]

    @property
    def input_keys(self) -> frozenset[str]:
        return frozenset([*self.gear_slots, *self.condition_attributes,
                          *(item.ownership_attribute for item in self.equipment.values()),
                          *(gate.attribute for gate in self.interaction_gates)])

    @property
    def scale_identity(self) -> tuple[str, str, int]:
        return self.base_channel, self.base_context, self.base_scale_version


def equipped_contributions(spec: LayeredCapabilitySpec | LayeredCapabilityV3Spec, values: dict) -> tuple[tuple[str, str, int], ...]:
    """Validate unique owned item references even on a non-check state change."""
    if not spec.input_keys.issubset(values):
        raise ValueError("layered capability input missing")
    for item in spec.equipment.values():
        if type(values[item.ownership_attribute]) is not bool:
            raise ValueError("equipment ownership flag must be boolean")
    selected = set()
    contributions = []
    for slot, choices in sorted(spec.gear_slots.items()):
        key = values[slot]
        if type(key) is not str or key not in choices:
            raise ValueError("invalid equipment slot reference")
        if key == "none":
            continue
        item = spec.equipment[key]
        if key in selected or values[item.ownership_attribute] is not True:
            raise ValueError("duplicate or unowned equipment")
        selected.add(key)
        contributions.append((slot, key, item.contribution_ticks))
    return tuple(contributions)


@dataclass(frozen=True)
class LayeredCapabilityResult:
    base_ticks: int
    equipment: tuple[tuple[str, str, int], ...]
    conditions_bp: tuple[tuple[str, int], ...]
    environment_bp: int
    exact: Quantity
    capability: int
    effective: Quantity


def compose_layered_capability(spec: LayeredCapabilitySpec, base: int, *,
                               scale: NumericScale, unit: str, values: dict,
                               location_id: str | None) -> LayeredCapabilityResult:
    """Single-count owned gear + distinct state/environment factors in one scale.

    Capability is the floor/cap in ticks. Effective is the exact physical
    quantity at that boundary. Existing U01 efficiency/compatibility, if used,
    belong to the downstream check, not this projection.
    """
    spec = LayeredCapabilitySpec.model_validate(spec.model_dump())
    scale = NumericScale.model_validate(scale.model_dump())
    scale.quantity(base, unit)
    if scale.identity != spec.scale_identity:
        raise ValueError("layered reference scale mismatch")
    gear = equipped_contributions(spec, values)
    for gate in spec.interaction_gates:
        actual = values[gate.attribute]
        if type(actual) is not type(gate.value) or actual != gate.value:
            raise ValueError("categorical interaction gate not met")
    conditions = tuple((key, values[key]) for key in sorted(spec.condition_attributes))
    if any(type(value) is not int or not 0 <= value <= 20000 for _, value in conditions):
        raise ValueError("invalid layered condition")
    if location_id is None or location_id not in spec.environment_factors_bp:
        raise ValueError("unconfigured layered environment")
    environment = spec.environment_factors_bp[location_id]
    factors = [value for _, value in conditions] + [environment]
    total = base + sum(ticks for _, _, ticks in gear)
    ticks = min(spec.capability_cap, Quantity(total, 1, unit).scaled(*factors).floor())
    exact = Quantity(total * scale.quantum_mantissa, scale.quantum_scale, unit).scaled(*factors)
    return LayeredCapabilityResult(base, gear, conditions, environment, exact,
                                   ticks, scale.quantity(ticks, unit))

@dataclass(frozen=True)
class LayeredCapabilityV3Result:
    base_ticks: int
    equipment: tuple[tuple[str, str, int], ...]
    conditions_bp: tuple[tuple[str, int], ...]
    environment_bp: int
    numerator: int
    denominator: int
    floor_ticks: int
    capability: int
    effective: Quantity


def compose_layered_capability_v3(
    spec: LayeredCapabilityV3Spec, base: int, *, scale: NumericScale,
    unit: str, values: dict, location_id: str | None,
) -> LayeredCapabilityV3Result:
    """Explicit reviewed member multiplier mapping; one exact final tick boundary."""
    from app.services.ure_contest_factor_projection import project_factor_ticks

    spec = LayeredCapabilityV3Spec.model_validate(spec.model_dump())
    scale = NumericScale.model_validate(scale.model_dump())
    scale.quantity(base, unit)
    if scale.identity != spec.scale_identity:
        raise ValueError("layered reference scale mismatch")
    gear = equipped_contributions(spec, values)
    for gate in spec.interaction_gates:
        actual = values[gate.attribute]
        if type(actual) is not type(gate.value) or actual != gate.value:
            raise ValueError("categorical interaction gate not met")
    conditions = tuple((key, values[key]) for key in sorted(spec.condition_attributes))
    if any(type(value) is not int or not 0 <= value <= 20000 for _, value in conditions):
        raise ValueError("invalid layered modifier")
    if location_id is None or location_id not in spec.environment_factors_bp:
        raise ValueError("unconfigured layered environment")
    environment = spec.environment_factors_bp[location_id]
    # The environment key cannot alias a reviewed attribute ID, which has no colon.
    factors = conditions + (("environment:location", environment),)
    exact = project_factor_ticks(
        base_ticks=base, equipment_ticks=tuple(ticks for _, _, ticks in gear),
        factors_bp=factors, cap_ticks=spec.capability_cap,
    )
    return LayeredCapabilityV3Result(
        base, gear, conditions, environment, exact.numerator, exact.denominator,
        exact.floor_ticks, exact.capability_ticks, scale.quantity(exact.capability_ticks, unit),
    )
