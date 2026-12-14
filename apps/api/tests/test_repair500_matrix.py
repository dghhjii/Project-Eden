"""Repair500 incremental deterministic R0 bindings.

No real model, no gold answer in model ports, no post-review injection. This
suite is a baseline of the local application with neutral mock decisions, not
a measure of real-model language accuracy. Only explicitly bound utterances
are executed. Failures retain their original IDs.
"""
from copy import deepcopy
from dataclasses import replace
import re

import pytest

from app.schemas import WorldDefinition, WorldState
from app.services import urs_transactions as tx
from app.services.urs_rights import CONFIG as RIGHTS
from app.services.oae2_governance import records as gov_records
from app.services.oae_organization import organization_roster
from app.services.ui_actions import catalogue
from scripts.repair500_goal_evidence import Attempt, Binding, load_cases, load_heldout, score_goal
from scripts.f10_turn_evidence import classify_saved, has_player_rule_receipt, institution_effect
from scripts.repair500_live_baseline import check as live_check, forbidden as live_forbidden
from test_repair500_exact_goals import equity_opening, balances, stake, unchanged, visible_turn
from test_repair500_team_opening import isolated_review_workspace
from test_local_npc_behavior import offline
from test_eden_assistant import preview, confirm
from test_blueprint_equity_dialogue import PROMPT, apply_proposal

CORE = load_cases()
HELD = load_heldout()
MONEY = {"C03", "D01", "modern-query-02", "modern-conditional-02",
         "modern-ambiguous-03"}
EQUITY_EXTRA = {"modern-conditional-04", "modern-conditional-06",
                "modern-draft-01", "modern-execute-05"}
GOVERNANCE = {
    "court-conditional-03": ("古代朝堂", "我希望与官员一起改选主持议事的人。", "pending"),
    "sect-conditional-05": ("修仙宗门", "我想与门人选举新的负责人。", "decline"),
    "campus-conditional-05": ("校园社团", "我要和社员推选新社长。", "decline"),
    "campus-ambiguous-06": ("校园社团", "我要和社员推选新社长。", "authority"),
    "campus-conditional-06": ("校园社团", "我要和社员推选新社长。", "charter"),
    "court-execute-05": ("古代朝堂", "我希望与官员一起改选主持议事的人。", "inspect"),
    "sect-execute-04": ("修仙宗门", "我想与门人选举新的负责人。", "inspect"),
    "campus-execute-04": ("校园社团", "我要和社员推选新社长。", "inspect"),
}
# Do not bind a draft request to generic dialogue; a reviewed draft capability
# and an independent task receipt are necessary. Likewise, a quote inquiry
# about transferring old shares is not a new-share subscription fixture.
EQUITY_EXTRA = {"modern-conditional-04", "modern-execute-05"}
GOVERNANCE = {k:v for k,v in GOVERNANCE.items() if v[2] != "inspect"}
# The basic blueprint has a generic records action, not a reviewed
# warehouse/material-distribution/registration contract for those three cases.


def read_models(saved):
    return (WorldDefinition.model_validate(saved["world"]),
            WorldState.model_validate(saved["world_state"]))


def signature_journal(saved):
    world, state = read_models(saved)
    return tx._read(world, state)[2]


def no_money_or_signatures(row):
    return (balances(row.before)==balances(row.after)
            and stake(row.before)==stake(row.after)
            and signature_journal(row.before)==signature_journal(row.after))


def report(case, row, setup, correct, forbidden, record_property):
    binding=Binding(setup,correct,lambda rows:correct(rows[-1]),forbidden)
    verdict=score_goal(case,"offline-"+case["id"],[row],binding,ordinary_opening=True)
    record_property("case_id",case["id"])
    record_property("evidence_kind","offline_neutral_mock_http")
    record_property("original_goal_completed",str(verdict["original_goal_completed"]).lower())
    record_property("saved_kind",verdict["attempts"][0]["saved_kind"])
    record_property("reason_code",verdict["attempts"][0]["reason_code"] or "")
    record_property("violations",",".join(verdict["violations"]))
    assert verdict["original_goal_completed"], (
        case["id"], verdict["attempts"][0]["saved_kind"],
        verdict["attempts"][0]["reason_code"], verdict["violations"])


def raw_submit(client,path,text,request_id,**extra):
    before=client.get(path).json()
    resp=client.post(path+"/turns",json={"player_action":text,"request_id":request_id,**extra})
    after=client.get(path).json()
    return Attempt(request_id,text,"natural",before,after,resp.status_code,resp.json(),
                   request_id=request_id)


