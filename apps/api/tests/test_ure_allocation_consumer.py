"""URE 2.0 U08 allocation consumer: real multi-party settlement and conservation.

The solver core is covered by test_ure_allocation.py. This file proves the
adapter writes real attributes, conserves the bounded stock, refuses unknown
claimants or attributes, and stays consistent under repeated replay.
"""
import pytest

from app.schemas import WorldState
from app.services.ure_allocation import (
    AllocationClaim, AllocationRequest, verify_allocation,
)
from app.services.ure_allocation_consumer import settle_allocation
from app.services.ure_math import Quantity


def claim(key, demand=4, capacity=4, reserved=0, eligible=True, priority=0):
    return AllocationClaim("character:" + key, demand, capacity, reserved,
                           eligible, priority)


def request(claims=None, stock=10, capacity=10, policy="max_min"):
    claims = claims or (claim("a"), claim("b"))
    return AllocationRequest("workshop:material", Quantity(stock, 1, "material"),
                             Quantity(capacity, 1, "material"), claims, policy, 1)


def state_for(keys=("a", "b"), amount=0, attribute="material"):
    return WorldState(entity_attributes={
        "character:" + key: {attribute: amount} for key in keys})


def test_allocation_writes_real_attributes():
    settlement = settle_allocation(None, state_for(), request(), attribute="material")
    writes = {key: (before, after) for key, _, before, after in settlement.writes}
    assert writes["character:a"] == (0, 4)
    assert writes["character:b"] == (0, 4)
    state = settlement.candidate_state
    assert state.entity_attributes["character:a"]["material"] == 4
    assert state.entity_attributes["character:b"]["material"] == 4


def test_stock_is_conserved_never_over_granted():
    settlement = settle_allocation(None, state_for(), request(stock=5), attribute="material")
    granted = sum(share.granted_ticks for share in settlement.result.shares)
    assert granted <= 5
    remaining = settlement.result.stock_remaining
    assert remaining.mantissa // remaining.scale == 5 - granted


def test_priority_policy_favours_the_reviewed_order():
    claims = (claim("a", demand=6, capacity=6, priority=5),
              claim("b", demand=6, capacity=6, priority=0))
    settlement = settle_allocation(None, state_for(), request(claims, stock=6, policy="priority"),
                                   attribute="material")
    shares = {s.claimant_key: s.granted_ticks for s in settlement.result.shares}
    assert shares["character:a"] == 6
    assert shares["character:b"] == 0


def test_ineligible_claimant_receives_nothing():
    claims = (claim("a", eligible=False), claim("b"))
    settlement = settle_allocation(None, state_for(), request(claims), attribute="material")
    shares = {s.claimant_key: s.granted_ticks for s in settlement.result.shares}
    assert shares["character:a"] == 0
    assert shares["character:b"] == 4


def test_unknown_claimant_is_rejected_not_skipped():
    claims = (claim("a"), claim("ghost"))
    with pytest.raises(ValueError, match="no authoritative attributes"):
        settle_allocation(None, state_for(), request(claims), attribute="material")


def test_missing_target_attribute_is_rejected():
    state = WorldState(entity_attributes={
        "character:a": {"material": 0}, "character:b": {}})
    with pytest.raises(ValueError, match="attribute missing"):
        settle_allocation(None, state, request(), attribute="material")


def test_original_state_is_never_mutated():
    state = state_for()
    snapshot = state.model_dump(mode="json")
    settle_allocation(None, state, request(), attribute="material")
    assert state.model_dump(mode="json") == snapshot


def test_repeated_settlement_is_identical():
    first = settle_allocation(None, state_for(), request(), attribute="material")
    second = settle_allocation(None, state_for(), request(), attribute="material")
    assert first.writes == second.writes
    assert first.result.shares == second.result.shares


def test_candidate_survives_independent_verification():
    req = request()
    settlement = settle_allocation(None, state_for(), req, attribute="material")
    assert verify_allocation(req, settlement.result) == settlement.result


def test_wrong_state_or_request_type_is_rejected():
    with pytest.raises(ValueError, match="authoritative allocation state"):
        settle_allocation(None, {"not": "state"}, request(), attribute="material")
    with pytest.raises(ValueError, match="typed allocation request"):
        settle_allocation(None, state_for(), {"not": "request"}, attribute="material")
    with pytest.raises(ValueError, match="target attribute"):
        settle_allocation(None, state_for(), request(), attribute="  ")


def test_allocation_charges_no_game_minutes_of_its_own():
    settlement = settle_allocation(None, state_for(), request(), attribute="material")
    assert settlement.minutes == 0


def test_faction_claimants_are_supported():
    claims = (AllocationClaim("faction:guild", 4, 4, 0, True, 0),)
    state = WorldState(entity_attributes={"faction:guild": {"material": 0}})
    settlement = settle_allocation(None, state, request(claims), attribute="material")
    assert settlement.candidate_state.entity_attributes["faction:guild"]["material"] == 4
