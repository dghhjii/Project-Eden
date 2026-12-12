"""F10 single enterprise, 300 accepted turns, one SQLite session.
Only synthetic reviewed data; real approved providers; no raw provider payloads or secrets.
"""
import json, os, logging, tempfile, time, uuid
from pathlib import Path
from collections import Counter
from types import SimpleNamespace
if __package__:
    from . import f10_real_player as audit
else:
    import f10_real_player as audit

DIAGNOSTIC=os.environ.get("EDEN_F10_SHORT_DIAGNOSTIC")=="1"
TARGET=30 if DIAGNOSTIC else 300
MAX_ATTEMPTS=40 if DIAGNOSTIC else 390
PROMPTS=[
 "我想找在场的同伴谈谈眼下的处境。",
 "我找在场的同事谈谈最近的工作。",
 "我想同在场的人聊聊彼此的顾虑。",
 "我同在场同事交流研发的近况。",
 "我找在场的人谈谈上次的分歧。",
 "我同在场的同事谈谈接下来的打算。",
 "我找在场的人聊聊对现状的感受。",
 "我向在场的同事打招呼。",
]

def reviewed_world():
    from test_wsi_dynamic_world import case
    from test_uwe_evolution import society, credit
    from test_urs_rights import pool,ref
    from test_objective_resolution import mechanics
    from test_npl3_mechanism import const
    from app.schemas import WorldLocation, NPCGoalDefinition
    from app.domain.entities import EntityDefinition,EntityRef,EntityProvenance,ComponentInstance
    from app.services import ame_market as ame,npl3_mechanism as npl
    from app.services.oae_organization import CONFIG
    from app.repositories.npl3_checkpoints import KIND,CONFIG as REWIND
    from app.services.state_engine import create_initial_world_state
    world,resource=case("现代企业")
    world.title="启明科技：企业长期经营"
    world.tagline="一家公司与其员工、市场及长期经营"
    world.premise="玩家是启明科技的经理，与同事、董事和市场共同发展企业。"
    world.setting="现代城市科技企业，经营、技术、组织治理、信用和权益均由审核规则约束。"
    world.protagonist_role="企业经理"
    world.opening_narration="新的一天，启明科技办公室开始运转。"
    world.opening_line="我们先核对今天的经营目标。"
    wb=world.world_bible
    wb.locations[0].name="公司办公室"
    wb.locations[0].description="启明科技办公与会议场所"
    wb.locations[0].connections=["market"]
    wb.locations.append(WorldLocation(id="market",name="商业园区",description="市场和外部合作伙伴所在地",connections=["port"]))
    wb.factions[0].name="启明科技"
    wb.factions[0].goal="长期经营、技术创新和稳健增长"
    for actor in wb.characters:
        if actor.id=="mira":
            actor.role="运营总监"
            actor.motivation="改善经营、扩大业务与个人影响力"
            actor.simulation_tier="core"
            actor.goals=[NPCGoalDefinition(id="business",title="改善公司经营",description="主动发现有利经营机会",priority=3)]
        elif actor.id=="worker":
            actor.role="研发员工"
            actor.simulation_tier="supporting"
        elif actor.id=="advisor":
            actor.role="董事"
    # The founding mandate requires exactly one manager representative.
    # Give the player a distinct reviewed office instead of accidentally
    # disabling NPC formation by assigning both actors the same office.
    org=wb.mechanics[CONFIG]["organizations"]["guild"]
    org["offices"]["executive"]={"title":"经营经理","rank":40,"actions":["other","trade"]}
    org["assignments"]["hero"]="executive"
    # A holding alone does not create an executable trade. Review one
    # finite bilateral term with independent positive NPC interest.
    hero,mira=ref("character","hero"),ref("character","mira")
    wb.entities.append(pool("company-equity",ref("faction","guild"),
        [(hero,40),(mira,60)],["ownership","revenue","vote"],transfer_rule="consent",
        cash_attribute="money",terms={"purchase-five":{"operation":"transfer",
            "source":hero.model_dump(mode="json"),"recipient":mira.model_dump(mode="json"),
            "units":5,"cash":3,"npc_values":{"mira":100}}}))
    spec=wb.entities[0].components[ame.CONFIG].data
    spec.update(background={"production":40},society=society(region_id="port",household_need_bp=1000,
        knowledge={"material_per_period":4,"materials_required":8,"yield_bonus_bp":5000}),
        credit=credit(actor="mira"))
    rules=mechanics()
    wb.mechanics["attributes"].update(rules["attributes"])
    wb.mechanics["actions"]=rules["actions"]
    wb.mechanics["actions"]["practice"]["label"]="研发能力检定"
    wb.mechanics["actions"]["practice"]["success_effects"]=[{"attribute":"progress","op":"add","value":2}]
    wb.mechanics["actions"]["rest"]={"label":"休息恢复精力","minutes":15,"success_percent":100,
        "success_effects":[{"attribute":"energy","op":"add","value":5}]}
    wb.mechanics["actions"]["study"]={"label":"业务调研","minutes":15,"success_percent":100,
        "success_effects":[{"attribute":"skill","op":"add","value":1}]}
    wb.entities.append(EntityDefinition(ref=EntityRef(kind=npl.KIND,id="career-training"),name="职业成长辅助",
        provenance=EntityProvenance(note="Synthetic reviewed manual noncash mechanism"),
        components={npl.CONFIG:ComponentInstance(type_id=npl.CONFIG,data={
        "owner_id":"hero","attribute_id":"skill","authority":"external_grant",
        "amount":const(1),"max_delta":1,"max_executions":20,"trigger":{"kind":"manual"}})}))
    wb.entities.append(EntityDefinition(ref=EntityRef(kind=KIND,id="career-anchor"),name="审核回溯",
        provenance=EntityProvenance(note="Synthetic reviewed manual rewind after endurance"),
        components={REWIND:ComponentInstance(type_id=REWIND,data={
        "owner_id":"hero","max_turn_distance":16,"max_restores":1})}))
    create_initial_world_state(world)
    return world

