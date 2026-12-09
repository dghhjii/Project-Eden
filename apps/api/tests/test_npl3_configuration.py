"""Real NPL3 design/confirm HTTP, saved usage and player-only panel."""
import json
import pytest

from app import main as main_module
from app.services import npl3_configuration as design,npl3_mechanism as m
from app.services.jev_port import JevResult,prepare_jev_batch
from app.repositories.sessions import create_session,get_session
from app.schemas import WorldState
from test_npl3_effects import world_case,bundle,credit
from test_npl3_mechanism import OPENING
from test_local_npc_behavior import offline


class FakeJev:
    configured=True
    model="fake-npl3-design"

    def __init__(self,answer):
        self.answer=answer
        self.calls=0

    async def evaluate(self,state,questions):
        prepare_jev_batch(state,questions)
        self.calls+=1
        assert "catalogue" in state and "schema" in state
        assert "npc_memories" not in state and "events" not in state
        return JevResult(answers={design.QUESTION:self.answer},model=self.model,usage={})


class OfflineJev:
    configured=False
    model="offline"


@pytest.mark.parametrize("saved",[False,True])
def test_real_local_design_preview_confirm_use_and_panel(offline,monkeypatch,saved):
    monkeypatch.setattr(main_module,"JevClient",OfflineJev)
    world,state=world_case()
    sid=create_session(world,OPENING)["session_id"] if saved else None
    if saved:
        state=get_session(sid)["world_state"]
    endpoint=f"/api/sessions/{sid}/mechanisms" if saved else "/api/game/mechanisms"
    turn_endpoint=f"/api/sessions/{sid}/turns" if saved else "/api/game/turn"
    def data(snapshot,body):
        return body if saved else {**body,"world":world.model_dump(mode="json"),"world_state":snapshot.model_dump(mode="json")}
    def panel(snapshot):
        response=offline.get(endpoint) if saved else offline.post(endpoint,json=data(snapshot,{}))
        assert response.status_code==200,response.text
        return response.json()
    def turn(snapshot,action,ok=True):
        response=offline.post(turn_endpoint,json=data(snapshot,{"player_action":action,"director_preference":"no_intervention"}))
        if not ok:
            assert response.status_code==409,response.text
            return snapshot
        assert response.status_code==200,response.text
        return WorldState.model_validate(response.json()["world_state"])

    assert panel(state)["items"]==[]
    reply=offline.post(endpoint+"/design",json=data(state,{"key":"grant","text":"主动使用时增加5资金"}))
    assert reply.status_code==200,reply.text
    proposal=reply.json()
    assert proposal["status"]=="exact" and proposal["revision"]==state.turn_index
    assert proposal["usage"]["pending_calls"]==0
    assert proposal["trial"]["status"]=="accepted"
    assert panel(state)["items"]==[]
    if saved:
        assert get_session(sid)["world_state"]==state
    else:
        state=WorldState.model_validate(proposal["world_state"])
    command=proposal["offer"]["command"]
    confirmed=turn(state,command)
    assert confirmed.turn_index==state.turn_index+1
    assert confirmed.entity_attributes==state.entity_attributes
    item,=panel(confirmed)["items"]
    assert item["key"]=="live-grant" and item["count"]==0 and "使用" in item["commands"]
    after=turn(confirmed,"机制 live-grant 使用")
    assert after.entity_attributes["character:hero"]["money"]==25
    assert panel(after)["items"][0]["count"]==1
    turn(after,command,False)
    paused=turn(after,"机制 live-grant 暂停")
    assert "恢复" in panel(paused)["items"][0]["commands"]
    turn(paused,"机制 live-grant 使用",False)
    if saved:
        assert get_session(sid)["world_state"]==paused


