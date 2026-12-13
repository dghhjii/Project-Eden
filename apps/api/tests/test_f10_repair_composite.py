"""F10 actual reviewed composite, no real providers, no player data."""
from pathlib import Path
from fractions import Fraction
import pytest
from test_local_npc_behavior import offline
from test_wsi_dynamic_world import runner, pool, total_money
from test_urs_rights import ref
from app.services import oae2_lifecycle as life, urs_rights as rights
from app.services.oae_organization import organization_roster
from app.repositories.sessions import get_session
from test_wcs_tasks import fake,start

@pytest.mark.parametrize("npc_value",[100,-100])
def test_composite_formation_and_independent_equity_trade(offline,monkeypatch,npc_value):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1]/"scripts"))
    from f10_enterprise_300 import reviewed_world
    world=reviewed_world()
    equity=next(e for e in world.world_bible.entities if e.ref.id=="company-equity")
    equity.components[rights.CONFIG].data["terms"]["purchase-five"]["npc_values"]["mira"]=npc_value
    sid,start,call=runner(offline,monkeypatch,world,True)
    hero,mira,guild=ref("character","hero"),ref("character","mira"),ref("faction","guild")
    _,offices=organization_roster(world,start,"guild")
    assert offices["hero"]=="executive" and offices["mira"]=="manager"
    assert list(offices.values()).count("manager")==1
    def share(s,actor):
        return rights.direct_fraction(world,s,actor,guild,"ownership")
    assert share(start,hero)==Fraction(40,100) and share(start,mira)==Fraction(60,100)
    total=total_money(world,start)
    balances={a:start.entity_attributes[a]["money"] for a in ("character:hero","character:mira")}
    ui=offline.get(f"/api/sessions/{sid}/ui-actions?institutions=true&focus=rights:company-equity")
    assert ui.status_code==200,ui.text
    action="权益 同意 company-equity purchase-five character:hero"
    assert any(a["command"]==action for a in ui.json()["actions"])
    state=call(action,request_id="composite-sign")
    assert share(state,hero)==Fraction(40,100) and share(state,mira)==Fraction(60,100)
    for actor,cash in balances.items():
        assert state.entity_attributes[actor]["money"]==cash
    # Actual clock intervals, not forced consent or directly inserted state.
    for n in range(12):
        state=call(f"界面行动 {state.turn_index} 等待 15",request_id=f"composite-wait-{n}")
        assert total_money(world,state)==total
    formations=[r for r in life.records(state) if r.operation=="create"]
    assert formations, "reviewed autonomous formation did not occur"
    child=formations[0]
    assert child.autonomous and child.actor=="mira" and "hero" not in child.members
    assert rights.direct_fraction(world,state,guild,ref("faction",child.target),"ownership")==1
    assert pool(world,state).last.period>=2
    assert share(state,hero)==Fraction(35 if npc_value>0 else 40,100)
    assert share(state,mira)==Fraction(65 if npc_value>0 else 60,100)
    assert state.entity_attributes["character:hero"]["money"]==balances["character:hero"]+(3 if npc_value>0 else 0)
    assert state.entity_attributes["character:mira"]["money"]==balances["character:mira"]-(3 if npc_value>0 else 0)
    assert get_session(sid)["world_state"]==state

def test_warning_report_keeps_counts_without_raw_content(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1]/"scripts"))
    from f10_real_player import warning_codes
    source=["NPC 互动无法绑定可信上下文，已拒绝该互动：private-fixture",
            "通用行动未执行：private-fixture","unknown private-fixture",
            "通用行动未执行：another private-fixture"]
    assert warning_codes(source)=={"npc_context":1,"rule_action_rejected":2,"unclassified":1}
    assert "private-fixture" not in str(warning_codes(source))
    assert warning_codes([])=={}


def test_wcs_diagnostics_follow_stage_schema_not_call_index(fake,monkeypatch):
    import json
    import httpx
    from app.services import wcs_tasks as wcs
    from scripts import f10_real_player as audit
    client,_,_=fake
    rows=[]
    monkeypatch.setattr(audit,"CALLS",rows)
    monkeypatch.setattr(audit,"save",lambda: None)
    monkeypatch.setattr(audit,"phase","wcs")
    class Local:
        def __init__(self,**kwargs):
            self.response=None
        async def post(self,*args,**kwargs):
            return self.response
    monkeypatch.setattr(audit,"RealClient",Local)
    guard=audit.Guard()
    async def replay(path,payload,result,status=200):
        url=audit.BASE+path
        guard.inner.response=httpx.Response(status,json=result)
        assert await guard.post(url,json={"model":audit.MODELS[url],**payload}) is guard.inner.response
    class Port(wcs.OpenAICompatibleClient):
        async def complete(self,messages,*,max_tokens):
            answer=await super().complete(messages,max_tokens=max_tokens)
            props=json.loads(messages[-1]["content"])["schema"]["properties"]
            if "title" in props or "characters" in props:
                await replay("/systemone",{"questions":{}},{"answers":{}})
            if "factions" in props:
                await replay("/chat/completions",{"messages":messages},{},503)
            await replay("/chat/completions",{"messages":messages},{
                "choices":[{"finish_reason":"stop","message":{"content":answer.content}}]})
            return answer
    monkeypatch.setattr(wcs,"OpenAICompatibleClient",Port)
    assert start(client)["status"]=="completed"
    assert [row.get("wcs_stage") for row in rows]==[1,None,2,3,4,4,None,5,6,7]
    assert rows[4]["status"]==503 and "shape_validation" not in rows[4]
    assert [r["shape_validation"] for r in rows if "shape_validation" in r]==["pass"]*7
    assert audit._wcs_stage({"messages":[{"role":"user","content":"{}"}]}) is None
    assert "青山宗" not in str(rows)


def test_wcs_audit_reports_specific_office_failure_without_accepting_it(fake,monkeypatch):
    import json
    from app.database import get_connection
    from app.services import wcs_tasks as wcs
    from app.services.world_review import OrganizationReviewConflict
    from app.services.oae_organization import CONFIG
    from scripts import f10_real_player as audit
    client,_,options=fake
    options["organization"]=True
    monkeypatch.setattr(audit,"save",lambda: None)
    monkeypatch.setattr(audit,"phase","setup")
    class Port(wcs.OpenAICompatibleClient):
        async def complete(self,messages,*,max_tokens):
            answer=await super().complete(messages,max_tokens=max_tokens)
            raw=json.loads(answer.content)
            if "factions" in raw:
                org=raw["mechanics"][CONFIG]["organizations"]["sect"]
                org["assignments"]["mentor"]="unknown-private-office"
                answer.content=json.dumps(raw)
            return answer
    monkeypatch.setattr(wcs,"OpenAICompatibleClient",Port)
    result={}
    with pytest.raises(RuntimeError,match="WCS candidate review rejected"):
        audit.construction(client,"historical",result)
    assert result["candidate_review_http"]==409
    assert result["review_reject_code"]=="organization_authority"
    assert result["organization_review_issue"]=="office_assignment"
    assert "unknown-private-office" not in str(result)
    assert OrganizationReviewConflict(ValueError("private")).code=="other"
    assert OrganizationReviewConflict(KeyError("OAE invalid initial organization roster")).code=="other"
    with get_connection() as db:
        assert db.execute("SELECT count(*) FROM game_sessions").fetchone()[0]==0