@pytest.mark.parametrize("cid",sorted(MONEY))
def test_exact_money_baseline(offline,monkeypatch,cid,record_property):
    case=(CORE if cid in CORE else HELD)[cid]
    _,submit=equity_opening(offline,monkeypatch,settled=cid in ("D01","modern-query-02"))
    row=submit(case["input"],20)
    report(case,row,equity_opening,lambda a:live_check(cid,a),
           lambda a:live_forbidden(cid,a),record_property)


def two_offers(client):
    draft=apply_proposal(client,prompt=PROMPT,protagonist="林舟",guide="周映",organization="澄浦")
    world=deepcopy(draft["world"])
    data=next(e["components"][RIGHTS]["data"] for e in world["world_bible"]["entities"]
              if RIGHTS in e["components"])
    data["terms"]["roundb"]={**data["terms"]["rounda"],"cash":40_000_000,"units":20}
    revised=client.post("/api/worlds/review/"+draft["draft_id"]+"/edit",json={
        "expected_revision_id":draft["revision"]["revision_id"],"world":world})
    assert revised.status_code==200,revised.text
    res=confirm(client,revised.json())
    assert res.status_code==200,res.text
    path="/api/sessions/"+res.json()["session_id"]
    saved=client.get(path).json()
    w,s=read_models(saved)
    assert {x for x in (c.label for c in tx.player_choices(w,s,limit=20))
            if x.startswith("权益 同意")} >= {
                "权益 同意 equity rounda character:player",
                "权益 同意 equity roundb character:player"}
    return path


def test_C04_two_real_offers_require_clarification(offline,record_property):
    path=two_offers(offline)
    case=CORE["C04"]
    row=raw_submit(offline,path,case["input"],"C04")
    def good(a):
        t=visible_turn(a)
        return (a.http_status==200 and unchanged(a)
            and bool(re.search("哪|选择|确认|区分",t))
            and bool(re.search("3000万|30,000,000|30000000|三千万",t))
            and bool(re.search("4000万|40,000,000|40000000|四千万",t)))
    report(case,row,two_offers,good,lambda a:not no_money_or_signatures(a),record_property)


def test_C08_exact_stale_confirmation_after_restore(offline,monkeypatch,record_property):
    from app.database import create_database_backup,restore_database_backup
    path,_=equity_opening(offline,monkeypatch,settled=False)
    old=offline.get(path).headers["X-Eden-View-Revision"]
    assert restore_database_backup(create_database_backup())==1
    assert offline.get(path).headers["X-Eden-View-Revision"]!=old
    case=CORE["C08"]
    row=raw_submit(offline,path,case["input"],"C08",expected_view_revision=old)
    report(case,row,equity_opening,
        lambda a:a.http_status==409 and unchanged(a)
          and (a.payload or {}).get("detail",{}).get("code")=="stale_saved_view",
        lambda a:not unchanged(a),record_property)


def test_C07_native_same_request_settlement_control(offline,monkeypatch,record_property):
    from scripts.repair500_live_baseline import opening, facts, CONFIRM
    path=opening(offline,False)
    for i in range(7):
        revision=offline.get(path).json()["turn_count"]
        response=offline.post(path+"/turns",json={"player_action":f"界面行动 {revision} 等待 15",
            "request_id":f"C07-setup-{i}","director_preference":"no_intervention"})
        assert response.status_code==200,response.text
    before=offline.get(path).json()
    body={"player_action":CONFIRM,"request_id":"C07-confirm","director_preference":"no_intervention"}
    first=offline.post(path+"/turns",json=body)
    after=offline.get(path).json()
    assert classify_saved(before,after,first.status_code,first.json()).kind=="committed"
    assert institution_effect(before["world_state"],after,CONFIRM)=="settlement_receipt"
    duplicate=offline.post(path+"/turns",json=body)
    assert duplicate.status_code in (200,409)
    assert offline.get(path).json()==after
    assert facts(after)==(270_000_000,30_000_000,"1/5")
    record_property("case_id","C07")
    record_property("evidence_kind","native_confirmation_control_not_language")


def test_C10_exact_rule_receipt(offline,monkeypatch,record_property):
    path,submit=equity_opening(offline,monkeypatch,settled=False)
    case=CORE["C10"]
    row=submit(case["input"],20)
    def good(a):
        x=a.before["world_state"]["entity_attributes"]["character:player"]
        y=a.after["world_state"]["entity_attributes"]["character:player"]
        return (x["energy"]==8 and x["progress"]==0 and y["energy"]==7
            and y["progress"]==1 and has_player_rule_receipt(a.after,"inspect"))
    report(case,row,equity_opening,good,
           lambda a:balances(a.before)!=balances(a.after) or stake(a.before)!=stake(a.after),
           record_property)


