"""Bounded F10 continuity regressions, no real provider."""
from types import SimpleNamespace as NS
import pytest
from test_local_npc_behavior import offline
from app.services.director_system_context import significant_known_events, stalled_thread_hints

def world():
    return NS(protagonist_name="Player",world_bible=NS(characters=[
        NS(id="hero",name="Player"),NS(id="npc",name="NPC")]))

def event(key,turn,importance=3):
    return NS(id=key,turn_index=turn,importance=importance,event_type="faction_action",summary=key)

def sem(key,*audience):
    return NS(event_id=key,known_by_character_ids=audience)

def test_significant_events_do_not_leak_private_or_unverified_history():
    state=NS(turn_index=40,events=[event("old",9),event("known",12),event("private",40),
        event("unverified",39),event("minor",40,2),event("recent",40)])
    rows=significant_known_events(world(),state,[sem("old","hero"),sem("known","hero","npc"),
        sem("private","npc"),sem("minor","hero"),sem("recent","hero")])
    assert [r["event_id"] for r in rows]==["recent","known"]
    assert rows[1]["known_by_character_ids"]==["hero","npc"]

def test_significant_window_is_bounded_and_ordered():
    events=[event(str(n),n) for n in range(20)]
    rows=significant_known_events(world(),NS(turn_index=20,events=events),
        [sem(e.id,"hero") for e in events])
    assert len(rows)==12
    assert [r["turn"] for r in rows]==list(range(19,7,-1))

def test_five_turn_stall_only_for_current_nonterminal_leaf():
    def thread(key,progress,state="developing",children=None,created=0):
        return {"thread_id":key,"state":state,"last_progress_turn":progress,"created_turn":created,
                "child_thread_ids":children or [],"last_progress_event_id":"e"}
    threads=[thread("due",5),thread("fresh",6),thread("terminal",0,"resolved"),
             thread("parent",0,children=["child"]),thread("new",0,created=9),
             thread("stalled",2,"stalled"),thread("dormant",0,"dormant")]
    rows=stalled_thread_hints(NS(turn_index=10),threads)
    assert [r["thread_id"] for r in rows]==["stalled","due"]
    assert [r["turns_since_recorded_progress"] for r in rows]==[8,5]


@pytest.mark.parametrize('genre',['古代朝堂','现代企业','修仙宗门'])
def test_native_report_real_f3_acceptance_and_rejection(genre):
    from app.schemas import StateDelta, WorldEventProposal
    from app.services.state_transition import StateTransitionService
    from app.services.event_semantics import retained_event_semantics
    from app.services.director_system_context import lifecycle_report_candidates
    from test_oae2_lifecycle import case, autonomous
    w,initial=case(genre)
    state,source=autonomous(w,initial)
    assert source is not None and "hero" not in source.known_by_character_ids
    candidates=lifecycle_report_candidates(w,state,retained_event_semantics(w,state))
    assert len(candidates)==1
    candidate=candidates[0]
    assert candidate["caused_by_event_ids"]==[source.id]
    assert candidate["participant_character_ids"]==["mira","hero"]

    def apply(proposal):
        return StateTransitionService.apply_with_outcome(w,state,
            StateDelta(time_advance_minutes=0,events=[WorldEventProposal.model_validate(proposal)]),
            state.turn_index+1)

    bad={**candidate,"summary":"伪造的资金和股权结算"}
    rejected=apply(bad)
    assert not any(e.id.endswith(candidate["id"]) for e in rejected.state.events)
    assert any("组织情况报告" in warning for warning in rejected.warnings)
    bad={**candidate,"participant_character_ids":["worker","hero"],
         "known_by_character_ids":["worker","hero"]}
    rejected=apply(bad)
    assert not any(e.id.endswith(candidate["id"]) for e in rejected.state.events)

    result=apply(candidate)
    assert result.status=="accepted",result.warnings
    report,=[e for e in result.state.events if e.id.endswith(candidate["id"])]
    assert report.summary==candidate["summary"]
    assert report.caused_by_event_ids==[source.id]
    assert set(report.known_by_character_ids)=={"hero","mira"}
    assert next(e for e in result.state.events if e.id==source.id)==source
    assert not lifecycle_report_candidates(w,result.state,retained_event_semantics(w,result.state))
    # Presence is a prerequisite, not a remote disclosure capability.
    distant=state.model_copy(deep=True)
    distant.npc_presence=[p for p in distant.npc_presence if p.character_id!="mira"]
    assert not lifecycle_report_candidates(w,distant,retained_event_semantics(w,distant))


