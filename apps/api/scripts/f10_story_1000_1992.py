"""One 1000-turn real, narrative-driven audit of the exact archived 1992 WCS world.

Runs sequentially in disposable DBs using verified checkpoints. No production
changes, no synthetic filler turns, no hidden-state input to the AI player.
"""
from __future__ import annotations
import hashlib, json, logging, os, tempfile, time, traceback, uuid, zipfile
from collections import Counter
from pathlib import Path
from types import SimpleNamespace
import f10_real_player as audit
import f10_story_150 as story

FRESH_RETEST=os.environ.get("EDEN_WCR_RETEST")=="1"
TARGET=150 if FRESH_RETEST else 1000
SEGMENT=int(os.environ.get("EDEN_SEGMENT","1"))
LIMIT=10.0 if FRESH_RETEST else 30.0 # estimated all new calls, not invoice
CALL_LIMIT=900 if FRESH_RETEST else 6000
MAX_ATTEMPTS=240 if FRESH_RETEST else 1600
OUT=Path(os.environ.get("EDEN_F10_OUT","longrun"))
OUT.mkdir(parents=True,exist_ok=True)
CHECK=OUT/"checkpoint.zip"
SOURCE_SHA="60834fd15f61d6cad3f462744be522eb7d1ecea8ce63fdf1c91332cdce315681"
PROMPT="我是一个 2026 年的经济学博士，因为意外穿越回了 1992 年的中国，准备利用超前的知识来建立商业帝国。"
FOCUS=("市场交易","资金融资","技术知识","创业组织","治理股权","人际关系","NPC自治","长期项目","探索移动","时间等待","规则自由行动","存档恢复")
GOAL="你是林越，2026年的经济学博士穿越到1992年中国；从实际5000元启动资金和市场处境出发，合理利用超前知识，建立可持续的商业帝国。尊重时代约束和NPC自主意愿。"
if FRESH_RETEST:
    SOURCE_SHA=hashlib.sha256(("fresh-wcr-150-v1:"+PROMPT).encode()).hexdigest()
    GOAL="你是2026年经济学博士穿越到1992年中国。依据新审核世界的实际身份、初始资金、规则及市场处境，利用超前知识建立可持续商业帝国；不假定姓名、金额、公司或权限。尊重NPC独立意愿。"
KEY=os.environ.get("LLM_API_KEY","").strip()
def safe(value):
    return story.scrub(value)
def encode(value):
    return json.dumps(safe(value),ensure_ascii=False,separators=(",",":"))
def write(path,value):
    tmp=path.with_name(path.name+".tmp")
    tmp.write_text(encode(value),encoding="utf-8")
    tmp.replace(path)
def digest(value):
    return hashlib.sha256(json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(",",":")).encode()).hexdigest()
def failure(stage,exc):
    return {"phase":stage,"type":type(exc).__name__,
        "detail":safe(str(exc))[:600],
        "frames":[{"file":Path(f.filename).name,"line":f.lineno,"function":f.name}
                  for f in traceback.extract_tb(exc.__traceback__)[-12:]]}
def response_error(response):
    try: data=response.json()
    except Exception: data={"non_json_response":True}
    # Synthetic game API errors only. No headers, tokens, or raw provider bodies.
    return {"http":response.status_code,"body":safe(data)}
def cost(row):
    u=row.get("usage") or {}
    i=u.get("prompt_tokens",u.get("input_tokens"))
    o=u.get("completion_tokens",u.get("output_tokens"))
    if type(i) is not int or type(o) is not int:
        i=row.get("request_bytes",0)+512
        o=row.get("max_tokens") or 24576
    return (i*(0.042 if row["requested_model"].startswith("typesafe") else 0.30)
            +o*(0 if row["requested_model"].startswith("typesafe") else 1.20))/1e6
def total_cost():
    return sum(cost(r) for r in audit.CALLS)
