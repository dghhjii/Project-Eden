"""No-provider preflight for the exact historical world and runner hooks."""
from pathlib import Path
from test_local_npc_behavior import offline
from test_wsi_dynamic_world import runner,total_money
from app.services.urs_rights import has_right
from test_urs_rights import ref

def test_dynasty_review_and_real_saved_intervals(offline,monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1]/"scripts"))
    from f10_dynasty_150 import reviewed_dynasty,snapshot,scripted
    world=reviewed_dynasty()
    sid,state,call=runner(offline,monkeypatch,world,True)
    assert world.world_bible.genre=="古代王朝"
    assert has_right(world,state,ref("character","hero"),ref("faction","guild"),"root_authority")
    total=total_money(world,state)
    for n in range(1,9):
        ui=offline.get(f"/api/sessions/{sid}/ui-actions?institutions=true").json()
        choice=scripted(n,state.model_dump(mode="json"),ui["actions"])
        action=choice[0] if choice else f"界面行动 {state.turn_index} 等待 15"
        old=state.model_dump(mode="json")
        state=call(action,request_id=f"dynasty-preflight-{n}")
        row=snapshot(world,state,old)
        assert state.turn_index==n and total_money(world,state)==total
        assert sum(row["land_units"].values())==100
        assert all(x>=0 for x in row["population"].values())
    assert row["period"]>0 and row["harvest"]>=0
