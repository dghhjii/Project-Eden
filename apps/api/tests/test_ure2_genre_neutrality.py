"""URE 2.0 U12: the composition engine is genre-neutral, proven not asserted.

The engine must not encode any genre assumption. A concrete instance of that
failure already happened once: the production adapter contained
`"iron" if effect.key.startswith(...)`, which was a genre literal deciding output
channels. It was removed in ADR-URE2-014 P1-01 and this module keeps it removed.

The tests use the same recipe shape with different attribute names, units and
bounds, which is what "genre neutral" has to mean in practice: the engine's
behaviour depends on the declared attribute contract, not on what the attribute is
called. No genre fixture, no provider, no database.
"""
import pytest

from app.schemas import WorldState
from app.services.ure_composition import (
    COMPOSITION_VERSION, RecipeGraph, RecipeNode, StageWrites,
)
from app.services.ure_composition_states import compose_states
from app.services.ure_evolution import EvolutionRequest
from app.services.ure_math import Quantity


def _graph(writes=("stat",), minutes=5):
    return RecipeGraph(COMPOSITION_VERSION, "neutral",
                       (RecipeNode("grow", "evolution", minutes,
                                  StageWrites(tuple(writes)), 1),), (), 120)


def _request(attribute, unit, current, lower=0, upper=1000, rate=10, minutes=5):
    return (EvolutionRequest(
        f"{attribute}:character:hero", Quantity(current, 1, unit),
        Quantity(lower, 1, unit), Quantity(upper, 1, unit),
        Quantity(rate, 1, unit), "increase", minutes, 0, 1, 1),
        "character:hero", attribute)


CASES = [
    # (attribute, unit, start, upper, rate) -- same recipe, four vocabularies.
    ("skill", "point", 40, 1000, 10),
    ("cultivation", "realm", 40, 1000, 10),
    ("charge", "unit", 40, 1000, 10),
    ("grain", "sack", 40, 1000, 10),
]


@pytest.mark.parametrize("attribute,unit,start,upper,rate", CASES)
def test_the_same_recipe_settles_in_every_vocabulary(
        attribute, unit, start, upper, rate):
    state = WorldState(entity_attributes={"character:hero": {attribute: start}})
    composed = compose_states(
        _graph(writes=(attribute,)), state,
        {"grow": _request(attribute, unit, start, upper=upper, rate=rate)})
    assert composed.stopped is False
    assert composed.candidate_state.entity_attributes["character:hero"][attribute] \
        == start + rate * 5


@pytest.mark.parametrize("attribute,unit,start,upper,rate", CASES)
def test_the_reviewed_ceiling_binds_in_every_vocabulary(
        attribute, unit, start, upper, rate):
    """Bounds are honoured by the same code path for every attribute name."""
    state = WorldState(entity_attributes={"character:hero": {attribute: start}})
    composed = compose_states(
        _graph(writes=(attribute,)), state,
        {"grow": _request(attribute, unit, start, upper=start + 3, rate=rate)})
    assert composed.stopped is False
    # Three ticks of room: the result stops exactly at the ceiling.
    assert composed.candidate_state.entity_attributes["character:hero"][attribute] \
        == start + 3


def test_no_genre_literal_is_consulted_when_choosing_a_channel():
    """A regression guard for the removed `"iron" if ...` branch.

    The production adapter once matched output channels by a hardcoded genre
    resource. Reading the source is crude but it is the only way to assert the
    absence's persistence: a behavioural test cannot prove a literal was not used
    for a different attribute.
    """
    import io
    import pathlib
    # Resolve relative to this file so the guard holds under any cwd. The old
    # relative path only worked when pytest ran from apps/api.
    source = io.open(
        pathlib.Path(__file__).resolve().parents[1] / "app" / "services"
        / "ure_production_adapter.py", encoding="utf-8").read()
    assert '"iron"' not in source
    assert "'iron'" not in source
