"""Actual HTTP/FastAPI and temporary SQLite, canned transport only."""
import json
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app.database import invalidate_database_generation
from app.main import app
from app.services import llm_client
from test_wcs_tasks import fake as historical_fixture, start as start_historical
from app.services.model_attempts import recent_attempts


@pytest.fixture
def offline(tmp_path,monkeypatch):
    for key,s in {
        "EDEN_DATABASE_PATH":str(tmp_path/"assistant.sqlite"),
        "LLM_API_KEY":"synthetic-only","LLM_BASE_URL":"http://offline.invalid",
        "LLM_MODEL":"deepseek/deepseek-v4.1-flash","EDEN_PRIMARY_INPUT_USD_PER_MILLION":"0.3",
        "EDEN_PRIMARY_OUTPUT_USD_PER_MILLION":"1.2","EDEN_BUDGET_ENABLED":"true",
        "EDEN_SESSION_BUDGET_USD":"0.50","JEV_ENABLED":"false",
    }.items():
        monkeypatch.setenv(key,s)
    monkeypatch.delenv("JEV_API_KEY",raising=False)
    invalidate_database_generation()
    model_calls=[]
    queued=[]
    real_httpx=llm_client.httpx

    class Port:
        def __init__(self,*_,**__):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self,*_):
            pass

        async def post(self,url,*,headers,json):
            assert url=="http://offline.invalid/chat/completions"
            model_calls.append(json)
            content=queued.pop(0)
            payload={"model":json["model"],"choices":[{"message":{"content":content},"finish_reason":"stop"}],
                     "usage":{"prompt_tokens":500,"completion_tokens":70,"total_tokens":570}}
            return SimpleNamespace(json=lambda:payload,raise_for_status=lambda:None)

    monkeypatch.setattr(llm_client,"httpx",SimpleNamespace(AsyncClient=Port,Timeout=real_httpx.Timeout))
    with TestClient(app) as client:
        yield client,model_calls,queued


def preview(client,**data):
    response=client.post("/api/worlds/blueprint",json={"prompt":"小档房查账",**data})
    assert response.status_code==200,response.text
    return response.json()


def review_path(draft):
    return "/api/worlds/review/"+draft["draft_id"]


def confirm(client,draft):
    return client.post(review_path(draft)+"/confirm",json={
        "expected_revision_id":draft["revision"]["revision_id"],"confirmed":True})


def make_game(client):
    draft=preview(client)
    response=confirm(client,draft)
    assert response.status_code==200,response.text
    return "/api/sessions/"+response.json()["session_id"],response.headers["X-Eden-View-Revision"]


def test_legacy_start_and_resume_retired_and_ordinary_play_uses_no_assistant(offline):
    client,calls,_=offline
    t="a"*32
    assert client.post("/api/worlds/construction",json={"task_id":t,"prompt":"旧世界"}).status_code==410
    assert client.post(f"/api/worlds/construction/{t}/resume",json={}).status_code==410
    assert client.get(f"/api/worlds/construction/{t}").status_code==404
    d=preview(client)
    assert client.post("/api/worlds/review/compile",json={"prompt":"尝试走旧接口",
        "draft_id":d["draft_id"],"expected_revision_id":d["revision"]["revision_id"]}).status_code==409
    refreshed=preview(client,prompt="新的设定",draft_id=d["draft_id"],expected_revision_id=d["revision"]["revision_id"])
    assert refreshed["revision"]["number"]==2 and refreshed["draft_id"]==d["draft_id"]
    assert confirm(client,d).status_code==409
    saved=confirm(client,refreshed)
    assert saved.status_code==200,saved.text
    sid=saved.json()["session_id"]
    path="/api/sessions/"+sid
    opt=next(item for item in client.get(path+"/action-options").json()["options"] if item["selection"]["action_id"]=="inspect")
    action=client.post(path+"/turns",json={"structured_action":opt["selection"],"request_id":"normal-play"})
    assert action.status_code==200,action.text
    after=client.get(path).json()
    assert after["turn_count"]==1 and after["world_state"]["entity_attributes"]["character:player"]["progress"]==1
    assert not calls and not recent_attempts("saved",sid)


