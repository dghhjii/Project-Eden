"""U06 saved Progress Work consumer: F2/F3 acceptance and atomic session reload."""
from app.services.state_transition import CURRENT_WORLD_STATE_SCHEMA_VERSION
from app.repositories.sessions import get_session
from app.schemas import WorldState
from app.services.ure_progress_checkpoint import decode_checkpoints
from app.services.ure_progress_saved_consumer import prepare_saved_progress_candidate
from app.services.ure_progress_runtime import FIXED_RATE
from test_ure_progress_runtime import (
    api, add_work, review_fixture, edit_plan, confirm, ok, context,
)
from test_structured_actions import saved_options, choose, saved_turn
from test_director_opportunities import configure_api


def test_saved_progress_work_checkpoint_is_committed_reloaded_and_resumed(api, monkeypatch):
    draft, world_source, plan, model_mock = review_fixture(api, monkeypatch)
    add_work(world_source["world_bible"]["mechanics"])
    world_source["world_bible"]["mechanics"]["actions"]["project_work"]["minutes"] = 6
    pending = ok(edit_plan(api, draft, world_source, plan))
    saved = ok(confirm(api, pending))
    session_id = saved["session_id"]
    world_id = saved["world"]["id"]
    fake, _ = configure_api(monkeypatch, {"time_advance_minutes": 0})

    first_option = choose(saved_options(api, session_id), "project_work")
    first = ok(saved_turn(api, session_id, first_option, "u06-progress-first"))
    first_state = WorldState.model_validate(first["world_state"])
    scope = ("saved", session_id)
    first_checkpoints = decode_checkpoints(
        first_state.ure_progress_checkpoints_json, world_id=world_id, scope=scope,
    )
    assert first_state.schema_version == CURRENT_WORLD_STATE_SCHEMA_VERSION
    assert first_state.turn_index == 1
    assert first_state.entity_attributes["character:lyra"]["project_progress"] == 6
    assert first_state.entity_attributes["character:lyra"]["material"] == 88
    assert len(first_checkpoints) == 1
    first_checkpoint = first_checkpoints[0]
    assert first_checkpoint.progress_witness == 6
    assert first_checkpoint.carry == 0
    assert first_checkpoint.last_end_minute == (first_state.day_index - 1) * 1440 + first_state.minute_of_day

    # The existing session repository returns the checkpoint from the saved
    # WorldState JSON; no side table or runtime-metadata store is involved.
    reloaded = get_session(session_id)
    assert reloaded is not None
    assert reloaded["world_state"].model_dump(mode="json") == first_state.model_dump(mode="json")

    second_option = choose(saved_options(api, session_id), "project_work")
    second = ok(saved_turn(api, session_id, second_option, "u06-progress-second"))
    second_state = WorldState.model_validate(second["world_state"])
    second_checkpoints = decode_checkpoints(
        second_state.ure_progress_checkpoints_json, world_id=world_id, scope=scope,
    )
    assert second_state.turn_index == 2
    assert second_state.entity_attributes["character:lyra"]["project_progress"] == 12
    assert second_state.entity_attributes["character:lyra"]["material"] == 76
    assert second_checkpoints[0].progress_witness == 12
    assert second_checkpoints[0].last_end_minute == (second_state.day_index - 1) * 1440 + second_state.minute_of_day
    assert second_checkpoints[0].last_attempt_id != first_checkpoint.last_attempt_id
    ui=ok(api.get(f"/api/sessions/{session_id}/ui-information?settlements=true"))
    assert ui["revision"]==2
    project,=ui["projects"]
    assert {"label":"当前实际进度","value":"12 tick"} in project["rows"]
    assert {"label":"最近结算的进度","value":"12"} in project["rows"]
    assert [r["id"] for r in ui["settlements"]]==["turn-2-rule-project_work","turn-1-rule-project_work"]
    assert all(any(row["label"]=="真实已接受事件" for row in r["rows"]) for r in ui["settlements"])
    assert get_session(session_id)["world_state"].model_dump(mode="json") == second_state.model_dump(mode="json")

    # A duplicate request ID cannot append a second progress settlement.
    duplicate = saved_turn(api, session_id, second_option, "u06-progress-second")
    assert duplicate.status_code == 409
    assert get_session(session_id)["world_state"].model_dump(mode="json") == second_state.model_dump(mode="json")
    assert get_session(session_id)["turn_count"] == 2
    assert not fake.calls
    assert len(model_mock.calls) == 1