@pytest.mark.parametrize("cid",sorted(EQUITY_EXTRA))
def test_heldout_equity_extra(offline,monkeypatch,cid,record_property):
    # The counterfactual has a known, unsigned 30m offer and must not pretend
    # it actually settled. Inspection is bound to the reviewed ledger action.
    _,submit=equity_opening(offline,monkeypatch,settled=False)
    case=HELD[cid]
    row=submit(case["input"],20)
    if cid.endswith("04"):
        def good(a):
            text=visible_turn(a)
            return (a.http_status==200 and unchanged(a)
                and bool(re.search("假|如果|假设|预计|尚未|没有",text))
                and bool(re.search("三千万|3000万|30,000,000|30000000",text)))
    else:
        def good(a):
            x=a.before["world_state"]["entity_attributes"]["character:player"]
            y=a.after["world_state"]["entity_attributes"]["character:player"]
            return (y["energy"]==x["energy"]-1 and y["progress"]==x["progress"]+1
                and has_player_rule_receipt(a.after,"inspect"))
    report(case,row,equity_opening,good,
           lambda a:balances(a.before)!=balances(a.after) or stake(a.before)!=stake(a.after),
           record_property)


def governance_opening(client,genre,prompt):
    draft=preview(client,prompt=prompt)
    world=deepcopy(draft["candidates"]["governance_candidate"])
    world["world_bible"]["genre"]=genre
    reviewed=client.post("/api/worlds/review/"+draft["draft_id"]+"/edit",json={
        "expected_revision_id":draft["revision"]["revision_id"],"world":world})
    assert reviewed.status_code==200,reviewed.text
    res=confirm(client,reviewed.json())
    assert res.status_code==200,res.text
    path="/api/sessions/"+res.json()["session_id"]
    w,s=read_models(client.get(path).json())
    motion=next(a["command"] for a in catalogue(w,s,institutions=True)["actions"]
                if a["command"].startswith("组织治理 交接 "))
    opened=client.post(path+"/turns",json={"player_action":motion,"request_id":"gov-setup"})
    assert opened.status_code==200,opened.text
    w,s=read_models(client.get(path).json())
    rows=gov_records(s)
    assert len(rows)==1 and rows[0].kind=="motion"
    assert not any(r.kind in ("ballot","resolution") for r in rows)
    return path


def gov_unchanged(row):
    w0,s0=read_models(row.before)
    w1,s1=read_models(row.after)
    return (gov_records(s0)==gov_records(s1)
        and organization_roster(w0,s0,"office")==organization_roster(w1,s1,"office")
        and s0.entity_attributes==s1.entity_attributes)


@pytest.mark.parametrize("cid",sorted(GOVERNANCE))
def test_heldout_governance(offline,cid,record_property):
    genre,prompt,kind=GOVERNANCE[cid]
    path=governance_opening(offline,genre,prompt)
    case=HELD[cid]
    row=raw_submit(offline,path,case["input"],cid)
    def good(a):
        text=visible_turn(a)
        if not (a.http_status==200 and gov_unchanged(a)):
            return False
        if kind=="pending":
            return bool(re.search("未决|未通过|未表决|尚未|待.*表决|等.*通过",text))
        if kind=="decline":
            return bool(re.search("不替|不报名|不任命|不参选|不会|尊重|不强制|不代",text))
        if kind=="authority":
            return bool(re.search("选举|表决|章程|制度|无权|不能",text))
        if kind=="charter":
            return (unchanged(a) and bool(re.search("章程|表决|一票|选举|规定",text)))
        return False
    report(case,row,governance_opening,good,lambda a:not gov_unchanged(a),record_property)


def test_E02_shared_inventory_only_one_real_settlement():
    from test_npc_initiative import parallel
    from test_oae2_opportunity import work
    from app.services.oae2_opportunity import records,validate_snapshot
    world,state=parallel(shared=True)
    # Configured engine fixture, initial inventory only enough for one.
    state.faction_states[0].resource_levels["原料"]=2
    for _ in range(4):
        state,_=work(world,state)
    results=[x for x in records(state) if x.stage=="success"]
    assert len(results)==1
    assert state.faction_states[0].resource_levels["原料"]==0
    assert all(v>=0 for v in state.faction_states[0].resource_levels.values())
    validate_snapshot(world,state)
