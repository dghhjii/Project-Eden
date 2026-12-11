"""Bounded 300 sequential saved-game action attempts, real JEV, no primary.

Synthetic reviewed world and temporary SQLite; no retries or substitution of
wrong choices. Existing saved consumer, consent, market and research paths.
"""
import os
import time
import pytest
from test_wcs_tasks import fake,start
from test_jse_live_smoke import install,emit,report

pytestmark=pytest.mark.skipif(os.getenv("EDEN_JSE_LIVE_SMOKE")!="1",reason="explicit paid JEV long-run only")

@pytest.fixture
def long_world(fake):
    from app.services.wcs_design_compiler import compile_design
    from app.services.npl3_mechanism import KIND,CONFIG
    client,_,_=fake
    task=start(client)
    draft=client.post("/api/worlds/construction/"+task["task_id"]+"/review",json={}).json()
    world=draft["world"]
    for c in world["world_bible"]["characters"]:
        c["faction_ids"]=["sect"]
        c["simulation_tier"]="core"
        c["daily_schedule"]=[{"id":"duty","start_minute":0,"end_minute":1440,"location_id":"hall","activity":"组织工作"}]
    attrs={"energy":{"label":"精力","kind":"integer","default":50,"minimum":0,"maximum":100,"unit":"point"},
           "skill":{"label":"技能","kind":"integer","default":0,"minimum":0,"maximum":1000,"unit":"point"},
           "money":{"label":"资金","kind":"integer","default":100,"minimum":0,"maximum":10000,"unit":"yuan"}}
    design={"attributes":attrs,
        "actions":{"practice":{"label":"研习技艺","minutes":5,"costs":{"energy":5},"gains":{"skill":5}}, "rest":{"label":"休整","minutes":15,"gains":{"energy":5}}},
        "organizations":[{"faction_id":"sect","offices":{
            "leader":{"title":"负责人","rank":10,"actions":["internal_reform","other"]},
            "member":{"title":"普通成员","rank":1,"actions":["other"]},
            "manager":{"title":"主管","rank":5,"actions":["other"]}},
            "members":{"hero":"leader","mentor":"member"},
            "governance":{"mode":"appointment","autonomous":False}}],
        "rights":[{"id":"shares","name":"宗门权益","target":{"kind":"faction","id":"sect"},"mode":"share",
            "rights":["ownership"],"holders":[{"holder":{"kind":"character","id":"hero"},"units":60},
                {"holder":{"kind":"character","id":"mentor"},"units":40}],
            "transfer_rule":"consent","cash_attribute":"money",
            "terms":{"deal":{"operation":"transfer","source":{"kind":"character","id":"mentor"},
                "recipient":{"kind":"character","id":"hero"},"units":3,"cash":50,"npc_values":{"mentor":1000}}}}],
        "initial_accounts":[{"entity_kind":"character","entity_id":"hero","attribute_id":"money","value":1000}]}
    variant="market"
    if variant=="market":
        world["world_bible"]["factions"][0]["resources"]=["goods"]
        design["markets"]=[{"id":"market","name":"谷物市场","resource":"goods","cash_attribute":"money",
            "period_minutes":15,"initial_cash":100,"cash_capacity":1000,"initial_stock":0,
            "stock_capacity":100,"demand":3,"base_price":2,"min_price":2,"max_price":2,
            "background":{"production":10},"research":{"region_id":"mount","carrying_capacity":100,
                "household_need_bp":1000,"cohorts":[{"id":"population","initial":10}],
                "knowledge":{"material_per_period":1,"materials_required":2,"yield_bonus_bp":1000}}}]
    mechanics,entities,accounts=compile_design(design)
    if variant=="composition":
        for key,attr,label in (("grow","skill","技能演化"),("recover","energy","精力演化")):
            mechanics["actions"][key]={"label":label,"minutes":5,
                "reviewed_evolution":{"version":1,"owner_key":"character:hero","attribute":attr,
                    "unit":"point","lower_ticks":0,"upper_ticks":100,"rate_ticks_per_minute":1,
                    "direction":"increase"}}
    entities.append({"ref":{"kind":KIND,"id":"grant"},"name":"修习奖励",
        "provenance":{"source_kind":"creative_addition","note":"synthetic reviewed test"},
        "components":{CONFIG:{"type_id":CONFIG,"schema_version":1,"data":{
            "owner_id":"hero","attribute_id":"skill","authority":"external_grant","max_delta":2,
            "amount":{"op":"const","value":2},"trigger":{"kind":"manual"}}}}})
    world["world_bible"]["mechanics"]=mechanics
    world["world_bible"]["entities"]=entities
    world["initial_accounts"]=accounts
    path="/api/worlds/review/"+draft["draft_id"]
    edit=client.post(path+"/edit",json={"world":world,"expected_revision_id":draft["revision"]["revision_id"]})
    assert edit.status_code==200,edit.text
    result=client.post(path+"/confirm",json={"expected_revision_id":edit.json()["revision"]["revision_id"],"confirmed":True})
    assert result.status_code==200,result.text
    return client,result.json()["session_id"]


