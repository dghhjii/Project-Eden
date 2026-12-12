"""F7-E02-B: actual F6 local start and evidence-bound interruption receipts."""
from dataclasses import replace
import json

import pytest

from app import main as main_module
from app.repositories.sessions import get_session
from app.domain.entities import EntityRef
from app.schemas import StateDelta, WorldTaskRecord
from app.services import story_director
from app.services.completion_port import ModelResult
from app.services.decision_router import ActionRoute
from app.services.narrative_consistency import newly_accepted_event_ids
from app.services.state_transition import StateTransitionService
from app.services.story_patterns import detect_goal_execution_obstruction, detect_story_patterns
from route_trace_assertions import capture_traces, codes, count
from test_f6_exit_matrix import NEUTRAL, seed, ok
from test_local_npc_behavior import offline
from test_local_plan_lifecycle import started, event


def prepare():
    world, state = started()
    anchor = state.npc_plans[0].last_event_id
    state.tasks = [WorldTaskRecord(
        id="verify", title="核查", owner_character_ids=["mira"], goal_character_id="mira",
        goal_id="g1", location_id="port", status="in_progress", progress=40,
        related_event_ids=[anchor], created_turn=3, updated_turn=state.turn_index)]
    payload = {"time_advance_minutes": 0, "events": [event(state)],
               "npc_plan_status_updates": [{"plan_id": "inspect", "status": "paused",
                                            "reason": "竞争或资源不足（非结构化原因）",
                                            "source_event_id": "new-evidence"}],
               "task_updates": [{"id": "verify", "title": "核查", "owner_character_ids": ["mira"],
                                 "goal_character_id": "mira", "goal_id": "g1", "location_id": "port",
                                 "status": "blocked", "progress": 40, "source_event_id": "new-evidence"}]}
    return world, state, payload


def settle(world, current, payload):
    delta = StateDelta.model_validate(payload)
    outcome = StateTransitionService.apply_with_outcome(world, current, delta, current.turn_index + 1)
    assert outcome.status == "accepted"
    return delta, outcome


def observe(world, current, delta, outcome, final=None, receipts=None, ids=None):
    final = outcome.state if final is None else final
    receipts = outcome.receipts if receipts is None else receipts
    ids = newly_accepted_event_ids(current, final) if ids is None else ids
    return detect_goal_execution_obstruction(world, current, final, delta, receipts, ids)


def test_actual_local_start_then_pause_and_blocked_task():
    world, current, payload = prepare()
    delta, outcome = settle(world, current, payload)
    assert not outcome.warnings
    before = (current.model_dump_json(), outcome.state.model_dump_json(), delta.model_dump_json())
    pattern, = observe(world, current, delta, outcome)
    assert pattern.kind == "goal_execution_obstruction"
    assert pattern.event_id == "turn-6-new-evidence"
    assert pattern.anchor_event_id == current.npc_plans[0].last_event_id
    assert (pattern.actor_id, pattern.goal_key, pattern.plan_id, pattern.step_id, pattern.task_id) == (
        "mira", ("mira", "g1"), "inspect", "start", "verify")
    assert pattern.unchanged_progress == 40 and pattern.turn_index == 6
    assert outcome.state.npc_goals == current.npc_goals
    assert outcome.state.npc_plans[0].steps == current.npc_plans[0].steps
    assert detect_story_patterns(world, current, outcome.state, delta, outcome.receipts,
                                 newly_accepted_event_ids(current, outcome.state)) == (pattern,)
    assert before == (current.model_dump_json(), outcome.state.model_dump_json(), delta.model_dump_json())


