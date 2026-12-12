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
    w.world_bible.mechanics={}
    assert capability_coverage(["recovery"],w)[0]["status"]=="missing"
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


from test_local_npc_behavior import offline


@pytest.mark.parametrize("genre",["现代企业","古代朝堂"])
def test_explicit_formation_intent_real_saved_http(offline,genre):
    from app.repositories.sessions import create_session,get_session
    from app.services.native_intent import resolve_native_intent
    from app.services.oae2_lifecycle import records
    from test_oae2_lifecycle import total
    w,_=case(genre,autonomous=False)
    sid=create_session(w,OPENING)["session_id"]
    s=get_session(sid)["world_state"]
    name=next(f.name for f in w.world_bible.factions if f.id=="guild")
    text=f'我要在{name}创建组织“新组织”'
    assert resolve_native_intent(w,s,text)=="组织演化 创建 guild organization 新组织"
    for bad in ("不要"+text,text+"？",text+"然后支付500元",text+"\n继续",text.replace(name,"不存在的机构")):
        assert resolve_native_intent(w,s,bad) is None
    endpoint="/api/sessions/"+sid+"/turns"
    body={"player_action":text,"request_id":"native-intent-creation","director_preference":"no_intervention"}
    first=offline.post(endpoint,json=body)
    assert first.status_code==200,first.text
    final=get_session(sid)
    record,=records(final["world_state"])
    assert record.name=="新组织" and record.source=="guild" and record.actor=="hero"
    assert total(final["world_state"])==total(s)
    assert final["history"][-1]==text
    duplicate=offline.post(endpoint,json=body)
    assert duplicate.status_code==409 and duplicate.json()['detail']['code']=='request_already_committed'
    assert get_session(sid)["world_state"]==final["world_state"]
    assert len(records(get_session(sid)["world_state"]))==1


@pytest.mark.parametrize("quoted",[False,True])
def test_known_rights_alias_preserves_exact_terms_and_independent_consent(offline,quoted):
    from app.repositories.sessions import create_session,get_session
    from app.services.native_intent import visible_intent_menu,resolve_native_intent
    from app.services.urs_rights import direct_fraction
    from app.services.director_system_context import known_settlement_stages
    from app.services.event_semantics import retained_event_semantics
    from test_urs_rights import ref,pool,world_case
    w=world_case()
    next(c for c in w.world_bible.characters if c.id=="mira").simulation_tier="core"
    hero,mira,guild=ref("character","hero"),ref("character","mira"),ref("faction","guild")
    w.world_bible.entities=[pool("equity",guild,[(hero,40),(mira,60)],
        ["ownership","vote"],transfer_rule="consent",cash_attribute="money",
        terms={"purchase-five":{"operation":"transfer","source":hero.model_dump(mode="json"),
            "recipient":mira.model_dump(mode="json"),"units":5,"cash":3,"npc_values":{"mira":100}}})]
    sid=create_session(w,OPENING)["session_id"]
    s=get_session(sid)["world_state"]
    command="权益 同意 equity purchase-five character:hero"
    rows,_=visible_intent_menu(w,s)
    alias=next(r["alias"] for r in rows if r["command"]==command)
    assert resolve_native_intent(w,s,alias)==command
    trade=next(r["aliases"][0] for r in rows if r["command"]==command)
    assert resolve_native_intent(w,s,trade)==command
    assert resolve_native_intent(w,s,trade.replace("收取3","收取300")) is None
    assert resolve_native_intent(w,s,alias.replace("金额3","金额300")) is None
    assert resolve_native_intent(w,s,"我想买股权") is None
    phrase=trade
    if quoted:
        from app.services.native_intent import quoted_rights_alias,resolve_bound_native_intent
        from app.services.ui_actions import catalogue
        terms=catalogue(w,s,institutions=True,focus="rights:equity")["terms"]
        detail=next(t for t in terms if t["command"]==command)
        phrase=quoted_rights_alias(detail)
        assert phrase and resolve_bound_native_intent(w,s,phrase)==command
        assert resolve_bound_native_intent(w,s,phrase.replace("金额3","金额300")) is None
    r=offline.post("/api/sessions/"+sid+"/turns",json={"player_action":phrase,"request_id":"native-rights-intent"})
    assert r.status_code==200,r.text
    after=get_session(sid)["world_state"]
    assert direct_fraction(w,s,hero,guild,"ownership")==direct_fraction(w,after,hero,guild,"ownership")
    stages=known_settlement_stages(w,after,retained_event_semantics(w,after))
    assert any(row["stage"]=="signed_pending" for row in stages)
    assert resolve_native_intent(w,after,alias) is None


