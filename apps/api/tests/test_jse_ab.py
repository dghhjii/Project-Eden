"""JSE A/B: real preview/confirmation, model boundary, institutional settlement."""
import asyncio
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app.services.jev_port import JevResult
from app.services import jse_semantics as semantics
from test_wcs_tasks import fake,start
from test_urc03 import reviewed


def opt_in(monkeypatch):
    monkeypatch.setenv("EDEN_RUNTIME_MODE","jev")
    monkeypatch.setenv("EDEN_JSE_LITERARY_ENABLED","false")


def forbid_models(monkeypatch):
    import app.main as main
    async def forbidden(*a,**kw):
        pytest.fail("local consumer must not call primary or social provider")
    monkeypatch.setattr(main,"direct_story_turn",forbidden)
    monkeypatch.setattr(main,"run_jev_social_simulation",forbidden)


def test_runtime_mode_and_primary_port_defense(reviewed,monkeypatch):
    from app.services.story_director import direct_story_turn
    monkeypatch.setenv("EDEN_JSE_ENABLED","true")
    monkeypatch.setenv("EDEN_RUNTIME_MODE","legacy")
    assert not semantics.enabled()
    opt_in(monkeypatch)
    assert semantics.enabled()
    with pytest.raises(ValueError,match="primary runtime decision disabled"):
        asyncio.run(direct_story_turn(reviewed,completion_client=SimpleNamespace(configured=True)))
    monkeypatch.setenv("EDEN_RUNTIME_MODE","wrong")
    with pytest.raises(ValueError):
        semantics.enabled()


def test_search_ephemeral_real_confirmation_and_stale_selection(reviewed,monkeypatch):
    import app.main as main
    from app.services.ure_dynamic_recipe import RUNTIME_FIELDS
    from app.schemas import WorldState
    opt_in(monkeypatch)
    forbid_models(monkeypatch)
    client=TestClient(main.app)
    request=reviewed.model_copy(update={"player_action":"查找行动：研习技艺"})
    before=request.world_state.model_dump(mode="json",exclude=RUNTIME_FIELDS)
    response=client.post("/api/game/turn",json=request.model_dump(mode="json"))
    assert response.status_code==200,response.text
    preview=response.json()
    assert preview["recipe_usage"]["semantic_read_only"] is True
    assert preview["recipe_usage"]["pending_calls"]==0
    assert WorldState.model_validate(preview["world_state"]).model_dump(mode="json",exclude=RUNTIME_FIELDS)==before
    option,=preview["semantic_options"]
    assert option["selection"]["action_id"]=="practice"
    body={"world":request.world.model_dump(mode="json"),"world_state":preview["world_state"],
          "structured_action":option["selection"]}
    # Work-v1 uses F3, while social simulation is a separate allowed local/JEV pass.
    async def local_social(world,before,after,turn_index,**kw):
        return after,[]
    monkeypatch.setattr(main,"run_jev_social_simulation",local_social)
    confirmed=client.post("/api/game/turn",json=body)
    assert confirmed.status_code==200,confirmed.text
    accepted=confirmed.json()
    assert accepted["world_state"]["entity_attributes"]["character:hero"]["skill"]==5
    assert accepted["world_state"]["turn_index"]==request.world_state.turn_index+1
    body["world_state"]=accepted["world_state"]
    assert client.post("/api/game/turn",json=body).status_code==409


class RecommendPort:
    configured=True
    model="synthetic-jev"
    def __init__(self,fit="exact"):
        self.fit=fit
        self.calls=0
    async def evaluate(self,state,questions):
        self.calls+=1
        assert set(questions)=={"match","fit"}
        key=next(k for k,v in questions["match"]["criteria"].items() if "研习技艺" in v)
        return JevResult({"match":{"type":"choice","choice":key,"confidence":.99},
                          "fit":{"type":"choice","choice":self.fit,"confidence":.99}},
                         self.model,{"input_tokens":20,"output_tokens":1})


