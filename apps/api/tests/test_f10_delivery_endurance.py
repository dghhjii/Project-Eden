"""Five independent 200-action saved-API time and resource workloads."""
import os

import pytest

from app.database import create_database_backup, restore_database_backup
from scripts.f10_turn_evidence import classify_saved, has_player_rule_receipt
from test_local_npc_behavior import offline
from test_structured_actions import (
    RULE, natural_confirmation, saved_fixture, saved_options, saved_turn, world_fixture,
)


@pytest.mark.parametrize("genre,resource,label", [
    ("现代企业", "stock", "库存"),
    ("古代朝堂", "grain", "口粮"),
    ("修仙宗门", "spirit", "灵气"),
    ("校园社团", "supply", "器材"),
    ("科幻殖民地", "charge", "电量"),
])
def test_200_committed_actions_with_rejections_and_backup(offline, genre, resource, label):
    enabled=os.environ.get("EDEN_W4_ENDURANCE")=="1"
    if not enabled and os.environ.get("EDEN_W4_ENDURANCE_SMOKE")!="1":
        pytest.skip("W4 endurance is run by the dedicated offline job")
    count=200 if enabled else 8
    world=world_fixture(resource,label,"消耗"+label)
    world.world_bible.genre=genre
    world.world_bible.mechanics["actions"]["refill"]={
        "label":"补充"+label,"minutes":5,
        "success_effects":[{"role":"actor","attribute":resource,"op":"add","value":2}],
    }
    sid,_=saved_fixture(world)
    endpoint=f"/api/sessions/{sid}"
    before=offline.get(endpoint).json()
    expected_minutes=0
    for idx in range(count):
        request=f"endurance-{idx}"
        kind=idx%4
        if kind<2:
            rule=RULE if kind==0 else "refill"
            option=next(o for o in saved_options(offline,sid)["options"] if o["selection"]["action_id"]==rule)
            selection=(natural_confirmation(offline,world,before["world_state"],option,
                       sid=sid,request_id=request+"-preview") if idx%8<4 else option["selection"])
            response=saved_turn(offline,sid,selection,request_id=request)
            expected_minutes+=10 if kind==0 else 5
        else:
            minutes=60 if kind==2 else 15
            payload={"request_id":request,"player_action":f"界面行动 {idx} 等待 {minutes}"}
            response=offline.post(endpoint+"/turns",json=payload)
            rule=None
            expected_minutes+=minutes
        assert response.status_code==200, (idx,response.text)
        after=offline.get(endpoint).json()
        assert classify_saved(before,after,response.status_code,response.json()).kind=="committed"
        assert after["turn_count"]==idx+1==len(after["history"])
        if rule:
            assert has_player_rule_receipt(after,rule)
        state=after["world_state"]
        assert state["entity_attributes"]["character:hero"][resource] == (0 if kind==0 else 2)
        if (idx+1)%50==0 or idx==count-1:
            restore_database_backup(create_database_backup())
            assert offline.get(endpoint).json()==after
            replay=(saved_turn(offline,sid,selection,request_id=request) if rule else
                    offline.post(endpoint+"/turns",json=payload))
            assert replay.status_code==409 and replay.json()["detail"]["code"]=="request_already_committed"
            assert offline.get(endpoint).json()==after
        before=after
    start=480
    assert (state["day_index"]-1)*1440+state["minute_of_day"]==start+expected_minutes
