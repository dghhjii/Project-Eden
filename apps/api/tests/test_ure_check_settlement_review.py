"""Bounded actual U04 endpoint settlement review; synthetic saved + ephemeral API."""
import pytest

from app.services import ure_check_grades
from test_ure_check_settlement import graded_world, event_grade
from test_structured_actions import (
    contest_saved_fixture, saved_options, ephemeral_options, choose,
    saved_turn, ephemeral_turn, assert_session_unchanged,
)
from test_local_npc_behavior import offline
from test_director_opportunities import configure_api
from app.repositories.sessions import get_session


@pytest.mark.parametrize("endpoint,grade,amount", [
    (0, "executed_failure", 1),
    (100, "success", 3),
])
def test_actual_stochastic_singleton_ignores_unreachable_unaffordable_grade(
        offline, monkeypatch, endpoint, grade, amount):
    # Real U02 condition=0 produces zero effective capability, not a failed
    # hard gate. Positive capability and both thresholds zero produce 100%.
    world = (graded_world(40, 200, "stochastic") if endpoint == 0
             else graded_world(0, 0, "stochastic"))
    mechanics = world.world_bible.mechanics
    mechanics["attributes"]["energy"]["default"] = 1
    # Keep the actual authored hard gate, but admit exactly one energy unit
    # so this isolates reachable grade affordability rather than hard gating.
    assert mechanics["actions"]["practice"]["conditions"] == [
        {"attribute": "energy", "op": "gte", "value": 5}]
    mechanics["actions"]["practice"]["conditions"][0]["value"] = 1
    if endpoint == 0:
        mechanics["attributes"]["readiness"]["default"] = 0
    else:
        settlements = mechanics["actions"]["practice"]["graded_check"]
        settlements["executed_failure"]["costs"][0]["value"] = -3
        settlements["success"]["costs"][0]["value"] = -1
    sid, snapshot = contest_saved_fixture(world)
    before = get_session(sid)
    initial = snapshot["entity_attributes"]["character:lyra"]
    assert initial["energy"] == 1 and initial["permitted"] is True
    # Both unreachable branches require more energy than actually available.
    spec = mechanics["actions"]["practice"]["graded_check"]
    assert all(-spec[key]["costs"][0]["value"] > initial["energy"]
               for key in ("executed_failure", "partial", "success") if key != grade)
    fake, _ = configure_api(monkeypatch, {"time_advance_minutes": 60})

    def forbidden(*args, **kwargs):
        pytest.fail("stochastic singleton preview or settlement must not draw")

    monkeypatch.setattr(ure_check_grades, "sample_replay", forbidden)
    saved = choose(saved_options(offline, sid), "practice")
    temporary = choose(ephemeral_options(offline, world, snapshot), "practice")
    assert_session_unchanged(sid, before)
    a = saved_turn(offline, sid, saved, "endpoint-" + str(endpoint))
    b = ephemeral_turn(offline, world, snapshot, temporary)
    assert a.status_code == b.status_code == 200, (a.text, b.text)
    for response in (a, b):
        body = response.json()
        assert body["model"] == "local-rule-engine"
        state = body["world_state"]
        expected = dict(initial)
        expected["energy"] -= 1
        expected["progress"] += amount
        assert state["entity_attributes"]["character:lyra"] == expected
        assert state["minute_of_day"] == snapshot["minute_of_day"] + amount * 5
        assert state["day_index"] == snapshot["day_index"]
        assert "minutes=" + str(amount * 5) + "；" in event_grade(state, grade)["summary"]
    assert saved_turn(offline, sid, saved, "endpoint-" + str(endpoint)).status_code == 409
    assert not fake.calls
