"""WCS01 real local HTTP/SQLite task protocol, synthetic model port only."""
import asyncio
import json
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app.main import _legacy_construction_allowed, app
from app.database import get_connection, invalidate_database_generation
from app.services import wcs_tasks as wcs


@pytest.fixture
def fake(tmp_path,monkeypatch):
    # Isolate in-memory review drafts when switching temporary databases.
    invalidate_database_generation()
    monkeypatch.setenv("EDEN_DATABASE_PATH",str(tmp_path/"wcs.sqlite"))
    monkeypatch.setenv("EDEN_PRIMARY_INPUT_USD_PER_MILLION","1")
    monkeypatch.setenv("EDEN_PRIMARY_OUTPUT_USD_PER_MILLION","2")
    monkeypatch.delenv("EDEN_PRIMARY_CACHED_INPUT_USD_PER_MILLION",raising=False)
    calls=[]
    options={"usage":{"prompt_tokens":120,"completion_tokens":40},"bad":False}
    class Port:
        configured=True
        model="synthetic-wcs"
        async def complete(self,messages,*,max_tokens):
            calls.append((messages,max_tokens))
            body={"genre":"修仙","intent":"宗门资源竞争","protagonist":"外门弟子","constraints":["从山门开始"],
                  "extraction":{"schema_version":1,"reports":[]}}
            # Stage identity comes from the actual schema, not call count;
            # automatic repairs and explicit resumes repeat the same stage.
            props=json.loads(messages[-1]["content"])["schema"]["properties"]
            stage=next(i for i,key in enumerate(("intent","title","locations","factions","characters","issues","player_id"),1) if key in props)
            products={
                2:{"title":"青山宗","tagline":"资源竞争","premise":"宗门弟子成长","setting":"山门内外","genre":"修仙","era":"古代","tone":"严肃","rules":[{"id":"r1","title":"宗门规章","description":"弟子按功绩分配资源"}]},
                3:{"locations":[{"id":"world","name":"天下","description":"山川","location_level":"world"},{"id":"mount","name":"青山","description":"群峰","location_level":"region","parent_location_id":"world"},{"id":"hall","name":"山门","description":"议事厅","location_level":"building","parent_location_id":"mount"}]},
                4:{"factions":[{"id":"sect","name":"青山宗","goal":"培养弟子"}],"mechanics":{"unreviewed":True}},
                5:{"characters":[{"id":"hero","name":"林远","role":"外门弟子","faction_ids":["sect"]},{"id":"mentor","name":"周长老","role":"长老"}],"relationships":[{"source_kind":"character","source_id":"hero","target_kind":"faction","target_id":"sect","relation_type":"成员"},{"source_kind":"character","source_id":"hero","target_kind":"character","target_id":"missing","relation_type":"友谊"}]},
                6:{"issues":["时代说明待补充"],"repair_stage":2,"repair":{"title":"青山宗","tagline":"资源竞争","premise":"宗门弟子成长","setting":"山门内外","genre":"修仙","era":"修仙古代","tone":"严肃","rules":[{"id":"r1","title":"宗门规章","description":"弟子按功绩分配资源"}]}},
                7:{"player_id":"hero","location_id":"hall","speaker_id":"mentor","present_ids":["hero","mentor"],"narration":"林远抵达山门议事厅。","dialogue":"周长老请你选择修行方向。","choices":[{"id":"train","label":"练功"},{"id":"work","label":"领取任务"},{"id":"ask","label":"询问规章"}]}}
            if stage==1 and options.get("requirements"):
                body["requirements"]=options["requirements"]
            if stage in products:
                body=products[stage]
            if stage==4 and options.get("opening_accounts"):
                body["mechanics"]={"version":1,"attributes":{"money":{"label":"资金","kind":"integer","default":0,"minimum":0,"maximum":100000,"unit":"yuan"}}}
                body["initial_accounts"]=[
                    {"entity_kind":"character","entity_id":"hero","attribute_id":"money","value":5000},
                    {"entity_kind":"faction","entity_id":"sect","attribute_id":"money","value":20000}]
            if stage==4 and options.get("organization"):
                from app.services.oae_organization import CONFIG
                body["mechanics"]={CONFIG:{"organizations":{"sect":{
                    "offices":{"manager":{"title":"管理者","rank":60,"actions":["internal_reform"]}},
                    "assignments":{"hero":"manager","mentor":"manager"}}}}}
            if stage==5 and options.get("organization"):
                body["characters"][1]["faction_ids"]=["sect"]
            if stage==4 and options.get("evolution"):
                from app.services import ame_market as ame
                from test_ame_market import definition
                body["entities"]=[definition({"resource":"粮食","base_price":2,"period_minutes":15,
                    "background":{"production":30},"society":{
                        "region_id":"missing" if options.get("invalid_region") else "mount",
                        "cohorts":[{"id":"residents","initial":100}],
                        "carrying_capacity":200,"household_need_bp":1000},
                    "adaptive":{"metric":"unmet","threshold":1,"production_bp":15000}}).model_dump(mode="json")]
                body["mechanics"]={}
            if options.get("invalid_stage")==stage:
                # Empty Audit is intentionally a valid no-op; use an actual
                # invalid replacement to exercise stage-six rejection.
                body={"repair_stage":4,"repair_fields":{"unknown_field":True}} if stage==6 else {}
            if options["bad"] and stage==1:
                body["extraction"]["reports"]=[{"unit_index":0,"section_index":0,"unit_start":0,"unit_end":1,
                    "candidates":[{"kind":"character","char_start":0,"char_end":1,"mention":"假"}]}]
            return SimpleNamespace(content=json.dumps(body,ensure_ascii=False),usage=options["usage"],model=self.model)
    monkeypatch.setattr(wcs,"OpenAICompatibleClient",Port)
    # Historical pipeline regression runs only the synthetic port: production
    # public routes remain retired for new tasks and resumes.
    monkeypatch.setitem(app.dependency_overrides,_legacy_construction_allowed,lambda: True)
    with TestClient(app) as client:
        yield client,calls,options
    invalidate_database_generation()