@pytest.mark.parametrize("case", [
    "pause_only", "task_only", "unrelated", "private", "stale", "no_new_block",
    "progress_change", "wrong_goal", "wrong_task_anchor", "new_task", "ambiguous_task",
    "ambiguous_pause", "wrong_plan_state", "no_profile", "missing_receipt", "duplicate_receipt",
    "changed_final", "pruned_source", "changed_anchor", "future_source", "missing_primary", "replay",
    "missing_anchor_action_id", "wrong_anchor_target", "wrong_anchor_revision",
])
def test_no_obstruction_without_exact_transition(case):
    world, current, payload = prepare()
    if case == "pause_only":
        payload["task_updates"] = []
    elif case == "task_only":
        payload["npc_plan_status_updates"] = []
    elif case == "unrelated":
        payload["events"][0]["caused_by_event_ids"] = []
    elif case == "private":
        payload["events"][0]["participant_character_ids"] = ["hero"]
    elif case == "stale":
        payload["events"] = []
        for key in ("task_updates", "npc_plan_status_updates"):
            payload[key][0]["source_event_id"] = current.npc_plans[0].last_event_id
    elif case == "no_new_block":
        current.tasks[0].status = "blocked"
    elif case == "progress_change":
        payload["task_updates"][0]["progress"] = 50
    elif case == "wrong_goal":
        # Same known evidence, but the blocked task belongs to another goal.
        current.tasks[0].goal_id = payload["task_updates"][0]["goal_id"] = "g2"
    elif case == "wrong_task_anchor":
        current.tasks[0].related_event_ids = ["market-dispute"]
    elif case == "new_task":
        current.tasks = []
    elif case == "ambiguous_task":
        payload["task_updates"].insert(0, {**payload["task_updates"][0], "id": "verify!"})
    elif case == "ambiguous_pause":
        payload["npc_plan_status_updates"].append(payload["npc_plan_status_updates"][0].copy())
    elif case == "wrong_plan_state":
        current.npc_plans[0].status = "paused"
    elif case == "no_profile":
        world.world_bible.characters[1].psychology = None
    elif case in {"missing_anchor_action_id", "wrong_anchor_target", "wrong_anchor_revision"}:
        anchor = next(e for e in current.events if e.id == current.npc_plans[0].last_event_id)
        if case == "missing_anchor_action_id":
            anchor.source_action_id = None
        elif case == "wrong_anchor_target":
            anchor.target_refs = [EntityRef(kind="character", id="hero")]
        else:
            current.npc_plans[0].steps[0].updated_turn -= 1
    delta, outcome = settle(world, current, payload)
    final = outcome.state.model_copy(deep=True)
    receipts = outcome.receipts
    ids = newly_accepted_event_ids(current, final)
    if case == "missing_receipt":
        receipts = tuple(r for r in receipts if r.kind != "npc_plan_status")
    elif case == "duplicate_receipt":
        receipts += tuple(replace(r) for r in receipts if r.kind == "task_update")
    elif case == "changed_final":
        final.tasks[0].progress = 55
    elif case == "pruned_source":
        final.events = [e for e in final.events if e.id != "turn-6-new-evidence"]
    elif case == "changed_anchor":
        next(e for e in final.events if e.id == current.npc_plans[0].last_event_id).summary = "被替换"
    elif case == "future_source":
        next(e for e in final.events if e.id == "turn-6-new-evidence").minute_of_day = final.minute_of_day + 1
    elif case == "missing_primary":
        ids = frozenset()
    elif case == "replay":
        current = final.model_copy(deep=True)
        final.turn_index += 1
        ids = frozenset()
    assert not observe(world, current, delta, outcome, final, receipts, ids)
    if case in {"no_new_block", "progress_change", "wrong_goal", "wrong_task_anchor", "ambiguous_task", "no_profile",
                "missing_anchor_action_id", "wrong_anchor_target", "wrong_anchor_revision"}:
        assert any(r.kind == "npc_plan_status" for r in outcome.receipts)
        assert any(r.kind == "task_update" for r in outcome.receipts)


