"""F3-F: actual post-event effect acceptance, not source existence, authorizes prose."""
import pytest

from app.schemas import StateDelta, StoryTurn, WorldEventRecord, WorldState, NPCGoalDefinition
from app.services.state_transition import StateTransitionService
from app.services.state_engine import create_initial_world_state
from app.services.narrative_consistency import AcceptedNarrativeContext, reconcile_story_turn
from test_world_flag_evidence import world_fixture, opening, event


def fixture():
    world=world_fixture()
    world.world_bible.characters[1].goals=[NPCGoalDefinition(
        id="audit",title="核验",description="核验记录",success_condition="确认记录")]
    initial=create_initial_world_state(world,opening())
    initial.events.append(WorldEventRecord(id="history",turn_index=0,summary="已经核验的记录",
        location_id="harbor",participant_character_ids=["hero","mira"],
        known_by_character_ids=["hero","mira"]))
    return world,initial


def proposals(source="history"):
    return {"time_advance_minutes":0,
        "npc_memories":[{"character_id":"mira","content":"已记住记录","source_event_id":source}],
        "npc_goal_updates":[{"character_id":"mira","goal_id":"audit","status":"active",
                             "progress":50,"source_event_id":source}],
        "task_updates":[{"id":"verify","title":"核验任务","owner_character_ids":["mira"],
                         "status":"in_progress","progress":40,"source_event_id":source}]}


DRAFT=StoryTurn(chapter="全部完成",narration="她掌握了秘密，目标取得进展，任务已落实。",
                speaker_name="米拉",speaker_role="伙伴",dialogue="已经办好了。")


@pytest.mark.parametrize("case",["historical","current","canonical","missing","private","future",
    "duplicate_alias","canonical_duplicate","normalized_duplicate","cross_kind_canonical",
    "historical_shadow","historical_canonical_shadow","partial_goal","partial_task","duplicate_memory",
    "altered_memory","altered_goal","altered_task","replaced_event","removed_event"])
def test_post_event_outcome_receipts_and_final_narrative(case):
    world,initial=fixture()
    payload=proposals()
    if case in {"current","canonical","duplicate_alias","canonical_duplicate",
                "normalized_duplicate","cross_kind_canonical","historical_canonical_shadow"}:
        payload=proposals("new" if case in {"current","duplicate_alias"} else "turn-1-new")
        payload["events"]=[event("new")]
        if case in {"duplicate_alias","canonical_duplicate","normalized_duplicate"}:
            payload["events"].append(event("new!" if case=="normalized_duplicate" else "new",location="ghost"))
        elif case=="cross_kind_canonical":
            payload["npc_interactions"]=[{"id":"new","actor_character_id":"hero",
                "target_character_id":"remote","location_id":"harbor","summary":"未发生的互动"}]
        elif case=="historical_canonical_shadow":
            initial.events[-1].id="turn-1-new"
            payload["events"]=[event("new",location="ghost")]
    elif case=="historical_shadow":
        payload["events"]=[event("history",location="ghost")]
    elif case=="missing":
        payload=proposals("absent")
    elif case=="private":
        initial.events[-1].known_by_character_ids=["hero"]
    elif case=="future":
        initial.events[-1].turn_index=1
    elif case=="partial_goal":
        payload["npc_goal_updates"][0]["status"]="completed"
    elif case=="partial_task":
        payload["task_updates"][0]["status"]="completed"
    elif case=="duplicate_memory":
        payload["npc_memories"].append(payload["npc_memories"][0].copy())
    delta=StateDelta.model_validate(payload)
    before=initial.model_dump_json()
    out=StateTransitionService.apply_with_outcome(world,initial,delta,1)
    assert out.status=="accepted" and initial.model_dump_json()==before
    final=out.state.model_copy(deep=True)
    if case=="altered_memory":
        final.npc_memories[-1].content="不同记忆"
    elif case=="altered_goal":
        final.npc_goals[0].progress=60
    elif case=="altered_task":
        final.tasks[0].progress=60
    elif case=="replaced_event":
        next(e for e in final.events if e.id=="history").summary="替换证据"
    elif case=="removed_event":
        final.events=[e for e in final.events if e.id!="history"]
    actual=reconcile_story_turn(DRAFT,AcceptedNarrativeContext(world,initial,delta,final,
                                                              proposal_receipts=out.receipts))
    if case in {"historical","current","canonical"}:
        assert actual==DRAFT
        assert {r.kind for r in out.receipts} >= {"npc_memory","npc_goal_update","task_update"}
        assert all(r.event_id==("history" if case=="historical" else "turn-1-new")
                   for r in out.receipts if r.kind in {"npc_memory","npc_goal_update","task_update"})
    else:
        assert actual.speaker_name=="旁白"
        assert "她掌握了秘密" not in actual.narration
    if case in {"missing","private","future","duplicate_alias","canonical_duplicate",
                "normalized_duplicate","cross_kind_canonical","historical_shadow","historical_canonical_shadow"}:
        assert not any(r.kind in {"npc_memory","npc_goal_update","task_update"} for r in out.receipts)
        assert out.state.npc_memories==initial.npc_memories
        assert out.state.npc_goals==initial.npc_goals
        assert out.state.tasks==initial.tasks
    if case=="partial_goal":
        assert out.state.tasks[0].progress==40 and out.state.npc_goals==initial.npc_goals
    if case=="partial_task":
        assert out.state.npc_goals[0].progress==50 and not out.state.tasks