def req(id="a"*32,prompt="从宗门外门弟子开始"):
    return {"task_id":id,"prompt":prompt}


def start(client,body=None):
    r=client.post("/api/worlds/construction",json=body or req())
    assert r.status_code==200,r.text
    return client.get("/api/worlds/construction/"+r.json()["task_id"]).json()


def test_stage_one_real_persisted_task_and_repeated_start(fake):
    client,calls,_=fake
    t=start(client)
    assert t["status"]=="completed"
    assert t["stages"][0]["status"]=="completed"
    assert t["stages"][0]["product"]["protagonist"]=="外门弟子"
    assert t["stages"][0]["product"]["evidence"]["completeness"]=="no_source"
    assert [s["status"] for s in t["stages"][1:]]==["completed"]*6
    assert t["budget"]["charged_usd"]==0.0014
    assert t["budget"]["reserved_usd"]==0
    assert len(calls)==7
    assert [limit for _,limit in calls]==list(wcs.STAGE_OUTPUT_TOKENS)
    assert [c["output_ceiling"] for c in t["budget"]["charges"]]==list(wcs.STAGE_OUTPUT_TOKENS)
    from app.services.ame_market import CONFIG as AME
    from app.services.oae2_lifecycle import CONFIG as LIFE
    stage4=json.loads(calls[3][0][1]["content"])
    contracts=stage4["review_candidate_contracts"]
    # Compact schema already provides these fields, no duplicated native schemas.
    assert AME not in contracts and LIFE not in contracts
    assert "formation_traders" in stage4["schema"]["$defs"]["MarketDesign"]["properties"]
    assert "formation" in stage4["schema"]["$defs"]["OrganizationDesign"]["properties"]
    assert start(client)==t
    assert len(calls)==7
    assert client.post("/api/worlds/construction",json=req(prompt="不同世界")).status_code==409
    assert [e["kind"] for e in t["events"]]==["created"]+["reserved","started","settled","completed"]*7
    with get_connection() as db:
        assert db.execute("SELECT COUNT(*) FROM game_sessions").fetchone()[0]==0
        assert db.execute("PRAGMA user_version").fetchone()[0]==15


def test_budget_blocks_before_provider(fake,monkeypatch):
    client,calls,_=fake
    monkeypatch.delenv("EDEN_PRIMARY_INPUT_USD_PER_MILLION")
    t=start(client)
    assert t["status"]=="budget_stopped"
    assert not calls
    assert t["budget"]["charges"]==[]
    assert t["stages"][0]["product"] is None


def test_missing_usage_preserves_reserved_cost_and_partial_product(fake):
    client,calls,options=fake
    options["usage"]={}
    t=start(client)
    assert t["status"]=="budget_stopped"
    charge=t["budget"]["charges"][0]
    assert charge["source"]=="conservative_reserve"
    assert charge["charged"]==charge["reserved"]>0
    assert t["stages"][0]["status"]=="completed"
    assert start(client)==t and len(calls)==1


def test_invalid_evidence_does_not_produce_fake_success(fake):
    client,calls,options=fake
    options["bad"]=True
    t=start(client,{**req(),"source_text":"真"})
    assert t["status"]=="failed"
    assert t["stages"][0]["product"] is None
    assert t["budget"]["charged_usd"]>0
    assert len(calls)==1


def test_interrupted_reservation_is_not_replayed_after_restore(fake):
    client,calls,_=fake
    task=wcs.StartRequest(**req())
    _,created,generation=wcs.start(task)
    assert created
    with get_connection() as db:
        t=wcs._load(db,task.task_id)
        t.status="running"
        t.stages[0]="running"
        t.charges.append(wcs.Charge(stage=1,model="synthetic",input_ceiling=100,output_ceiling=100,reserved=123))
        wcs._write(db,t)
    invalidate_database_generation()
    got=client.get("/api/worlds/construction/"+task.task_id).json()
    assert got["status"]=="interrupted"
    assert got["budget"]["charges"][0]["charged"]==123
    asyncio.run(wcs.run_intent(task.task_id,generation))
    assert start(client)==got and not calls


def test_discard_drops_input_but_retains_idempotency(fake):
    client,calls,_=fake
    t=start(client)
    r=client.post("/api/worlds/construction/"+t["task_id"]+"/discard")
    assert r.status_code==200 and r.json()["status"]=="discarded"
    assert start(client)["status"]=="discarded"
    assert len(calls)==7
    with get_connection() as db:
        task=wcs._load(db,t["task_id"])
        assert task.request is None and not task.products


