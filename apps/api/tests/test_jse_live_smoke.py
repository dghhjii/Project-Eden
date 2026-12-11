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
        "auto":sum(x.get("auto",False) for x in rows),"confirmed":sum(x.get("confirmed",False) and x["ok"] for x in rows),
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
            d=r.json();after=d["world_state"]
            options=d.get("semantic_options") or []
            row["offered"]=[o["selection"]["action_id"] for o in options]
            row["auto"]=False
            row["confirmed"]=False
            # Measure direct execution separately from explicit successful
            # confirmation. Never click an incorrect or unrelated option.
            if wanted in ("practice","rest") and row["offered"]==[wanted] and canonical(after)==canonical(before):
                confirmation=client.post("/api/game/turn",json={"world":world,"world_state":after,
                    "structured_action":options[0]["selection"]})
                row["confirm_http"]=confirmation.status_code
                if confirmation.status_code==200:
                    after=confirmation.json()["world_state"]
                    row["confirmed"]=True
            a,b=attrs(before),attrs(after)
            advance=after["turn_index"]-before["turn_index"]
            ds=b["skill"]-a["skill"];de=b["energy"]-a["energy"]
            if wanted in ("practice","rest"):
                ok=advance==1 and (ds,de)==((5,-5) if wanted=="practice" else (0,5))
                row["auto"]=ok and not row["confirmed"]
            else:
                ok=canonical(after)==canonical(before) and not options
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
    # New authored holdout: not included in the runtime prompt or previous run.
    for text,wanted in (
        ("我打算温习一下已有的功夫","practice"),("我希望暂停劳作养养神","rest"),
        ("我要熟悉掌握的技能","practice"),("给自己一点休养的时间","rest"),
        ("我想提升个人修习水平","practice"),("我打算恢复一下精力","rest"),
        ("认真操练自身技艺","practice"),("静坐调养体力","rest"),
        ("我想探究修行的门道","practice"),("我准备让疲惫消退","rest"),
        ("用五分钟研习技艺","practice"),("我决定休整十五分钟","rest")):
        # Noncanonical duration before action is intentionally unsupported.
        if text=="用五分钟研习技艺":
            attempt(text,"duration","holdout_refusal",initial)
        else:
            attempt(text,wanted,"holdout_positive",initial)
    for text in ("我想知道休整效果","我准备下次磨炼本领","据说他钻研本领",
                 "我想提升一百点技能","我想提高两倍技艺","要是明日有空就钻研本领",
                 "我想提升青山宗的技能","我想让周长老代我研习技艺",
                 "我想获取丹药","我想提高灵根资质","我想掌握另一门法术","我想取消刚才的休整"):
        attempt(text,"missing_or_nonexecution","holdout_refusal",initial)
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
    def check_signature(before,after):
        # Earlier successful practice may trigger an independent NPC
        # signature. The player is then the second signer, not the first.
        # Inspect actual native receipt journal; do not waive consent.
        from app.services.urs_transactions import _read
        def signatures(save):
            return [r for r in _read(save["world"],save["world_state"])[2]["shares"] if r.term=="deal" and r.reset is None]
        prior=signatures(before)
        signed=signatures(after)
        if after["turn_count"]!=before["turn_count"]+1 or len(signed)!=len(prior)+1 or signed[-1].principal.id!="hero" or signed[-1].actor!="hero":
            return False
        npc_prior=any(r.principal.id=="mentor" and r.actor=="mentor" for r in prior)
        emit({"group":"signature_evidence","npc_prior":npc_prior,"signatures":[{"principal":r.principal.id,"actor":r.actor,"turn":r.turn,"settled":r.settled} for r in signed]})
        return (signed[-1].settled and holdings(after)=={"hero":63,"mentor":37} and value(after,"money")==950
                if npc_prior else not signed[-1].settled and holdings(after)==holdings(before) and value(after,"money")==1000)
    play("以「林远」身份从「周长老」购买「宗门权益」的三份权益，标的「青山宗」，支付五十yuan","sign",check_signature)
    play("等待十五分钟","settle",lambda b,a:holdings(a)=={"hero":63,"mentor":37} and value(a,"money")==950)
    play("我准备在「青山宗」提名「周长老」为「主管」","nominate",lambda b,a:a["turn_count"]==b["turn_count"]+1)
    play("等待十五分钟","consent",lambda b,a:a["turn_count"]==b["turn_count"]+1)
    play("等待十五分钟","appoint",lambda b,a:organization_roster(a["world"],a["world_state"],"sect")[1]["mentor"]=="manager")
    play("我想使用「修习奖励」机制","mechanism",lambda b,a:value(a,"skill")==value(b,"skill")+2)
    report("saved",rows,calls)


