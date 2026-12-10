"""700-round regression: synthetic world only, no paid providers."""
from copy import deepcopy
import pytest
from app.schemas import StateDelta, WorldEventProposal
from app.services.state_transition import StateTransitionService as F3
from app.services.wcr_construction import recovery_candidates, capability_coverage
from app.services.director_system_context import unsettled_completed_finance, annotate_unsettled_finance
from test_oae2_lifecycle import case
from test_oae_operations import OPENING


def stamina_mechanics():
    return {"version":1,"attributes":{
        "energy":{"kind":"integer","label":"精力","default":60,"minimum":0,"maximum":100},
        "capital":{"kind":"integer","label":"启动资金","default":5000,"minimum":0,"maximum":100000,"unit":"yuan"}},
        "actions":{"work":{"label":"工作","minutes":30,"conditions":[{"attribute":"energy","op":"gte","value":5}],
            "costs":[{"attribute":"energy","op":"add","value":-5}]}}}


def test_exhaustion_has_bounded_review_candidate_without_mutation():
    source=stamina_mechanics()
    before=deepcopy(source)
    reviewed,rows=recovery_candidates(source)
    assert source==before
    assert len(rows)==1 and rows[0]["attribute"]=="energy"
    assert rows[0]["status"]=="pending_review"
    assert reviewed["attributes"]==source["attributes"]
    rule=reviewed["actions"]["wcr_recover_energy"]
    assert rule["minutes"]==120 and rule["success_effects"][0]["value"]==10
    assert rule["conditions"][0]["value"]==90
    assert recovery_candidates(reviewed)==(reviewed,[])
    # A capital balance is never considered replenishable stamina.
    source["actions"]["work"]["costs"].append({"attribute":"capital","op":"add","value":-5})
    assert len(recovery_candidates(source)[1])==1


def test_recovery_rule_is_available_when_work_blocked():
    from app.services.structured_actions import catalogue_page
    from app.services.state_engine import create_initial_world_state
    w,_=case()
    w.world_bible.mechanics=recovery_candidates(stamina_mechanics())[0]
    w.world_bible.entities=[]
    s=create_initial_world_state(w,OPENING)
    s.entity_attributes["character:hero"]["energy"]=1
    ordinary,_,_=catalogue_page(w,s,("test","detached"))
    ids={o.selection.action_id for o in ordinary}
    assert "wcr_recover_energy" in ids
    assert "work" not in ids


def test_financial_claim_requires_real_settlement_even_with_matching_unit():
    w,s=case()
    w.world_bible.mechanics["attributes"]["money"]["unit"]="yuan"
    for text in ("公司已收到720元。","公司现钱当场点清五百七十五元。","一百一十四元退款放进内袋。"):
        assert unsettled_completed_finance(w,text),text
        event=WorldEventProposal(id="unsupported-payment",summary=text,location_id="port",
            participant_character_ids=["hero"],known_by_character_ids=["hero"])
        result=F3.apply_with_outcome(w,s,StateDelta(time_advance_minutes=0,events=[event]),s.turn_index+1)
        assert result.status=="accepted",result.warnings
        assert not any(e.summary==text for e in result.state.events)
        assert result.state.entity_attributes==s.entity_attributes
        assert any("结算回执" in warning for warning in result.warnings)
    assert not unsettled_completed_finance(w,"拟议现金三万元出资，尚未支付。")
    assert not unsettled_completed_finance(w,"报价720元。")
    turn=OPENING.model_copy(update={"narration":"公司已收到720元。","dialogue":"商议下一步。"})
    assert "公司已收到720元" not in annotate_unsettled_finance(w,turn).narration


def test_capability_gap_is_not_a_granted_system():
    w,_=case()
    w.world_bible.mechanics=stamina_mechanics()
    w.world_bible.entities=[]
    rows=capability_coverage(["organization","market","rights","technology","finance","recovery"],w)
    assert all(r["status"]=="missing" and r["authority"]=="pending_review" for r in rows)
    w.world_bible.mechanics=recovery_candidates(w.world_bible.mechanics)[0]
    assert capability_coverage(["recovery"],w)[0]["status"]=="candidate_present"
