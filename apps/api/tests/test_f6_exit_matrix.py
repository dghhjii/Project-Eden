"""F6-P10 finite exit: real API/coordinator/ledger/SQLite paths, fake ports only."""
import json
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app import main as main_module
from app.database import get_connection
from app.domain.psychology import PsychologyProfile
from app.repositories.sessions import create_session, append_turn, get_session
from app.schemas import NPCGoalRecord, StoryTurn
from app.services import jev_simulation, story_director
from app.services.completion_port import ModelResult
from app.services.decision_router import ActionRoute
from app.services.jev_port import JevResult
from app.services.runtime_policy import SOCIAL_LIMITS
from test_local_npc_behavior import fixture, at_boundary, offline
from test_npc_appraisal import departure

NEUTRAL = StoryTurn(chapter="核验", narration="观察当前情况。", speaker_name="主角",
                    speaker_role="玩家", dialogue="继续观察。")


def seed(world, state):
    sid = create_session(world, NEUTRAL)["session_id"]
    for index in range(1, state.turn_index + 1):
        snapshot = (state if index == state.turn_index else
                    get_session(sid)["world_state"].model_copy(update={"turn_index": index}))
        assert append_turn(sid, "fixture", NEUTRAL, ["fixture"] * index, snapshot, index - 1) == index
    return sid


def ok(response):
    assert response.status_code == 200, response.text
    return response.json()


class Primary:
    configured = True
    model = "fake-primary-f6-exit"

    def __init__(self):
        self.calls = []

    async def complete(self, messages, **kwargs):
        state = json.loads(messages[2]["content"].split("\n", 1)[1])
        revision = state["turn_index"]
        self.calls.append(revision)
        draft = NEUTRAL
        delta = {"time_advance_minutes": 15 if revision == 5 else 0}
        if revision == 6:
            # A real accepted private occurrence cannot authorize Mira's step.
            delta["events"] = [{"id": "private-result", "summary": "主角独自获悉的结果",
                               "participant_character_ids": ["hero"], "importance": 2}]
            delta["npc_actions"] = [{"id": "forbidden-completion", "character_id": "mira",
                "plan_id": "inspect", "step_id": "inspect", "action_type": "investigate",
                "status": "completed", "progress": 100, "summary": "未经核实的成功",
                "source_event_id": "private-result"}]
            draft = NEUTRAL.model_copy(update={"narration": "未经核实的成功", "dialogue": "已经完成。"})
        elif revision == 8:
            plan = next(p for p in state["npc_plans"] if p["id"] == "inspect")
            anchor = plan["steps"][1]["last_event_id"]
            delta["events"] = [{"id": "verified-result", "summary": "米拉核实了调查记录",
                               "participant_character_ids": ["mira"], "importance": 4,
                               "caused_by_event_ids": [anchor]}]
        return ModelResult(content=json.dumps({"turn": draft.model_dump(mode="json"), "state_delta": delta}),
                           model=self.model, usage={"prompt_tokens": 20, "completion_tokens": 10})


class Social:
    configured = True
    model = "fake-jev-f6-exit"

    def __init__(self):
        self.calls = []

    async def evaluate(self, payload, questions):
        self.calls.append((payload["turn_index"], payload, questions))
        answers = {}
        for key, question in questions.items():
            choices = question["criteria"]
            completion = next((k for k in choices if k.startswith("complete__")), None)
            option = completion or ("internal_reform" if "internal_reform" in choices else next(iter(choices)))
            answers[key] = {"type": "choice", "choice": option, "confidence": .99}
        return JevResult(answers=answers, model=self.model, usage={"input_tokens": 10, "output_tokens": 2})


