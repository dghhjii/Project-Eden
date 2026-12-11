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
