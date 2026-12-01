"""F6-P08: fake bounded semantic completion through the existing batch/ledger."""
import asyncio
from types import SimpleNamespace

import pytest

from app.compat.legacy_runtime import runtime_metadata_from_legacy_state
from app.schemas import WorldEventRecord, StateDelta, CacheMetrics, StoryTurn
from app.services import jev_simulation
from app.services.jev_port import JevResult
from app.services.state_transition import StateTransitionService
from app.services.decision_router import ActionRoute
from app.repositories.sessions import create_session, append_turn, get_session
from app import main as main_module
from test_local_plan_lifecycle import started, settle, event
from test_local_npc_behavior import offline
from test_post_event_outcomes import DRAFT


class SemanticFake:
    configured = True
    model = "fake-semantic-jev"

    def __init__(self, mode):
        self.mode = mode
        self.calls = []

    async def evaluate(self, payload, questions):
        self.calls.append((payload, questions))
        if self.mode == "error":
            raise RuntimeError("fake outage")
        criteria = questions["npc_mira"]["criteria"]
        candidates = [key for key in criteria if key.startswith("complete__")]
        assert len(candidates) == 1
        assert "wait_for_evidence" in criteria
        choice = {"wait": "wait_for_evidence", "invent": "complete__invented"}.get(self.mode, candidates[0])
        score = {"low": 0.5, "invalid": 2, "boolean": True, "nan": float("nan")}.get(self.mode, 0.99)
        answers = {key: {"type": "choice", "choice": "maintain_status_quo", "confidence": 0.99}
                   for key in questions}
        answers["npc_mira"] = {"type": "choice", "choice": choice, "confidence": score}
        return JevResult(answers=answers, model=self.model, usage={"input_tokens": 10, "output_tokens": 2})


def setup():
    world, previous = started()
    world.world_bible.characters[1].goals[0].success_condition = "确认调查记录"
    source = event(previous)
    source["summary"] = "已核实调查记录"
    accepted = settle(world, previous, events=[source]).state
    accepted.day_index += 1
    return world, previous, accepted


@pytest.mark.parametrize("mode", ["complete", "wait", "invent", "low", "invalid", "boolean", "nan", "error", "denied"])
def test_one_batch_bounded_semantic_completion(mode, monkeypatch):
    world, previous, accepted = setup()
    fake = SemanticFake(mode)
    runtime = runtime_metadata_from_legacy_state(accepted)
    before = accepted.model_dump_json()
    monkeypatch.setattr(jev_simulation, "check_runtime_budget",
                        lambda *a, **k: SimpleNamespace(allowed=mode != "denied", estimated_cost_usd=0.001))
    batch = asyncio.run(jev_simulation.propose_jev_social_simulation(
        world, previous, accepted, accepted.turn_index, runtime_metadata=runtime, jev_client=fake))
    assert batch is not None and accepted.model_dump_json() == before
    assert runtime.total_calls == len(fake.calls) == int(mode != "denied")
    if fake.calls:
        context = fake.calls[0][0]["entities"]["npc:mira"]["completion_context"]
        assert context["start_evidence"]["event_id"] == previous.npc_plans[0].steps[0].last_event_id
        assert context["goal_success_condition"] == "确认调查记录"
    assert bool(batch.npc_actions) == (mode == "complete")
    final, warnings = StateTransitionService.apply_social_proposal(world, accepted, batch)
    assert final.npc_plans[0].steps[0].status == ("completed" if mode == "complete" else "in_progress")
    assert final.npc_plans[0].steps[1].status == "pending"
    assert final.minute_of_day == accepted.minute_of_day
    if mode == "complete":
        action = next(e for e in final.events if e.event_type == "npc_action" and e.turn_index == final.turn_index)
        assert action.caused_by_event_ids == [f"turn-{accepted.turn_index}-new-evidence"]
    assert not asyncio.run(jev_simulation.propose_jev_social_simulation(
        world, accepted, final, final.turn_index, runtime_metadata=runtime, jev_client=fake))


@pytest.mark.parametrize("defect", ["unrelated_trigger", "private", "duplicate_goal", "dependency"])
def test_semantic_question_has_no_unqualified_completion(defect):
    world, previous, accepted = setup()
    triggers = None
    if defect == "unrelated_trigger":
        triggers = frozenset({"unrelated"})
    elif defect == "private":
        accepted.events[-1].known_by_character_ids = ["hero"]
    elif defect == "duplicate_goal":
        accepted.npc_goals.append(accepted.npc_goals[0].model_copy(deep=True))
    else:
        accepted.npc_plans[0].steps[0].depends_on_step_ids = ["next"]
    payload, questions, metadata = jev_simulation.build_social_decision_batch(
        world, accepted, trigger_event_ids=triggers)
    assert not any(k.startswith("complete__") for k in questions["npc_mira"]["criteria"])
    assert "completion_context" not in payload["entities"]["npc:mira"]


@pytest.mark.parametrize("mode", ["complete", "wait"])
def test_saved_and_ephemeral_semantic_completion(offline, monkeypatch, mode):
    world, state = started()
    world.world_bible.characters[1].goals[0].success_condition = "确认调查记录"
    state.minute_of_day = 1430
    state.last_jev_evaluation_day = state.day_index
    state.last_jev_evaluation_turn = state.turn_index
    fake = SemanticFake(mode)
    monkeypatch.setattr(jev_simulation, "JevClient", lambda: fake)
    monkeypatch.setattr(jev_simulation, "check_runtime_budget",
                        lambda *a, **k: SimpleNamespace(allowed=True, estimated_cost_usd=0.001))
    async def route(request, *, runtime_metadata=None):
        return ActionRoute(mode="deepseek", reason="fake")
    async def story(request, *, runtime_metadata=None):
        return DRAFT, StateDelta.model_validate({"time_advance_minutes": 15,
            "events": [{**event(state), "summary": "已核实调查记录"}]}), "mock", CacheMetrics()
    monkeypatch.setattr(main_module, "route_player_action", route)
    monkeypatch.setattr(main_module, "direct_story_turn", story)
    opening = StoryTurn(chapter="序章", narration="开始", speaker_name="主角", speaker_role="玩家", dialogue="继续")
    sid = create_session(world, opening)["session_id"]
    for index in range(1, state.turn_index + 1):
        prior = (get_session(sid)["world_state"].model_copy(update={"turn_index": index})
                 if index < state.turn_index else state)
        assert append_turn(sid, "fixture", opening, ["fixture"] * index, prior, index - 1) == index
    ephemeral = offline.post("/api/game/turn", json={"world": world.model_dump(mode="json"),
                           "world_state": state.model_dump(mode="json"), "player_action": "核验"})
    saved = offline.post(f"/api/sessions/{sid}/turns", json={"player_action": "核验"})
    for response in (ephemeral, saved):
        assert response.status_code == 200, response.text
        result = response.json()["world_state"]
        assert result["npc_plans"][0]["steps"][0]["status"] == ("completed" if mode == "complete" else "in_progress")
        assert result["npc_plans"][0]["steps"][1]["status"] == "pending"
        assert result["day_index"] == state.day_index + 1 and result["minute_of_day"] == 5
    assert len(fake.calls) == 2
    loaded = offline.get(f"/api/sessions/{sid}").json()
    assert loaded["world_state"] == saved.json()["world_state"]
    assert get_session(sid)["runtime_metadata"].total_calls == 2