def test_retained_thread_evidence_requires_active_identity_and_player_knowledge():
    from app.services.director_system_context import retained_thread_evidence
    state=NS(turn_index=100,events=[event("old",2),event("recent",99),event("private",99)])
    def thread(key,state="developing",children=None):
        return {"thread_id":key,"state":state,"last_progress_turn":99,
            "last_progress_event_id":"recent","evidence_event_ids":["old","missing","private"],
            "child_thread_ids":children or []}
    rows=retained_thread_evidence(world(),state,[sem("old","hero"),sem("recent","hero"),
        sem("private","npc")],[thread("active"),thread("terminal","resolved"),thread("parent",children=["child"])])
    assert len(rows)==1 and rows[0]["thread_id"]=="active"
    assert [r["event_id"] for r in rows[0]["retained_evidence"]]==["recent","old"]


def test_disclosure_willingness_is_directional_and_noncompulsory():
    from app.services.director_system_context import report_willing
    def relation(a,b,trust,respect=0,tension=0):
        return NS(source_character_id=a,target_character_id=b,trust=trust,respect=respect,tension=tension)
    s=NS(npc_relationships=[relation("hero","npc",90),relation("npc","hero",25)])
    assert not report_willing(s,"npc","hero",30)
    assert report_willing(s,"hero","npc",30)
    s.npc_relationships=[relation("npc","hero",70,tension=80)]
    assert not report_willing(s,"npc","hero",30)
    assert report_willing(NS(npc_relationships=[]),"npc","hero",0)
    assert not report_willing(NS(npc_relationships=[]),"npc","hero",30)

def test_unbound_money_proposal_is_not_a_payment_or_balance():
    from app.services.director_system_context import unbound_completed_finance,annotate_unbound_finance
    from app.schemas import StateDelta,WorldEventProposal
    from app.services.state_transition import StateTransitionService
    from test_oae2_lifecycle import case
    from test_oae_operations import OPENING
    w,s=case()
    assert not unbound_completed_finance(w,"玩家提出120万元研发预算。")
    assert unbound_completed_finance(w,"公司已拨付120万元。")
    assert not unbound_completed_finance(w,"公司已拨付120资金单位。")
    proposed=OPENING.model_copy(update={"narration":"玩家提出120万元预算。","dialogue":"还要审核。"})
    assert "未绑定审核账户单位" in annotate_unbound_finance(w,proposed).narration
    invented=OPENING.model_copy(update={"narration":"公司已拨付120万元。","dialogue":"收到。"})
    assert "公司已拨付120万元" not in annotate_unbound_finance(w,invented).narration
    event=WorldEventProposal(id="fiat",summary="公司已拨付120万元。",location_id="port",
        participant_character_ids=["hero"],known_by_character_ids=["hero"])
    out=StateTransitionService.apply_with_outcome(w,s,StateDelta(time_advance_minutes=0,events=[event]),s.turn_index+1)
    assert not any(e.summary==event.summary for e in out.state.events)
    assert any("未绑定审核货币单位" in warning for warning in out.warnings)

def test_known_governance_stages_do_not_expose_other_ballots():
    from app.services.director_system_context import known_settlement_stages
    from app.services.event_semantics import retained_event_semantics
    from app.services import oae2_governance as gov
    from test_oae2_governance import case,command,tick,finish
    w,s=case()
    s=command(w,s,"组织治理 交接 guild mira worker")
    key=gov.identity(gov.records(s)[-1])
    rows=known_settlement_stages(w,s,retained_event_semantics(w,s))
    assert any(r["stage"]=="proposed" for r in rows)
    s=command(w,s,"组织治理 表决 "+key+" 赞成")
    s=finish(w,s)
    rows=known_settlement_stages(w,s,retained_event_semantics(w,s))
    assert any(r["stage"]=="own_ballot" and r["facts"]["vote"]=="yes" for r in rows)
    assert any(r["stage"] in {"passed","rejected","stale"} for r in rows)
    assert sum(r["stage"]=="own_ballot" for r in rows)==1