BaseGuard=audit.Guard
class Guard(BaseGuard):
    async def post(self,url,*,headers=None,json=None,**kwargs):
        model=audit.MODELS.get(url,"")
        reserve=cost({"requested_model":model,"request_bytes":len(encode(json or {}).encode()),"max_tokens":(json or {}).get("max_tokens")})
        if total_cost()+reserve>LIMIT:
            raise RuntimeError("longrun estimated total budget reserve exhausted")
        response=await super().post(url,headers=headers,json=json,**kwargs)
        if response.is_success:
            p=response.json()
            choices=p.get("choices") or []
            if choices and isinstance(choices[0],dict):
                m=choices[0].get("message") or {}
                if isinstance(m,dict):
                    r=m.get("reasoning_content")
                    audit.CALLS[-1]["reasoning_chars"]=len(r) if isinstance(r,str) else 0
        return response
def save_calls():
    write(OUT/"calls.json",audit.CALLS)
audit.save=save_calls
audit.Guard=Guard
story.REPORT_KEY=KEY

def opening(client,result):
    from app.schemas import WorldCompileRequest
    from app.services import wcs_tasks as wcs,wcs_pipeline as pipeline
    from app.services.compilation_source import build_compilation_source_input
    from app.services.entity_extraction import bind_extraction
    from app.database import get_connection,get_database_generation
    if FRESH_RETEST:
        audit.phase="wcs"
        tid=uuid.uuid4().hex
        path="/api/worlds/construction"
        response=client.post(path,json={"task_id":tid,"prompt":PROMPT,"source_text":"","source_name":""})
        if response.status_code!=200:
            result["construction_start_error"]=response_error(response)
            raise RuntimeError("fresh WCS start rejected")
        c=audit.get(client,path+"/"+tid)
        result["source"]={"mode":"fresh_real_wcs","prompt":PROMPT,
                          "construction":safe(c),"input_identity_sha256":SOURCE_SHA}
        report(result)
        if c["status"]!="completed" or any(x["status"]!="completed" for x in c["stages"]):
            raise RuntimeError("fresh WCS did not complete; no substitute world")
        result["source"]["products_sha256"]=digest([x.get("product") for x in c["stages"]])
        return review_opening(client,result,tid)
    raw=Path(os.environ["EDEN_WCS_SOURCE"]).read_bytes()
    if hashlib.sha256(raw).hexdigest()!=SOURCE_SHA:
        raise ValueError("archived WCS source digest mismatch")
    archive=json.loads(raw)
    original,=archive["cases"]
    c=original["construction"]
    assert original["prompt"]==PROMPT and c["status"]=="completed" and original["review_http"]==200
    products={str(s["number"]):s["product"] for s in c["stages"]}
    assert list(products)==list(map(str,range(1,8)))
    intent=wcs.IntentProduct.model_validate({k:v for k,v in products["1"].items() if k!="evidence"})
    bound=bind_extraction(build_compilation_source_input(""),intent.extraction)
    assert bound.candidate_count==0
    pipeline._validate(products)
    tid=uuid.uuid4().hex
    req=WorldCompileRequest(prompt=PROMPT,source_text="",source_name="")
    task=wcs.Task(task_id=tid,digest=wcs._digest(req),owner=wcs.INSTANCE,generation=get_database_generation(),
        request=req,status="completed",stages=["completed"]*7,products=products,
        charges=[wcs.Charge.model_validate(x) for x in c["budget"]["charges"]])
    # Rehydrate a prior real completed synthetic task; do not claim a new model
    # call or manufacture a successful output. All actual F5 review gates run.
    pipeline.candidate(task)
    with get_connection() as db:
        assert db.execute("SELECT COUNT(*) FROM game_sessions").fetchone()[0]==0
        wcs._write(db,task)
    result["source"]={"original_run":48567148783,"artifact":16415188401,"sha256":SOURCE_SHA,
        "construction":c,"world_title":original["world"]["title"],"original_estimated_usd":c["budget"]["charged_usd"]}
    return review_opening(client,result,tid)