def test_review_handoff_reuses_revision_and_atomic_confirmation(fake):
    client,calls,_=fake
    t=start(client)
    url="/api/worlds/construction/"+t["task_id"]+"/review"
    response=client.post(url,json={})
    assert response.status_code==200,response.text
    draft=response.json()
    assert client.post(url,json={}).json()==draft
    assert draft["world"]["protagonist_name"]=="林远"
    assert draft["world"]["opening_location_id"]=="hall"
    assert draft["world"]["world_bible"]["era"]=="修仙古代"
    assert "unreviewed" not in draft["world"]["world_bible"]["mechanics"]
    assert draft["candidates"]["wcs_proposals"]["relationships"][1]["status"]=="invalid_endpoint"
    revision=draft["revision"]["revision_id"]
    did=draft["draft_id"]
    assert client.post("/api/worlds/review/compile",json={"prompt":"new","draft_id":did,"expected_revision_id":revision}).status_code==409
    world=draft["world"]
    world["title"]="审核后青山宗"
    world["initial_relations"]=[{"kind":"player","source_id":"hero","target_id":"missing","label":"无效","score":10}]
    rejected=client.post(f"/api/worlds/review/{did}/edit",json={"world":world,"expected_revision_id":revision})
    assert rejected.status_code==409,rejected.text
    world["initial_relations"]=[{"kind":"player","source_id":"hero","target_id":"mentor","label":"师徒","score":20}]
    edited=client.post(f"/api/worlds/review/{did}/edit",json={"world":world,"expected_revision_id":revision})
    assert edited.status_code==200,edited.text
    new=edited.json()
    assert client.post(url,json={}).json()==new
    assert client.post(f"/api/worlds/review/{did}/confirm",json={"expected_revision_id":revision,"confirmed":True}).status_code==409
    confirmed=client.post(f"/api/worlds/review/{did}/confirm",json={"expected_revision_id":new["revision"]["revision_id"],"confirmed":True})
    assert confirmed.status_code==200,confirmed.text
    result=confirmed.json()
    assert result["world_state"]["current_location_id"]=="hall"
    assert result["opening_turn"]["speaker_name"]=="周长老"
    assert {p["character_id"] for p in result["world_state"]["npc_presence"] if p["location_id"]=="hall"}=={"hero","mentor"}
    assert result["world_state"]["relationships"][0]["character_id"]=="mentor"
    assert result["world_state"]["relationships"][0]["score"]==20
    assert set(result["world_state"]["events"][0]["participant_character_ids"])=={"hero","mentor"}
    assert client.get("/api/worlds/construction/"+t["task_id"]).json()["status"]=="confirmed"
    assert client.post(url,json={}).status_code==409
    assert len(calls)==7
    with get_connection() as db:
        assert db.execute("SELECT COUNT(*) FROM game_sessions").fetchone()[0]==1


def test_stage_failure_keeps_completed_products_and_blocks_review(fake):
    client,calls,options=fake
    options["invalid_stage"]=3
    t=start(client)
    assert t["status"]=="failed"
    assert [s["status"] for s in t["stages"]]==["completed","completed","failed","pending","pending","pending","pending"]
    assert client.post("/api/worlds/construction/"+t["task_id"]+"/review",json={}).status_code==409
    assert len(calls)==4
    assert [c["stage"] for c in t["budget"]["charges"]]==[1,2,3,3]


def test_v13_backup_migrates_without_losing_existing_session(fake,tmp_path):
    import sqlite3
    from app.database import create_database_backup, restore_database_backup
    from app.schemas import WorldDefinition,StoryTurn
    from app.repositories.sessions import create_session,get_session
    client,calls,_=fake
    world=WorldDefinition(id="legacy-world",title="旧存档",tagline="旧版",premise="旧版",setting="旧版",protagonist_name="甲",protagonist_role="旅人",opening_narration="开局",opening_line="你好")
    opening=StoryTurn(chapter="开局",narration="开局",speaker_name="甲",speaker_role="旅人",dialogue="你好")
    sid=create_session(world,opening)["session_id"]
    before=get_session(sid)["world_state"]
    legacy=tmp_path/"legacy-v13.sqlite"
    legacy.write_bytes(create_database_backup())
    with sqlite3.connect(legacy) as db:
        # Export the actual modified main file, not a stale image with a live WAL.
        db.execute("PRAGMA journal_mode=DELETE")
        db.execute("DROP TABLE wcs_tasks")
        db.execute("PRAGMA user_version=13")
    assert restore_database_backup(legacy.read_bytes())==1
    with get_connection() as db:
        assert db.execute("PRAGMA user_version").fetchone()[0]==15
        assert db.execute("SELECT COUNT(*) FROM wcs_tasks").fetchone()[0]==0
    assert get_session(sid)["world_state"]==before
    t=start(client)
    assert t["status"]=="completed" and len(calls)==7
    assert get_session(sid)["world_state"]==before


def test_backup_restores_completed_task_and_interrupts_live_reservation(fake):
    from app.database import create_database_backup,restore_database_backup
    client,calls,_=fake
    t=start(client)
    request=wcs.StartRequest(**req(id="b"*32))
    _,created,generation=wcs.start(request)
    assert created
    with get_connection() as db:
        live=wcs._load(db,request.task_id)
        live.status="running"
        live.stages[0]="running"
        live.charges.append(wcs.Charge(stage=1,model="synthetic",input_ceiling=100,output_ceiling=100,reserved=123))
        wcs._write(db,live)
    data=create_database_backup()
    assert restore_database_backup(data)==0
    assert wcs.get(t["task_id"])==t
    recovered=wcs.get(request.task_id)
    assert recovered["status"]=="interrupted"
    assert recovered["budget"]["charges"][0]["charged"]==123
    asyncio.run(wcs.run_pipeline(request.task_id,generation))
    assert wcs.get(request.task_id)==recovered and len(calls)==7
    draft=client.post("/api/worlds/construction/"+t["task_id"]+"/review",json={})
    assert draft.status_code==200,draft.text


