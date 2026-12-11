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
        if "nonexecution" in questions["route"]["criteria"]:
            key={"execute":key,"uncertain":"ambiguous","nonexecution":"nonexecution"}.get(self.intent,"invented")
            answers={"route":{"type":"choice","choice":key,"confidence":self.confidence}}
        else:
            answers={"route":{"type":"choice","choice":key,"confidence":.99}}
        return JevResult(answers,self.model,{"input_tokens":100,"output_tokens":20})


def select(req,port,monkeypatch):
    monkeypatch.setattr(router,"check_runtime_budget",lambda *a,**kw:
                        SimpleNamespace(allowed=True,estimated_cost_usd=.00001))
    return asyncio.run(router.route_player_action(req,jev_client=port))


@pytest.mark.parametrize("text",["我准备进一步磨炼自身本事","我希望打磨自己的技艺",
                                 "我打算磨炼本领","磨炼本领。"])
def test_expanded_candidates_with_interactive_intent(reviewed,monkeypatch,text):
    monkeypatch.setenv("EDEN_JSE_ENABLED","true")
    req=reviewed.model_copy(update={"player_action":text})
    assert {o.selection.action_id for o in semantic_intent_options(req)}=={"practice","rest"}
    port=IntentPort()
    selected=select(req,port,monkeypatch)
    assert selected.mode=="local" and selected.action_id=="practice"
    assert len(port.calls)==1
    state,questions=port.calls[0]
    assert set(questions)=={"route"}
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


def test_blocked_action_cannot_be_replaced_by_available_action(reviewed,monkeypatch):
    monkeypatch.setenv("EDEN_JSE_ENABLED","true")
    reviewed.world_state.entity_attributes["character:hero"]["energy"]=0
    assert {x.selection.action_id for x in semantic_intent_options(reviewed)}=={"rest"}

    class Substitution:
        configured=True
        model="synthetic-jev"
        async def evaluate(self,state,questions):
            assert set(questions)=={"route","requested_action"}
            rest=next(k for k,v in questions["route"]["criteria"].items() if "休整" in v)
            practice=next(k for k,v in questions["requested_action"]["criteria"].items() if "研习技艺" in v)
            return JevResult({
                "route":{"type":"choice","choice":rest,"confidence":.99},
                "requested_action":{"type":"choice","choice":practice,"confidence":.99}
            },self.model,{"input_tokens":100,"output_tokens":20})
    selected=select(reviewed,Substitution(),monkeypatch)
    assert selected.mode!="local" and not selected.action_id


def test_urc_missing_exact_value_refuses_high_confidence_substitute(monkeypatch):
    from app.services import urc_selection as urc
    from test_wcs_r12 import design
    from app.services.urc_catalogue import choice_records
    monkeypatch.setenv("EDEN_JSE_ENABLED","true")
    d=design()
    d["markets"][0].pop("period_minutes",None)
    records=choice_records(d)
    target=next(x for x in records if x["template_id"]=="market.cadence")
    # Simulate a valid but incomplete currently offered subset.
    reduced={**target,"options":{k:v for k,v in target["options"].items() if k!="hour"}}
    monkeypatch.setattr(urc,"choice_records",lambda *a,**kw:[reduced])
    task=SimpleNamespace(request=SimpleNamespace(prompt="市场每小时结算"),
        products={"1":{"intent":"市场","genre":"现代","constraints":[],"protagonist":"玩家"},
                  "4":{"design":d,"factions":[]}})
    batch,mapping=urc.template_batch(task)
    assert set(batch.questions)=={"q1"}
    assert "hour" in batch.questions["q1"]["criteria"]
    assert "hour" not in mapping["q1"]["options"]
    result,report=urc.admit(task,"urc_templates",batch,mapping,{
        "q1":{"type":"choice","choice":"hour","confidence":.99}})
    assert result==task.products["4"]
    assert len(report["rows"])==1 and report["rows"][0]["status"]=="abstained"
    # A real admissible option still compiles; no second correlated vote.
    monkeypatch.setattr(urc,"choice_records",lambda *a,**kw:[target])
    batch,mapping=urc.template_batch(task)
    result,report=urc.admit(task,"urc_templates",batch,mapping,{
        "q1":{"type":"choice","choice":"hour","confidence":.99}})
    assert report["rows"][0]["status"]=="selected"
    assert result["design"]["template_selections"][-1]["option_id"]=="hour"
    assert "template_selections" not in task.products["4"]["design"] or not task.products["4"]["design"]["template_selections"]
    refused,report=urc.admit(task,"urc_templates",batch,mapping,{})
    assert refused==task.products["4"] and report["rows"][0]["status"]=="invalid"



from test_urc03 import institution, InstitutionPort, install_institution_port