def review_opening(client,result,tid):
    audit.phase="review"
    path="/api/worlds/construction/"+tid+"/review"
    response=client.post(path,json={})
    if response.status_code!=200:
        result["review_error"]=response_error(response)
        raise RuntimeError("archived world review rejected")
    draft=response.json()
    world=draft["world"]
    org=draft["candidates"]["wcs_proposals"]
    result["wcs_candidates"]=safe(org)
    world["world_bible"]["mechanics"].update(org.get("mechanics",{}))
    world["world_bible"]["entities"].extend(org.get("entities",[]))
    if FRESH_RETEST:
        result["review_candidate_issues"]=safe(org.get("local_candidate_issues",[]))
        result["capability_coverage"]=safe(org.get("capability_coverage",[]))
        result["review_policy"]="explicit test-player selection of generated mechanics, entities, valid memberships and validated opening accounts; no invented replacement configuration"
        if org.get("initial_accounts_status")=="pending_review" and org.get("initial_accounts"):
            world["initial_accounts"]=org["initial_accounts"]
        elif org.get("initial_accounts"):
            result["unselected_initial_accounts"]=safe(org["initial_accounts"])
    pairs={(e["source_id"],e["target_id"]) for e in org.get("relationships",[])
        if e["status"]=="pending_review" and e["source_kind"]=="character"
        and e["target_kind"]=="faction" and e["relation_type"].strip().casefold() in {"成员","member","membership"}}
    for ch in world["world_bible"]["characters"]:
        ch["faction_ids"]=sorted(set(ch.get("faction_ids",[]))|{fid for cid,fid in pairs if cid==ch["id"]})
    review="/api/worlds/review/"+draft["draft_id"]
    response=client.post(review+"/edit",json={"expected_revision_id":draft["revision"]["revision_id"],"world":world})
    if response.status_code!=200:
        result["edit_error"]=response_error(response)
        raise RuntimeError("generated candidate edit rejected; no substitute world")
    draft=response.json()
    b=draft["world"]["world_bible"]
    result["accepted_config"]={"attributes":b["mechanics"].get("attributes",{}),
        "actions":b["mechanics"].get("actions",{}),"mechanics_keys":list(b["mechanics"]),
        "entity_kinds":dict(Counter(e["ref"]["kind"] for e in b["entities"])),
        "characters":len(b["characters"]),"factions":len(b["factions"]),"locations":len(b["locations"]),
        "memberships":len(pairs),"initial_accounts":world.get("initial_accounts",[])}
    audit.phase="confirm"
    response=client.post(review+"/confirm",json={"expected_revision_id":draft["revision"]["revision_id"],"confirmed":True})
    if response.status_code!=200:
        result["confirm_error"]=response_error(response)
        raise RuntimeError("generated world confirmation rejected; no substitute world")
    sid=response.json()["session_id"]
    saved=audit.get(client,"/api/sessions/"+sid)
    result.update(initial_world=saved["world"],initial_state=saved["world_state"],opening=saved["current_turn"])
    return sid

def report(result):
    rows=result["turns"]
    result["committed"]=len(rows)
    result["estimated_new_provider_usd"]=round(total_cost(),8)
    result["model_counts"]=dict(Counter(str(r["model"]) for r in rows))
    result["warning_totals"]=dict(sum((Counter(r["warning_codes"]) for r in rows),Counter()))
    result["event_types"]=dict(Counter(e["event_type"] for r in rows for e in r["new_events"]))
    result["event_id_prefix_counts"]=dict(Counter("-".join(e["id"].split("-")[:2]) for r in rows for e in r["new_events"]))
    result["focus_attempts"]=dict(Counter(r["focus"] for r in result["attempts"]))
    result["focus_accepted"]=dict(Counter(r["focus"] for r in rows))
    result["fallback_turns"]=sum("fallback" in str(r["model"]) for r in rows)
    result["recovery_turns"]=sum(r["mode"]=="recovery" for r in rows)
    result["world_time_unchanged"]=sum(r["time_unchanged"] for r in rows)
    result["exact_duplicate_scene_count"]=sum(v-1 for v in Counter(r["scene_hash"] for r in rows).values())
    write(OUT/"report.json",result)
    save_calls()