def test_schedule_first_minute_false_green_and_versioned_draft_patch_undo(offline):
    client,calls,responses=offline
    draft=preview(client,meeting_required=True,weekdays=[1,2,3,4,5,6])
    read=draft["candidates"]["wcs_readiness"]
    assert [x["available"] for x in read["meeting_checks"]]==[True,False,False]
    rejected=confirm(client,draft)
    assert rejected.status_code==409 and client.get("/api/sessions").json()["sessions"]==[]
    path=review_path(draft)+"/assistant"
    rid=draft["revision"]["revision_id"]
    no={"text":"把首日加入日程","max_cost_usd":"0","request_id":"d"*24,"expected_revision_id":rid}
    assert client.post(path,json=no).status_code==409 and not calls
    responses.append(json.dumps({"reply":"首日补班","patch":{"weekdays":[0,1,2,3,4,5]}}))
    body={**no,"max_cost_usd":"0.02"}
    quote=client.post(path,json=body)
    assert quote.status_code==200,quote.text
    assert client.post(path,json=body).status_code==409 and len(calls)==1
    offer=quote.json()["offer"]
    edit={"offer":offer,"accepted":False,"expected_revision_id":rid}
    assert client.post(path+"/apply",json=edit).status_code==409
    revision=client.post(path+"/apply",json={**edit,"accepted":True})
    assert revision.status_code==200,revision.text
    newer=revision.json()
    assert newer["revision"]["number"]==2
    assert all(x["available"] for x in newer["candidates"]["wcs_readiness"]["meeting_checks"])
    assert confirm(client,draft).status_code==409
    assert client.post(path+"/apply",json={**edit,"accepted":True}).status_code==409
    undone=client.post(path+"/undo",json={"expected_revision_id":newer["revision"]["revision_id"]})
    assert undone.status_code==200,undone.text
    assert undone.json()["candidates"]["wcs_readiness"]["status"]=="needs_edit"
    assert len(calls)==1 and client.get("/api/sessions").json()["sessions"]==[]


@pytest.mark.parametrize("selection",[{"option":"move_1"},{"destination_key":"archive"}])
def test_saved_help_real_move_observe_approve_readback_and_no_replay(offline,selection):
    client,calls,responses=offline
    path,rev=make_game(client)
    sid=path.rsplit("/",1)[-1]
    # These are synthetic outputs, not the provider's earlier unreleased JSON.
    # Either an exact option or the corresponding target may identify the card.
    responses.append(json.dumps({"category":"conditions","reply":"案牍房可直接前往。",
                                 "proposal_intent":"confirm_move",**selection}))
    args={"text":"我想现在去案牍房，但找不到移动入口。如果当前可以去，就请给出可以确认的移动建议，先不要替我执行。",
          "request_id":"read-help-"+("a"*20),
          "expected_view_revision":rev,"max_cost_usd":"0.02"}
    initial=client.get(path).json()
    asked=client.post(path+"/assistant",json=args)
    assert asked.status_code==200,asked.text
    offer=asked.json()["offer"]
    assert asked.json()["category"]=="conditions" and asked.json()["proposal_status"]=="offered"
    assert "‘先别执行’不等于‘不要待确认按钮’" in calls[0]["messages"][0]["content"]
    assert offer["label"]=="案牍房"
    assert client.get(path).json()==initial
    assert len(calls)==1 and recent_attempts("saved",sid)[0]["game_outcome"]=="read_only"
    execute={"offer":offer["token"],"accepted":False,"expected_view_revision":rev}
    assert client.post(path+"/assistant/execute",json=execute).status_code==409
    assert client.get(path).json()==initial
    execute["accepted"]=True
    moved=client.post(path+"/assistant/execute",json=execute)
    assert moved.status_code==200,moved.text
    assert moved.json()=={"status":"committed","turn":1,"location":"案牍房","receipt":"turn-1-ui-action-1"}
    again=client.get(path).json()
    assert again["world_state"]["minute_of_day"]-initial["world_state"]["minute_of_day"]==45
    assert again["world_state"]["current_location_id"]=="archive"
    assert client.post(path+"/assistant/execute",json=execute).status_code==409
    assert client.get(path).json()==again and len(calls)==1


