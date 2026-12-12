"""F6-P06 bounded local plan acceptance; synthetic data and disposable DB only."""
import asyncio
from dataclasses import replace
from types import SimpleNamespace

import pytest

from app.compat.legacy_runtime import runtime_metadata_from_legacy_state
from app.repositories.sessions import append_turn, create_session, get_session
from app.schemas import StoryTurn, WorldLocation, WorldTaskRecord
from app.services import jev_simulation
from app.services.local_npc_planner import propose_local_task_plans
from app.services.local_npc_behavior import select_local_plan_starts
from app.services.state_transition import StateTransitionService
from test_local_first_social import FakeJev
from test_local_npc_behavior import fixture, at_boundary, offline
from test_local_wait_relevance import Disabled


def setup(remote=False):
    world, state = fixture()
    state.npc_plans = []
    state.npc_goals[0].last_event_id = "market-dispute"
    state.npc_goals[0].last_updated_turn = 3
    destination = "port"
    if remote:
        world.world_bible.locations.append(WorldLocation(id="archive", name="档案室", description="测试地点"))
        destination = "archive"
    state.events[0].location_id = destination
    state.tasks = [WorldTaskRecord(id="audit", title="核查运输", owner_character_ids=["mira"],
                                   goal_character_id="mira", goal_id="g1", location_id=destination,
                                   related_event_ids=["market-dispute"], created_turn=3, updated_turn=3)]
    return world, state


def due(remote=False):
    world, previous = setup(remote)
    state = previous.model_copy(deep=True)
    state.turn_index += 1
    state.day_index += 1
    return world, previous, state


def propose(world, previous, state, fake):
    runtime = runtime_metadata_from_legacy_state(state)
    proposal = asyncio.run(jev_simulation.propose_jev_social_simulation(
        world, previous, state, state.turn_index, runtime_metadata=runtime, jev_client=fake))
    return proposal, runtime


@pytest.mark.parametrize("remote", [False, True])
def test_plan_creation_is_detached_and_accepted_without_start(remote):
    world, previous, state = due(remote)
    before = state.model_dump_json()
    batch, runtime = propose(world, previous, state, Disabled())
    assert batch is not None and not batch.npc_actions
    plan, = batch.npc_plan_creations
    assert plan.source_event_id == "market-dispute"
    assert [s.action_type for s in plan.steps] == (["travel", "investigate"] if remote else ["investigate", "prepare"])
    assert plan.steps[1].depends_on_step_ids == [plan.steps[0].id]
    assert state.model_dump_json() == before and runtime.total_calls == 0
    accepted, warnings = StateTransitionService.apply_social_proposal(world, state, batch)
    assert not warnings
    assert accepted.npc_plans[0].id == plan.id
    assert accepted.npc_plans[0].current_step_id == plan.steps[0].id
    assert all(s.status == "pending" and s.progress == 0 for s in accepted.npc_plans[0].steps)
    # Fixture assigns location_id after model construction; acceptance projects
    # precisely that derived reference, without changing any other event field.
    assert state.events[0].location_ref is None
    expected_events = [event.model_copy(deep=True) for event in state.events]
    expected_events[0].sync_legacy_event_refs()
    assert accepted.events[0].location_ref == expected_events[0].location_ref
    assert expected_events[0].location_ref is not None
    assert expected_events[0].location_ref.kind == "location"
    assert expected_events[0].location_ref.id == ("archive" if remote else "port")
    assert accepted.events == expected_events
    assert accepted.tasks == state.tasks
    assert state.model_dump_json() == before
    assert accepted.npc_goals == state.npc_goals and accepted.minute_of_day == state.minute_of_day
    assert propose_local_task_plans(world, accepted) == ()
    later = accepted.model_copy(update={"turn_index": accepted.turn_index + 1})
    action, = select_local_plan_starts(world, later)
    assert action.plan_id == plan.id and action.step_id == plan.steps[0].id
    assert action.status == "in_progress"


@pytest.mark.parametrize("defect", ["no_task", "no_source", "private", "future", "duplicate_event",
    "duplicate_task", "wrong_owner", "unknown_location", "wrong_location", "no_presence",
    "suspended", "no_profile", "closed_task", "old_plan", "unrelated_trigger"])
