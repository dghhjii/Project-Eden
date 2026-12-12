"""URC02 actual HTTP WCS flow; entirely synthetic provider ports."""
import json
from types import SimpleNamespace
from copy import deepcopy
import pytest
from app.services import wcs_tasks as wcs
from app.services.jev_port import JevResult
from app.services.urc_selection import _strict_answer
from app.services import ame_market as ame
from test_wcs_tasks import fake,start,req
from test_wcs_r12 import design


def ports(fake,monkeypatch,*,usage=None,priced=True,enabled=True,fail=False):
    client,calls,options=fake
    primary=wcs.OpenAICompatibleClient
    jcalls=[]
    monkeypatch.setenv("EDEN_JEV_INPUT_USD_PER_MILLION","1" if priced else "")
    monkeypatch.setenv("EDEN_JEV_OUTPUT_USD_PER_MILLION","0")
    monkeypatch.delenv("EDEN_JEV_CACHED_INPUT_USD_PER_MILLION",raising=False)
    class Primary(primary):
        async def complete(self,messages,*,max_tokens):
            result=await super().complete(messages,max_tokens=max_tokens)
            body=json.loads(messages[-1]["content"])
            raw=json.loads(result.content)
            props=body["schema"]["properties"]
            if "factions" in props:
                assert "organization" in body["requested_capabilities"] or not jcalls
                d=design()
                d["markets"][0].pop("period_minutes")
                d["markets"][0]["credit"].pop("delay_periods")
                raw["mechanics"]={}
                raw["factions"][0].update(id="faction_sect",resources=["raw","goods"])
                raw["design"]=d
            elif "characters" in props:
                raw["characters"][0]["faction_ids"]=["org_sect"]
                raw["characters"][1].update(faction_ids=["faction_sect"],simulation_tier="core",
                    daily_schedule=[{"id":"duty","start_minute":0,"end_minute":1440,"location_id":"hall","activity":"经营"}])
                raw["relationships"][0]["target_id"]="org_sect"
            elif "issues" in props:
                raw={"issues":[],"repair_stage":None,"repair":None}
            return SimpleNamespace(content=json.dumps(raw,ensure_ascii=False),usage=result.usage,model=result.model)
    class Jev:
        configured=enabled
        model="synthetic-jev"
        async def evaluate(self,state,questions):
            jcalls.append((json.loads(state),deepcopy(questions)))
            if fail:
                raise TimeoutError("private failure detail")
            answers={}
            for k,q in questions.items():
                opt="unspecified"
                confidence=.99
                if k=="organization":
                    opt="required"
                elif k=="market":
                    opt="required"
                    confidence=.3
                elif "hour" in q["criteria"] and "市场周期结算频率" in q["instructions"]:
                    opt="hour"
                elif "three" in q["criteria"]:
                    opt="invented"
                answers[k]={"type":"choice","choice":opt,"confidence":confidence}
            return JevResult(answers,self.model,{"input_tokens":100} if usage is None else usage)
    monkeypatch.setattr(wcs,"OpenAICompatibleClient",Primary)
    monkeypatch.setattr(wcs,"JevClient",Jev)
    return client,calls,jcalls


def test_jev_batches_reach_actual_review_and_native_market_consumer(fake,monkeypatch):
    client,calls,jcalls=ports(fake,monkeypatch)
    t=start(client)
    assert t["status"]=="completed",t["error"]
    assert len(calls)==7 and len(jcalls)==2
    assert [c["purpose"] for c in t["budget"]["charges"]]==["stage","urc_capabilities","stage","stage","stage","urc_templates","stage","stage","stage"]
    assert t["budget"]["charged_usd"]==pytest.approx(.0016)
    assert t["budget"]["reserved_usd"]==0
    assert all(c["output_tokens"]==0 for c in t["budget"]["charges"] if c["purpose"]!="stage")
    assert t["stages"][0]["product"]["capabilities"]==["organization"]
    decisions=t["urc_decisions"]
    assert any(r["status"]=="low_confidence" for r in decisions[0]["rows"])
    assert any(r["status"]=="invalid" for r in decisions[1]["rows"])
    assert any(r["status"]=="selected" and r["template_id"]=="market.cadence" for r in decisions[1]["rows"])
    assert all("source_text" not in state for state,_ in jcalls)
    assert start(client)==t and len(jcalls)==2
    draft=client.post("/api/worlds/construction/"+t["task_id"]+"/review",json={}).json()
    proposal=draft["candidates"]["wcs_proposals"]
    assert proposal["urc_decisions"]==decisions
    diagnostic=proposal["urc_diagnostics"]
    assert diagnostic["catalogue_version"]==2 and diagnostic["template_count"]==15
    assert diagnostic["calls"]==diagnostic["reported_usage_calls"]==2
    assert diagnostic["selected_templates"]==1 and diagnostic["effective_counts"]=={"retained":1}
    assert diagnostic["status"]=="pending_review" and diagnostic["elapsed_ms"]>=0
    assert len(diagnostic["catalogue_digest"])==64
    assert proposal["urc_template_selections"]==[{"template_id":"market.cadence","target_id":"market_port","option_id":"hour"}]
    assert not proposal["local_candidate_issues"],proposal["local_candidate_issues"]
    world=draft["world"]
    assert not world["world_bible"]["entities"]
    world["world_bible"]["mechanics"]=proposal["mechanics"]
    world["world_bible"]["entities"]=proposal["entities"]
    world["initial_accounts"]=proposal["initial_accounts"]
    for c in world["world_bible"]["characters"]:
        c["faction_ids"]=["faction_sect"]
    path="/api/worlds/review/"+draft["draft_id"]
    edit=client.post(path+"/edit",json={"world":world,"expected_revision_id":draft["revision"]["revision_id"]})
    assert edit.status_code==200,edit.text
    confirm=client.post(path+"/confirm",json={"expected_revision_id":edit.json()["revision"]["revision_id"],"confirmed":True})
    assert confirm.status_code==200,confirm.text
    from app.repositories.sessions import get_session
    from app.services.state_transition import StateTransitionService as F3
    from app.schemas import StateDelta
    saved=get_session(confirm.json()["session_id"])
    world,state=saved["world"],saved["world_state"]
    entity,spec,_,fp=ame.configurations(world)["market_port"]
    assert spec.period_minutes==60 and spec.credit.delay_periods==1
    assert state.entity_attributes["character:hero"]["money"]==5000
    out=F3.apply_with_outcome(world,state,StateDelta(time_advance_minutes=60),state.turn_index+1)
    assert out.status=="accepted",out.warnings
    settled=F3.apply_ame_market_periods(world,state,out.state)
    assert ame._pool(settled,entity,spec,fp).last is not None
    assert client.get("/api/worlds/construction/"+t["task_id"]).json()["urc_decisions"]==[]


