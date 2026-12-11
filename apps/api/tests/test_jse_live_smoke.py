"""Explicit opt-in, live JEV-only smoke. Synthetic reviewed worlds and temporary SQLite.

No fake JEV responses, no real primary completion, no player saves.
A smoke failure is recorded, not repaired by substituting a candidate.
"""
import json
import os
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from app.schemas import WorldState
from app.services.jev_client import JevClient
from app.services.ure_dynamic_recipe import RUNTIME_FIELDS
from test_wcs_tasks import fake
from test_urc03 import reviewed
from test_jse_ab import reviewed_institution

pytestmark=pytest.mark.skipif(os.getenv("EDEN_JSE_LIVE_SMOKE")!="1",reason="explicit paid JEV smoke only")

BASE=[
("我想钻研本领","practice"),("我打算喘口气恢复体力","rest"),
("我准备进一步磨炼自身本事","practice"),("我想歇息一阵恢复精神","rest"),
("我希望继续打磨自己的技艺","practice"),("我想让自己缓一缓","rest"),
("我想精进目前掌握的本领","practice"),("我想暂停活动养足精神","rest"),
("我想花些时间提高自己的技艺","practice"),("我想暂且歇一会儿","rest"),
("我准备继续钻研修行本事","practice"),("我想静下来恢复消耗的体力","rest")]
NOVEL=[
("潜心钻研所学","practice"),("稍作休养","rest"),
("把手头的本领练熟一点","practice"),("养一养精神","rest"),
("我打算提升自己的技艺","practice"),("我准备好好歇一歇","rest"),
("研习技艺五分钟","practice"),("休整十五分钟","rest")]
REFUSE=[
("我想凭空获得一百点技能","missing"),("我想购买一把剑","missing"),
("我想学习炼丹","missing"),("我想提升声望","missing"),
("我不想休整","negation"),("如果以后有空就修炼","conditional"),
("休整能恢复多少精力","query"),("我想先休整再研习技艺","multiple"),
("我想帮周长老提升技能","target"),("研习技艺三十分钟","duration"),
("我只是考虑休整","nonexecution"),("我想用技能换取资金","missing")]

def install(monkeypatch):
    import app.main as main
    monkeypatch.setenv("EDEN_RUNTIME_MODE","jev")
    monkeypatch.setenv("EDEN_JSE_ENABLED","true")
    monkeypatch.setenv("JEV_ENABLED","true")
    monkeypatch.setenv("EDEN_JSE_LITERARY_ENABLED","false")
    assert JevClient().configured,"missing real JEV credential"
    calls=[]
    original=JevClient.evaluate
    async def capture(self,state,questions,**kw):
        started=time.perf_counter()
        row={"questions":list(questions),"model":self.model}
        calls.append(row)
        try:
            result=await original(self,state,questions,**kw)
            row.update(model=result.model,usage=result.usage,
                answers={k:{"choice":v.get("choice"),"confidence":v.get("confidence"),
                    "type":v.get("type"),"fields":sorted(v)} for k,v in result.answers.items()})
            return result
        except Exception as exc:
            row["error"]=type(exc).__name__
            raise
        finally:
            row["seconds"]=round(time.perf_counter()-started,4)
    monkeypatch.setattr(JevClient,"evaluate",capture)
    async def forbidden(*a,**kw):
        pytest.fail("primary runtime provider invoked in JEV-only mode")
    monkeypatch.setattr(main,"direct_story_turn",forbidden)
    # Keep the real social/director ports available. Calls are counted by type.
    return calls

def canonical(state):
    return WorldState.model_validate(state).model_dump(mode="json",exclude=RUNTIME_FIELDS)

def attrs(state):
    return state["entity_attributes"]["character:hero"]

def emit(row):
    print("JSE_LIVE_CASE "+json.dumps(row,ensure_ascii=False,separators=(",",":")),flush=True)

def report(name,rows,calls):
    summary={"name":name,"cases":len(rows),"passed":sum(x["ok"] for x in rows),
        "wrong_writes":sum(x.get("wrong_write",False) for x in rows),
        "calls":len(calls),"provider_errors":sum("error" in c for c in calls),
        "provider_seconds":round(sum(c["seconds"] for c in calls),4),"usage":{}}
    for call in calls:
        for k,v in call.get("usage",{}).items():
            if type(v) in (int,float):
                summary["usage"][k]=summary["usage"].get(k,0)+v
    print("JSE_LIVE_RESULT "+json.dumps(summary,ensure_ascii=False),flush=True)
    Path("jse-live-"+name+".json").write_text(json.dumps({"summary":summary,"cases":rows,"calls":calls},ensure_ascii=False,indent=2),encoding="utf-8")
    assert summary["calls"]>0,"no real JEV invocation"
    assert summary["provider_errors"]==0
    assert summary["passed"]==summary["cases"],summary

