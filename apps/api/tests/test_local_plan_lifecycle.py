"""P07 evidence-bound lifecycle on the actual state/turn paths (synthetic only)."""
import pytest

from app import main as main_module
from app.schemas import CacheMetrics, StateDelta, WorldLocation
from app.services import jev_simulation
from app.services.decision_router import ActionRoute
from app.services.local_npc_behavior import select_local_plan_starts
from app.services.state_transition import StateTransitionService, resolve_npc_presence
from test_local_npc_behavior import fixture, offline
from test_post_event_outcomes import DRAFT


def settle(world, state, **payload):
    before = state.model_dump_json()
    outcome = StateTransitionService.apply_with_outcome(
        world, state, StateDelta.model_validate({"time_advance_minutes": 0, **payload}), state.turn_index + 1)
    assert outcome.status == "accepted" and state.model_dump_json() == before
    return outcome


def started(travel=False):
    world, state = fixture()
    state.npc_plans = state.npc_plans[:1]
    if travel:
        world.world_bible.locations.append(WorldLocation(id="archive", name="档案馆", description="测试地点"))
        step = state.npc_plans[0].steps[0]
        step.action_type, step.location_id = "travel", "archive"
        state.npc_plans[0].steps[1].location_id = "archive"
    action, = select_local_plan_starts(world, state)
    outcome = settle(world, state, npc_actions=[action.model_dump()])
    assert not outcome.warnings
    assert outcome.state.npc_plans[0].steps[0].status == "in_progress"
    return world, outcome.state


def event(state, related=True, known=True):
    return {"id": "new-evidence", "summary": "测试新证据",
            "participant_character_ids": ["mira"] if known else ["hero"],
            "caused_by_event_ids": [state.npc_plans[0].last_event_id] if related else [],
            "importance": 4}


def completion(state, source):
    return {"id": "complete-step", "character_id": "mira", "plan_id": "inspect",
            "step_id": "start", "action_type": "investigate", "status": "completed",
            "progress": 100, "summary": "核查结束", "source_event_id": source}


@pytest.mark.parametrize("case", ["related", "unrelated", "private", "stale", "pending", "suspended"])
def test_completion_authority(case):
    world, state = started()
    source = state.npc_plans[0].steps[0].last_event_id
    if case == "pending":
        state.npc_plans[0].steps[0].status = "pending"
    if case == "suspended":
        state.npc_goals[0].status = "suspended"
    payload = {} if case == "stale" else {"events": [event(state, case != "unrelated", case != "private")]}
    outcome = settle(world, state, **payload, npc_actions=[completion(state, source if case == "stale" else "new-evidence")])
    plan = outcome.state.npc_plans[0]
    assert (plan.steps[0].status == "completed") == (case == "related")
    assert any(r.kind == "npc_plan_action" for r in outcome.receipts) == (case == "related")
    assert len([e for e in outcome.state.events if e.event_type == "npc_action"]) == (2 if case == "related" else 1)
    assert plan.steps[1].status == "pending"
    assert outcome.state.minute_of_day == state.minute_of_day
    assert outcome.state.npc_goals == state.npc_goals


@pytest.mark.parametrize("related", [True, False])
def test_residual_completion_candidates_match_authority(related):
    world, state = started()
    accepted = settle(world, state, events=[event(state, related)]).state
    presence = {p.character_id: p for p in resolve_npc_presence(world, accepted.day_index,
                                                                accepted.minute_of_day, accepted.npc_travel)}
    candidate = jev_simulation._eligible_autonomous_plan_completion(world, accepted, "mira", presence)
    assert bool(candidate) == related
    if related:
        assert {v["event_id"] for v in candidate["candidates"].values()} == {f"turn-{accepted.turn_index}-new-evidence"}


