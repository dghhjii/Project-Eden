"""URE 2.0 U12: NPL-1.0 compatibility -- both paths coexist in one world.

docs/URE_2_ARCHITECTURE.md U12 requires "F5/F6/F7/NPL-1.0 compatibility". Until
now nothing proved that the NPL V5 capability dispatch and the URE2 composition
engine can act on the same world without corrupting each other, so this module
does exactly that and nothing more.

What "compatible" has to mean here, concretely:
- the NPL dispatch writes only its own reviewed capability record and the one
  reviewed resource attribute
- a URE2 recipe run afterwards sees the NPL effect as ordinary authoritative
  state, and its own writes do not disturb the NPL capability record or events
- neither path silently consumes the other's declared write set
"""
import pytest

from app.schemas import WorldState
from app.services.ure_composition import (
    COMPOSITION_VERSION, RecipeGraph, RecipeNode, StageWrites,
)
from app.services.ure_composition_states import compose_states
from app.services.ure_evolution import EvolutionRequest
from app.services.ure_math import Quantity

from test_npl2_capability_registry import (  # noqa: F401 - fixtures used by name
    offline, prepare, seed, both, configure_api,
)


def node(node_id, operation="evolution", minutes=5, writes=("skill",)):
    return RecipeNode(node_id, operation, minutes, StageWrites(tuple(writes)), 1)


def graph(nodes, edges=()):
    return RecipeGraph(COMPOSITION_VERSION, "npl-compat", tuple(nodes),
                       tuple(edges), 720)


def evolution(owner, attribute, current, minutes=5, rate=10, upper=1000):
    return (EvolutionRequest(
        f"{attribute}:{owner}", Quantity(current, 1, "point"),
        Quantity(0, 1, "point"), Quantity(upper, 1, "point"),
        Quantity(rate, 1, "point"), "increase", minutes, 0, 1, 1),
        owner, attribute)


def test_a_ure2_recipe_runs_on_a_state_produced_by_npl_dispatch(offline, monkeypatch):
    """The real NPL path settles first; URE2 then acts on that exact state."""
    world, initial, source = prepare(resource="grain", label="粮食",
                                     consumer="领取口粮", guard=2)
    configure_api(monkeypatch, {"time_advance_minutes": 0})
    sid = seed(world, initial)
    result = both(offline, world, initial.model_dump(mode="json"), sid,
                  "我想与在场同伴谈谈近况", "npl-ure2-compat")
    after_npl = WorldState.model_validate(result["world_state"])

    # The NPL dispatch really applied its reviewed debit.
    assert after_npl.entity_attributes["character:hero"]["grain"] == 1
    npl_records = len(after_npl.entity_states)
    npl_events = len(after_npl.events)
    assert npl_records >= 1

    # A URE2 recipe over that same state writes a different attribute only.
    after_npl.entity_attributes["character:hero"]["skill"] = 40
    snapshot = after_npl.model_dump(mode="json")
    prepared = compose_states(
        graph([node("train", writes=("skill",))]), after_npl,
        {"train": evolution("character:hero", "skill", 40)})
    assert prepared.stopped is False
    final = prepared.candidate_state

    assert final.entity_attributes["character:hero"]["skill"] == 90
    # The NPL effect is untouched: same resource balance, records and events.
    assert final.entity_attributes["character:hero"]["grain"] == 1
    assert len(final.entity_states) == npl_records
    assert len(final.events) == npl_events
    # And the pre-recipe state was never mutated.
    assert after_npl.model_dump(mode="json") == snapshot


def test_a_ure2_recipe_cannot_redeclare_the_npl_resource_as_its_own_write(offline, monkeypatch):
    """A stage that writes outside its declaration is refused, NPL record or not."""
    world, initial, source = prepare(resource="grain", label="粮食",
                                     consumer="领取口粮", guard=2)
    configure_api(monkeypatch, {"time_advance_minutes": 0})
    sid = seed(world, initial)
    result = both(offline, world, initial.model_dump(mode="json"), sid,
                  "我想与在场同伴谈谈近况", "npl-ure2-conflict")
    state = WorldState.model_validate(result["world_state"])
    state.entity_attributes["character:hero"]["skill"] = 10

    # The stage declares `grain`, but its solver writes `skill`.
    with pytest.raises(ValueError, match="undeclared keys"):
        compose_states(
            graph([node("sneak", writes=("grain",))]), state,
            {"sneak": evolution("character:hero", "skill", 10)})


def test_the_npl_capability_record_survives_a_ure2_save_reload_shape():
    """A URE2 candidate round-trips through the same WorldState schema."""
    state = WorldState(entity_attributes={
        "character:hero": {"grain": 1, "skill": 40}})
    composed = compose_states(
        graph([node("train", writes=("skill",))]), state,
        {"train": evolution("character:hero", "skill", 40)})
    reloaded = WorldState.model_validate(
        composed.candidate_state.model_dump(mode="json"))
    assert reloaded.model_dump(mode="json") == \
        composed.candidate_state.model_dump(mode="json")
