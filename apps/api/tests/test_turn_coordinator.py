"""F4-A: common candidate execution without real provider or user save."""
import asyncio

import pytest
from fastapi.testclient import TestClient

from app import main as main_module
from app.domain.runtime import SessionRuntimeMetadata
from app.repositories.sessions import create_session, get_session
from app.schemas import CacheMetrics, GameTurnRequest, StateDelta
from app.services.decision_router import ActionRoute
from app.services.turn_coordinator import coordinate_turn
from app.services.usage_tracking import append_model_usage, append_runtime_usage
from test_source_claim_integrity import fixture, story
from test_state_engine import make_opening


@pytest.fixture(autouse=True)
def isolated_environment(tmp_path, monkeypatch):
    monkeypatch.setenv("EDEN_DATABASE_PATH", str(tmp_path / "coordinator.db"))
    monkeypatch.setenv("EDEN_BUDGET_ENABLED", "true")
    monkeypatch.setenv("EDEN_SESSION_BUDGET_USD", "10")
    for prefix in ("EDEN_PRIMARY", "EDEN_JEV"):
        for suffix in ("_INPUT_USD_PER_MILLION", "_OUTPUT_USD_PER_MILLION",
                       "_CACHED_INPUT_USD_PER_MILLION"):
            monkeypatch.setenv(prefix + suffix, "")


@pytest.mark.parametrize("case", [
    "normal", "budget_blocked", "social_usage", "wrong_revision",
    "story_exception", "social_exception", "route_cost", "route_unavailable",
    "route_budget_skipped",
])
def test_common_pipeline_and_legacy_route_policy(monkeypatch, case):
    world, _ = fixture()
    created = create_session(world, make_opening())
    sid = created["session_id"]
    initial = get_session(sid)
    calls = []
    invocations = []
    real_coordinator = coordinate_turn

    async def spy(request, **kwargs):
        invocations.append((request.world_state.turn_index, kwargs.get("runtime_metadata") is not None))
        return await real_coordinator(request, **kwargs)

    async def route(request, *, runtime_metadata):
        calls.append(("route", runtime_metadata.total_calls))
        return ActionRoute(
            mode="deepseek",
            reason={"route_unavailable": "jev_unavailable",
                    "route_budget_skipped": "budget_skipped_jev"}.get(case, "test"),
            estimated_cost_usd=0.1 if case == "route_cost" else None,
        )

    async def direct(request, *, runtime_metadata=None):
        calls.append(("story", request.world_state.model_usage_total_calls))
        if case == "story_exception":
            raise RuntimeError("fake story failure")
        blocked = case == "budget_blocked"
        return (
            make_opening(),
            StateDelta.model_validate({"time_advance_minutes": 0, "events": [story("primary")]}),
            "budget-fallback" if blocked else "fake-story",
            CacheMetrics(budget_blocked=blocked, estimated_cost_usd=0.25),
        )

    async def social(world, previous, state, turn_index, *, runtime_metadata=None):
        calls.append(("social", state.model_usage_total_calls))
        if case == "social_exception":
            raise RuntimeError("fake social failure")
        if case == "wrong_revision":
            return state.model_copy(update={"turn_index": previous.turn_index}), []
        if case == "social_usage":
            kwargs = dict(turn_index=turn_index, provider="jev", task_type="social_simulation",
                          model="fake-jev", usage=None, estimated_cost_usd=0.05)
            if runtime_metadata is None:
                append_model_usage(state, **kwargs)
            else:
                append_runtime_usage(runtime_metadata, **kwargs)
                # The final projection must preserve the ledger, not this
                # stale compatibility view returned by the background adapter.
                state.model_usage_total_calls = 0
            return state, ["fake social warning"]
        return state, []

    monkeypatch.setattr(main_module, "coordinate_turn", spy)
    monkeypatch.setattr(main_module, "route_player_action", route)
    monkeypatch.setattr(main_module, "direct_story_turn", direct)
    monkeypatch.setattr(main_module, "run_jev_social_simulation", social)
    client = TestClient(main_module.app, raise_server_exceptions=False)
    saved_url = f"/api/sessions/{sid}/turns"
    saved_payload = {"player_action": "核验", "request_id": "shared"}
    ephemeral = client.post("/api/game/turn", json={
        "world": world.model_dump(mode="json"), "world_state": initial["world_state"].model_dump(mode="json"),
        "history": [], "player_action": "核验",
    })
    saved = client.post(saved_url, json=saved_payload)
    assert invocations == [(0, False), (0, True)]
    expected = 409 if case == "wrong_revision" else 500 if case.endswith("_exception") else 200
    assert ephemeral.status_code == saved.status_code == expected, (ephemeral.text, saved.text)
    expected_calls = ["story"]
    if case not in {"budget_blocked", "story_exception"}:
        expected_calls.append("social")
    assert [name for name, _ in calls] == expected_calls + ["route"] + expected_calls
    if expected != 200:
        loaded = get_session(sid)
        assert loaded["turn_count"] == 0
        assert loaded["world_state"] == initial["world_state"]
        assert loaded["runtime_metadata"] == initial["runtime_metadata"]
        if expected == 409:
            assert ephemeral.json()["detail"] == saved.json()["detail"]
        # Failed candidates never consume the request identity. A fresh attempt
        # reaches routing again rather than being rejected by preflight.
        assert client.post(saved_url, json=saved_payload).status_code == expected
        assert [name for name, _ in calls].count("route") == 2
        return

    ephemeral_data, saved_data = ephemeral.json(), saved.json()
    for field in ("turn", "model", "cache"):
        assert ephemeral_data[field] == saved_data[field]
    if case == "route_cost":
        assert saved_data["world_state"]["model_usage_total_calls"] == 2
        assert ephemeral_data["world_state"]["model_usage_total_calls"] == 1
        assert [entry["task_type"] for entry in saved_data["world_state"]["model_usage"]] == [
            "action_routing", "story_turn",
        ]
        assert calls == [("story", 0), ("social", 1), ("route", 0), ("story", 1), ("social", 2)]
    else:
        assert ephemeral_data["world_state"] == saved_data["world_state"]
    if case in {"route_unavailable", "route_budget_skipped"}:
        assert len(saved_data["state_warnings"]) == len(ephemeral_data["state_warnings"]) + 1
    else:
        assert ephemeral_data["state_warnings"] == saved_data["state_warnings"]
    if case == "budget_blocked":
        assert saved_data["world_state"]["model_usage_total_calls"] == 0
        assert any("暂停后台 JEV" in w for w in saved_data["state_warnings"])
    if case == "social_usage":
        assert saved_data["world_state"]["model_usage_total_calls"] == 2
        assert saved_data["world_state"]["budget_spent_usd"] == pytest.approx(0.30)
    loaded = get_session(sid)
    assert loaded["world_state"].model_dump(mode="json") == saved_data["world_state"]
    assert loaded["current_turn"].model_dump(mode="json") == saved_data["turn"]
    assert loaded["runtime_metadata"].total_calls == saved_data["world_state"]["model_usage_total_calls"]
    assert loaded["turn_count"] == 1
    before_retry = list(calls)
    assert client.post(saved_url, json=saved_payload).status_code == 409
    assert calls == before_retry