@pytest.mark.parametrize("case",["valid","partial","missing","failure","retry"])
def test_post_event_outcome_both_apis_and_persisted_retry(tmp_path,monkeypatch,case):
    from fastapi.testclient import TestClient
    from app import main as main_module
    from app.database import get_connection
    from app.repositories.sessions import create_session,get_session
    from app.schemas import CacheMetrics
    from app.services.decision_router import ActionRoute
    monkeypatch.setenv("EDEN_DATABASE_PATH",str(tmp_path/"post-event.db"))
    monkeypatch.setenv("EDEN_BUDGET_ENABLED","false")
    world,initial=fixture()
    sid=create_session(world,opening())["session_id"]
    # Seed an actual historical event into the disposable save.
    with get_connection() as db:
        db.execute("UPDATE game_sessions SET world_state_json=? WHERE id=?",(initial.model_dump_json(),sid))
    payload=proposals("absent" if case in {"missing","retry"} else "history")
    if case=="partial":
        payload["task_updates"][0]["status"]="completed"
    calls=[]
    async def route(request,*,runtime_metadata=None):
        return ActionRoute(mode="deepseek",reason="test")
    async def story(request,*,runtime_metadata=None):
        calls.append(request.world_state.turn_index)
        return DRAFT,StateDelta.model_validate(payload),"mock",CacheMetrics(estimated_cost_usd=0.25)
    async def social(world,previous,state,turn_index,*,runtime_metadata=None, dispatcher=None):
        return state,[]
    monkeypatch.setattr(main_module,"route_player_action",route)
    monkeypatch.setattr(main_module,"direct_story_turn",story)
    monkeypatch.setattr(main_module,"run_jev_social_simulation",social)
    client=TestClient(main_module.app,raise_server_exceptions=False)
    ephemeral=client.post("/api/game/turn",json={"world":world.model_dump(mode="json"),
        "world_state":initial.model_dump(mode="json"),"history":[],"player_action":"核验"})
    assert ephemeral.status_code==200,ephemeral.text
    def rows():
        with get_connection() as db:
            return (dict(db.execute("SELECT * FROM game_sessions WHERE id=?",(sid,)).fetchone()),
                    [tuple(r) for r in db.execute("SELECT * FROM session_turns WHERE session_id=?",(sid,))])
    # Ensure first-read projection repair is not confused with turn failure.
    get_session(sid)
    before=rows()
    if case=="failure":
        with get_connection() as db:
            db.execute("CREATE TRIGGER reject_post_event BEFORE INSERT ON session_turns BEGIN SELECT RAISE(ABORT,'fail'); END")
    req={"player_action":"核验","request_id":"post-event"}
    saved=client.post(f"/api/sessions/{sid}/turns",json=req)
    if case=="failure":
        assert saved.status_code==500 and rows()==before
        with get_connection() as db:
            db.execute("DROP TRIGGER reject_post_event")
        saved=client.post(f"/api/sessions/{sid}/turns",json=req)
    assert saved.status_code==200,saved.text
    for response in [ephemeral,saved]:
        data=response.json()
        if case in {"valid","failure"}:
            assert data["turn"]["chapter"]==DRAFT.chapter
            assert data["world_state"]["tasks"][0]["progress"]==40
        else:
            assert data["turn"]["speaker_name"]=="旁白"
            assert not data["world_state"]["tasks"]
        assert data["world_state"]["model_usage_total_calls"]==1
    snapshot=get_session(sid)
    assert snapshot["world_state"].model_dump(mode="json")==saved.json()["world_state"]
    assert snapshot["runtime_metadata"].total_calls==1
    assert snapshot["runtime_metadata"].total_estimated_cost_usd==0.25
    committed=rows()
    count=len(calls)
    assert client.post(f"/api/sessions/{sid}/turns",json=req).status_code==409
    assert rows()==committed and len(calls)==count
    if case=="retry":
        payload=proposals()
        again=client.post(f"/api/sessions/{sid}/turns",json={"player_action":"再试","request_id":"post-event-retry"})
        assert again.status_code==200,again.text
        assert again.json()["turn"]["chapter"]==DRAFT.chapter
        assert get_session(sid)["runtime_metadata"].total_calls==2