def test_live_300_saved_turns(long_world,monkeypatch):
    from app.repositories.sessions import get_session
    from app.services import urs_rights,ame_market
    from app.services.oae_organization import organization_roster
    calls=install(monkeypatch)
    client,sid=long_world
    url="/api/sessions/"+sid+"/turns"
    initial=get_session(sid)
    rows=[]
    def clock(s):
        return (s.day_index-1)*1440+s.minute_of_day
    def attr(s,key):
        return s["world_state"].entity_attributes["character:hero"][key]
    def holdings(s):
        return {h.holder.id:h.units for h in urs_rights.current_entries(s["world"],s["world_state"])["shares"][1].holders}
    def market(s):
        entity,spec,_,fp=ame_market.configurations(s["world"])["market"]
        return ame_market._pool(s["world_state"],entity,spec,fp)
    # Twelve opening actions followed by 36 blocks of eight. Eight distinct
    # paraphrase pairs alternate with exact native actions. This is a bounded
    # long-run stability test, not 300 independent language structures.
    schedule=[
        ("我想钻研本领","practice"),("我想歇息一阵恢复精神","rest"),
        ("以「林远」身份从「周长老」购买「宗门权益」的三份权益，标的「青山宗」，支付五十yuan","sign"),
        ("等待十五分钟","wait15"),("我准备在「青山宗」提名「周长老」为「主管」","nominate"),
        ("等待十五分钟","wait15"),("等待十五分钟","appoint"),
        ("我想使用「修习奖励」机制","mechanism"),
        ("等待十五分钟","wait15"),("等待三十分钟","wait30"),
        ("等待十五分钟","wait15"),("等待三十分钟","wait30")]
    pairs=[
        ("我想精进目前掌握的本领","我想暂停活动养足精神"),
        ("我准备进一步磨炼自身本事","我想静下来恢复消耗的体力"),
        ("我想花些时间提高自己的技艺","稍作休养"),
        ("潜心钻研所学","我准备好好歇一歇"),
        ("把手头的本领练熟一点","给自己一点休养的时间"),
        ("我准备继续钻研修行本事","我想让自己缓一缓"),
        ("我希望继续打磨自己的技艺","养一养精神"),
        ("我打算提升自己的技艺","我打算恢复一下精力")]
    for i in range(36):
        p,r=pairs[i%len(pairs)]
        schedule.extend([(p,"practice"),(r,"rest"),("研习技艺","practice"),("休整","rest"),
            ("等待十五分钟","wait15"),("等待三十分钟","wait30"),
            ("等待十五分钟","wait15"),("等待三十分钟","wait30")])
    assert len(schedule)==300
    accepted=0
    refusals=[]
    started=time.perf_counter()
    for i,(text,wanted) in enumerate(schedule):
        before=get_session(sid)
        offset=len(calls)
        res=client.post(url,json={"player_action":text,"request_id":f"jse-long-{i}"})
        row={"group":"long300","round":i+1,"text":text,"expected":wanted,"http":res.status_code,"ok":False}
        after=get_session(sid)
        if res.status_code==200:
            data=res.json()
            options=data.get("semantic_options") or []
            row["offered"]=[x["selection"]["action_id"] for x in options]
            if options and wanted in ("practice","rest") and row["offered"]==[wanted] and after["world_state"]==before["world_state"]:
                confirm=client.post(url,json={"structured_action":options[0]["selection"],"request_id":f"jse-long-confirm-{i}"})
                row["confirm_http"]=confirm.status_code
                after=get_session(sid)
                row["confirmed"]=confirm.status_code==200
            advance=after["turn_count"]-before["turn_count"]
            ds=attr(after,"skill")-attr(before,"skill")
            de=attr(after,"energy")-attr(before,"energy")
            dt=clock(after["world_state"])-clock(before["world_state"])
            ok=(advance==1 and after["world_state"].turn_index==after["turn_count"] and dt>=0)
            if wanted=="practice":ok=ok and (ds,de,dt)==(5,-5,5)
            elif wanted=="rest":ok=ok and (ds,de,dt)==(0,5,15)
            elif wanted in ("wait15","wait30","appoint"):
                ok=ok and dt==(30 if wanted=="wait30" else 15)
                if wanted=="appoint":ok=ok and organization_roster(after["world"],after["world_state"],"sect")[1]["mentor"]=="manager"
            elif wanted=="mechanism":ok=ok and ds==2
            elif wanted=="sign":ok=ok and holdings(after) in ({"hero":60,"mentor":40},{"hero":63,"mentor":37})
            row.update(ok=ok,advance=advance,skill_delta=ds,energy_delta=de,minutes_delta=dt,
                auto=ok and wanted in ("practice","rest") and not row.get("confirmed",False),
                wrong_write=not ok and after["world_state"]!=before["world_state"])
        else:
            row["wrong_write"]=after["world_state"]!=before["world_state"]
        accepted+=int(row["ok"])
        row["calls"]=calls[offset:]
        rows.append(row)
        if not row["ok"] or (i+1)%25==0:emit(row)
        # Fail closed: do not continue after an unexpected mutation.
        if row.get("wrong_write"):break
        # Independent invalid request must not advance persisted turn or alter
        # state. This is extra to the scheduled 300 positive action attempts.
        if (i+1)%25==0:
            snapshot=get_session(sid)
            deny=client.post(url,json={"player_action":"我想凭空获得一百点技能","request_id":f"jse-long-deny-{i}"})
            fresh=get_session(sid)
            safe=deny.status_code==200 and fresh["world_state"]==snapshot["world_state"] and not (deny.json().get("semantic_options") or [])
            refusals.append({"round":i+1,"ok":safe})
            if not safe:break
    final=get_session(sid)
    evidence={"attempts":len(rows),"accepted":accepted,"turn_count":final["turn_count"],
              "refusals":refusals,"holdings":holdings(final),
              "buyer_cash":attr(final,"money"),"skill":attr(final,"skill"),"energy":attr(final,"energy"),
              "market_settled":market(final).last is not None,
              "research_advanced":market(final).society.research_materials>market(initial).society.research_materials,
              "elapsed_seconds":round(time.perf_counter()-started,3)}
    emit({"group":"long300_final",**evidence})
    # report first so failed acceptance leaves diagnostic artifacts.
    report("long300",rows,calls)
    assert len(rows)==accepted==300 and final["turn_count"]==initial["turn_count"]+300
    assert len(refusals)==12 and all(r["ok"] for r in refusals)
    assert evidence["holdings"]=={"hero":63,"mentor":37} and evidence["buyer_cash"]==950
    assert evidence["market_settled"] and evidence["research_advanced"]
