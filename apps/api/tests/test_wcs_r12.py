"""R1/R2: exact reference binding and compact design through real review/HTTP."""
import json
from copy import deepcopy
from types import SimpleNamespace

import pytest
from app.services import wcs_tasks as wcs
from app.services.wcs_reference_binding import bind_products,identity_catalogue
from app.services.wcs_design_compiler import compile_design
from app.services.wcs_pipeline import institution_candidate_issues
from app.services.oae_organization import CONFIG as OAE
from app.services.oae2_lifecycle import CONFIG as LIFE
from app.services import ame_market as ame,urs_rights as urs
from test_wcs_tasks import fake,start,req


def test_typed_reference_projection_matches_actual_700_retest_id_pattern():
    raw={"3":{"locations":[{"id":"loc_port"}]},
         "4":{"factions":[{"id":"faction_trade"}],"mechanics":{
             OAE:{"organizations":{"org_trade":{"assignments":{"npc_manager":"manager"},
                 "opportunities":{"work":{"location_id":"location_port","title":"org_trade"}}}}},
             LIFE:{"roots":{"org_trade":{"formation_rights":{"coholders":[{"holder":{"kind":"character","id":"char_manager"},"units":1}]}}}}},
             "initial_accounts":[{"entity_kind":"faction","entity_id":"org_trade","value":100}],
             "entities":[{"ref":{"kind":ame.KIND,"id":"market_port"},"components":{ame.CONFIG:{"data":{
                 "traders":[{"faction":"org_trade","actor":"char_manager","location_id":"location_port"}],
                 "credit":{"faction":"org_trade","actor":"char_manager"}}}}},
                 {"ref":{"kind":urs.KIND,"id":"rights_trade"},"components":{urs.CONFIG:{"data":{
                     "target":{"kind":"organization","id":"org_trade"},"holders":[{"holder":{"kind":"character","id":"char_manager"},"units":1}]}}}}]},
         "5":{"characters":[{"id":"npc_manager","faction_ids":["org_trade"]}],"relationships":[]}}
    original=deepcopy(raw)
    projected,report=bind_products(raw)
    assert raw==original
    assert not report["issues"],report
    assert projected["4"]["mechanics"][OAE]["organizations"]["faction_trade"]["opportunities"]["work"]=={"location_id":"loc_port","title":"org_trade"}
    assert list(projected["4"]["mechanics"][LIFE]["roots"])==["faction_trade"]
    assert projected["4"]["initial_accounts"][0]["entity_id"]=="faction_trade"
    assert projected["4"]["entities"][0]["components"][ame.CONFIG]["data"]["traders"][0]=={"faction":"faction_trade","actor":"npc_manager","location_id":"loc_port"}
    assert projected["4"]["entities"][1]["components"][urs.CONFIG]["data"]["target"]=={"kind":"faction","id":"faction_trade"}
    assert projected["5"]["characters"][0]["faction_ids"]==["faction_trade"]
    assert identity_catalogue(projected)["faction"]==["faction_trade"]
    assert bind_products(projected)==(projected,{"changes":[],"issues":[]})


def test_ambiguity_wrong_kind_and_key_collisions_are_not_guessed():
    raw={"4":{"factions":[{"id":"faction_trade"},{"id":"organization_trade"}],
              "mechanics":{OAE:{"organizations":{"org_trade":{}}}}}}
    p,r=bind_products(raw)
    assert p==raw and r["issues"][0]["code"]=="ambiguous_reference"
    raw["4"]["factions"].pop()
    raw["5"]={"characters":[{"id":"org_trade"}]}
    p,r=bind_products(raw)
    assert p==raw and r["issues"][0]["code"]=="wrong_kind"
    del raw["5"]
    raw["4"]["mechanics"][OAE]["organizations"]["faction_trade"]={}
    p,r=bind_products(raw)
    assert p==raw and not r["changes"]
    assert any(x["code"]=="alias_key_collision" for x in r["issues"])


