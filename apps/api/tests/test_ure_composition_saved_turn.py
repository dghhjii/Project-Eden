"""URE 2.0 U10 through the real saved-turn HTTP path, not the executor in isolation.

ADR-URE2-012 U10-R01: a recipe must enter the runtime through reviewed
configuration and a player action, not only by a test constructing a graph. This
module drives the actual ``POST /api/sessions/{id}/turns`` path that the U06
saved consumer already proves, and asserts the real persisted result.

What this covers that the unit suites cannot:
- F2 admits the action, F3 commits one candidate, the session reloads the same
  state including the durable U06 checkpoint document
- the composition interval is charged once, from the stages actually settled
- a second identical turn is refused rather than replaying a settlement
"""
import pytest

from app.schemas import WorldState
from app.services.state_transition import CURRENT_WORLD_STATE_SCHEMA_VERSION
from app.services.ure_progress_checkpoint import decode_checkpoints
from app.services.ure_progress_runtime import FIXED_RATE

from app.repositories.sessions import get_session
from test_ure_progress_runtime import (
    api, add_work, review_fixture, edit_plan, confirm, ok,
)
from test_structured_actions import saved_options, choose, saved_turn
from test_director_opportunities import configure_api


def test_saved_turn_settles_a_reviewed_progress_action_and_reloads(
        api, monkeypatch):
    """The real saved path: one turn, one commit, one durable checkpoint."""
    draft, world_source, plan, model_mock = review_fixture(api, monkeypatch)
    add_work(world_source["world_bible"]["mechanics"])
    world_source["world_bible"]["mechanics"]["actions"]["project_work"]["minutes"] = 6
    pending = ok(edit_plan(api, draft, world_source, plan))
    saved = ok(confirm(api, pending))
    session_id = saved["session_id"]
    world_id = saved["world"]["id"]
    fake, _ = configure_api(monkeypatch, {"time_advance_minutes": 0})

    option = choose(saved_options(api, session_id), "project_work")
    turn = ok(saved_turn(api, session_id, option, "u10-real-saved-turn"))
    state = WorldState.model_validate(turn["world_state"])

    # The real schema version, and one committed turn.
    assert state.schema_version == CURRENT_WORLD_STATE_SCHEMA_VERSION
    assert state.turn_index == 1

    # The reviewed settlement really happened: output credited, input debited.
    values = state.entity_attributes["character:lyra"]
    assert values["project_progress"] == 6
    assert values["material"] == 88

    # A durable U06 checkpoint travelled inside the same atomic snapshot.
    scope = ("saved", session_id)
    records = decode_checkpoints(
        state.ure_progress_checkpoints_json, world_id=world_id, scope=scope)
    assert len(records) == 1
    assert records[0].progress_witness == 6
    assert records[0].last_end_minute == (
        (state.day_index - 1) * 1440 + state.minute_of_day)

    # The session repository returns exactly what was committed; no side table.
    reloaded = get_session(session_id)
    assert reloaded is not None
    assert reloaded["world_state"].model_dump(mode="json") == \
        state.model_dump(mode="json")

    # No provider call was needed for a reviewed local action.
    assert not fake.calls


def test_a_repeated_saved_turn_cannot_settle_the_same_progress_twice(
        api, monkeypatch):
    draft, world_source, plan, model_mock = review_fixture(api, monkeypatch)
    add_work(world_source["world_bible"]["mechanics"])
    world_source["world_bible"]["mechanics"]["actions"]["project_work"]["minutes"] = 6
    pending = ok(edit_plan(api, draft, world_source, plan))
    saved = ok(confirm(api, pending))
    session_id = saved["session_id"]
    configure_api(monkeypatch, {"time_advance_minutes": 0})

    option = choose(saved_options(api, session_id), "project_work")
    first = ok(saved_turn(api, session_id, option, "u10-replay-once"))
    first_state = WorldState.model_validate(first["world_state"])
    before = first_state.model_dump(mode="json")

    # The same request id is a duplicate, not a second settlement.
    duplicate = saved_turn(api, session_id, option, "u10-replay-once")
    assert duplicate.status_code == 409
    after = get_session(session_id)["world_state"].model_dump(mode="json")
    assert after == before
    assert get_session(session_id)["turn_count"] == 1
