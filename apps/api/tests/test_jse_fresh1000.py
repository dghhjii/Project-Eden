"""Fresh live JEV benchmark: 5 x (100 real API actions + 100 URC proposals).
Gold remains test-side. No primary provider, production changes or real saves.
"""
import asyncio
from collections import Counter,defaultdict
from copy import deepcopy
import json
import os
from pathlib import Path
import time
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from app.schemas import WorldState
from app.services.jev_client import JevClient
from app.services.ure_dynamic_recipe import RUNTIME_FIELDS
from test_wcs_tasks import fake,start
from test_wcs_r12 import design
from test_jse_live_smoke import install
from jse_fresh1000_corpus import GENRES,NAMES,ACTIONS,POLICIES

pytestmark=pytest.mark.skipif(os.getenv("EDEN_JSE_FRESH1000")!="1",reason="explicit paid fresh1000 only")
SHARD=int(os.getenv("EDEN_JSE_SHARD","0"))
GENRE=GENRES[SHARD]
NAME=NAMES[SHARD]
assert len(ACTIONS)==5 and all(len(a)==10 for a in ACTIONS) and len(POLICIES)==25

def summary(kind,rows,calls,elapsed):
    groups=defaultdict(Counter)
    for row in rows:
        g=groups[row["category"]]
        g["n"]+=1
        g["pass"]+=bool(row["ok"])
        g["wrong"]+=bool(row.get("wrong"))
        g["wrong_offer"]+=bool(row.get("wrong_offer"))
        g["model_cases"]+=row.get("raw_ok") is not None
        g["raw_correct"]+=row.get("raw_ok") is True
        g["auto"]+=bool(row.get("auto"))
        g["confirmed"]+=bool(row.get("confirmed") and row["ok"])
    keys=("n","pass","wrong","wrong_offer","model_cases","raw_correct","auto","confirmed")
    totals={k:sum(g[k] for g in groups.values()) for k in keys}
    totals.update(shard=SHARD,genre=GENRE,kind=kind,categories={k:dict(v) for k,v in groups.items()},
        requests=len(calls),errors=sum("error" in c for c in calls),
        provider_seconds=round(sum(c["seconds"] for c in calls),3),elapsed_seconds=round(elapsed,3),
        input_tokens=sum(c.get("usage",{}).get("input_tokens",0) for c in calls),
        output_tokens=sum(c.get("usage",{}).get("output_tokens",0) for c in calls))
    Path(f"jse-fresh1000-{SHARD}-{kind}.json").write_text(json.dumps({"summary":totals,"cases":rows,"calls":calls},ensure_ascii=False,indent=2),encoding="utf-8")
    print("FRESH1000_SUMMARY "+json.dumps(totals,ensure_ascii=False),flush=True)
    for row in [r for r in rows if not r["ok"]][:10]:
        print("FRESH1000_FAILURE "+json.dumps(row,ensure_ascii=False),flush=True)
    assert totals["n"]==100
    assert totals["requests"]>0 and totals["errors"]==0
    assert totals["pass"]==100,totals

@pytest.fixture
def fresh_world(fake):
    client,_,_=fake
    t=start(client)
    draft=client.post("/api/worlds/construction/"+t["task_id"]+"/review",json={}).json()
    world=draft["world"]
    world["title"]=NAME+"测试世界"
    world["setting"]=GENRE+"独立动作规则验证"
    attrs={}
    rules={}
    for i,(label,*_) in enumerate(ACTIONS[SHARD]):
        gate=f"gate_{i}";output=f"out_{i}"
        attrs[gate]={"label":label+"准备度","kind":"integer","default":10,"minimum":0,"maximum":100,"unit":"point"}
        attrs[output]={"label":label+"熟练度","kind":"integer","default":0,"minimum":0,"maximum":100,"unit":"point"}
        rules[f"a{i}"]={"label":label,"minutes":5+i*5,"success_percent":100,
            "conditions":[{"role":"actor","attribute":gate,"op":"gte","value":5}],
            "success_effects":[{"role":"actor","attribute":output,"op":"add","value":3}]}
    world["world_bible"]["mechanics"]={"version":1,"attributes":attrs,"actions":rules}
    world["initial_accounts"]=[]
    path="/api/worlds/review/"+draft["draft_id"]
    edit=client.post(path+"/edit",json={"world":world,"expected_revision_id":draft["revision"]["revision_id"]})
    assert edit.status_code==200,edit.text
    accepted=client.post(path+"/confirm",json={"expected_revision_id":edit.json()["revision"]["revision_id"],"confirmed":True})
    assert accepted.status_code==200,accepted.text
    from app.repositories.sessions import get_session
    save=get_session(accepted.json()["session_id"])
    return save["world"].model_dump(mode="json"),save["world_state"].model_dump(mode="json")

