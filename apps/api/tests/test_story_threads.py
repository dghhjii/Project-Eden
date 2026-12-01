"""F7-E03-B actual E02 observations, snapshot conditions and replay boundaries."""
from dataclasses import replace
import json

import pytest

from app import main as main_module
from app.repositories.sessions import get_session
from app.schemas import StateDelta, WorldState
from app.services import story_director
from app.services.completion_port import ModelResult
from app.services.decision_router import ActionRoute
from app.services.narrative_consistency import newly_accepted_event_ids
from app.services.state_transition import StateTransitionService
from app.services.story_graph import build_story_graph
from app.services.story_patterns import detect_story_patterns
from app.services.story_threads import director_thread_context, summarize_goal_threads
from route_trace_assertions import capture_traces, count
from test_accepted_effects import settled
from test_f6_exit_matrix import NEUTRAL, seed, ok
from test_local_npc_behavior import fixture, offline
from test_story_patterns import prepare as progress_fixture
from test_goal_obstruction import prepare as obstruction_fixture
from test_event_semantics import dynamic, event


def accepted(world, current, payload):
    delta = StateDelta.model_validate(payload)
    outcome = StateTransitionService.apply_with_outcome(world, current, delta, current.turn_index + 1)
    assert outcome.status == "accepted" and not outcome.warnings
    return outcome.state, detect_story_patterns(world, current, outcome.state, delta,
        outcome.receipts, newly_accepted_event_ids(current, outcome.state))


def thread(rows):
    return next(t for t in rows if t.goal_key == ("mira", "g1"))


@pytest.mark.parametrize("prepare", [progress_fixture, obstruction_fixture])
def test_real_pattern_attaches_to_same_goal_plan_task_and_not_snapshot_history(prepare):
    world, current, payload = prepare()
    final, patterns = accepted(world, current, payload)
    assert len(patterns) == 1
    graph = build_story_graph(world, final)
    before = final.model_dump_json()
    candidate = thread(summarize_goal_threads(graph, patterns))
    assert candidate.current_patterns == patterns
    assert patterns[0].plan_id in candidate.plan_ids and patterns[0].task_id in candidate.task_ids
    assert candidate.observed_turn == final.turn_index
    assert thread(summarize_goal_threads(graph)).current_patterns == ()
    restored = WorldState.model_validate_json(before)
    assert summarize_goal_threads(build_story_graph(world, restored)) == summarize_goal_threads(graph)
    assert final.model_dump_json() == before
    assert "current_patterns" not in json.dumps(director_thread_context(graph))
    assert all(not t.current_patterns for t in summarize_goal_threads(graph) if t.goal_key != candidate.goal_key)


@pytest.mark.parametrize("defect", ["old_turn", "wrong_goal", "wrong_actor", "wrong_plan", "wrong_task",
    "wrong_event", "wrong_anchor", "duplicate", "wrong_progress", "missing_cause", "missing_task_reference",
    "missing_plan_membership", "pruned_anchor", "window_cap", "legacy", "future_schema"])
def test_pattern_binding_fails_closed(defect):
    world, current, payload = progress_fixture()
    final, patterns = accepted(world, current, payload)
    pattern, = patterns
    graph = build_story_graph(world, final)
    if defect == "old_turn":
        pattern = replace(pattern, turn_index=pattern.turn_index - 1)
    elif defect == "wrong_goal":
        pattern = replace(pattern, goal_key=("mira", "g2"))
    elif defect == "wrong_actor":
        pattern = replace(pattern, actor_id="worker")
    elif defect == "wrong_plan":
        pattern = replace(pattern, plan_id="prepare")
    elif defect == "wrong_task":
        pattern = replace(pattern, task_id="missing")
    elif defect == "wrong_event":
        pattern = replace(pattern, event_id="market-dispute")
    elif defect == "wrong_anchor":
        pattern = replace(pattern, evidence_event_id="missing")
    elif defect == "wrong_progress":
        pattern = replace(pattern, after_progress=41)
    elif defect in {"missing_cause", "missing_task_reference", "missing_plan_membership"}:
        def keep(e):
            if defect == "missing_cause":
                return not (e.kind == "recorded_cause" and e.target == ("event", pattern.event_id))
            if defect == "missing_task_reference":
                return not (e.kind == "record_reference" and e.target == ("task", pattern.task_id))
            return not (e.kind == "belongs_to_goal" and e.source == ("plan", pattern.plan_id))
        graph = replace(graph, edges=tuple(e for e in graph.edges if keep(e)))
    elif defect in {"pruned_anchor", "window_cap", "legacy", "future_schema"}:
        if defect == "pruned_anchor":
            final.events = [e for e in final.events if e.id != pattern.evidence_event_id]
        elif defect == "window_cap":
            final.minute_of_day += 1
            final.events.extend(event(f"later-{i}", turn=final.turn_index, minute=final.minute_of_day,
                                      participants=("hero",), known=("hero",)) for i in range(8))
        else:
            final.schema_version = 12 if defect == "legacy" else 14
        graph = build_story_graph(world, final)
    patterns = (pattern, pattern) if defect == "duplicate" else (pattern,)
    assert not any(t.current_patterns for t in summarize_goal_threads(graph, patterns))