def test_ordinary_suggestion_cannot_survive_depleted_resource():
    from app.schemas import Choice
    from app.services.state_engine import create_initial_world_state
    from app.services.director_system_context import ordinary_intent_candidates,confirmed_ordinary_suggestions
    w,_=case(autonomous=False)
    w.world_bible.mechanics=recovery_candidates(stamina_mechanics())[0]
    w.world_bible.entities=[]
    s=create_initial_world_state(w,OPENING)
    assert any(r["label"]=="工作" for r in ordinary_intent_candidates(w,s))
    choice=Choice(id="ordinary-proposal-1",label="工作",intent="action")
    forged=Choice(id="ordinary-proposal-2",label="直接获得100万",intent="action")
    assert [c.label for c in confirmed_ordinary_suggestions(w,s,s,[choice,forged])]==["工作"]
    after=s.model_copy(deep=True)
    after.entity_attributes["character:hero"]["energy"]=1
    assert confirmed_ordinary_suggestions(w,s,after,[choice])==[]


def test_native_examples_bind_actual_configurations_and_invalid_refs_are_missing():
    from app.services.wcr_construction import native_examples
    from app.services.oae2_lifecycle import CONFIG as LIFE
    from app.services.oae_organization import CONFIG as OAE
    from app.domain.entities import EntityDefinition
    from app.services import ame_market as ame,urs_rights as urs
    w,_=case(autonomous=False)
    examples=native_examples()
    # Replace all illustrative IDs with this synthetic reviewed world's IDs.
    import json
    def bind(value):
        return json.loads(json.dumps(value,ensure_ascii=False).replace("org_a","guild").replace("person_a","mira").replace("region_a","port").replace("goods","资金"))
    w.world_bible.mechanics[OAE]=bind(examples["organization"]["data"])
    w.world_bible.mechanics[LIFE]=bind(examples["formation"]["data"])
    w.world_bible.entities=[EntityDefinition.model_validate(bind(examples["market"])),EntityDefinition.model_validate(bind(examples["rights"]))]
    # Full native consumers, not merely Pydantic's shape parser.
    from app.services.oae2_lifecycle import configured
    assert configured(w)
    assert ame.configurations(w)
    assert urs.configurations(w)
    rows=capability_coverage(["organization","market","rights"],w)
    assert all(row["status"]=="candidate_present" for row in rows)
    bad=w.model_copy(deep=True)
    bad.world_bible.mechanics.pop(LIFE)
    bad.world_bible.entities[0].components[ame.CONFIG].data["traders"][0]["actor"]="missing"
    bad.world_bible.entities[1].components[urs.CONFIG].data["holders"][0]["holder"]["id"]="missing"
    assert all(row["status"]=="missing" for row in capability_coverage(["organization","market","rights"],bad))


