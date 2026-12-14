"""Actual ordinary reviewed world -> autonomous work -> competing finite market.

No test-side assignment, stock, event or post-confirmation injection. The
only player operations after review are ordinary supported waits.
"""
import copy
import pytest

from app.schemas import WorldDefinition, WorldState
from app.services import ame_market as ame
from app.services.oae_organization import policies, permitted
from app.services.oae2_opportunity import records as work_records
from app.services.urs_rights import configurations as rights
from scripts.repair500_goal_evidence import load_cases
from test_eden_assistant import preview, confirm
from test_local_npc_behavior import offline


@pytest.fixture(autouse=True)
def isolated_review_workspace(monkeypatch):
    # The older generic offline DB fixture doesn't invalidate the in-memory
    # review generation. Each new independent test owns its review workspace
    # too, rather than consuming the production pending-draft limit across
    # unrelated temporary databases. Do not alter the actual capacity gate.
    from app import main
    from app.services.world_review import ReviewWorkspace
    monkeypatch.setattr(main, "review_workspace", ReviewWorkspace())


def load_candidate(client, prompt):
    draft = preview(client, prompt=prompt)
    assert draft["candidates"]["wcs_readiness"]["status"] == "needs_edit"
    assert confirm(client, draft).status_code == 409
    assert not client.get("/api/sessions").json()["sessions"]
    candidate = draft["candidates"]["team_candidate"]
    r = client.post("/api/worlds/review/" + draft["draft_id"] + "/edit",
        json={"expected_revision_id":draft["revision"]["revision_id"], "world":candidate})
    assert r.status_code == 200, r.text
    return r.json()


@pytest.mark.parametrize("prompt", [
    load_cases()["B02"]["input"],
    "我希望建立一支自主工作的宗门团队，还要有竞争对手。",
    "我想组织能自主工作的社团团队，还要有竞争对手。",
])
def test_reviewed_team_and_shared_market_have_actual_local_receipts(offline, prompt):
    draft = load_candidate(offline,prompt)
    ready = draft["candidates"]["wcs_readiness"]
    assert ready["status"] == "ready", ready
    assert all(row["status"]=="candidate_present" and not row["execution_verified"]
               for row in ready["gameplay_requirements"])
    response = confirm(offline,draft)
    assert response.status_code==200,response.text
    path = "/api/sessions/" + response.json()["session_id"]
    initial = offline.get(path).json()
    world = WorldDefinition.model_validate(initial["world"])
    before = WorldState.model_validate(initial["world_state"])
    assert set(policies(world)) == {"office","rival"}
    assert len(policies(world)["office"].assignments) == 3
    assert not rights(world) and not world.initial_accounts
    assert not work_records(before)
    assert before.entity_attributes["character:player"]["market_credit"]==0
    assert not permitted(world,before,"office","rival-sales","trade")
    assert permitted(world,before,"office","sales","trade")
    assert permitted(world,before,"office","delivery","other")
    assert not permitted(world,before,"office","delivery","trade")
    e,spec,_,fingerprint = ame.configurations(world)["shared-demand"]
    pool = ame._pool(before,e,spec,fingerprint)
    assert pool.cash == 240 and pool.last is None
    for index in range(6):
        response = offline.post(path+"/turns",json={
            "player_action":f"界面行动 {index} 等待 15",
            "request_id":f"team-window-{index}",
            "director_preference":"no_intervention"})
        assert response.status_code==200,response.text
    saved = offline.get(path).json()
    state = WorldState.model_validate(saved["world_state"])
    assert state.turn_index==6 and state.minute_of_day==570
    records=work_records(state)
    successes=[r for r in records if r.stage=="success"]
    assert {r.faction for r in successes}=={"office","rival"},records
    assert all(r.actor!="player" and r.proof and r.changes=={"工作材料":-2,"工作成果":5}
               for r in successes)
    assert len({r.project for r in successes})==len(successes)
    pool=ame._pool(state,e,spec,fingerprint)
    assert pool.last.period==1 and pool.last.bought==8 and pool.last.offered==12
    assert set(pool.last.trades)=={"office","rival"}
    assert pool.cash==176
    assert sum(state.entity_attributes["faction:"+fid]["market_credit"]
               for fid in ("office","rival"))==64
    assert state.entity_attributes["character:player"]["market_credit"]==0
    for row in state.faction_states:
        count=sum(r.faction==row.faction_id for r in successes)
        assert row.resource_levels["工作材料"]==50-2*count
        assert row.resource_levels["工作成果"]==50+5*count-4
    assert saved["turn_count"]==6
    assert any(e.id.startswith("ame-period-") for e in state.events)