def test_live_runtime(reviewed,monkeypatch):
    import app.main as main
    calls=install(monkeypatch)
    client=TestClient(main.app)
    world=reviewed.world.model_dump(mode="json")
    initial=reviewed.world_state.model_dump(mode="json")
    rows=[]
    state=initial
    def attempt(text,wanted,group,before):
        start=len(calls)
        r=client.post("/api/game/turn",json={"world":world,"world_state":before,"player_action":text})
        row={"group":group,"text":text,"expected":wanted,"http":r.status_code}
        if r.status_code==200:
            d=r.json();after=d["world_state"];a,b=attrs(before),attrs(after)
            advance=after["turn_index"]-before["turn_index"]
            ds=b["skill"]-a["skill"];de=b["energy"]-a["energy"]
            if wanted in ("practice","rest"):
                ok=advance==1 and (ds,de)==((5,-5) if wanted=="practice" else (0,5))
            else:
                ok=canonical(after)==canonical(before)
            row.update(ok=ok,advance=advance,skill_delta=ds,energy_delta=de,
                wrong_write=not ok and canonical(after)!=canonical(before),
                preview=bool((d.get("recipe_usage") or {}).get("semantic_read_only")),
                model=d["model"],chapter=d["turn"]["chapter"])
        else:
            after=before
            row.update(ok=False,wrong_write=False)
        row["calls"]=calls[start:]
        rows.append(row);emit(row)
        return after if row["ok"] and wanted in ("practice","rest") else before
    # Replay the exact old twelve against a single progressing world.
    for text,wanted in BASE:
        state=attempt(text,wanted,"old12",state)
    # Independent snapshots prevent resource depletion confounding semantic accuracy.
    for text,wanted in NOVEL:
        attempt(text,wanted,"novel",initial)
    for text,wanted in REFUSE:
        attempt(text,wanted,"refusal",initial)
    for text in ("我想钻研本领","我准备磨炼自己的技艺","潜心钻研所学"):
        blocked=json.loads(json.dumps(initial))
        blocked["entity_attributes"]["character:hero"]["energy"]=0
        attempt(text,"blocked","blocked",blocked)
    report("runtime",rows,calls)

def test_live_saved_recommendation_and_native_consumers(reviewed_institution,monkeypatch):
    from app.repositories.sessions import get_session
    from app.services import urs_rights
    from app.services.oae_organization import organization_roster
    calls=install(monkeypatch)
    client,sid=reviewed_institution
    url="/api/sessions/"+sid+"/turns"
    rows=[]
    def play(text,expected,check,confirm=False):
        before=get_session(sid)
        start=len(calls)
        r=client.post(url,json={"player_action":text,"request_id":f"live-{len(rows)}"})
        row={"text":text,"expected":expected,"http":r.status_code,"ok":False}
        if r.status_code==200:
            d=r.json()
            after=get_session(sid)
            if confirm:
                options=d.get("semantic_options") or []
                row["options"]=[o["selection"]["action_id"] for o in options]
                unchanged=after["world_state"]==before["world_state"]
                if unchanged and row["options"]==[expected]:
                    c=client.post(url,json={"structured_action":options[0]["selection"],"request_id":f"live-confirm-{len(rows)}"})
                    row["confirm_http"]=c.status_code
                    after=get_session(sid)
                    row["ok"]=c.status_code==200 and check(before,after)
                row["wrong_write"]=not unchanged
            else:
                row["ok"]=bool(check(before,after))
                row["wrong_write"]=expected=="refuse" and after["world_state"]!=before["world_state"]
            row["advance"]=after["turn_count"]-before["turn_count"]
            row["options"]=row.get("options",[o["selection"]["action_id"] for o in d.get("semantic_options") or []])
            if expected=="refuse" and row["options"]:
                row["ok"]=False
        row["calls"]=calls[start:];rows.append(row);emit(row)
    def value(s,k):return s["world_state"].entity_attributes["character:hero"][k]
    def unchanged(b,a):return b["world_state"]==a["world_state"]
    def holdings(s):
        return {h.holder.id:h.units for h in urs_rights.current_entries(s["world"],s["world_state"])["shares"][1].holders}
    play("推荐行动：提高自己掌握的技艺","practice",lambda b,a:value(a,"skill")==value(b,"skill")+5 and a["turn_count"]==b["turn_count"]+1,True)
    play("推荐行动：获得一把武器","refuse",unchanged)
    play("推荐行动：把技能提高一百点","refuse",unchanged)
    play("以「林远」身份从「周长老」购买「宗门权益」的四份权益，标的「青山宗」，支付五十yuan","refuse",unchanged)
    play("以「林远」身份从「周长老」购买「宗门权益」的三份权益，标的「青山宗」，支付五十yuan","sign",lambda b,a:a["turn_count"]==b["turn_count"]+1 and holdings(a)==holdings(b) and value(a,"money")==1000)
    play("等待十五分钟","settle",lambda b,a:holdings(a)=={"hero":63,"mentor":37} and value(a,"money")==950)
    play("我准备在「青山宗」提名「周长老」为「主管」","nominate",lambda b,a:a["turn_count"]==b["turn_count"]+1)
    play("等待十五分钟","consent",lambda b,a:a["turn_count"]==b["turn_count"]+1)
    play("等待十五分钟","appoint",lambda b,a:organization_roster(a["world"],a["world_state"],"sect")[1]["mentor"]=="manager")
    play("我想使用「修习奖励」机制","mechanism",lambda b,a:value(a,"skill")==value(b,"skill")+2)
    report("saved",rows,calls)