def test_saved_story_retry_commits_two_distinct_usage_rows(offline,monkeypatch):
    import json
    from app import main as api
    from app.services.story_director import direct_story_turn
    from app.services.completion_port import CompletionResponseError,ModelResult
    from app.repositories.sessions import create_session,get_session
    monkeypatch.setenv("EDEN_BUDGET_ENABLED","true")
    monkeypatch.setenv("EDEN_SESSION_BUDGET_USD","1")
    monkeypatch.setenv("EDEN_PRIMARY_INPUT_USD_PER_MILLION","1")
    monkeypatch.setenv("EDEN_PRIMARY_OUTPUT_USD_PER_MILLION","2")
    monkeypatch.setenv("EDEN_PRIMARY_MAX_OUTPUT_TOKENS","8192")
    calls=[]
    class Port:
        configured=True
        model="synthetic"
        async def complete(self,messages,*,max_tokens=None):
            calls.append(1)
            if len(calls)==1:
                raise CompletionResponseError("truncated",model=self.model,usage={"prompt_tokens":120,"completion_tokens":8192})
            return ModelResult(json.dumps({"turn":OPENING.model_dump(mode="json"),"state_delta":{"time_advance_minutes":15}}),
                               self.model,{"prompt_tokens":100,"completion_tokens":40})
    async def story(request,**kwargs):
        return await direct_story_turn(request,completion_client=Port(),**kwargs)
    monkeypatch.setattr(api,"direct_story_turn",story)
    w,_=case(autonomous=False)
    sid=create_session(w,OPENING)["session_id"]
    before=get_session(sid)
    endpoint="/api/sessions/"+sid+"/turns"
    from app.services.decision_router import ActionRoute
    async def approved_conversation(*args,**kwargs):
        return ActionRoute(mode="deepseek",reason="jev_escalated",semantic_story_interaction=True)
    monkeypatch.setattr(api,"route_player_action",approved_conversation)
    body={"player_action":"与在场人物交流","request_id":"dual-retry-ledger","director_preference":"no_intervention"}
    r=offline.post(endpoint,json=body)
    assert r.status_code==200,r.text
    after=get_session(sid)
    meta=after["runtime_metadata"]
    entries=[e for e in meta.usage_ledger if e.task_type=="story_turn"]
    assert len(calls)==len(entries)==2
    assert entries[0].id!=entries[1].id
    assert [e.output_tokens for e in entries]==[8192,40]
    assert meta.budget.spent_usd==pytest.approx(0.016684)
    assert after["turn_count"]==before["turn_count"]+1
    duplicate=offline.post(endpoint,json=body)
    assert duplicate.status_code==409 and duplicate.json()['detail']['code']=='request_already_committed'
    assert len(calls)==2 and get_session(sid)["runtime_metadata"]==meta


def test_reviewed_money_rule_explicit_natural_language_executes_once(offline,monkeypatch):
    from app.repositories.sessions import create_session,get_session
    from app.services.native_intent import resolve_reviewed_ordinary_intent
    from app import main as api
    w,_=case(autonomous=False)
    w.world_bible.mechanics=stamina_mechanics()
    w.world_bible.entities=[]
    w.world_bible.mechanics["actions"]["sell_goods"]={"label":"出售一批货物","minutes":15,
        "conditions":[{"attribute":"energy","op":"gte","value":5}],
        "costs":[{"attribute":"energy","op":"add","value":-5}],
        "success_effects":[{"attribute":"capital","op":"add","value":5}]}
    sid=create_session(w,OPENING)["session_id"]
    before=get_session(sid)
    state=before["world_state"]
    action="我要执行出售一批货物。"
    assert resolve_reviewed_ordinary_intent(w,state,action)=="出售一批货物"
    for bad in ("不"+action,action+"然后买入","我要执行出售一批货物100元","我要执行出售一批货物？"):
        assert resolve_reviewed_ordinary_intent(w,state,bad) is None
    async def unexpected(*args,**kwargs):
        raise AssertionError("explicit local rule must not call story")
    monkeypatch.setattr(api,"direct_story_turn",unexpected)
    endpoint="/api/sessions/"+sid+"/turns"
    body={"player_action":action,"request_id":"wcr-local-money-alias","director_preference":"no_intervention"}
    r=offline.post(endpoint,json=body)
    assert r.status_code==200,r.text
    after=get_session(sid)
    assert after["history"][-1]==action
    assert after["world_state"].entity_attributes["character:hero"]["capital"]==5005
    assert after["world_state"].entity_attributes["character:hero"]["energy"]==55
    assert any(e.event_type=="rule_action" and e.turn_index==after["turn_count"] for e in after["world_state"].events)
    assert offline.post(endpoint,json=body).status_code==409
    assert get_session(sid)["world_state"]==after["world_state"]