def test_post_event_multiple_accepted_updates_use_final_record_and_exact_occurrence():
    world,initial=fixture()
    payload=proposals()
    payload["npc_goal_updates"].append({**payload["npc_goal_updates"][0],"progress":70})
    payload["task_updates"].append({**payload["task_updates"][0],"progress":60})
    delta=StateDelta.model_validate(payload)
    out=StateTransitionService.apply_with_outcome(world,initial,delta,1)
    assert out.state.npc_goals[0].progress==70 and out.state.tasks[0].progress==60
    assert [r.proposal_index for r in out.receipts if r.kind=="npc_goal_update"]==[0,1]
    assert [r.proposal_index for r in out.receipts if r.kind=="task_update"]==[0,1]
    assert reconcile_story_turn(DRAFT,AcceptedNarrativeContext(
        world,initial,delta,out.state,proposal_receipts=out.receipts))==DRAFT
    # A receipt for an unchanged historical source cannot be reused for a
    # different proposal, even if a later legitimate record looks identical.
    altered=delta.model_copy(deep=True)
    altered.npc_goal_updates[0].progress=40
    assert reconcile_story_turn(DRAFT,AcceptedNarrativeContext(
        world,initial,altered,out.state,proposal_receipts=out.receipts)).speaker_name=="旁白"


@pytest.mark.parametrize("kind",["goal","task"])
@pytest.mark.parametrize("case",["duplicate","future"])
def test_post_event_conflicting_prior_record_rejects_only_affected_effect(kind,case):
    from app.schemas import WorldTaskRecord
    world,initial=fixture()
    payload=proposals()
    if kind=="goal":
        if case=="duplicate":
            initial.npc_goals.append(initial.npc_goals[0].model_copy(deep=True))
        else:
            initial.npc_goals[0].last_updated_turn=1
    else:
        prior=WorldTaskRecord(id="verify",title="核验任务",owner_character_ids=["mira"],
            status="open",created_turn=0,updated_turn=1 if case=="future" else 0)
        initial.tasks=[prior] if case=="future" else [prior,prior.model_copy(deep=True)]
    delta=StateDelta.model_validate(payload)
    out=StateTransitionService.apply_with_outcome(world,initial,delta,1)
    rejected="npc_goal_update" if kind=="goal" else "task_update"
    assert not any(r.kind==rejected for r in out.receipts)
    assert any(r.kind=="npc_memory" for r in out.receipts)
    assert (out.state.npc_goals==initial.npc_goals if kind=="goal" else out.state.tasks==initial.tasks)
    assert reconcile_story_turn(DRAFT,AcceptedNarrativeContext(
        world,initial,delta,out.state,proposal_receipts=out.receipts)).speaker_name=="旁白"