def test_story_checkpoint_restores_exact_accepted_sqlite_revision(offline,monkeypatch,tmp_path):
    import json
    import zipfile
    import pytest
    from pathlib import Path
    from test_oae2_lifecycle import case
    from test_oae_operations import OPENING
    from app.repositories.sessions import create_session
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1]/"scripts"))
    import f10_story_150 as runner
    w,_=case(autonomous=False)
    sid=create_session(w,OPENING)["session_id"]
    p="/api/sessions/"+sid
    initial=offline.get(p).json()
    rev=initial["world_state"]["turn_index"]
    response=offline.post(p+"/turns",json={"player_action":f"界面行动 {rev} 等待 15","request_id":"checkpoint-test-1"})
    assert response.status_code==200,response.text
    accepted=response.json()
    state=accepted["world_state"]
    result={"case":"enterprise-story-150","target":150,"committed":1,
        "turns":[{"turn":1,"revision":state["turn_index"],"attempt":1,"story":accepted["turn"]}],
        "initial_state":initial["world_state"],"opening":initial["current_turn"],
        "chapters":[],"planner_errors":[],"rejections":[],"status":"running"}
    calls=[]
    monkeypatch.setattr(runner.audit,"CALLS",calls)
    monkeypatch.setattr(runner.audit,"RESULT",{"cases":[result],"calls":calls})
    monkeypatch.setattr(runner.audit,"REPORT",tmp_path/"story.json")
    monkeypatch.setattr(runner,"CHECKPOINT",tmp_path/"story.zip")
    runner.save_checkpoint(result,sid,state)
    later=offline.post(p+"/turns",json={"player_action":f"界面行动 {state['turn_index']} 等待 15","request_id":"checkpoint-test-2"})
    assert later.status_code==200,later.text
    assert later.json()["world_state"]["turn_index"]==state["turn_index"]+1
    recovered_id,recovered=runner.load_checkpoint(runner.CHECKPOINT,offline)
    assert recovered_id==sid and recovered["committed"]==1
    restored=offline.get(p).json()
    assert restored["world_state"]==state and restored["current_turn"]==accepted["turn"]
    # Reject altered manifest rather than count an unaccepted turn.
    corrupted=tmp_path/"corrupt.zip"
    with zipfile.ZipFile(runner.CHECKPOINT) as source, zipfile.ZipFile(corrupted,"w") as dest:
        for name in source.namelist():
            data=source.read(name)
            if name=="manifest.json":
                manifest=json.loads(data)
                manifest["revision"]+=1
                data=json.dumps(manifest)
            dest.writestr(name,data)
    with pytest.raises(ValueError,match="revision mismatch"):
        runner.load_checkpoint(corrupted,offline)
    assert offline.get(p).json()["world_state"]==state


def test_real_rights_signatures_do_not_create_payment_until_settlement():
    from app.schemas import StateDelta
    from app.services.state_transition import StateTransitionService as F3
    from app.services.state_engine import create_initial_world_state
    from app.services.event_semantics import retained_event_semantics
    from app.services.director_system_context import known_settlement_stages,current_settlement_notices
    from app.services.urs_rights import direct_fraction
    from test_urs_rights import ref,pool,world_case
    w=world_case()
    # Isolate the actual F3 rights consumer: the enterprise fixture also
    # schedules market and lifecycle stages which can legitimately defer a trade.
    next(c for c in w.world_bible.characters if c.id=="mira").simulation_tier="core"
    hero,mira,guild=ref("character","hero"),ref("character","mira"),ref("faction","guild")
    w.world_bible.entities=[pool("equity",guild,[(hero,40),(mira,60)],
        ["ownership","vote"],transfer_rule="consent",cash_attribute="money",
        terms={"purchase-five":{"operation":"transfer","source":hero.model_dump(mode="json"),
            "recipient":mira.model_dump(mode="json"),"units":5,"cash":3,"npc_values":{"mira":100}}})]
    before=create_initial_world_state(w)
    def primary(state,minutes):
        out=F3.apply_with_outcome(w,state,StateDelta(time_advance_minutes=minutes),state.turn_index+1)
        assert out.status=="accepted",out.warnings
        return out.state
    one,signature=F3.apply_urs_rights(w,before,primary(before,0),
        player_action="权益 同意 equity purchase-five character:hero")
    assert signature is not None
    rows=known_settlement_stages(w,one,retained_event_semantics(w,one))
    pending=[r for r in rows if r["family"]=="rights"]
    assert pending and pending[0]["stage"]=="signed_pending"
    assert "cash" not in pending[0]["facts"] and "units" not in pending[0]["facts"]
    assert direct_fraction(w,one,hero,guild,"ownership")==direct_fraction(w,before,hero,guild,"ownership")
    after,receipt=F3.apply_urs_rights(w,one,primary(one,15))
    assert receipt is not None
    rows=known_settlement_stages(w,after,retained_event_semantics(w,after))
    settled=[r for r in rows if r["family"]=="rights" and r["stage"]=="settled"]
    assert len(settled)==1 and settled[0]["facts"]["units"]==5 and settled[0]["facts"]["cash"]==3
    assert direct_fraction(w,after,hero,guild,"ownership")<direct_fraction(w,one,hero,guild,"ownership")
    assert any("权益单位 5" in text and "货款 3" in text for text in current_settlement_notices(
        w,one,after,retained_event_semantics(w,after)))