def design():
    return {"attributes":{
        "energy":{"label":"精力","kind":"integer","default":50,"minimum":0,"maximum":100},
        "money":{"label":"资金","kind":"integer","default":0,"minimum":0,"maximum":100000,"unit":"yuan"},
        "skill":{"label":"技能","kind":"integer","default":0,"minimum":0,"maximum":100}},
        "actions":{"practice":{"label":"学习","minutes":15,"requirements":{"energy":2},"costs":{"energy":2},"gains":{"skill":1}},
                   "rest":{"label":"休整","minutes":60,"max_before":{"energy":90},"gains":{"energy":10}}},
        "organizations":[{"faction_id":"org_sect","offices":{"manager":{"title":"负责人","actions":["trade","internal_reform","other"]}},
             "members":{"mentor":"manager"},"formation":{"kinds":["organization"],"transferable_attributes":["money"],
                 "formation_kind":"organization","rights":["ownership","revenue"],"representative_office":"manager",
                 "mode":"share","initial_units":100,"resource_attribute":"money","initial_amount":5,"reserve":10},
             "opportunities":{"work":{"title":"加工资源","location_id":"hall","action":"other","minutes":30,
                 "inputs":{"raw":1},"outputs":{"goods":2},"demand":{"goods":90},"values":{"raw":1,"goods":2}}},
             "merit":{"nomination_minimum":10}}],
        "markets":[{"id":"market_port","name":"市场","resource":"goods","cash_attribute":"money","period_minutes":15,
             "initial_cash":100,"cash_capacity":1000,"initial_stock":0,"stock_capacity":100,
             "demand":3,"base_price":2,"min_price":2,"max_price":2,
             "traders":[{"faction":"org_sect","actor":"mentor","side":"sell","quantity":3,"limit_price":2}],
             "background":{"production":10},
             "research":{"region_id":"mount","carrying_capacity":100,"household_need_bp":1000,
                 "cohorts":[{"id":"population","initial":10}],
                 "knowledge":{"material_per_period":1,"materials_required":2,"yield_bonus_bp":1000}},
             "credit":{"faction":"org_sect","actor":"mentor","principal":10,"draw_below_cash":21,
                 "interest_bp":2000,"delay_periods":1,"installment":7}}],
        "rights":[{"id":"rights_sect","name":"权益","target":{"kind":"faction","id":"org_sect"},"mode":"share",
             "rights":["ownership","revenue"],"holders":[{"holder":{"kind":"character","id":"hero"},"units":60},
                 {"holder":{"kind":"character","id":"mentor"},"units":40}],"transfer_rule":"consent","cash_attribute":"money"}],
        "initial_accounts":[{"entity_kind":"character","entity_id":"hero","attribute_id":"money","value":5000},
             {"entity_kind":"faction","entity_id":"org_sect","attribute_id":"money","value":50}]}


def test_compact_reporting_line_requires_explicit_review_and_native_checks(fake,monkeypatch):
    from app.database import get_connection
    from app.services import story_director
    from test_structured_actions import saved_options,saved_turn
    monkeypatch.delenv("EDEN_API_KEY",raising=False)
    monkeypatch.delenv("EDEN_TEST_API_KEY",raising=False)
    monkeypatch.setattr(story_director,"OpenAICompatibleClient",lambda: SimpleNamespace(configured=False))
    client,calls,_=fake
    class Port(wcs.OpenAICompatibleClient):
        async def complete(self,messages,*,max_tokens):
            result=await super().complete(messages,max_tokens=max_tokens)
            raw=json.loads(result.content)
            if "factions" in raw:
                compact={k:v for k,v in design().items() if k in {"attributes","actions"}}
                compact["organizations"]=[{"faction_id":"sect","offices":{
                    "elder":{"title":"长老","rank":80},
                    "student":{"title":"弟子","rank":10,"reports_to":"elder"}},
                    "members":{"hero":"student","mentor":"elder"}}]
                raw.update(mechanics={},design=compact)
            if "characters" in raw:
                raw["characters"][1]["faction_ids"]=["sect"]
            return SimpleNamespace(content=json.dumps(raw),usage=result.usage,model=result.model)
    monkeypatch.setattr(wcs,"OpenAICompatibleClient",Port)
    task=start(client)
    assert task["status"]=="completed"
    entry="/api/worlds/construction/"+task["task_id"]+"/review"
    draft=client.post(entry,json={}).json()
    proposals=draft["candidates"]["wcs_proposals"]
    assert not proposals["local_candidate_issues"]
    assert proposals["opening_rule_preview"]["count"]==2
    assert OAE not in draft["world"]["world_bible"]["mechanics"]
    world=deepcopy(draft["world"])
    bible=world["world_bible"]
    bible["mechanics"]=proposals["mechanics"]
    org=bible["mechanics"][OAE]["organizations"]["sect"]
    assert org["institution"]=={} and org["offices"]["student"]["reports_to"]=="elder"
    for character in bible["characters"]:
        assert not character.get("faction_ids")
        character["faction_ids"]=["sect"]
    path="/api/worlds/review/"+draft["draft_id"]
    def edit(candidate):
        return client.post(path+"/edit",json={"world":candidate,"expected_revision_id":draft["revision"]["revision_id"]})
    for change in ("equal_rank","unknown_office","missing_membership","missing_institution"):
        bad=deepcopy(world)
        bad_org=bad["world_bible"]["mechanics"][OAE]["organizations"]["sect"]
        if change=="equal_rank":
            bad_org["offices"]["elder"]["rank"]=10
        elif change=="unknown_office":
            bad_org["offices"]["student"]["reports_to"]="absent"
        elif change=="missing_membership":
            bad["world_bible"]["characters"][1]["faction_ids"]=[]
        else:
            del bad_org["institution"]
        rejected=edit(bad)
        assert rejected.status_code==409 and rejected.json()["detail"]=="组织层级、初始职位或权限引用无效。"
        assert client.post(entry,json={}).json()==draft
    accepted=edit(world)
    assert accepted.status_code==200,accepted.text
    with get_connection() as db:
        assert db.execute("SELECT count(*) FROM game_sessions").fetchone()[0]==0
    confirmed=client.post(path+"/confirm",json={"expected_revision_id":accepted.json()["revision"]["revision_id"],"confirmed":True})
    assert confirmed.status_code==200,confirmed.text
    sid=confirmed.json()["session_id"]
    endpoint="/api/sessions/"+sid
    before=client.get(endpoint).json()["world_state"]
    selection=next(row["selection"] for row in saved_options(client,sid)["options"] if row["selection"]["action_id"]=="practice")
    turn=saved_turn(client,sid,selection)
    assert turn.status_code==200,turn.text
    after=client.get(endpoint).json()["world_state"]
    assert after["turn_index"]==before["turn_index"]+1
    assert after["minute_of_day"]==before["minute_of_day"]+15
    player=after["entity_attributes"]["character:hero"]
    assert (player["energy"],player["skill"])==(48,1)
    assert sum(e["id"]==f"turn-{after['turn_index']}-rule-practice" for e in after["events"])==1
    assert saved_turn(client,sid,selection,request_id="repeat").status_code==409
    assert client.get(endpoint).json()["world_state"]==after and len(calls)==7


