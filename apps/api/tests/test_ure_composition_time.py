"""URE 2.0 U10 time model: elapsed, instant, and shared sub-intervals.

ADR-URE2-015 requires an explicit time contract:
- an elapsed stage advances the clock by its own duration
- an instant stage costs no time
- a shared_interval stage happens inside a parent elapsed interval, so it must
  not advance the clock again and must not outlive its parent
"""
import pytest

from app.services.ure_composition import (
    COMPOSITION_VERSION, RecipeGraph, RecipeNode, StageWrites,
)


def node(node_id, operation="evolution", minutes=10, writes=(), repeat=1,
         time_mode=None, parent=None):
    kwargs = {}
    if time_mode is not None:
        kwargs["time_mode"] = time_mode
    if parent is not None:
        kwargs["interval_source_node_id"] = parent
    return RecipeNode(node_id, operation, minutes, StageWrites(tuple(writes)),
                      repeat, **kwargs)


def graph(nodes, edges=()):
    return RecipeGraph(COMPOSITION_VERSION, "time-recipe", tuple(nodes),
                       tuple(edges), 720)


def test_allocation_defaults_to_instant():
    stage = node("split", "allocation", 5)
    assert stage.time_mode == "instant"
    assert stage.total_minutes == 0


def test_other_operations_default_to_elapsed():
    stage = node("grow", "evolution", 10)
    assert stage.time_mode == "elapsed"
    assert stage.total_minutes == 10


def test_instant_stage_contributes_no_time_even_with_repeat():
    stage = node("split", "allocation", 5, repeat=4)
    assert stage.total_minutes == 0


def test_shared_interval_contributes_no_extra_time():
    stage = node("tick", "evolution", 10, time_mode="shared_interval", parent="make")
    assert stage.time_mode == "shared_interval"
    assert stage.total_minutes == 0


def test_recipe_elapsed_time_is_computed_once_authoritatively():
    """30 minutes of production plus evolution inside it is still 30 minutes."""
    g = graph([
        node("make", "production", 30, writes=("iron",)),
        node("tick", "evolution", 10, writes=("stamina",),
             time_mode="shared_interval", parent="make"),
    ], [("make", "tick")])
    assert g.validate_time_model() is True
    assert g.total_elapsed_minutes() == 30


def test_shared_interval_must_name_an_existing_parent():
    g = graph([node("tick", "evolution", 10, time_mode="shared_interval",
                    parent="ghost")])
    with pytest.raises(ValueError, match="parent does not exist"):
        g.validate_time_model()


def test_shared_interval_parent_must_be_elapsed():
    g = graph([
        node("split", "allocation", 5),
        node("tick", "evolution", 3, time_mode="shared_interval", parent="split"),
    ])
    with pytest.raises(ValueError, match="must be an elapsed stage"):
        g.validate_time_model()


def test_sub_interval_cannot_exceed_its_parent():
    g = graph([
        node("make", "production", 10),
        node("tick", "evolution", 20, time_mode="shared_interval", parent="make"),
    ])
    with pytest.raises(ValueError, match="cannot exceed"):
        g.validate_time_model()


def test_shared_interval_cannot_source_itself():
    with pytest.raises(ValueError, match="cannot source itself"):
        node("tick", "evolution", 5, time_mode="shared_interval", parent="tick")


def test_non_shared_stage_may_not_declare_a_parent():
    with pytest.raises(ValueError, match="only shared intervals"):
        node("make", "production", 10, time_mode="elapsed", parent="other")


def test_sub_interval_with_repeat_must_fit_the_parent():
    # 10 minutes repeated 3 times = 30, which fits a 30-minute parent exactly.
    ok = graph([
        node("make", "production", 30),
        node("tick", "evolution", 10, repeat=3, time_mode="shared_interval",
             parent="make"),
    ])
    assert ok.validate_time_model() is True
    # One minute more and it no longer fits.
    too_long = graph([
        node("make", "production", 30),
        node("tick", "evolution", 11, repeat=3, time_mode="shared_interval",
             parent="make"),
    ])
    with pytest.raises(ValueError, match="cannot exceed"):
        too_long.validate_time_model()
