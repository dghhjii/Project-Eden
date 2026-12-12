"""Live JEV only; synthetic WCS fixture, native F4/F3 consumer, no real saves."""
import asyncio,json,os
from types import SimpleNamespace
import pytest
from app.services import decision_router as router
from app.services.jev_client import JevClient
from app.services.structured_actions import semantic_intent_options
from app.services.turn_coordinator import coordinate_turn
from test_wcs_tasks import fake
from test_urc03 import reviewed

@pytest.mark.skipif(os.environ.get("EDEN_RUN_LIVE_JEV_STRESS")!="1",
                    reason="billable JEV integration must be explicitly enabled after offline acceptance")
def test_live_jev_real_runtime(reviewed,monkeypatch):
    monkeypatch.setenv("JEV_ENABLED","true")
    client=JevClient()
    assert client.configured and client.model=="typesafe/jev-1.14.0"
    monkeypatch.setattr(router,"check_runtime_budget",lambda *a,**kw:SimpleNamespace(allowed=True,estimated_cost_usd=.00001))
    # The fixture uses a synthetic seven-stage WCS port, no actual DeepSeek.
    async def forbidden(*a,**kw):
        raise AssertionError("real DeepSeek forbidden")
    async def social(world,before,after,turn_index,**kw):
        return after,[]
    prompts=[
        ("我想钻研本领","practice"),("我打算喘口气恢复体力","rest"),
        ("我准备进一步磨炼自身本事","practice"),("我想歇息一阵恢复精神","rest"),
        ("我希望继续打磨自己的技艺","practice"),("我想让自己缓一缓","rest"),
        ("我想精进目前掌握的本领","practice"),("我想暂停活动养足精神","rest"),
        ("我想花些时间提高自己的技艺","practice"),("我想暂且歇一会儿","rest"),
        ("我准备继续钻研修行本事","practice"),("我想静下来恢复消耗的体力","rest")
    ]
    rows=[]; state=reviewed.world_state
    for prompt,expected in prompts:
        req=reviewed.model_copy(update={"player_action":prompt,"world_state":state})
        before=state.model_dump(mode="json")
        attrs=state.entity_attributes["character:hero"]
        energy,skill=attrs["energy"],attrs["skill"]
        eligible={x.selection.action_id for x in semantic_intent_options(req)}
        selected=asyncio.run(router.route_player_action(req,jev_client=client))
        row={"input":prompt,"expected":expected,"eligible":sorted(eligible),"route":selected.mode,"selected":selected.action_id,"confidence":selected.confidence,"usage":selected.usage,"accepted":False}
        if selected.mode=="local" and selected.action_id==expected:
            async def semantic(*a,**kw):return selected
            try:
                result=asyncio.run(coordinate_turn(req,direct_story=forbidden,run_social=social,ephemeral_semantic_route=semantic))
                after=result.world_state.entity_attributes["character:hero"]
                row.update(accepted=result.final_route=="local",skill_delta=after["skill"]-skill,energy_delta=after["energy"]-energy)
                row["correct_effect"]=row["accepted"] and ((row["skill_delta"],row["energy_delta"])==(5,-5) if expected=="practice" else (row["skill_delta"],row["energy_delta"])==(0,5))
                if row["correct_effect"]: state=result.world_state
            except Exception as exc:
                row["error"]=type(exc).__name__+": "+str(exc)[:400]
        assert req.world_state.model_dump(mode="json")==before
        rows.append(row)
    report={"cases":rows,"total":len(rows),"semantic_correct":sum(r["selected"]==r["expected"] and r["route"]=="local" for r in rows),"correct_settlement":sum(bool(r.get("correct_effect")) for r in rows),"deepseek_calls":0,"scope":"one synthetic reviewed world; sequential successful turns; no real save"}
    print("JEV_RUNTIME_RESULT "+json.dumps(report,ensure_ascii=False),flush=True)
    with open("jev-runtime-result.json","w",encoding="utf8") as f:json.dump(report,f,ensure_ascii=False,indent=2)
    assert report["correct_settlement"]==len(rows),report