@pytest.mark.parametrize("status,progress,condition", [
    ("active", 60, "goal_active"), ("suspended", 60, "goal_suspended"),
    ("completed", 100, "goal_completed"), ("failed", 60, "goal_failed")])
def test_actual_goal_record_condition_not_inferred_ending(status, progress, condition):
    world, current = fixture()
    final, _ = accepted(world, current, {"time_advance_minutes": 0,
        "npc_goal_updates": [{"character_id": "mira", "goal_id": "g1", "status": status,
            "progress": progress, "source_event_id": "market-dispute"}]})
    row = thread(summarize_goal_threads(build_story_graph(world, final)))
    assert row.condition == condition
    assert row.goal_evidence_ids == ("market-dispute",)
    assert not row.current_patterns
    # Keep plan evidence while invalidating the goal's own reference.
    final.npc_goals[0].last_event_id = "missing"
    row = thread(summarize_goal_threads(build_story_graph(world, final)))
    assert row.condition == "evidence_unavailable" and not row.goal_evidence_ids


class FakePrimary:
    configured = True
    model = "fake-f7-threads"

    def __init__(self, first, payload):
        self.first, self.payload = first, payload
        self.contexts = []

    async def complete(self, messages, **kwargs):
        ctx = dynamic(messages)
        self.contexts.append(ctx)
        delta = self.payload if ctx["turn_index"] == self.first else {"time_advance_minutes": 0}
        return ModelResult(content=json.dumps({"turn": NEUTRAL.model_dump(mode="json"), "state_delta": delta}),
                           model=self.model, usage={"prompt_tokens": 20, "completion_tokens": 10})


@pytest.mark.parametrize("mode", ["progress", "obstruction", "no_progress"])
def test_both_actual_apis_consume_fresh_thread_patterns_and_rebuild_conditions(offline, monkeypatch, mode):
    world, initial, payload = obstruction_fixture() if mode == "obstruction" else progress_fixture()
    if mode == "no_progress":
        payload["task_updates"][0]["progress"] = 10
    # Give the goal its own accepted evidence in the same turn, distinct
    # from the task's progress. The fixture still exercises real F3 acceptance.
    payload["npc_goal_updates"] = [{"character_id": "mira", "goal_id": "g1", "status": "active",
        "progress": 20, "source_event_id": "market-dispute"}]
    fake = FakePrimary(initial.turn_index, payload)
    monkeypatch.setattr(story_director, "OpenAICompatibleClient", lambda: fake)
    async def route(request, *, runtime_metadata=None):
        return ActionRoute(mode="deepseek", reason="fake")
    monkeypatch.setattr(main_module, "route_player_action", route)
    observed = []
    real = main_module.coordinate_turn
    async def capture(*args, **kwargs):
        candidate = await real(*args, **kwargs)
        observed.append(candidate.goal_threads)
        return candidate
    monkeypatch.setattr(main_module, "coordinate_turn", capture)
    traces = capture_traces(monkeypatch)
    sid = seed(world, initial)
    snapshot = initial.model_dump(mode="json")
    expected = []
    first = initial.turn_index
    for revision in (first + 1, first + 2):
        expected.append(json.loads(json.dumps(director_thread_context(
            build_story_graph(world, WorldState.model_validate(snapshot))))))
        ep = ok(offline.post("/api/game/turn", json={"world": world.model_dump(mode="json"),
                    "world_state": snapshot, "player_action": "观察"}))
        body = {"player_action": "观察", "request_id": f"thread-{revision}"}
        saved = ok(offline.post(f"/api/sessions/{sid}/turns", json=body))
        assert saved["model"] == ep["model"] == fake.model
        snapshot = saved["world_state"]
        assert snapshot == ep["world_state"] and saved["turn"] == ep["turn"]
        assert snapshot["turn_index"] == revision
        assert snapshot["model_usage_total_calls"] == revision - first
        assert (snapshot["day_index"], snapshot["minute_of_day"]) == (initial.day_index, initial.minute_of_day)
        assert "goal_threads" not in saved and "goal_threads" not in snapshot
        before = len(fake.contexts)
        replay = offline.post(f"/api/sessions/{sid}/turns", json=body)
        assert replay.status_code == 409 and replay.json()["detail"]["code"] == "request_already_committed"
        assert len(fake.contexts) == before
        restored = get_session(sid)
        assert restored["world_state"].model_dump(mode="json") == snapshot
        assert restored["runtime_metadata"].total_calls == revision - first
        assert not any(t.current_patterns for t in summarize_goal_threads(
            build_story_graph(world, restored["world_state"])))
    assert len(observed) == 4 and observed[0] == observed[1] and observed[2] == observed[3]
    assert len(thread(observed[0]).current_patterns) == int(mode != "no_progress")
    assert thread(observed[0]).condition == "goal_active"
    assert not any(t.current_patterns for t in observed[2])
    assert [count(t, "thread_patterns", "retained") for t in traces if count(t, "goal_threads", "retained")] == [
        int(mode != "no_progress"), int(mode != "no_progress"), 0, 0]
    assert [ctx["turn_index"] for ctx in fake.contexts] == [first, first, first+1, first+1]
    for ctx, rows in zip(fake.contexts, [expected[0], expected[0], expected[1], expected[1]]):
        assert ctx.get("director_goal_threads", []) == rows
        assert "current_patterns" not in json.dumps(rows)
