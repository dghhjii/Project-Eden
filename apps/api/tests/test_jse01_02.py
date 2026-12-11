"""JSE01/02 bounded opt-in contract and real reviewed-state consumer (mock ports)."""
import asyncio
from copy import deepcopy
from types import SimpleNamespace

import pytest

from app.services import decision_router as router
from app.services.jev_port import JevResult
from app.services.structured_actions import semantic_intent_options
from app.services.turn_coordinator import coordinate_turn
from app.services.jse_semantics import action_record, template_record
from app.services.urc_catalogue import TEMPLATES
from app.services.world_profile import resolve_world_profile
from test_wcs_tasks import fake
from test_urc03 import reviewed
from test_urc02 import ports


class IntentPort:
    configured=True
    model="synthetic-jev"

    def __init__(self, label="研习技艺", intent="execute", confidence=.99):
        self.calls=[]
        self.label=label
        self.intent=intent
        self.confidence=confidence

    async def evaluate(self,state,questions):
        self.calls.append((deepcopy(state),deepcopy(questions)))
        key=next(k for k,v in questions["route"]["criteria"].items()
                 if self.label in v)
        answers={"route":{"type":"choice","choice":key,"confidence":.99}}
        if self.intent is not None:
            answers["intent"]={"type":"choice","choice":self.intent,"confidence":self.confidence}
        return JevResult(answers,self.model,{"input_tokens":100,"output_tokens":20})


def select(req,port,monkeypatch):
    monkeypatch.setattr(router,"check_runtime_budget",lambda *a,**kw:
                        SimpleNamespace(allowed=True,estimated_cost_usd=.00001))
    return asyncio.run(router.route_player_action(req,jev_client=port))


@pytest.mark.parametrize("text",["我准备进一步磨炼自身本事","我希望打磨自己的技艺",
                                 "我打算磨炼本领","磨炼本领。"])
def test_expanded_candidates_with_independent_intent(reviewed,monkeypatch,text):
    monkeypatch.setenv("EDEN_JSE_ENABLED","true")
    req=reviewed.model_copy(update={"player_action":text})
    assert {o.selection.action_id for o in semantic_intent_options(req)}=={"practice","rest"}
    port=IntentPort()
    selected=select(req,port,monkeypatch)
    assert selected.mode=="local" and selected.action_id=="practice"
    assert len(port.calls)==1
    state,questions=port.calls[0]
    assert set(questions)=={"route","intent"}
    assert "deepseek" not in questions["route"]["criteria"]
    assert state["player_action"]==text
    practice=next(r for r in state["candidate_actions"] if r["id"]=="practice")
    assert practice["work"]["output"]["label"]=="技能"
    assert practice["work"]["inputs"][0]["attribute"]["label"]=="精力"
    assert practice["work"]["inputs"][0]["amount"]==1
    rest=next(r for r in state["candidate_actions"] if r["id"]=="rest")
    assert rest["success_effects"][0]["value"]==5
    assert not rest["target_required"]


@pytest.mark.parametrize("intent,confidence",[
    ("nonexecution",.99),("uncertain",.99),("execute",.5),(None,.99),("invented",.99)])
def test_nonexecution_or_invalid_intent_cannot_authorize_candidate(reviewed,monkeypatch,intent,confidence):
    monkeypatch.setenv("EDEN_JSE_ENABLED","true")
    port=IntentPort(intent=intent,confidence=confidence)
    selected=select(reviewed,port,monkeypatch)
    assert selected.mode!="local" and not selected.action_id
    assert len(port.calls)==1


@pytest.mark.parametrize("text",["我考虑钻研本领","我不想钻研本领","如果有时间就练习",
                                 "我准备先休息再练习","我准备给林远增加技能",
                                 "我想查看技能","我想练习三小时","他说明天练习"])
def test_dedicated_or_unbound_actions_do_not_expand_authority(reviewed,monkeypatch,text):
    monkeypatch.setenv("EDEN_JSE_ENABLED","true")
    assert not semantic_intent_options(reviewed.model_copy(update={"player_action":text}))


def test_disabled_mode_keeps_legacy_routing(reviewed,monkeypatch):
    monkeypatch.delenv("EDEN_JSE_ENABLED",raising=False)
    req=reviewed.model_copy(update={"player_action":"我准备磨炼本领"})
    assert not semantic_intent_options(req)
    port=IntentPort(intent=None)
    result=select(reviewed,port,monkeypatch)
    assert result.mode=="local" and set(port.calls[0][1])=={"route"}


def test_jse_reviewed_work_reaches_real_f3(reviewed,monkeypatch):
    monkeypatch.setenv("EDEN_JSE_ENABLED","true")
    port=IntentPort()
    req=reviewed.model_copy(update={"player_action":"我准备磨炼本领"})
    before=req.world_state.model_dump(mode="json")
    monkeypatch.setattr(router,"check_runtime_budget",lambda *a,**kw:
                        SimpleNamespace(allowed=True,estimated_cost_usd=.00001))

    async def semantic(request,**kw):
        return await router.route_player_action(request,jev_client=port)
    async def forbidden(*a,**kw):
        pytest.fail("successful local JSE must not call story model")
    async def social(world,before,after,turn_index,**kw):
        return after,[]

    result=asyncio.run(coordinate_turn(req,direct_story=forbidden,run_social=social,
                                      ephemeral_semantic_route=semantic))
    assert result.final_route=="local",result.state_warnings
    assert result.world_state.entity_attributes["character:hero"]["skill"]==5
    assert result.world_state.entity_attributes["character:hero"]["energy"]==45
    assert req.world_state.model_dump(mode="json")==before
    assert len(port.calls)==1


def test_urc_dimension_projection_distinguishes_identical_values(fake,monkeypatch):
    monkeypatch.setenv("EDEN_JSE_ENABLED","true")
    a=template_record(TEMPLATES["organization.quorum"])
    b=template_record(TEMPLATES["organization.approval_threshold"])
    assert a["field_path"]=="governance.quorum_bp"
    assert b["field_path"]=="governance.approval_bp"
    assert any(x["value"]==6667 for x in a["options"])
    assert any(x["value"]==6667 for x in b["options"])
    client,_,calls=ports(fake,monkeypatch)
    from test_wcs_tasks import start
    task=start(client)
    assert task["status"]=="completed",task["error"]
    assert len(calls)==2
    templates=calls[1][1]
    market=next(q for q in templates.values() if "市场周期结算频率" in q["instructions"])
    assert "period_minutes" in market["instructions"]
    assert "60" in market["criteria"]["hour"]
    assert "没有完全匹配" in market["criteria"]["unspecified"]
    assert any(row["status"]=="selected" and row["template_id"]=="market.cadence"
               for row in task["urc_decisions"][1]["rows"])
