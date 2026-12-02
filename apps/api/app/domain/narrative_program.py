"""NPL typed finite data contract: one debit and one opportunity, one read-only guard.

References never supply amounts, roles, code or executable expressions. The
configured resource component and opportunity remain the authority.
"""
from typing import Annotated, Literal

from pydantic import Field, StrictInt, StrictStr, model_validator
from app.domain.entities import DomainModel


class DebitReference(DomainModel):
    kind: Literal["resource_debit"]
    capability_id: StrictStr = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]{0,47}$")


class OpeningReference(DomainModel):
    kind: Literal["opportunity_open"]
    capability_id: StrictStr = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]{0,47}$")


class ResourceGuard(DomainModel):
    kind: Literal["resource_at_least"]
    value: StrictInt = Field(ge=1, le=1000000000)


class NarrativeProgram(DomainModel):
    schema_version: StrictInt = Field(ge=1, le=1)
    effects: list[Annotated[DebitReference | OpeningReference, Field(discriminator="kind")]] = Field(
        min_length=2, max_length=2)
    when: ResourceGuard

    @model_validator(mode="after")
    def validate_effects(self):
        if type(self.schema_version) is not int or {e.kind for e in self.effects} != {
                "resource_debit", "opportunity_open"}:
            raise ValueError("exactly one debit and one opening required")
        return self

    @property
    def debit_id(self):
        return next(e.capability_id for e in self.effects if e.kind == "resource_debit")

    @property
    def opening_id(self):
        return next(e.capability_id for e in self.effects if e.kind == "opportunity_open")

    def identity(self):
        return (self.debit_id, self.opening_id, self.when.value)

    def normalized(self):
        return {"schema_version": 1,
                "effects": [{"kind": "resource_debit", "capability_id": self.debit_id},
                            {"kind": "opportunity_open", "capability_id": self.opening_id}],
                "when": self.when.model_dump(mode="json")}
