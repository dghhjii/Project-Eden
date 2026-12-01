"""Optional authored fictional behavior preferences, not clinical measures."""
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

Facet = Literal[
    "intellectual_curiosity", "aesthetic_sensitivity", "creative_imagination",
    "organization", "productiveness", "responsibility",
    "sociability", "assertiveness", "energy_level",
    "compassion", "respectfulness", "trust",
    "anxiety", "low_mood_tendency", "emotional_volatility",
]
Value = Literal[
    "self_direction", "stimulation", "hedonism", "achievement", "power",
    "security", "conformity", "tradition", "benevolence", "universalism",
]
Rating = Annotated[int, Field(strict=True, ge=0, le=100)]


class PsychologyProfile(BaseModel):
    """Manual opt-in. Missing ratings are neutral gameplay defaults, not facts."""
    model_config = ConfigDict(strict=True, extra="forbid", frozen=True)

    version: Literal[1] = 1
    facets: dict[Facet, Rating] = Field(default_factory=dict, max_length=15)
    values: dict[Value, Rating] = Field(default_factory=dict, max_length=10)

    @model_validator(mode="before")
    @classmethod
    def strict_version(cls, data):
        if isinstance(data, dict) and "version" in data and type(data["version"]) is not int:
            raise ValueError("psychology version must be an integer")
        return data

    def facet(self, key: Facet) -> int:
        return self.facets.get(key, 50)

    def value(self, key: Value) -> int:
        return self.values.get(key, 50)
