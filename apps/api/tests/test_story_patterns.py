"""F7-E02-A actual F6 plan action, F3 receipts, E01 links and API integration."""
from dataclasses import replace
import json

import pytest

from app import main as main_module
from app.repositories.sessions import get_session
from app.schemas import NPCScheduleEntry, StateDelta, WorldTaskRecord
from app.services import story_director
from app.services.completion_port import ModelResult
from app.services.decision_router import ActionRoute
from app.services.narrative_consistency import newly_accepted_event_ids
from app.services.state_transition import StateTransitionService
from app.services.story_patterns import detect_joint_task_progress
from route_trace_assertions import capture_traces, count, codes
from test_f6_exit_matrix import NEUTRAL, seed, ok
from test_local_npc_behavior import fixture, offline


def prepare():
    world, state = fixture()
    worker = world.world_bible.characters[2]
    worker.daily_schedule = [NPCScheduleEntry(id="work", start_minute=0, end_minute=1440,
                             location_id="port", activity="值班")]
    # This is an authored plan step, not a model-generated action category.
    step = state.npc_plans[0].steps[0]
    step.action_type, step.target_character_id = "exchange", "worker"
    state.tasks = [WorldTaskRecord(id="shared", title="共同核对", owner_character_ids=["mira", "worker"],
                   goal_character_id="mira", goal_id="g1", location_id="port",
                   status="in_progress", progress=10, created_turn=3, updated_turn=3)]
    payload = {
        "time_advance_minutes": 0,
        "npc_actions": [{"id": "exchange-step", "character_id": "mira", "plan_id": "inspect",
                         "step_id": "start", "action_type": "exchange", "status": "completed",
                         "progress": 100, "summary": "交换记录", "source_event_id": "market-dispute"}],
        "task_updates": [{"id": "shared", "title": "共同核对", "owner_character_ids": ["mira", "worker"],
                          "goal_character_id": "mira", "goal_id": "g1", "location_id": "port",
                          "status": "in_progress", "progress": 40, "source_event_id": "exchange-step"}],
    }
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
    return detect_joint_task_progress(world, current, final, delta, receipts, ids)


def test_actual_completed_exchange_and_shared_task_are_one_observation():
    world, current, payload = prepare()
    delta, outcome = settle(world, current, payload)
    assert not outcome.warnings
    before = (current.model_dump_json(), outcome.state.model_dump_json(), delta.model_dump_json())
    pattern, = observe(world, current, delta, outcome)
    assert pattern.kind == "joint_task_progress"
    assert pattern.turn_index == 5 and pattern.event_id == "turn-5-npc-action-exchange-step"
    assert pattern.evidence_event_id == "market-dispute"
    assert (pattern.actor_id, pattern.target_id, pattern.plan_id, pattern.step_id) == ("mira", "worker", "inspect", "start")
    assert pattern.goal_key == ("mira", "g1") and pattern.task_id == "shared"
    assert (pattern.before_progress, pattern.after_progress) == (10, 40)
    assert observe(world, current, delta, outcome) == (pattern,)
    assert before == (current.model_dump_json(), outcome.state.model_dump_json(), delta.model_dump_json())
    assert current.npc_relationships == outcome.state.npc_relationships


@pytest.mark.parametrize("case", ["co_presence", "prose", "interaction_label", "missing_task", "no_progress",
    "absent_target", "private_source", "wrong_goal", "wrong_source", "wrong_owners", "new_task", "multiple_updates", "canonical_alias_hidden_receipt",
    "in_progress", "conversation", "missing_receipt", "duplicate_receipt", "changed_final",
    "pruned_event", "replaced_event", "future_event", "missing_primary", "replay"])