@pytest.mark.parametrize("fit,expected",[("exact",1),("missing",0),("uncertain",0)])
def test_recommendation_strict_preview_and_ephemeral_usage(reviewed,monkeypatch,fit,expected):
    import app.main as main
    from app.services import jev_client,budget_manager
    from app.services.ure_dynamic_recipe import RUNTIME_FIELDS
    from app.schemas import WorldState
    from app.services.structured_actions import resolve_selection
    opt_in(monkeypatch)
    forbid_models(monkeypatch)
    port=RecommendPort(fit)
    monkeypatch.setattr(jev_client,"JevClient",lambda:port)
    monkeypatch.setattr(budget_manager,"check_runtime_budget",lambda *a,**kw:
        SimpleNamespace(allowed=True,estimated_cost_usd=.00001))
    request=reviewed.model_copy(update={"player_action":"推荐行动：提高自己的技能"})
    result=TestClient(main.app).post("/api/game/turn",json=request.model_dump(mode="json"))
    assert result.status_code==200,result.text
    data=result.json()
    assert data["recipe_usage"]["pending_calls"]==1 and port.calls==1
    state=WorldState.model_validate(data["world_state"])
    assert state.model_dump(mode="json",exclude=RUNTIME_FIELDS)==request.world_state.model_dump(mode="json",exclude=RUNTIME_FIELDS)
    assert len(data["semantic_options"])==expected
    if expected:
        from app.schemas import StructuredActionSelection
        option=data["semantic_options"][0]
        assert resolve_selection(request.world,state,StructuredActionSelection.model_validate(option["selection"]),("ephemeral",)).action_id=="practice"


@pytest.fixture
def reviewed_institution(fake,request):
    from app.services.wcs_design_compiler import compile_design
    from app.services.npl3_mechanism import KIND,CONFIG
    client,_,_=fake
    task=start(client)
    draft=client.post("/api/worlds/construction/"+task["task_id"]+"/review",json={}).json()
    world=draft["world"]
    for c in world["world_bible"]["characters"]:
        c["faction_ids"]=["sect"]
        c["simulation_tier"]="core"
        c["daily_schedule"]=[{"id":"duty","start_minute":0,"end_minute":1440,"location_id":"hall","activity":"组织工作"}]
    attrs={"energy":{"label":"精力","kind":"integer","default":50,"minimum":0,"maximum":100,"unit":"point"},
           "skill":{"label":"技能","kind":"integer","default":0,"minimum":0,"maximum":100,"unit":"point"},
           "money":{"label":"资金","kind":"integer","default":100,"minimum":0,"maximum":10000,"unit":"yuan"}}
    design={"attributes":attrs,
        "actions":{"practice":{"label":"研习技艺","minutes":5,"gains":{"skill":5}}},
        "organizations":[{"faction_id":"sect","offices":{
            "leader":{"title":"负责人","rank":10,"actions":["internal_reform","other"]},
            "member":{"title":"普通成员","rank":1,"actions":["other"]},
            "manager":{"title":"主管","rank":5,"actions":["other"]}},
            "members":{"hero":"leader","mentor":"member"},
            "governance":{"mode":"appointment","autonomous":False}}],
        "rights":[{"id":"shares","name":"宗门权益","target":{"kind":"faction","id":"sect"},"mode":"share",
            "rights":["ownership"],"holders":[{"holder":{"kind":"character","id":"hero"},"units":60},
                {"holder":{"kind":"character","id":"mentor"},"units":40}],
            "transfer_rule":"consent","cash_attribute":"money",
            "terms":{"deal":{"operation":"transfer","source":{"kind":"character","id":"mentor"},
                "recipient":{"kind":"character","id":"hero"},"units":3,"cash":50,"npc_values":{"mentor":1000}}}}],
        "initial_accounts":[{"entity_kind":"character","entity_id":"hero","attribute_id":"money","value":1000}]}
    variant=getattr(request,"param",None)
    if variant=="market":
        world["world_bible"]["factions"][0]["resources"]=["goods"]
        design["markets"]=[{"id":"market","name":"谷物市场","resource":"goods","cash_attribute":"money",
            "period_minutes":15,"initial_cash":100,"cash_capacity":1000,"initial_stock":0,
            "stock_capacity":100,"demand":3,"base_price":2,"min_price":2,"max_price":2,
            "background":{"production":10},"research":{"region_id":"mount","carrying_capacity":100,
                "household_need_bp":1000,"cohorts":[{"id":"population","initial":10}],
                "knowledge":{"material_per_period":1,"materials_required":2,"yield_bonus_bp":1000}}}]
    mechanics,entities,accounts=compile_design(design)
    if variant=="composition":
        for key,attr,label in (("grow","skill","技能演化"),("recover","energy","精力演化")):
            mechanics["actions"][key]={"label":label,"minutes":5,
                "reviewed_evolution":{"version":1,"owner_key":"character:hero","attribute":attr,
                    "unit":"point","lower_ticks":0,"upper_ticks":100,"rate_ticks_per_minute":1,
                    "direction":"increase"}}
    entities.append({"ref":{"kind":KIND,"id":"grant"},"name":"修习奖励",
        "provenance":{"source_kind":"creative_addition","note":"synthetic reviewed test"},
        "components":{CONFIG:{"type_id":CONFIG,"schema_version":1,"data":{
            "owner_id":"hero","attribute_id":"skill","authority":"external_grant","max_delta":2,
            "amount":{"op":"const","value":2},"trigger":{"kind":"manual"}}}}})
    world["world_bible"]["mechanics"]=mechanics
    world["world_bible"]["entities"]=entities
    world["initial_accounts"]=accounts
    path="/api/worlds/review/"+draft["draft_id"]
    edit=client.post(path+"/edit",json={"world":world,"expected_revision_id":draft["revision"]["revision_id"]})
    assert edit.status_code==200,edit.text
    result=client.post(path+"/confirm",json={"expected_revision_id":edit.json()["revision"]["revision_id"],"confirmed":True})
    assert result.status_code==200,result.text
    return client,result.json()["session_id"]