def checkpoint(client,sid,result,*,verify=False):
    from app.database import create_database_backup,restore_database_backup
    saved=audit.get(client,"/api/sessions/"+sid)
    state=saved["world_state"]; revision=state["turn_index"]
    assert revision==result["initial_state"]["turn_index"]+len(result["turns"])
    if result["turns"]:
        assert saved["current_turn"]==result["turns"][-1]["story"]
        assert digest(state)==result["turns"][-1]["state_sha256"]
    else:
        assert state==result["initial_state"] and saved["current_turn"]==result["opening"]
    result["final_state"]=state
    backup=create_database_backup()
    if verify:
        assert restore_database_backup(backup)==1
        restored=audit.get(client,"/api/sessions/"+sid)
        assert restored["world_state"]==state and restored["current_turn"]==saved["current_turn"]
        result["restore_checks"].append({"turn":len(result["turns"]),"revision":revision,"bytes":len(backup),"state_sha256":digest(state),"pass":True})
    report(result)
    tmp=CHECK.with_name(CHECK.name+".tmp")
    with zipfile.ZipFile(tmp,"w",compression=zipfile.ZIP_DEFLATED,compresslevel=4) as z:
        z.writestr("database.backup",backup)
        z.writestr("report.json",encode(result))
        z.writestr("calls.json",encode(audit.CALLS))
        z.writestr("manifest.json",encode({"schema":1,"source_sha":SOURCE_SHA,"target":TARGET,
            "session_id":sid,"committed":len(result["turns"]),"revision":revision,
            "state_sha256":digest(state),"backup_sha256":hashlib.sha256(backup).hexdigest()}))
    tmp.replace(CHECK)

def resume(client,path):
    from app.database import restore_database_backup
    with zipfile.ZipFile(path) as z:
        m=json.loads(z.read("manifest.json")); result=json.loads(z.read("report.json"))
        calls=json.loads(z.read("calls.json")); backup=z.read("database.backup")
    assert m["schema"]==1 and m["target"]==TARGET and m["source_sha"]==SOURCE_SHA
    assert m["backup_sha256"]==hashlib.sha256(backup).hexdigest()
    assert len(result["turns"])==result["committed"]==m["committed"]
    assert all(r["turn"]==i and r["revision"]==result["initial_state"]["turn_index"]+i for i,r in enumerate(result["turns"],1))
    assert restore_database_backup(backup)==1
    saved=audit.get(client,"/api/sessions/"+m["session_id"])
    assert saved["world_state"]["turn_index"]==m["revision"] and digest(saved["world_state"])==m["state_sha256"]
    assert saved["world_state"]==result["final_state"]
    assert saved["current_turn"]==(result["turns"][-1]["story"] if result["turns"] else result["opening"])
    audit.CALLS[:]=calls
    result["resume_checks"].append({"segment":SEGMENT,"turn":m["committed"],"pass":True})
    return m["session_id"],result

def compact(row):
    return {"turn":row["turn"],"action":row["action"],"story":row["story"],
        "known_events":row["known_events"],"warning_codes":row["warning_codes"]}