def test_corrupt_task_backup_rejected_atomically(fake,tmp_path):
    import sqlite3
    from app.database import create_database_backup,restore_database_backup
    client,_,_=fake
    t=start(client)
    bad=tmp_path/"bad.sqlite"
    bad.write_bytes(create_database_backup())
    with sqlite3.connect(bad) as db:
        # Export the actual modified main file, not a stale image with a live WAL.
        db.execute("PRAGMA journal_mode=DELETE")
        raw=json.loads(db.execute("SELECT payload_json FROM wcs_tasks WHERE id=?",(t["task_id"],)).fetchone()[0])
        raw["digest"]="0"*64
        db.execute("UPDATE wcs_tasks SET payload_json=? WHERE id=?",(json.dumps(raw),t["task_id"]))
    with sqlite3.connect(bad) as check:
        assert json.loads(check.execute("SELECT payload_json FROM wcs_tasks").fetchone()[0])["digest"]=="0"*64
    with pytest.raises(ValueError):
        restore_database_backup(bad.read_bytes())
    assert wcs.get(t["task_id"])==t


def test_final_candidate_failure_never_marks_stage_seven_complete(fake,monkeypatch):
    from app.services import wcs_pipeline
    client,calls,_=fake
    def reject(task):
        raise ValueError("synthetic final consistency rejection")
    monkeypatch.setattr(wcs_pipeline,"candidate",reject)
    t=start(client)
    assert t["status"]=="failed"
    assert t["stages"][-1]["status"]=="failed"
    assert t["stages"][-1]["product"] is None
    assert len(calls)==8
    assert t["budget"]["charged_usd"]==0.0016
    assert client.post("/api/worlds/construction/"+t["task_id"]+"/review",json={}).status_code==409


def test_wcs_canonical_serialization_preserves_neutral_legacy_fields_but_binds_meaningful_values():
    from app.schemas import WorldDefinition, WorldLocation, ReviewedInitialRelation
    from app.domain.world_review import world_digest, stored_world_digest
    world=WorldDefinition(id="legacy",title="旧世界",tagline="旧版",premise="旧版",setting="旧版",
        protagonist_name="甲",protagonist_role="旅人",opening_narration="开始",opening_line="你好")
    world.world_bible.locations=[WorldLocation(id="hall",name="大厅",description="大厅")]
    original=world.model_dump(mode="json")
    assert not {"opening_location_id","opening_speaker_id","opening_present_ids","initial_relations"} & original.keys()
    assert not {"location_level","parent_location_id","connections"} & original["world_bible"]["locations"][0].keys()
    original_digest=world_digest(world)
    neutral=WorldDefinition.model_validate({**original,"opening_location_id":None,"opening_speaker_id":None,
        "opening_present_ids":[],"initial_relations":[]})
    assert world_digest(neutral)==original_digest
    assert stored_world_digest(world.model_dump_json())==original_digest
    world.world_bible.locations[0].location_level="region"
    assert world_digest(world)!=original_digest
    changed=world_digest(world)
    world.opening_location_id="hall"
    assert world_digest(world)!=changed
    changed=world_digest(world)
    world.initial_relations=[ReviewedInitialRelation(kind="player",source_id="hero",target_id="mentor",label="同伴")]
    assert world_digest(world)!=changed
    assert WorldDefinition.model_validate_json(world.model_dump_json())==world


@pytest.mark.parametrize("invalid_region",[False,True])
def test_uwe_construction_candidate_is_detached_and_requires_real_review(fake,invalid_region):
    from app.services import ame_market as ame
    from app.schemas import WorldDefinition,WorldState
    from app.services.state_transition import StateTransitionService as F3
    from app.repositories.sessions import get_session
    from test_oae_operations import primary
    client,calls,options=fake
    options.update(evolution=True,invalid_region=invalid_region)
    # The review workspace is process-global; use a distinct construction ID
    # rather than the default ID retained by prior WCS test drafts.
    t=start(client,req(id=("e" if invalid_region else "d")*32))
    assert t["status"]=="completed",t
    assert t["stages"][3]["product"]["entities"][0]["ref"]["kind"]==ame.KIND
    response=client.post("/api/worlds/construction/"+t["task_id"]+"/review",json={})
    assert response.status_code==200,response.text
    draft=response.json()
    proposals=draft["candidates"]["wcs_proposals"]
    review=proposals["world_evolution"]
    assert review["status"]==("needs_revision" if invalid_region else "pending_review")
    assert review["markets"][0]["cohorts"]==1
    assert review["markets"][0]["adaptive"] is True
    assert not any(e["ref"]["kind"]==ame.KIND for e in draft["world"]["world_bible"].get("entities",[]))
    world=draft["world"]
    world["world_bible"].setdefault("entities",[]).extend(proposals["entities"])
    did=draft["draft_id"]; revision=draft["revision"]["revision_id"]
    url=f"/api/worlds/review/{did}/edit"
    edit=client.post(url,json={"world":world,"expected_revision_id":revision})
    if invalid_region:
        assert edit.status_code==409,edit.text
        world["world_bible"]["entities"][-1]["components"][ame.CONFIG]["data"]["society"]["region_id"]="mount"
        edit=client.post(url,json={"world":world,"expected_revision_id":revision})
    assert edit.status_code==200,edit.text
    revised=edit.json()
    assert client.post(f"/api/worlds/review/{did}/confirm",json={"expected_revision_id":revision,"confirmed":True}).status_code==409
    with get_connection() as db:
        assert db.execute("SELECT COUNT(*) FROM game_sessions").fetchone()[0]==0
    confirm=client.post(f"/api/worlds/review/{did}/confirm",json={"expected_revision_id":revised["revision"]["revision_id"],"confirmed":True})
    assert confirm.status_code==200,confirm.text
    result=confirm.json()
    w=WorldDefinition.model_validate(result["world"])
    s=WorldState.model_validate(result["world_state"])
    from test_ame_market import pool
    assert pool(w,s).society.populations=={"residents":100}
    assert pool(w,s).last is None
    out=F3.apply_ame_market_periods(w,s,primary(w,s,15))
    assert pool(w,out).last.household_used==10
    assert pool(w,out).last.harvest==30
    assert len(calls)==7