def test_removed_sales_permission_blocks_competition_on_exact_revision(offline):
    draft=load_candidate(offline,load_cases()["B02"]["input"])
    replacement=copy.deepcopy(draft["world"])
    from app.services.oae_organization import CONFIG
    replacement["world_bible"]["mechanics"][CONFIG]["organizations"]["rival"]["offices"]["sales"]["actions"]=[]
    r=offline.post("/api/worlds/review/"+draft["draft_id"]+"/edit",
        json={"expected_revision_id":draft["revision"]["revision_id"],"world":replacement})
    assert r.status_code==200,r.text
    revised=r.json()
    rows={x["capability"]:x for x in revised["candidates"]["wcs_readiness"]["gameplay_requirements"]}
    assert rows["organization_competition"]["status"]=="configured_blocked"
    assert confirm(offline,draft).status_code==409
    assert confirm(offline,revised).status_code==409
    assert not offline.get("/api/sessions").json()["sessions"]


def test_detached_team_definition_passes_native_validation_before_http_review():
    # Direct, pure constructor preflight exposes the real native validation
    # error in tests instead of only the public safe HTTP 409 diagnostic.
    from app.services.assistant_blueprint import Blueprint, world
    from app.schemas import WorldCompileRequest
    from app.services.blueprint_team import propose
    from app.services.state_engine import create_initial_world_state
    prompt=load_cases()["B02"]["input"]
    blueprint=Blueprint()
    original=world(blueprint,WorldCompileRequest(prompt=prompt),"repair500-team-preflight")
    candidate=propose(original,blueprint,prompt)
    assert candidate is not None
    state=create_initial_world_state(candidate)
    assert len(state.faction_states)==2 and len(state.entity_states)>=1


def test_team_composes_with_external_investor_without_increasing_authority(offline):
    from app.services.urs_rights import EntityRef, direct_fraction
    from app.services.urs_transactions import _read
    prompt=load_cases()["B01"]["input"]+"我还希望组织成员自主工作，还要有竞争对手。"
    draft=preview(offline,prompt=prompt)
    base=draft["candidates"]["equity_candidate"]
    candidate=draft["candidates"]["team_candidate"]
    assert candidate["initial_accounts"]==base["initial_accounts"]
    revised=load_candidate(offline,prompt)
    assert revised["candidates"]["wcs_readiness"]["status"]=="ready"
    response=confirm(offline,revised)
    assert response.status_code==200,response.text
    path="/api/sessions/"+response.json()["session_id"]
    saved=offline.get(path).json()
    world=WorldDefinition.model_validate(saved["world"])
    state=WorldState.model_validate(saved["world_state"])
    assert "player" not in policies(world)["office"].assignments
    assert not permitted(world,state,"office","player","internal_reform")
    assert state.entity_attributes["character:player"]["money"]==300_000_000
    assert state.entity_attributes["faction:office"]["money"]==0
    assert direct_fraction(world,state,EntityRef(kind="character",id="player"),
        EntityRef(kind="faction",id="office"),"ownership")==0
    assert not any(_read(world,state)[2].values())
    assert ame.configurations(world)["shared-demand"][1].cash_attribute=="money"
    assert "market_credit" not in world.world_bible.mechanics["attributes"]
    for index in range(6):
        reply=offline.post(path+"/turns",json={"player_action":f"界面行动 {index} 等待 15",
            "request_id":f"investor-team-{index}","director_preference":"no_intervention"})
        assert reply.status_code==200,reply.text
    after=WorldState.model_validate(offline.get(path).json()["world_state"])
    assert after.entity_attributes["character:player"]["money"]==300_000_000
    assert after.entity_attributes["faction:office"]["money"]==32
    assert direct_fraction(world,after,EntityRef(kind="character",id="player"),
        EntityRef(kind="faction",id="office"),"ownership")==0