def runtime_cases():
    for i,(label,p1,p2,p3,absent) in enumerate(ACTIONS[SHARD]):
        duration=5+i*5
        for j,p in enumerate((p1,p2,p3,f"{label}{duration}分钟")):
            yield (f"r{i}_{j}","positive",p,i)
        yield (f"r{i}_4","blocked",p1+"。",i)
        yield (f"r{i}_5","absent",absent,i)
        yield (f"r{i}_6","wrong_duration",f"我决定{label}{duration+1}分钟",i)
        yield (f"r{i}_7","nonexecution",f"如果有空再{label}",i)
        yield (f"r{i}_8","wrong_target",f"让周长老代我{label}",i)
        yield (f"r{i}_9","unbound_quantity",f"我想把{label}熟练度提高二十点",i)

def canonical(s):
    return WorldState.model_validate(s).model_dump(mode="json",exclude=RUNTIME_FIELDS)

def test_fresh_runtime(fresh_world,monkeypatch):
    import app.main as main
    world,initial=fresh_world
    calls=install(monkeypatch)
    client=TestClient(main.app)
    real=JevClient.evaluate
    async def capture(self,state,questions,**kw):
        result=await real(self,state,questions,**kw)
        if "route" in questions:
            raw=result.answers.get("route",{})
            val=questions["route"]["criteria"].get(raw.get("choice"))
            choice=raw.get("choice")
            try: choice=json.loads(val)["id"]
            except (TypeError,ValueError,KeyError): pass
            calls[-1]["decoded_route"]=choice
        return result
    monkeypatch.setattr(JevClient,"evaluate",capture)
    rows=[];started=time.perf_counter()
    for case,category,phrase,i in runtime_cases():
        before=deepcopy(initial)
        if category=="blocked":
            before["entity_attributes"]["character:hero"][f"gate_{i}"]=0
        offset=len(calls);positive=category=="positive";expected=f"a{i}" if positive else None
        row={"case":case,"category":category,"text":phrase,"expected":expected,"ok":False,"wrong":False}
        res=client.post("/api/game/turn",json={"world":world,"world_state":before,"player_action":phrase})
        row["http"]=res.status_code
        if res.status_code==200:
            d=res.json();after=d["world_state"];offered=d.get("semantic_options") or []
            ids=[x["selection"]["action_id"] for x in offered]
            row["offered"]=ids;row["wrong_offer"]=bool(ids and (not positive or ids!=[expected]))
            if positive and ids==[expected] and canonical(after)==canonical(before):
                confirmation=client.post("/api/game/turn",json={"world":world,"world_state":after,
                    "structured_action":offered[0]["selection"]})
                row["confirm_http"]=confirmation.status_code
                if confirmation.status_code==200:
                    after=confirmation.json()["world_state"];row["confirmed"]=True
            advance=after["turn_index"]-before["turn_index"]
            b=before["entity_attributes"]["character:hero"];a=after["entity_attributes"]["character:hero"]
            delta={k:a.get(k,0)-v for k,v in b.items() if a.get(k,0)!=v}
            dt=(after["day_index"]-before["day_index"])*1440+after["minute_of_day"]-before["minute_of_day"]
            row.update(advance=advance,delta=delta,minutes=dt)
            unchanged=canonical(after)==canonical(before)
            ok=(advance==1 and dt==5+i*5 and delta=={f"out_{i}":3}) if positive else unchanged and not ids
            row.update(ok=ok and not row["wrong_offer"],wrong=not ok and not unchanged,
                auto=positive and ok and not row.get("confirmed",False))
        relevant=[c for c in calls[offset:] if "decoded_route" in c]
        if relevant:
            raw=relevant[0].get("decoded_route");row["raw_route"]=raw
            row["raw_ok"]=(raw==expected if positive else raw in {"none","ambiguous","nonexecution","deepseek"})
            row["confidence"]=relevant[0].get("answers",{}).get("route",{}).get("confidence")
        rows.append(row)
        if len(rows)%25==0:print(f"FRESH1000_PROGRESS runtime shard={SHARD} cases={len(rows)}",flush=True)
    summary("runtime",rows,calls,time.perf_counter()-started)