def test_f10_intent_prompt_explicitly_distinguishes_no_source_from_player_intent():
    from app.schemas import WorldCompileRequest
    messages,manifest=wcs._intent_messages(WorldCompileRequest(prompt="玩家是县令，从县衙开始"))
    body=json.loads(messages[-1]["content"])
    assert not manifest.units
    assert body["source_input"]["units"]==[]
    assert body["schema"]["properties"]["extraction"]["properties"]["schema_version"]["const"]==1
    assert body["example"]["extraction"]=={"schema_version":1,"reports":[]}
    assert "不是原文证据" in messages[0]["content"]
    assert "不得输出额外字段" in messages[0]["content"]


def test_f10_truncated_completion_keeps_reported_usage_without_accepting_product(fake,monkeypatch):
    from app.services.completion_port import CompletionResponseError,parse_completion_response
    client,calls,_=fake
    with pytest.raises(CompletionResponseError) as caught:
        parse_completion_response({"choices":[{"finish_reason":"length","message":{"content":"partial"}}],
            "usage":{"prompt_tokens":80,"completion_tokens":8192}},"synthetic-wcs")
    assert caught.value.usage["completion_tokens"]==8192
    class Port:
        configured=True
        model="synthetic-wcs"
        async def complete(self,messages,*,max_tokens):
            calls.append((messages,max_tokens))
            assert max_tokens in {8192,16384}
            raise CompletionResponseError("truncated",model=self.model,usage={"prompt_tokens":80,"completion_tokens":max_tokens})
    monkeypatch.setattr(wcs,"OpenAICompatibleClient",Port)
    result=start(client)
    charge=result["budget"]["charges"][0]
    assert result["status"]=="failed"
    assert result["stages"][0]["product"] is None
    assert charge["source"]=="reported_usage" and charge["output_tokens"]==8192
    assert charge["output_ceiling"]==8192
    assert [limit for _,limit in calls]==[8192,16384]
    assert len(result["budget"]["charges"])==2
    assert result["budget"]["charges"][1]["source"]=="reported_usage"
    assert result["budget"]["charges"][1]["output_tokens"]==16384
    assert result["budget"]["reserved_usd"]==0
    assert result["budget"]["charged_usd"]>0


def test_f10_audit_sees_legacy_entity_collision_and_corrected_candidate():
    from app.services.wcs_pipeline import institution_candidate_issues
    products={"3":{"locations":[{"id":"port","name":"港口","description":"测试"}]},
              "4":{"factions":[{"id":"guild","name":"商会","goal":"经营"}],
                   "entities":[{"ref":{"kind":"faction","id":"guild"},"name":"重复商会"}]},
              "5":{"characters":[{"id":"hero","name":"玩家","role":"成员"}]}}
    assert any("legacy kind" in issue for issue in institution_candidate_issues(products))
    products["4"]["entities"]=[]
    assert not institution_candidate_issues(products)


def test_f10_review_rejects_invalid_selected_mechanics_without_silent_disable(fake):
    client,calls,_=fake
    t=start(client)
    draft=client.post("/api/worlds/construction/"+t["task_id"]+"/review",json={}).json()
    did=draft["draft_id"]
    revision=draft["revision"]["revision_id"]
    world=draft["world"]
    world["world_bible"]["mechanics"]["not_a_rule_field"]=True
    response=client.post("/api/worlds/review/"+did+"/edit",json={"expected_revision_id":revision,"world":world})
    assert response.status_code==409
    # Candidate remains detached; no save is created and no mutation accepted.
    with get_connection() as db:
        assert db.execute("SELECT COUNT(*) FROM game_sessions").fetchone()[0]==0
    assert client.post("/api/worlds/construction/"+t["task_id"]+"/review",json={}).json()["revision"]["revision_id"]==revision

def test_f10_candidate_diagnostics_identify_invalid_rule_keys():
    from app.services.wcs_pipeline import institution_candidate_issues
    products={"3":{"locations":[{"id":"room","name":"房间","description":"测试"}]},
              "4":{"mechanics":{"version":1,"unknown_extra":True}},
              "5":{"characters":[{"id":"hero","name":"玩家"}]}}
    assert any("unknown_extra" in issue and "extra_forbidden" in issue for issue in institution_candidate_issues(products))
    products["4"]["mechanics"]={"version":1,"attributes":{"energy":{"label":"精力","kind":"integer","default":50,"minimum":0,"maximum":100}},"actions":{"practice":{"label":"练习","minutes":15,"costs":[{"role":"actor","attribute":"energy","op":"add","value":-1}]}}}
    assert institution_candidate_issues(products)==["消耗型属性缺少恢复行动: energy"]
    from app.services.wcr_construction import recovery_candidates
    products["4"]["mechanics"], recovery = recovery_candidates(products["4"]["mechanics"])
    assert recovery and not institution_candidate_issues(products)