def test_jse_natural_institution_preview_retains_confirm_and_scope(institution,monkeypatch):
    from app.repositories.sessions import get_session
    from app.schemas import GameTurnRequest
    from app.services.urc_institution import candidate_options
    monkeypatch.setenv("EDEN_JSE_ENABLED","true")
    client,sid=institution
    before=get_session(sid)
    text="帮我找一个组织行动：青山宗召开会议"
    req=GameTurnRequest(world=before["world"],world_state=before["world_state"],player_action=text)
    option=next(o for o in candidate_options(req) if o.command=="组织 sect 会议")
    projected=option.prompt_record()
    assert projected["native"]["scope"]=="organization:sect"
    assert projected["native"]["confirmation_required"] is True
    port=InstitutionPort()
    install_institution_port(monkeypatch,port)
    url="/api/sessions/"+sid+"/turns"
    preview=client.post(url,json={"player_action":text,"request_id":"jse-preview"})
    assert preview.status_code==200,preview.text
    data=preview.json()
    assert data["turn_index"]==before["turn_count"]
    choice,=data["turn"]["choices"]
    assert choice["label"].startswith("制度确认 ")
    assert get_session(sid)["world_state"]==before["world_state"]
    confirmed=client.post(url,json={"player_action":choice["label"],"request_id":"jse-confirm"})
    assert confirmed.status_code==200,confirmed.text
    after=get_session(sid)
    assert after["turn_count"]==before["turn_count"]+1
    assert any(e.id.startswith("oae-player-") and "会议" in e.summary for e in after["world_state"].events)
    assert port.calls==1


def test_jse_readonly_ephemeral_rejects_unmatched_without_story_or_social(reviewed,monkeypatch):
    import app.main as main
    from fastapi.testclient import TestClient
    monkeypatch.setenv("EDEN_JSE_ENABLED","true")
    port=IntentPort(intent="nonexecution")
    monkeypatch.setattr(router,"check_runtime_budget",lambda *a,**kw:
                        SimpleNamespace(allowed=True,estimated_cost_usd=.00001))
    async def wrapped(req,**kw):
        return await router.route_player_action(req,jev_client=port,**kw)
    async def forbidden(*a,**kw):
        pytest.fail("unmatched JSE must not run story or social")
    monkeypatch.setattr(main,"route_player_action",wrapped)
    monkeypatch.setattr(main,"direct_story_turn",forbidden)
    monkeypatch.setattr(main,"run_jev_social_simulation",forbidden)
    from app.services.ure_dynamic_recipe import RUNTIME_FIELDS
    before=reviewed.world_state.model_dump(mode="json",exclude=RUNTIME_FIELDS)
    response=TestClient(main.app).post("/api/game/turn",json=reviewed.model_dump(mode="json"))
    assert response.status_code==200,response.text
    data=response.json()
    assert "未执行" in data["turn"]["narration"] or "没有改变" in data["turn"]["narration"]
    from app.schemas import WorldState
    after=WorldState.model_validate(data["world_state"])
    assert after.model_dump(mode="json",exclude=RUNTIME_FIELDS)==before
    assert data["recipe_usage"]["pending_calls"]==1
    assert len(port.calls)==1


def test_jse_readonly_saved_usage_replays_only_on_real_commit(institution,monkeypatch):
    import app.main as main
    from app.repositories.sessions import get_session
    from app.services.decision_router import ActionRoute
    monkeypatch.setenv("EDEN_JSE_ENABLED","true")
    client,sid=institution
    calls=[]
    async def refuse(req,**kw):
        calls.append(req.player_action)
        return ActionRoute(mode="deepseek",reason="jev_low_confidence",
                           model="synthetic-jev",usage={"input_tokens":20,"output_tokens":1},
                           estimated_cost_usd=.00001)
    async def forbidden(*a,**kw):
        pytest.fail("unmatched JSE must not run story or social")
    monkeypatch.setattr(main,"route_player_action",refuse)
    monkeypatch.setattr(main,"direct_story_turn",forbidden)
    monkeypatch.setattr(main,"run_jev_social_simulation",forbidden)
    before=get_session(sid)
    url="/api/sessions/"+sid+"/turns"
    payload={"player_action":"我想做一个无法匹配的行动","request_id":"jse-unmatched"}
    response=client.post(url,json=payload)
    assert response.status_code==200,response.text
    data=response.json()
    assert data["turn_index"]==before["turn_count"]
    assert data["recipe_usage"]["pending_calls"]==1
    assert "未执行" in data["turn"]["narration"]
    unchanged=get_session(sid)
    for field in ("world_state","history","turn_count","runtime_metadata"):
        assert unchanged[field]==before[field]
    assert client.post(url,json=payload).status_code==409
    assert len(calls)==1
    accepted=client.post(url,json={"player_action":"组织 sect 会议","request_id":"jse-real"})
    assert accepted.status_code==200,accepted.text
    saved=get_session(sid)
    assert saved["turn_count"]==before["turn_count"]+1
    assert saved["runtime_metadata"].total_calls==before["runtime_metadata"].total_calls+1
    assert len(calls)==1