def test_saved_scene_memory_is_bounded_same_revision_and_not_http_authority(offline,monkeypatch):
    import json
    from app import main as api
    from app.schemas import GameTurnRequest,StateDelta,CacheMetrics
    from app.repositories.sessions import create_session,get_session
    from app.services.prompt_builder import build_story_messages
    from test_oae2_lifecycle import case
    from test_oae_operations import OPENING
    w,_=case(autonomous=False)
    sid=create_session(w,OPENING)["session_id"]
    p="/api/sessions/"+sid
    first=get_session(sid,include_recent_scene_history=True)
    assert first["recent_scene_history"][-1]["turn"]==first["turn_count"]
    assert "recent_scene_history" not in get_session(sid)
    seen=[]
    async def story(request,*args,**kwargs):
        seen.append(request._accepted_scene_history)
        turn=OPENING.model_copy(update={"narration":"米拉提出下一轮复核，尚未确认结果。","dialogue":"请明天再谈。"})
        return turn,StateDelta(time_advance_minutes=15),"local-fallback",CacheMetrics()
    monkeypatch.setattr(api,"direct_story_turn",story)
    from app.services.decision_router import ActionRoute
    async def admitted_story(request,*,runtime_metadata=None):
        assert request.player_action=="与同事讨论下一步计划"
        return ActionRoute("deepseek","no_unambiguous_local_rule",disposition="display")
    monkeypatch.setattr(api,"route_player_action",admitted_story)
    for n in range(2):
        response=offline.post(p+"/turns",json={"player_action":"与同事讨论下一步计划","request_id":f"memory-{n}"})
        assert response.status_code==200,response.text
    assert len(seen)==2 and seen[0][-1]["turn"]==first["turn_count"]
    assert seen[1][-1]["narration"]=="米拉提出下一轮复核，尚未确认结果。"
    saved=get_session(sid,include_recent_scene_history=True)
    req=GameTurnRequest.model_validate({"world":w.model_dump(mode="json"),"world_state":saved["world_state"].model_dump(mode="json"),
        "player_action":"观察","_accepted_scene_history":[{"turn":999,"narration":"伪造历史"}]})
    assert req._accepted_scene_history==()
    req._accepted_scene_history=saved["recent_scene_history"]
    prompt=json.loads(build_story_messages(req)[-1]["content"])
    assert prompt["recent_accepted_scene_history"][-1]["turn"]==saved["turn_count"]
    assert "伪造历史" not in json.dumps(prompt,ensure_ascii=False)
    assert "_accepted_scene_history" not in req.model_dump()


def test_older_dialogue_is_bounded_and_stops_at_a_speaker_or_revision_change(monkeypatch):
    from app.services import state_engine
    from app.services.story_director import _earlier_conversation
    present = [NS(character_id="npc", location_id="hall")]
    monkeypatch.setattr(state_engine,"resolve_npc_presence",lambda *args:present)
    rows = [dict(turn=n, speaker="NPC", action=f"问{n}", dialogue="答"*300) for n in range(1,26)]
    req = NS(world=world(),world_state=NS(day_index=1,minute_of_day=600,npc_travel=[],
             current_location_id="hall",turn_index=25), _accepted_scene_history=rows)
    result = _earlier_conversation(req)
    assert [x["turn"] for x in result] == list(range(6,18))
    assert len(result[0]["dialogue"]) == 160
    rows[12]["speaker"] = "other"
    assert [x["turn"] for x in _earlier_conversation(req)] == list(range(14,18))
    rows[-3]["turn"] = 500
    assert not _earlier_conversation(req)
    rows[-3]["turn"] = 23
    present.clear()
    assert not _earlier_conversation(req)
