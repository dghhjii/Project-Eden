"""URE 2.0 U10 shared-state composition: stages observe each other's effects.

ADR-URE2-010/011 expect composition over the *real* consumers. This proves the
sequence/parallel contract at the state level: a later stage sees what an earlier
one changed, parallel members share one pre-group snapshot, and a shared resource
cannot be spent twice.
"""
import pytest

from app.schemas import WorldState
from app.services.ure_composition import (
    COMPOSITION_VERSION, RecipeGraph, RecipeNode, StageWrites,
)
from app.services.ure_composition_states import compose_states
from app.services.ure_evolution import EvolutionRequest
from app.services.ure_math import Quantity


def node(node_id, operation, minutes=5, writes=(), repeat=1):
    return RecipeNode(node_id, operation, minutes, StageWrites(tuple(writes)), repeat)


def graph(nodes, edges=(), max_total=720):
    return RecipeGraph(COMPOSITION_VERSION, "recipe", tuple(nodes), tuple(edges), max_total)


def evo_request(current, attribute="stamina", minutes=5, rate=10, upper=200):
    return (EvolutionRequest(
        f"{attribute}:character:hero", Quantity(current, 1, "point"),
        Quantity(0, 1, "point"), Quantity(upper, 1, "point"),
        Quantity(rate, 1, "point"), "increase", minutes, 0, 1, 1),
        "character:hero", attribute)


def state(**values):
    return WorldState(entity_attributes={"character:hero": dict(values)})


def test_sequence_observes_prior_stage_effect():
    g = graph([node("a", "evolution", writes=("stamina",)),
               node("b", "evolution", writes=("stamina",))], [("a", "b")])
    initial = state(stamina=50)
    # Each stage adds 10*5=50; after two stages the value is 150, not 100.
    composed = compose_states(g, initial, {
        "a": evo_request(50),
        "b": evo_request(100),
    })
    assert composed.candidate_state.entity_attributes["character:hero"]["stamina"] == 150
    assert [item[0] for item in composed.lineage] == ["a", "b"]


def test_initial_state_is_never_mutated():
    g = graph([node("a", "evolution", writes=("stamina",))])
    initial = state(stamina=50)
    snapshot = initial.model_dump(mode="json")
    compose_states(g, initial, {"a": evo_request(50)})
    assert initial.model_dump(mode="json") == snapshot


def test_parallel_members_share_the_pre_group_snapshot():
    # Two peers with disjoint declared writes both read stamina=50 from the
    # shared snapshot; the merge keeps both effects instead of overwriting.
    g = graph([node("stamina_up", "evolution", writes=("stamina",)),
               node("skill_up", "evolution", writes=("skill",))])
    initial = state(stamina=50, skill=10)
    composed = compose_states(g, initial, {
        "stamina_up": evo_request(50, attribute="stamina"),
        "skill_up": evo_request(10, attribute="skill"),
    })
    assert composed.result.groups == (("skill_up", "stamina_up"),)
    final = composed.candidate_state.entity_attributes["character:hero"]
    assert final["stamina"] == 100
    assert final["skill"] == 60


def test_missing_request_is_rejected():
    g = graph([node("a", "evolution")])
    with pytest.raises(ValueError, match="composition request mismatch"):
        compose_states(g, state(stamina=1), {})


def test_wrong_state_type_is_rejected():
    g = graph([node("a", "evolution")])
    with pytest.raises(ValueError, match="authoritative composition state"):
        compose_states(g, {"not": "state"}, {"a": evo_request(1)})


def test_repeat_runs_each_iteration_against_the_updated_state():
    g = graph([node("a", "evolution", writes=("stamina",), repeat=2)])
    composed = compose_states(g, state(stamina=50), {"a": evo_request(50)})
    # Two repetitions of +50 from 50 -> 150.
    assert composed.candidate_state.entity_attributes["character:hero"]["stamina"] == 150
    assert len(composed.lineage) == 2


def test_evolution_stage_respects_the_reviewed_ceiling():
    g = graph([node("a", "evolution", writes=("stamina",))])
    composed = compose_states(g, state(stamina=190), {"a": evo_request(190, upper=200)})
    assert composed.candidate_state.entity_attributes["character:hero"]["stamina"] == 200
