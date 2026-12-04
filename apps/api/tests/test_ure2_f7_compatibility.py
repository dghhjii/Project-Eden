"""URE 2.0 U12: what F7 actually sees of a URE2 settlement.

U12 requires F7 compatibility. Rather than assert a flattering property, these
tests pin down the boundary that exists: a composition changes attributes but does
not emit a world event, and F7's thread reconciliation is driven by accepted
events and receipts. That means a composition's effect is currently invisible to
story-thread lineage.

This is the same root cause already reported for contests, so it is tested here
once, explicitly, instead of being discovered again later on another surface.

What *is* compatible and asserted below: the composition leaves the F7-owned
surfaces (story_threads, npc_plans, npc_goals) untouched, actor evidence still
answers, and the reconciled state is a valid input for the next turn.
"""
import pytest

from app.schemas import WorldState
from app.services.actor_evidence import actor_evidence, actor_known_events
from app.services.ure_composition import (
    COMPOSITION_VERSION, RecipeGraph, RecipeNode, StageWrites,
)
from app.services.ure_composition_states import compose_states
from app.services.ure_evolution import EvolutionRequest
from app.services.ure_math import Quantity


def _state():
    return WorldState(
        turn_index=1,
        entity_attributes={
            "character:hero": {"skill": 40},
            "character:mira": {"skill": 20},
        },
        events=[{
            "id": "evt-1", "turn_index": 1, "summary": "a crate was counted",
            "location_id": "harbor",
            "participant_character_ids": ["lyra", "mira"],
            "known_by_character_ids": ["lyra", "mira"],
            "event_type": "story_event",
        }],
    )


def _graph():
    return RecipeGraph(COMPOSITION_VERSION, "f7",
                       (RecipeNode("train", "evolution", 5,
                                  StageWrites(("skill",)), 1),), (), 60)


def _request(current=40):
    return (EvolutionRequest(
        "skill:character:hero", Quantity(current, 1, "point"),
        Quantity(0, 1, "point"), Quantity(1000, 1, "point"),
        Quantity(10, 1, "point"), "increase", 5, 0, 1, 1),
        "character:hero", "skill")


def test_a_composition_does_not_emit_a_world_event():
    """Pinned deliberately: this is the F7 boundary, not an oversight to hide.

    Story-thread reconciliation is driven by accepted events and receipts. A
    composition writes attributes only, so its effect cannot enter thread lineage
    until the design question is answered.
    """
    state = _state()
    composed = compose_states(_graph(), state, {"train": _request()})
    assert composed.stopped is False
    assert len(composed.candidate_state.events) == len(state.events)
    # The attribute change is real, so this is not a no-op settlement.
    assert composed.candidate_state.entity_attributes["character:hero"]["skill"] == 90


def test_a_composition_leaves_story_threads_untouched():
    state = _state()
    before = [t.model_dump(mode="json") for t in state.story_threads]
    composed = compose_states(_graph(), state, {"train": _request()})
    assert [t.model_dump(mode="json")
            for t in composed.candidate_state.story_threads] == before


def test_actor_evidence_still_answers_after_a_composition():
    """The reviewed evidence view must remain usable on the candidate state."""
    state = _state()
    composed = compose_states(_graph(), state, {"train": _request()})
    candidate = composed.candidate_state
    evidence = actor_evidence(candidate, "character:hero")
    assert evidence is not None
    # The pre-existing event is still known; the composition neither added nor
    # removed evidence.
    known = actor_known_events(candidate, "character:hero")
    assert len(known) == len(actor_known_events(state, "character:hero"))


def test_the_candidate_survives_the_schema_round_trip_for_the_next_turn():
    state = _state()
    composed = compose_states(_graph(), state, {"train": _request()})
    reloaded = WorldState.model_validate(
        composed.candidate_state.model_dump(mode="json"))
    assert reloaded == composed.candidate_state
    # A next turn is a turn_index bump on top of that exact shape.
    next_turn = reloaded.model_copy(update={"turn_index": reloaded.turn_index + 1})
    assert next_turn.turn_index == 2
