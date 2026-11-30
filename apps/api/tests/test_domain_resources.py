import math

import pytest
from pydantic import ValidationError

from app.domain.entities import EntityCatalog, EntityDefinition, EntityRef
from app.domain.resources import Resource, ResourceBalance, ResourceCatalog


def make_entities() -> EntityCatalog:
    return EntityCatalog(definitions=[
        EntityDefinition(ref=EntityRef(kind="character", id="pilot"), name="飞行员"),
        EntityDefinition(ref=EntityRef(kind="faction", id="guild"), name="公会"),
        EntityDefinition(ref=EntityRef(kind="vehicle", id="starship"), name="星舰"),
    ])


def test_resource_balance_separates_total_reserved_and_available_amounts() -> None:
    balance = ResourceBalance(
        owner_ref=EntityRef(kind="character", id="pilot"),
        resource_ref=EntityRef(kind="resource", id="mana"),
        amount=12.5,
        reserved_amount=2.5,
    )
    assert balance.amount == 12.5
    assert balance.reserved_amount == 2.5
    assert balance.available_amount == 10.0


def test_resource_balance_rejects_negative_non_finite_and_over_reserved_values() -> None:
    owner = EntityRef(kind="character", id="pilot")
    resource = EntityRef(kind="resource", id="energy")

    with pytest.raises(ValidationError):
        ResourceBalance(owner_ref=owner, resource_ref=resource, amount=-1)
    with pytest.raises(ValidationError):
        ResourceBalance(owner_ref=owner, resource_ref=resource, amount=1, reserved_amount=2)
    with pytest.raises(ValidationError):
        ResourceBalance(owner_ref=owner, resource_ref=resource, amount=math.inf)
    with pytest.raises(ValidationError):
        ResourceBalance(owner_ref=owner, resource_ref=resource, amount=True)


def test_resource_catalog_validates_resource_identity_owner_and_maximum() -> None:
    owner = EntityRef(kind="vehicle", id="starship")
    resource_ref = EntityRef(kind="resource", id="reactor-fuel")
    resource = Resource(
        ref=resource_ref,
        name="聚变燃料",
        unit="tonne",
        maximum_amount=100,
    )
    balance = ResourceBalance(
        owner_ref=owner,
        resource_ref=resource_ref,
        amount=80,
        reserved_amount=10,
    )
    catalog = ResourceCatalog(resources=[resource], balances=[balance])
    assert catalog.validate_entity_references(make_entities()) is catalog

    with pytest.raises(ValueError, match="unknown owner"):
        catalog.validate_entity_references(
            EntityCatalog(definitions=[
                EntityDefinition(ref=EntityRef(kind="character", id="other"), name="其他角色")
            ])
        )

    with pytest.raises(ValidationError):
        ResourceCatalog(
            resources=[resource],
            balances=[balance.model_copy(update={"amount": 101})],
        )


def test_resource_catalog_rejects_duplicate_balances_and_unknown_resources() -> None:
    owner = EntityRef(kind="faction", id="guild")
    resource_ref = EntityRef(kind="resource", id="credits")
    balance = ResourceBalance(owner_ref=owner, resource_ref=resource_ref, amount=20)

    with pytest.raises(ValidationError):
        ResourceCatalog(
            resources=[Resource(ref=resource_ref, name="资金")],
            balances=[balance, balance.model_copy(deep=True)],
        )

    with pytest.raises(ValidationError):
        ResourceCatalog(resources=[], balances=[balance])
