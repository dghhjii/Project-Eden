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