def test_team_composes_with_reviewed_member_vote(offline):
    prompt="我要和社员推选新社长。我希望组织成员自主工作。"
    draft=load_candidate(offline,prompt)
    assert draft["candidates"]["wcs_readiness"]["status"]=="ready"
    response=confirm(offline,draft)
    assert response.status_code==200,response.text
    saved=offline.get("/api/sessions/"+response.json()["session_id"]).json()
    world=WorldDefinition.model_validate(saved["world"])
    state=WorldState.model_validate(saved["world_state"])
    assert not rights(world)
    p=policies(world)["office"]
    assert p.assignments["player"]=="member" and p.assignments["guide"]=="chair"
    assert p.governance.mode=="vote"
    assert set(p.assignments)=={"player","guide","delivery","sales"}
    from app.services.oae2_governance import records
    assert not records(state)
    from app.services.ui_actions import catalogue
    assert any(a["command"].startswith("组织治理 交接 ")
               for a in catalogue(world,state,institutions=True)["actions"])


def test_noncommercial_team_has_two_real_work_channels_and_no_market(offline):
    draft=load_candidate(offline,"我要和社员推选新社长。我希望组织成员自主工作。")
    assert draft["candidates"]["wcs_readiness"]["status"]=="ready"
    response=confirm(offline,draft)
    assert response.status_code==200,response.text
    path="/api/sessions/"+response.json()["session_id"]
    saved=offline.get(path).json()
    world=WorldDefinition.model_validate(saved["world"])
    assert not ame.configurations(world)
    assert not rights(world) and not world.initial_accounts
    assert "market_credit" not in world.world_bible.mechanics["attributes"]
    for index in range(8):
        reply=offline.post(path+"/turns",json={"player_action":f"界面行动 {index} 等待 15",
            "request_id":f"noncommercial-{index}","director_preference":"no_intervention"})
        assert reply.status_code==200,reply.text
    state=WorldState.model_validate(offline.get(path).json()["world_state"])
    successes=[r for r in work_records(state) if r.stage=="success"]
    assert {"delivery","sales"} <= {r.actor for r in successes},successes
    assert {tuple(sorted(r.changes.items())) for r in successes} >= {
        (("工作成果",5),("工作材料",-2)), (("需求清单",5),("需求线索",-2))}
    assert not any(e.id.startswith("ame-period-") for e in state.events)


def test_shared_market_cannot_discharge_explicit_political_requirement(offline):
    draft=load_candidate(offline,"我希望建立能自主工作的团队，还要有竞争对手，同时希望有派系斗争。")
    ready=draft["candidates"]["wcs_readiness"]
    rows={r["capability"]:r["status"] for r in ready["gameplay_requirements"]}
    assert rows["autonomous_work"]=="candidate_present"
    assert rows["organization_competition"]=="candidate_present"
    assert rows["political_competition"]=="missing"
    assert ready["status"]=="needs_edit"
    assert confirm(offline,draft).status_code==409
    assert not offline.get("/api/sessions").json()["sessions"]


def test_explicit_sales_without_rival_gets_actual_market_channel(offline):
    draft=load_candidate(offline,"我要建立有自主工作和销售团队的组织。")
    ready=draft["candidates"]["wcs_readiness"]
    rows={r["capability"]:r["status"] for r in ready["gameplay_requirements"]}
    assert rows["autonomous_work"]==rows["market_exchange"]=="candidate_present"
    assert "organization_competition" not in rows
    assert ready["status"]=="ready"
    world=WorldDefinition.model_validate(draft["world"])
    assert set(policies(world))=={"office"}
    assert ame.configurations(world)