def test_f10_wcs_membership_candidates_complete_explicit_review_without_automatic_grant(fake):
    from app.services.oae_organization import CONFIG
    client,calls,options=fake
    options["organization"]=True
    # A fresh task identity prevents a pending workspace draft from another
    # isolated SQLite fixture being reused by this test.
    task=start(client,req(id="f10"+("9"*29)))
    assert task["status"]=="completed"
    assert CONFIG in task["stages"][3]["product"]["mechanics"]
    draft=client.post("/api/worlds/construction/"+task["task_id"]+"/review",json={}).json()
    proposals=draft["candidates"]["wcs_proposals"]
    assert not proposals["local_candidate_issues"]
    assert all(not c["faction_ids"] for c in draft["world"]["world_bible"]["characters"])
    world=draft["world"]
    world["world_bible"]["mechanics"].update(proposals["mechanics"])
    path="/api/worlds/review/"+draft["draft_id"]
    revision=draft["revision"]["revision_id"]
    payload={"world":world,"expected_revision_id":revision}
    assert client.post(path+"/edit",json=payload).status_code==409
    accepted={(e["source_id"],e["target_id"]) for e in proposals["relationships"]
        if e["source_kind"]=="character" and e["target_kind"]=="faction"
        and e["status"]=="pending_review" and e["relation_type"]=="成员"}
    assert accepted=={("hero","sect"),("mentor","sect")}
    for c in world["world_bible"]["characters"]:
        c["faction_ids"]=[fid for cid,fid in sorted(accepted) if cid==c["id"]]
    edited=client.post(path+"/edit",json=payload)
    assert edited.status_code==200,edited.text
    assert CONFIG in edited.json()["world"]["world_bible"]["mechanics"]
    result=client.post(path+"/confirm",json={"expected_revision_id":edited.json()["revision"]["revision_id"],"confirmed":True})
    assert result.status_code==200,result.text
    assert set(result.json()["world_state"]["faction_states"][0]["member_character_ids"])=={"hero","mentor"}
    assert len(calls)==7

def test_f10_opening_rule_probe_reuses_real_action_gate():
    from app.services.wcs_pipeline import prospective_rule_preview
    products={"3":{"locations":[{"id":"room","name":"房间","description":"测试"}]},
        "4":{"mechanics":{"version":1,"attributes":{"energy":{"kind":"integer","label":"精力","default":50,"minimum":0,"maximum":100}},
            "actions":{"blocked":{"label":"耗尽精力","minutes":15,"conditions":[{"role":"actor","attribute":"energy","op":"gte","value":99}],
                "costs":[{"role":"actor","attribute":"energy","op":"add","value":-1}]}}}},
        "5":{"characters":[{"id":"hero","name":"玩家"}]}}
    before=json.dumps(products,ensure_ascii=False,sort_keys=True)
    assert prospective_rule_preview(products)["status"]=="no_initial_action"
    assert json.dumps(products,ensure_ascii=False,sort_keys=True)==before
    products["4"]["mechanics"]["actions"]["work"]={"label":"处理文书","minutes":15,
        "costs":[{"role":"actor","attribute":"energy","op":"add","value":-1}]}
    got=prospective_rule_preview(products)
    assert got["status"]=="available" and got["count"]==1 and got["ids"]==["work"]
    assert got["bindings"][0]["consumer_id"]=="f2.rule_package_action_handler"
    # An eligible rule outside the initial 16-definition page is still playable.
    actions=products["4"]["mechanics"]["actions"]
    blocked=actions.pop("blocked")
    actions.update({f"blocked_{i:02d}":blocked for i in range(16)})
    assert prospective_rule_preview(products)["ids"]==["work"]


def test_wcr_pure_prompt_repair_reserves_and_settles_each_call(fake,monkeypatch):
    client,calls,_=fake
    original=wcs.OpenAICompatibleClient
    attempts=[]
    class Port(original):
        async def complete(self,messages,*,max_tokens):
            attempts.append(max_tokens)
            if len(attempts)==1:
                return SimpleNamespace(content="not valid JSON",usage={"prompt_tokens":120,"completion_tokens":40},model=self.model)
            return await super().complete(messages,max_tokens=max_tokens)
    monkeypatch.setattr(wcs,"OpenAICompatibleClient",Port)
    t=start(client)
    assert t["status"]=="completed",t["error"]
    assert attempts==[8192,16384,*wcs.STAGE_OUTPUT_TOKENS[1:]]
    assert len(t["budget"]["charges"])==8
    assert all(c["source"]=="reported_usage" for c in t["budget"]["charges"])
    assert t["budget"]["charged_usd"]==0.0016
    assert t["budget"]["reserved_usd"]==0
    assert any(e["kind"]=="repair_retry" for e in t["events"])
    assert start(client)==t


def test_wcr_opening_capital_review_handoff_is_detached_until_confirmed(fake):
    client,calls,options=fake
    options["opening_accounts"]=True
    t=start(client,req(id="c"*32))
    assert t["status"]=="completed",t["error"]
    draft=client.post("/api/worlds/construction/"+t["task_id"]+"/review",json={}).json()
    candidates=draft["candidates"]["wcs_proposals"]
    assert candidates["initial_accounts_status"]=="pending_review"
    assert "initial_accounts" not in draft["world"]
    assert "money" not in draft["world"]["world_bible"]["mechanics"].get("attributes",{})
    world=draft["world"]
    world["world_bible"]["mechanics"]=candidates["mechanics"]
    from scripts.f10_real_player import select_wcs_initial_accounts
    from copy import deepcopy
    blocked=deepcopy(world)
    assert select_wcs_initial_accounts(blocked,{**candidates,"initial_accounts_status":"needs_revision"})==0
    assert "initial_accounts" not in blocked
    assert select_wcs_initial_accounts(world,candidates)==2
    assert [row["value"] for row in world["initial_accounts"]]==[5000,20000]
    p="/api/worlds/review/"+draft["draft_id"]
    revision=draft["revision"]["revision_id"]
    edited=client.post(p+"/edit",json={"world":world,"expected_revision_id":revision})
    assert edited.status_code==200,edited.text
    confirmed=client.post(p+"/confirm",json={"expected_revision_id":edited.json()["revision"]["revision_id"],"confirmed":True})
    assert confirmed.status_code==200,confirmed.text
    values=confirmed.json()["world_state"]["entity_attributes"]
    assert values["character:hero"]["money"]==5000
    assert values["character:mentor"]["money"]==0
    assert values["faction:sect"]["money"]==20000
    assert len(calls)==7