def test_no_pattern_without_exact_current_joint_progress(case):
    world, current, payload = prepare()
    if case == "co_presence":
        payload["npc_actions"], payload["task_updates"] = [], []
    elif case == "prose":
        payload["npc_actions"], payload["task_updates"] = [], []
        payload["events"] = [{"id": "cooperation", "summary": "双方合作取得巨大成功", "participant_character_ids": ["mira", "worker"]}]
    elif case == "interaction_label":
        payload["npc_actions"], payload["task_updates"] = [], []
        payload["npc_interactions"] = [{"id": "label", "actor_character_id": "mira", "target_character_id": "worker",
                                        "interaction_type": "cooperation", "location_id": "port", "summary": "合作"}]
    elif case == "missing_task":
        payload["task_updates"] = []
    elif case == "no_progress":
        payload["task_updates"][0]["progress"] = 10
    elif case == "absent_target":
        world.world_bible.characters[2].daily_schedule = []
    elif case == "private_source":
        current.events[0].known_by_character_ids = ["hero"]
    elif case == "wrong_goal":
        current.tasks[0].goal_id = payload["task_updates"][0]["goal_id"] = "g2"
    elif case == "wrong_source":
        payload["task_updates"][0]["source_event_id"] = "market-dispute"
    elif case == "wrong_owners":
        current.tasks[0].owner_character_ids = payload["task_updates"][0]["owner_character_ids"] = ["mira"]
    elif case == "new_task":
        current.tasks = []
    elif case == "multiple_updates":
        payload["task_updates"].insert(0, {**payload["task_updates"][0], "progress": 20})
    elif case == "canonical_alias_hidden_receipt":
        payload["task_updates"].insert(0, {**payload["task_updates"][0], "id": "shared!", "progress": 20})
    elif case == "in_progress":
        payload["npc_actions"][0].update(status="in_progress", progress=50)
    elif case == "conversation":
        current.npc_plans[0].steps[0].action_type = payload["npc_actions"][0]["action_type"] = "conversation"
    delta, outcome = settle(world, current, payload)
    final = outcome.state.model_copy(deep=True)
    receipts = outcome.receipts
    ids = newly_accepted_event_ids(current, final)
    event_id = "turn-5-npc-action-exchange-step"
    if case == "missing_receipt":
        receipts = tuple(r for r in receipts if r.kind != "npc_plan_action")
    elif case == "canonical_alias_hidden_receipt":
        assert len([r for r in receipts if r.kind == "task_update"]) == 2
        receipts = tuple(r for r in receipts if not (r.kind == "task_update" and r.proposal_index == 0))
    elif case == "duplicate_receipt":
        receipts += tuple(replace(r) for r in receipts if r.kind == "task_update")
    elif case == "changed_final":
        final.tasks[0].progress = 55
    elif case == "pruned_event":
        final.events = [e for e in final.events if e.id != event_id]
    elif case == "replaced_event":
        next(e for e in final.events if e.id == event_id).summary = "替换"
    elif case == "future_event":
        next(e for e in final.events if e.id == event_id).minute_of_day = final.minute_of_day + 1
    elif case == "missing_primary":
        ids = frozenset()
    elif case == "replay":
        current = final.model_copy(deep=True)
        final.turn_index += 1
        ids = frozenset()
    assert not observe(world, current, delta, outcome, final, receipts, ids)
    if case in {"interaction_label", "no_progress", "new_task", "wrong_goal", "multiple_updates", "conversation", "in_progress"}:
        assert any(r.kind in {"npc_plan_action", "npc_interaction"} for r in outcome.receipts)


class FakePrimary:
    configured = True
    model = "fake-f7-joint-progress"

    def __init__(self, payload):
        self.payload = payload
        self.calls = []

    async def complete(self, messages, **kwargs):
        turn = json.loads(messages[2]["content"].split("\n", 1)[1])["turn_index"]
        self.calls.append(turn)
        delta = self.payload if turn == 4 else {"time_advance_minutes": 0}
        return ModelResult(content=json.dumps({"turn": NEUTRAL.model_dump(mode="json"), "state_delta": delta}),
                           model=self.model, usage={"prompt_tokens": 20, "completion_tokens": 10})


@pytest.mark.parametrize("positive", [True, False])
def test_actual_api_candidate_and_content_free_trace_no_replay(offline, monkeypatch, positive):
    world, initial, payload = prepare()
    if not positive:
        payload["task_updates"][0]["progress"] = 10
    fake = FakePrimary(payload)
    monkeypatch.setattr(story_director, "OpenAICompatibleClient", lambda: fake)
    async def route(request, *, runtime_metadata=None):
        return ActionRoute(mode="deepseek", reason="fake")
    monkeypatch.setattr(main_module, "route_player_action", route)
    observed = []
    real = main_module.coordinate_turn
    async def capture(*args, **kwargs):
        result = await real(*args, **kwargs)
        observed.append(result.story_patterns)
        return result
    monkeypatch.setattr(main_module, "coordinate_turn", capture)
    traces = capture_traces(monkeypatch)
    sid = seed(world, initial)
    snapshot = initial.model_dump(mode="json")
    for revision in (5, 6):
        ep = ok(offline.post("/api/game/turn", json={"world": world.model_dump(mode="json"),
                    "world_state": snapshot, "player_action": "我想与在场同伴谈谈近况"}))
        saved = ok(offline.post(f"/api/sessions/{sid}/turns", json={"player_action": "我想与在场同伴谈谈近况",
                    "request_id": f"joint-{revision}"}))
        assert saved["model"] == ep["model"] == fake.model
        snapshot = saved["world_state"]
        assert snapshot == ep["world_state"]
        assert saved["turn"] == ep["turn"]
        assert (snapshot["day_index"], snapshot["minute_of_day"]) == (initial.day_index, initial.minute_of_day)
        assert snapshot["model_usage_total_calls"] == revision - 4
        assert snapshot["tasks"][0]["progress"] == (40 if positive else 10)
        assert snapshot["npc_plans"][0]["steps"][0]["status"] == "completed"
        assert "story_patterns" not in snapshot and "story_patterns" not in saved
        assert get_session(sid)["world_state"].model_dump(mode="json") == snapshot
    assert fake.calls == [4, 4, 5, 5]
    assert len(observed) == 4 and observed[0] == observed[1] and observed[2:] == [(), ()]
    assert len(observed[0]) == int(positive)
    assert all(codes(t, "story_patterns") == ["retained"] for t in traces)
    assert [count(t, "story_patterns", "retained") for t in traces] == [int(positive), int(positive), 0, 0]
    assert get_session(sid)["runtime_metadata"].total_calls == 2