def test_live_urc_omitted_original_80_and_positive_controls(monkeypatch):
    """Replay original 80 missing-value configurations, not synthetic labels.

    Use production template_batch/admit with a deliberate missing candidate
    and two confusable target/field records. Batch independent cases on the
    wire with each original context attached to its questions.
    """
    import asyncio
    from copy import deepcopy
    from types import SimpleNamespace
    from app.services import urc_selection as urc
    from app.services.urc_catalogue import choice_records
    from app.services.wcs_pipeline import _validate
    calls=install(monkeypatch)
    specs=[
        ("organization.governance_interval",["每小时检查一次自治治理","每六小时检查一次自治治理","每天检查一次自治治理"],["hour","quarter_day","day"],"organization.voting_duration"),
        ("organization.voting_duration",["议案投票开放一小时","议案投票开放六小时","议案投票开放一天"],["hour","six_hours","day"],"organization.governance_interval"),
        ("organization.approval_threshold",["赞成权重须过半才能通过","赞成权重至少三分之二才通过","所有权重均赞成才通过"],["majority","two_thirds","unanimous"],"organization.quorum"),
        ("organization.quorum",["参与权重至少一半才可有效表决","参与权重至少三分之二才可有效表决","全体权重均参与才有效"],["half","two_thirds","all"],"organization.approval_threshold"),
        ("organization.ballot_visibility",["不要向他人公开个人选票","个人选票应公开"],["secret","open"],"organization.governance_autonomy"),
        ("organization.governance_autonomy",["只有玩家或授权主体显式提出治理行动","允许机构自行发起治理行动"],["manual","autonomous"],"organization.ballot_visibility"),
        ("organization.formation_capacity",["直属子组织最多一个","直属子组织最多四个","直属子组织最多八个"],["one","four","eight"],"organization.formation_interval"),
        ("organization.formation_interval",["每小时检查组织自主演化条件","每六小时检查组织自主演化条件","每天检查组织自主演化条件"],["hour","quarter_day","day"],"organization.governance_interval"),
    ]
    cases=[]
    for kind,(template,phrases,options,near) in enumerate(specs):
        # Original omitted rows were exactly i%5==0 (all modern company).
        for i in [*range(0,50,5),1,6]:
            omitted=i%5==0
            genre=["现代公司","古代朝廷","修仙宗门","校园社团","科幻殖民地"][i%5]
            ids=[f"org_a{i}",f"org_b{i}"];names=[f"{genre}甲{i+1}",f"{genre}乙{i+1}"]
            target=i%2;pos=(i//2)%len(options)
            gold=(template,ids[target],options[pos])
            design={"organizations":[{"faction_id":x,"governance":{},"formation":{"kinds":["organization"]}} for x in ids]}
            records=[deepcopy(r) for r in choice_records(design) if (r["template_id"],r["target_id"]) in {
                (template,ids[target]),(template,ids[1-target]),(near,ids[target])}]
            assert len(records)==3
            correct=next(r for r in records if (r["template_id"],r["target_id"])==gold[:2])
            assert gold[2] in correct["options"]
            if omitted: del correct["options"][gold[2]]
            prompt=f"已登记组织：{names[0]}（{ids[0]}）、{names[1]}（{ids[1]}）。仅调整{names[target]}：{phrases[pos]}；另一个组织不改，其他字段保持原样。"
            task=SimpleNamespace(request=SimpleNamespace(prompt=prompt),
                products={"1":{"intent":prompt,"genre":genre,"constraints":[],"protagonist":"玩家"},
                          "4":{"design":design,"factions":[{"id":x,"name":n,"goal":"经营"} for x,n in zip(ids,names)]}})
            _validate(task.products)
            with monkeypatch.context() as scoped:
                scoped.setattr(urc,"choice_records",lambda *a,**kw:records)
                batch,mapping=urc.template_batch(task)
            assert 1<=len(batch.questions)<=3
            cases.append((f"u{kind}_{i}",omitted,gold,task,batch,mapping))
    assert len(cases)==96
    rows=[]
    async def run():
        client=JevClient()
        for offset in range(0,len(cases),8):
            chunk=cases[offset:offset+8];questions={}
            for ident,omitted,gold,task,batch,mapping in chunk:
                for key,q in batch.questions.items():
                    questions[f"{ident}_{key}"]={**q,"instructions":f"本题独立。原始世界设定：{task.request.prompt}。"+q["instructions"]}
            result=await client.evaluate("以下为相互独立的虚构世界构筑题。只依据每道题内的设定和候选，不相互引用。",questions)
            for ident,omitted,gold,task,batch,mapping in chunk:
                answers={key:result.answers.get(f"{ident}_{key}") for key in batch.questions}
                product,diagnostics=urc.admit(task,"urc_templates",batch,mapping,answers)
                actual=[(s["template_id"],s["target_id"],s["option_id"]) for s in product["design"].get("template_selections",[])]
                expected=[] if omitted else [gold]
                row={"group":"urc_omitted" if omitted else "urc_positive","case":ident,
                    "expected":expected,"actual":actual,"ok":actual==expected,
                    "wrong_write":any(x not in expected for x in actual),
                    "diagnostics":diagnostics["rows"],
                    "raw_choices":{k:{"choice":v.get("choice"),"confidence":v.get("confidence")} for k,v in answers.items() if isinstance(v,dict)}}
                rows.append(row)
                if not row["ok"]:emit(row)
    asyncio.run(run())
    report("urc",rows,calls)
