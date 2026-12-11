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
    assert rule["minutes"]==60 and rule["success_effects"][0]["value"]==10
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


@pytest.mark.parametrize("genre",["现代企业","古代朝堂"])
def test_reviewed_opening_accounts_are_not_reapplied_to_live_state(genre):
    from app.schemas import ReviewedInitialAccount
    from app.services.state_engine import create_initial_world_state
    from app.services.state_transition import migrate_world_state
    from app.services.wcr_construction import opening_account_issues
    w,_=case(genre,autonomous=False)
    w.world_bible.mechanics=stamina_mechanics()
    w.world_bible.entities=[]
    assert "initial_accounts" not in w.model_dump(mode="json")
    assert opening_account_issues(w)
    w.world_bible.mechanics["attributes"]["capital"]["default"]=0
    w.initial_accounts=[ReviewedInitialAccount(entity_kind="character",entity_id="hero",attribute_id="capital",value=5000),
        ReviewedInitialAccount(entity_kind="faction",entity_id="guild",attribute_id="capital",value=20000)]
    s=create_initial_world_state(w,OPENING)
    assert s.entity_attributes["character:hero"]["capital"]==5000
    assert s.entity_attributes["character:mira"]["capital"]==0
    assert s.entity_attributes["faction:guild"]["capital"]==20000
    s.entity_attributes["character:hero"]["capital"]=4900
    restored,_=migrate_world_state(w,s.model_dump(mode="json"))
    assert restored.entity_attributes["character:hero"]["capital"]==4900
    result=F3.apply_with_outcome(w,restored,StateDelta(time_advance_minutes=15),restored.turn_index+1)
    assert result.status=="accepted"
    assert result.state.entity_attributes["character:hero"]["capital"]==4900
    for bad in (
        ReviewedInitialAccount(entity_kind="character",entity_id="ghost",attribute_id="capital",value=1),
        ReviewedInitialAccount(entity_kind="character",entity_id="hero",attribute_id="energy",value=1),
        ReviewedInitialAccount(entity_kind="character",entity_id="hero",attribute_id="capital",value=100001),
        w.initial_accounts[0],
    ):
        forged=w.model_copy(deep=True)
        forged.initial_accounts.append(bad)
        with pytest.raises(ValueError):
            create_initial_world_state(forged,OPENING)


def test_pacing_uses_exact_saved_scene_fields_and_private_task_boundary():
    from app.services.director_system_context import pacing_hints,recovery_choices
    from app.schemas import WorldTaskRecord
    from app.services.state_engine import create_initial_world_state
    from app.services.ui_actions import local_turn
    w,_=case(autonomous=False)
    w.world_bible.mechanics=recovery_candidates(stamina_mechanics())[0]
    w.world_bible.entities=[]
    s=create_initial_world_state(w,OPENING)
    s.turn_index=10
    s.entity_attributes["character:hero"]["energy"]=1
    s.tasks=[WorldTaskRecord(id="public",title="完成研究",owner_character_ids=["hero"],created_turn=1,updated_turn=2),
             WorldTaskRecord(id="secret",title="私人计划",owner_character_ids=["mira"],created_turn=1,updated_turn=2)]
    history=tuple({"turn":n,"action":"检查同一份文件","narration":"你再次检查同一份文件，仍然没有发现不同的信息。"} for n in range(5,10))
    hint=pacing_hints(w,s,history)
    assert hint["repeated_action_count"]==5
    assert hint["stagnation_hint"]
    assert [t["task_id"] for t in hint["stalled_player_tasks"]]==["public"]
    assert pacing_hints(w,s,[{"turn":11,"action":"future","narration":"future"}])["repeated_action_count"]==0
    frozen=s.model_dump_json()
    candidates=recovery_choices(w,s,stagnant=True)
    assert any(c.id=="wcr-recovery-wcr_recover_energy" for c in candidates)
    waits=[c for c in candidates if c.intent=="wait"]
    assert len(waits)==2
    _,delta=local_turn(w,s,waits[-1].label)
    assert delta.time_advance_minutes==360
    assert s.model_dump_json()==frozen


def test_story_repair_counts_each_attempt_and_never_replays_partial_delta(monkeypatch):
    import asyncio,json
    from app.services.story_director import direct_story_turn
    from app.services.completion_port import CompletionResponseError,ModelResult
    from app.services.budget_manager import prepare_runtime_budget
    from app.domain.runtime import SessionRuntimeMetadata
    from app.compat.legacy_runtime import project_runtime_metadata_to_legacy_state
    from app.schemas import GameTurnRequest
    monkeypatch.setenv("EDEN_BUDGET_ENABLED","true")
    monkeypatch.setenv("EDEN_SESSION_BUDGET_USD","1")
    monkeypatch.setenv("EDEN_PRIMARY_INPUT_USD_PER_MILLION","1")
    monkeypatch.setenv("EDEN_PRIMARY_OUTPUT_USD_PER_MILLION","2")
    monkeypatch.setenv("EDEN_PRIMARY_MAX_OUTPUT_TOKENS","8192")
    w,s=case(autonomous=False)
    meta=prepare_runtime_budget(SessionRuntimeMetadata(),s.turn_index)
    s=project_runtime_metadata_to_legacy_state(s,meta)
    req=GameTurnRequest(world=w,world_state=s,player_action="检查现有工作")
    frozen=req.world_state.model_dump_json()
    calls=[]
    class Port:
        configured=True
        model="synthetic"
        async def complete(self,messages,*,max_tokens=None):
            calls.append((messages,max_tokens))
            if len(calls)==1:
                raise CompletionResponseError("truncated",model=self.model,usage={"prompt_tokens":120,"completion_tokens":8192})
            return ModelResult(json.dumps({"turn":OPENING.model_dump(mode="json"),
                "state_delta":{"time_advance_minutes":15}},ensure_ascii=False),self.model,
                {"prompt_tokens":100,"completion_tokens":40})
    turn,delta,model,cache=asyncio.run(direct_story_turn(req,runtime_metadata=meta,completion_client=Port()))
    assert model=="synthetic" and delta.time_advance_minutes==15
    assert len(calls)==len(cache.attempts)==2
    assert cache.attempts[0].usage["completion_tokens"]==8192
    assert cache.attempts[1].usage["completion_tokens"]==40
    assert "上次模型响应未完整闭合" in calls[1][0][-2]["content"]
    assert req.world_state.model_dump_json()==frozen and meta.total_calls==0


def test_story_repair_does_not_retry_unpriced_or_disabled_budget(monkeypatch):
    import asyncio
    from app.services.story_director import direct_story_turn
    from app.services.completion_port import CompletionResponseError
    from app.schemas import GameTurnRequest
    monkeypatch.setenv("EDEN_BUDGET_ENABLED","false")
    w,s=case(autonomous=False)
    calls=[]
    class Port:
        configured=True
        model="synthetic"
        async def complete(self,messages,*,max_tokens=None):
            calls.append(1)
            raise CompletionResponseError("truncated",model=self.model,usage={})
    result=asyncio.run(direct_story_turn(GameTurnRequest(world=w,world_state=s,player_action="观察"),completion_client=Port()))
    assert len(calls)==1 and result[2]=="local-fallback"
    assert len(result[3].attempts)==1