class FakePrimary:
    configured = True
    model = "fake-f7-obstruction"

    def __init__(self, payload):
        self.payload = payload
        self.calls = []

    async def complete(self, messages, **kwargs):
        turn = json.loads(messages[2]["content"].split("\n", 1)[1])["turn_index"]
        self.calls.append(turn)
        delta = self.payload if turn == 5 else {"time_advance_minutes": 0}
        return ModelResult(content=json.dumps({"turn": NEUTRAL.model_dump(mode="json"), "state_delta": delta}),
                           model=self.model, usage={"prompt_tokens": 20, "completion_tokens": 10})


@pytest.mark.parametrize("mode", ["valid", "unrelated", "pause_only", "post_acceptance_mismatch"])
def test_actual_api_obstruction_candidate_and_no_replay(offline, monkeypatch, mode):
    world, initial, payload = prepare()
    if mode == "unrelated":
        payload["events"][0]["caused_by_event_ids"] = []
    elif mode == "pause_only":
        payload["task_updates"] = []
    fake = FakePrimary(payload)
    monkeypatch.setattr(story_director, "OpenAICompatibleClient", lambda: fake)
    async def route(request, *, runtime_metadata=None):
        return ActionRoute(mode="deepseek", reason="fake")
    monkeypatch.setattr(main_module, "route_player_action", route)
    if mode == "post_acceptance_mismatch":
        # Synthetic fault at the social seam, not a permitted social mutation.
        async def mismatch(world, previous, state, turn_index, **kwargs):
            state = state.model_copy(deep=True)
            if turn_index == 6:
                state.tasks[0].progress = 45
            return state, []
        monkeypatch.setattr(main_module, "run_jev_social_simulation", mismatch)
    observed = []
    real = main_module.coordinate_turn
    async def capture(*args, **kwargs):
        candidate = await real(*args, **kwargs)
        observed.append(candidate.story_patterns)
        return candidate
    monkeypatch.setattr(main_module, "coordinate_turn", capture)
    traces = capture_traces(monkeypatch)
    sid = seed(world, initial)
    snapshot = initial.model_dump(mode="json")
    for revision in (6, 7):
        ep = ok(offline.post("/api/game/turn", json={"world": world.model_dump(mode="json"),
                    "world_state": snapshot, "player_action": "我想与在场同伴谈谈近况"}))
        saved = ok(offline.post(f"/api/sessions/{sid}/turns", json={"player_action": "我想与在场同伴谈谈近况",
                    "request_id": f"obstruction-{revision}"}))
        assert saved["model"] == ep["model"] == fake.model
        snapshot = saved["world_state"]
        assert snapshot == ep["world_state"] and saved["turn"] == ep["turn"]
        assert (snapshot["day_index"], snapshot["minute_of_day"]) == (initial.day_index, initial.minute_of_day)
        assert snapshot["model_usage_total_calls"] == revision - 5
        assert snapshot["npc_plans"][0]["status"] == ("active" if mode == "unrelated" else "paused")
        assert snapshot["tasks"][0]["status"] == ("in_progress" if mode == "pause_only" else "blocked")
        assert snapshot["tasks"][0]["progress"] == (45 if mode == "post_acceptance_mismatch" else 40)
        assert snapshot["npc_goals"][0]["status"] == "active"
        assert "story_patterns" not in saved and "story_patterns" not in snapshot
        assert get_session(sid)["world_state"].model_dump(mode="json") == snapshot
    assert fake.calls == [5, 5, 6, 6]
    assert len(observed) == 4 and observed[0] == observed[1] and observed[2:] == [(), ()]
    assert len(observed[0]) == int(mode == "valid")
    if mode == "valid":
        assert observed[0][0].kind == "goal_execution_obstruction"
    assert all(codes(t, "story_patterns") == ["retained"] for t in traces)
    assert [count(t, "story_patterns", "retained") for t in traces] == [int(mode == "valid")] * 2 + [0, 0]
    assert get_session(sid)["runtime_metadata"].total_calls == 2
