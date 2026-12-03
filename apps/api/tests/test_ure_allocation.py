"""U08 mathematical contract; no synthetic public execution or fake settlement."""
from dataclasses import replace
from itertools import permutations, product

import pytest

from app.services.ure_allocation import (
    AllocationClaim, AllocationRequest, AllocationShare, MAX_CLAIMS, MAX_TICKS,
    resolve_allocation, verify_allocation,
)
from app.services.ure_math import Quantity


def claim(key, demand, cap=None, reserved=0, eligible=True, priority=0):
    return AllocationClaim("character:" + key, demand, demand if cap is None else cap,
                           reserved, eligible, priority)


def request(claims, stock=10, capacity=10, policy="max_min", scale=1):
    return AllocationRequest("workshop:material", Quantity(stock, scale, "material"),
                             Quantity(capacity, scale, "material"), tuple(claims), policy, 1)


def grants(result):
    return {s.claimant_key: s.granted_ticks for s in result.shares}


def check_conservation(req, result):
    by_key = {c.claimant_key: c for c in req.claims}
    assert set(by_key) == {s.claimant_key for s in result.shares}
    used = 0
    for s in result.shares:
        c = by_key[s.claimant_key]
        assert s.reserved_ticks == c.reserved_ticks
        assert 0 <= s.granted_ticks <= min(c.demand_ticks, c.capacity_ticks) - c.reserved_ticks
        assert s.granted_ticks == 0 or c.eligible
        assert s.unmet_ticks == c.demand_ticks - s.reserved_ticks - s.granted_ticks
        used += s.reserved_ticks + s.granted_ticks
    assert result.stock_remaining == Quantity(req.stock.mantissa - used, req.stock.scale, req.stock.unit)
    assert result.capacity_remaining == Quantity(req.shared_capacity.mantissa - used,
                                                 req.shared_capacity.scale, req.shared_capacity.unit)


@pytest.mark.parametrize("policy", ["priority", "max_min"])
def test_single_slot_conservation_and_explicit_admission(policy):
    req = request([claim("a", 1, eligible=False, priority=10), claim("b", 1),
                   claim("c", 1)], stock=1, capacity=1, policy=policy)
    result = resolve_allocation(req)
    assert grants(result) == {"character:a": 0, "character:b": 1, "character:c": 0}
    assert result.shares[-1].unmet_ticks == 1
    check_conservation(req, result)


def test_priority_and_shared_capacity_reservations():
    req = request([claim("a", 10, cap=4, reserved=2, priority=10),
                   claim("b", 8, priority=4),
                   claim("c", 6, reserved=1, eligible=False, priority=100)],
                  stock=20, capacity=8, policy="priority", scale=10)
    result = resolve_allocation(req)
    assert grants(result) == {"character:a": 2, "character:b": 3, "character:c": 0}
    assert result.stock_remaining == Quantity(12, 10, "material")
    assert result.capacity_remaining.mantissa == 0
    assert result.shares[-1].reserved_ticks == 1
    check_conservation(req, result)


def test_max_min_saturated_small_claim_and_stable_residual():
    req = request([claim("c", 9), claim("a", 1), claim("b", 9)], stock=6)
    result = resolve_allocation(req)
    assert grants(result) == {"character:a": 1, "character:b": 3, "character:c": 2}
    check_conservation(req, result)


@pytest.mark.parametrize("policy", ["priority", "max_min"])
def test_input_order_and_independent_recompute(policy):
    claims = (claim("a", 7, reserved=1), claim("b", 4, priority=2), claim("c", 7))
    req = request(claims, policy=policy)
    expected = resolve_allocation(req)
    for order in permutations(claims):
        assert resolve_allocation(request(order, policy=policy)) == expected
        assert verify_allocation(request(order, policy=policy), expected) == expected
    assert req.claims == claims


def test_small_fair_oracle_exhaustive():
    # Independent unit-by-unit round robin only in a tiny test oracle.
    for demands in product(range(4), repeat=3):
        for budget in range(10):
            req = request([claim(key, demand) for key, demand in zip("abc", demands)],
                          stock=budget, capacity=budget)
            expected = [0, 0, 0]
            remaining = budget
            while remaining and any(x < y for x, y in zip(expected, demands)):
                for index, demand in enumerate(demands):
                    if remaining and expected[index] < demand:
                        expected[index] += 1
                        remaining -= 1
            result = resolve_allocation(req)
            assert [s.granted_ticks for s in result.shares] == expected
            check_conservation(req, result)


@pytest.mark.parametrize("policy", ["priority", "max_min"])
def test_empty_zero_supply_and_large_bound(policy):
    empty = request([], policy=policy)
    assert resolve_allocation(empty).shares == ()
    check_conservation(empty, resolve_allocation(empty))
    zero = request([claim("a", 8)], stock=0, policy=policy)
    assert resolve_allocation(zero).shares[0].granted_ticks == 0
    check_conservation(zero, resolve_allocation(zero))
    large = request([claim(str(i), MAX_TICKS) for i in range(MAX_CLAIMS)],
                    stock=MAX_TICKS, capacity=MAX_TICKS, policy=policy)
    result = resolve_allocation(large)
    check_conservation(large, result)
    assert result.stock_remaining.mantissa == 0
    if policy == "max_min":
        amounts = list(grants(result).values())
        assert max(amounts) - min(amounts) <= 1


