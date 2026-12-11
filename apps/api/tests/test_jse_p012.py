"""P0–P2 regressions; local fake ports only, real native validators."""
import asyncio
from copy import deepcopy
from types import SimpleNamespace
import pytest

from app.services import urc_selection as urc
from app.services.urc_binding import target_binding,permitted
from app.services.urc_catalogue import choice_records
from app.services.structured_actions import semantic_intent_options
from app.services import decision_router as router
from test_urc03 import reviewed
from test_wcs_tasks import fake
from test_jse01_02 import IntentPort,select
from test_wcs_r12 import design

def task_for(prompt, *, same_name=False):
    d=design()
    o=d["organizations"][0]
    o["governance"]={}
    other=deepcopy(o)
    other.update(faction_id="org_other",members={},opportunities={})
    d["organizations"].append(other)
    factions=[{"id":"org_sect","name":"天河机构","goal":"发展"},
              {"id":"org_other","name":"天河机构" if same_name else "天河机构二部","goal":"发展"}]
    return SimpleNamespace(request=SimpleNamespace(prompt=prompt),products={
        "1":{"intent":prompt,"genre":"现代","constraints":[],"protagonist":"玩家"},
        "4":{"design":d,"factions":factions}})

@pytest.mark.parametrize("prompt,expected",[
    ("仅适用于天河机构二部：个人选票保密。","org_other"),
    ("针对天河机构：采用秘密投票。","org_sect"),
    ("针对未登记的第三方：采用秘密投票。",None),
    ("两家机构都要保密投票",None),
    ("天河机构和天河机构二部分别调整制度",None),
])
def test_p0_unique_target_binding(prompt,expected):
    b=target_binding(task_for(prompt))
    assert [k for k in ("org_sect","org_other") if permitted(b,"organizations",k)]==([expected] if expected else [])

def test_p0_duplicate_name_refused():
    b=target_binding(task_for("针对天河机构：保密投票",same_name=True))
    assert not permitted(b,"organizations","org_sect")
    assert not permitted(b,"organizations","org_other")

def field_answer(mapping,field,target,value,confidence=.99):
    for key,row in mapping.items():
        if "group_options" in row:
            for option,rec in row["group_options"].items():
                if (rec["template_id"],rec["target_id"],rec["option_id"])==(field,target,value):
                    return {key:{"type":"choice","choice":option,"confidence":confidence}}
        elif (row["template_id"],row["target_id"])==(field,target):
            return {key:{"type":"choice","choice":value,"confidence":confidence}}
    raise AssertionError("missing choice")

@pytest.mark.parametrize("scope",["org_sect","org_other"])
def test_p0_admission_repeats_binding_even_for_confident_wrong_target(monkeypatch,scope):
    monkeypatch.setenv("EDEN_RUNTIME_MODE","jev")
    task=task_for("仅适用于天河机构二部：个人选票保密。")
    offered=[r for r in choice_records(task.products["4"]["design"]) if r["template_id"]=="organization.ballot_visibility" and r["target_id"]==scope]
    monkeypatch.setattr(urc,"choice_records",lambda *a,**k:offered)
    batch,mapping=urc.template_batch(task)
    answers=field_answer(mapping,"organization.ballot_visibility",scope,"secret")
    out,_=urc.admit(task,"urc_templates",batch,mapping,answers)
    assert out["design"].get("template_selections",[])==([] if scope=="org_sect" else [
        {"template_id":"organization.ballot_visibility","target_id":scope,"option_id":"secret"}])

def test_p1_confusable_governance_and_visibility_one_choice(monkeypatch):
    monkeypatch.setenv("EDEN_RUNTIME_MODE","jev")
    task=task_for("仅适用于天河机构：实行记名公开表决。")
    fields={"organization.governance_mode","organization.ballot_visibility"}
    offered=[r for r in choice_records(task.products["4"]["design"]) if r["template_id"] in fields and r["target_id"]=="org_sect"]
    assert len(offered)==2
    monkeypatch.setattr(urc,"choice_records",lambda *a,**k:offered)
    batch,mapping=urc.template_batch(task)
    assert len(batch.questions)==1
    answer=field_answer(mapping,"organization.ballot_visibility","org_sect","open")
    out,report=urc.admit(task,"urc_templates",batch,mapping,answer)
    assert out["design"]["template_selections"]==[{"template_id":"organization.ballot_visibility","target_id":"org_sect","option_id":"open"}]

def test_p1_medium_confidence_detached_review_and_final_audit(monkeypatch):
    monkeypatch.setenv("EDEN_RUNTIME_MODE","jev")
    task=task_for("仅适用于天河机构：个人选票公开。")
    before=deepcopy(task.products)
    offered=[r for r in choice_records(task.products["4"]["design"]) if r["template_id"]=="organization.ballot_visibility" and r["target_id"]=="org_sect"]
    with monkeypatch.context() as m:
        m.setattr(urc,"choice_records",lambda *a,**k:offered)
        batch,mapping=urc.template_batch(task)
    answer=field_answer(mapping,"organization.ballot_visibility","org_sect","open",.72)
    out,report=urc.admit(task,"urc_templates",batch,mapping,answer)
    assert out==before["4"] and task.products==before
    assert report["rows"][0]["status"]=="review_required"
    task.urc_decisions=[report]
    alternatives=urc.review_alternatives(task)
    assert len(alternatives)==1
    alt=alternatives[0]
    assert alt["option_id"]=="open" and alt["target_id"]=="org_sect" and alt["mechanics"]
    assert task.products==before
    task.products["4"]["design"]["organizations"][0]["governance"]["secret_ballot"]=True
    assert urc.review_alternatives(task)==[]