def test_jse_unmatched_no_port_does_not_enter_f3(reviewed,monkeypatch):
    monkeypatch.setenv("EDEN_JSE_ENABLED","true")
    async def forbidden(*a,**kw):
        pytest.fail("no story or social for unmatched independent input")
    before=reviewed.world_state.model_dump(mode="json")
    result=asyncio.run(coordinate_turn(reviewed,direct_story=forbidden,run_social=forbidden))
    assert result.semantic_read_only and result.final_route=="fallback"
    assert result.world_state.turn_index==reviewed.world_state.turn_index
    assert reviewed.world_state.model_dump(mode="json")==before


@pytest.mark.parametrize("text,minutes",[
    ("半小时",30),("半个小时",30),("两小时半",150),("二个小时十五分钟",135),
    ("十五分钟",15),("5分钟",5),("十二小时",720),("0分钟",None),
    ("十三小时",None),("一小时六十分钟",None),("大约十分钟",None),("一百分钟",None)])
def test_jse_exact_duration_parser(text,minutes):
    from app.services.jse_semantics import duration_minutes
    assert duration_minutes(text)==minutes


@pytest.mark.parametrize("text",["我准备磨炼本领五分钟","我想钻研本领5分钟","研习技艺五分钟"])
def test_jse_duration_binds_reviewed_rule_and_jev_cannot_change_it(reviewed,monkeypatch,text):
    monkeypatch.setenv("EDEN_JSE_ENABLED","true")
    req=reviewed.model_copy(update={"player_action":text})
    assert {x.selection.action_id for x in semantic_intent_options(req)}=={"practice"}
    class DurationPort:
        configured=True
        model="synthetic-jev"
        async def evaluate(self,state,questions):
            assert state["explicit_duration_minutes"]==5
            k=next(k for k,v in questions["route"]["criteria"].items() if "研习技艺" in v)
            wanted=next(k for k,v in questions["requested_action"]["criteria"].items() if "研习技艺" in v)
            return JevResult({"route":{"type":"choice","choice":k,"confidence":.99},
                "intent":{"type":"choice","choice":"execute","confidence":.99},
                "requested_action":{"type":"choice","choice":wanted,"confidence":.99}},
                self.model,{"input_tokens":20,"output_tokens":1})
    selected=select(req,DurationPort(),monkeypatch)
    assert selected.mode=="local" and selected.action_id=="practice"


@pytest.mark.parametrize("text",["研习技艺十五分钟","磨炼本领三小时","研习技艺一百二十分钟",
    "我想修炼五分钟再休息","我想磨炼本领5分钟10分钟","我不想研习技艺五分钟"])
def test_jse_wrong_or_ambiguous_duration_never_rewrites_rule(reviewed,monkeypatch,text):
    monkeypatch.setenv("EDEN_JSE_ENABLED","true")
    req=reviewed.model_copy(update={"player_action":text})
    assert not semantic_intent_options(req)


def test_jse_chinese_wait_uses_native_clock(reviewed,monkeypatch):
    from app.services.native_intent import resolve_explicit_wait
    monkeypatch.setenv("EDEN_JSE_ENABLED","true")
    world,state=reviewed.world,reviewed.world_state
    command=resolve_explicit_wait(world,state,"我想等待半小时")
    assert command==f"界面行动 {state.turn_index} 等待 30"
    assert resolve_explicit_wait(world,state,"等待两小时半").endswith("等待 150")
    assert resolve_explicit_wait(world,state,"等待一百二十分钟") is None
    assert resolve_explicit_wait(world,state,"我不想等待半小时") is None


def test_jse_named_move_uses_native_clock_and_refuses_unknown_target(reviewed,monkeypatch):
    from app.services.jse_native_binding import resolve
    monkeypatch.setenv("EDEN_JSE_ENABLED","true")
    world,state=reviewed.world,reviewed.world_state
    assert state.current_location_id=="hall"
    assert resolve(world,state,"我准备前往青山")==f"界面行动 {state.turn_index} 移动 mount"
    assert resolve(world,state,"我准备前往天下") is None  # not directly adjacent
    assert resolve(world,state,"我准备前往不存在的地方") is None
    assert resolve(world,state,"我不想前往青山") is None
    assert not semantic_intent_options(reviewed.model_copy(update={"player_action":"我准备前往不存在的地方"}))
    async def forbidden(*a,**kw):
        pytest.fail("explicit visible movement must not call story provider")
    async def social(world,before,after,turn_index,**kw):
        return after,[]
    result=asyncio.run(coordinate_turn(reviewed.model_copy(update={"player_action":"我准备前往青山"}),
        direct_story=forbidden,run_social=social))
    assert result.final_route=="local"
    assert result.world_state.current_location_id=="mount"
    assert state.current_location_id=="hall"