@pytest.mark.parametrize("bad", [
    {"demand_ticks": True}, {"demand_ticks": -1}, {"demand_ticks": 1.5},
    {"capacity_ticks": MAX_TICKS + 1}, {"reserved_ticks": 3},
    {"eligible": None}, {"priority": -1}, {"claimant_key": "unknown:a"},
])
def test_invalid_claims_fail_closed(bad):
    with pytest.raises(ValueError):
        replace(claim("a", 2), **bad)


def test_invalid_requests_and_overbooking():
    req = request([claim("a", 4, reserved=2), claim("b", 4, reserved=2)])
    for bad in (
        {"claims": (req.claims[0], req.claims[0])},
        {"claims": list(req.claims)}, {"policy": "lottery"}, {"formula_version": True},
        {"stock": Quantity(3, 1, "material")},
        {"shared_capacity": Quantity(3, 1, "material")},
        {"shared_capacity": Quantity(10, 10, "material")},
        {"shared_capacity": Quantity(10, 1, "energy")},
        {"stock": Quantity(MAX_TICKS + 1, 1, "material")},
        {"claims": tuple(claim(str(i), 1) for i in range(MAX_CLAIMS + 1))},
    ):
        with pytest.raises(ValueError):
            replace(req, **bad)


def test_verifier_rejects_forged_and_stale_inputs():
    req = request([claim("a", 8), claim("b", 8)])
    result = resolve_allocation(req)
    for forged in (
        replace(result, input_digest="0" * 64),
        replace(result, shares=(AllocationShare("character:a", 0, 6, 2), result.shares[1])),
        replace(result, stock_remaining=Quantity(1, 1, "material")),
        replace(result, formula_version=True),
        replace(result, shares=list(result.shares)),
    ):
        with pytest.raises(ValueError):
            verify_allocation(req, forged)
    with pytest.raises(ValueError):
        verify_allocation(replace(req, stock=Quantity(11, 1, "material")), result)
    with pytest.raises(ValueError):
        verify_allocation(replace(req, policy="priority"), result)
    with pytest.raises(ValueError):
        verify_allocation(replace(req, resource_key="workshop:alternate"), result)
    assert verify_allocation(req, result) == result


def test_max_min_fairness_with_unequal_reservations_caps_and_eligibility():
    claims = (
        AllocationClaim("character:a", 8, 3, 1, True, 100),
        AllocationClaim("faction:team_b", 8, 8, 2, True, 0),
        AllocationClaim("character:c", 8, 8, 0, False, 200),
        AllocationClaim("character:d", 3, 3, 1, True, 0),
    )
    req = request(claims, stock=12, capacity=10, policy="max_min")
    result = resolve_allocation(req)
    expected = {
        "character:a": 2,
        "character:c": 0,
        "character:d": 2,
        "faction:team_b": 2,
    }
    assert grants(result) == expected
    assert [share.claimant_key for share in result.shares] == sorted(expected)
    assert result.stock_remaining == Quantity(2, 1, "material")
    assert result.capacity_remaining == Quantity(0, 1, "material")
    check_conservation(req, result)

    # Independent small round-robin oracle over NEW grants only. Existing
    # reservations reduce the shared budget once and do not count as new grants.
    reserved = sum(claim.reserved_ticks for claim in claims)
    remaining = min(req.stock.mantissa, req.shared_capacity.mantissa) - reserved
    limits = {
        claim.claimant_key: (
            min(claim.demand_ticks, claim.capacity_ticks) - claim.reserved_ticks
            if claim.eligible else 0
        )
        for claim in claims
    }
    oracle = {key: 0 for key in limits}
    while remaining:
        progressed = False
        for key in sorted(oracle):
            if oracle[key] < limits[key]:
                oracle[key] += 1
                remaining -= 1
                progressed = True
                if remaining == 0:
                    break
        if not progressed:
            break
    assert grants(result) == oracle

    for order in permutations(claims):
        permuted = request(order, stock=12, capacity=10, policy="max_min")
        assert resolve_allocation(permuted) == result
        assert verify_allocation(permuted, result) == result


@pytest.mark.parametrize("policy", ["priority", "max_min"])
def test_mixed_character_and_faction_claimants_have_stable_tie_break(policy):
    claims = (
        AllocationClaim("faction:blue", 1, 1, 0, True, 7),
        AllocationClaim("character:z", 1, 1, 0, True, 7),
        AllocationClaim("character:a", 1, 1, 0, True, 7),
    )
    req = request(claims, stock=2, capacity=2, policy=policy)
    result = resolve_allocation(req)
    assert [share.claimant_key for share in result.shares] == [
        "character:a", "character:z", "faction:blue",
    ]
    assert grants(result) == {
        "character:a": 1, "character:z": 1, "faction:blue": 0,
    }
    check_conservation(req, result)

    for order in permutations(claims):
        permuted = request(order, stock=2, capacity=2, policy=policy)
        assert resolve_allocation(permuted) == result
        assert verify_allocation(permuted, result) == result
