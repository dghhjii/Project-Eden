"""F10 real-player audit. Actual HTTP application/SQLite and actual two approved provider ports.
Only fictional content; no raw provider messages, responses, credentials or saves in public logs.
"""
from __future__ import annotations
import json, logging, os, sys, tempfile, time, uuid
from pathlib import Path
from types import SimpleNamespace
import httpx
from fastapi.testclient import TestClient

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT),str(ROOT/"tests")]
BASE="https://api.commandcode.ai/provider/v1"
MODELS={BASE+"/chat/completions":"deepseek/deepseek-v4.1-flash",BASE+"/systemone":"typesafe/jev-1.14.0"}
RealClient=httpx.AsyncClient
CASES={
 "enterprise":"现代企业经营。我是新任经理林澈，开局在自己的办公室，有老板、同事和竞争者，有实际经营资源、组织权限、交易与工作规则。原创，精简小世界，不要固定莉雅或信件。",
 "historical":"虚构古代王朝。玩家沈明是新任县令，从县衙开局，面对粮食、税收、地方豪强和上级官员，具备真实行政资源与规则。原创，精简小世界。",
 "cultivation":"原创修仙宗门。玩家顾远是外门弟子，开局在宗门传功堂，拥有有限修炼资源、师友、任务、功绩与修炼规则。精简小世界。",
 "campus":"原创现代大学校园，玩家林澈是成年学生会成员，开局在活动室，有独立动机的成年同学、社团资源、活动和关系规则。精简小世界。",
 "scifi":"原创科幻空间站。玩家陆明是维修工程师，开局在控制室，有能源、物资、值班组织和维修规则，精简小世界。"}
INTEGRATION_GENRES={"integration-enterprise":"现代企业","integration-historical":"古代朝堂","integration-cultivation":"修仙宗门","integration-campus":"学校社团","integration-scifi":"科幻殖民地"}
CASES["historical-alt"]="原创架空古代王朝。玩家陈衡是县衙新任主簿，在县衙书房开局；县令、胥吏、粮商、乡绅各有利益。设可执行的文书、调查、粮食资源规则及真实组织职位，采用少量人物与短日程。"
PROPOSAL_CASES={"proposal-enterprise":("现代企业",False),"proposal-historical":("古代朝堂",True),"proposal-cultivation":("修仙宗门",True),"proposal-campus":("校园学生会",False)}
REPORT=Path(os.environ.get("EDEN_F10_REPORT","f10-report.json"))
CALLS=[]
RESULT={"cases":[],"calls":CALLS,"status":"running","model_allowlist":list(MODELS.values()),"billing":"usage counters only; not provider invoice"}
phase="setup"
def save():
    REPORT.parent.mkdir(parents=True,exist_ok=True)
    tmp=REPORT.with_suffix(".tmp")
    tmp.write_text(json.dumps(RESULT,ensure_ascii=False,indent=2),encoding="utf-8")
    tmp.replace(REPORT)
def log(message):
    print(message,flush=True)
# Fixed category labels only; never copy raw warnings (which may contain
# provider prose, actor IDs or other fictional save content) into CI artifacts.
_WARNING_PREFIXES = (
    ("世界事件中的非现场参与者", "event_presence"),
    ("世界事件中的非参与者或非现场目击者", "event_knowledge"),
    ("世界事件中的未知人物", "event_identity"),
    ("世界事件中的未知知情人物", "event_identity"),
    ("忽略了不存在的因果来源", "event_causality"),
    ("忽略了未来事件", "event_causality"),
    ("忽略了发生时间晚于", "event_causality"),
    ("忽略了参与人物均不知情", "event_knowledge"),
    ("忽略了重复的世界事件", "event_duplicate"),
    ("忽略了不在同一地点", "npc_presence"),
    ("忽略了引用未知或死亡人物", "npc_identity"),
    ("因缺少有效的知情前因", "action_evidence"),
    ("NPC 互动无法绑定可信上下文", "npc_context"),
    ("组织行动缺少明确职位权限", "organization_authority"),
    ("组织意愿必须通过独立本地利益判断", "organization_consent"),
    ("势力行动", "faction_action_validation"),
    ("客观检定需要玩家明确选择", "explicit_selection_required"),
    ("通用行动未执行", "rule_action_rejected"),
    ("通用行动引用", "rule_action_reference"),
    ("资源转移未通过权威", "resource_conservation"),
    ("持久剧情线程状态转移未通过", "thread_reconciliation"),
    ("已审核的游戏时间计划暂未结算", "schedule_not_settled"),
    ("JEV 决策路由不可用", "jev_route_unavailable"),
    ("JEV 背景决策暂不可用", "jev_background_unavailable"),
    ("预算保护", "budget_guard"),
    ("本存档预算不足", "budget_guard"),
)
def warning_codes(warnings):
    out={}
    if not isinstance(warnings,list):
        return {"invalid_warning_container":1}
    for item in warnings:
        code=next((code for prefix,code in _WARNING_PREFIXES
                   if isinstance(item,str) and item.startswith(prefix)),"unclassified")
        out[code]=out.get(code,0)+1
    return out

def counts(u):
    if not isinstance(u,dict):return {}
    keys=("prompt_tokens","completion_tokens","total_tokens","input_tokens","output_tokens","cached_input_tokens","prompt_cache_hit_tokens")
    out={k:u[k] for k in keys if type(u.get(k)) is int and u[k]>=0}
    for k in ("prompt_tokens_details","input_tokens_details","completion_tokens_details"):
        v=u.get(k)
        if isinstance(v,dict):out[k]={a:b for a,b in v.items() if type(b) is int and b>=0}
    return out
def _wcs_stage(payload):
    """Read only the request schema. Retries repeat stages; JEV batches are not stages."""
    from app.services.wcs_tasks import IntentProduct
    from app.services.wcs_pipeline import PRODUCTS
    try:
        message=payload["messages"][-1]
        if message["role"]!="user":
            return None
        props=json.loads(message["content"])["schema"]["properties"]
    except (KeyError,IndexError,TypeError,ValueError,RecursionError):
        return None
    if not isinstance(props,dict):
        return None
    matches=[stage for stage,model in {1:IntentProduct,**PRODUCTS}.items()
             if props.keys()==model.model_fields.keys()]
    return matches[0] if len(matches)==1 else None


