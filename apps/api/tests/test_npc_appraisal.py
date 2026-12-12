"""Actual accepted travel -> local appraisal -> controlled action, fake-only."""
import pytest

from app.domain.psychology import PsychologyProfile
from app.repositories.sessions import append_turn, create_session, get_session
from app.schemas import NPCActionProposal, NPCPlanStepRecord, StateDelta, StoryTurn, WorldLocation, WorldState
from app.services.local_npc_behavior import select_local_plan_starts
from app.services.npc_appraisal import arrival_appraisal
from app.services.state_transition import StateTransitionService
from test_local_npc_behavior import fixture, offline


def departure():
    world, state = fixture()
    actor = world.world_bible.characters[1]
    actor.psychology = PsychologyProfile(facets={"organization": 60})
    # Arrival at midnight must not coincide with a new scheduled shift.
    # Otherwise existing presence resolution correctly returns to the port.
    actor.daily_schedule[0].start_minute = 60
    world.world_bible.locations.append(WorldLocation(id="archive", name="档案馆", description="测试地点"))
    state.turn_index = 3
    state.minute_of_day = 1410
    state.world_time = "第 2 天 23:30"
    plan = state.npc_plans[0]
    plan.steps = [
        NPCPlanStepRecord(id="travel", title="前往档案馆", action_type="travel", location_id="archive"),
        NPCPlanStepRecord(id="inspect", title="调查", action_type="investigate", location_id="archive",
                          depends_on_step_ids=["travel"]),
    ]
    plan.current_step_id = "travel"
    state.npc_plans[1].steps[0].location_id = "archive"
    outcome = StateTransitionService.apply_with_outcome(world, state, StateDelta(
        time_advance_minutes=0, npc_actions=[NPCActionProposal(
            id="depart", character_id="mira", plan_id="inspect", step_id="travel", action_type="travel",
            summary="米拉出发前往档案馆。", source_event_id="market-dispute", travel_minutes=30,
        )]), 4)
    assert outcome.status == "accepted" and not outcome.warnings
    assert outcome.state.npc_travel[0].status == "traveling"
    before = StateTransitionService.apply_with_outcome(world, outcome.state,
                                                        StateDelta(time_advance_minutes=20), 5).state
    assert before.minute_of_day == 1430
    before.last_jev_evaluation_day = 2
    before.last_jev_evaluation_turn = 4
    return world, before


def arrived():
    world, before = departure()
    state = StateTransitionService.apply_with_outcome(world, before,
                                                       StateDelta(time_advance_minutes=15), 6).state
    assert state.day_index == 3 and state.minute_of_day == 5
    assert state.npc_travel[0].status == "arrived"
    return world, state


def appraisal(state):
    plan = state.npc_plans[0]
    return arrival_appraisal(state, "mira", plan, plan.steps[1])


def test_accepted_arrival_replay_and_decay():
    world, state = arrived()
    before = state.model_dump_json()
    receipt = appraisal(state)
    assert receipt is not None and receipt.version == 1
    assert receipt.elapsed_minutes == 5 and receipt.encouragement == 30
    assert appraisal(WorldState.model_validate_json(before)) == receipt
    assert appraisal(state) == receipt and state.model_dump_json() == before
    assert select_local_plan_starts(world, state)[0].plan_id == "inspect"
    # No elapsed minutes: no decay, even after another accepted turn.
    same = StateTransitionService.apply_with_outcome(world, state, StateDelta(time_advance_minutes=0), 7).state
    assert appraisal(same) == receipt
    # Advance in-game time, not wall clock. Pure projection, no accumulative state.
    late = state.model_copy(deep=True)
    late.minute_of_day = 300
    assert appraisal(late).encouragement == 0


@pytest.mark.parametrize("defect", ["private", "future", "duplicate", "pruned", "departure_pruned",
                                   "wrong_actor", "wrong_lineage", "wrong_clock", "duplicate_journey",
                                   "uncompleted", "no_dependency"])
def test_invalid_or_pruned_evidence_never_appraises(defect):
    world, state = arrived()
    travel = state.npc_travel[0]
    event = next(e for e in state.events if e.id == travel.arrival_event_id)
    if defect == "private": event.known_by_character_ids = ["hero"]
    elif defect == "future": event.turn_index = state.turn_index + 1
    elif defect == "duplicate": state.events.append(event.model_copy(deep=True))
    elif defect == "pruned": state.events.remove(event)
    elif defect == "departure_pruned": state.events = [e for e in state.events if e.id != travel.departure_event_id]
    elif defect == "wrong_actor": event.actor_ref = None
    elif defect == "wrong_lineage": event.source_action_id = "wrong"
    elif defect == "wrong_clock": event.minute_of_day = 1
    elif defect == "duplicate_journey": state.npc_travel.append(travel.model_copy(deep=True))
    elif defect == "uncompleted": state.npc_plans[0].steps[0].status = "pending"
    elif defect == "no_dependency": state.npc_plans[0].steps[1].depends_on_step_ids = []
    assert appraisal(state) is None


def test_feedback_changes_choice_only_when_evidence_is_retained():
    world, state = arrived()
    assert select_local_plan_starts(world, state)[0].plan_id == "inspect"
    # Remove the departure only: arrival remains a valid source for starting
    # the next step, but is insufficient for typed appraisal.
    state.events = [e for e in state.events if e.id != state.npc_travel[0].departure_event_id]
    assert appraisal(state) is None
    assert select_local_plan_starts(world, state)[0].plan_id == "prepare"


def assert_result(result):
    state = WorldState.model_validate(result["world_state"])
    assert (state.turn_index, state.day_index, state.minute_of_day) == (6, 3, 5)
    assert state.npc_plans[0].steps[0].status == "completed"
    assert state.npc_plans[0].steps[1].status == "in_progress"
    assert state.npc_plans[1].steps[0].status == "pending"
    assert state.model_usage_total_calls == 0
    events = [e for e in state.events if e.event_type == "npc_action" and e.turn_index == 6]
    assert len(events) == 1 and state.npc_travel[0].arrival_event_id in events[0].caused_by_event_ids


def test_actual_ephemeral_arrival_feedback(offline):
    world, state = departure()
    response = offline.post("/api/game/turn", json={"world": world.model_dump(mode="json"),
                            "world_state": state.model_dump(mode="json"), "player_action": "看看"})
    assert response.status_code == 200, response.text
    assert_result(response.json())


def test_actual_saved_arrival_feedback_and_reload(offline):
    world, state = departure()
    opening = StoryTurn(chapter="序章", narration="开始", speaker_name="主角", speaker_role="玩家", dialogue="继续")
    sid = create_session(world, opening)["session_id"]
    for index in range(1, 6):
        snapshot = (state if index == 5 else get_session(sid)["world_state"].model_copy(update={"turn_index": index}))
        assert append_turn(sid, "fixture", opening, ["fixture"]*index, snapshot, index-1) == index
    response = offline.post(f"/api/sessions/{sid}/turns", json={"player_action": f"界面行动 {state.turn_index} 等待 15"})
    assert response.status_code == 200, response.text
    assert_result(response.json())
    loaded = offline.get(f"/api/sessions/{sid}")
    assert loaded.status_code == 200
    assert_result(loaded.json())
