"""F6 first concrete local plan-selection path; only disposable fixtures."""
import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app import main as main_module
from app.domain.psychology import PsychologyProfile
from app.repositories.sessions import append_turn, create_session, get_session
from app.schemas import (
    NPCGoalDefinition, NPCGoalRecord, NPCPlanRecord, NPCPlanStepRecord,
    NPCScheduleEntry, StoryTurn, WorldEventRecord, WorldLocation,
)
from app.services import jev_simulation, story_director, llm_client
from app.services.local_npc_behavior import select_local_plan_starts
from app.services.state_transition import CURRENT_WORLD_STATE_SCHEMA_VERSION
from test_jev_simulation import make_world, make_state


def fixture():
    world = make_world()
    world.world_bible.locations = [WorldLocation(id="port", name="港口", description="测试地点")]
    actor = world.world_bible.characters[1]
    actor.psychology = PsychologyProfile(facets={"intellectual_curiosity": 100, "organization": 0},
                                         values={"self_direction": 100, "achievement": 0})
    actor.goals = [NPCGoalDefinition(id=key, title=key, description="测试目标", priority=3)
                   for key in ("g1", "g2")]
    actor.daily_schedule = [NPCScheduleEntry(id="duty", start_minute=0, end_minute=1440,
                                            location_id="port", activity="巡查")]
    state = make_state(day=2)
    state.schema_version = CURRENT_WORLD_STATE_SCHEMA_VERSION
    state.npc_goals = [NPCGoalRecord(character_id=actor.id, goal_id=g.id) for g in actor.goals]
    state.npc_plans = [NPCPlanRecord(
        id=key, character_id=actor.id, goal_id=goal, title=key, current_step_id="start",
        last_event_id="market-dispute", created_turn=3, updated_turn=3,
        steps=[NPCPlanStepRecord(id="start", title="开始", action_type=action, location_id="port"),
               NPCPlanStepRecord(id="next", title="下一步", action_type="prepare", location_id="port",
                                 depends_on_step_ids=["start"])])
        for key, goal, action in (("inspect", "g1", "investigate"), ("prepare", "g2", "prepare"))]
    return world, state


@pytest.mark.parametrize("bad", [
    {"facets": {"unknown": 10}}, {"facets": {"organization": True}},
    {"values": {"achievement": 101}}, {"values": {"security": "50"}},
    {"version": 2}, {"version": True}, {"untrusted": 50},
])
def test_strict_profile(bad):
    with pytest.raises(ValidationError):
        PsychologyProfile.model_validate(bad)


def test_preferences_are_deterministic_and_never_complete():
    world, state = fixture()
    before = state.model_dump_json()
    first, = select_local_plan_starts(world, state)
    assert first.plan_id == "inspect" and first.status == "in_progress" and first.progress == 0
    assert select_local_plan_starts(world, state) == (first,)
    state.events.append(WorldEventRecord(id="private", turn_index=4, summary="秘密",
                                        known_by_character_ids=["hero"], day_index=2, minute_of_day=530))
    assert select_local_plan_starts(world, state) == (first,)
    state.events.pop()
    assert state.model_dump_json() == before
    world.world_bible.characters[1].psychology = PsychologyProfile(
        facets={"intellectual_curiosity": 0, "organization": 100},
        values={"self_direction": 0, "achievement": 100})
    assert select_local_plan_starts(world, state)[0].plan_id == "prepare"


@pytest.mark.parametrize("defect", ["absent", "private", "future", "unknown", "no_presence", "goal", "dependency", "target", "in_progress", "duplicate"])
def test_no_unsupported_candidate(defect):
    world, state = fixture()
    actor = world.world_bible.characters[1]
    if defect == "absent": actor.psychology = None
    elif defect == "private": state.events[0].known_by_character_ids = ["hero"]
    elif defect == "future": state.events[0].minute_of_day = 541
    elif defect == "unknown": state.events = []
    elif defect == "no_presence": actor.daily_schedule = []
    elif defect == "goal":
        for g in state.npc_goals: g.status = "suspended"
    elif defect == "dependency":
        for p in state.npc_plans: p.steps[0].depends_on_step_ids = ["next"]
    elif defect == "target":
        for p in state.npc_plans: p.steps[0].target_character_id = "hero"
    elif defect == "in_progress":
        for p in state.npc_plans: p.steps[0].status = "in_progress"
    elif defect == "duplicate": state.events.append(state.events[0].model_copy(deep=True))
    assert select_local_plan_starts(world, state) == ()


@pytest.fixture
def offline(tmp_path, monkeypatch):
    monkeypatch.setenv("EDEN_DATABASE_PATH", str(tmp_path / "f6.db"))
    monkeypatch.setenv("EDEN_BUDGET_ENABLED", "false")
    class Disabled:
        configured = False
        async def complete(self, *args, **kwargs): pytest.fail("provider called")
        async def evaluate(self, *args, **kwargs): pytest.fail("provider called")
    monkeypatch.setattr(jev_simulation, "JevClient", Disabled)
    monkeypatch.setattr(story_director, "OpenAICompatibleClient", Disabled)
    def no_http(*args, **kwargs): pytest.fail("network called")
    monkeypatch.setattr(llm_client.httpx, "AsyncClient", no_http)
    return TestClient(main_module.app)


def at_boundary(world, state):
    state.turn_index = 4
    state.day_index = 2
    state.minute_of_day = 1430
    state.world_time = "第 2 天 23:50"
    state.last_jev_evaluation_day = 2
    state.last_jev_evaluation_turn = 3
    return state