def test_jse_quoted_organization_name_reaches_existing_saved_consumer(institution,monkeypatch):
    from app.repositories.sessions import get_session
    from app.services.jse_native_binding import resolve
    import app.main as main
    monkeypatch.setenv("EDEN_JSE_ENABLED","true")
    client,sid=institution
    before=get_session(sid)
    action="我准备在「青山宗」召开会议"
    assert resolve(before["world"],before["world_state"],action)=="组织 sect 会议"
    assert resolve(before["world"],before["world_state"],action.replace("青山宗","未知宗门")) is None
    async def forbidden(*a,**kw):
        pytest.fail("native meeting must not call provider")
    monkeypatch.setattr(main,"route_player_action",forbidden)
    monkeypatch.setattr(main,"direct_story_turn",forbidden)
    monkeypatch.setattr(main,"run_jev_social_simulation",forbidden)
    response=client.post("/api/sessions/"+sid+"/turns",
        json={"player_action":action,"request_id":"jse-bound-meeting"})
    assert response.status_code==200,response.text
    after=get_session(sid)
    assert after["turn_count"]==before["turn_count"]+1
    assert any(e.id.startswith("oae-player-") and "会议" in e.summary for e in after["world_state"].events)
    assert after["history"][-1]==action


def test_jse_exact_rights_binding_never_invents_terms(reviewed,monkeypatch):
    from app.services import jse_native_binding as binding
    monkeypatch.setenv("EDEN_JSE_ENABLED","true")
    world,state=reviewed.world,reviewed.world_state
    command="权益 pool trade character:hero"
    term={"command":command,"pool":"pool","name":"港口权益","operation":"转让",
        "principal":"林远","target":"港口","source":"周长老","recipient":"林远",
        "units":3,"cash":50,"cash_unit":"元"}
    base={"institution_targets":{"organizations":[],"people":[],"pools":[{"id":"pool","name":"港口权益"}]}}
    panel={"actions":[{"command":command}],"terms":[term]}
    monkeypatch.setattr(binding,"_panel",lambda *a,**kw:base)
    monkeypatch.setattr(binding,"_institution_panel",lambda *a,**kw:panel)
    action="以「林远」身份从「周长老」购买「港口权益」的三份权益，标的「港口」，支付五十元"
    assert binding.resolve(world,state,action)==command
    assert binding.resolve(world,state,action.replace("三份","3份").replace("五十元","50元"))==command
    for bad in (action.replace("三份","四份"),action.replace("五十元","五十一元"),
                action.replace("元","美元"),action.replace("港口」","码头」"),
                action.replace("周长老","别人"),action.replace("支付","收取"),
                action.replace("五十元","约五十元"),action+"然后休息"):
        assert binding.resolve(world,state,bad) is None,bad
    panel["terms"].append({**term,"command":"权益 pool other character:hero"})
    panel["actions"].append({"command":"权益 pool other character:hero"})
    assert binding.resolve(world,state,action) is None
    panel["terms"].pop()
    panel["actions"].pop()
    base["institution_targets"]["pools"].append({"id":"duplicate","name":"港口权益"})
    assert binding.resolve(world,state,action) is None
    monkeypatch.delenv("EDEN_JSE_ENABLED",raising=False)
    assert binding.resolve(world,state,action) is None


def test_jse_bound_invitation_uses_exact_visible_person_and_native_option(reviewed,monkeypatch):
    from app.services import jse_native_binding as binding
    monkeypatch.setenv("EDEN_JSE_ENABLED","true")
    world,state=reviewed.world,reviewed.world_state
    base={"institution_targets":{"organizations":[{"id":"sect","name":"青山宗"}],
        "people":[{"id":"mentor","name":"周长老"}],"pools":[]}}
    calls=[]
    def panel(w,s,focus,person=""):
        calls.append((focus,person))
        return {"actions":[{"command":"组织关系 邀请 sect mentor"}]}
    monkeypatch.setattr(binding,"_panel",lambda *a,**kw:base)
    monkeypatch.setattr(binding,"_institution_panel",panel)
    action="我想邀请「周长老」加入「青山宗」"
    assert binding.resolve(world,state,action)=="组织关系 邀请 sect mentor"
    assert calls==[("organization:sect","mentor")]
    base["institution_targets"]["people"].append({"id":"other","name":"周长老"})
    assert binding.resolve(world,state,action) is None
    assert calls==[("organization:sect","mentor")]


@pytest.mark.parametrize("payload,expected",[
    ('{"prose":"片刻静默，时光缓缓流过。"}',"片刻静默，时光缓缓流过。"),
    ('{"prose":"无","state_delta":{"time_advance_minutes":999}}',None),
    ('{"prose":123}',None),("not json",None)])
