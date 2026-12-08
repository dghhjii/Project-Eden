"""URE 2.0 U11: a reviewed composition settles on the ephemeral path too.

docs/URE_2_ARCHITECTURE.md U11 requires "actual saved and ephemeral API, not
mock-only registry tests" for new composition success. The saved path is covered
by test_ure_composition_saved_turn; this module covers the ephemeral one, which
travels through POST /api/game/turn with scope ("ephemeral", "ephemeral").

The two paths differ in more than the URL: an ephemeral turn carries its own world
state in the request, has no session repository, and must not leave anything
behind. Those are the properties asserted here.
"""
from app.schemas import WorldDefinition, WorldState
from app.services.state_transition import CURRENT_WORLD_STATE_SCHEMA_VERSION
from app.services.ure_progress_checkpoint import decode_checkpoints
from app.services.ure_progress_runtime import FIXED_RATE

from test_ure_progress_runtime import api, add_work, review_fixture, edit_plan, confirm, ok
from test_structured_actions import ephemeral_options, ephemeral_turn, choose
from test_director_opportunities import configure_api

SCOPE = ("ephemeral", "ephemeral")


def _reviewed_world(api, monkeypatch, *, minutes=6):
    """A reviewed world plus one ready snapshot, typed for the ephemeral helpers."""
    draft, world_source, plan, model_mock = review_fixture(api, monkeypatch)
    add_work(world_source["world_bible"]["mechanics"])
    world_source["world_bible"]["mechanics"]["actions"]["project_work"]["minutes"] = minutes
    pending = ok(edit_plan(api, draft, world_source, plan))
    saved = ok(confirm(api, pending))
    configure_api(monkeypatch, {"time_advance_minutes": 0})
    return (WorldDefinition.model_validate(saved["world"]),
            saved["world_state"])


def test_an_ephemeral_turn_settles_a_reviewed_progress_action(api, monkeypatch):
    world, snapshot = _reviewed_world(api, monkeypatch)

    options = ephemeral_options(api, world, snapshot)
    selection = choose(options, "project_work")
    turn = ok(ephemeral_turn(api, world, snapshot, selection,
                             request_id="u11-ephemeral-once"))
    state = WorldState.model_validate(turn["world_state"])

    assert state.schema_version == CURRENT_WORLD_STATE_SCHEMA_VERSION
    values = state.entity_attributes["character:lyra"]
    assert values["project_progress"] == 6
    assert values["material"] == 88

    # U06 checkpoints are saved-only by design. The executor gates the U06
    # consumer on replay_scope[0] == "saved" (action_executor.py:803), so an
    # ephemeral turn settles through the legacy Work-v1 path and must NOT produce
    # a checkpoint document. Asserting one here would have described behaviour
    # this path does not have, and would have hidden a real design boundary.
    assert state.ure_progress_checkpoints_json is None
    records = decode_checkpoints(
        state.ure_progress_checkpoints_json, world_id=world.id, scope=SCOPE)
    assert records == ()


def test_an_ephemeral_turn_does_not_mutate_the_supplied_snapshot(api, monkeypatch):
    """The caller's snapshot is an input, not a buffer to write into."""
    world, snapshot = _reviewed_world(api, monkeypatch)
    before = WorldState.model_validate(snapshot).model_dump(mode="json")

    options = ephemeral_options(api, world, snapshot)
    selection = choose(options, "project_work")
    ok(ephemeral_turn(api, world, snapshot, selection,
                      request_id="u11-ephemeral-pure"))

    after = WorldState.model_validate(snapshot).model_dump(mode="json")
    assert after == before


def test_the_ephemeral_candidate_round_trips_through_the_schema(api, monkeypatch):
    world, snapshot = _reviewed_world(api, monkeypatch)
    options = ephemeral_options(api, world, snapshot)
    selection = choose(options, "project_work")
    turn = ok(ephemeral_turn(api, world, snapshot, selection,
                             request_id="u11-ephemeral-reload"))
    state = WorldState.model_validate(turn["world_state"])
    assert WorldState.model_validate(state.model_dump(mode="json")) == state


def test_an_ephemeral_replay_is_deterministic_from_the_same_snapshot(api, monkeypatch):
    """Ephemeral turns have no store, so replay safety is determinism, not a 409.

    The saved path rejects a duplicate request id because a session row is the
    record of what already committed. An ephemeral turn carries its own snapshot
    and persists nothing, so the same inputs must simply produce the same result.
    Asserting a 409 here would have described behaviour the path does not have.
    """
    world, snapshot = _reviewed_world(api, monkeypatch)
    options = ephemeral_options(api, world, snapshot)
    selection = choose(options, "project_work")
    first = ok(ephemeral_turn(api, world, snapshot, selection,
                              request_id="u11-ephemeral-dup"))
    again = ok(ephemeral_turn(api, world, snapshot, selection,
                              request_id="u11-ephemeral-dup"))
    first_state = WorldState.model_validate(first["world_state"])
    again_state = WorldState.model_validate(again["world_state"])
    assert first_state.model_dump(mode="json") == again_state.model_dump(mode="json")
    assert first_state.entity_attributes["character:lyra"]["project_progress"] == 6