def test_saved_recommendation_ledger_and_confirmation(reviewed_institution,monkeypatch):
    import app.main as main
    from app.repositories.sessions import get_session
    from app.services import jev_client,budget_manager
    opt_in(monkeypatch)
    forbid_models(monkeypatch)
    async def local_social(world,before,after,turn_index,**kw):
        return after,[]
    monkeypatch.setattr(main,"run_jev_social_simulation",local_social)
    port=RecommendPort()
    monkeypatch.setattr(jev_client,"JevClient",lambda:port)
    monkeypatch.setattr(budget_manager,"check_runtime_budget",lambda *a,**kw:
        SimpleNamespace(allowed=True,estimated_cost_usd=.00001))
    client,sid=reviewed_institution
    before=get_session(sid)
    url="/api/sessions/"+sid+"/turns"
    payload={"player_action":"推荐行动：提高技艺","request_id":"jse-ab-recommend"}
    response=client.post(url,json=payload)
    assert response.status_code==200,response.text
    data=response.json()
    assert data["recipe_usage"]["pending_calls"]==1
    assert data["turn_index"]==before["turn_count"]
    assert get_session(sid)["world_state"]==before["world_state"]
    assert client.post(url,json=payload).status_code==409
    option,=data["semantic_options"]
    confirm=client.post(url,json={"structured_action":option["selection"],"request_id":"jse-ab-confirm"})
    assert confirm.status_code==200,confirm.text
    after=get_session(sid)
    assert after["world_state"].entity_attributes["character:hero"]["skill"]==5
    assert after["runtime_metadata"].total_calls==before["runtime_metadata"].total_calls+1
    assert port.calls==1


