"""UI03/04 read-side and exact local actions; actual saved/ephemeral HTTP."""
from app.services.ui_actions import catalogue,local_turn
from app.services.state_engine import create_initial_world_state
from test_urs_rights import world_case
from test_local_npc_behavior import offline
import pytest


def test_read_only_and_stale_action():
    world=world_case()
    state=create_initial_world_state(world)
    before=state.model_dump(mode="json")
    data=catalogue(world,state)
    assert data["revision"]==state.turn_index
    turn,delta=local_turn(world,state,f"界面行动 {state.turn_index} 等待 35")
    assert delta.time_advance_minutes==35 and turn.chapter=="时间与移动"
    with pytest.raises(ValueError):
        local_turn(world,state,f"界面行动 {state.turn_index+1} 等待 35")
    with pytest.raises(ValueError):
        local_turn(world,state,f"界面行动 {state.turn_index} 等待 721")
    assert state.model_dump(mode="json")==before


def test_actual_ephemeral_wait(offline):
    world=world_case()
    state=create_initial_world_state(world)
    body={"world":world.model_dump(mode="json"),"world_state":state.model_dump(mode="json")}
    response=offline.post("/api/game/ui-actions",json=body)
    assert response.status_code==200,response.text
    result=offline.post("/api/game/turn",json={**body,"player_action":f"界面行动 {state.turn_index} 等待 35"})
    assert result.status_code==200,result.text
    after=result.json()["world_state"]
    assert after["turn_index"]==state.turn_index+1
    assert (after["day_index"]-state.day_index)*1440+after["minute_of_day"]-state.minute_of_day==35
