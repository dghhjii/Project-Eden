"""URC01: finite configuration selection and actual WCS consumers."""
import json
from copy import deepcopy
from types import SimpleNamespace

import pytest

from app.services import wcs_tasks as wcs
from app.services import ame_market as ame, urs_rights as urs
from app.services.oae2_lifecycle import CONFIG as LIFE
from app.services.oae_organization import CONFIG as OAE
from app.services.npl_capability_registry import CAPABILITIES
from app.services.urc_catalogue import (TEMPLATES, capability_catalogue, catalogue_digest,
    template_catalogue, choice_records, apply_templates)
from app.services.wcs_design_compiler import compile_design
from test_wcs_tasks import fake, start, req
from test_wcs_r12 import design


def selection(template,target,option):
    return {"template_id":template,"target_id":target,"option_id":option}


def configured_design():
    d=design()
    d["markets"][0].pop("period_minutes")
    d["markets"][0]["credit"].pop("delay_periods")
    d["rights"][0].pop("transfer_rule")
    d["template_selections"]=[
        selection("market.cadence","market_port","hour"),
        selection("market.credit_delay","market_port","three"),
        selection("organization.formation_interval","org_sect","day"),
        selection("organization.formation_autonomy","org_sect","manual"),
        selection("organization.merit_visibility","org_sect","restricted"),
        selection("rights.transfer_policy","rights_sect","consent")]
    return d


def test_inventory_reuses_actual_registry_and_has_no_dangling_dependencies():
    rows=capability_catalogue()
    byid={r["id"]:r for r in rows}
    assert len(byid)==len(rows)
    assert len(rows)>=50
    for (family,op),definition in CAPABILITIES.items():
        r=byid[f"npl.{family}.{op}"]
        assert r["enabled"]==definition.enabled
        assert r["versions"]==list(definition.versions)
        assert r["runtime_authority"]==definition.authority
    for row in [*rows,*template_catalogue()]:
        assert all(x in byid for x in row["dependencies"])
        assert row["review_required"] is True
    assert len(TEMPLATES)==15
    assert len(catalogue_digest())==64 and catalogue_digest()==catalogue_digest()


def test_selected_templates_compile_to_actual_native_fields_without_inventing_assets():
    d=configured_design()
    before=deepcopy(d)
    mechanics,entities,accounts=compile_design(d)
    assert d==before
    m=ame.Market.model_validate(entities[0]["components"][ame.CONFIG]["data"])
    r=urs.RightsPool.model_validate(entities[1]["components"][urs.CONFIG]["data"])
    assert m.period_minutes==60 and m.credit.delay_periods==3
    assert m.initial_cash==100 and m.traders[0].actor=="mentor"
    assert r.transfer_rule=="consent" and r.issued_units==100
    assert mechanics[LIFE]["roots"]["org_sect"]["interval_minutes"]==1440
    assert mechanics[LIFE]["roots"]["org_sect"]["autonomous"] is False
    assert mechanics[OAE]["organizations"]["org_sect"]["merit"]["report_to_members"] is False
    assert [(a["entity_id"],a["value"]) for a in accounts]==[("hero",5000),("org_sect",50)]


@pytest.mark.parametrize("invalid",[
    selection("unknown","market_port","hour"),
    selection("market.cadence","market_port","invented"),
    selection("market.cadence","absent","hour"),
    selection("organization.governance_mode","org_sect","vote"),
])
def test_unbound_unknown_or_missing_policy_selection_is_rejected(invalid):
    d=design()
    with pytest.raises(ValueError):
        apply_templates(d,[invalid])


def test_explicit_values_and_duplicate_targets_cannot_be_overridden():
    d=design()
    with pytest.raises(ValueError,match="conflicts"):
        compile_design({**d,"template_selections":[selection("market.cadence","market_port","hour")]})
    d["markets"][0].pop("period_minutes")
    s=selection("market.cadence","market_port","hour")
    with pytest.raises(ValueError,match="duplicate URC"):
        apply_templates(d,[s,s])
    d["markets"].append(deepcopy(d["markets"][0]))
    with pytest.raises(ValueError,match="ambiguous"):
        apply_templates(d,[s])


def test_choices_only_offer_unset_fields_on_actual_policy_targets():
    d=design()
    d["markets"][0].pop("period_minutes")
    records=choice_records(d)
    keys={(r["template_id"],r["target_id"]) for r in records}
    assert ("market.cadence","market_port") in keys
    assert ("organization.governance_mode","org_sect") not in keys
    assert ("rights.transfer_policy","rights_sect") not in keys
    assert all(2<=len(r["options"])<=20 for r in records)
    d["template_selections"]=[selection("market.cadence","market_port","hour")]
    assert ("market.cadence","market_port") not in {(r["template_id"],r["target_id"]) for r in choice_records(d)}