def test_no_path_is_wait(defect):
    world, state = setup()
    if defect == "no_task": state.tasks = []
    elif defect == "no_source": state.npc_goals[0].last_event_id = ""
    elif defect == "private": state.events[0].known_by_character_ids = ["hero"]
    elif defect == "future": state.events[0].minute_of_day = 541
    elif defect == "duplicate_event": state.events.append(state.events[0].model_copy(deep=True))
    elif defect == "duplicate_task": state.tasks.append(state.tasks[0].model_copy(deep=True))
    elif defect == "wrong_owner": state.tasks[0].owner_character_ids = ["hero"]
    elif defect == "unknown_location":
        state.tasks[0].location_id = state.events[0].location_id = "ghost"
    elif defect == "wrong_location": state.events[0].location_id = None
    elif defect == "no_presence": world.world_bible.characters[1].daily_schedule = []
    elif defect == "suspended": state.npc_goals[0].status = "suspended"
    elif defect == "no_profile": world.world_bible.characters[1].psychology = None
    elif defect == "closed_task": state.tasks[0].status = "completed"
    elif defect == "old_plan":
        _, prior = fixture()
        old = prior.npc_plans[0]
        old.status = "abandoned"
        state.npc_plans = [old]
    triggers = frozenset({"unrelated"}) if defect == "unrelated_trigger" else None
    assert propose_local_task_plans(world, state, trigger_event_ids=triggers) == ()


def test_existing_authority_rejects_invalid_dependency_and_stale_batch():
    world, previous, state = due()
    batch, _ = propose(world, previous, state, Disabled())
    plan, = batch.npc_plan_creations
    bad = plan.model_copy(deep=True)
    bad.steps[1].depends_on_step_ids = ["unknown"]
    blocked, warnings = StateTransitionService.apply_social_proposal(
        world, state, replace(batch, npc_plan_creations=(bad,)))
    assert not blocked.npc_plans and warnings
    stale = state.model_copy(deep=True)
    stale.tasks[0].title = "changed"
    blocked, warnings = StateTransitionService.apply_social_proposal(world, stale, batch)
    assert not blocked.npc_plans and warnings


def test_cap_and_determinism():
    world, state = setup()
    actor = world.world_bible.characters[1]
    template_goal = state.npc_goals[0]
    template_task = state.tasks[0]
    for i in reversed(range(6)):
        clone = actor.model_copy(deep=True)
        clone.id, clone.name = f"actor{i}", f"人物{i}"
        world.world_bible.characters.append(clone)
        state.events[0].known_by_character_ids.append(clone.id)
        state.npc_goals.append(template_goal.model_copy(update={"character_id": clone.id}))
        state.tasks.append(template_task.model_copy(update={"id": f"task{i}", "goal_character_id": clone.id,
                                                           "owner_character_ids": [clone.id]}))
    proposals = propose_local_task_plans(world, state)
    assert [p.character_id for p in proposals] == ["actor0", "actor1", "actor2", "actor3"]
    state.npc_goals.reverse()
    state.tasks.reverse()
    assert propose_local_task_plans(world, state) == proposals


@pytest.mark.parametrize("mode", ["success", "denied", "error"])
def test_enabled_fake_port_preserves_local_plan(mode, monkeypatch):
    world, previous, state = due()
    fake = FakeJev(fail=mode == "error")
    allowed = mode != "denied"
    monkeypatch.setattr(jev_simulation, "check_runtime_budget",
                        lambda *a, **k: SimpleNamespace(allowed=allowed, estimated_cost_usd=0.001))
    batch, runtime = propose(world, previous, state, fake)
    assert len(batch.npc_plan_creations) == 1 and not batch.npc_actions
    assert len(fake.calls) == int(allowed) == runtime.total_calls


def test_actual_saved_and_ephemeral_plan_creation(offline):
    world, state = setup()
    at_boundary(world, state)
    opening = StoryTurn(chapter="序章", narration="开始", speaker_name="主角", speaker_role="玩家", dialogue="继续")
    sid = create_session(world, opening)["session_id"]
    for index in range(1, 5):
        prior = (get_session(sid)["world_state"].model_copy(update={"turn_index": index})
                 if index < 4 else state)
        assert append_turn(sid, "fixture", opening, ["fixture"] * index, prior, index - 1) == index
    ephemeral = offline.post("/api/game/turn", json={"world": world.model_dump(mode="json"),
                             "world_state": state.model_dump(mode="json"), "player_action": f"界面行动 {state.turn_index} 等待 15"})
    saved = offline.post(f"/api/sessions/{sid}/turns", json={"player_action": f"界面行动 {state.turn_index} 等待 15"})
    for response in (ephemeral, saved):
        assert response.status_code == 200, response.text
        result = response.json()["world_state"]
        assert len(result["npc_plans"]) == 1
        assert result["npc_plans"][0]["last_event_id"] == "market-dispute"
        assert result["npc_plans"][0]["steps"][0]["status"] == "pending"
        assert result["model_usage_total_calls"] == 0
        assert not any(e["event_type"] == "npc_action" for e in result["events"])
    loaded = offline.get(f"/api/sessions/{sid}").json()
    assert loaded["world_state"] == saved.json()["world_state"]