@pytest.mark.parametrize("genre",["现代商业","古代朝堂","修仙宗门","校园","科幻"])
def test_compact_design_real_wcs_review_and_local_execution(fake,monkeypatch,genre):
    # Neither the construction fixture nor its saved-turn proof may contact a live provider.
    monkeypatch.delenv("EDEN_API_KEY",raising=False)
    monkeypatch.delenv("EDEN_TEST_API_KEY",raising=False)
    from app.services import story_director
    monkeypatch.setattr(story_director, "OpenAICompatibleClient", lambda: SimpleNamespace(configured=False))
    client,calls,options=fake
    original=wcs.OpenAICompatibleClient
    class Port(original):
        async def complete(self,messages,*,max_tokens):
            result=await super().complete(messages,max_tokens=max_tokens)
            raw=json.loads(result.content)
            if len(calls)==1:
                raw["capabilities"]=["organization","market","rights","technology","finance","long_projects","recovery"]
            if len(calls)==2:
                raw["genre"]=genre
            if len(calls)==4:
                raw["mechanics"]={}
                raw["factions"][0].update(id="faction_sect",resources=["raw","goods"])
                raw["design"]=design()
            if len(calls)==5:
                raw["characters"][0]["faction_ids"]=["org_sect"]
                raw["characters"][1].update(faction_ids=["faction_sect"],simulation_tier="core",
                    daily_schedule=[{"id":"duty","start_minute":0,"end_minute":1440,"location_id":"hall","activity":"经营"}])
                raw["relationships"][0]["target_id"]="org_sect"
            if len(calls)==6:
                raw={"issues":[],"repair_stage":None,"repair":None}
            return SimpleNamespace(content=json.dumps(raw,ensure_ascii=False),usage=result.usage,model=result.model)
    monkeypatch.setattr(wcs,"OpenAICompatibleClient",Port)
    t=start(client,req(id={"现代商业":"d","古代朝堂":"e","修仙宗门":"f","校园":"a","科幻":"b"}[genre]*32))
    assert t["status"]=="completed",t
    assert t["stages"][3]["product"]["design"]["organizations"][0]["faction_id"]=="org_sect"
    draft=client.post("/api/worlds/construction/"+t["task_id"]+"/review",json={}).json()
    proposals=draft["candidates"]["wcs_proposals"]
    assert proposals["configuration_source"]=="compact_design"
    assert not proposals["local_candidate_issues"],proposals["local_candidate_issues"]
    assert proposals["reference_binding"]["changes"]
    assert all(r["status"]=="candidate_present" for r in proposals["capability_coverage"]),proposals["capability_coverage"]
    assert proposals["opening_rule_preview"]["count"]==2
    w=draft["world"]
    assert w["world_bible"]["mechanics"]=={"version":1,"attributes":{},"actions":{}}
    assert not w["world_bible"]["entities"] and "initial_accounts" not in w
    w["world_bible"]["mechanics"]=proposals["mechanics"]
    w["world_bible"]["entities"]=proposals["entities"]
    w["initial_accounts"]=proposals["initial_accounts"]
    linked=genre in {"现代商业","古代朝堂"}
    if linked:
        organization=w["world_bible"]["mechanics"][OAE]["organizations"]["faction_sect"]
        assert "institution" not in organization  # No reporting lines, unchanged native shape.
        organization["offices"]["convener"]={"title":"议事召集人","actions":["internal_reform"]}
        organization["assignments"]["hero"]="convener"
        rights=next(e for e in w["world_bible"]["entities"] if e["ref"]["id"]=="rights_sect")
        rights["components"][urs.CONFIG]["data"]["terms"]={
            "w3_sale":{"operation":"transfer","source":{"kind":"character","id":"mentor"},
                       "recipient":{"kind":"character","id":"hero"},"units":10,"cash":8,
                       "npc_values":{"mentor":50}}}
    for c in w["world_bible"]["characters"]:
        c["faction_ids"]=["faction_sect"]
    path="/api/worlds/review/"+draft["draft_id"]
    edit=client.post(path+"/edit",json={"world":w,"expected_revision_id":draft["revision"]["revision_id"]})
    assert edit.status_code==200,edit.text
    confirmed=client.post(path+"/confirm",json={"expected_revision_id":edit.json()["revision"]["revision_id"],"confirmed":True})
    assert confirmed.status_code==200,confirmed.text
    from app.repositories.sessions import get_session
    saved=get_session(confirmed.json()["session_id"])
    world,state=saved["world"],saved["world_state"]
    assert state.entity_attributes["character:hero"]["money"]==5000
    assert state.entity_attributes["character:mentor"]["money"]==0
    assert state.entity_attributes["faction:faction_sect"]["money"]==50
    assert ame.configurations(world) and urs.configurations(world)
    from app.services.oae2_lifecycle import configured
    assert configured(world)
    from app.services.state_transition import StateTransitionService as F3
    from app.schemas import StateDelta
    out=F3.apply_with_outcome(world,state,StateDelta(time_advance_minutes=15),state.turn_index+1)
    assert out.status=="accepted",out.warnings
    settled=F3.apply_ame_market_periods(world,state,out.state)
    entity,spec,_,fp=ame.configurations(world)["market_port"]
    pool=ame._pool(settled,entity,spec,fp)
    assert pool.last is not None and pool.last.turn==settled.turn_index
    assert len(calls)==7

    # The same WCS world must expose a real natural-language entry after review,
    # and only explicit confirmation may execute and persist the action.
    from test_structured_actions import natural_confirmation, saved_options, saved_turn
    sid=confirmed.json()["session_id"]
    if linked:
        from fractions import Fraction
        from app.domain.entities import EntityRef
        hero=EntityRef(kind="character",id="hero")
        mentor=EntityRef(kind="character",id="mentor")
        faction=EntityRef(kind="faction",id="faction_sect")
        endpoint=f"/api/sessions/{sid}"
        def submit(action, token, code=200):
            response=client.post(endpoint+"/turns",json={"player_action":action,"request_id":token})
            assert response.status_code==code,response.text
            return response.json()

        # Impersonation must not sign the other party's clause or move resources.
        denied=submit("权益 同意 rights_sect w3_sale character:mentor","w3-forged",409)
        assert denied["detail"]=="当前状态无法通过回合校验，本回合未提交。"
        assert get_session(sid)["world_state"]==state
        from scripts.f10_turn_evidence import institution_effect
        sign=submit("权益 同意 rights_sect w3_sale character:hero","w3-human-sign")
        signed=client.get(endpoint).json()
        assert institution_effect(state.model_dump(mode="json"),signed,
                                  "权益 同意 rights_sect w3_sale character:hero")=="signature_receipt_only"
        assert institution_effect(state.model_dump(mode="json"),signed,
                                  "权益 同意 rights_sect not-this-term character:hero")=="expected_receipt_missing"
        pending=get_session(sid)["world_state"]
        assert sign["world_state"]["turn_index"]==state.turn_index+1
        assert (pending.day_index,pending.minute_of_day)==(state.day_index,state.minute_of_day)
        assert urs.direct_fraction(world,pending,hero,faction,"ownership")==Fraction(3,5)
        assert pending.entity_attributes==state.entity_attributes
        state=pending

    option=next(row for row in saved_options(client,sid)["options"]
                if row["selection"]["action_id"]=="practice")
    selection=natural_confirmation(client,world,state.model_dump(mode="json"),option,sid=sid,request_id="w3-preview")
    turn=saved_turn(client,sid,selection,request_id="w3-confirm")
    assert turn.status_code==200,turn.text
    payload=turn.json()
    assert payload["model"]=="local-rule-engine"
    after=get_session(sid)["world_state"]
    assert after.turn_index==state.turn_index+1
    player=after.entity_attributes["character:hero"]
    assert (player["energy"],player["skill"])==(48,1)
    assert any(event.id==f"turn-{after.turn_index}-rule-practice" for event in after.events)
    assert saved_turn(client,sid,selection,request_id="w3-repeat").status_code==409
    assert get_session(sid)["world_state"]==after

    if linked:
        # The exact action actually reached the AME clock and independent
        # rights consumer in this same F5-reviewed save, not a detached probe.
        actual=ame._pool(after,entity,spec,fp).last
        assert actual is not None and actual.period==1
        assert actual.turn==after.turn_index
        assert urs.direct_fraction(world,after,hero,faction,"ownership")==Fraction(7,10)
        assert urs.direct_fraction(world,after,mentor,faction,"ownership")==Fraction(3,10)
        assert after.entity_attributes[hero.storage_key]["money"]==4992
        assert after.entity_attributes[mentor.storage_key]["money"]==8
        from app.services import urs_transactions
        _,_,journals=urs_transactions._read(world,after)
        receipts=[entry for entry in journals["rights_sect"] if entry.term=="w3_sale"]
        assert [(entry.actor,entry.settled) for entry in receipts]==[("hero",False),("mentor",True)]

        # The separate player role provides meeting authority; being a rights
        # holder did not provide the mentor's signature or trading authority.
        submit("组织 faction_sect 会议","w3-convene")
        final=get_session(sid)["world_state"]
        assert final.turn_index==after.turn_index+1
        assert any(e.id.startswith("oae-player-") and "会议" in e.summary for e in final.events)
        restored=client.get(endpoint)
        assert restored.status_code==200,restored.text
        assert restored.json()["world_state"]==final.model_dump(mode="json")
        assert institution_effect(after.model_dump(mode="json"),restored.json(),
                                  "组织 faction_sect 会议")=="meeting_held"
        assert institution_effect(after.model_dump(mode="json"),restored.json(),
                                  "组织 another 会议")=="expected_receipt_missing"
        assert urs.direct_fraction(world,final,hero,faction,"ownership")==Fraction(7,10)
        assert final.entity_attributes[hero.storage_key]["money"]==4992
        # Exercise real restore, not merely a reread in the same SQLite
        # generation. The review receipt and replay fences must survive.
        from app.database import create_database_backup, restore_database_backup
        reviewed_receipt=get_session(sid)["world_review"]
        assert reviewed_receipt.confirmed_revision_id==edit.json()["revision"]["revision_id"]
        restore_database_backup(create_database_backup())
        reloaded=get_session(sid)
        assert reloaded["world_state"]==final
        assert reloaded["world_review"]==reviewed_receipt
        replay=submit("权益 同意 rights_sect w3_sale character:hero","w3-human-sign",409)
        assert replay["detail"]["code"]=="request_already_committed"
        assert get_session(sid)["world_state"]==final


def test_compiler_rejects_unsupported_parameters_without_silent_fallback():
    from app.services.wcs_design_compiler import compile_institutions
    bad=design()
    bad["actions"]["practice"]["gains"]={"unknown":1}
    with pytest.raises(ValueError):
        compile_design(bad)
    bad=design()
    bad["actions"]["practice"]["costs"]={"energy":-2}
    with pytest.raises(ValueError):
        compile_design(bad)
    bad=design()
    bad["markets"][0]["traders"].append(deepcopy(bad["markets"][0]["traders"][0]))
    with pytest.raises(ValueError):
        compile_design(bad)
    with pytest.raises(ValueError):
        compile_institutions({"design":design(),"mechanics":{"version":1}})
