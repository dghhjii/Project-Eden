"""WCS01 real local HTTP/SQLite task protocol, synthetic model port only."""
import asyncio
import json
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.database import get_connection, invalidate_database_generation
from app.services import wcs_tasks as wcs


@pytest.fixture
def fake(tmp_path,monkeypatch):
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
            if options["bad"]:
                body["extraction"]["reports"]=[{"unit_index":0,"section_index":0,"unit_start":0,"unit_end":1,
                    "candidates":[{"kind":"character","char_start":0,"char_end":1,"mention":"假"}]}]
            return SimpleNamespace(content=json.dumps(body,ensure_ascii=False),usage=options["usage"],model=self.model)
    monkeypatch.setattr(wcs,"OpenAICompatibleClient",Port)
    with TestClient(app) as client:
        yield client,calls,options


def req(id="a"*32,prompt="从宗门外门弟子开始"):
    return {"task_id":id,"prompt":prompt}


def start(client,body=None):
    r=client.post("/api/worlds/construction",json=body or req())
    assert r.status_code==200,r.text
    return client.get("/api/worlds/construction/"+r.json()["task_id"]).json()


def test_stage_one_real_persisted_task_and_repeated_start(fake):
    client,calls,_=fake
    t=start(client)
    assert t["status"]=="stage_ready"
    assert t["stages"][0]["status"]=="completed"
    assert t["stages"][0]["product"]["protagonist"]=="外门弟子"
    assert t["stages"][0]["product"]["evidence"]["completeness"]=="no_source"
    assert [s["status"] for s in t["stages"][1:]]==["pending"]*6
    assert t["budget"]["charged_usd"]==0.0002
    assert t["budget"]["reserved_usd"]==0
    assert len(calls)==1
    assert start(client)==t
    assert len(calls)==1
    assert client.post("/api/worlds/construction",json=req(prompt="不同世界")).status_code==409
    assert [e["kind"] for e in t["events"]]==["created","reserved","started","settled","completed"]
    with get_connection() as db:
        assert db.execute("SELECT COUNT(*) FROM game_sessions").fetchone()[0]==0
        assert db.execute("PRAGMA user_version").fetchone()[0]==14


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
    assert len(calls)==1
    with get_connection() as db:
        task=wcs._load(db,t["task_id"])
        assert task.request is None and not task.products