def test_jse_literary_presentation_cannot_change_accepted_candidate(reviewed,monkeypatch,payload,expected):
    from app.services import jse_literary as literary
    from app.services.completion_port import ModelResult
    from app.services.ure_dynamic_recipe import RUNTIME_FIELDS
    from app.compat.legacy_runtime import runtime_metadata_from_legacy_state
    monkeypatch.setenv("EDEN_JSE_ENABLED","true")
    monkeypatch.setenv("EDEN_JSE_LITERARY_ENABLED","true")
    monkeypatch.setattr(literary,"check_runtime_budget",lambda *a,**kw:
                        SimpleNamespace(allowed=True,estimated_cost_usd=.00001))
    async def forbidden(*a,**kw):
        pytest.fail("primary decision port forbidden")
    async def social(world,before,after,turn_index,**kw):
        return after,[]
    req=reviewed.model_copy(update={"player_action":"我想等待半小时"})
    accepted=asyncio.run(coordinate_turn(req,direct_story=forbidden,run_social=social))
    before=accepted.world_state.model_dump(mode="json")
    prior=runtime_metadata_from_legacy_state(accepted.world_state)
    calls=[]
    class Port:
        configured=True
        model="deepseek-test"
        async def complete(self,messages,*,max_tokens=None):
            import json
            calls.append(messages)
            assert max_tokens<=256
            assert set(json.loads(messages[-1]["content"]))=={"narration","dialogue"}
            return ModelResult(payload,self.model,{"input_tokens":80,"output_tokens":20})
    result,prose=asyncio.run(literary.render(accepted,req.world_state,completion_client=Port()))
    assert prose==expected
    assert result.turn==accepted.turn and result.final_route=="local"
    assert result.world_state.model_dump(mode="json",exclude=RUNTIME_FIELDS)==accepted.world_state.model_dump(mode="json",exclude=RUNTIME_FIELDS)
    assert accepted.world_state.model_dump(mode="json")==before
    assert runtime_metadata_from_legacy_state(result.world_state).total_calls==prior.total_calls+1
    assert len(calls)==1
    monkeypatch.setenv("EDEN_JSE_LITERARY_ENABLED","false")
    same,text=asyncio.run(literary.render(accepted,req.world_state,completion_client=Port()))
    assert same is accepted and text is None and len(calls)==1


def test_jse_literary_saved_response_not_persisted_or_used_for_rules(institution,monkeypatch):
    from app.services import jse_literary as literary
    from app.services.completion_port import ModelResult
    from app.repositories.sessions import get_session
    import app.main as main
    monkeypatch.setenv("EDEN_JSE_ENABLED","true")
    monkeypatch.setenv("EDEN_JSE_LITERARY_ENABLED","true")
    monkeypatch.setattr(literary,"check_runtime_budget",lambda *a,**kw:
                        SimpleNamespace(allowed=True,estimated_cost_usd=.00001))
    calls=[]
    class Port:
        configured=True
        model="deepseek-test"
        async def complete(self,messages,*,max_tokens=None):
            calls.append(messages)
            return ModelResult('{"prose":"虚构润色标记"}',self.model,{"input_tokens":80,"output_tokens":20})
    monkeypatch.setattr(literary,"OpenAICompatibleClient",Port)
    async def forbidden(*a,**kw):
        pytest.fail("native meeting cannot use model decision")
    monkeypatch.setattr(main,"route_player_action",forbidden)
    monkeypatch.setattr(main,"direct_story_turn",forbidden)
    monkeypatch.setattr(main,"run_jev_social_simulation",forbidden)
    client,sid=institution
    before=get_session(sid)
    response=client.post("/api/sessions/"+sid+"/turns",
        json={"player_action":"我准备在「青山宗」召开会议","request_id":"jse-literary-saved"})
    assert response.status_code==200,response.text
    data=response.json()
    assert data["literary_text"]=="虚构润色标记"
    saved=get_session(sid)
    assert saved["turn_count"]==before["turn_count"]+1
    assert saved["runtime_metadata"].total_calls==before["runtime_metadata"].total_calls+1
    assert "虚构润色标记" not in saved["current_turn"].model_dump_json()
    assert not any("虚构润色标记" in e.summary for e in saved["world_state"].events)
    assert len(calls)==1


