"""URC03 bounded semantic routing through actual reviewed WCS state and F3."""
import asyncio
from copy import deepcopy
from types import SimpleNamespace

import pytest

from app.schemas import GameTurnRequest
from app.services import decision_router as router
from app.services.jev_port import JevResult
from app.services.structured_actions import semantic_intent_options
from app.services.state_transition import StateTransitionService as F3
from test_wcs_tasks import fake, start


@pytest.fixture
def reviewed(fake):
    client,_,_=fake
    task=start(client)
    draft=client.post("/api/worlds/construction/"+task["task_id"]+"/review",json={}).json()
    world=draft["world"]
    attrs={"energy":{"label":"精力","kind":"integer","default":50,"minimum":0,"maximum":100,"unit":"point"},
           "skill":{"label":"技能","kind":"integer","default":0,"minimum":0,"maximum":100,"unit":"point"}}
    work={"kind":"progress","profile_version":"urc03","output_attribute":"skill",
          "output_unit":"point","base_rate":1,"inputs":[{"attribute":"energy","unit":"point","amount":1}],
          "parameter_source":"curated_default","source_note":"synthetic reviewed work","public_trace":True}
    world["world_bible"]["mechanics"]={"version":1,"attributes":attrs,"actions":{
        "practice":{"label":"研习技艺","minutes":5,"objective_work":work},
        "rest":{"label":"休整","minutes":15,"success_effects":[{"role":"actor","attribute":"energy","op":"add","value":5}]}}}
    path="/api/worlds/review/"+draft["draft_id"]
    edit=client.post(path+"/edit",json={"world":world,"expected_revision_id":draft["revision"]["revision_id"]})
    assert edit.status_code==200,edit.text
    confirmation=client.post(path+"/confirm",json={"expected_revision_id":edit.json()["revision"]["revision_id"],"confirmed":True})
    assert confirmation.status_code==200,confirmation.text
    from app.repositories.sessions import get_session
    save=get_session(confirmation.json()["session_id"])
    return GameTurnRequest(world=save["world"],world_state=save["world_state"],player_action="我想钻研本领")


class Port:
    configured=True
    model="synthetic-jev"
    def __init__(self, answer=None, mutate=None):
        self.calls=0
        self.answer=answer
        self.mutate=mutate
    async def evaluate(self,state,questions):
        self.calls+=1
        choice=next(k for k,v in questions["route"]["criteria"].items() if "研习技艺" in v)
        if self.mutate:
            self.mutate()
        return JevResult({"route":self.answer or {"type":"choice","choice":choice,"confidence":.99}},
                         self.model,{"input_tokens":20,"output_tokens":1})


def route(request,port,monkeypatch):
    monkeypatch.setattr(router,"check_runtime_budget",lambda *a,**kw:SimpleNamespace(allowed=True,estimated_cost_usd=.00001))
    return asyncio.run(router.route_player_action(request,jev_client=port))


def test_reviewed_work_paraphrase_reaches_real_f3_without_model_authored_delta(reviewed,monkeypatch):
    request=reviewed
    original=request.world_state.model_dump(mode="json")
    assert {o.selection.action_id for o in semantic_intent_options(request)}=={"practice","rest"}
    port=Port()
    selected=route(request,port,monkeypatch)
    assert selected.mode=="local" and selected.action_id=="practice" and port.calls==1
    assert selected.usage=={"input_tokens":20,"output_tokens":1}
    assert request.world_state.model_dump(mode="json")==original
    _,delta=router.build_local_action_turn(request,selected)
    assert len(delta.rule_actions)==1 and delta.rule_actions[0].target_entity_id is None
    # Raw F3 deltas cannot bypass the existing explicit-label gate.
    refused=F3.apply_with_outcome(request.world,request.world_state,delta,
        request.world_state.turn_index+1,player_action=request.player_action)
    assert refused.state.entity_attributes["character:hero"]["skill"]==0
    from app.services.turn_coordinator import coordinate_turn
    async def forbidden_story(*a,**kw):
        pytest.fail("semantic local work must not call the story model")
    async def social(world,before,after,turn_index,**kw):
        return after,[]
    async def semantic(req,**kw):
        return await router.route_player_action(req,jev_client=port)
    result=asyncio.run(coordinate_turn(request,direct_story=forbidden_story,run_social=social,
        ephemeral_semantic_route=semantic))
    assert result.final_route=="local",result.state_warnings
    assert result.world_state.entity_attributes["character:hero"]["skill"]==5
    assert result.world_state.entity_attributes["character:hero"]["energy"]==45
    assert port.calls==2
    assert request.player_action=="我想钻研本领"
    assert request.world_state.model_dump(mode="json")==original


def test_exact_work_and_blocked_work_do_not_require_jev(reviewed,monkeypatch):
    port=Port()
    exact=reviewed.model_copy(update={"player_action":"研习技艺"})
    selected=route(exact,port,monkeypatch)
    assert selected.mode=="local" and port.calls==0
    from app.services.native_intent import resolve_reviewed_ordinary_intent
    assert resolve_reviewed_ordinary_intent(reviewed.world,reviewed.world_state,"我想研习技艺")=="研习技艺"
    reviewed.world_state.entity_attributes["character:hero"]["energy"]=0
    assert "practice" not in {o.selection.action_id for o in semantic_intent_options(reviewed)}