def opening(client,result,*,world_factory=reviewed_world,wcs_prompt="现代科技企业，玩家是公司经理，拥有经营、研发、市场、公司治理与员工自主行动。原创可玩企业世界。",review_prompt="现代企业合成综合验收世界"):
    audit.phase="wcs"
    tid=uuid.uuid4().hex
    path="/api/worlds/construction/"+tid
    draft=None
    try:
        if DIAGNOSTIC:
            result["wcs"]={"status":"not_exercised","reason":"prior_full_wcs_evidence"}
        else:
            audit.post(client,"/api/worlds/construction",{"task_id":tid,
            "prompt":wcs_prompt,
            "source_text":"","source_name":""})
            task=audit.get(client,path)
            result["wcs"]={"status":task["status"],"stages":[x["status"] for x in task["stages"]]}
            if task["status"]=="completed":
                draft=audit.post(client,path+"/review",{})
                result["wcs"]["candidate_issues"]=len(draft["candidates"]["wcs_proposals"].get("local_candidate_issues",[]))
    except Exception as e:
        result["wcs"]={"status":"failed","type":type(e).__name__}
    audit.save()
    # One reviewed enterprise save. Replace the random draft with a fully
    # authored composite before approval; do not claim model-generated complex rules.
    audit.phase="review"
    if draft is None:
        key=os.environ.pop("LLM_API_KEY")
        try:
            draft=audit.post(client,"/api/worlds/review/compile",{"prompt":review_prompt})
        finally:
            os.environ["LLM_API_KEY"]=key
        result["review_source"]="explicit reviewed diagnostic fixture" if DIAGNOSTIC else "offline draft after WCS failure"
    else:
        result["review_source"]="real WCS draft; explicit authored replacement before approval"
    world=world_factory()
    world.id=draft["world"]["id"]
    review="/api/worlds/review/"+draft["draft_id"]
    edited=audit.post(client,review+"/edit",{"expected_revision_id":draft["revision"]["revision_id"],
        "world":world.model_dump(mode="json")})
    saved=audit.post(client,review+"/confirm",{"expected_revision_id":edited["revision"]["revision_id"],"confirmed":True})
    result["reviewed"]=True
    return saved["session_id"]