def test_jse_literary_unmatched_and_budget_refusal_do_not_call_port(reviewed,monkeypatch):
    from app.services import jse_literary as literary
    monkeypatch.setenv("EDEN_JSE_ENABLED","true")
    monkeypatch.setenv("EDEN_JSE_LITERARY_ENABLED","true")
    async def forbidden(*a,**kw):
        pytest.fail("nonaccepted turn must not call provider")
    result=asyncio.run(coordinate_turn(reviewed,direct_story=forbidden,run_social=forbidden))
    assert result.semantic_read_only
    same,text=asyncio.run(literary.render(result,reviewed.world_state,
        completion_client=SimpleNamespace(configured=True,model="deepseek-test",complete=forbidden)))
    assert same is result and text is None
    async def social(world,before,after,turn_index,**kw):
        return after,[]
    accepted=asyncio.run(coordinate_turn(reviewed.model_copy(update={"player_action":"等待半小时"}),
        direct_story=forbidden,run_social=social))
    monkeypatch.setattr(literary,"check_runtime_budget",lambda *a,**kw:SimpleNamespace(allowed=False))
    same,text=asyncio.run(literary.render(accepted,reviewed.world_state,
        completion_client=SimpleNamespace(configured=True,model="deepseek-test",complete=forbidden)))
    assert same is accepted and text is None


def test_jse_explicit_composition_uses_real_ure_capabilities_and_requires_confirmation(reviewed,monkeypatch):
    from app.services.jse_composition import plan_view
    from app.services.ure_dynamic_recipe import issue_recipe_offer,resolve_recipe_offer
    from app.schemas import StructuredActionSelection
    monkeypatch.setenv("EDEN_JSE_ENABLED","true")
    world=reviewed.world.model_copy(deep=True)
    state=reviewed.world_state.model_copy(deep=True)
    # Use actual reviewed evolution definitions and existing attributes.
    for key,attr,label in (("grow","skill","技能演化"),("recover","energy","精力演化")):
        world.world_bible.mechanics["actions"][key]={"label":label,"minutes":5,
            "reviewed_evolution":{"version":1,"owner_key":"character:hero","attribute":attr,
                "unit":"point","lower_ticks":0,"upper_ticks":100,"rate_ticks_per_minute":1,
                "direction":"increase"}}
    req=reviewed.model_copy(update={"world":world,"world_state":state,
        "player_action":"组合方案：先「技能演化」，再「精力演化」"})
    before=state.model_dump(mode="json")
    route=asyncio.run(router.route_player_action(req,jev_client=SimpleNamespace(configured=False)))
    assert route.recipe_planning_only and route.usage is None and route.model=="local-rule-engine"
    view=route.recipe_proposal
    assert view is not None
    assert [n["capability_id"] for n in view["nodes"]]==["grow","recover"]
    assert view["edges"]==[["step_0","step_1"]]
    offer=issue_recipe_offer(world,state,view,scope=("ephemeral",))
    assert offer is not None
    selection=StructuredActionSelection.model_validate(offer["selection"])
    binding=resolve_recipe_offer(world,state,selection,scope=("ephemeral",))
    assert binding is not None
    assert resolve_recipe_offer(world,state,selection,scope=("ephemeral",)) is None
    # Run the actual F3 composition consumer with a server-recomputed route.
    route=router.ActionRoute(mode="local",reason="deterministic_rule",action_id=binding.rule_id,
        action_label=binding.rule.label,confidence=1.0,model="local-rule-engine",
        dynamic_recipe=binding)
    async def forbidden(*a,**kw):
        pytest.fail("explicit confirmed composition must not call a model")
    result=asyncio.run(coordinate_turn(req.model_copy(update={"player_action":binding.rule.label}),
        direct_story=forbidden,run_social=forbidden,structured_route=route,
        replay_scope=("ephemeral","ephemeral")))
    assert result.final_route=="local"
    assert result.world_state.turn_index==state.turn_index+1
    assert result.world_state.entity_attributes["character:hero"]["skill"]==5
    assert result.world_state.entity_attributes["character:hero"]["energy"]==55
    # Ephemeral composition retains the authoritative parent receipt, but
    # the private replay audit bundle is captured only for saved scope.
    from app.services.ure_composition_receipts import composition_parent_event_id
    parent=composition_parent_event_id(world.id,binding.rule_id,result.world_state.turn_index,binding.actor_key)
    assert any(e.id==parent and "行动成功" in e.summary for e in result.world_state.events)
    assert not result.composition_audits
    assert state.model_dump(mode="json")==before
    for text in ("组合方案：先「技能演化」，再「未知规则」","组合方案：先「技能演化」，再「精力演化」三次",
                 "组合方案：先「技能演化」"):
        bad=req.model_copy(update={"player_action":text})
        assert plan_view(bad,saved=False) is None
        refusal=asyncio.run(router.route_player_action(bad,jev_client=SimpleNamespace(configured=False)))
        assert refusal.recipe_planning_only and refusal.recipe_proposal is None
    state.entity_attributes["character:hero"]["skill"]=100
    assert plan_view(req,saved=False) is None


