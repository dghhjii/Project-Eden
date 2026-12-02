"""Test-only observer of the production content-free trace."""
from dataclasses import asdict
import json

from app.services import routing_telemetry as telemetry


def capture_traces(monkeypatch):
    traces = []
    def sink(path, events, truncated):
        traces.append((path, events, truncated))
    monkeypatch.setattr(telemetry, "_publish", sink)
    return traces


def codes(trace, stage):
    return [event.code for event in trace[1] if event.stage == stage]


def count(trace, stage, code):
    return sum(event.count for event in trace[1] if event.stage == stage and event.code == code)


def attempts(trace):
    return sum(count(trace, stage, "attempted") for stage in ("route_port", "story_port", "social_port", "director_port"))


def assert_trace(trace, path, end, calls, final=None):
    assert trace[0] == path and not trace[2]
    assert codes(trace, "turn_end") == [end]
    assert attempts(trace) == calls
    if final is not None:
        assert codes(trace, "final_route") == [final]
        assert codes(trace, "candidate") == ["ready"]
    # Full envelope is strictly content-free; no arbitrary fields or strings.
    for event in trace[1]:
        item = asdict(event)
        assert set(item) == {"stage", "code", "count"}
        assert item["stage"] in telemetry._STAGES
        assert item["code"] in telemetry._CODES
        assert type(item["count"]) is int