def test_provider_event_wrapper_repair_preserves_exact_causal_effects():
    from app.schemas import StateDelta
    from app.services.director_event_binding import normalize_director_event_ids
    w,s=case(autonomous=False)
    turn=s.turn_index+1
    raw=f"turn-{turn}-ev-1"
    delta=StateDelta(time_advance_minutes=0,events=[
        {"id":raw,"summary":"共同检查文件","location_id":"port","participant_character_ids":["hero","mira"]},
        {"id":"ev-2","summary":"再次确认检查内容","location_id":"port",
         "participant_character_ids":["hero","mira"],"caused_by_event_ids":[raw]}],
        npc_memories=[{"character_id":"hero","content":"我共同检查了文件","source_event_id":raw}])
    frozen=delta.model_dump_json()
    repaired=normalize_director_event_ids(delta,s)
    assert repaired.events[0].id=="ev-1"
    assert repaired.events[1].caused_by_event_ids==["ev-1"]
    assert repaired.npc_memories[0].source_event_id=="ev-1"
    assert delta.model_dump_json()==frozen
    result=F3.apply_with_outcome(w,s,repaired,turn)
    assert result.status=="accepted",result.warnings
    first=next(e for e in result.state.events if e.summary=="共同检查文件")
    second=next(e for e in result.state.events if e.summary=="再次确认检查内容")
    assert first.id==raw and second.caused_by_event_ids==[raw]
    assert any(m.source_event_id==raw and m.content=="我共同检查了文件" for m in result.state.npc_memories)
    # Collision, old-turn alias, native namespaces and unknown sources remain
    # untouched. No automatic guess or weakening of F3 evidence fences.
    duplicate=delta.model_copy(deep=True)
    duplicate.events[1].id="ev-1"
    assert normalize_director_event_ids(duplicate,s)==duplicate
    for key in (f"turn-{turn-1}-ev-1",f"turn-{turn}-native-report-x",f"turn-{turn}-rule-fake"):
        other=StateDelta(events=[{"id":key,"summary":"测试"}])
        assert normalize_director_event_ids(other,s)==other


def test_foundation_language_requires_exact_named_known_partners():
    from app.services.native_intent import resolve_native_intent
    from test_oae2_lifecycle import player,total
    from app.services.oae2_lifecycle import records
    w,s=case(autonomous=False)
    name=next(f.name for f in w.world_bible.factions if f.id=="guild")
    partner=next(c.name for c in w.world_bible.characters if c.id=="mira")
    phrase=f'我要在{name}成立公司“新组织”，共同创办人“{partner}”'
    command=resolve_native_intent(w,s,phrase)
    assert command=="组织演化 创建 guild organization 新组织 mira"
    assert resolve_native_intent(w,s,phrase.replace(partner,"未知人物")) is None
    after=player(w,s,command)
    assert set(records(after)[-1].members)=={"hero","mira"}
    assert total(after)==total(s)


def test_explicit_wait_advances_native_scheduler_without_story_provider(offline,monkeypatch):
    from app.repositories.sessions import create_session,append_turn,get_session
    from app.services.native_intent import resolve_explicit_wait
    from app.services.oae_operations import clock
    from app.services.oae2_opportunity import records
    from test_oae2_opportunity import case as work_case
    from app import main as api
    w,s=work_case()
    sid=create_session(w,OPENING)["session_id"]
    s.turn_index=1
    assert append_turn(sid,"合成初始状态",OPENING,["合成初始状态"],s,0)==1
    before=get_session(sid)["world_state"]
    assert resolve_explicit_wait(w,before,"我要等待6小时")==f"界面行动 {before.turn_index} 等待 360"
    for invalid in ("等待0分钟","等待13小时","等待1天","等待6小时然后工作","不等待6小时","等待到成功","等待6小时？"):
        assert resolve_explicit_wait(w,before,invalid) is None
    async def unexpected(*a,**kw):
        pytest.fail("explicit wait must not call story")
    monkeypatch.setattr(api,"direct_story_turn",unexpected)
    p=f"/api/sessions/{sid}/turns"
    r=offline.post(p,json={"player_action":"等待15分钟","request_id":"wcr-wait-1","director_preference":"no_intervention"})
    assert r.status_code==200,r.text
    a=get_session(sid)["world_state"]
    assert clock(a)-clock(before)==15
    assert records(a)[0].stage=="start"
    r=offline.post(p,json={"player_action":"等待1小时","request_id":"wcr-wait-2","director_preference":"no_intervention"})
    assert r.status_code==200,r.text
    b=get_session(sid)["world_state"]
    assert clock(b)-clock(a)==60
    assert records(b)[1].stage=="success"
    assert records(b)[1].proof and records(b)[1].merit>0
    assert b.model_usage_total_calls==0
    assert get_session(sid)["history"][-1]=="等待1小时"


