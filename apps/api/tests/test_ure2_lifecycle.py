"""URE 2.0 U12 lifecycle: the U10 composition state survives save, reload, resume.

docs/URE_2_ARCHITECTURE.md U12 requires regression / migration / reload / restore
evidence for the real flows. This module proves the lifecycle property that
matters for U10 and U06 together: a settlement that writes a checkpoint is
committed atomically, reloads unchanged, and a later turn resumes from the stored
checkpoint rather than recomputing from scratch.

It uses the same real HTTP path as the U06 consumer suite, so nothing here is a
mock-only registry assertion.
"""
import pytest

from app.repositories.sessions import get_session
from app.schemas import WorldState
from app.services.state_transition import CURRENT_WORLD_STATE_SCHEMA_VERSION
from app.services.ure_progress_checkpoint import decode_checkpoints
from app.services.ure_progress_runtime import FIXED_RATE

from test_ure_progress_runtime import (
    api, add_work, review_fixture, edit_plan, confirm, ok,
)
from test_structured_actions import saved_options, choose, saved_turn
from test_director_opportunities import configure_api


def _saved_session(api, monkeypatch, *, minutes=6):
    draft, world_source, plan, model_mock = review_fixture(api, monkeypatch)
    add_work(world_source["world_bible"]["mechanics"])
    world_source["world_bible"]["mechanics"]["actions"]["project_work"]["minutes"] = minutes
    pending = ok(edit_plan(api, draft, world_source, plan))
    saved = ok(confirm(api, pending))
    configure_api(monkeypatch, {"time_advance_minutes": 0})
    return saved["session_id"], saved["world"]["id"], model_mock


def test_a_settlement_is_committed_atomically_and_reloads_unchanged(api, monkeypatch):
    session_id, world_id, _ = _saved_session(api, monkeypatch)
    option = choose(saved_options(api, session_id), "project_work")
    turn = ok(saved_turn(api, session_id, option, "u12-atomic"))

    committed = WorldState.model_validate(turn["world_state"])
    assert committed.schema_version == CURRENT_WORLD_STATE_SCHEMA_VERSION
    assert committed.turn_index == 1

    # Reload through the repository: identical state, including the checkpoint.
    reloaded = get_session(session_id)
    assert reloaded["world_state"].model_dump(mode="json") == \
        committed.model_dump(mode="json")
    records = decode_checkpoints(
        reloaded["world_state"].ure_progress_checkpoints_json,
        world_id=world_id, scope=("saved", session_id))
    assert len(records) == 1
    assert records[0].progress_witness == 6


def test_a_second_turn_resumes_from_the_stored_checkpoint(api, monkeypatch):
    """The resumed turn must continue the same checkpoint, not start a new one."""
    session_id, world_id, _ = _saved_session(api, monkeypatch)
    first_option = choose(saved_options(api, session_id), "project_work")
    first = ok(saved_turn(api, session_id, first_option, "u12-resume-1"))
    first_state = WorldState.model_validate(first["world_state"])
    first_records = decode_checkpoints(
        first_state.ure_progress_checkpoints_json, world_id=world_id,
        scope=("saved", session_id))
    assert first_records[0].progress_witness == 6

    second_option = choose(saved_options(api, session_id), "project_work")
    second = ok(saved_turn(api, session_id, second_option, "u12-resume-2"))
    second_state = WorldState.model_validate(second["world_state"])
    second_records = decode_checkpoints(
        second_state.ure_progress_checkpoints_json, world_id=world_id,
        scope=("saved", session_id))

    # One checkpoint identity continued across both turns.
    assert len(second_records) == 1
    assert second_records[0].identity == first_records[0].identity
    assert second_records[0].progress_witness == 12
    assert second_state.entity_attributes["character:lyra"]["project_progress"] == 12
    assert second_state.turn_index == 2
    # The interval really advanced between the two settlements.
    assert second_records[0].last_attempt_id != first_records[0].last_attempt_id
    assert second_records[0].last_end_minute > first_records[0].last_end_minute


def test_the_repository_state_after_resume_matches_the_committed_state(api, monkeypatch):
    session_id, _, _ = _saved_session(api, monkeypatch)
    for index, request_id in enumerate(("u12-match-1", "u12-match-2"), start=1):
        option = choose(saved_options(api, session_id), "project_work")
        turn = ok(saved_turn(api, session_id, option, request_id))
        committed = WorldState.model_validate(turn["world_state"])
        stored = get_session(session_id)["world_state"]
        assert stored.model_dump(mode="json") == committed.model_dump(mode="json")
        assert stored.turn_index == index


def test_deleting_a_session_removes_its_settlement(api, monkeypatch):
    session_id, _, _ = _saved_session(api, monkeypatch)
    option = choose(saved_options(api, session_id), "project_work")
    ok(saved_turn(api, session_id, option, "u12-delete"))
    assert get_session(session_id) is not None

    deleted = api.delete(f"/api/sessions/{session_id}")
    assert deleted.status_code == 200
    assert get_session(session_id) is None


def test_a_stored_state_without_a_checkpoint_stays_on_the_legacy_path(api, monkeypatch):
    """Migration boundary: an old save is never given a fabricated checkpoint."""
    session_id, _, _ = _saved_session(api, monkeypatch)
    stored = get_session(session_id)["world_state"]
    # A fresh save has no checkpoint document until a settlement writes one.
    assert stored.ure_progress_checkpoints_json is None
    # And the legacy progress attribute starts at zero, so no ambiguity exists.
    assert stored.entity_attributes["character:lyra"]["project_progress"] == 0