def test_rights_and_nomination_and_mechanism_real_saved_consumers(reviewed_institution,monkeypatch):
    import app.main as main
    from app.repositories.sessions import get_session
    from app.services import urs_rights
    from app.services.oae2_governance import records
    from app.services.oae_organization import organization_roster
    opt_in(monkeypatch)
    forbid_models(monkeypatch)
    async def local_social(world,before,after,turn_index,**kw):
        return after,[]
    monkeypatch.setattr(main,"run_jev_social_simulation",local_social)
    client,sid=reviewed_institution
    url="/api/sessions/"+sid+"/turns"
    before=get_session(sid)
    def play(text,ident):
        r=client.post(url,json={"player_action":text,"request_id":ident})
        assert r.status_code==200,r.text
        return get_session(sid)
    def holdings(save):
        pool=urs_rights.current_entries(save["world"],save["world_state"])["shares"][1]
        return {h.holder.id:h.units for h in pool.holders}
    # Incorrect amount cannot sign the reviewed transaction.
    bad=play("以「林远」身份从「周长老」购买「宗门权益」的四份权益，标的「青山宗」，支付五十yuan","jse-ab-bad")
    assert bad["turn_count"]==before["turn_count"]
    assert holdings(bad)=={"hero":60,"mentor":40}
    signed=play("以「林远」身份从「周长老」购买「宗门权益」的三份权益，标的「青山宗」，支付五十yuan","jse-ab-sign")
    assert signed["turn_count"]==before["turn_count"]+1
    assert holdings(signed)=={"hero":60,"mentor":40}
    assert signed["world_state"].entity_attributes["character:hero"]["money"]==1000
    after=play("等待十五分钟","jse-ab-wait")
    assert holdings(after)=={"hero":63,"mentor":37}
    assert after["world_state"].entity_attributes["character:hero"]["money"]==950
    assert after["world_state"].entity_attributes["character:mentor"]["money"]==150
    nominated=play("我准备在「青山宗」提名「周长老」为「主管」","jse-ab-nominate")
    assert any(r.motion and r.motion.candidate=="mentor" and r.motion.office=="manager" for r in records(nominated["world_state"]))
    assert organization_roster(nominated["world"],nominated["world_state"],"sect")[1]["mentor"]=="member"
    responded=play("等待十五分钟","jse-ab-nomination-response")
    assert any(r.kind=="ballot" and r.actor=="mentor" and r.vote=="yes" for r in records(responded["world_state"]))
    resolved=play("等待十五分钟","jse-ab-nomination-resolution")
    assert any(r.kind=="resolution" and r.status=="passed" for r in records(resolved["world_state"]))
    assert organization_roster(resolved["world"],resolved["world_state"],"sect")[1]["mentor"]=="manager"
    used=play("我想使用「修习奖励」机制","jse-ab-mechanism")
    assert used["world_state"].entity_attributes["character:hero"]["skill"]==2
    assert used["turn_count"]==resolved["turn_count"]+1


@pytest.mark.parametrize("reviewed_institution",["composition"],indirect=True)
def test_saved_explicit_composition_commits_existing_audit(reviewed_institution,monkeypatch):
    from app.repositories.sessions import get_session
    from app.repositories.composition_audits import read_composition_audit
    opt_in(monkeypatch)
    forbid_models(monkeypatch)
    client,sid=reviewed_institution
    url="/api/sessions/"+sid+"/turns"
    before=get_session(sid)
    response=client.post(url,json={"player_action":"组合方案：先「技能演化」，再「精力演化」","request_id":"jse-ab-composition-plan"})
    assert response.status_code==200,response.text
    data=response.json()
    assert get_session(sid)["world_state"]==before["world_state"]
    assert data["recipe_usage"]["pending_calls"]==0
    selection=data["recipe_proposal"]["selection"]
    confirmed=client.post(url,json={"structured_action":selection,"request_id":"jse-ab-composition-confirm"})
    assert confirmed.status_code==200,confirmed.text
    after=get_session(sid)
    assert after["turn_count"]==before["turn_count"]+1
    assert after["world_state"].entity_attributes["character:hero"]["skill"]==5
    assert after["world_state"].entity_attributes["character:hero"]["energy"]==55
    assert read_composition_audit(sid,after["turn_count"]) is not None
    assert after["runtime_metadata"].total_calls==before["runtime_metadata"].total_calls
    assert client.post(url,json={"structured_action":selection,"request_id":"jse-ab-composition-stale"}).status_code==409