@pytest.mark.parametrize("enabled,priced",[(False,True),(True,False)])
def test_disabled_or_unpriced_jev_never_calls_provider(fake,monkeypatch,enabled,priced):
    client,calls,jcalls=ports(fake,monkeypatch,enabled=enabled,priced=priced)
    t=start(client)
    assert t["status"]=="completed",t["error"]
    assert len(calls)==7 and not jcalls
    assert all(c["purpose"]=="stage" for c in t["budget"]["charges"])
    if enabled:
        assert all(r["status"]=="budget_skipped" for r in t["urc_decisions"])


@pytest.mark.parametrize("fail",[True,False])
def test_unknown_jev_cost_stops_without_replay(fake,monkeypatch,fail):
    client,calls,jcalls=ports(fake,monkeypatch,usage={},fail=fail)
    t=start(client)
    assert t["status"]=="budget_stopped"
    assert len(calls)==len(jcalls)==1
    assert t["budget"]["charges"][-1]["source"]=="conservative_reserve"
    assert t["budget"]["charges"][-1]["charged"]==t["budget"]["charges"][-1]["reserved"]
    assert t["resume_stage"] is None
    assert "private failure detail" not in json.dumps(t)
    assert start(client)==t and len(jcalls)==1


@pytest.mark.parametrize("answer",[
    {"choice":"required","confidence":2},
    {"choice":"required","confidence":True},
    {"choice":"required","confidence":float("nan")},
    {"choice":"invented","confidence":.99},
    {"choice":"required","confidence":"0.99"},
    {"type":"score","choice":"required","confidence":.99},
    {"type":"choice","choice":"required","confidence":.99,"invented_amount":100},
    {"type":"choice","choice":"required","confidence":.99,"probabilities":{"required":.2,"unspecified":.8}},
])
def test_invalid_choice_never_authorizes(answer):
    assert _strict_answer(answer,{"required":"need","unspecified":"unknown"})==(None,0.0)


def test_audit_can_supersede_selected_configuration_without_rewriting_history():
    from app.services.urc_selection import effective_decisions
    records=[{"kind":"urc_templates","rows":[
        {"status":"selected","template_id":"market.cadence","target_id":"market_port","choice":"hour"},
        {"status":"selected","template_id":"market.credit_delay","target_id":"market_port","choice":"three"},
        {"status":"abstained"}]}]
    original=deepcopy(records)
    product={"design":{"template_selections":[{"template_id":"market.cadence",
        "target_id":"market_port","option_id":"hour"}]}}
    rows=effective_decisions(records,product)[0]["rows"]
    assert [r.get("effective_status") for r in rows]==["retained","superseded",None]
    assert records==original
    assert effective_decisions(records,{"design":None})[0]["rows"][0]["effective_status"]=="superseded"



def test_w3_template_batch_never_substitutes_a_different_target():
    from app.services.urc_selection import template_batch

    world_design=design()
    market=world_design["markets"][0]
    market.pop("period_minutes")
    market["name"]="甲港市场"
    world_design["markets"].append({**deepcopy(market),"id":"market_other","name":"乙港市场"})
    task=SimpleNamespace(request=SimpleNamespace(prompt="只针对乙港市场：调整周期"),
                         products={"4":{"factions":[{"id":"org_sect","name":"宗门"}],"design":world_design},
                                   "1":{"intent":"调整周期","genre":"测试","constraints":[],"protagonist":"玩家"}})
    batch,mapping=template_batch(task)
    assert batch is not None
    assert {row["target_id"] for row in mapping.values()}=={"market_other"}
    assert "market.cadence" in {row["template_id"] for row in mapping.values()}

    # Even if another target is the only one with an omitted field, a prompt
    # naming the already-configured target does not transfer that request.
    world_design["markets"][1]["period_minutes"]=60
    assert all(row["target_id"]=="market_other" for row in template_batch(task)[1].values())
    task.request.prompt="针对不存在的北港市场：调整周期"
    assert template_batch(task)==(None,{})
    task.products["4"]["factions"]=[{"id":"faction_sect","name":"宗门"}]
    from app.services.urc_binding import target_binding, permitted
    task.request.prompt="仅针对宗门：调整成立制度"
    assert permitted(target_binding(task),"organizations","org_sect")
    assert not permitted(target_binding(task),"markets","market_other")
    task.request.prompt="调整市场周期"
    assert not any(row["template_id"].startswith("market.") for row in template_batch(task)[1].values())
