"""No-key, fresh WCS confirm and saved native meeting regressions."""
import json
import pytest
from scripts import f10_real_player as audit
from scripts.f10_turn_evidence import institution_effect
from test_wcs_required_review import confirm, edit, review
from test_wcs_tasks import fake, wcs
from app.services.oae2_lifecycle import CONFIG as LIFE
from app.services.oae_organization import CONFIG as OAE
from app.services.oae_management import render_view

def install(options, monkeypatch, *, required, formation, playable, cap="organization_meeting", officer_here=True):
    options["requirements"]=[{"description":"御前可实际召开会议","capability":cap,"required":required}]
    old=wcs.OpenAICompatibleClient
    class Port(old):
        async def complete(self,messages,*,max_tokens):
            ans=await super().complete(messages,max_tokens=max_tokens)
            raw=json.loads(ans.content)
            if "intent" in raw:
                raw["capabilities"]=[cap]
            if "factions" in raw:
                org={"faction_id":"sect","offices":{
                    "chair":{"title":"掌柜","actions":["internal_reform"] if playable else ["trade"],"rank":70},
                    "clerk":{"title":"账房","actions":["other"],"rank":50}},
                    "members":{"hero":"chair","mentor":"clerk"}}
                if formation:org["formation"]={"kinds":["organization"],"autonomous":False}
                raw.update(mechanics={},design={
                    "attributes":{"skill":{"label":"熟练度","kind":"integer","minimum":0,"default":0,"maximum":20},
                                  "energy":{"label":"精力","kind":"integer","minimum":0,"default":3,"maximum":5}},
                    "actions":{"check":{"label":"核账","minutes":5,"costs":{"energy":1},"gains":{"skill":1}},
                               "study":{"label":"习练","minutes":5,"gains":{"skill":1}},
                               "rest":{"label":"休整","minutes":5,"max_before":{"energy":4},"gains":{"energy":1}}},
                    "organizations":[org],
                })
            if "characters" in raw:
                raw["characters"][1].update(faction_ids=["sect"],daily_schedule=[] if not officer_here else [
                    {"id":"duty","start_minute":0,"end_minute":1440,"location_id":"hall","activity":"当值"}])
                if not officer_here:
                    raw["characters"].append({"id":"greeter","name":"值仪","role":"通传"})
            if "player_id" in raw and not officer_here:
                raw["speaker_id"] = "greeter"
                raw["present_ids"] = ["hero","greeter"]
            ans.content=json.dumps(raw,ensure_ascii=False)
            return ans
    monkeypatch.setattr(wcs,"OpenAICompatibleClient",Port)

def apply(draft):
    packet=draft["candidates"]["wcs_proposals"]
    world=draft["world"]
    world["world_bible"]["mechanics"].update(packet["mechanics"])
    for char in world["world_bible"]["characters"]:
        char["faction_ids"]=["sect"]
    return world

def test_existing_meeting_no_founding_root_requires_exact_review_and_settles(fake, monkeypatch):
    client, _, options = fake
    install(options, monkeypatch, required=True, formation=False, playable=True)
    _, draft = review(client)
    assert LIFE not in draft["candidates"]["wcs_proposals"]["mechanics"]
    assert confirm(client,draft).status_code == 409
    current = edit(client,draft,apply(draft))
    assert current["candidates"]["wcs_readiness"]["gameplay_requirements"][0]["status"] == "candidate_present"
    reply = confirm(client,current)
    assert reply.status_code == 200 and "accepted_missing_required" not in reply.json()
    path = "/api/sessions/" + reply.json()["session_id"]
    before = client.get(path).json()
    action = "组织 sect 会议"
    assert action in {a["command"] for a in client.get(path+"/ui-actions?institutions=true").json()["actions"]}
    req = {"player_action":action,"request_id":"valid-hall-meeting"}
    assert client.post(path+"/turns",json=req).status_code == 200
    after = client.get(path).json()
    assert after["turn_count"] == 1
    assert institution_effect(before["world_state"],after,action) == "meeting_held"
    assert client.post(path+"/turns",json=req).status_code == 409
    from app.database import create_database_backup, restore_database_backup
    assert restore_database_backup(create_database_backup()) == 1
    assert client.get(path).json() == after


@pytest.mark.parametrize("playable,officer_here", [(False,True),(True,False)])
def test_founding_root_never_substitutes_for_meeting_authority_or_presence(fake, monkeypatch, playable, officer_here):
    client, _, options = fake
    install(options, monkeypatch, required=True, formation=True, playable=playable, officer_here=officer_here)
    _, draft = review(client)
    current=edit(client,draft,apply(draft))
    assert LIFE in current["world"]["world_bible"]["mechanics"]
    assert current["candidates"]["wcs_readiness"]["gameplay_requirements"][0]["status"] == "missing"
    reply=confirm(client,current)
    assert reply.status_code==409 and reply.json()["detail"]["gaps"][0]["capability"]=="organization_meeting"
    assert client.get("/api/sessions").json()["sessions"] == []


def test_legacy_founding_requirement_still_needs_root(fake, monkeypatch):
    client, _, options = fake
    install(options, monkeypatch, required=True, formation=False, playable=True,cap="organization")
    _, draft = review(client)
    current=edit(client,draft,apply(draft))
    reply=confirm(client,current)
    assert reply.status_code==409 and reply.json()["detail"]["gaps"][0]["capability"]=="organization"
    assert client.get("/api/sessions").json()["sessions"] == []


@pytest.mark.parametrize("required", [False,True])
def test_harness_attempts_current_confirm_despite_pre_edit_warnings(fake, monkeypatch, tmp_path, required):
    client, _, options = fake
    install(options,monkeypatch,required=required,formation=False,playable=False)
    monkeypatch.setitem(audit.CASES,"test-world","御前可实际开会")
    monkeypatch.setattr(audit,"REPORT",tmp_path/"report.json")
    result={}
    if required:
        with pytest.raises(RuntimeError):
            audit.construction(client,"test-world",result)
        assert result["confirm_http"] == 409
        assert result["confirm_reject_code"] == "required_gameplay_missing"
        assert result["confirm_required_gaps"] == [{"capability":"organization_meeting","status":"missing"}]
        assert client.get("/api/sessions").json()["sessions"] == []
    else:
        sid=audit.construction(client,"test-world",result)
        assert result["confirm_http"] == 200 and result["opening_options"] == 3
        path=f"/api/sessions/{sid}"
        before=client.get(path).json()
        action="组织 sect 会议"
        assert action not in {a["command"] for a in client.get(path+"/ui-actions?institutions=true").json()["actions"]}
        response=client.post(path+"/turns",json={"player_action":action,"request_id":"denied-meeting"})
        assert response.status_code == 409
        assert client.get(path).json() == before
        assert before["turn_count"] == 0
    assert result["candidate_review_http"] == 200 and result["local_candidate_issue_count"] > 0


def test_org_trade_text_distinguishes_settled_cash_from_unknown_value():
    view={"name":"粮行","office":"掌柜","can_manage":False,"markets":[{
        "name":"粮市","resource":"粮","price":7,"phase":"committed","own_trade":{
            "side":"sell","quantity":6,"net":None,"points":0,"settled_gross_cash":12,"unit_price":2,
        }}],"known_events":[]}
    text=render_view(view)
    assert "出售6，成交单价2，实收货款12，净经营评价未知" in text and "None" not in text
    view["markets"][0]["own_trade"]=None
    assert "货款12" not in render_view(view)