def assert_started(result):
    s = result["world_state"]
    assert s["day_index"] == 3 and s["minute_of_day"] == 5
    assert s["turn_index"] == 5
    assert s["npc_plans"][0]["steps"][0]["status"] == "in_progress"
    assert s["npc_plans"][1]["steps"][0]["status"] == "pending"
    actions = [e for e in s["events"] if e["event_type"] == "npc_action" and e["turn_index"] == 5]
    assert len(actions) == 1 and actions[0]["actor_ref"]["id"] == "mira"
    assert actions[0]["caused_by_event_ids"] == ["market-dispute"]
    assert s["model_usage_total_calls"] == 0
    assert not s["simulation_decisions"]


def test_actual_ephemeral_offline_turn(offline):
    world, state = fixture()
    at_boundary(world, state)
    response = offline.post("/api/game/turn", json={"world": world.model_dump(mode="json"),
                             "world_state": state.model_dump(mode="json"), "player_action": "看看"})
    assert response.status_code == 200, response.text
    assert_started(response.json())


def test_actual_saved_offline_turn_reload(offline):
    world, state = fixture()
    at_boundary(world, state)
    opening = StoryTurn(chapter="序章", narration="开始", speaker_name="主角", speaker_role="玩家", dialogue="继续")
    sid = create_session(world, opening)["session_id"]
    # Seed synthetic pre-existing accepted-plan snapshot in a temporary DB,
    # using the existing append transaction (no actual user data).
    for index in range(1, 5):
        # All historical events/plan versions must be <= seed revision.
        if index < 4:
            base = get_session(sid)["world_state"].model_copy(update={"turn_index": index})
        else:
            base = state
        assert append_turn(sid, "fixture", opening, ["fixture"]*index, base, index-1) == index
    response = offline.post(f"/api/sessions/{sid}/turns", json={"player_action": f"界面行动 {state.turn_index} 等待 15"})
    assert response.status_code == 200, response.text
    assert_started(response.json())
    loaded = offline.get(f"/api/sessions/{sid}")
    assert loaded.status_code == 200
    assert_started(loaded.json())
    assert loaded.json()["world"]["world_bible"]["characters"][1]["psychology"]["facets"]["intellectual_curiosity"] == 100
    assert loaded.json()["turn_count"] == 5


def test_commitment_prevents_starting_another_pending_plan():
    world, state = fixture()
    state.npc_plans[0].steps[0].status = "in_progress"
    assert select_local_plan_starts(world, state) == ()


def test_global_cap_and_stable_ties():
    world, state = fixture()
    template = world.world_bible.characters[1]
    world.world_bible.characters = [world.world_bible.characters[0]]
    state.npc_goals, state.npc_plans = [], []
    state.events[0].known_by_character_ids = []
    for i in reversed(range(6)):
        actor = template.model_copy(deep=True)
        actor.id, actor.name = f"npc{i}", f"人物{i}"
        world.world_bible.characters.append(actor)
        state.events[0].known_by_character_ids.append(actor.id)
        state.npc_goals.append(NPCGoalRecord(character_id=actor.id, goal_id="g1"))
        state.npc_plans.append(NPCPlanRecord(
            id=f"plan{i}", character_id=actor.id, goal_id="g1", title="计划",
            current_step_id="start", last_event_id="market-dispute",
            steps=[NPCPlanStepRecord(id="start", title="核查", action_type="investigate", location_id="port"),
                   NPCPlanStepRecord(id="next", title="记录", action_type="prepare", location_id="port")]))
    assert [p.character_id for p in select_local_plan_starts(world, state)] == ["npc0", "npc1", "npc2", "npc3"]
    state.npc_plans.reverse()
    assert [p.character_id for p in select_local_plan_starts(world, state)] == ["npc0", "npc1", "npc2", "npc3"]


def test_provider_profile_is_not_authority_review_edit_is(offline, monkeypatch):
    from test_world_review_lifecycle import compile_draft, edit, confirm, install_mock, ok
    from app.services import world_compiler, world_review
    world, _ = fixture()
    monkeypatch.setattr(main_module, "review_workspace", world_review.ReviewWorkspace())
    mock = install_mock(monkeypatch, world.model_dump(mode="json"))
    pending = ok(compile_draft(offline, source=""))
    character = next(c for c in pending["world"]["world_bible"]["characters"] if c["id"] == "mira")
    assert character["psychology"] is None
    character["psychology"] = {"version": 1, "facets": {"organization": 90}, "values": {}}
    updated = ok(edit(offline, pending, pending["world"]))
    assert confirm(offline, pending).status_code == 409
    saved = ok(confirm(offline, updated))
    loaded = ok(offline.get("/api/sessions/" + saved["session_id"]))
    character = next(c for c in loaded["world"]["world_bible"]["characters"] if c["id"] == "mira")
    assert character["psychology"]["facets"] == {"organization": 90}
    assert len(mock.calls) == 1


def test_same_turn_retry_and_later_in_progress_no_retrigger(offline):
    world, state = fixture()
    at_boundary(world, state)
    request = {"world": world.model_dump(mode="json"), "world_state": state.model_dump(mode="json"), "player_action": "看看"}
    first = offline.post("/api/game/turn", json=request)
    assert first.status_code == 200
    second = offline.post("/api/game/turn", json={**request, "world_state": first.json()["world_state"]})
    assert second.status_code == 200
    assert len([e for e in second.json()["world_state"]["events"] if e["event_type"] == "npc_action"]) == 1
