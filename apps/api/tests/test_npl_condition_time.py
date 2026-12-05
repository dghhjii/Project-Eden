"""N07-A: actual saved F8 clock, exact boundaries, and bounded local predicates."""
from copy import deepcopy

import pytest

from app.database import get_connection
from app.repositories.sessions import get_session
from app.schemas import WorldState
from app.services.npl_condition_time import (
    ClockCondition, ClockGroup, ClockNot, Truth, parse_clock_condition, evaluate_clock_condition,
    MAX_DEPTH, MAX_WIDTH, MAX_NODES, MAX_DAY,
)
from app.services.opportunity_rules import clock
from app.services.state_engine import create_initial_world_state
from test_director_opportunities import configure_api
from test_f6_exit_matrix import NEUTRAL, seed, ok
from test_local_npc_behavior import offline
from test_structured_actions import world_fixture, saved_options, saved_turn, choose


def leaf(op="gte", day=8, minute=0):
    return {"kind": "game_time", "op": op, "day_index": day, "minute_of_day": minute}


def parse(root):
    return parse_clock_condition({"version": 1, "root": root})


def rows():
    with get_connection() as db:
        return {name: tuple(tuple(row) for row in db.execute("SELECT * FROM " + name))
                for name in ("game_sessions", "session_turns", "worlds", "world_reviews")}


def test_read_actual_saved_clock_before_and_after_local_midnight_action(offline, monkeypatch):
    world = world_fixture()
    initial = create_initial_world_state(world, NEUTRAL).model_copy(update={
        "turn_index": 1, "day_index": 7, "minute_of_day": 1439,
        "world_time": "第 7 天 23:59"})
    sid = seed(world, initial)
    fake, calls = configure_api(monkeypatch, {"time_advance_minutes": 0})
    condition = parse({"kind": "and", "children": [
        leaf("gte"), {"kind": "not", "child": leaf("gte", 8, 1)}]})
    original = get_session(sid)["world_state"]
    before = rows()
    assert (original.day_index, original.minute_of_day) == (7, 1439)
    assert evaluate_clock_condition(condition, original) is Truth.FALSE
    assert evaluate_clock_condition(parse(leaf("lt")), original) is Truth.TRUE
    assert rows() == before
    selection = choose(saved_options(offline, sid), "inspect")
    response = ok(saved_turn(offline, sid, selection, "n07-midnight"))
    assert response["model"] == "local-rule-engine"
    loaded = get_session(sid)
    after = loaded["world_state"]
    assert (after.day_index, after.minute_of_day) == (8, 0)
    assert clock(after) - clock(original) == 1
    assert after.model_dump(mode="json") == response["world_state"]
    assert loaded["turn_count"] == 2 and not fake.calls
    committed = rows()
    assert evaluate_clock_condition(condition, after) is Truth.TRUE
    assert evaluate_clock_condition(parse(leaf("eq")), after) is Truth.TRUE
    assert evaluate_clock_condition(parse(leaf("lt")), after) is Truth.FALSE
    assert evaluate_clock_condition(condition, original) is Truth.FALSE
    assert rows() == committed
    # A stale saved snapshot is a read of that snapshot, never authorization
    # against the new turn. Binding/rechecking the consumer remains N06/N08.


@pytest.mark.parametrize("op,expected", [
    ("eq", True), ("ne", False), ("lt", False), ("lte", True),
    ("gt", False), ("gte", True),
])
def test_all_exact_comparisons_and_unknown(op, expected):
    condition = parse(leaf(op))
    state = WorldState(day_index=8, minute_of_day=0, world_time="not a clock")
    original = state.model_dump(mode="json")
    assert evaluate_clock_condition(condition, state) is (Truth.TRUE if expected else Truth.FALSE)
    assert evaluate_clock_condition(condition, None) is Truth.UNKNOWN
    assert state.model_dump(mode="json") == original


@pytest.mark.parametrize("kind,expected", [("and", Truth.FALSE), ("or", Truth.TRUE)])
def test_boolean_group_and_unknown_not(kind, expected):
    root = {"kind": kind, "children": [leaf("eq"), leaf("ne")]}
    condition = parse(root)
    negated = parse({"kind": "not", "child": root})
    state = WorldState(day_index=8, minute_of_day=0)
    assert evaluate_clock_condition(condition, state) is expected
    assert evaluate_clock_condition(negated, state) is (
        Truth.FALSE if expected is Truth.TRUE else Truth.TRUE)
    assert evaluate_clock_condition(condition, None) is Truth.UNKNOWN
    assert evaluate_clock_condition(negated, None) is Truth.UNKNOWN
    assert evaluate_clock_condition(parse({"kind": "not", "child": leaf("eq")}), None) is Truth.UNKNOWN


@pytest.mark.parametrize("fault", [
    {"version": True, "root": leaf()}, {"version": 2, "root": leaf()},
    {"version": 1, "root": leaf(day=True)}, {"version": 1, "root": leaf(day=0)},
    {"version": 1, "root": leaf(day=MAX_DAY + 1)},
    {"version": 1, "root": leaf(minute=1440)},
    {"version": 1, "root": leaf(minute="0")},
    {"version": 1, "root": leaf(op="eval")},
    {"version": 1, "root": dict(leaf(), code="arbitrary")},
    {"version": 1, "root": {"kind": "and", "children": []}},
    {"version": 1, "root": {"kind": "or", "children": [leaf()] * (MAX_WIDTH + 1)}},
    {"version": 1, "root": {"kind": "not", "child": leaf(), "extra": 1}},
])
def test_reject_bad_contract(fault):
    with pytest.raises(ValueError):
        parse_clock_condition(fault)


def test_bounds_cycle_and_all_branches_validated():
    root = leaf()
    for _ in range(MAX_DEPTH - 1):
        root = {"kind": "not", "child": root}
    parse(root)
    with pytest.raises(ValueError):
        parse({"kind": "not", "child": root})
    wide = {"kind": "and", "children": [
        {"kind": "or", "children": [leaf()] * MAX_WIDTH} for _ in range(MAX_WIDTH)]}
    assert 1 + MAX_WIDTH * (1 + MAX_WIDTH) > MAX_NODES
    with pytest.raises(ValueError):
        parse(wide)
    cycle = {"kind": "not"}
    cycle["child"] = cycle
    with pytest.raises(ValueError):
        parse(cycle)
    for kind, comparison in (("and", "ne"), ("or", "eq")):
        root = {"kind": kind, "children": [leaf(comparison), leaf(op="bad")]}
        with pytest.raises(ValueError):
            parse(root)
    valid = parse(leaf("eq"))
    forged = ClockCondition(1, ClockGroup("or", (valid.root, ClockNot("bad"))))
    with pytest.raises(ValueError):
        evaluate_clock_condition(forged, WorldState(day_index=8, minute_of_day=0))


def test_corrupt_typed_snapshot_fails_closed_and_max_operand():
    condition = parse(leaf("eq", MAX_DAY, 1439))
    assert evaluate_clock_condition(condition, WorldState(day_index=MAX_DAY, minute_of_day=1439)) is Truth.TRUE
    for bad in ({"day_index": True}, {"day_index": 0}, {"minute_of_day": 1440},
                {"minute_of_day": "0"}):
        with pytest.raises(ValueError):
            evaluate_clock_condition(condition, WorldState().model_copy(update=bad))
    assert evaluate_clock_condition(condition, None) is Truth.UNKNOWN