class Guard:
    def __init__(self,**kwargs):
        self.inner=RealClient(**kwargs,follow_redirects=False,trust_env=False)
    async def __aenter__(self):
        await self.inner.__aenter__();return self
    async def __aexit__(self,*args):
        return await self.inner.__aexit__(*args)
    async def post(self,url,*,headers=None,json=None,**kwargs):
        if url not in MODELS or not isinstance(json,dict) or json.get("model")!=MODELS[url]:
            raise RuntimeError("provider allowlist")
        if len(CALLS)>=int(os.environ.get("EDEN_F10_CALL_LIMIT","120")):raise RuntimeError("finite diagnostic call limit")
        row={"phase":phase,"requested_model":MODELS[url],"request_bytes":len(__import__("json").dumps(json,ensure_ascii=False).encode()),"max_tokens":json.get("max_tokens")}
        if phase=="wcs" and url.endswith("chat/completions"):
            row["wcs_stage"]=_wcs_stage(json)
        CALLS.append(row);started=time.monotonic()
        try:
            response=await self.inner.post(url,headers=headers,json=json,**kwargs)
            row["status"]=response.status_code
            if response.is_success:
                p=response.json()
                if isinstance(p,dict):
                    reported=p.get("model")
                    row["model_match"]=reported in (MODELS[url],None,"typesafe/jev") if url.endswith("systemone") else reported in (MODELS[url],None,"deepseek-v4.1-flash")
                    row["usage"]=counts(p.get("usage"))
                    # Synthetic audit only: retain the fixed route label and
                    # effective confidence, never raw prompts or answers.
                    if url.endswith("systemone") and isinstance(json.get("questions"),dict):
                        question=json["questions"].get("route")
                        if isinstance(question,dict) and isinstance(question.get("criteria"),dict):
                            from app.services.decision_router import semantic_answer_diagnostic
                            answers=p.get("answers")
                            answer=answers.get("route") if isinstance(answers,dict) else None
                            selected,confidence,diagnostic=semantic_answer_diagnostic(answer,question["criteria"])
                            kind=selected if selected in {"none","deepseek","narrative","story","ambiguous"} else (
                                "local_candidate" if selected is not None and selected.startswith("local_") else "invalid_or_other")
                            row["route_choice"]=kind
                            row["route_confidence"]=confidence
                            row["route_diagnostic"]=diagnostic
                    choices=p.get("choices")
                    if isinstance(choices,list) and choices and isinstance(choices[0],dict):
                        row["finish_reason"]=str(choices[0].get("finish_reason",""))[:24]
                        m=choices[0].get("message",{})
                        row["content_chars"]=len(m.get("content") or "") if isinstance(m,dict) and isinstance(m.get("content"),str) else 0
                if row.get("wcs_stage") is not None and row.get("content_chars"):
                    # Diagnostic only: don't alter, retry or replace model output.
                    from app.services.llm_client import parse_json_content
                    from app.services.wcs_tasks import IntentProduct
                    from app.services.compilation_source import build_compilation_source_input
                    from app.services.entity_extraction import bind_extraction
                    from pydantic import ValidationError
                    stage=row["wcs_stage"]
                    try:
                        raw=parse_json_content(p["choices"][0]["message"]["content"])
                        if stage==1:
                            obj=IntentProduct.model_validate(raw)
                            bind_extraction(build_compilation_source_input(""),obj.extraction)
                        else:
                            from app.services.wcs_pipeline import PRODUCTS
                            PRODUCTS[stage].model_validate(raw)
                        row["shape_validation"]="pass"
                    except ValidationError as e:
                        allowed={"genre","intent","protagonist","constraints","extraction","schema_version","reports","unit_index","candidates","locations","characters","factions","rules","choices","id","title","name","role","player_id","speaker_id","present_ids","mechanics","entities","repair","repair_stage"}
                        row["shape_validation"]="validation_error"
                        row["validation_issues"]=[{"field":".".join(str(v) if isinstance(v,int) or v in allowed else "other" for v in err["loc"]),"type":err["type"]} for err in e.errors(include_input=False,include_url=False)[:12]]
                    except Exception as e:
                        row["shape_validation"]=type(e).__name__
                    log("WCS shape stage=%d status=%s issues=%s"%(stage,row.get("shape_validation"),__import__("json").dumps(row.get("validation_issues",[]))))
                if phase.startswith("turn-") and url.endswith("chat/completions"):
                    from app.services.semantic_repair import SEMANTIC_REPAIR_SYSTEM
                    clarification = any(
                        m.get("role") == "system" and m.get("content") == SEMANTIC_REPAIR_SYSTEM
                        for m in json.get("messages", []) if isinstance(m, dict))
                    row["task_type"] = "semantic_repair" if clarification else "story_turn"
                if phase.startswith("turn-") and url.endswith("chat/completions") and not clarification:
                    from app.services.llm_client import parse_json_content
                    from app.schemas import StoryDirectorOutput,StoryTurn,StateDelta
                    from pydantic import ValidationError
                    try:
                        raw=parse_json_content(p["choices"][0]["message"]["content"])
                        if isinstance(raw.get("turn"),dict):
                            raw["turn"].pop("story_result",None)
                            StoryDirectorOutput.model_validate(raw)
                        else:
                            StoryTurn.model_validate({k:v for k,v in raw.items() if k!="story_result"})
                            StateDelta.model_validate(raw.get("state_delta") or {})
                        row["story_shape"]="pass"
                    except ValidationError as exc:
                        allowed={"turn","state_delta","narration","dialogue","choices","scene","mood","transition","characters","character_id","expression","slot","events","npc_memories","npc_goal_updates","npc_plan_creations","npc_actions","faction_actions","rule_actions","time_advance_minutes","current_location_id","relationships","inventory_changes","flag_changes","id","status","importance","source_event_id"}
                        row["story_shape"]="validation_error"
                        row["story_issues"]=[{"field":".".join(str(v) if isinstance(v,int) or v in allowed else "other" for v in err["loc"]),"type":err["type"]} for err in exc.errors(include_input=False,include_url=False)[:12]]
                    except Exception as exc:
                        row["story_shape"]=type(exc).__name__
                    log("STORY shape=%s finish=%s issues=%s"%(row.get("story_shape"),row.get("finish_reason"),__import__("json").dumps(row.get("story_issues",[]))))
                if not row.get("model_match",False):raise RuntimeError("unexpected response model")
            return response
        except Exception as e:
            row["error"]=type(e).__name__
            raise
        finally:
            row["seconds"]=round(time.monotonic()-started,2);save()
            log("provider phase=%s model=%s http=%s seconds=%s error=%s"%(phase,MODELS[url],row.get("status"),row["seconds"],row.get("error","none")))
def require(response,tag):
    if response.status_code!=200:raise RuntimeError(tag+" HTTP "+str(response.status_code))
    return response.json()
def get(client,path):return require(client.get(path),"GET")
def post(client,path,body):return require(client.post(path,json=body),"POST")
def configure(db,key):
    os.environ.update({"EDEN_DATABASE_PATH":str(db),"LLM_BASE_URL":BASE,"LLM_API_KEY":key,
      "LLM_MODEL":MODELS[BASE+"/chat/completions"],"LLM_CHAT_COMPLETIONS_PATH":"/chat/completions","LLM_TIMEOUT_SECONDS":"240",
      "JEV_ENABLED":"true","JEV_MODEL":MODELS[BASE+"/systemone"],
      "EDEN_BUDGET_ENABLED":"true","EDEN_SESSION_BUDGET_USD":"5","EDEN_STORY_RESERVE_RATIO":"0",
      "EDEN_PRIMARY_MAX_OUTPUT_TOKENS":"8192",
      "EDEN_PRIMARY_INPUT_USD_PER_MILLION":"0.30","EDEN_PRIMARY_CACHED_INPUT_USD_PER_MILLION":"0.006",
      "EDEN_PRIMARY_OUTPUT_USD_PER_MILLION":"1.20","EDEN_JEV_INPUT_USD_PER_MILLION":"0.042",
      "EDEN_JEV_CACHED_INPUT_USD_PER_MILLION":"0","EDEN_JEV_OUTPUT_USD_PER_MILLION":"0"})
    os.environ.pop("JEV_API_KEY",None)
