from __future__ import annotations

import math

from pydantic import Field, StrictBool, StrictFloat, StrictInt, StrictStr, model_validator

from app.domain.entities import DomainModel, EntityCatalog, EntityRef

ResourceAmount = StrictInt | StrictFloat


class Resource(DomainModel):
    """A reusable resource definition, distinct from an owner's balance."""

    ref: EntityRef
    name: StrictStr = Field(min_length=1, max_length=120)
    description: StrictStr = Field(default="", max_length=240)
    unit: StrictStr = Field(default="unit", min_length=1, max_length=32)
    transferable: StrictBool | None = None
    maximum_amount: ResourceAmount | None = Field(default=None, ge=0)

    @model_validator(mode="after")
    def validate_resource(self) -> Resource:
        if not self.name.strip():
            raise ValueError("resource name cannot be blank")
        if self.maximum_amount is not None and not math.isfinite(float(self.maximum_amount)):
            raise ValueError("maximum_amount must be finite")
        return self


class ResourceBalance(DomainModel):
    """A resource quantity owned by an entity, including any reserved portion."""

    owner_ref: EntityRef
    resource_ref: EntityRef
    amount: ResourceAmount = Field(default=0, ge=0)
    reserved_amount: ResourceAmount = Field(default=0, ge=0)

    @model_validator(mode="after")
    def validate_balance(self) -> ResourceBalance:
        if not math.isfinite(float(self.amount)):
            raise ValueError("amount must be finite")
        if not math.isfinite(float(self.reserved_amount)):
            raise ValueError("reserved_amount must be finite")
        if self.reserved_amount > self.amount:
            raise ValueError("reserved_amount cannot exceed amount")
        return self

    @property
    def available_amount(self) -> ResourceAmount:
        """Amount that is not currently reserved for another operation."""
        return self.amount - self.reserved_amount


class ResourceCatalog(DomainModel):
    """Resource definitions and per-owner balances for one world/save."""

    resources: list[Resource] = Field(default_factory=list, max_length=2_000)
    balances: list[ResourceBalance] = Field(default_factory=list, max_length=5_000)

    @model_validator(mode="after")
    def validate_resource_balances(self) -> ResourceCatalog:
        resource_by_key = {item.ref.storage_key: item for item in self.resources}
        if len(resource_by_key) != len(self.resources):
            raise ValueError("resource catalog contains duplicate resource references")

        balance_keys = [
            (item.owner_ref.storage_key, item.resource_ref.storage_key)
            for item in self.balances
        ]
        if len(balance_keys) != len(set(balance_keys)):
            raise ValueError("resource catalog contains duplicate owner/resource balances")

        for balance in self.balances:
            resource = resource_by_key.get(balance.resource_ref.storage_key)
            if resource is None:
                raise ValueError(
                    "resource balance references an unknown resource: "
                    f"{balance.resource_ref.storage_key}"
                )
            if (
                resource.maximum_amount is not None
                and balance.amount > resource.maximum_amount
            ):
                raise ValueError(
                    f"resource balance exceeds the maximum for {resource.ref.storage_key}"
                )
        return self

    def get(self, ref: EntityRef) -> Resource | None:
        return next((item for item in self.resources if item.ref == ref), None)

    def validate_entity_references(self, entities: EntityCatalog) -> ResourceCatalog:
        for balance in self.balances:
            if entities.get(balance.owner_ref) is None:
                raise ValueError(
                    "resource balance references an unknown owner: "
                    f"{balance.owner_ref.storage_key}"
                )
        return self
