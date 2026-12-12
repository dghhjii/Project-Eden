"""F4-G: telemetry isolation, failure transparency and actual consumer gates."""
import asyncio
import json
import logging
from dataclasses import asdict
from functools import partial

import pytest
from fastapi.testclient import TestClient

from app import main as main_module
from app.database import get_connection
from app.domain.runtime import SessionRuntimeMetadata
from app.repositories.sessions import create_session, get_session
from app.services import routing_telemetry as telemetry, llm_client
from app.services.decision_router import route_player_action
from app.services.mock_deepseek_client import MockDeepSeekClient
from app.services.mock_jev_client import MockJevClient
from app.services.story_director import direct_story_turn
from app.services.social_transition import run_jev_social_simulation
from route_trace_assertions import capture_traces, codes, count, attempts, assert_trace


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    monkeypatch.setenv("EDEN_DATABASE_PATH", str(tmp_path / "trace.db"))
    monkeypatch.setenv("EDEN_BUDGET_ENABLED", "false")
    for provider in ("EDEN_PRIMARY", "EDEN_JEV"):
        for suffix in ("_INPUT_USD_PER_MILLION", "_OUTPUT_USD_PER_MILLION",
                       "_CACHED_INPUT_USD_PER_MILLION"):
            monkeypatch.setenv(provider + suffix, "")
    def no_http(*args, **kwargs):
        pytest.fail("real HTTP forbidden")
    monkeypatch.setattr(llm_client.httpx, "AsyncClient", no_http)


def test_trace_schema_privacy_capacity_and_actual_log(caplog):
    secret = "PRIVATE_FIXTURE_NEVER_LOG"
    with caplog.at_level(logging.INFO, logger=telemetry.__name__):
        with telemetry.trace_scope("saved"):
            telemetry.record("route_port", "attempted", 1)
            telemetry.record_port_error("route_port", TimeoutError(secret))
            telemetry.record("route_port", secret)
            telemetry.record(secret, "attempted")
            telemetry.record("route_port", "attempted", secret)
            telemetry.record("route_port", "attempted", True)
            telemetry.record("route_port", "attempted", -1)
            for _ in range(80):
                telemetry.record("schedule", "batch_exhausted")
    lines = [r.getMessage() for r in caplog.records if r.name == telemetry.__name__]
    assert len(lines) == 1 and secret not in lines[0]
    payload = json.loads(lines[0].split(" ", 1)[1])
    assert set(payload) == {"schema_version", "path", "events", "truncated"}
    assert payload["schema_version"] == 1 and payload["path"] == "saved"
    assert payload["truncated"] and len(payload["events"]) == 64
    assert payload["events"][:2] == [
        {"stage": "route_port", "code": "attempted", "count": 1},
        {"stage": "route_port", "code": "timeout", "count": 0},
    ]
    assert all(set(item) == {"stage", "code", "count"} for item in payload["events"])


def test_concurrent_scopes_and_sink_failure_do_not_mask_original_exception(monkeypatch):
    traces = capture_traces(monkeypatch)

    async def job(path, stage, end):
        with telemetry.trace_scope(path):
            telemetry.record(stage, "attempted", 1)
            await asyncio.sleep(0)
            telemetry.record("turn_end", end)

    async def both():
        await asyncio.gather(job("saved", "route_port", "saved_committed"),
                             job("ephemeral", "story_port", "ephemeral_returned"))
    asyncio.run(both())
    assert len(traces) == 2
    by_path = {trace[0]: trace for trace in traces}
    assert_trace(by_path["saved"], "saved", "saved_committed", 1)
    assert not codes(by_path["saved"], "story_port")
    assert_trace(by_path["ephemeral"], "ephemeral", "ephemeral_returned", 1)
    assert not codes(by_path["ephemeral"], "route_port")
    def broken(*args):
        raise RuntimeError("sink failure")
    monkeypatch.setattr(telemetry, "_publish", broken)
    with pytest.raises(ValueError, match="original domain error"):
        with telemetry.trace_scope("saved"):
            telemetry.record("candidate", "revision_mismatch")
            raise ValueError("original domain error")
    assert telemetry._active.get() is None