@pytest.mark.parametrize("answer",[
    {"type":"choice","choice":"local_999","confidence":.99},
    {"type":"choice","choice":"local_0","confidence":2},
    {"type":"choice","choice":"local_0","confidence":.99,"amount":100},
    {"type":"choice","choice":"ambiguous","confidence":.99},
])
def test_invalid_or_abstaining_jev_selection_does_not_execute(reviewed,monkeypatch,answer):
    port=Port(answer)
    selected=route(reviewed,port,monkeypatch)
    assert selected.mode=="deepseek" and not selected.action_id and port.calls==1


def test_snapshot_change_invalidates_semantic_choice(reviewed,monkeypatch):
    port=Port(mutate=lambda:reviewed.world_state.entity_attributes["character:hero"].update(energy=0))
    selected=route(reviewed,port,monkeypatch)
    assert selected.mode=="deepseek" and not selected.action_id and port.calls==1


def test_unrelated_check_rules_do_not_consume_semantic_pool_capacity(reviewed):
    actions=reviewed.world.world_bible.mechanics["actions"]
    check={"profile_version":"urc03","capability_attribute":"energy","unit":"point",
           "difficulty":1,"efficiency_bp":10000,"compatibility_bp":10000,
           "parameter_source":"curated_default","source_note":"synthetic check","public_trace":True}
    for i in range(18):
        actions["check_"+str(i)]={"label":"检查"+str(i),"minutes":1,"objective_check":deepcopy(check),
            "success_effects":[{"role":"actor","attribute":"skill","op":"add","value":1}]}
    assert {o.selection.action_id for o in semantic_intent_options(reviewed)}=={"practice","rest"}
    for i in range(18):
        actions["normal_"+str(i)]={"label":"普通动作"+str(i),"minutes":1,
            "success_effects":[{"role":"actor","attribute":"skill","op":"add","value":1}]}
    assert semantic_intent_options(reviewed)==()


def test_focused_native_lookup_only_uses_explicit_visible_target(reviewed,monkeypatch):
    from app.services import native_intent as ni
    world,state=reviewed.world,reviewed.world_state
    world.world_bible.mechanics["eden_oae_organizations"]={}
    calls=[]
    base={"actions":[],"terms":[],"forms":[],"institution_targets":{
        "organizations":[{"id":"sect","name":"青山宗"},{"id":"other","name":"白云宗"}],
        "pools":[],"people":[]}}
    def panel(w,s,*,focus=""):
        calls.append(focus)
        if focus=="organization:sect":
            return {"actions":[{"command":"组织 sect 会议","label":"青山宗 · 召开会议",
                "group":"组织管理"}],"terms":[],"forms":[]}
        return base
    monkeypatch.setattr(ni,"_panel",panel)
    assert ni.resolve_native_intent(world,state,"我要青山宗 · 召开会议")=="组织 sect 会议"
    assert calls==["","organization:sect"]
    calls.clear()
    assert ni.resolve_native_intent(world,state,"我要白云宗 · 召开会议") is None
    assert calls==["","organization:other"]
    calls.clear()
    assert ni.resolve_native_intent(world,state,"我要召开会议") is None
    assert calls==[""]
    calls.clear()
    assert ni.resolve_native_intent(world,state,"我不要青山宗 · 召开会议") is None
    assert not calls
    base["institution_targets"]["organizations"].append({"id":"duplicate","name":"青山宗"})
    assert ni.resolve_native_intent(world,state,"我要青山宗 · 召开会议") is None
    assert calls==[""]


def test_focused_rights_lookup_never_guesses_financial_terms(reviewed,monkeypatch):
    from app.services import native_intent as ni
    world,state=reviewed.world,reviewed.world_state
    world.world_bible.mechanics["eden_oae_organizations"]={}
    command="权益 pool trade character:hero"
    term={"command":command,"name":"港口权益","operation":"转让",
        "principal":"林远","target":"港口","source":"周长老","recipient":"林远",
        "units":3,"cash":50,"cash_unit":"元"}
    def panel(w,s,*,focus=""):
        if focus=="rights:pool":
            return {"actions":[{"command":command,"label":command,"group":"权益交易"}],
                "terms":[term],"forms":[]}
        return {"actions":[],"terms":[],"forms":[],"institution_targets":{
            "organizations":[],"pools":[{"id":"pool","name":"港口权益"}],"people":[]}}
    monkeypatch.setattr(ni,"_panel",panel)
    alias=ni.rights_alias(term)
    assert ni.resolve_native_intent(world,state,alias)==command
    assert ni.resolve_native_intent(world,state,alias.replace("金额50","金额51")) is None
    assert ni.resolve_native_intent(world,state,alias.replace("份额3","份额4")) is None
    assert ni.resolve_native_intent(world,state,"我要购买港口权益") is None