@pytest.mark.parametrize("case", ["related", "unrelated", "private", "stale"])
def test_pause_resume_cannot_reuse_stale_or_unrelated_evidence(case):
    world, state = started()
    source = state.npc_plans[0].last_event_id
    payload = {} if case == "stale" else {"events": [event(state, case != "unrelated", case != "private")]}
    update = {"plan_id": "inspect", "status": "paused", "reason": "暂缓",
              "source_event_id": source if case == "stale" else "new-evidence"}
    outcome = settle(world, state, **payload, npc_plan_status_updates=[update])
    paused = outcome.state
    assert (paused.npc_plans[0].status == "paused") == (case == "related")
    assert any(r.kind == "npc_plan_status" for r in outcome.receipts) == (case == "related")
    assert paused.npc_plans[0].steps == state.npc_plans[0].steps
    if case == "related":
        resume = {**update, "status": "active", "source_event_id": paused.npc_plans[0].last_event_id}
        rejected = settle(world, paused, npc_plan_status_updates=[resume])
        assert rejected.state.npc_plans[0].status == "paused"
        assert not any(r.kind == "npc_plan_status" for r in rejected.receipts)
        resumed = settle(world, paused, events=[event(paused)], npc_plan_status_updates=[
            {**resume, "source_event_id": "new-evidence"}])
        assert resumed.state.npc_plans[0].status == "active"
        assert resumed.state.npc_plans[0].steps[0].status == "in_progress"


def test_interruption_does_not_teleport_or_reopen_abandoned_journey():
    world, state = started(travel=True)
    travel = state.npc_travel[0]
    abandoned = settle(world, state, events=[event(state)], npc_plan_status_updates=[
        {"plan_id": "inspect", "status": "abandoned", "reason": "停止计划", "source_event_id": "new-evidence"}]).state
    assert abandoned.npc_plans[0].status == "abandoned"
    assert abandoned.npc_travel[0] == travel
    assert not any(p.character_id == "mira" for p in resolve_npc_presence(
        world, abandoned.day_index, abandoned.minute_of_day, abandoned.npc_travel))
    arrived = settle(world, abandoned, time_advance_minutes=60).state
    assert arrived.npc_travel[0].status == "arrived"
    assert arrived.npc_plans[0].status == "abandoned"
    assert arrived.npc_plans[0].steps[0].status == "completed"
    assert arrived.npc_plans[0].steps[1].status == "pending"
    assert len([e for e in arrived.events if e.event_type == "npc_arrival"]) == 1
    again = settle(world, arrived, time_advance_minutes=60).state
    assert len([e for e in again.events if e.event_type == "npc_arrival"]) == 1
    assert not select_local_plan_starts(world, again)


@pytest.mark.parametrize("related", [True, False])
def test_ephemeral_fake_director_interruption(offline, monkeypatch, related):
    world, state = started()
    async def route(request, *, runtime_metadata=None):
        return ActionRoute(mode="deepseek", reason="test")
    async def story(request, *, runtime_metadata=None):
        return DRAFT, StateDelta.model_validate({"time_advance_minutes": 0,
            "events": [event(state, related)], "npc_plan_status_updates": [
                {"plan_id": "inspect", "status": "paused", "reason": "暂缓",
                 "source_event_id": "new-evidence"}]}), "mock", CacheMetrics()
    monkeypatch.setattr(main_module, "route_player_action", route)
    monkeypatch.setattr(main_module, "direct_story_turn", story)
    response = offline.post("/api/game/turn", json={"world": world.model_dump(mode="json"),
                            "world_state": state.model_dump(mode="json"), "player_action": "核验"})
    assert response.status_code == 200, response.text
    result = response.json()["world_state"]
    assert result["npc_plans"][0]["status"] == ("paused" if related else "active")
    assert result["npc_plans"][0]["steps"][0]["status"] == "in_progress"
    assert result["minute_of_day"] == state.minute_of_day
    assert len([e for e in result["events"] if e["event_type"] == "npc_action"]) == 1