def select_wcs_initial_accounts(world, proposals):
    """Mirror selecting pending account rows in WorldPreview; never approve an invalid row."""
    if proposals.get("initial_accounts_status")!="pending_review":
        return 0
    candidates=proposals.get("initial_accounts",[])
    if not candidates:
        return 0
    keys=("entity_kind","entity_id","attribute_id")
    stored=[dict(row) for row in world.get("initial_accounts",[])]
    for row in candidates:
        key=tuple(row[name] for name in keys)
        stored=[item for item in stored if tuple(item[name] for name in keys)!=key]
        stored.append(dict(row))
    world["initial_accounts"]=stored
    return len(candidates)


def construction(client,case,result):
    from app.services.wcr_construction import CAPABILITIES
    global phase
    phase="wcs";tid=uuid.uuid4().hex
    post(client,"/api/worlds/construction",{"task_id":tid,"prompt":CASES[case],"source_text":"","source_name":""})
    path="/api/worlds/construction/"+tid
    task=get(client,path)
    result["construction"]={"status":task["status"],"stages":[{"number":x["number"],"status":x["status"]} for x in task["stages"]],"budget":task["budget"],"error":task["error"]}
    save();log("WCS status=%s stages=%s"%(task["status"],[x["status"] for x in task["stages"]]))
    if task["status"]!="completed":raise RuntimeError("WCS not completed")
    phase="review"
    draft=post(client,path+"/review",{})
    w=draft["world"]; org=draft["candidates"]["wcs_proposals"]
    result["local_candidate_issue_count"]=len(org.get("local_candidate_issues",[]))
    categories = ("引用 ", "entities ", "duplicate ", "WorldBible ", "mechanics:", "organization:",
                  "rights:", "market:", "初始账户", "核心玩法", "必需玩法", "消耗型属性")
    result["candidate_issue_types"] = [next((prefix.strip() for prefix in categories if issue.startswith(prefix)),
                                            "other") for issue in org.get("local_candidate_issues", [])]
    result["required_gaps"] = [row.get("capability") if row.get("capability") in CAPABILITIES else "unmapped" for row in org.get("gameplay_requirements", [])
        if row.get("required") and row.get("status") != "candidate_present"]
    result["opening_rule_preview_count"]=org.get("opening_rule_preview",{}).get("count")
    log("REVIEW detached opening option count=%s"%result["opening_rule_preview_count"])
    log("REVIEW effective candidate issues=%s"%result["local_candidate_issue_count"])
    result["generated"]={"characters":len(w["world_bible"]["characters"]),"locations":len(w["world_bible"]["locations"]),"factions":len(w["world_bible"]["factions"]),"candidate_mechanics":len(org.get("mechanics",{})),"candidate_entities":len(org.get("entities",[]))}
    review="/api/worlds/review/"+draft["draft_id"]
    # The UI exposes stage-4 candidates as an explicit review option. Try them,
    # never silently count failed or discarded mechanics as a playable world.
    w["world_bible"]["mechanics"].update(org.get("mechanics",{}))
    w["world_bible"]["entities"].extend(org.get("entities",[]))
    result["explicit_initial_account_count"]=select_wcs_initial_accounts(w,org)
    # As a test player explicitly select all valid organization membership
    # candidates, matching the UI workflow. No inferred approval of other edges.
    memberships={(e["source_id"],e["target_id"]) for e in org.get("relationships",[])
        if e["status"]=="pending_review" and e["source_kind"]=="character"
        and e["target_kind"]=="faction" and e["relation_type"].strip().casefold() in {"成员","member","membership"}}
    for c in w["world_bible"]["characters"]:
        c["faction_ids"]=sorted(set(c.get("faction_ids",[]))|{fid for cid,fid in memberships if cid==c["id"]})
    result["explicit_membership_count"]=len(memberships)
    edit=client.post(review+"/edit",json={"expected_revision_id":draft["revision"]["revision_id"],"world":w})
    result["candidate_review_http"]=edit.status_code
    if edit.status_code==200:
        draft=edit.json()
        accepted=draft["world"]["world_bible"]["mechanics"]
        requested=org.get("mechanics",{})
        result["accepted_rule_count"]=len(accepted.get("actions",{}))
        result["requested_rule_count"]=len(requested.get("actions",{})) if isinstance(requested.get("actions",{}),dict) else 0
        result["accepted_attribute_count"]=len(accepted.get("attributes",{}))
        result["rule_ids_preserved"]=set(requested.get("actions",{}))==set(accepted.get("actions",{}))
        log("REVIEW rules requested=%s accepted=%s attributes=%s"%(result["requested_rule_count"],result["accepted_rule_count"],result["accepted_attribute_count"]))
        # Detached warnings are context, not the current revision's verdict.
        # Keep attempting the real gate unless the server itself rejects the edit.
        readiness = draft.get("candidates", {}).get("wcs_readiness") or {}
        result["revised_required_gaps"] = [
            row.get("capability") if row.get("capability") in CAPABILITIES else "unmapped"
            for row in readiness.get("gameplay_requirements", [])
            if row.get("required") and row.get("status") != "candidate_present"]
    else:
        detail=edit.json().get("detail")
        if isinstance(detail,list):
            allowed={"body","world","world_bible","entities","ref","kind","id","components","data","mechanics","characters","factions","locations"}
            result["candidate_review_errors"]=[{"field":".".join(str(v) if isinstance(v,int) or v in allowed else "other" for v in err.get("loc",[])),"type":err.get("type")} for err in detail[:12]]
        known_review_errors={
            "组织层级、初始职位或权限引用无效。":"organization_authority",
            "规范化后的世界关联、数值来源或定义无效，请修订。":"normalized_definition",
            "机制、权益和市场配置须绑定合法的审核对象、触发与效果。":"native_binding",
            "构筑候选行动规则无效，请修订后重新审核；未停用或替换规则。":"invalid_mechanics",
            "初始数值审核记录无效，请提交校准方案而非已确认数值。":"manual_review_required",
            "地点层级或开局引用无效。":"opening_reference",
        }
        result["review_reject_code"]=known_review_errors.get(detail,"other") if isinstance(detail,str) else "schema"
        if result["review_reject_code"]=="organization_authority":
            from app.services.world_review import OrganizationReviewConflict
            issue=edit.headers.get("X-Eden-Review-Issue")
            result["organization_review_issue"]=issue if issue in OrganizationReviewConflict.allowed_codes else "other"
            log("REVIEW organization issue="+result["organization_review_issue"])
        log("REVIEW edit http=%s code=%s errors=%s"%(edit.status_code,result["review_reject_code"],json.dumps(result.get("candidate_review_errors",[]))))
        raise RuntimeError("WCS candidate review rejected")
    phase="confirm"
    response=client.post(review+"/confirm",json={"expected_revision_id":draft["revision"]["revision_id"],"confirmed":True})
    result["confirm_http"]=response.status_code
    log("REVIEW confirm http=%s"%response.status_code)
    if response.status_code == 409:
        detail = response.json().get("detail")
        if isinstance(detail, dict) and detail.get("code") == "required_gameplay_missing":
            result["confirm_reject_code"] = "required_gameplay_missing"
            result["confirm_required_gaps"] = [
                {key: row.get(key) if row.get(key) in values else "other" for key, values in
                 {"capability": (*CAPABILITIES, None),
                  "status": ("missing", "unmapped", "no_initial_action")}.items()}
                for row in detail.get("gaps", [])[:12]]
    saved=require(response,"CONFIRM")
    # Verify this harness's ordinary-action scope only after product confirmation.
    if (result["accepted_rule_count"]<2 or result["accepted_attribute_count"]<2
            or not result["rule_ids_preserved"]):
        raise RuntimeError("WCS did not retain valid playable rules for this scenario")
    # Verify the actual saved player menu, not just detached schema validity.
    available=get(client,"/api/sessions/"+saved["session_id"]+"/action-options?page=0")["options"]
    result["opening_options"]=len({o["selection"]["action_id"] for o in available})
    log("REVIEW actual opening option count=%d"%result["opening_options"])
    if result["opening_options"]<2:
        raise RuntimeError("WCS missing initially executable player actions")
    return saved["session_id"]
