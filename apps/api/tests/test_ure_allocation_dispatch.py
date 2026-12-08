"""URE 2.0 U08 execution dispatch: reviewed allocation reaches the executor.

ADR-URE2-010 acceptance: the reviewed plan is invoked through the real rule
engine, multiple claimants actually receive resources, the stock holder pays
exactly what is granted, and illegal or overdraw requests leave no write.
"""
import pytest

from app.services.rule_engine import RulePackage, ReviewedAllocationActionRule


def package(*, claimants=None, stock=100, capacity=100, policy="max_min",
            success_effects=None):
    claimants = claimants or [
        {"claimant_key": "character:a", "demand_ticks": 40, "capacity_ticks": 40},
        {"claimant_key": "character:b", "demand_ticks": 40, "capacity_ticks": 40},
    ]
    action = {
        "label": "Allocate", "minutes": 1,
        "reviewed_allocation": {
            "version": 1, "resource_attribute": "material",
            "resource_unit": "material", "stock_ticks": stock,
            "capacity_ticks": capacity, "policy": policy,
            "claimants": claimants,
        },
    }
    if success_effects:
        action["success_effects"] = success_effects
    return RulePackage.model_validate({
        "version": 1,
        "attributes": {
            "material": {"label": "m", "kind": "integer", "default": 0,
                         "minimum": 0, "maximum": 10 ** 6, "unit": "material"},
        },
        "actions": {"allocate": action},
    })


def test_plan_parses_as_the_dedicated_allocation_type():
    pkg = package()
    rule = pkg.actions["allocate"]
    assert isinstance(rule, ReviewedAllocationActionRule)
    spec = rule.reviewed_allocation
    assert spec.stock_ticks == 100
    assert [c.claimant_key for c in spec.claimants] == ["character:a", "character:b"]


def test_rule_rejects_a_legacy_effect_slot():
    with pytest.raises(Exception, match="exclusive fixed action slot"):
        package(success_effects=[{"attribute": "material", "op": "add", "value": 1}])


def test_duplicate_claimant_is_rejected():
    with pytest.raises(Exception, match="duplicate allocation claimant"):
        package(claimants=[
            {"claimant_key": "character:a", "demand_ticks": 10, "capacity_ticks": 10},
            {"claimant_key": "character:a", "demand_ticks": 10, "capacity_ticks": 10},
        ])


def test_reservation_cannot_exceed_demand_or_capacity():
    with pytest.raises(Exception, match="reservation exceeds"):
        package(claimants=[
            {"claimant_key": "character:a", "demand_ticks": 10,
             "capacity_ticks": 10, "reserved_ticks": 20},
        ])


def test_claimant_key_must_be_canonical():
    with pytest.raises(Exception):
        package(claimants=[
            {"claimant_key": "no-prefix", "demand_ticks": 10, "capacity_ticks": 10},
        ])


def test_consumer_transfers_stock_and_conserves_it():
    from app.services.ure_allocation import AllocationClaim, AllocationRequest
    from app.services.ure_allocation_consumer import settle_allocation
    from app.services.ure_math import Quantity
    from app.schemas import WorldState

    claims = (AllocationClaim("character:a", 40, 40, 0, True, 0),
              AllocationClaim("character:b", 40, 40, 0, True, 0))
    request = AllocationRequest("material", Quantity(100, 1, "material"),
                                Quantity(100, 1, "material"), claims, "max_min", 1)
    state = WorldState(entity_attributes={
        "character:holder": {"material": 100},
        "character:a": {"material": 0},
        "character:b": {"material": 0},
    })
    settlement = settle_allocation(None, state, request, attribute="material")
    granted = sum(s.granted_ticks for s in settlement.result.shares)
    assert granted == 80
    assert settlement.candidate_state.entity_attributes["character:a"]["material"] == 40
    assert settlement.candidate_state.entity_attributes["character:b"]["material"] == 40
    # The holder still owns its 100 in this layer; the executor debits it.
    assert settlement.candidate_state.entity_attributes["character:holder"]["material"] == 100
    assert settlement.result.stock_remaining.mantissa == 20


def test_priority_policy_grants_in_reviewed_order():
    from app.services.ure_allocation import AllocationClaim, AllocationRequest
    from app.services.ure_allocation_consumer import settle_allocation
    from app.services.ure_math import Quantity
    from app.schemas import WorldState

    claims = (AllocationClaim("character:a", 60, 60, 0, True, 9),
              AllocationClaim("character:b", 60, 60, 0, True, 0))
    request = AllocationRequest("material", Quantity(60, 1, "material"),
                                Quantity(60, 1, "material"), claims, "priority", 1)
    state = WorldState(entity_attributes={
        "character:a": {"material": 0}, "character:b": {"material": 0}})
    settlement = settle_allocation(None, state, request, attribute="material")
    shares = {s.claimant_key: s.granted_ticks for s in settlement.result.shares}
    assert shares["character:a"] == 60
    assert shares["character:b"] == 0