def test_w3_identifies_unmapped_and_unconfigured_required_play(fake):
    client,calls,options=fake
    options["requirements"]=[
        {"description":"核心玩法：迁移意识","capability":None,"required":True},
        {"description":"开办区域商品交易","capability":"market","required":True},
    ]
    task=start(client)
    assert task["status"]=="completed"
    result=client.post("/api/worlds/construction/"+task["task_id"]+"/review",json={})
    assert result.status_code==200,result.text
    proposals=result.json()["candidates"]["wcs_proposals"]
    requirements=proposals["gameplay_requirements"]
    assert [row["status"] for row in requirements]==["unmapped","missing"]
    assert all(row["required"] and not row["execution_verified"] for row in requirements)
    stage4=json.loads(calls[3][0][1]["content"])
    assert "market" in stage4["requested_capabilities"]
    stage6=json.loads(calls[5][0][1]["content"])
    assert any("迁移意识" in issue for issue in stage6["local_candidate_issues"])
    draft=result.json()
    revision=draft["revision"]["revision_id"]
    edited=client.post("/api/worlds/review/"+draft["draft_id"]+"/edit",
                       json={"world":draft["world"],"expected_revision_id":revision})
    assert edited.status_code==200,edited.text
    report=edited.json()["candidates"]
    assert report.get("wcs_proposals") is None
    assert report["wcs_readiness"]["gameplay_requirements"]==requirements
    assert report["wcs_readiness"]["opening_rule_preview"]["count"]==0
    assert len(calls)==7


def test_w3_stage_dependency_chain_covers_legacy_and_modified_prefix(fake):
    client,calls,_=fake
    task=start(client)
    with get_connection() as db:
        stored=wcs._load(db,task["task_id"])
        raw=stored.model_dump(mode="json")
        assert len(raw["stage_fingerprints"])==7
        assert raw["stage_fingerprints"]==wcs._stage_fingerprints(raw["digest"],raw["products"])
        # A valid-shaped but substituted prefix may change the meaning of
        # later stages and must not be reused as verified.
        original=raw["products"]["2"]["title"]
        raw["products"]["2"]["title"]="另一世界"
        with pytest.raises(ValueError,match="dependency fingerprint mismatch"):
            wcs._decode(json.dumps(raw))
        db.execute("UPDATE wcs_tasks SET payload_json=? WHERE id=?", (json.dumps(raw),task["task_id"]))
    root="/api/worlds/construction/"+task["task_id"]
    assert client.get(root).status_code==409
    assert client.post(root+"/resume",json={}).status_code==409
    with get_connection() as db:
        # Old tasks had no fingerprint. Keep their existing validation and
        # populate the chain on the next legitimate write.
        raw["products"]["2"]["title"]=original
        raw.pop("stage_fingerprints")
        legacy=wcs._decode(json.dumps(raw))
        assert legacy.stage_fingerprints is None
        wcs._write(db,legacy)
        assert wcs._load(db,task["task_id"]).stage_fingerprints is not None
    assert len(calls)==7


def test_f10_accounts_replace_only_matching_explicit_reviewed_row():
    from scripts.f10_real_player import select_wcs_initial_accounts
    target={"entity_kind":"character","entity_id":"hero","attribute_id":"money","value":10}
    sibling={"entity_kind":"faction","entity_id":"sect","attribute_id":"money","value":15}
    replacement={**target,"value":25}
    world={"initial_accounts":[target,sibling]}
    assert select_wcs_initial_accounts(world,{"initial_accounts_status":"pending_review",
                                               "initial_accounts":[replacement]})==1
    assert world["initial_accounts"]==[sibling,replacement]
    assert target["value"]==10


def test_optional_unavailable_capability_remains_visible_without_blocking_opening(fake):
    client, _, options = fake
    options["requirements"] = [{"description":"可选市场", "capability":"market", "required":False}]
    task = start(client)
    draft = client.post("/api/worlds/construction/"+task["task_id"]+"/review", json={}).json()
    proposals = draft["candidates"]["wcs_proposals"]
    assert proposals["gameplay_requirements"][0]["status"] == "missing"
    assert not any("market" in issue for issue in proposals["local_candidate_issues"])


def test_people_and_audit_receive_same_pending_office_ids(fake):
    client, calls, options = fake
    options["organization"] = True
    assert start(client)["status"] == "completed"
    for stage in (5, 6):
        payload = json.loads(calls[stage-1][0][1]["content"])
        assert sorted((r["character_id"], r["faction_id"], r["office_id"])
                      for r in payload["office_references"]) == [
                          ("hero", "sect", "manager"), ("mentor", "sect", "manager")]
        assert "character" not in payload["identity_catalogue"] or stage == 6