def test_continuity_milestones_preserve_private_project_and_terminal_task_boundary():
    from app.schemas import WorldTaskRecord
    from app.services.director_system_context import continuity_milestones
    from app.services.event_semantics import retained_event_semantics
    from test_oae2_opportunity import case as work_case,work
    w,s=work_case()
    s,event=work(w,s,15)
    assert event is not None
    s.tasks=[WorldTaskRecord(id="done",title="已完成审查",owner_character_ids=["hero"],status="completed",progress=100),
             WorldTaskRecord(id="secret",title="他人秘密任务",owner_character_ids=["mira"],status="completed",progress=100)]
    rows=continuity_milestones(w,s,retained_event_semantics(w,s))
    assert [x["task_id"] for x in rows["completed_player_tasks"]]==["done"]
    project=rows["active_native_projects"][0]
    assert project["actor_id"]=="worker" and project["minutes_until_eligible"]==30
    assert project["player_knows"] is False and project["known_by_character_ids"]==["worker"]
    assert capability_coverage(["long_projects"],w)[0]["status"]=="candidate_present"


def test_schema_repair_reuses_prompt_and_keeps_both_priced_attempts(monkeypatch):
    import asyncio,json
    from app.schemas import GameTurnRequest
    from app.services import story_director as director
    from app.services.completion_port import ModelResult
    from app.services.budget_manager import prepare_budget_state
    w,s=case(autonomous=False)
    monkeypatch.setenv("EDEN_BUDGET_ENABLED","true")
    monkeypatch.setenv("EDEN_SESSION_BUDGET_USD","1")
    monkeypatch.setenv("EDEN_PRIMARY_INPUT_USD_PER_MILLION","1")
    monkeypatch.setenv("EDEN_PRIMARY_OUTPUT_USD_PER_MILLION","2")
    monkeypatch.setenv("EDEN_PRIMARY_MAX_OUTPUT_TOKENS","8192")
    s=prepare_budget_state(s)
    original=director.build_story_messages
    builds=[]
    def build(request):
        builds.append(1)
        return original(request)
    monkeypatch.setattr(director,"build_story_messages",build)
    calls=[]
    class Port:
        configured=True
        model="synthetic"
        async def complete(self,messages,*,max_tokens=None):
            calls.append(messages)
            return ModelResult(json.dumps({"turn":OPENING.model_dump(mode="json"),
                "state_delta":{"time_advance_minutes":-1 if len(calls)==1 else 15}}),
                self.model,{"prompt_tokens":100,"completion_tokens":40})
    req=GameTurnRequest(world=w,world_state=s,player_action="观察情况")
    turn,delta,model,cache=asyncio.run(director.direct_story_turn(req,completion_client=Port()))
    assert len(builds)==1 and len(calls)==len(cache.attempts)==2
    assert model=="synthetic" and delta.time_advance_minutes==15
    assert calls[0][:2]==calls[1][:2]


def test_provider_failure_never_fabricates_events_or_memories(monkeypatch):
    import asyncio
    from app.schemas import GameTurnRequest
    from app.services.story_director import direct_story_turn
    monkeypatch.setenv("EDEN_BUDGET_ENABLED","false")
    w,s=case(autonomous=False)
    class Port:
        configured=True
        model="synthetic"
        async def complete(self,messages,*,max_tokens=None):
            raise TimeoutError("synthetic timeout")
    _,delta,model,cache=asyncio.run(direct_story_turn(GameTurnRequest(world=w,world_state=s,
        player_action="等待并观察"),completion_client=Port()))
    assert model=="local-fallback" and len(cache.attempts)==1
    assert delta==StateDelta(time_advance_minutes=15)


def test_http_wall_clock_deadline_without_network(monkeypatch):
    import asyncio
    from app.services import llm_client
    class Slow:
        def __init__(self,**kwargs):pass
        async def __aenter__(self):return self
        async def __aexit__(self,*args):return None
        async def post(self,*args,**kwargs):
            await asyncio.sleep(1)
            pytest.fail("transport deadline did not cancel response")
    monkeypatch.setattr(llm_client.httpx,"AsyncClient",Slow)
    client=llm_client.OpenAICompatibleClient()
    client.base_url="https://invalid.example"
    client.api_key="synthetic"
    client.model="synthetic"
    client.timeout_seconds=.01
    with pytest.raises(TimeoutError):
        asyncio.run(client.complete([{"role":"user","content":"synthetic"}]))