def summarize(result,start,end):
    audit.phase="chapter-"+str(end)
    rows=result["turns"][start-1:end]
    try:
        summary=story.ask("你是游戏剧情审查员。只依据真实已提交的玩家可见剧情与已知事件，输出中文JSON：summary,developments,unresolved,continuity_issues,character_changes,evidence_turns。以回合号举证，区分承诺、人物主张和真实已知结果，不编造。",{"turns":[compact(r) for r in rows],"previous":result["chapters"][-2:]},16384)
        result["chapters"].append({"start":start,"end":end,"summary":summary,"summary_source":"model"})
    except Exception as e:
        # Raw turns remain the authoritative evidence. A failed model review
        # gets a bounded extractive checkpoint, not a fabricated success.
        result["chapters"].append({"start":start,"end":end,"error":failure(audit.phase,e),
            "summary_source":"extractive_fallback","evidence":{"turns":[r["turn"] for r in rows],
                "last_scene":compact(rows[-1]) if rows else None,
                "known_event_samples":[{"turn":r["turn"],"events":r["known_events"][:3]} for r in rows[-8:]],
                "warning_totals":dict(sum((Counter(r["warning_codes"]) for r in rows),Counter()))}})
    report(result)

def play(client,sid,result):
    p="/api/sessions/"+sid
    old=audit.get(client,p)["world_state"]
    from app.schemas import WorldDefinition
    from app.services.opportunity_rules import protagonist
    player=protagonist(WorldDefinition.model_validate(result["initial_world"]))
    assert player is not None
    limit=min(TARGET,SEGMENT*50)
    if SEGMENT>(3 if FRESH_RETEST else 20):limit=TARGET
    deadline=time.monotonic()+4.7*3600
    failures=0; previous=None
    result["status"]="running"
    while len(result["turns"])<limit:
        if time.monotonic()>deadline:
            result["segment_notes"].append({"segment":SEGMENT,"kind":"soft_time_limit","turn":len(result["turns"])})
            break
        if len(result["attempts"])>=MAX_ATTEMPTS or len(audit.CALLS)>=CALL_LIMIT or total_cost()>=LIMIT:
            raise RuntimeError("longrun finite attempt/call/cost limit")
        n=len(result["turns"])+1
        attempt=len(result["attempts"])+1
        audit.phase="player-plan-"+str(n)
        opts=audit.get(client,p+"/action-options?page=0")
        ui=audit.get(client,p+"/ui-actions?institutions=true&opportunities=true")
        info=audit.get(client,p+"/ui-information?evolution=true&settlements=true&institutions=true")
        assert opts["revision"]==ui["revision"]==info["revision"]==old["turn_index"]
        assert info.get("all_information") is False
        catalog=story.visible_options(opts,ui)
        # Show current dialogue choices too, including ordinary free-form choices.
        current=audit.get(client,p)["current_turn"]
        for ch in current.get("choices",[]):
            label=ch.get("label","")
            if isinstance(label,str) and 0<len(label)<=180:
                catalog.append({"label":label,"group":"剧情选项","body":{"player_action":label}})
        catalog=catalog[:110]
        row={"turn":n,"attempt":attempt,"focus":"规则自由行动","phase":audit.phase,
            "available_action_count":len(catalog),"state_revision":old["turn_index"]}
        result["attempts"].append(row)
        recovery=failures>=3
        try:
            if recovery:
                # Explicitly labeled recovery, never silently counted as a
                # successful model-controlled action. It still needs real F3 acceptance.
                body={"player_action":f"界面行动 {old['turn_index']} 等待 15"}
                plan={"reason":"连续三次计划或提交失败，测试合法等待恢复路径","focus":"时间等待"}
                mode="recovery"
            else:
                facts={k:info[k][:6] for k in ("player","organizations","economy","rights","assets","evolution","settlements","projects") if isinstance(info.get(k),list)}
                data={"goal":GOAL,"turn":n,"focus_options":FOCUS,
                    "previous_focus_attempts":dict(Counter(a["focus"] for a in result["attempts"][:-1])),
                    "opening":result["opening"] if n==1 else None,
                    "chapters":result["chapters"][-4:],
                    "recent_turns":[compact(r) for r in result["turns"][-(8 if not failures else 3):]],
                    "current_scene":current,"known_system_facts":facts,
                    "last_error":previous,"available_actions":[{"index":i,"label":c["label"],"group":c.get("group","")} for i,c in enumerate(catalog)]}
                plan=story.ask("你是模拟游戏玩家，不是导演或系统管理员。根据真实已知场景自主操作，努力建立商业帝国；尝试市场交易、融资、技术、创业、股权、治理、NPC关系和长期项目等不同合法玩法，尤其是尚未尝试的玩法，但不按固定轮次强行轮换。若某能力不存在，尝试合理自然语言请求并观察结果，不宣称成功，不代替NPC决定，不要求修改存档或跳过规则。不重复已经无效的行动。输出严格JSON：mode=option或text，option时index，text时action为1到180字符，reason简短，focus从focus_options选择。",data,8192)
                if plan.get("mode")=="option" and type(plan.get("index")) is int and 0<=plan["index"]<len(catalog):
                    body=dict(catalog[plan["index"]]["body"]);mode="option"
                elif plan.get("mode")=="text" and isinstance(plan.get("action"),str) and 0<len(plan["action"].strip())<=180:
                    body={"player_action":plan["action"].strip()};mode="text"
                else:raise ValueError("invalid player plan mode or action length")
            row["focus"]=plan.get("focus") if plan.get("focus") in FOCUS else "规则自由行动"
            row["plan"]=safe(plan);row["mode"]=mode
        except Exception as e:
            row["error"]=failure(audit.phase,e);failures+=1
            previous=row["error"];report(result);continue
        body["director_style"]="natural_simulation";body["request_id"]="story1000-"+str(attempt)
        row["action"]=safe(body)
        audit.phase="turn-"+str(n)
        started=time.monotonic()
        response=client.post(p+"/turns",json=body)
        row["seconds"]=round(time.monotonic()-started,3)
        if response.status_code!=200:
            row["error"]=response_error(response)
            assert audit.get(client,p)["world_state"]==old, "rejected turn changed state"
            failures+=1;previous=row["error"];report(result)
            if recovery:
                raise RuntimeError("recovery action also rejected; preserve actual failure")
            continue
        payload=response.json()
        new=payload["world_state"]
        if new["turn_index"]!=old["turn_index"]+1:
            row["error"]={"kind":"nonincrementing_revision","before":old["turn_index"],"after":new["turn_index"],"response":safe(payload)}
            report(result);raise RuntimeError("accepted response did not advance exactly one turn")
        saved=audit.get(client,p)
        assert saved["world_state"]==new and saved["current_turn"]==payload["turn"]
        old_ids={e["id"] for e in old.get("events",[])}
        fresh=[e for e in new.get("events",[]) if e["id"] not in old_ids]
        fields=[k for k in new if k!="events" and old.get(k)!=new[k]]
        # Exact changes to core mechanics, not full repeated audit histories.
        selected=("entity_attributes","faction_states","relationships","npc_relationships","npc_goals","npc_plans","tasks",
            "story_threads","world_flags","inventory","current_location_id","day_index","minute_of_day","world_time","story_result")
        changes={k:{"before":old.get(k),"after":new[k]} for k in selected if k in fields}
        warnings=payload.get("state_warnings",[])
        scene=payload["turn"]
        result["turns"].append(safe({"turn":n,"revision":new["turn_index"],"attempt":attempt,"mode":mode,"focus":row["focus"],
            "action":body,"reason":plan.get("reason",""),"story":scene,"model":payload.get("model"),"cache":payload.get("cache"),
            "state_warnings":warnings,"warning_codes":audit.warning_codes(warnings),"new_events":fresh,
            "known_events":[e for e in fresh if player.id in e.get("known_by_character_ids",[])],
            "state_changed_fields":fields,"state_changes":changes,"state_sha256":digest(new),"state_bytes":len(encode(new).encode()),
            "scene_hash":digest([scene.get("narration"),scene.get("dialogue")]),"time_unchanged":old.get("world_time")==new.get("world_time"),
            "world_time":new.get("world_time"),"seconds":row["seconds"]}))
        row["accepted"]=True
        old=new;failures=0;previous=None
        if n%10==0:
            checkpoint(client,sid,result)
        if n%25==0:
            summarize(result,n-24,n)
        if n%50==0:
            result["snapshots"].append({"turn":n,"world_state":new,"player_visible_ui":audit.get(client,p+"/ui-information?evolution=true&settlements=true&institutions=true")})
        audit.log("STORY1000 accepted=%d focus=%s model=%s warnings=%d cost_est=%.5f"%(n,row["focus"],payload.get("model"),len(warnings),total_cost()))
    result["status"]="completed" if len(result["turns"])==TARGET else "segment_complete"
    if result["status"]=="completed":
        report(result)
        audit.phase="final-review"
        try:
            result["final_review"]=story.ask("根据实际已保存的章节证据和最终指标，输出中文JSON：剧情梗概、重大转折、人物发展、实际商业结果、机制覆盖不足、重复/矛盾、长期稳定性、错误与修复优先级。列明回合号，区分观察事实与待验证判断。实际接受回合数不代表所有机制均通过。",{"chapters":result["chapters"],"opening":result["opening"],"accepted_config":result["accepted_config"],"initial_attributes":result["initial_state"].get("entity_attributes"),"final_attributes":old.get("entity_attributes"),"warning_totals":result.get("warning_totals"),"focus_attempts":dict(Counter(a["focus"] for a in result["attempts"]))},16384)
        except Exception as e:result["final_review_error"]=failure(audit.phase,e)
    checkpoint(client,sid,result,verify=True)

