"""P09 actual primary completion port, bounded director hints, F3 authority."""
import json

import pytest

from app import main as main_module
from app.schemas import GameTurnRequest, StoryTurn, WorldEventRecord
from app.services import story_director
from app.services.completion_port import ModelResult
from app.services.decision_router import ActionRoute
from app.services.prompt_builder import build_story_messages
from app.repositories.sessions import create_session, append_turn, get_session
from test_local_plan_lifecycle import started, settle, event
from test_local_npc_behavior import offline
from test_post_event_outcomes import DRAFT


def setup():
    world, state = started()
    world.world_bible.characters[1].goals[0].success_condition = "确认调查记录"
    source = event(state)
    source["summary"] = "调查地点暂时关闭"
    state = settle(world, state, events=[source]).state
    state.current_location_id = "port"
    state.events.append(WorldEventRecord(id="private", turn_index=state.turn_index,
        day_index=state.day_index, minute_of_day=state.minute_of_day, summary="其他角色的秘密",
        known_by_character_ids=["hero"], caused_by_event_ids=[state.npc_plans[0].last_event_id]))
    return world, state


def dynamic(messages):
    return json.loads(messages[2]["content"].split("\n", 1)[1])


@pytest.mark.parametrize("defect", ["none", "absent", "unprofiled", "private_anchor", "future", "duplicate", "suspended", "unrelated"])
def test_interruption_projection_and_stable_prefix(defect):
    world, state = setup()
    actor = world.world_bible.characters[1]
    source = next(e for e in state.events if e.id.endswith("-new-evidence"))
    if defect == "absent":
        actor.daily_schedule = []
    elif defect == "unprofiled":
        actor.psychology = None
    elif defect == "private_anchor":
        next(e for e in state.events if e.id == state.npc_plans[0].last_event_id).known_by_character_ids = ["hero"]
    elif defect == "future":
        source.turn_index = state.turn_index + 1
    elif defect == "duplicate":
        state.events.append(source.model_copy(deep=True))
    elif defect == "suspended":
        state.npc_goals[0].status = "suspended"
    elif defect == "unrelated":
        source.caused_by_event_ids = []
    request = GameTurnRequest(world=world, world_state=state, player_action="观察")
    before = request.model_dump_json()
    messages = build_story_messages(request)
    assert messages[:2] == build_story_messages(request.model_copy(update={"player_action":"询问"}))[:2]
    assert request.model_dump_json() == before
    hints = dynamic(messages).get("npc_plan_interruption_context", [])
    assert bool(hints) == (defect == "none")
    if hints:
        hint, = hints
        assert hint["character_id"] == "mira" and hint["plan_id"] == "inspect"
        assert hint["goal_success_condition"] == "确认调查记录"
        assert [e["event_id"] for e in hint["new_evidence"]] == [source.id]
        assert "private" not in json.dumps(hint)
        assert hint["permitted_proposals"] == ["paused", "abandoned"]


class FakePrimary:
    configured = True
    model = "mock-primary-p09"

    def __init__(self, mode):
        self.mode = mode
        self.calls = []

    async def complete(self, messages, **kwargs):
        self.calls.append(messages)
        hint, = dynamic(messages)["npc_plan_interruption_context"]
        delta = {"time_advance_minutes": 0}
        if self.mode != "wait":
            delta["npc_plan_status_updates"] = [{"plan_id": hint["plan_id"], "status": "paused",
                "reason": "场所关闭", "source_event_id": "private" if self.mode == "private" else hint["new_evidence"][0]["event_id"]}]
        return ModelResult(content=json.dumps({"turn": DRAFT.model_dump(mode="json"), "state_delta": delta}),
                           model=self.model, usage={"prompt_tokens": 20, "completion_tokens": 10})


@pytest.mark.parametrize("mode", ["pause", "wait", "private"])
def test_primary_port_both_apis_and_reload(offline, monkeypatch, mode):
    world, state = setup()
    fake = FakePrimary(mode)
    monkeypatch.setattr(story_director, "OpenAICompatibleClient", lambda: fake)
    async def route(request, *, runtime_metadata=None):
        return ActionRoute(mode="deepseek", reason="fake")
    monkeypatch.setattr(main_module, "route_player_action", route)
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
        assert result["npc_plans"][0]["status"] == ("paused" if mode == "pause" else "active")
        assert result["npc_plans"][0]["steps"][0]["status"] == "in_progress"
        assert result["minute_of_day"] == state.minute_of_day
        assert result["model_usage_total_calls"] == 1
    assert len(fake.calls) == 2
    assert offline.get(f"/api/sessions/{sid}").json()["world_state"] == saved.json()["world_state"]
    assert get_session(sid)["runtime_metadata"].total_calls == 1