def test_complex_jev_preview_bills_once_cache_and_explicit_approximate_confirmation(offline,monkeypatch):
    from app.services.ure_recipe_preview_usage import load_pending
    from types import SimpleNamespace
    world,state=world_case()
    sid=create_session(world,OPENING)["session_id"]
    before=get_session(sid)
    fake=FakeJev({"status":"approximate","spec_json":json.dumps(bundle(effects=[credit("money",7)])),
        "explanation":"当前只支持固定资金奖励。","differences":["不生成无限资源。"]})
    monkeypatch.setattr(main_module,"JevClient",lambda:fake)
    monkeypatch.setattr(design,"check_runtime_budget",lambda *a,**k:SimpleNamespace(allowed=True,estimated_cost_usd=.025))
    endpoint=f"/api/sessions/{sid}/mechanisms/design"
    body={"key":"complex","text":"给我一个复杂的奖励规则","request_id":"preview-1"}
    response=offline.post(endpoint,json=body)
    assert response.status_code==200,response.text
    plan=response.json()
    assert plan["status"]=="approximate" and plan["differences"] and fake.calls==1
    assert plan["usage"]["pending_calls"]==1
    assert get_session(sid)["world_state"]==before["world_state"]
    pending,journal=load_pending(sid,get_session(sid,read_only=True))
    assert journal is not None and pending.total_estimated_cost_usd==.025
    # Same validated dependency snapshot reuses the configuration, not the
    # execution result. Refusing or inspecting an offer never grants money.
    again=offline.post(endpoint,json={**body,"request_id":"preview-2"}).json()
    assert again["offer"] and fake.calls==1 and again["usage"]["pending_calls"]==1
    confirm=offline.post(f"/api/sessions/{sid}/turns",json={"player_action":again["offer"]["command"],"request_id":"confirm"})
    assert confirm.status_code==200,confirm.text
    current=get_session(sid)
    assert current["runtime_metadata"].total_estimated_cost_usd==.025
    assert current["world_state"].entity_attributes==before["world_state"].entity_attributes
    assert load_pending(sid,current)[1] is None
    stale=offline.post(f"/api/sessions/{sid}/turns",json={"player_action":plan["offer"]["command"],"request_id":"stale"})
    assert stale.status_code==409
    applied=offline.post(f"/api/sessions/{sid}/turns",json={"player_action":"机制 live-complex 使用","request_id":"use"})
    assert applied.status_code==200,applied.text
    assert get_session(sid)["world_state"].entity_attributes["character:hero"]["money"]==27


def test_rejected_ai_configuration_is_billed_without_grant_and_panel_hides_npc(offline,monkeypatch):
    from types import SimpleNamespace
    from test_npl3_mechanism import case
    world,state=case(owner="mira")
    sid=create_session(world,OPENING)["session_id"]
    before=get_session(sid)
    fake=FakeJev({"status":"exact","spec_json":json.dumps(dict(bundle(effects=[credit("money",5)]),owner_id="mira")),
        "explanation":"无权替 NPC 配置。","differences":[]})
    monkeypatch.setattr(main_module,"JevClient",lambda:fake)
    monkeypatch.setattr(design,"check_runtime_budget",lambda *a,**k:SimpleNamespace(allowed=True,estimated_cost_usd=.01))
    view=offline.get(f"/api/sessions/{sid}/mechanisms")
    assert view.status_code==200 and view.json()["items"]==[]
    response=offline.post(f"/api/sessions/{sid}/mechanisms/design",
        json={"key":"forbidden","text":"操纵其他人物账户","request_id":"bad"})
    assert response.status_code==200,response.text
    assert response.json()["offer"] is None and response.json()["usage"]["pending_calls"]==1
    assert fake.calls==1
    assert get_session(sid)["world_state"]==before["world_state"]


def test_deterministic_trial_reports_blocked_without_state_change(offline,monkeypatch):
    monkeypatch.setattr(main_module,"JevClient",OfflineJev)
    world,state=world_case()
    body={"world":world.model_dump(mode="json"),"world_state":state.model_dump(mode="json"),
          "key":"too-much","text":"主动使用时减少100资金"}
    reply=offline.post("/api/game/mechanisms/design",json=body)
    assert reply.status_code==200,reply.text
    proposal=reply.json()
    assert proposal["offer"] and proposal["trial"]["status"]=="blocked"
    assert WorldState.model_validate(proposal["world_state"]).entity_attributes==state.entity_attributes