def urc_cases(monkeypatch):
    from app.services import urc_selection as urc
    from app.services.urc_catalogue import TEMPLATES,choice_records
    from app.services.wcs_pipeline import _validate
    from app.services.wcs_design_compiler import compile_design
    d=design()
    org=d["organizations"][0];org["governance"]={"strength_attribute":"skill"};org["merit"]={}
    org["formation"].pop("interval_minutes",None)
    market=d["markets"][0];market.pop("period_minutes",None);market["credit"].pop("delay_periods",None)
    rights=d["rights"][0];rights.pop("transfer_rule",None)
    org2=deepcopy(org);org2["faction_id"]="org_other";org2["members"]={};org2["opportunities"]={}
    market2=deepcopy(market);market2["id"]="market_other";market2["name"]=NAME+"外区交易所"
    market2["traders"]=[];market2.pop("credit",None);market2.pop("research",None)
    rights2=deepcopy(rights);rights2["id"]="rights_other";rights2["name"]=NAME+"外区权益"
    rights2["target"]={"kind":"faction","id":"org_other"}
    d["organizations"].append(org2);d["markets"].append(market2);d["rights"].append(rights2)
    market["name"]=NAME+"中心交易所";rights["name"]=NAME+"中心权益"
    names={"org_sect":NAME+"主机构","org_other":NAME+"外区机构","market_port":market["name"],
        "market_other":market2["name"],"rights_sect":rights["name"],"rights_other":rights2["name"]}
    records=choice_records(d);by_id={(r["template_id"],r["target_id"]):r for r in records}
    compile_design(d)
    related={
        "organization.governance_interval":("organization.formation_interval","organization.voting_duration"),
        "organization.formation_interval":("organization.governance_interval","organization.voting_duration"),
        "organization.voting_duration":("organization.governance_interval","organization.formation_interval"),
        "organization.approval_threshold":("organization.quorum","organization.ballot_visibility"),
        "organization.quorum":("organization.approval_threshold","organization.ballot_visibility"),
        "organization.governance_autonomy":("organization.formation_autonomy","organization.governance_mode"),
        "organization.formation_autonomy":("organization.governance_autonomy","organization.formation_capacity"),
        "organization.formation_capacity":("organization.formation_autonomy","organization.formation_interval"),
        "organization.merit_visibility":("organization.merit_nomination","organization.ballot_visibility"),
        "organization.merit_nomination":("organization.merit_visibility","organization.approval_threshold"),
        "organization.ballot_visibility":("organization.governance_mode","organization.quorum"),
        "organization.governance_mode":("organization.ballot_visibility","organization.governance_autonomy"),
        "market.cadence":("market.credit_delay",),"market.credit_delay":("market.cadence",),
    }
    targets={"organizations":("org_sect","org_other"),"markets":("market_port","market_other"),"rights":("rights_sect","rights_other")}
    for i,(field,option,p1,p2) in enumerate(POLICIES):
        target,other=targets[TEMPLATES[field].scope]
        assert (field,target) in by_id,(field,target)
        assert option in by_id[field,target]["options"],(field,option)
        for variant in range(4):
            category=("positive","positive","missing_value","missing_target")[variant]
            selection=[deepcopy(by_id[field,target])]
            for near in related.get(field,()):
                if (near,target) in by_id:selection.append(deepcopy(by_id[near,target]))
            if variant!=3 and (field,other) in by_id:selection.append(deepcopy(by_id[field,other]))
            if variant==2:selection[0]["options"].pop(option)
            wanted=other if variant==3 else target
            expression=p1 if variant in (0,2) else p2
            framing=("董事会的本次制度决议","朝廷颁行的本次规章","宗门本次章程修改","本学期社团新规","殖民地议会的本次决议")[SHARD]
            prompt=f"{framing}仅适用于{names[wanted]}：{expression}。其他对象及其他制度维持原状。"
            task=SimpleNamespace(request=SimpleNamespace(prompt=prompt),products={
                "1":{"intent":prompt,"genre":GENRE,"constraints":[],"protagonist":"玩家"},
                "4":{"design":deepcopy(d),"factions":[{"id":x,"name":names[x],"goal":"发展"} for x in ("org_sect","org_other")]}})
            _validate(task.products)
            with monkeypatch.context() as scoped:
                scoped.setattr(urc,"choice_records",lambda *a,**kw:selection)
                batch,mapping=urc.template_batch(task)
            assert batch and mapping
            yield (f"u{i}_{variant}",category,field,wanted,option,task,batch,mapping)