def test_jse_explicit_composition_on_unsupported_world_is_readonly_http(reviewed,monkeypatch):
    from fastapi.testclient import TestClient
    import app.main as main
    monkeypatch.setenv("EDEN_JSE_ENABLED","true")
    async def forbidden(*a,**kw):
        pytest.fail("explicit planning may not enter story/social execution")
    monkeypatch.setattr(main,"direct_story_turn",forbidden)
    monkeypatch.setattr(main,"run_jev_social_simulation",forbidden)
    request=reviewed.model_copy(update={"player_action":"组合方案：先「研习技艺」，再「休整」"})
    response=TestClient(main.app).post("/api/game/turn",json=request.model_dump(mode="json"))
    assert response.status_code==200,response.text
    data=response.json()
    assert data["world_state"]["turn_index"]==request.world_state.turn_index
    assert data["recipe_proposal"] is None and data["recipe_usage"]["pending_calls"]==0
    assert data["literary_text"] is None


@pytest.mark.parametrize("intent,expected",[("execute","local"),("nonexecution","deepseek"),(None,"deepseek")])
def test_jse_legacy_prefixed_exact_intent_uses_same_strict_gate(reviewed,monkeypatch,intent,expected):
    monkeypatch.setenv("EDEN_JSE_ENABLED","true")
    req=reviewed.model_copy(update={"player_action":"我想休整"})
    port=IntentPort(label="休整",intent=intent)
    chosen=select(req,port,monkeypatch)
    assert chosen.mode==expected
    assert len(port.calls)==1
    _,questions=port.calls[0]
    assert set(questions)=={"route"}
    assert "deepseek" not in questions["route"]["criteria"]
    assert chosen.action_id==("rest" if expected=="local" else "")


def test_jse_legacy_prefix_rejects_coerced_confidence_and_changed_snapshot(reviewed,monkeypatch):
    monkeypatch.setenv("EDEN_JSE_ENABLED","true")
    req=reviewed.model_copy(update={"player_action":"我想休整"})
    class Bad(IntentPort):
        async def evaluate(self,state,questions):
            result=await super().evaluate(state,questions)
            result.answers["route"]["confidence"]="0.99"
            return result
    assert select(req,Bad(label="休整"),monkeypatch).mode!="local"
    class Changed(IntentPort):
        async def evaluate(self,state,questions):
            result=await super().evaluate(state,questions)
            req.world_state.entity_attributes["character:hero"]["energy"]=100
            return result
    assert select(req,Changed(label="休整"),monkeypatch).mode!="local"


@pytest.mark.parametrize("confidence,decision",[(.99,"local"),(.75,"local"),(.74,"confirm"),(.5,"confirm"),(.49,"refuse")])
def test_r1_single_interactive_choice_retains_auto_threshold(reviewed,monkeypatch,confidence,decision):
    monkeypatch.setenv("EDEN_JSE_ENABLED","true")
    chosen=select(reviewed,IntentPort(confidence=confidence),monkeypatch)
    assert (chosen.mode=="local")== (decision=="local")
    assert bool(chosen.semantic_confirmation)==(decision=="confirm")
    if chosen.semantic_confirmation:
        assert chosen.semantic_confirmation[0].selection.action_id=="practice"
        assert not chosen.action_id


def test_r1_relative_effect_risk_requires_confirmation(reviewed,monkeypatch):
    monkeypatch.setenv("EDEN_JSE_ENABLED","true")
    req=reviewed.model_copy(deep=True)
    req.world.world_bible.mechanics["attributes"]["skill"]["maximum"]=30
    route=select(req,IntentPort(),monkeypatch)
    assert route.mode!="local" and len(route.semantic_confirmation)==1


@pytest.mark.parametrize("text",["我想知道休整效果","我准备下次磨炼本领","我想提升一百点技能",
    "我想提高两倍技艺","据说他钻研本领","要是明日有空就钻研本领","我想提升青山宗的技能"])
def test_r1_explicit_nonexecution_quantity_and_entity_fences(reviewed,monkeypatch,text):
    monkeypatch.setenv("EDEN_JSE_ENABLED","true")
    assert not semantic_intent_options(reviewed.model_copy(update={"player_action":text}))


