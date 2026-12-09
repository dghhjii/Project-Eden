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


def test_map_visibility_and_exact_move(offline):
    from app.schemas import WorldLocation
    world=world_case()
    current=world.world_bible.locations[0]
    current.connections=["ui-neighbor"]
    world.world_bible.locations.extend([WorldLocation(id="ui-neighbor",name="邻地",description="可到达"),
                                        WorldLocation(id="ui-hidden",name="隐秘地点",description="不应公开")])
    state=create_initial_world_state(world)
    before=state.model_dump(mode="json")
    known=catalogue(world,state)
    full=catalogue(world,state,all_information=True)
    assert "ui-hidden" not in {x["id"] for x in known["locations"]}
    assert next(x for x in full["locations"] if x["id"]=="ui-hidden")["move"] is None
    move=next(x["move"] for x in known["locations"] if x["id"]=="ui-neighbor")
    assert move
    body={"world":world.model_dump(mode="json"),"world_state":before}
    result=offline.post("/api/game/turn",json={**body,"player_action":move})
    assert result.status_code==200,result.text
    assert result.json()["world_state"]["current_location_id"]=="ui-neighbor"
    assert state.model_dump(mode="json")==before
    with pytest.raises(ValueError):
        local_turn(world,state,f"界面行动 {state.turn_index} 移动 ui-hidden")