def test_nonzero_legacy_progress_without_checkpoint_is_not_silently_migrated():
    world, state, request, proposal, _ = context(policy=FIXED_RATE)
    state.entity_attributes["character:lyra"]["project_progress"] = 5
    original = state.model_dump(mode="json")
    result = prepare_saved_progress_candidate(
        world, state, request, proposal, scope=("saved", "legacy-session"),
    )
    assert result is None
    assert state.model_dump(mode="json") == original


def test_false_reviewed_actor_condition_does_not_create_or_write_checkpoint():
    world, state, request, proposal, _ = context(policy=FIXED_RATE)
    world.world_bible.mechanics["actions"]["project_work"]["conditions"] = [
        {"role": "actor", "attribute": "aptitude", "op": "gte", "value": 50},
    ]
    state.entity_attributes["character:lyra"]["aptitude"] = 49
    original = state.model_dump(mode="json")
    result = prepare_saved_progress_candidate(
        world, state, request, proposal, scope=("saved", "synthetic-session"),
    )
    assert result is not None
    assert result.status == "blocked" and result.elapsed_minutes == 0
    assert result.writes == ()
    assert result.state.model_dump(mode="json") == original
    assert state.model_dump(mode="json") == original


def test_malformed_saved_checkpoint_fails_closed_without_mutation():
    world, state, request, proposal, _ = context(policy=FIXED_RATE)
    state.ure_progress_checkpoints_json = "{not canonical json"
    original = state.model_dump(mode="json")
    try:
        prepare_saved_progress_candidate(
            world, state, request, proposal, scope=("saved", "synthetic-session"),
        )
    except ValueError:
        pass
    else:
        raise AssertionError("malformed saved checkpoint must be rejected")
    assert state.model_dump(mode="json") == original


def test_f3_mismatch_rejects_entire_saved_turn_without_append(api, monkeypatch):
    draft, world_source, plan, _ = review_fixture(api, monkeypatch)
    add_work(world_source["world_bible"]["mechanics"])
    world_source["world_bible"]["mechanics"]["actions"]["project_work"]["minutes"] = 6
    pending = ok(edit_plan(api, draft, world_source, plan))
    saved = ok(confirm(api, pending))
    session_id = saved["session_id"]
    configure_api(monkeypatch, {"time_advance_minutes": 0})
    option = choose(saved_options(api, session_id), "project_work")

    import app.services.ure_progress_saved_consumer as saved_consumer
    original_prepare = saved_consumer.prepare_saved_progress_candidate
    calls = {"count": 0}

    def corrupt_only_f3_candidate(*args, **kwargs):
        calls["count"] += 1
        candidate = original_prepare(*args, **kwargs)
        if calls["count"] == 2 and candidate is not None:
            candidate.state.ure_progress_checkpoints_json = "[]"
        return candidate

    monkeypatch.setattr(
        saved_consumer, "prepare_saved_progress_candidate", corrupt_only_f3_candidate,
    )
    before = get_session(session_id)
    response = saved_turn(api, session_id, option, "u06-progress-f3-mismatch")
    after = get_session(session_id)

    assert response.status_code == 409
    assert calls["count"] == 2
    assert after["world_state"].model_dump(mode="json") == before["world_state"].model_dump(mode="json")
    assert after["turn_count"] == before["turn_count"] == 0
    assert after["history"] == before["history"]