@pytest.mark.parametrize("case,reason", [
    ("valid", "admitted"), ("over_capacity", "invalid_batch"),
    ("bad_instructions", "invalid_batch"), ("empty", "empty"),
    ("budget", "budget_denied"), ("stale", "not_due_or_stale"),
])
def test_scheduler_observes_real_capacity_and_exhaustion(monkeypatch, case, reason):
    from test_runtime_scheduler import fixture, scheduler_for, batch
    traces = capture_traces(monkeypatch)
    world, prior, outcome = fixture()
    runtime = SessionRuntimeMetadata()
    with telemetry.trace_scope():
        scheduler = scheduler_for(world, prior, outcome, runtime)
        assert scheduler.task is not None
        state = outcome.state.model_copy(deep=True)
        payload, questions, metadata = batch(n=61 if case == "over_capacity" else 0 if case == "empty" else 60)
        if case == "bad_instructions":
            questions["q0"]["instructions"] = ""
        if case == "stale":
            state.events[-1].summary = "different"
        admission = scheduler.admit_batch(state, payload, questions, metadata, budget_allowed=case != "budget")
        assert admission.reason == reason
        assert scheduler.admit_batch(outcome.state, *batch(), budget_allowed=True).reason == "batch_exhausted"
    trace, = traces
    assert codes(trace, "dispatch") == ["major_event"]
    assert codes(trace, "claim") == ["claimed"]
    assert codes(trace, "schedule") == [reason, "batch_exhausted"]
    assert attempts(trace) == runtime.total_calls == 0  # admission alone isn't a provider invocation


@pytest.mark.parametrize("case", ["sink_failure", "sql_failure", "revision_failure"])
def test_real_api_fault_boundaries(monkeypatch, case):
    from test_source_claim_integrity import fixture
    from test_state_engine import make_opening
    from test_task_routing import completion

    world, _ = fixture()
    sid = create_session(world, make_opening())["session_id"]
    before = get_session(sid)
    primary = MockDeepSeekClient([completion(), completion()])
    jev = MockJevClient(configured=False)
    from app.services.decision_router import ActionRoute
    async def admitted_story(request,*,runtime_metadata=None):
        assert request.player_action=="陌生行动"
        return ActionRoute("deepseek","no_unambiguous_local_rule",disposition="display")
    monkeypatch.setattr(main_module,"route_player_action",admitted_story)
    monkeypatch.setattr(main_module, "direct_story_turn", partial(direct_story_turn, completion_client=primary))
    social = partial(run_jev_social_simulation, jev_client=jev)
    if case == "revision_failure":
        async def bad_revision(world, previous, state, turn_index, **kwargs):
            result, warnings = await social(world, previous, state, turn_index, **kwargs)
            return result.model_copy(update={"turn_index": previous.turn_index}), warnings
        monkeypatch.setattr(main_module, "run_jev_social_simulation", bad_revision)
    else:
        monkeypatch.setattr(main_module, "run_jev_social_simulation", social)
    traces = capture_traces(monkeypatch)
    if case == "sink_failure":
        def broken(*args):
            raise OSError("diagnostic sink unavailable")
        monkeypatch.setattr(telemetry, "_publish", broken)
    client = TestClient(main_module.app, raise_server_exceptions=False)
    url = f"/api/sessions/{sid}/turns"
    request = {"player_action": "陌生行动", "request_id": "trace-fault"}
    if case == "sql_failure":
        with get_connection() as db:
            db.execute("CREATE TRIGGER trace_failure BEFORE INSERT ON session_turns "
                       "BEGIN SELECT RAISE(ABORT, 'trace fixture'); END")
    result = client.post(url, json=request)
    if case == "sink_failure":
        assert result.status_code == 200
        loaded = get_session(sid)
        assert loaded["turn_count"] == 1 and loaded["runtime_metadata"].total_calls == 1
        assert loaded["world_state"].model_dump(mode="json") == result.json()["world_state"]
        assert len(primary.calls) == 1
        return
    assert result.status_code == (500 if case == "sql_failure" else 409)
    assert_trace(traces[0], "saved", "aborted", 1)
    assert codes(traces[0], "candidate") == ["ready" if case == "sql_failure" else "revision_mismatch"]
    assert get_session(sid)["world_state"] == before["world_state"]
    assert get_session(sid)["runtime_metadata"] == before["runtime_metadata"]
    if case == "sql_failure":
        with get_connection() as db:
            db.execute("DROP TRIGGER trace_failure")
    else:
        monkeypatch.setattr(main_module, "run_jev_social_simulation", social)
    response = client.post(url, json=request)
    assert response.status_code == 200
    assert_trace(traces[1], "saved", "saved_committed", 1, "deepseek")
    assert len(primary.calls) == 2
    assert get_session(sid)["runtime_metadata"].total_calls == 1
    assert client.post(url, json=request).status_code == 409
    assert_trace(traces[2], "saved", "aborted", 0)