def test_urc_selected_cadence_reaches_real_review_and_market_period(fake,monkeypatch):
    client,calls,_=fake
    original=wcs.OpenAICompatibleClient
    class Port(original):
        async def complete(self,messages,*,max_tokens):
            result=await super().complete(messages,max_tokens=max_tokens)
            raw=json.loads(result.content)
            if len(calls)==4:
                contracts=json.loads(messages[-1]["content"])["review_candidate_contracts"]
                assert contracts["urc_templates"]["version"]==2
                raw["mechanics"]={}
                raw["factions"][0].update(id="faction_sect",resources=["raw","goods"])
                raw["design"]=configured_design()
            if len(calls)==5:
                raw["characters"][0]["faction_ids"]=["org_sect"]
                raw["characters"][1].update(faction_ids=["faction_sect"],simulation_tier="core",
                    daily_schedule=[{"id":"duty","start_minute":0,"end_minute":1440,"location_id":"hall","activity":"经营"}])
                raw["relationships"][0]["target_id"]="org_sect"
            if len(calls)==6:
                raw={"issues":[],"repair_stage":None,"repair":None}
            return SimpleNamespace(content=json.dumps(raw,ensure_ascii=False),usage=result.usage,model=result.model)
    monkeypatch.setattr(wcs,"OpenAICompatibleClient",Port)
    t=start(client,req(id="f"*32))
    assert t["status"]=="completed",t
    draft=client.post("/api/worlds/construction/"+t["task_id"]+"/review",json={}).json()
    proposal=draft["candidates"]["wcs_proposals"]
    assert proposal["urc_template_selections"]==configured_design()["template_selections"]
    assert not proposal["local_candidate_issues"],proposal["local_candidate_issues"]
    world=draft["world"]
    assert not world["world_bible"]["entities"]
    world["world_bible"]["mechanics"]=proposal["mechanics"]
    world["world_bible"]["entities"]=proposal["entities"]
    world["initial_accounts"]=proposal["initial_accounts"]
    for c in world["world_bible"]["characters"]:
        c["faction_ids"]=["faction_sect"]
    path="/api/worlds/review/"+draft["draft_id"]
    edit=client.post(path+"/edit",json={"world":world,"expected_revision_id":draft["revision"]["revision_id"]})
    assert edit.status_code==200,edit.text
    confirm=client.post(path+"/confirm",json={"expected_revision_id":edit.json()["revision"]["revision_id"],"confirmed":True})
    assert confirm.status_code==200,confirm.text
    from app.repositories.sessions import get_session
    from app.services.state_transition import StateTransitionService as F3
    from app.schemas import StateDelta
    saved=get_session(confirm.json()["session_id"])
    world,state=saved["world"],saved["world_state"]
    entity,spec,_,fp=ame.configurations(world)["market_port"]
    assert spec.period_minutes==60
    out=F3.apply_with_outcome(world,state,StateDelta(time_advance_minutes=15),state.turn_index+1)
    assert out.status=="accepted",out.warnings
    settled=F3.apply_ame_market_periods(world,state,out.state)
    assert ame._pool(settled,entity,spec,fp).last is None
    out2=F3.apply_with_outcome(world,settled,StateDelta(time_advance_minutes=45),settled.turn_index+1)
    assert out2.status=="accepted",out2.warnings
    settled2=F3.apply_ame_market_periods(world,settled,out2.state)
    assert ame._pool(settled2,entity,spec,fp).last is not None
    assert len(calls)==7


def test_governance_and_formation_presets_compile_to_native_policy():
    d=design()
    d["organizations"][0]["governance"]={"mode":"vote","offices":["manager"]}
    d["template_selections"]=[
        selection("organization.voting_duration","org_sect","six_hours"),
        selection("organization.approval_threshold","org_sect","two_thirds"),
        selection("organization.quorum","org_sect","all"),
        selection("organization.formation_capacity","org_sect","eight")]
    mechanics,_,_=compile_design(d)
    from app.services.oae2_governance import GovernancePolicy
    governance=GovernancePolicy.model_validate(mechanics[OAE]["organizations"]["org_sect"]["governance"])
    assert (governance.voting_minutes,governance.approval_bp,governance.quorum_bp)==(360,6667,10000)
    assert mechanics[LIFE]["roots"]["org_sect"]["max_children"]==8