def play(client,sid,result,db,*,target=TARGET,max_attempts=MAX_ATTEMPTS,prompts=PROMPTS,snapshot=None,anchor_at=295,scripted_action=None,request_prefix="enterprise-long-"):
    from app.schemas import WorldDefinition, WorldState
    from app.repositories.sessions import get_session
    from scripts.f10_turn_evidence import VERIFIED_INSTITUTION_EFFECTS, classify_saved, has_move_receipt, has_player_rule_receipt, institution_effect, matching_confirmation, natural_input, supported_institution_family
    from app.database import create_database_backup,restore_database_backup,get_connection
    from app.services.state_transition import MAX_WORLD_EVENTS
    from app.services import oae2_lifecycle as life, urs_rights as rights
    from test_wsi_dynamic_world import pool,total_money
    from test_urs_rights import ref
    p="/api/sessions/"+sid
    world=get_session(sid)["world"]
    if not isinstance(world,WorldDefinition):world=WorldDefinition.model_validate(world)
    before_saved=audit.get(client,p)
    before=before_saved["world_state"]
    audit.archive_story(result["case"],"opening",before_saved,before_saved["current_turn"])
    initial=WorldState.model_validate(before)
    initial_cash=total_money(world,initial)
    start_revision=before["turn_index"]
    coverage=Counter(); groups=Counter(); selected=Counter(); offered=Counter(); event_types=Counter()
    milestones=[]; findings=[]; attempts=0; committed=0; rejected_previous=False
    consecutive_rejections=0
    blocked_revision=None
    checkpoint=None
    last_accepted_body=None
    result.update(target=target,committed=0,attempted=0,checkpoints=milestones,findings=findings,
                  coverage={},groups={},offered_groups={},event_types={})
    while committed<target and attempts<max_attempts:
        attempts+=1
        n=committed+1
        audit.phase="turn-"+str(n)
        old=before
        tick=time.monotonic()
        first=len(audit.CALLS)
        info=audit.get(client,p+"/ui-information?evolution=true&settlements=true&institutions=true")
        ordinary=audit.read_ordinary_options(client,p,old["turn_index"])
        ui=audit.get(client,p+"/ui-actions?institutions=true&opportunities=true")
        assert info["revision"]==ui["revision"]==old["turn_index"]
        assert audit.get(client,p)["world_state"]==old
        acts=ui["actions"]
        for a in acts:offered[a.get("group","unknown")]+=1
        body={"request_id":request_prefix+str(attempts)}
        mode="story"; group=""; rule=""
        # Choose diverse legal options; if the preceding request was rejected,
        # use a safe wait in the same save, not a fabricated successful turn.
        if rejected_previous:
            # Do not repeatedly pay for the same failed revision. Try at most
            # two different local probes, then stop with the original save.
            body["player_action"]="界面行动 %d 等待 %d"%(old["turn_index"],1 if consecutive_rejections==1 else 15);mode="wait"
        elif scripted_action is not None and (selected_action:=scripted_action(n,old,acts)) is not None:
            body["player_action"],mode,group=selected_action
        elif DIAGNOSTIC and n==1:
            body["player_action"]="权益 同意 company-equity purchase-five character:hero"
            mode="institution";group="权益"
            assert any(a.get("command")==body["player_action"] for a in acts)
        elif DIAGNOSTIC and n==2:
            body["player_action"]="界面行动 %d 等待 15"%old["turn_index"];mode="wait"
        elif n==anchor_at:
            body["player_action"]="机制 career-anchor 锚定";mode="anchor"
        elif n%15==0 and n<anchor_at:
            body["player_action"]="机制 career-training 使用";mode="mechanism"
        elif n%10 in (1,6) and not ordinary:
            result["turns"].append({"attempt":attempts,"n":n,"kind":"rule" if n%10==1 else "semantic",
                                    "outcome":"uncovered","reason":"no_active_ordinary_candidate"})
            findings.append({"kind":"ordinary_candidate_uncovered","before":old["turn_index"]})
            result["attempted"]=attempts
            rejected_previous=True
            continue
        elif n%10 in (1,6) and ordinary:
            chosen=min(ordinary,key=lambda a:(selected["rule:"+a["selection"]["action_id"]],a["selection"]["action_id"]))
            rule=chosen["selection"]["action_id"]
            if n%10==6:
                body["player_action"]=natural_input(chosen);mode="semantic"
            else:
                body["structured_action"]=chosen["selection"];mode="rule"
        elif n%10 in (2,7):
            candidates=[a for a in acts if a.get("command") and not a["command"].startswith(("自定义","机制","轮回"))]
            candidates=[a for a in candidates if supported_institution_family(a["command"])]
            if candidates:
                chosen=min(candidates,key=lambda a:(groups[a.get("group","unknown")],selected[a["command"]],a["command"]))
                group=chosen.get("group","unknown");body["player_action"]=chosen["command"];mode="institution"
            else:
                result["turns"].append({"attempt":attempts,"n":n,"kind":"institution","outcome":"uncovered"})
                findings.append({"kind":"institution_uncovered","before":old["turn_index"]})
                result["attempted"]=attempts
                rejected_previous=True
                continue
        elif n%10==3:
            moves=[a for a in ui["locations"] if a.get("move")]
            if moves:
                body["player_action"]=moves[0]["move"];mode="move"
            else:
                result["turns"].append({"attempt":attempts,"n":n,"kind":"move","outcome":"uncovered"})
                findings.append({"kind":"movement_uncovered","before":old["turn_index"]})
                result["attempted"]=attempts
                rejected_previous=True
                continue
        elif n%10==4:
            body["player_action"]="界面行动 %d 等待 15"%old["turn_index"];mode="wait"
        if "player_action" not in body and "structured_action" not in body:
            body["player_action"]=prompts[(n//2)%len(prompts)]
        if body.get("player_action") in {"权益 查看","观察","观察当前情况","查看当前状态"}:
            mode="query"
        selected[body.get("player_action","rule:"+rule)]+=1
        if rule and mode=="semantic":selected["rule:"+rule]+=1
        input_text=body.get("player_action") or (chosen["label"] if mode=="rule" else None)
        res=client.post(p+"/turns",json=body)
        row={"attempt":attempts,"n":n,"kind":mode,"group":group,"rule":rule,"http":res.status_code,
            "seconds":round(time.monotonic()-tick,2),"calls":len(audit.CALLS)-first,"before":old["turn_index"]}
        result["turns"].append(row)
        result["attempted"]=attempts
        if res.status_code!=200:
            after_failure=audit.get(client,p)
            rejected=classify_saved(before_saved,after_failure,res.status_code)
            row.update(outcome=rejected.kind,evidence=rejected.reason,
                       unchanged=after_failure["world_state"]==old)
            if rejected.kind!="rejected":
                findings.append({"kind":"cannot_verify_failed_request","attempt":attempts,"outcome":rejected.kind})
                audit.save()
                break
            audit.archive_story(result["case"],"rejected",after_failure,None,
                                player_input=input_text,request_id=body["request_id"])
            rejected_previous=True
            consecutive_rejections+=1
            try:
                detail=res.json().get("detail")
                # No raw provider/game content in public reports.
                known={"当前状态无法通过回合校验，本回合未提交。":"primary_rejected",
                       "回合状态编号不一致，本回合未提交。":"revision_mismatch",
                       "存档或规划用量账本暂不可用，本回合未提交。":"runtime_or_validation",
                       "存档已在其他操作中更新，请重新载入后继续。":"cas_conflict"}
                row["reject_code"]=known.get(detail,"unclassified") if isinstance(detail,str) else (
                    str(detail.get("code","unclassified"))[:48] if isinstance(detail,dict) else "unclassified")
            except (ValueError,TypeError):
                row["reject_code"]="unclassified"
            findings.append({"attempt":attempts,"kind":mode,"group":group,"http":res.status_code,"code":row["reject_code"]})
            if consecutive_rejections>=3:
                blocked_revision=old["turn_index"]
                result["blocked_revision"]=blocked_revision
            audit.save()
            audit.log("REJECT attempt=%d kind=%s http=%s code=%s streak=%s"%(attempts,mode,res.status_code,row["reject_code"],consecutive_rejections))
            if blocked_revision is not None:
                break
            continue
        rejected_previous=False
        consecutive_rejections=0
        payload=res.json()
        saved=audit.get(client,p)
        evidence=classify_saved(before_saved,saved,res.status_code,payload,timeline=mode=="anchor")
        if mode=="semantic" and evidence.kind=="read_only" and payload.get("disposition")=="confirm":
            selection=matching_confirmation(payload,chosen,old["turn_index"])
            if selection is not None:
                audit.archive_story(result["case"],"read_only",saved,payload["turn"],player_input=input_text,request_id=body["request_id"])
                body={"request_id":request_prefix+str(attempts)+"-confirmed","structured_action":selection}
                res=client.post(p+"/turns",json=body)
                saved=audit.get(client,p)
                payload=res.json() if res.status_code==200 else None
                evidence=classify_saved(before_saved,saved,res.status_code,payload)
                row.update(http=res.status_code,calls=len(audit.CALLS)-first,confirmed_preview=True)
            else:
                row["confirmation_mismatch"]=True
        row.update(outcome=evidence.kind,evidence=evidence.reason)
        if evidence.kind=="timeline" and mode=="anchor":
            with get_connection(read_only=True) as con:
                anchor=con.execute("""SELECT 1 FROM npl3_checkpoints
                     WHERE session_id=? AND policy_id=? AND turn_index=? AND snapshot_json IS NOT NULL""",
                     (sid,"career-anchor",old["turn_index"])).fetchone()
            if not anchor:
                findings.append({"kind":"anchor_missing_checkpoint","before":old["turn_index"]})
                break
            checkpoint={key:saved[key] for key in ("turn_count","current_turn","history","world_state")}
            result["anchor_created"]=True
            coverage["anchor"]+=1
            before_saved=saved
            before=saved["world_state"]
            audit.archive_story(result["case"],"timeline",saved,saved["current_turn"],player_input=input_text,request_id=body["request_id"],timeline_kind="anchor")
            rejected_previous=True
            audit.save()
            continue
        if evidence.kind!="committed":
            if evidence.kind in ("read_only","preview","not_executed","rejected"):
                audit.archive_story(result["case"],evidence.kind,saved,(payload or {}).get("turn"),
                                    player_input=input_text,request_id=body["request_id"])
            planned_read_only=(mode=="query" and evidence.kind=="read_only"
                               and isinstance(payload,dict) and payload.get("disposition")=="display")
            if not planned_read_only:
                findings.append({"kind":"planned_turn_not_committed","planned":mode,"outcome":evidence.kind,"before":old["turn_index"]})
            if evidence.kind in ("invalid","unknown"):
                break
            rejected_previous=True
            audit.save()
            continue
        if mode=="query":
            findings.append({"kind":"query_committed_unexpectedly","before":old["turn_index"]})
        before_saved=saved
        before=saved["world_state"]
        audit.archive_story(result["case"],"committed",saved,saved["current_turn"],old=old,
                            player_input=input_text,request_id=body["request_id"])
        committed+=1
        last_accepted_body=body.copy()
        if mode!="institution":
            coverage[mode]+=1
        if group and mode!="institution":groups[group]+=1
        current=WorldState.model_validate(before)
        assert len(current.events)<=MAX_WORLD_EVENTS
        assert len({e.id for e in current.events})==len(current.events)
        delta=(before["day_index"]-old["day_index"])*1440+before["minute_of_day"]-old["minute_of_day"]
        assert delta>=0
        if mode=="wait":assert delta==int(body["player_action"].split()[-1])
        if mode=="move" and not has_move_receipt(saved,body.get("player_action","")):
            findings.append({"kind":"move_receipt_missing","before":old["turn_index"]})
        if mode=="institution":
            row["institution_evidence"]=institution_effect(old,saved,body.get("player_action",""))
            if row["institution_evidence"] not in VERIFIED_INSTITUTION_EFFECTS:
                findings.append({"kind":"institution_receipt_missing","before":old["turn_index"]})
            else:
                coverage[mode]+=1
                if group:
                    groups[group]+=1
        fresh=[e for e in before["events"] if e["id"] not in {x["id"] for x in old["events"]}]
        for e in fresh:event_types[e.get("event_type","unknown")]+=1
        market=pool(world,current)
        money=total_money(world,current)
        story_response=any(c.get("status")==200 and c.get("model_match")
            and c.get("task_type")=="story_turn" and c.get("story_shape")=="pass" for c in audit.CALLS[first:])
        if rule and not has_player_rule_receipt(saved,rule):
            row["expected_rule_receipt"]=False
            findings.append({"kind":"missing_expected_rule_receipt","before":old["turn_index"]})
        fallback=payload.get("model") in ("local-fallback","budget-fallback") or (mode=="story" and not story_response)
        row.update(committed=committed,revision=before["turn_index"],model=payload.get("model"),warnings=len(payload.get("state_warnings",[])),warning_codes=audit.warning_codes(payload.get("state_warnings",[])),
            fallback=fallback,clock_delta=delta,state_bytes=len(current.model_dump_json().encode()),
            events=len(current.events),entities=len(current.entity_states),cash=money,market_period=market.last.period if market.last else 0,
            decisions=len(current.simulation_decisions),fresh_event_types=sorted({e.get("event_type","unknown") for e in fresh}))
        if snapshot is not None:
            row["scenario"]=snapshot(world,current,old)
        if fallback or row["warnings"] or money!=initial_cash:
            findings.append({"turn":committed,"fallback":fallback,"warnings":row["warnings"],"warning_codes":row["warning_codes"],"cash_delta":money-initial_cash})
        if mode=="anchor":
            findings.append({"kind":"anchor_advanced_fiction","before":old["turn_index"]})
        if committed%10==0:
            dup=client.post(p+"/turns",json=body)
            row["duplicate_http"]=dup.status_code
            assert dup.status_code==409 and audit.get(client,p)["world_state"]==before
        if committed%50==0:
            snap=create_database_backup()
            count=restore_database_backup(snap)
            assert count==1 and audit.get(client,p)["world_state"]==before
            with get_connection(read_only=True) as con:
                durable=con.execute("SELECT COUNT(*) FROM session_turns WHERE session_id=?",(sid,)).fetchone()[0]
                sessions=con.execute("SELECT COUNT(*) FROM game_sessions").fetchone()[0]
            assert sessions==1
            records=life.records(current)
            milestones.append({"turn":committed,"revision":current.turn_index,"backup_bytes":len(snap),
                "db_bytes":sum(f.stat().st_size for f in db.parent.glob(db.name+"*") if f.is_file()),
                "durable_turn_rows":durable,"state_bytes":row["state_bytes"],"market_period":row["market_period"],
                "formation_receipts":len(records),"child_ownership":any(rights.has_right(world,current,
                ref("faction","guild"),ref("faction",x.target),"ownership") for x in records),
                "growth":current.entity_attributes.get("character:mira",{}).get("skill",0),
                "cash_conserved":money==initial_cash,"restored":True})
        result.update(committed=committed,coverage=dict(coverage),groups=dict(groups),offered_groups=dict(offered),
            event_types=dict(event_types),final_revision=before["turn_index"])
        audit.save()
        audit.log("TURN %d/%d attempt=%d kind=%s model=%s bytes=%d warnings=%d"%(committed,target,attempts,mode,row["model"],row["state_bytes"],row["warnings"]))
    assert before["turn_index"]==start_revision+committed
    result["not_exercised_ui_groups"]=sorted(set(offered)-set(groups))
    result["real_story_turns"]=sum(1 for x in result["turns"] if x.get("kind")=="story" and x.get("committed") and not x.get("fallback"))
    result["real_jev_calls"]=sum(x.get("status")==200 and x["requested_model"].startswith("typesafe") for x in audit.CALLS)
    result["endurance_complete"]=committed==target
    if DIAGNOSTIC:
        final=WorldState.model_validate(before)
        from app.services import urs_transactions as tx
        records=[r for r in life.records(final) if r.operation=="create"]
        journal=tx._read(world,final)[2]["company-equity"]
        result["diagnostic_institutions"]={
            "autonomous_formations":sum(r.autonomous for r in records),
            "mother_company_ownership":any(rights.has_right(world,final,ref("faction","guild"),ref("faction",r.target),"ownership") for r in records),
            "equity_settled":any(x.term=="purchase-five" and x.settled for x in journal),
            "hero_units":str(rights.direct_fraction(world,final,ref("character","hero"),ref("faction","guild"),"ownership")),
            "cash_conserved":total_money(world,final)==initial_cash}
        result["warning_code_totals"]=dict(sum((Counter(x.get("warning_codes",{})) for x in result["turns"]),Counter()))
        if not all(result["diagnostic_institutions"][k] for k in ("autonomous_formations","mother_company_ownership","equity_settled","cash_conserved")):
            findings.append({"kind":"institution_coverage"})
    # Keep the 300-turn snapshot evidence before trying intentional rewind.
    # Never substitute post-rewind progress for the 300 accepted turns.
    audit.save()
    if committed==target and checkpoint is not None:
        audit.phase="post-"+str(target)+"-rewind"
        original=before
        from app.compat.legacy_runtime import project_runtime_metadata_to_legacy_state
        from app.services.model_attempts import account_balance, recent_attempts
        prior_runtime=get_session(sid)["runtime_metadata"]
        independent_before=(account_balance("saved",sid,0),recent_attempts("saved",sid))
        response=client.post(p+"/turns",json={"player_action":"机制 career-anchor 回溯","request_id":request_prefix+"post-"+str(target)+"-rewind"})
        restored_save=audit.get(client,p)
        restored=restored_save["world_state"]
        rewind_payload=response.json() if response.status_code==200 else None
        rewind=classify_saved(before_saved,restored_save,response.status_code,rewind_payload,timeline=True)
        if rewind.kind=="timeline":
            audit.archive_story(result["case"],"timeline",restored_save,restored_save["current_turn"],
                                player_input="机制 career-anchor 回溯",request_id=request_prefix+"post-"+str(target)+"-rewind",timeline_kind="rewind")
        after_runtime=get_session(sid)["runtime_metadata"]
        runtime_expected=prior_runtime.model_copy(deep=True)
        if runtime_expected.budget.tracking_started_turn is not None:
            runtime_expected.budget.tracking_started_turn=min(runtime_expected.budget.tracking_started_turn,
                                                               checkpoint["turn_count"]+1)
        same_runtime=after_runtime==runtime_expected
        exact_checkpoint=(all(restored_save[key]==checkpoint[key] for key in ("turn_count","current_turn","history"))
            and WorldState.model_validate(restored)==project_runtime_metadata_to_legacy_state(
                WorldState.model_validate(checkpoint["world_state"]),runtime_expected))
        persisted=False
        if rewind.kind=="timeline" and exact_checkpoint and same_runtime:
            persisted=(restore_database_backup(create_database_backup())==1
                       and audit.get(client,p)["world_state"]==restored
                       and get_session(sid)["runtime_metadata"]==after_runtime)
        abandoned_replay=False
        if persisted and last_accepted_body is not None:
            original_calls=len(audit.CALLS)
            replay=client.post(p+"/turns",json=last_accepted_body)
            detail=replay.json().get("detail") if replay.status_code==409 else None
            abandoned_replay=(isinstance(detail,dict) and detail.get("code")=="idempotency_conflict"
                and audit.get(client,p)==restored_save and len(audit.CALLS)==original_calls)
        independent_after=(account_balance("saved",sid,0),recent_attempts("saved",sid))
        result["post_300_rewind"]={"http":response.status_code,"before":original["turn_index"],
            "after":restored["turn_index"],"outcome":rewind.kind,"exact_checkpoint":exact_checkpoint,
            "technical_ledger_retained":same_runtime,"restored_from_backup":persisted,
            "independent_attempt_account_retained":independent_before==independent_after,
            "abandoned_request_rejected":abandoned_replay}
        if rewind.kind!="timeline" or not (exact_checkpoint and same_runtime and persisted and abandoned_replay and independent_before==independent_after):
            findings.append({"kind":"post_target_rewind","http":response.status_code})
    else:
        result["post_300_rewind"]={"status":"not_exercised"}
        if 1<=anchor_at<=target:
            findings.append({"kind":"required_rewind_not_exercised"})
    result["status"]="completed" if committed==target and not findings and (DIAGNOSTIC or result.get("wcs",{}).get("status")=="completed") and result["real_story_turns"]>0 and result["real_jev_calls"]>0 else "findings"

def run(*,case_name=None,opening_kwargs=None,play_kwargs=None,budget=None,call_limit=None):
    result={"case":case_name or ("single-enterprise-diagnostic-30" if DIAGNOSTIC else "single-enterprise-300"),"turns":[],"status":"running"}
    audit.RESULT["cases"].append(result)
    key=os.environ.get("LLM_API_KEY","").strip()
    try:
        if not key:raise RuntimeError("missing configured secret")
        with tempfile.TemporaryDirectory(prefix="eden-f10-enterprise-") as tmp:
            db=Path(tmp)/"audit.sqlite3"
            audit.configure(db,key)
            os.environ["EDEN_SESSION_BUDGET_USD"]=str(budget) if budget is not None else ("3" if DIAGNOSTIC else "30")
            os.environ["EDEN_F10_CALL_LIMIT"]=str(call_limit) if call_limit is not None else ("60" if DIAGNOSTIC else "1500")
            from app.main import app
            from app.services import llm_client,jev_client
            adapter=SimpleNamespace(AsyncClient=audit.Guard,Timeout=audit.httpx.Timeout)
            llm_client.httpx=adapter;jev_client.httpx=adapter
            logging.disable(logging.CRITICAL)
            from app.services import routing_telemetry
            def capture_trace(path,events,truncated):
                rows=[{"stage":e.stage,"code":e.code,"count":e.count} for e in events]
                audit.RESULT.setdefault("traces",[]).append({"phase":audit.phase,"path":path,"events":rows,"truncated":truncated})
            routing_telemetry._publish=capture_trace
            with audit.TestClient(app,raise_server_exceptions=False) as client:
                sid=opening(client,result,**(opening_kwargs or {}))
                play(client,sid,result,db,**(play_kwargs or {}))
    except Exception as e:
        result["status"]="findings"
        result["failure"]={"phase":audit.phase,"type":type(e).__name__}
        audit.log("STOP phase=%s type=%s"%(audit.phase,type(e).__name__))
    finally:
        audit.RESULT["status"]=result["status"]
        audit.save()
        audit.log("FINAL status=%s committed=%s calls=%d"%(result["status"],result.get("committed",0),len(audit.CALLS)))
    return 0 if result["status"]=="completed" else 1

if __name__=="__main__":raise SystemExit(run())