def test_ordinary_requirement_rechecks_validated_action_after_edit():
    from app.services.wcr_construction import requirement_coverage
    from app.services.wcs_tasks import GameplayRequirement
    from test_structured_actions import world_fixture, RULE
    world = world_fixture()
    row = GameplayRequirement(description="使用补给", required=True, capability=None, action_id=RULE)
    def check():
        return requirement_coverage({"requirements":[row.model_dump()]}, world)[1][0]
    assert check()["status"] == "candidate_present"
    assert not check()["execution_verified"]
    world.world_bible.mechanics["actions"][RULE]["costs"] = []
    assert check()["status"] == "missing"
    del world.world_bible.mechanics["actions"][RULE]
    assert check()["status"] == "missing"
    with pytest.raises(ValueError):
        GameplayRequirement(description="创建组织", required=True, capability="organization", action_id=RULE)


def test_ordinary_requirement_survives_review_then_invalidates_on_removal(fake, monkeypatch):
    client, calls, options = fake
    options["requirements"] = [
        {"description":"打坐", "capability":None, "action_id":"meditate", "required":True}]
    class Port(wcs.OpenAICompatibleClient):
        async def complete(self, messages, *, max_tokens):
            answer = await super().complete(messages, max_tokens=max_tokens)
            raw = json.loads(answer.content)
            if "factions" in raw:
                raw.update(mechanics={}, design={
                    "attributes":{"skill":{"label":"修为","kind":"integer","default":0,"minimum":0,"maximum":10}},
                    "actions":{"meditate":{"label":"打坐","minutes":10,"gains":{"skill":1}},
                               "learn":{"label":"读书","minutes":10,"gains":{"skill":1}}}})
            answer.content = json.dumps(raw)
            return answer
    monkeypatch.setattr(wcs, "OpenAICompatibleClient", Port)
    task = start(client)
    assert task["status"] == "completed"
    draft = client.post("/api/worlds/construction/"+task["task_id"]+"/review", json={}).json()
    proposals = draft["candidates"]["wcs_proposals"]
    assert not proposals["local_candidate_issues"]
    world = draft["world"]
    world["world_bible"]["mechanics"].update(proposals["mechanics"])
    for expected in ("candidate_present", "missing"):
        if expected == "missing":
            del world["world_bible"]["mechanics"]["actions"]["meditate"]
        edited = client.post("/api/worlds/review/"+draft["draft_id"]+"/edit",
            json={"world":world, "expected_revision_id":draft["revision"]["revision_id"]})
        assert edited.status_code == 200
        draft = edited.json()
        row = draft["candidates"]["wcs_readiness"]["gameplay_requirements"][0]
        assert row["action_id"] == "meditate" and row["status"] == expected
    assert len(calls) == 7


def test_reference_hints_reach_only_the_failed_stage(fake, monkeypatch):
    client, calls, _ = fake
    class Port(wcs.OpenAICompatibleClient):
        async def complete(self, messages, *, max_tokens):
            answer = await super().complete(messages, max_tokens=max_tokens)
            raw = json.loads(answer.content)
            if "player_id" in raw and len(calls) == 7:
                raw["present_ids"] = ["hero", "private-invalid-id"]
                answer.content = json.dumps(raw)
            return answer
    monkeypatch.setattr(wcs, "OpenAICompatibleClient", Port)
    assert start(client)["status"] == "completed"
    assert len(calls) == 8
    assert "present_ids:include_existing_player" in calls[7][0][0]["content"]
    assert "private-invalid-id" not in str(calls[7])
    assert wcs._error_paths(ValueError("private-invalid-id")) == []


def test_terminal_tasks_release_capacity_without_reusing_paid_identity(fake, monkeypatch):
    client, calls, _ = fake
    monkeypatch.setattr(wcs, "MAX_TASKS", 2)
    base = "/api/worlds/construction"
    a, b, c, d = (req(n * 32) for n in "abcd")
    a_saved, _b_saved = start(client, a), start(client, b)
    assert len(calls) == 14
    assert client.post(base, json=c).status_code == 409
    discarded = client.post(base + "/" + a["task_id"] + "/discard").json()
    assert discarded["status"] == "discarded"
    assert discarded["budget"] == a_saved["budget"]

    c_saved = start(client, c)
    assert c_saved["status"] == "completed" and len(calls) == 21
    reviewed = client.post(base + "/" + c["task_id"] + "/review").json()
    confirm = client.post("/api/worlds/review/" + reviewed["draft_id"] + "/confirm", json={
        "expected_revision_id": reviewed["revision"]["revision_id"], "confirmed": True,
    })
    assert confirm.status_code == 200, confirm.text
    c_final = client.get(base + "/" + c["task_id"]).json()
    assert c_final["status"] == "confirmed" and c_final["budget"] == c_saved["budget"]

    assert start(client, d)["status"] == "completed" and len(calls) == 28
    backup = client.get("/api/system/backup")
    assert backup.status_code == 200
    assert client.post("/api/system/restore", content=backup.content).status_code == 200
    assert start(client, a) == discarded
    assert start(client, c) == c_final
    assert client.post(base, json={**c, "prompt": "不同的构筑"}).status_code == 409
    assert client.post(base + "/" + a["task_id"] + "/resume").status_code == 409
    assert len(calls) == 28
    with get_connection() as db:
        assert db.execute("SELECT COUNT(*) FROM wcs_tasks").fetchone()[0] == 4
        assert db.execute("PRAGMA user_version").fetchone()[0] == 15
        for body in (a, c):
            record = wcs._load(db, body["task_id"])
            assert record.request is None and not record.products and record.charges