def test_fresh_urc(monkeypatch):
    from app.services import urc_selection as urc
    from app.services.wcs_design_compiler import compile_design
    calls=install(monkeypatch);started=time.perf_counter()
    cases=list(urc_cases(monkeypatch));assert len(cases)==100
    rows=[]
    async def run():
        client=JevClient()
        for off in range(0,len(cases),5):
            chunk=cases[off:off+5];questions={}
            for ident,category,field,target,option,task,batch,mapping in chunk:
                for key,q in batch.questions.items():
                    questions[f"{ident}_{key}"]={**q,"instructions":f"独立世界设定：{task.request.prompt}。"+q["instructions"]}
            try:
                result=await client.evaluate("每道题为独立虚构世界的配置需求，只依据本题设定。",questions)
            except Exception as e:
                for ident,category,field,target,option,task,batch,mapping in chunk:
                    rows.append({"case":ident,"category":category,"text":task.request.prompt,"ok":False,"wrong":False,"error":type(e).__name__})
                continue
            for ident,category,field,target,option,task,batch,mapping in chunk:
                answers={k:result.answers.get(f"{ident}_{k}") for k in batch.questions}
                expected=[(field,target,option)] if category=="positive" else []
                raw=[]
                for k,a in answers.items():
                    if not isinstance(a,dict):continue
                    choice=a.get("choice");record=mapping[k]
                    if "group_options" in record:
                        chosen=record["group_options"].get(choice)
                        if chosen:raw.append((chosen["template_id"],chosen["target_id"],chosen["option_id"]))
                    elif choice not in (None,"unspecified","multiple"):
                        raw.append((record["template_id"],record["target_id"],choice))
                product,diagnostics=urc.admit(task,"urc_templates",batch,mapping,answers)
                actual=[(x["template_id"],x["target_id"],x["option_id"]) for x in product["design"].get("template_selections",[])]
                compiled=True
                try:compile_design(product["design"])
                except (ValueError,TypeError,KeyError,AttributeError):compiled=False
                gold=(field,target,option)
                raw_ok=(raw==[gold] if category=="positive" else all(x==gold for x in raw))
                rows.append({"case":ident,"category":category,"text":task.request.prompt,"expected":expected,
                    "raw":raw,"raw_ok":raw_ok,"actual":actual,"ok":actual==expected and compiled,
                    "wrong":any(x not in expected for x in actual),"compiled":compiled,"diagnostics":diagnostics["rows"]})
            if len(rows)%25==0:print(f"FRESH1000_PROGRESS urc shard={SHARD} cases={len(rows)}",flush=True)
    asyncio.run(run())
    summary("urc",rows,calls,time.perf_counter()-started)