def fixture(client,case,result):
    global phase
    phase="fixture"
    from app.repositories.sessions import create_session
    from test_oae_operations import OPENING
    if case=="integration" or case in INTEGRATION_GENRES:
        from test_wsi_dynamic_world import case as world_case
        world,_=world_case(INTEGRATION_GENRES.get(case,"现代企业"))
    else:
        from test_ame_market import base,case as world_case
        from test_uwe_evolution import society,credit
        world,_=world_case(base(demand=0,background={"production":40},society=society(knowledge={"material_per_period":4,"materials_required":8,"yield_bonus_bp":5000}),credit=credit()),"古代社会")
        from app.services.oae_organization import CONFIG
        world.world_bible.mechanics[CONFIG]["organizations"]["guild"]["assignments"]["hero"]="manager"
    # These fixtures require the actual F5 review receipt. Open only this
    # synthetic draft without a provider, then re-enable the exact real key.
    # No fake story or social decision is installed for gameplay.
    if case=="integration" or case in INTEGRATION_GENRES:
        key=os.environ.pop("LLM_API_KEY")
        try:
            draft=post(client,"/api/worlds/review/compile",{"prompt":"合成复杂系统审核样本"})
        finally:
            os.environ["LLM_API_KEY"]=key
        world.id=draft["world"]["id"]
        path="/api/worlds/review/"+draft["draft_id"]
        edited=post(client,path+"/edit",{"expected_revision_id":draft["revision"]["revision_id"],"world":world.model_dump(mode="json")})
        saved=post(client,path+"/confirm",{"expected_revision_id":edited["revision"]["revision_id"],"confirmed":True})
        result["fixture_reviewed"]=True
        return saved["session_id"]
    return create_session(world,OPENING)["session_id"]
def archive_story(case, kind, saved, turn, *, player_input=None, request_id=None, old=None, timeline_kind=None):
    path=os.environ.get("EDEN_F10_STORY_PATH")
    if not path:
        return
    from scripts.f10_turn_evidence import append_story_record, story_record, story_manifest_entry
    world=saved.get("world") or {}
    player_ids=[c.get("id") for c in (world.get("world_bible") or {}).get("characters",[])
                if c.get("name")==world.get("protagonist_name")]
    receipts=[]
    if kind=="committed" and old is not None and len(player_ids)==1 and player_ids[0]:
        prior={event["id"] for event in old.get("events",[])}
        receipts=[event["id"] for event in saved["world_state"].get("events",[])
                  if event["id"] not in prior and player_ids[0] in event.get("known_by_character_ids",[])]
    record=story_record(case,kind,saved["turn_count"],turn,player_input=player_input,receipt_ids=receipts)
    record["request_id"]=request_id
    record["sha"]=os.getenv("GITHUB_SHA") or None
    record["run_id"]=os.getenv("GITHUB_RUN_ID") or None
    record["run_attempt"]=os.getenv("GITHUB_RUN_ATTEMPT") or None
    record["timeline_kind"]=timeline_kind
    append_story_record(path,record)
    RESULT["story_source"]={key:record[key] for key in ("sha","run_id","run_attempt")}
    RESULT.setdefault("story_manifest",[]).append(story_manifest_entry(record))
    save()


def read_ordinary_options(client, path, expected_revision):
    # F8 publishes finite 16-entry pages; an empty first page may still have
    # eligible choices later. Reject repeated cursors rather than loop.
    page=0
    seen=set()
    options=[]
    while page is not None:
        if type(page) is not int or page<0 or page in seen or len(seen)>=8:
            raise RuntimeError("invalid bounded catalogue")
        seen.add(page)
        page_result=get(client,path+"/action-options?page="+str(page))
        if page_result["revision"]!=expected_revision:
            raise RuntimeError("catalogue snapshot changed")
        options.extend(page_result["options"])
        page=page_result.get("next_page")
    return options