def main():
    result={"case":"1992-wcr-fresh-150" if FRESH_RETEST else "1992-story-1000","target":TARGET,"status":"running","committed":0,"turns":[],"attempts":[],
            "chapters":[],"snapshots":[],"restore_checks":[],"resume_checks":[],"segment_notes":[]}
    sid=None
    try:
        if not KEY:raise RuntimeError("missing configured provider secret")
        with tempfile.TemporaryDirectory(prefix="eden-1992-longrun-") as tmp:
            audit.configure(Path(tmp)/"audit.sqlite3",KEY)
            os.environ["EDEN_SESSION_BUDGET_USD"]=str(LIMIT)
            os.environ["EDEN_F10_CALL_LIMIT"]=str(CALL_LIMIT)
            from app.main import app
            from app.services import llm_client,jev_client
            adapter=SimpleNamespace(AsyncClient=Guard,Timeout=audit.httpx.Timeout)
            llm_client.httpx=adapter;jev_client.httpx=adapter
            logging.disable(logging.CRITICAL)
            with audit.TestClient(app,raise_server_exceptions=False) as client:
                path=os.environ.get("EDEN_RESUME","")
                if SEGMENT==1:
                    sid=opening(client,result)
                    checkpoint(client,sid,result,verify=True)
                else:
                    if not path:raise RuntimeError("missing predecessor checkpoint")
                    sid,result=resume(client,path)
                try:
                    play(client,sid,result)
                except Exception as e:
                    result["status"]="findings";result["failure"]=failure(audit.phase,e)
                    # Preserve latest verified state if possible; do not overwrite a
                    # prior good checkpoint with a mismatching state.
                    try:checkpoint(client,sid,result)
                    except Exception as backup_error:result["checkpoint_error"]=failure("checkpoint",backup_error)
                    raise
    except Exception as e:
        result["status"]="findings";result.setdefault("failure",failure(audit.phase,e))
    finally:
        report(result)
        audit.log("FINAL segment=%d status=%s committed=%d calls=%d estimate=%.5f"%(SEGMENT,result["status"],len(result["turns"]),len(audit.CALLS),total_cost()))
    return 0 if result["status"] in {"completed","segment_complete"} else 1

if __name__=="__main__":
    raise SystemExit(main())