@pytest.mark.parametrize("success_percent", [0, 100])
def test_candidate_local_rule_does_not_call_story_or_mutate_input(success_percent):
    world, state = fixture()
    world.world_bible.mechanics["actions"]["practice"]["success_percent"] = success_percent
    request = GameTurnRequest(world=world, world_state=state, player_action="练习")
    runtime = SessionRuntimeMetadata()
    before = request.model_dump(mode="json")
    runtime_before = runtime.model_dump(mode="json")

    async def route(request, *, runtime_metadata):
        return ActionRoute(mode="local", reason="test", action_id="practice",
                           action_label="练习", estimated_cost_usd=0.1)

    async def no_story(*args, **kwargs):
        pytest.fail("local route must not call StoryDirector")

    async def social(world, previous, state, turn_index, *, runtime_metadata):
        assert runtime_metadata.total_calls == 1
        return state, []

    result = asyncio.run(coordinate_turn(
        request, direct_story=no_story, run_social=social, route_player=route,
        runtime_metadata=runtime,
    ))
    assert result.runtime_metadata is not runtime
    assert result.runtime_metadata.total_calls == 1
    assert result.world_state.turn_index == 1
    assert result.world_state.entity_attributes["character:lyra"]["energy"] == 35
    assert result.world_state.minute_of_day == state.minute_of_day + 15
    assert ("未达成预期" in result.turn.narration) == (success_percent == 0)
    assert request.model_dump(mode="json") == before
    assert runtime.model_dump(mode="json") == runtime_before