@pytest.mark.parametrize("budget_allowed", [True, False])
def test_multiturn_feedback_private_rejection_and_atomic_reload(offline, monkeypatch, budget_allowed):
    world, initial = departure()
    initial.current_location_id = "port"
    primary, social = Primary(), Social()
    monkeypatch.setattr(story_director, "OpenAICompatibleClient", lambda: primary)
    monkeypatch.setattr(jev_simulation, "JevClient", lambda: social)
    monkeypatch.setattr(jev_simulation, "check_runtime_budget",
                        lambda *a, **k: SimpleNamespace(allowed=budget_allowed, estimated_cost_usd=.001))
    async def route(request, *, runtime_metadata=None):
        return ActionRoute(mode="deepseek", reason="fake")
    monkeypatch.setattr(main_module, "route_player_action", route)
    client = TestClient(main_module.app, raise_server_exceptions=False)
    sid = seed(world, initial)
    url = f"/api/sessions/{sid}/turns"
    snapshot = initial.model_dump(mode="json")
    for revision in range(6, 10):
        ep = ok(client.post("/api/game/turn", json={"world": world.model_dump(mode="json"),
                "world_state": snapshot, "player_action": "核验"}))
        req = {"player_action": "核验", "request_id": f"f6-exit-{revision}"}
        if revision == 9:
            # Fail the actual append transaction after the candidate, including
            # its provider attempts, has been produced. No persisted side effects.
            before = get_session(sid)
            with get_connection() as db:
                db.execute("CREATE TRIGGER fail_f6_exit BEFORE INSERT ON session_turns "
                           "BEGIN SELECT RAISE(ABORT, 'synthetic rollback'); END")
            assert client.post(url, json=req).status_code == 500
            after = get_session(sid)
            assert after["world_state"] == before["world_state"]
            assert after["runtime_metadata"] == before["runtime_metadata"]
            assert after["turn_count"] == before["turn_count"]
            with get_connection() as db:
                db.execute("DROP TRIGGER fail_f6_exit")
        saved = ok(client.post(url, json=req))
        snapshot = saved["world_state"]
        assert snapshot == ep["world_state"]
        assert saved["turn"] == ep["turn"]
        loaded = get_session(sid)
        assert loaded["world_state"].model_dump(mode="json") == snapshot
        assert loaded["turn_count"] == revision
        assert (snapshot["turn_index"], snapshot["day_index"], snapshot["minute_of_day"]) == (revision, 3, 5)
        plan = snapshot["npc_plans"][0]
        assert plan["steps"][0]["status"] == "completed"
        assert plan["steps"][1]["status"] == ("completed" if revision == 9 and budget_allowed else "in_progress")
        assert snapshot["npc_plans"][1]["steps"][0]["status"] == "pending"
        arrivals = [e for e in snapshot["events"] if e["event_type"] == "npc_arrival"]
        assert len(arrivals) == 1
        starts = [e for e in snapshot["events"] if e["event_type"] == "npc_action" and e["turn_index"] == 6]
        assert len(starts) == 1 and arrivals[0]["id"] in starts[0]["caused_by_event_ids"]
        assert not any(e["event_type"] == "npc_action" and e["turn_index"] in (7, 8) for e in snapshot["events"])
        assert not any(e["event_type"] == "faction_action" for e in snapshot["events"])
        if revision >= 7:
            private = next(e for e in snapshot["events"] if e["id"] == "turn-7-private-result")
            assert private["known_by_character_ids"] == ["hero"]
        if revision == 7:
            assert saved["turn"]["speaker_name"] == "旁白"
            assert "未经核实的成功" not in saved["turn"]["narration"]
        if revision == 9 and budget_allowed:
            completed = [e for e in snapshot["events"] if e["event_type"] == "npc_action" and e["turn_index"] == 9]
            assert len(completed) == 1 and completed[0]["caused_by_event_ids"] == ["turn-9-verified-result"]
        expected_calls = revision - 5 + int(budget_allowed) * (1 + int(revision == 9))
        assert snapshot["model_usage_total_calls"] == loaded["runtime_metadata"].total_calls == expected_calls
        count = (len(primary.calls), len(social.calls))
        assert client.post(url, json=req).status_code == 409
        assert (len(primary.calls), len(social.calls)) == count
    assert primary.calls == [5, 5, 6, 6, 7, 7, 8, 8, 8]
    assert [turn for turn, _, _ in social.calls] == ([6, 6, 9, 9, 9] if budget_allowed else [])
    for turn, payload, questions in social.calls:
        assert len(questions) <= SOCIAL_LIMITS.questions
        if turn == 6:
            assert "npc_mira" not in questions
        if turn == 9:
            owner = payload["entities"]["npc:mira"]
            assert "private-result" not in json.dumps(owner, ensure_ascii=False)
            assert any(k.startswith("complete__") for k in questions["npc_mira"]["criteria"])


