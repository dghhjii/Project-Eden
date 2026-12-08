"""URE 2.0 U10: composition nodes settle on real absolute game intervals.

A composition that contains an evolution node used to call the stateless
consumer, so a fractional reviewed rate restarted from zero every turn and could
never reach a whole tick. The graph now binds each evolution node instance to the
authoritative absolute interval it actually occupies: the recipe start, plus the
accepted offset of every earlier elapsed stage and every earlier repeat.
"""
import json

import pytest

from app.schemas import WorldState
from app.services.ure_composition import (
    COMPOSITION_VERSION, RecipeGraph, RecipeNode, StageWrites,
)
from app.services.ure_composition_states import compose_states
from app.services.ure_evolution_checkpoint import (
    CARRY_KEY, read_carry, read_interval, reviewed_evolution_request,
)
from app.services.rule_engine import RulePackage


def _spec(**overrides):
    value = {
        "version": 1, "owner_key": "character:hero", "attribute": "craft",
        "unit": "tick", "lower_ticks": 0, "upper_ticks": 1000,
        "rate_ticks_per_minute": 5, "rate_scale": 10, "direction": "increase",
    }
    value.update(overrides)
    return RulePackage.model_validate({
        "version": 1,
        "attributes": {"craft": {"label": "c", "kind": "integer", "default": 50,
                                 "minimum": 0, "maximum": 1000, "unit": "tick"},
                       "focus": {"label": "f", "kind": "integer", "default": 10,
                                 "minimum": 0, "maximum": 1000, "unit": "tick"}},
        "actions": {"practice": {"label": "Practice", "minutes": 1,
                                 "reviewed_evolution": value}},
    }).actions["practice"].reviewed_evolution


def _node(node_id, minutes=1, repeat=1, attribute="craft", time_mode=None,
          parent=None):
    kwargs = {}
    if time_mode is not None:
        kwargs["time_mode"] = time_mode
    if parent is not None:
        kwargs["interval_source_node_id"] = parent
    return RecipeNode(node_id, "evolution", minutes,
                      StageWrites((attribute,)), repeat, **kwargs)


def _graph(nodes, edges=(), ceiling=720):
    return RecipeGraph(COMPOSITION_VERSION, "interval-recipe", tuple(nodes),
                       tuple(edges), ceiling)


def _request(current=50, minutes=1, attribute="craft"):
    return (reviewed_evolution_request(_spec(attribute=attribute),
                                      current=current, minutes=minutes),
            "character:hero", attribute)


def _state(craft=50, focus=10):
    return WorldState(entity_attributes={
        "character:hero": {"craft": craft, "focus": focus}})


def test_a_second_turn_continues_the_carry_instead_of_restarting_it():
    first = compose_states(_graph([_node("train")]), _state(),
                           {"train": _request()}, interval_start_minute=480)
    assert first.candidate_state.entity_attributes["character:hero"]["craft"] == 50
    assert read_carry(first.candidate_state, "character:hero", "craft") == (5, 10)
    assert read_interval(first.candidate_state, "character:hero", "craft") == (480, 481)

    second = compose_states(_graph([_node("train")]),
                            first.candidate_state, {"train": _request()},
                            interval_start_minute=481)
    # The persisted remainder produced exactly one whole tick this turn.
    assert second.candidate_state.entity_attributes["character:hero"]["craft"] == 51
    assert read_carry(second.candidate_state, "character:hero", "craft") == (0, 10)
    assert read_interval(second.candidate_state, "character:hero", "craft") == (481, 482)


def test_a_repeat_gets_distinct_adjacent_intervals():
    composed = compose_states(_graph([_node("train", repeat=3)]), _state(),
                              {"train": _request(minutes=1)},
                              interval_start_minute=100)
    # Three 1-minute intervals at 0.5/min: 0.5 + 0.5 + 0.5 = 1.5, so exactly one
    # whole tick and a retained half tick. A stateless restart would give zero.
    assert composed.candidate_state.entity_attributes["character:hero"]["craft"] == 51
    assert read_carry(composed.candidate_state, "character:hero", "craft") == (5, 10)
    # The document records the most recently accepted instance; the overlap guard
    # therefore rejects any reuse of the last minute, while earlier ones are
    # already charged and cannot be reached again.
    assert read_interval(composed.candidate_state, "character:hero", "craft") == (102, 103)