@pytest.mark.parametrize("reviewed_institution",["market"],indirect=True)
def test_native_clock_settles_reviewed_market_and_knowledge_without_primary(reviewed_institution,monkeypatch):
    import app.main as main
    from app.repositories.sessions import get_session
    from app.services import ame_market as ame
    opt_in(monkeypatch)
    forbid_models(monkeypatch)
    async def local_social(world,before,after,turn_index,**kw):
        return after,[]
    monkeypatch.setattr(main,"run_jev_social_simulation",local_social)
    client,sid=reviewed_institution
    before=get_session(sid)
    def pool(save):
        entity,spec,_,fp=ame.configurations(save["world"])["market"]
        return ame._pool(save["world_state"],entity,spec,fp)
    initial=pool(before)
    for i in range(2):
        response=client.post("/api/sessions/"+sid+"/turns",json={"player_action":"等待十五分钟","request_id":f"jse-ab-market-{i}"})
        assert response.status_code==200,response.text
    after=get_session(sid)
    settled=pool(after)
    assert after["turn_count"]==before["turn_count"]+2
    assert settled.last is not None and settled.last.turn==after["turn_count"]
    assert settled.society.research_materials>initial.society.research_materials
    assert after["runtime_metadata"].total_calls==before["runtime_metadata"].total_calls


def test_r2_saved_ordinary_confirmation_usage_and_stale_tokens(reviewed_institution,monkeypatch):
    import app.main as main
    from app.repositories.sessions import get_session
    from app.services import decision_router as router
    from test_jse01_02 import IntentPort
    opt_in(monkeypatch)
    forbid_models(monkeypatch)
    port=IntentPort(confidence=.68)
    monkeypatch.setattr(router,"check_runtime_budget",lambda *a,**kw:
        SimpleNamespace(allowed=True,estimated_cost_usd=.00001))
    async def route(req,**kw):
        return await router.route_player_action(req,jev_client=port,**kw)
    monkeypatch.setattr(main,"route_player_action",route)
    client,sid=reviewed_institution
    before=get_session(sid)
    url="/api/sessions/"+sid+"/turns"
    payload={"player_action":"我准备磨炼自己的技艺","request_id":"r2-preview"}
    res=client.post(url,json=payload)
    assert res.status_code==200,res.text
    d=res.json()
    assert d["turn"]["chapter"]=="行动待确认"
    assert d["recipe_usage"]["semantic_read_only"] and d["recipe_usage"]["pending_calls"]==1
    option,=d["semantic_options"]
    assert option["selection"]["action_id"]=="practice"
    assert get_session(sid)["world_state"]==before["world_state"]
    assert client.post(url,json=payload).status_code==409
    async def social(world,before,after,turn_index,**kw):
        return after,[]
    monkeypatch.setattr(main,"run_jev_social_simulation",social)
    response=client.post(url,json={"structured_action":option["selection"],"request_id":"r2-confirm"})
    assert response.status_code==200,response.text
    after=get_session(sid)
    assert after["world_state"].entity_attributes["character:hero"]["skill"]==5
    assert after["turn_count"]==before["turn_count"]+1
    assert after["runtime_metadata"].total_calls==before["runtime_metadata"].total_calls+1
    assert len(port.calls)==1
    assert client.post(url,json={"structured_action":option["selection"],"request_id":"r2-stale"}).status_code==409
