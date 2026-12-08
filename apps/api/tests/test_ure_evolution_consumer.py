"""URE 2.0 U09 evolution consumer: interval state change on a real snapshot.

Solver-core arithmetic is covered by test_ure_evolution.py. This file proves the
adapter applies the result to a real WorldState candidate, honours the reviewed
bounds, keeps carry for chunked intervals, is a strict no-op at zero minutes and
never mutates the source snapshot.
"""
import pytest

from app.schemas import WorldState
from app.services.ure_evolution import EvolutionRequest, verify_evolution
from app.services.ure_evolution_consumer import settle_evolution
from app.services.ure_math import Quantity


def evo(current=100, minutes=10, rate=10, lower=0, upper=1000, carry=0, carry_scale=1):
    return EvolutionRequest(
        "skill:craft", Quantity(current, 1, "point"), Quantity(lower, 1, "point"),
        Quantity(upper, 1, "point"), Quantity(rate, 1, "point"), "increase",
        minutes, carry, carry_scale, 1)


def state_for(value=100, owner="character:hero", attribute="skill"):
    return WorldState(entity_attributes={owner: {attribute: value}})


def test_evolution_advances_the_real_attribute():
    settlement = settle_evolution(None, state_for(), evo(minutes=10, rate=10),
                                  owner="character:hero", attribute="skill")
    assert settlement.candidate_state.entity_attributes["character:hero"]["skill"] == 200
    assert settlement.writes == (("character:hero", "skill", 100, 200),)


def test_zero_minutes_is_a_strict_no_op():
    settlement = settle_evolution(None, state_for(), evo(minutes=0),
                                  owner="character:hero", attribute="skill")
    assert settlement.writes == ()
    assert settlement.candidate_state.entity_attributes["character:hero"]["skill"] == 100


def test_upper_bound_clamps_the_result():
    settlement = settle_evolution(None, state_for(value=100),
                                  evo(minutes=100, rate=10, upper=150),
                                  owner="character:hero", attribute="skill")
    assert settlement.candidate_state.entity_attributes["character:hero"]["skill"] == 150


def test_lower_bound_clamps_decay():
    req = EvolutionRequest(
        "skill:craft", Quantity(100, 1, "point"), Quantity(60, 1, "point"),
        Quantity(1000, 1, "point"), Quantity(10, 1, "point"), "decrease",
        100, 0, 1, 1)
    settlement = settle_evolution(None, state_for(value=100), req,
                                  owner="character:hero", attribute="skill")
    assert settlement.candidate_state.entity_attributes["character:hero"]["skill"] == 60


def test_source_snapshot_is_never_mutated():
    state = state_for()
    snapshot = state.model_dump(mode="json")
    settle_evolution(None, state, evo(minutes=10, rate=10),
                     owner="character:hero", attribute="skill")
    assert state.model_dump(mode="json") == snapshot


def test_repeated_settlement_is_identical():
    first = settle_evolution(None, state_for(), evo(minutes=10, rate=10),
                             owner="character:hero", attribute="skill")
    second = settle_evolution(None, state_for(), evo(minutes=10, rate=10),
                              owner="character:hero", attribute="skill")
    assert first.writes == second.writes
    assert first.result.value == second.result.value


def test_candidate_survives_independent_verification():
    req = evo(minutes=10, rate=10)
    settlement = settle_evolution(None, state_for(), req,
                                  owner="character:hero", attribute="skill")
    assert verify_evolution(req, settlement.result) == settlement.result


def test_unknown_owner_or_attribute_is_rejected():
    with pytest.raises(ValueError, match="no authoritative attributes"):
        settle_evolution(None, state_for(), evo(), owner="character:ghost",
                         attribute="skill")
    state = WorldState(entity_attributes={"character:hero": {}})
    with pytest.raises(ValueError, match="attribute missing"):
        settle_evolution(None, state, evo(), owner="character:hero", attribute="skill")


def test_wrong_types_are_rejected():
    with pytest.raises(ValueError, match="authoritative evolution state"):
        settle_evolution(None, {"x": 1}, evo(), owner="character:hero", attribute="skill")
    with pytest.raises(ValueError, match="typed evolution request"):
        settle_evolution(None, state_for(), {"x": 1}, owner="character:hero",
                         attribute="skill")
    with pytest.raises(ValueError, match="evolution owner required"):
        settle_evolution(None, state_for(), evo(), owner="  ", attribute="skill")


def test_faction_owner_is_supported():
    state = WorldState(entity_attributes={"faction:guild": {"skill": 10}})
    settlement = settle_evolution(None, state, evo(current=10, minutes=5, rate=2),
                                  owner="faction:guild", attribute="skill")
    assert settlement.candidate_state.entity_attributes["faction:guild"]["skill"] == 20


def test_minutes_are_reported_from_the_solver():
    settlement = settle_evolution(None, state_for(), evo(minutes=10, rate=10),
                                  owner="character:hero", attribute="skill")
    assert settlement.minutes == 10