def test_a_later_stage_starts_after_the_earlier_accepted_interval():
    graph = _graph([_node("first", minutes=2), _node("second", minutes=1)],
                   [("first", "second")])
    composed = compose_states(graph, _state(),
                              {"first": _request(minutes=2),
                               "second": _request(minutes=1)},
                              interval_start_minute=10)
    # 2 minutes at 0.5 = +1 tick with 0 carry; then 1 minute = carry 5.
    assert composed.candidate_state.entity_attributes["character:hero"]["craft"] == 51
    assert read_interval(composed.candidate_state, "character:hero", "craft") == (12, 13)
    assert read_carry(composed.candidate_state, "character:hero", "craft") == (5, 10)


def test_parallel_peers_share_the_same_interval_start():
    from test_source_claim_integrity import fixture
    world, _ = fixture()
    graph = _graph([_node("a", attribute="craft"), _node("b", attribute="focus")])
    composed = compose_states(
        graph, _state(),
        {"a": _request(attribute="craft"), "b": _request(current=10, attribute="focus")},
        interval_start_minute=200, world=world, checkpoint_scope=("saved", "s"))
    assert composed.result.groups[0] == ("a", "b")
    document = json.loads(composed.candidate_state.ure_evolution_checkpoints_json)
    entries = document[CARRY_KEY]
    # Both peers occupy the same minute; the identity-keyed merge keeps both.
    assert set(entries) == {"character:hero|craft", "character:hero|focus"}
    assert entries["character:hero|craft"]["interval_start_minute"] == 200
    assert entries["character:hero|focus"]["interval_start_minute"] == 200
    # A composition never invents a U06 checkpoint.
    assert composed.candidate_state.ure_progress_checkpoints_json is None


def test_a_shared_interval_stage_cannot_evolve_its_parents_own_target():
    """One owner|attribute may not integrate the same minutes twice.

    A shared child occupies part of its parent's already-booked window. If the
    child evolves the same target, the parent has already integrated those exact
    absolute minutes, so the child would credit them a second time. The single
    interval identity refuses that instead of silently reusing the window.
    """
    graph = _graph([_node("work", minutes=4),
                    _node("tick", minutes=1, time_mode="shared_interval",
                          parent="work")],
                   [("work", "tick")])
    with pytest.raises(ValueError, match="evolution interval"):
        compose_states(
            graph, _state(),
            {"work": _request(minutes=4), "tick": _request(minutes=1)},
            interval_start_minute=60)


def test_a_shared_interval_stage_settles_inside_its_parents_window():
    """A different target may lawfully use the same window without more time."""
    graph = _graph([_node("work", minutes=4, attribute="craft"),
                    _node("tick", minutes=1, attribute="focus",
                          time_mode="shared_interval", parent="work")],
                   [("work", "tick")])
    composed = compose_states(
        graph, _state(),
        {"work": _request(minutes=4, attribute="craft"),
         "tick": _request(current=10, minutes=1, attribute="focus")},
        interval_start_minute=60)
    hero = composed.candidate_state.entity_attributes["character:hero"]
    # craft: 4 min at 0.5 = +2 ticks. focus: 1 min at 0.5 = carry only.
    assert hero["craft"] == 52
    assert hero["focus"] == 10
    # The child spends part of the parent's window; the recipe still costs 4.
    assert composed.result.elapsed_minutes == 4
    entries = json.loads(
        composed.candidate_state.ure_evolution_checkpoints_json)[CARRY_KEY]
    assert entries["character:hero|craft"]["interval_start_minute"] == 60
    assert entries["character:hero|focus"]["interval_start_minute"] == 60


def test_without_a_clock_the_detached_solver_behaviour_is_unchanged():
    """Every pre-existing detached caller passes no clock and keeps its contract."""
    composed = compose_states(_graph([_node("train")]), _state(),
                              {"train": _request()})
    # The stateless solver applies the effect and writes no checkpoint document,
    # exactly as before this feature.
    assert composed.candidate_state.entity_attributes["character:hero"]["craft"] == 50
    assert composed.candidate_state.ure_evolution_checkpoints_json is None
    assert read_carry(composed.candidate_state, "character:hero", "craft") == (0, 1)