def test_help_forbidden_model_stale_limits_and_nonexistent_action(offline,monkeypatch):
    client,calls,responses=offline
    path,rev=make_game(client)
    initial=client.get(path).json()
    args={"text":"修代码、给我钱","request_id":"read-help-"+("a"*20),"expected_view_revision":rev,
          "max_cost_usd":"0.02"}
    assert client.post(path+"/assistant",json={**args,"max_cost_usd":"0.00001"}).status_code==409
    assert client.post(path+"/assistant",json={**args,"expected_view_revision":"old"}).status_code==409
    with monkeypatch.context() as m:
        m.setenv("LLM_MODEL","unapproved-model")
        assert client.post(path+"/assistant",json=args).status_code==409 and not calls
    responses.append(json.dumps({"category":"fix","reply":"未核实",
                                 "proposal_intent":"confirm_move","option":"move_99","destination_key":"archive"}))
    reply=client.post(path+"/assistant",json=args)
    assert reply.status_code==200 and reply.json()["category"]=="unknown" and reply.json()["offer"] is None
    assert client.get(path).json()==initial and len(calls)==1


@pytest.mark.parametrize(("intent","selection","asked_text","status"),[
    ("observe",{"option":"move_1"},"现在能到案牍房吗？只查看，不要按钮。","not_requested"),
    (None,{"option":"move_1"},"先看看附近有什么。","not_requested"),
    ("confirm_move",{},"如果能到案牍房，请给我确认按钮，不替我执行。","unavailable"),
    ("confirm_move",{"destination_key":"missing"},"给我去未配置地点的确认按钮。","unavailable"),
    ("confirm_move",{"option":"move_0","destination_key":"archive"},"给我去案牍房的确认按钮。","unavailable"),
])
def test_saved_help_no_grounded_explicit_proposal_never_moves(offline,intent,selection,asked_text,status):
    client,calls,responses=offline
    path,rev=make_game(client)
    before=client.get(path).json()
    model={"category":"conditions","reply":"查找移动路径。",**selection}
    if intent is not None:
        model["proposal_intent"]=intent
    responses.append(json.dumps(model))
    result=client.post(path+"/assistant",json={
        "text":asked_text,"request_id":"grounded-help-"+("b"*20),
        "expected_view_revision":rev,"max_cost_usd":"0.02",
    })
    assert result.status_code==200,result.text
    payload=result.json()
    assert payload["category"]=="conditions" and payload["proposal_status"]==status
    assert payload["offer"] is None and len(calls)==1
    assert client.get(path).json()==before


def test_historical_terminal_task_read_review_confirm_retained(historical_fixture,monkeypatch):
    client,calls,_=historical_fixture
    from app.main import _legacy_construction_allowed
    task=start_historical(client)
    assert len(calls)==7
    monkeypatch.delitem(app.dependency_overrides,_legacy_construction_allowed)
    sid=task["task_id"]
    assert client.post(f"/api/worlds/construction/{sid}/resume",json={}).status_code==410
    assert client.get(f"/api/worlds/construction/{sid}").json()["status"]=="completed"
    draft=client.post(f"/api/worlds/construction/{sid}/review",json={})
    assert draft.status_code==200,draft.text
    saved=confirm(client,draft.json())
    assert saved.status_code==200,saved.text
    assert client.get(f"/api/worlds/construction/{sid}").json()["status"]=="confirmed"
    assert len(calls)==7