@pytest.mark.parametrize("text",["辨别手头的物品","识别手中材料","我想鉴别手头物品","我想先磨炼自己的本领",
    "检验手头器物是否达标","查看河道工程状况"])
def test_p2_recovered_lexical_forms(reviewed,monkeypatch,text):
    monkeypatch.setenv("EDEN_RUNTIME_MODE","jev")
    req=reviewed.model_copy(update={"player_action":text})
    assert semantic_intent_options(req)

@pytest.mark.parametrize("text",["我不想辨别手头物品","别磨炼本领","如果有空再辨别物品","我想先休整再磨炼本领",
    "查看技能","我想查看技能状态","我想查看精力余额","是否需要练习","我想辨别周长老的物品"])
def test_p2_keeps_negative_scope_and_query_fences(reviewed,monkeypatch,text):
    monkeypatch.setenv("EDEN_RUNTIME_MODE","jev")
    assert not semantic_intent_options(reviewed.model_copy(update={"player_action":text}))

def test_p2_cautious_phrase_cannot_auto_execute(reviewed,monkeypatch):
    monkeypatch.setenv("EDEN_RUNTIME_MODE","jev")
    req=reviewed.model_copy(update={"player_action":"我想先磨炼自己的本领"})
    route=select(req,IntentPort(),monkeypatch)
    assert route.mode!="local" and len(route.semantic_confirmation)==1

def test_p2_exact_duration_native_preflight(reviewed,monkeypatch):
    from app.services.native_intent import resolve_exact_reviewed_duration
    monkeypatch.setenv("EDEN_RUNTIME_MODE","jev")
    assert resolve_exact_reviewed_duration(reviewed.world,reviewed.world_state,"研习技艺5分钟")=="研习技艺"
    assert resolve_exact_reviewed_duration(reviewed.world,reviewed.world_state,"研习技艺6分钟") is None
    assert resolve_exact_reviewed_duration(reviewed.world,reviewed.world_state,"我不想研习技艺5分钟") is None


def test_p1_review_choice_reaches_actual_http_revision_and_native_market(fake,monkeypatch):
    from test_wcs_tasks import start
    from test_urc02 import ports
    from app.services import wcs_tasks as wcs,ame_market
    from app.repositories.sessions import get_session
    # Explicit independent runtime with a synthetic provider. Only the
    # confidence of the existing market candidate changes.
    monkeypatch.setenv("EDEN_RUNTIME_MODE","jev")
    client,_,_=ports(fake,monkeypatch)
    original=wcs.JevClient
    class Medium(original):
        async def evaluate(self,state,questions):
            result=await super().evaluate(state,questions)
            for key,q in questions.items():
                if "市场周期结算频率" in q["instructions"] and "hour" in q["criteria"]:
                    result.answers[key]={"type":"choice","choice":"hour","confidence":.72}
            return result
    monkeypatch.setattr(wcs,"JevClient",Medium)
    t=start(client)
    assert t["status"]=="completed",t["error"]
    draft=client.post("/api/worlds/construction/"+t["task_id"]+"/review",json={}).json()
    proposal=draft["candidates"]["wcs_proposals"]
    assert not proposal["urc_template_selections"]
    alt=next(a for a in proposal["urc_review_alternatives"] if a["template_id"]=="market.cadence")
    assert alt["option_id"]=="hour" and alt["confidence"]==.72
    assert not draft["world"]["world_bible"]["entities"]
    world=deepcopy(draft["world"])
    world["world_bible"]["mechanics"]={**proposal["mechanics"],**alt["mechanics"]}
    entities={(e["ref"]["kind"],e["ref"]["id"]):e for e in [*proposal["entities"],*alt["entities"]]}
    world["world_bible"]["entities"]=list(entities.values())
    world["initial_accounts"]=proposal["initial_accounts"]
    for c in world["world_bible"]["characters"]:
        c["faction_ids"]=["faction_sect"]
    url="/api/worlds/review/"+draft["draft_id"]
    edit=client.post(url+"/edit",json={"world":world,"expected_revision_id":draft["revision"]["revision_id"]})
    assert edit.status_code==200,edit.text
    confirm=client.post(url+"/confirm",json={"expected_revision_id":edit.json()["revision"]["revision_id"],"confirmed":True})
    assert confirm.status_code==200,confirm.text
    saved=get_session(confirm.json()["session_id"])
    _,spec,_,_=ame_market.configurations(saved["world"])["market_port"]
    assert spec.period_minutes==60