def play(client,sid,result,target):
    global phase
    from scripts.f10_turn_evidence import VERIFIED_INSTITUTION_EFFECTS, classify_saved, has_move_receipt, has_player_rule_receipt, institution_effect, matching_confirmation, natural_input, supported_institution_family
    path="/api/sessions/"+sid
    before_saved=get(client,path)
    before=before_saved["world_state"]
    initial=before
    archive_story(result["case"],"opening",before_saved,before_saved["current_turn"])
    broad=os.environ.get("EDEN_F10_BROAD_AUDIT")=="1"
    for n in range(1,target+1):
        phase="turn-"+str(n)
        old=before;start=time.monotonic();first=len(CALLS)
        info=get(client,path+"/ui-information?evolution=true&settlements=true&institutions=true")
        ordinary=read_ordinary_options(client,path,old["turn_index"])
        ui=get(client,path+"/ui-actions?institutions=true&opportunities=true")
        assert info["revision"]==ui["revision"]==old["turn_index"]
        assert get(client,path)["world_state"]==old
        if broad and ordinary:
            offset=((n-1)//6)%len(ordinary)
            ordinary=ordinary[offset:]+ordinary[:offset]
        body={"request_id":"f10-"+str(n)}
        kind="story"
        expected_rule=None
        requires_rule=n%6==1 or n%12==2
        if requires_rule and not ordinary:
            result["turns"].append({"n":n,"kind":"rule" if n%6==1 else "semantic",
                                    "outcome":"uncovered","reason":"no_active_ordinary_candidate"})
            save()
            continue
        if n%6==1 and ordinary:
            body["structured_action"]=ordinary[0]["selection"];kind="rule"
            expected_rule=ordinary[0]["selection"]["action_id"]
        elif n%6==2:
            if ordinary and n%12==2:
                body["player_action"]=natural_input(ordinary[0]);kind="semantic"
                expected_rule=ordinary[0]["selection"]["action_id"]
            else:
                body["player_action"]="观察当前情况";kind="query"
        elif n%6==3:
            body["player_action"]="界面行动 %d 等待 15"%old["turn_index"];kind="wait"
        elif n%6==4:
            moves=[x for x in ui["locations"] if x.get("move")]
            if moves:body["player_action"]=moves[((n-1)//6)%len(moves) if broad else 0]["move"];kind="move"
            else:
                result["turns"].append({"n":n,"kind":"move","outcome":"uncovered","reason":"no_visible_movement"})
                save()
                continue
        elif n%6==5:
            actions=[x for x in ui["actions"] if x.get("command") and not x["command"].startswith(("自定义","机制","轮回"))]
            actions=[a for a in actions if supported_institution_family(a["command"])]
            if actions:
                body["player_action"]=actions[((n-1)//6)%len(actions) if broad else 0]["command"]
                kind="query" if body["player_action"] in {"权益 查看"} or " 查看" in body["player_action"] else "institution"
            else:
                result["turns"].append({"n":n,"kind":"institution","outcome":"uncovered","reason":"no_available_institution_command"})
                save()
                continue
        else:body["player_action"]="我想找在场的同伴谈谈眼下的处境。"
        if "player_action" not in body and "structured_action" not in body:body["player_action"]="观察当前情况"
        response=client.post(path+"/turns",json=body)
        command=body.get("player_action","")
        story_input=command or (ordinary[0]["label"] if kind=="rule" else None)
        row={"n":n,"kind":kind,"http":response.status_code,"seconds":round(time.monotonic()-start,2),"provider_calls":len(CALLS)-first,"before_revision":old["turn_index"]}
        if broad:
            row["offered_rules"]=len(ordinary)
            row["offered_institutions"]=len(ui["actions"])
            if kind=="institution":row["command_family"]=" ".join(command.split()[:3])[:64]
        result["turns"].append(row)
        saved=get(client,path)
        payload=response.json() if response.status_code==200 else None
        evidence=classify_saved(before_saved,saved,response.status_code,payload)
        if kind=="semantic" and evidence.kind=="read_only" and payload.get("disposition")=="confirm":
            selection=matching_confirmation(payload,ordinary[0],old["turn_index"])
            if selection is not None:
                row["confirmed_preview"]=True
                archive_story(result["case"],"read_only",saved,payload["turn"],player_input=story_input,
                              request_id=body["request_id"])
                body={"request_id":"f10-"+str(n)+"-confirmed","structured_action":selection}
                response=client.post(path+"/turns",json=body)
                saved=get(client,path)
                payload=response.json() if response.status_code==200 else None
                evidence=classify_saved(before_saved,saved,response.status_code,payload)
                row.update(http=response.status_code,provider_calls=len(CALLS)-first)
            else:
                row["confirmation_mismatch"]=True
        row.update(outcome=evidence.kind,evidence=evidence.reason)
        if evidence.kind!="committed":
            if evidence.kind in ("read_only","preview","not_executed","rejected"):
                archive_story(result["case"],evidence.kind,saved,(payload or {}).get("turn"),
                              player_input=story_input,request_id=body["request_id"])
            if isinstance(payload,dict):
                row["reason_code"]=str(payload.get("reason_code") or "")[:64]
                row["disposition"]=payload.get("disposition")
            row["unchanged"]=saved["world_state"]==old
            save();log("slot=%d kind=%s outcome=%s unchanged=%s"%(n,kind,evidence.kind,row["unchanged"]))
            if evidence.kind in ("invalid","unknown"):
                break
            continue
        before_saved=saved
        before=saved["world_state"]
        archive_story(result["case"],"committed",saved,saved["current_turn"],old=old,
                      player_input=story_input,request_id=body["request_id"])
        row.update(revision=before["turn_index"],model=str(payload.get("model",""))[:100],state_equal=saved["world_state"]==before,turn_equal=saved["current_turn"]==payload["turn"],warnings=len(payload.get("state_warnings",[])),warning_codes=warning_codes(payload.get("state_warnings",[])),
          clock_delta=(before["day_index"]-old["day_index"])*1440+before["minute_of_day"]-old["minute_of_day"],
          fresh_events=len({e["id"] for e in before["events"]}-{e["id"] for e in old["events"]}),
          usage_tasks=sorted({x["task_type"] for x in before["model_usage"] if x["turn_index"]==before["turn_index"]}),
          decisions=len(before["simulation_decisions"]),
          panels={k:len(info.get(k,[])) for k in ("organizations","economy","rights","evolution","settlements","projects","assets")})
        assert row["state_equal"] and row["turn_equal"] and before["turn_index"]==old["turn_index"]+1
        assert len({e["id"] for e in before["events"]})==len(before["events"])
        assert row["clock_delta"]>=0
        # Preserve failed provider/fallback and unknown actions as findings.
        row["real_story_call"]=any(c.get("status")==200 and c.get("model_match")
            and c.get("task_type")=="story_turn" and c.get("story_shape")=="pass" for c in CALLS[first:])
        row["fallback"]=(kind=="story" and not row["real_story_call"]) or row["model"] in ("local-fallback","budget-fallback")
        row["provider_success"]=sum(c.get("status")==200 and c.get("model_match",False) for c in CALLS[first:])
        row["accepted_system_events"]={k:sum(e["id"].startswith(k) for e in before["events"] if e["id"] not in {x["id"] for x in old["events"]}) for k in ("ame-","oae-","urs-","npl-","turn-","ui-action-","jev-")}
        if expected_rule:
            row["expected_rule_receipt"]=has_player_rule_receipt(saved,expected_rule)
        if kind=="move":
            row["move_receipt"]=has_move_receipt(saved,command)
        if kind=="institution":
            row["institution_evidence"]=institution_effect(old,saved,command)
        if kind=="wait":assert row["clock_delta"]==15
        if n%10==0:
            dup=client.post(path+"/turns",json=body)
            row["duplicate_http"]=dup.status_code
            assert dup.status_code==409 and get(client,path)["world_state"]==before
        save()
        log("turn=%d kind=%s revision=%s model=%s clock=%s warnings=%s calls=%s"%(n,kind,row["revision"],row["model"],row["clock_delta"],row["warnings"],row["provider_calls"]))
    result["target"]=target
    result["attempted"]=len(result["turns"])
    result["committed"]=sum(x.get("outcome")=="committed" for x in result["turns"])
    result["read_only"]=sum(x.get("outcome")=="read_only" for x in result["turns"])
    result["uncovered"]=sum(x.get("outcome")=="uncovered" for x in result["turns"])
    if broad:
        result["coverage"]={k:sum(x["kind"]==k and x.get("outcome")=="committed" and (k!="institution" or x.get("institution_evidence") in VERIFIED_INSTITUTION_EFFECTS) for x in result["turns"]) for k in sorted({x["kind"] for x in result["turns"]})}
        result["institution_families"]=sorted({x["command_family"] for x in result["turns"] if x.get("command_family") and x.get("institution_evidence") in VERIFIED_INSTITUTION_EFFECTS})
        result["warning_turns"]=sum(bool(x.get("warnings")) for x in result["turns"])
    result["fallbacks"]=sum(x.get("fallback",False) for x in result["turns"])
    result["story_real"]=sum(x["kind"]=="story" and x.get("outcome")=="committed" and not x.get("fallback") for x in result["turns"])
    result["jev_calls"]=sum(c["requested_model"].startswith("typesafe") and c.get("status")==200 for c in CALLS)
    result["rule_turns"]=sum(x["kind"] in ("rule","semantic") and x.get("outcome")=="committed"
                             and x.get("expected_rule_receipt",False) for x in result["turns"])
    all_slots_ok=(len(result["turns"])==target and not result["uncovered"]
        and all((x.get("outcome")=="read_only" and x.get("disposition")=="display")
                if x["kind"]=="query" else x.get("outcome")=="committed" for x in result["turns"])
        and all(x.get("expected_rule_receipt",False) for x in result["turns"] if x["kind"] in ("rule","semantic"))
        and all(x.get("move_receipt",False) for x in result["turns"] if x["kind"]=="move")
        and all(x.get("institution_evidence") in VERIFIED_INSTITUTION_EFFECTS for x in result["turns"] if x["kind"]=="institution"))
    result["status"]="completed" if all_slots_ok and result["story_real"]>0 and not result["fallbacks"] else "findings"
    if result["case"] in INTEGRATION_GENRES:
        # Verify durable cross-system consumption, not just HTTP success.
        from app.schemas import WorldDefinition,WorldState
        from app.services import oae2_lifecycle as life,urs_rights as rights
        from test_wsi_dynamic_world import total_money,pool
        from test_urs_rights import ref
        from app.repositories.sessions import get_session
        session=get_session(sid)
        world=session["world"]
        if not isinstance(world,WorldDefinition):world=WorldDefinition.model_validate(world)
        start=WorldState.model_validate(initial)
        end=WorldState.model_validate(before)
        records=life.records(end)
        report=pool(world,end)
        children=[r.target for r in records]
        result["integration_evidence"]={
            "formation_receipts":len(records),
            "market_period":report.last.period if report.last else 0,
            "ownership_consumed":any(rights.has_right(world,end,ref("faction","guild"),ref("faction",child),"ownership") for child in children),
            "growth":end.entity_attributes.get("character:mira",{}).get("skill",0),
            "cash_conserved":total_money(world,start)==total_money(world,end),
        }
        log("INTEGRATION "+json.dumps(result["integration_evidence"],ensure_ascii=False))
        e=result["integration_evidence"]
        if not(e["formation_receipts"] and e["market_period"] and e["ownership_consumed"] and e["growth"]>0 and e["cash_conserved"]):
            result["status"]="findings"


def resume_saved(client, sid, result):
    """Reopen the same save from SQLite and prove one actual continued action."""
    from app.database import create_database_backup, restore_database_backup
    from app.repositories.sessions import get_session
    from scripts.f10_turn_evidence import classify_saved

    global phase
    phase="save-reload-continue"
    path="/api/sessions/"+sid
    before=get(client,path)
    runtime=get_session(sid)["runtime_metadata"]
    count=restore_database_backup(create_database_backup())
    reopened=get(client,path)
    durable=(count==1 and all(reopened[k]==before[k] for k in
            ("session_id","world_id","world","world_state","current_turn","history","turn_count"))
            and get_session(sid)["runtime_metadata"]==runtime)
    result["save_reload"]={"restored":durable,"continued":False,"replay_rejected":False}
    if not durable:
        result["status"]="findings"
        return
    command=f"界面行动 {before['turn_count']} 等待 15"
    request="f10-resume-after-reload"
    body={"player_action":command,"request_id":request}
    response=client.post(path+"/turns",json=body)
    after=get(client,path)
    payload=response.json() if response.status_code==200 else None
    outcome=classify_saved(before,after,response.status_code,payload)
    result["turns"].append({"kind":"resume","outcome":outcome.kind,"before_revision":before["turn_count"],
                            "revision":after["turn_count"],"http":response.status_code})
    if outcome.kind=="committed":
        archive_story(result["case"],"committed",after,after["current_turn"],old=before["world_state"],
                      player_input=command,request_id=request)
        result["committed"]=result.get("committed",0)+1
        clock=lambda snapshot: (snapshot["world_state"]["day_index"]-1)*1440+snapshot["world_state"]["minute_of_day"]
        result["save_reload"]["continued"]=clock(after)-clock(before)==15
        replay=client.post(path+"/turns",json=body)
        detail=replay.json().get("detail") if replay.status_code==409 else None
        result["save_reload"]["replay_rejected"]=(isinstance(detail,dict)
            and detail.get("code")=="request_already_committed" and get(client,path)==after)
    elif outcome.kind in ("read_only","preview","not_executed","rejected"):
        archive_story(result["case"],outcome.kind,after,(payload or {}).get("turn"),
                      player_input=command,request_id=request)
    if not all(result["save_reload"].values()):
        result["status"]="findings"
    save()


def build_jev_consumer_fixture():
    from app.schemas import (
        CharacterProfile,
        FactionStateRecord,
        GameTurnRequest,
        WorldBible,
        WorldDefinition,
        WorldEventRecord,
        WorldFaction,
        WorldState,
    )

    world = WorldDefinition(
        id="real-model-jev-world",
        title="港口商会联调世界",
        tagline="用于真实 JEV 决策链路验证。",
        premise="港口商会面临连续运输阻碍，需要成员根据已知信息作出判断。",
        setting="虚构现代港口城市。",
        protagonist_name="主角",
        protagonist_role="商会新人",
        opening_narration="商会刚收到一份运输受阻的报告。",
        opening_line="我们先从最简单的事情开始。",
        world_bible=WorldBible(
            genre="现代经营",
            era="当代",
            tone="写实",
            factions=[
                WorldFaction(
                    id="guild",
                    name="港口商会",
                    goal="保障货物运输、库存和商会长期稳定。",
                    leader="米拉",
                    methods="调整分工、协调运输、管理库存。",
                    resources=["资金"],
                )
            ],
            characters=[
                CharacterProfile(
                    id="hero",
                    name="主角",
                    role="商会新人",
                    simulation_tier="core",
                ),
                CharacterProfile(
                    id="mira",
                    name="米拉",
                    role="商会管理者",
                    motivation="维持商会稳定，避免库存和成员利益受损。",
                    personality=["谨慎", "务实"],
                    faction_ids=["guild"],
                    simulation_tier="supporting",
                ),
            ],
            mechanics={
                "version": 1,
                "attributes": {
                    "energy": {
                        "label": "精力",
                        "kind": "integer",
                        "default": 50,
                        "minimum": 0,
                        "maximum": 100,
                    },
                    "skill": {
                        "label": "熟练度",
                        "kind": "integer",
                        "default": 10,
                        "minimum": 0,
                        "maximum": 100,
                    },
                },
                "actions": {
                    "practice": {
                        "label": "练习",
                        "requires_target": False,
                        "distinct_target": True,
                        "same_location": False,
                        "conditions": [],
                        "costs": [
                            {"role": "actor", "attribute": "energy", "op": "add", "value": -1}
                        ],
                        "success_effects": [
                            {"role": "actor", "attribute": "skill", "op": "add", "value": 1}
                        ],
                        "failure_effects": [],
                        "success_percent": 50,
                        "minutes": 15,
                    }
                },
            },
        ),
    )

    state = WorldState(
        schema_version=14,
        turn_index=3,
        world_time="第 1 天 23:50",
        day_index=1,
        minute_of_day=1430,
        events=[
            WorldEventRecord(
                id="market-disruption",
                turn_index=2,
                day_index=1,
                minute_of_day=1100,
                world_time="第 1 天 18:20",
                summary="港口货物运输再次受阻，库存即将耗尽，成员要求调整仓储与运输分工。",
                known_by_character_ids=["mira"],
                importance=4,
            )
        ],
        faction_states=[
            FactionStateRecord(
                faction_id="guild",
                member_character_ids=["mira"],
                influence=55,
                cohesion=62,
                resource_levels={"资金": 48},
                last_updated_turn=0,
            )
        ],
        entity_attributes={"character:hero": {"energy": 50, "skill": 10}},
    )
    return world, state, GameTurnRequest(
        world=world,
        world_state=state,
        player_action="我想练习",
    )




def jev_consumer(result):
    global phase
    import asyncio
    from app.schemas import WorldLocation
    from app.domain.runtime import SessionRuntimeMetadata
    from app.services.budget_manager import prepare_runtime_budget
    from app.services.turn_coordinator import coordinate_turn
    from app.services.story_director import direct_story_turn
    from app.services.decision_router import route_player_action
    from app.services.social_transition import run_jev_social_simulation
    from app.services.task_routing import classify_player_task
    from app.services.state_transition import migrate_world_state
    world,state,request=build_jev_consumer_fixture()
    world.world_bible.locations=[WorldLocation(id="port",name="港口商会",description="合成场景")]
    state.current_location_id="port"
    state.explored_location_ids=["port"]
    state,_=migrate_world_state(world,state.model_dump(mode="json"))
    request=request.model_copy(update={"world":world,"world_state":state})
    phase="jev-consumer"
    result["eligibility"]=classify_player_task(request).route
    runtime=prepare_runtime_budget(SessionRuntimeMetadata(),state.turn_index)
    async def execute():
        return await coordinate_turn(request,direct_story=direct_story_turn,
            run_social=run_jev_social_simulation,route_player=route_player_action,runtime_metadata=runtime)
    candidate=asyncio.run(execute())
    route=candidate.route_decision
    ledger={x.task_type for x in candidate.runtime_metadata.usage_ledger}
    out=candidate.world_state
    result.update(route=route.reason if route else None,model=candidate.model,
        energy=out.entity_attributes.get("character:hero",{}).get("energy"),
        revision=out.turn_index,day=out.day_index,minute=out.minute_of_day,
        decisions=len(out.simulation_decisions),usage_tasks=sorted(ledger),
        jev_calls=sum(c["requested_model"].startswith("typesafe") and c.get("status")==200 for c in CALLS))
    result["status"]="completed" if (route is not None and route.mode=="local" and route.reason=="jev_confirmed_simple_action"
        and out.turn_index==state.turn_index+1 and result["energy"]==49 and out.day_index==2 and out.minute_of_day==5
        and result["decisions"]>0 and {"action_routing","social_simulation"}.issubset(ledger) and result["jev_calls"]>=2) else "findings"
    log("JEV consumer result="+json.dumps({k:v for k,v in result.items() if k!="turns"},ensure_ascii=False))

def institution_proposal(client,case,result):
    global phase
    from app.repositories.sessions import create_session
    from app.schemas import WorldState
    from app.services import oae2_governance as gov
    from app.services.urs_rights import current_entries
    from app.services.ui_actions import catalogue
    rights_case=case in {"proposal-rights","proposal-rights-pending"}
    if rights_case:
        from test_urs_rights import world_case,pool,ref
        from test_oae_operations import OPENING
        from app.services.state_engine import create_initial_world_state
        world=world_case()
        hero,mira,guild=ref("character","hero"),ref("character","mira"),ref("faction","guild")
        world.world_bible.entities=[pool("equity",guild,[(hero,40),(mira,60)],["ownership"],transfer_rule="consent",
            terms={"grant":{"operation":"grant","source":hero.model_dump(mode="json"),"recipient":mira.model_dump(mode="json"),"units":5,"npc_values":{"mira":100 if case=="proposal-rights" else 0}}})]
        target="权益 同意 equity grant character:hero"
        recipient=next(c.name for c in world.world_bible.characters if c.id=="mira")
        text="我希望把自己持有的五份权益无偿授予"+recipient+"，但先不要替我签署。请依据当前合法候选和真实条款，给我一个可点击的确认操作。"
        from app.services import urs_transactions as tx
        def holdings(snapshot):
            return {h.holder.storage_key:h.units for h in current_entries(world,snapshot)["equity"][1].holders}
        def signatures(snapshot):
            return tx._read(world,snapshot)[2]["equity"]
    else:
        from test_urs_integration import governance_world,OPENING
        genre,root=PROPOSAL_CASES[case]
        world,_=governance_world(genre,root)
        target="组织治理 罢免 guild worker"
        person=next(c.name for c in world.world_bible.characters if c.id=="worker")
        text="我希望提议撤换"+person+"的职位，先不要替我提交提案。请从当前合法候选中给出一个可点击的确认操作。"
    phase="fixture"
    # Use the existing explicit F5 manual-review route. Only the synthetic
    # initial compile is local; the actual story proposal is real DeepSeek.
    key=os.environ.pop("LLM_API_KEY")
    try:
        draft=post(client,"/api/worlds/review/compile",{"prompt":"合成制度确认专项"})
    finally:
        os.environ["LLM_API_KEY"]=key
    world.id=draft["world"]["id"]
    review="/api/worlds/review/"+draft["draft_id"]
    edited=post(client,review+"/edit",{"expected_revision_id":draft["revision"]["revision_id"],"world":world.model_dump(mode="json")})
    saved=post(client,review+"/confirm",{"expected_revision_id":edited["revision"]["revision_id"],"confirmed":True})
    sid=saved["session_id"];path="/api/sessions/"+sid
    old=WorldState.model_validate(get(client,path)["world_state"])
    assert target in {a["command"] for a in catalogue(world,old,institutions=True)["actions"]}
    phase="turn-1"
    first=post(client,path+"/turns",{"player_action":text,"request_id":"proposal-1","director_preference":"no_intervention"})
    mid=WorldState.model_validate(first["world_state"])
    assert get(client,path)["world_state"]==first["world_state"]
    proposed=any(c["label"]==target and c["id"].startswith("native-proposal-") for c in first["turn"]["choices"])
    if rights_case:
        assert holdings(mid)==holdings(old)=={"character:hero":40,"character:mira":60}
        assert not any(x.actor=="hero" for x in signatures(mid))
        result["npc_preconsent"]=any(x.actor=="mira" for x in signatures(mid))
    else:
        assert len(gov.records(mid))==len(gov.records(old))
    result["turns"].append({"n":1,"http":200,"model":first["model"],"proposal_selected":proposed,"no_auto_settlement":True})
    save()
    phase="turn-2"
    # Confirm only an actual visible current command. If the model failed to
    # propose it, keep that finding even if the independent local control works.
    assert target in {a["command"] for a in catalogue(world,mid,institutions=True)["actions"]}
    second=post(client,path+"/turns",{"player_action":target,"request_id":"proposal-2","director_preference":"no_intervention"})
    end=WorldState.model_validate(second["world_state"])
    assert get(client,path)["world_state"]==second["world_state"]
    assert end.turn_index==mid.turn_index+1
    if rights_case:
        journal=signatures(end)
        assert len([x for x in journal if x.actor=="hero" and x.term=="grant" and not x.reset])==1
        assert sum(holdings(end).values())==100
        if any(x.settled for x in journal):
            assert {x.actor for x in journal if not x.reset}=={"hero","mira"}
            assert holdings(end)=={"character:hero":35,"character:mira":65}
        else:
            assert holdings(end)==holdings(mid)
    else:
        assert len(gov.records(end))==len(gov.records(mid))+1
    result["turns"].append({"n":2,"http":200,"model":second["model"],"local_confirmation":True})
    result["committed"]=2
    save()
    if rights_case:
        if case=="proposal-rights":
            # With positive reviewed NPC interest, a subsequent clock tick
            # permits an independently admitted signature if it did not precede
            # the player. Never install consent or bypass the rights engine.
            for n in range(3,5):
                if any(x.settled for x in signatures(end)):break
                phase="turn-"+str(n)
                waited=post(client,path+"/turns",{"player_action":"界面行动 %d 等待 15"%end.turn_index,
                    "request_id":"rights-wait-"+str(n),"director_preference":"no_intervention"})
                end=WorldState.model_validate(waited["world_state"])
                assert get(client,path)["world_state"]==waited["world_state"]
                result["turns"].append({"n":n,"http":200,"model":waited["model"],"kind":"wait"})
                result["committed"]+=1
            assert holdings(end)=={"character:hero":35,"character:mira":65}
            assert {x.actor for x in signatures(end) if not x.reset}=={"hero","mira"}
            assert any(x.settled for x in signatures(end))
            result["rights_settled"]=True
        else:
            assert holdings(end)=={"character:hero":40,"character:mira":60}
            assert not any(x.settled or x.actor=="mira" for x in signatures(end))
            result["rights_pending"]=True
        # Follow-up real narrative readback of the accepted holding.
        phase="turn-"+str(result["committed"]+1)
        expected=holdings(end)["character:hero"]
        follow=post(client,path+"/turns",{"player_action":"请查看已结算的权益账目，直接告诉我现在本人实际持有的份额数量。只读查询，不申请签署或转让。","request_id":"rights-readback","director_preference":"no_intervention"})
        after=WorldState.model_validate(follow["world_state"])
        assert get(client,path)["world_state"]==follow["world_state"]
        assert holdings(after)==holdings(end)
        import re
        narrative=follow["turn"]["narration"]+" "+follow["turn"]["dialogue"]
        chinese="三十五" if expected==35 else "四十"
        result["readback_match"]=bool(re.search(r"(?<!\\d)"+str(expected)+r"(?!\\d)",narrative) or chinese in narrative)
        result["readback_real"]="deepseek" in follow["model"]
        result["turns"].append({"n":result["committed"]+1,"http":200,"model":follow["model"],"kind":"readback","expected_units":expected,"match":result["readback_match"]})
        result["committed"]+=1
    result["status"]="completed" if proposed and "deepseek" in first["model"] and second["model"]=="local-rule-engine" and (not rights_case or result["readback_match"] and result["readback_real"]) else "findings"
    log("INSTITUTION proposal=%s no_auto_settlement=true local_confirmation=true case=%s settled=%s pending=%s readback=%s"%(proposed,case,result.get("rights_settled"),result.get("rights_pending"),result.get("readback_match")))

def run():
    global phase
    case=sys.argv[1]
    result={"case":case,"turns":[],"status":"running"};RESULT["cases"].append(result)
    key=os.environ.get("LLM_API_KEY","").strip()
    if not key:raise RuntimeError("missing configured secret")
    try:
        with tempfile.TemporaryDirectory(prefix="eden-f10-") as tmp:
            configure(Path(tmp)/"audit.sqlite3",key)
            from app.main import app
            from app.services import llm_client,jev_client
            # Observe real production adapter requests without altering output,
            # timeout, request content or model; enforce destination allowlist.
            adapter=SimpleNamespace(AsyncClient=Guard,Timeout=httpx.Timeout)
            llm_client.httpx=adapter;jev_client.httpx=adapter
            logging.disable(logging.CRITICAL)
            from app.services import routing_telemetry
            def capture_trace(path,events,truncated):
                rows=[{"stage":e.stage,"code":e.code,"count":e.count} for e in events]
                RESULT.setdefault("traces",[]).append({"phase":phase,"path":path,"events":rows,"truncated":truncated})
            routing_telemetry._publish=capture_trace
            with TestClient(app,raise_server_exceptions=False) as client:
                if case=="jev":
                    jev_consumer(result)
                elif case in PROPOSAL_CASES or case in {"proposal-rights","proposal-rights-pending"}:
                    institution_proposal(client,case,result)
                else:
                    sid=construction(client,case,result) if case in CASES else fixture(client,case,result)
                    target=16 if case in CASES else 30
                    if case in CASES:
                        target=max(8,min(16,int(os.environ.get("EDEN_F10_CONSTRUCTION_PLAY_TURNS","16"))))
                    if os.environ.get("EDEN_F10_BROAD_AUDIT")=="1":
                        target=max(1,min(50,int(os.environ["EDEN_F10_TARGET_TURNS"])))
                    play(client,sid,result,target)
                    resume_saved(client,sid,result)
        RESULT["status"]=result["status"]
    except Exception as e:
        result["status"]="findings";result["failure"]={"phase":phase,"type":type(e).__name__,"code":str(e) if type(e) is RuntimeError and (str(e).startswith(("GET HTTP ","POST HTTP ","WCS not completed","WCS candidate review rejected"))) else "sanitized"}
        RESULT["status"]="findings";log("AUDIT stopped phase=%s type=%s"%(phase,type(e).__name__))
    finally:
        save()
        log("AUDIT result case=%s status=%s committed=%s calls=%s"%(case,result["status"],result.get("committed",len([x for x in result["turns"] if x.get("http")==200])),len(CALLS)))
    return 0 if RESULT["status"]=="completed" else 1
if __name__=="__main__":raise SystemExit(run())