def test_r2_ephemeral_confirmation_is_real_f8_and_no_execution_until_click(reviewed,monkeypatch):
    import app.main as main
    from fastapi.testclient import TestClient
    from app.services.ure_dynamic_recipe import RUNTIME_FIELDS
    from app.schemas import WorldState
    monkeypatch.setenv("EDEN_JSE_ENABLED","true")
    port=IntentPort(confidence=.68)
    monkeypatch.setattr(router,"check_runtime_budget",lambda *a,**kw:
                        SimpleNamespace(allowed=True,estimated_cost_usd=.00001))
    async def wrapped(req,**kw):
        return await router.route_player_action(req,jev_client=port,**kw)
    async def forbidden(*a,**kw):
        pytest.fail("confirmation preview cannot run primary or social")
    monkeypatch.setattr(main,"route_player_action",wrapped)
    monkeypatch.setattr(main,"direct_story_turn",forbidden)
    monkeypatch.setattr(main,"run_jev_social_simulation",forbidden)
    client=TestClient(main.app)
    res=client.post("/api/game/turn",json=reviewed.model_dump(mode="json"))
    assert res.status_code==200,res.text
    d=res.json()
    assert d["turn"]["chapter"]=="行动待确认"
    assert d["recipe_usage"]["semantic_read_only"] and d["recipe_usage"]["pending_calls"]==1
    option,=d["semantic_options"]
    assert option["selection"]["action_id"]=="practice"
    assert WorldState.model_validate(d["world_state"]).model_dump(mode="json",exclude=RUNTIME_FIELDS)==reviewed.world_state.model_dump(mode="json",exclude=RUNTIME_FIELDS)
    async def social(world,before,after,turn_index,**kw):
        return after,[]
    monkeypatch.setattr(main,"run_jev_social_simulation",social)
    body={"world":reviewed.world.model_dump(mode="json"),"world_state":d["world_state"],
          "structured_action":option["selection"]}
    accepted=client.post("/api/game/turn",json=body)
    assert accepted.status_code==200,accepted.text
    assert accepted.json()["world_state"]["entity_attributes"]["character:hero"]["skill"]==5
    assert len(port.calls)==1
    body["world_state"]=accepted.json()["world_state"]
    assert client.post("/api/game/turn",json=body).status_code==409


@pytest.mark.parametrize("text,wanted",[
    ("把手头的本领练熟一点",{"practice","rest"}),
    ("给自己一点休养的时间",{"practice","rest"}),
    ("我决定休整十五分钟",{"rest"}),
    ("我准备研习技艺五分钟",{"practice"}),
    ("把技艺练扎实一点",{"practice","rest"})])
def test_r4_degree_idioms_and_complete_duration_prefix(reviewed,monkeypatch,text,wanted):
    monkeypatch.setenv("EDEN_JSE_ENABLED","true")
    req=reviewed.model_copy(update={"player_action":text})
    assert {o.selection.action_id for o in semantic_intent_options(req)}==wanted


@pytest.mark.parametrize("text",["我想增加一点技能","我想获得一点资金","我想提高技能一点",
    "我决定休整五分钟","我决定研习技艺十五分钟","我决定先休整再研习技艺五分钟",
    "我想给周长老一点休养的时间","我想让青山宗恢复一点资金"])
def test_r4_exact_quantity_target_and_wrong_duration_remain_fenced(reviewed,monkeypatch,text):
    monkeypatch.setenv("EDEN_JSE_ENABLED","true")
    assert not semantic_intent_options(reviewed.model_copy(update={"player_action":text}))


@pytest.mark.parametrize("choice,available,wanted",[
    ("formation",False,None),("formation",True,"organization.formation_interval"),
    ("governance",True,"organization.governance_interval"),
    ("multiple",True,None),("unspecified",True,None)])
def test_r4_joint_urc_field_binding(monkeypatch,choice,available,wanted):
    from app.services import urc_selection as urc
    from app.services.urc_catalogue import choice_records
    monkeypatch.setenv("EDEN_JSE_ENABLED","true")
    design={"organizations":[{"faction_id":"org","governance":{},"formation":{"kinds":["organization"]}}]}
    records=[deepcopy(r) for r in choice_records(design) if r["template_id"] in (
        "organization.governance_interval","organization.formation_interval")]
    assert len(records)==2
    if not available:
        next(r for r in records if r["template_id"]=="organization.formation_interval")["options"].pop("hour")
    task=SimpleNamespace(request=SimpleNamespace(prompt="组织每小时检查自主演化条件"),
        products={"1":{"intent":"组织演化","genre":"现代","constraints":[],"protagonist":"玩家"},
                  "4":{"design":design,"factions":[{"id":"org","name":"测试组织","goal":"经营"}]}})
    monkeypatch.setattr(urc,"choice_records",lambda *a,**kw:records)
    batch,mapping=urc.template_batch(task)
    assert len(batch.questions)==1
    key=next(iter(mapping))
    if choice in ("formation","governance"):
        choice=next(k for k,o in mapping[key]["group_options"].items() if
            o["template_id"]==f"organization.{choice}_interval" and o["option_id"]=="hour")
    result,_=urc.admit(task,"urc_templates",batch,mapping,{key:{"type":"choice","choice":choice,"confidence":.99}})
    selections=result["design"].get("template_selections",[])
    assert selections==([] if wanted is None else [{"template_id":wanted,"target_id":"org","option_id":"hour"}])
    assert "template_selections" not in task.products["4"]["design"]