@pytest.mark.parametrize("profile", ["investigate", "prepare", "absent"])
def test_actual_profile_contrast_and_legacy_wait(offline, profile):
    world, state = fixture()
    at_boundary(world, state)
    if profile == "prepare":
        world.world_bible.characters[1].psychology = PsychologyProfile(
            facets={"intellectual_curiosity": 0, "organization": 100},
            values={"self_direction": 0, "achievement": 100})
    elif profile == "absent":
        world.world_bible.characters[1].psychology = None
    sid = seed(world, state)
    ep = ok(offline.post("/api/game/turn", json={"world": world.model_dump(mode="json"),
            "world_state": state.model_dump(mode="json"), "player_action": f"界面行动 {state.turn_index} 等待 15"}))
    saved = ok(offline.post(f"/api/sessions/{sid}/turns", json={"player_action": f"界面行动 {state.turn_index} 等待 15"}))
    for result in (ep, saved):
        facts = result["world_state"]
        running = [p["id"] for p in facts["npc_plans"] if p["steps"][0]["status"] == "in_progress"]
        assert running == ({"investigate": ["inspect"], "prepare": ["prepare"], "absent": []}[profile])
        assert facts["model_usage_total_calls"] == 0
    assert ep["world_state"] == saved["world_state"]


def test_actual_many_actor_cap_private_and_absent_wait(offline):
    world, state = fixture()
    at_boundary(world, state)
    template = world.world_bible.characters[1]
    plan_template = state.npc_plans[0]
    world.world_bible.characters = [world.world_bible.characters[0]]
    world.world_bible.factions = []
    state.faction_states = []
    state.npc_goals, state.npc_plans = [], []
    state.events[0].known_by_character_ids = []
    for i in reversed(range(8)):
        actor = template.model_copy(deep=True)
        actor.id, actor.name, actor.faction_ids = f"npc{i}", f"人物{i}", []
        # Invalid candidates sort before every valid one, so the cap cannot
        # accidentally hide a missing presence or knowledge check.
        if i == 0:
            actor.daily_schedule = []
        world.world_bible.characters.append(actor)
        if i != 1:
            state.events[0].known_by_character_ids.append(actor.id)
        state.npc_goals.append(NPCGoalRecord(character_id=actor.id, goal_id="g1"))
        plan = plan_template.model_copy(deep=True)
        plan.id, plan.character_id = f"plan{i}", actor.id
        state.npc_plans.append(plan)
    sid = seed(world, state)
    ep = ok(offline.post("/api/game/turn", json={"world": world.model_dump(mode="json"),
            "world_state": state.model_dump(mode="json"), "player_action": f"界面行动 {state.turn_index} 等待 15"}))
    saved = ok(offline.post(f"/api/sessions/{sid}/turns", json={"player_action": f"界面行动 {state.turn_index} 等待 15"}))
    assert ep["world_state"] == saved["world_state"]
    facts = saved["world_state"]
    running = {p["character_id"] for p in facts["npc_plans"] if p["steps"][0]["status"] == "in_progress"}
    assert running == {"npc2", "npc3", "npc4", "npc5"}
    assert len(running) == SOCIAL_LIMITS.npc_actions
    assert facts["model_usage_total_calls"] == 0
    assert not any(e["event_type"] == "faction_action" for e in facts["events"])
