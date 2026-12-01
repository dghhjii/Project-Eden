"""F3: supported plan lifecycle and structured narrative acceptance."""
import pytest

from app.schemas import StateDelta, WorldEventRecord, NPCScheduleEntry
from app.services.state_transition import StateTransitionService
from app.services.state_engine import create_initial_world_state
from app.services.narrative_consistency import AcceptedNarrativeContext, reconcile_story_turn
from test_state_engine import make_world, make_opening, _add_test_goals, _add_plan_schedules, _make_plan
from test_post_event_outcomes import DRAFT


def fixture(npc=False):
    world = make_world()
    _add_test_goals(world)
    _add_plan_schedules(world)
    if npc:
        world.world_bible.characters[1].daily_schedule = [NPCScheduleEntry(
            id="mira-harbor", start_minute=480, end_minute=720,
            location_id="harbor", activity="核验档案")]
    initial = create_initial_world_state(world, make_opening())
    initial.events.append(WorldEventRecord(
        id="plan-clue", turn_index=0, summary="共同发现档案线索",
        location_id="harbor", participant_character_ids=["lyra","mira"],
        known_by_character_ids=["lyra","mira"], day_index=initial.day_index,
        minute_of_day=initial.minute_of_day))
    plan = _make_plan("audit-plan")
    plan["source_event_id"] = "plan-clue"
    if npc:
        plan.update(character_id="mira",goal_id="audit-records")
        plan["steps"][2]["target_character_id"]="lyra"
    return world,initial,plan


def action(plan, *, travel=False):
    return {"id":"audit-action", "character_id":plan["character_id"],"plan_id":plan["id"],
            "step_id":"travel-to-archive" if travel else "inspect-harbor-records",
            "action_type":"travel" if travel else "investigate",
            "status":"in_progress" if travel else "completed","progress":0 if travel else 100,
            "summary":"执行计划步骤","source_event_id":"plan-clue","travel_minutes":60}


def settle(world,state,payload):
    delta = StateDelta.model_validate({"time_advance_minutes":0,**payload})
    before = state.model_dump_json()
    outcome = StateTransitionService.apply_with_outcome(world,state,delta,state.turn_index+1)
    assert outcome.status=="accepted" and state.model_dump_json()==before
    return delta,outcome


def narrative(world,prior,delta,outcome,final=None):
    return reconcile_story_turn(DRAFT,AcceptedNarrativeContext(
        world,prior,delta,outcome.state if final is None else final,
        proposal_receipts=outcome.receipts))


@pytest.mark.parametrize("case",["valid","bad_source","bad_step","alias_shadow","duplicate_alias",
    "canonical_duplicate","rejected_goal","valid_terminal_goal","duplicate_goal","future_goal"])
def test_plan_creation_actual_accepted_goal_and_source(case):
    world,initial,plan=fixture()
    payload={"npc_plan_creations":[plan]}
    if case=="bad_source":
        plan["source_event_id"]="missing"
    elif case=="bad_step":
        plan["steps"][0]["location_id"]="ghost"
    elif case=="alias_shadow":
        payload["events"]=[{"id":"plan-clue","summary":"拒绝事件","location_id":"ghost"}]
    elif case in {"duplicate_alias","canonical_duplicate"}:
        plan["source_event_id"]="duplicate" if case=="duplicate_alias" else "turn-1-duplicate"
        payload["events"]=[
            {"id":"duplicate","summary":"线索","location_id":"harbor","participant_character_ids":["lyra"]},
            {"id":"duplicate","summary":"冲突","location_id":"ghost"}]
    elif case in {"rejected_goal","valid_terminal_goal"}:
        payload["npc_goal_updates"]=[{"character_id":"lyra","goal_id":"recover-map",
            "status":"completed","progress":50 if case=="rejected_goal" else 100,
            "source_event_id":"plan-clue"}]
    elif case=="duplicate_goal":
        initial.npc_goals.append(initial.npc_goals[0].model_copy(deep=True))
    elif case=="future_goal":
        initial.npc_goals[0].last_updated_turn=1
    delta,out=settle(world,initial,payload)
    accepted=case in {"valid","rejected_goal"}
    assert bool(out.state.npc_plans)==accepted
    assert any(r.kind=="npc_plan_creation" for r in out.receipts)==accepted
    if case=="valid":
        assert narrative(world,initial,delta,out)==DRAFT
    else:
        assert narrative(world,initial,delta,out).speaker_name=="旁白"


@pytest.mark.parametrize("case",["valid","invalid_status","missing_source","alias_shadow","duplicate_plan",
    "future_plan","altered_final","removed_source","sequential"])
def test_plan_status_exact_receipt_and_final_record(case):
    world,initial,plan=fixture()
    _,created=settle(world,initial,{"npc_plan_creations":[plan]})
    prior=created.state
    update={"plan_id":plan["id"],"status":"paused","reason":"暂缓","source_event_id":"plan-clue"}
    payload={"npc_plan_status_updates":[update]}
    if case=="invalid_status":
        update["status"]="active"
    elif case=="missing_source":
        update["source_event_id"]="absent"
    elif case=="alias_shadow":
        payload["events"]=[{"id":"plan-clue","summary":"拒绝事件","location_id":"ghost"}]
    elif case=="duplicate_plan":
        prior.npc_plans.append(prior.npc_plans[0].model_copy(deep=True))
    elif case=="future_plan":
        prior.npc_plans[0].updated_turn=prior.turn_index+1
    elif case=="sequential":
        payload["npc_plan_status_updates"].append({**update,"status":"active","reason":"恢复"})
    delta,out=settle(world,prior,payload)
    final=out.state.model_copy(deep=True)
    if case=="altered_final":
        final.npc_plans[0].status_reason="伪造原因"
    elif case=="removed_source":
        final.events=[e for e in final.events if e.id!="plan-clue"]
    accepted=case in {"valid","altered_final","removed_source","sequential"}
    assert any(r.kind=="npc_plan_status" for r in out.receipts)==accepted
    if not accepted:
        assert out.state.npc_plans==prior.npc_plans
    result=narrative(world,prior,delta,out,final)
    assert (result==DRAFT)==(case in {"valid","sequential"})


@pytest.mark.parametrize("npc",[False,True])
@pytest.mark.parametrize("case",["valid","blocked","wrong_step","alias_shadow","future_source",
    "altered_event","altered_plan","rejected_sibling","travel","altered_travel"])
def test_plan_action_exact_event_record_and_travel(npc,case):
    world,initial,plan=fixture(npc)
    payload={"npc_plan_creations":[plan],"npc_actions":[action(plan)]}
    if case in {"travel","altered_travel"}:
        plan["steps"][0]["id"]="travel-to-archive"
        plan["steps"][0]["action_type"]="travel"
        plan["steps"][0]["location_id"]="archive"
        plan["steps"][1]["id"]="inspect-harbor-records"
        plan["steps"][1]["action_type"]="investigate"
        plan["steps"][1]["depends_on_step_ids"]=["travel-to-archive"]
        payload["npc_actions"]=[action(plan,travel=True)]
    elif case=="blocked":
        plan["steps"][0]["location_id"]="archive"
    elif case=="wrong_step":
        payload["npc_actions"][0]["step_id"]="missing"
    elif case=="alias_shadow":
        payload["events"]=[{"id":"plan-clue","summary":"拒绝事件","location_id":"ghost"}]
    elif case=="future_source":
        initial.events[-1].minute_of_day+=1
    elif case=="rejected_sibling":
        payload["npc_actions"].append({**payload["npc_actions"][0],"id":"rejected-action"})
    delta,out=settle(world,initial,payload)
    final=out.state.model_copy(deep=True)
    if case=="altered_event":
        next(e for e in final.events if e.event_type=="npc_action").summary="替换行动"
    elif case=="altered_plan":
        final.npc_plans[0].steps[0].progress=50
    elif case=="altered_travel":
        final.npc_travel[0].arrival_absolute_minute+=15
    accepted=case in {"valid","altered_event","altered_plan","rejected_sibling","travel","altered_travel"}
    assert sum(r.kind=="npc_plan_action" for r in out.receipts)==int(accepted)
    assert sum(e.event_type=="npc_action" for e in out.state.events)==int(accepted)
    if accepted:
        receipt=next(r for r in out.receipts if r.kind=="npc_plan_action")
        assert receipt.event_id=="turn-1-npc-action-audit-action"
        assert any(m.source_event_id==receipt.event_id for m in out.state.npc_memories)
    elif out.state.npc_plans:
        assert out.state.npc_plans[0].steps[0].status=="pending"
    assert (narrative(world,initial,delta,out,final)==DRAFT)==(case in {"valid","travel"})


def test_direct_model_npc_relationship_and_invalid_exploration_not_narrative_facts():
    world,initial,_=fixture()
    for payload in [
        {"npc_relationship_changes":[{"source_character_id":"mira","target_character_id":"lyra",
            "change":"trust_increase","source_event_id":"plan-clue"}]},
        {"explored_location_ids":["ghost"]},
    ]:
        delta,out=settle(world,initial,payload)
        assert out.state.npc_relationships==initial.npc_relationships
        assert out.state.explored_location_ids==initial.explored_location_ids
        assert narrative(world,initial,delta,out).speaker_name=="旁白"

@pytest.mark.parametrize("case",["action_accepted","action_rejected","deferred_order","reactivate"])
def test_plan_goal_order_uses_actual_accepted_evidence(case):
    world,initial,plan=fixture()
    payload={"npc_plan_creations":[plan]}
    goal={"character_id":"lyra","goal_id":"recover-map","status":"completed",
          "progress":100,"source_event_id":"audit-action"}
    if case=="reactivate":
        initial.npc_goals[0].status="suspended"
        payload["npc_goal_updates"]=[{**goal,"status":"active","progress":20,
                                     "source_event_id":"plan-clue"}]
    else:
        payload["npc_actions"]=[action(plan)]
        payload["npc_goal_updates"]=[goal]
        if case=="action_rejected":
            payload["npc_actions"][0]["step_id"]="missing"
        elif case=="deferred_order":
            # The later known historical citation must not jump over a
            # deferred terminal update to the same goal.
            payload["npc_goal_updates"].append({**goal,"status":"active",
                "progress":30,"source_event_id":"plan-clue"})
    delta,out=settle(world,initial,payload)
    assert len(out.state.npc_plans)==1
    goal_record=next(g for g in out.state.npc_goals if g.character_id=="lyra")
    expected_status="completed" if case in {"action_accepted","deferred_order"} else "active"
    assert goal_record.status==expected_status
    if expected_status=="completed":
        assert goal_record.last_event_id=="turn-1-npc-action-audit-action"
    result=narrative(world,initial,delta,out)
    assert (result==DRAFT)==(case in {"action_accepted","reactivate"})
    if case=="deferred_order":
        assert [r.proposal_index for r in out.receipts if r.kind=="npc_goal_update"]==[0]


@pytest.mark.parametrize("case",["valid","blocked","altered","failure","stale","retry"])
def test_plan_lifecycle_both_apis_and_transaction_boundary(tmp_path,monkeypatch,case):
    from fastapi.testclient import TestClient
    from app import main as main_module
    from app.database import get_connection
    from app.repositories.sessions import create_session,get_session,append_turn
    from app.schemas import CacheMetrics
    from app.services.decision_router import ActionRoute

    monkeypatch.setenv("EDEN_DATABASE_PATH",str(tmp_path/"plan-outcomes.db"))
    monkeypatch.setenv("EDEN_BUDGET_ENABLED","false")
    world,initial,plan=fixture(npc=True)
    sid=create_session(world,make_opening())["session_id"]
    with get_connection() as db:
        db.execute("UPDATE game_sessions SET world_state_json=? WHERE id=?",(initial.model_dump_json(),sid))
    payload={"npc_plan_creations":[plan],"npc_actions":[action(plan)]}
    if case in {"blocked","retry"}:
        payload["npc_actions"][0]["step_id"]="missing"
    calls=[]
    race=False
    async def route(request,*,runtime_metadata=None):
        return ActionRoute(mode="deepseek",reason="test")
    async def story(request,*,runtime_metadata=None):
        calls.append(request.world_state.turn_index)
        return DRAFT,StateDelta.model_validate({"time_advance_minutes":0,**payload}),"mock",CacheMetrics(estimated_cost_usd=0.25)
    async def social(world,previous,state,turn_index,*,runtime_metadata=None, dispatcher=None):
        nonlocal race
        if case=="altered":
            state.npc_plans[0].steps[0].progress=50
        if case=="stale" and race:
            race=False
            saved=get_session(sid)
            winning=StateTransitionService.apply_with_outcome(
                world,saved["world_state"],StateDelta(time_advance_minutes=0),1).state
            assert append_turn(session_id=sid,player_action="winner",turn=DRAFT,
                history=["winner"],world_state=winning,expected_turn_count=0,
                request_id="winner",runtime_metadata=saved["runtime_metadata"],
                expected_database_generation=saved["database_generation"],
                expected_runtime_metadata=saved["runtime_metadata"])==1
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
    get_session(sid)
    before=rows()
    req={"player_action":"核验","request_id":"plan-outcome"}
    if case=="failure":
        with get_connection() as db:
            db.execute("CREATE TRIGGER reject_plan BEFORE INSERT ON session_turns BEGIN SELECT RAISE(ABORT,'fail'); END")
    race=case=="stale"
    saved=client.post(f"/api/sessions/{sid}/turns",json=req)
    if case=="failure":
        assert saved.status_code==500 and rows()==before
        with get_connection() as db:
            db.execute("DROP TRIGGER reject_plan")
        saved=client.post(f"/api/sessions/{sid}/turns",json=req)
    if case=="stale":
        assert saved.status_code==409,saved.text
        snapshot=get_session(sid)
        assert not snapshot["world_state"].npc_plans
        assert snapshot["runtime_metadata"].total_calls==0
        assert len(rows()[1])==1
        saved=client.post(f"/api/sessions/{sid}/turns",json=req)
    assert saved.status_code==200,saved.text
    for response in [ephemeral,saved]:
        data=response.json()
        assert len(data["world_state"]["npc_plans"])==1
        step=data["world_state"]["npc_plans"][0]["steps"][0]
        if case in {"blocked","retry"}:
            assert step["status"]=="pending" and data["turn"]["speaker_name"]=="旁白"
            assert not any(e["event_type"]=="npc_action" for e in data["world_state"]["events"])
        elif case=="altered":
            assert step["progress"]==50 and data["turn"]["speaker_name"]=="旁白"
        else:
            assert step["progress"]==100 and data["turn"]["chapter"]==DRAFT.chapter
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
        payload={"npc_actions":[action(plan)]}
        again=client.post(f"/api/sessions/{sid}/turns",json={"player_action":"再试","request_id":"retry-plan"})
        assert again.status_code==200,again.text
        assert again.json()["turn"]["chapter"]==DRAFT.chapter
        assert again.json()["world_state"]["npc_plans"][0]["steps"][0]["progress"]==100
        assert get_session(sid)["runtime_metadata"].total_calls==2

def social_batch(state, **kwargs):
    from app.services.state_transition import SocialSimulationProposal, social_proposal_base_digest
    return SocialSimulationProposal(
        evaluated_turn=state.turn_index, evaluated_day=state.day_index,
        evaluated_minute=state.minute_of_day, base_digest=social_proposal_base_digest(state),
        **kwargs)


@pytest.mark.parametrize("first_accepted",[True,False])
def test_director_and_jev_share_one_npc_plan_action_per_turn(first_accepted):
    from app.schemas import NPCActionProposal
    from app.services.jev_simulation import _eligible_autonomous_plan_action
    from app.services.state_engine import resolve_npc_presence
    world,initial,plan=fixture(npc=True)
    world.world_bible.characters[1].simulation_tier="supporting"
    first=action(plan)
    if not first_accepted:
        first["step_id"]="missing"
    delta,out=settle(world,initial,{"npc_plan_creations":[plan],"npc_actions":[first]})
    prior=out.state
    presence={p.character_id:p for p in resolve_npc_presence(
        world,prior.day_index,prior.minute_of_day,prior.npc_travel)}
    offered=_eligible_autonomous_plan_action(world,prior,"mira",presence)
    assert (offered is None)==first_accepted
    second=action(plan,travel=first_accepted)
    second["id"]="second-action"
    result,warnings=StateTransitionService.apply_social_proposal(
        world,prior,social_batch(prior,npc_actions=(NPCActionProposal.model_validate(second),)))
    assert result.last_jev_evaluation_turn==1
    assert len([e for e in result.events if e.event_type=="npc_action"])==1
    if first_accepted:
        assert result.npc_plans==prior.npc_plans and result.npc_travel==prior.npc_travel
        assert result.events==prior.events and result.npc_memories==prior.npc_memories
        assert any("每回合最多" in warning for warning in warnings)
    else:
        assert result.npc_plans[0].steps[0].status=="completed"
        # Background success cannot authorize a rejected primary occurrence.
        assert narrative(world,initial,delta,out,result).speaker_name=="旁白"


def test_director_and_jev_share_faction_action_limit_without_blocking_independent_actor():
    from app.schemas import FactionActionProposal
    from test_state_engine import make_faction_world
    world=make_faction_world()
    initial=create_initial_world_state(world,make_opening())
    first={"id":"primary-diplomacy","faction_id":"archive-guild","target_faction_id":"harbor-union",
           "action_type":"diplomacy","actor_character_ids":["lyra"],"target_character_ids":["mira"],
           "summary":"达成资料运输协议","source_event_id":"opening-scene",
           "influence_delta":4,"cohesion_delta":1,"resource_deltas":{"资金":-5},"relation_delta":12}
    _,out=settle(world,initial,{"faction_actions":[first]})
    prior=out.state
    source=next(e.id for e in prior.events if e.event_type=="faction_action")
    repeated=FactionActionProposal.model_validate({**first,"id":"repeat-diplomacy","source_event_id":source})
    independent=FactionActionProposal(id="independent-reform",faction_id="harbor-union",
        action_type="internal_reform",actor_character_ids=["mira"],summary="完善港口商会管理",
        source_event_id=source,influence_delta=3)
    result,warnings=StateTransitionService.apply_social_proposal(
        world,prior,social_batch(prior,faction_actions=(repeated,independent)))
    assert len([e for e in result.events if e.event_type=="faction_action"])==2
    assert not any("repeat-diplomacy" in e.id for e in result.events)
    assert any("independent-reform" in e.id for e in result.events)
    assert next(f for f in result.faction_states if f.faction_id=="archive-guild")==next(
        f for f in prior.faction_states if f.faction_id=="archive-guild")
    assert any("每回合最多" in warning for warning in warnings)


@pytest.mark.parametrize("npc",[False,True])
def test_accepted_blocked_plan_step_retains_fact_but_not_success_prose(npc):
    world,initial,plan=fixture(npc)
    proposal={**action(plan),"status":"blocked","progress":20}
    delta,out=settle(world,initial,{"npc_plan_creations":[plan],"npc_actions":[proposal]})
    assert out.state.npc_plans[0].steps[0].status=="blocked"
    assert out.state.npc_plans[0].steps[0].progress==20
    assert any(r.kind=="npc_plan_action" for r in out.receipts)
    assert any(e.event_type=="npc_action" for e in out.state.events)
    result=narrative(world,initial,delta,out)
    assert result.speaker_name=="旁白" and result.chapter=="NPC 行动受阻"
    assert "未达成预期" in result.narration


def test_unrecognized_location_cannot_be_authorized_by_legacy_projection():
    world,initial,_=fixture()
    initial.explored_location_ids.append("ghost")
    initial.current_location_id="ghost"
    delta,out=settle(world,initial,{"current_location_id":"ghost","explored_location_ids":["ghost"]})
    assert out.state.current_location_id=="ghost"  # reject, not silently rewrite legacy facts
    assert narrative(world,initial,delta,out).speaker_name=="旁白"


def test_jev_duplicate_npc_relationship_record_cannot_authorize_ambiguous_write():
    from app.schemas import CharacterProfile, NPCRelationshipRecord, NPCRelationshipChangeProposal
    world,initial,_=fixture(npc=True)
    world.world_bible.characters[1].simulation_tier="supporting"
    world.world_bible.characters.append(CharacterProfile(id="worker",name="雇员",simulation_tier="background"))
    initial.turn_index=1
    initial.events.append(WorldEventRecord(
        id="known-talk",turn_index=1,summary="共同核对档案",event_type="npc_interaction",
        participant_character_ids=["mira","worker"],known_by_character_ids=["mira","worker"]))
    prior=NPCRelationshipRecord(source_character_id="mira",target_character_id="worker",trust=10)
    initial.npc_relationships=[prior,prior.model_copy(deep=True)]
    proposal=NPCRelationshipChangeProposal(source_character_id="mira",target_character_id="worker",
        change="trust_increase",source_event_id="known-talk")
    final,warnings=StateTransitionService.apply_social_proposal(
        world,initial,social_batch(initial,npc_relationship_changes=(proposal,)))
    assert final.npc_relationships==initial.npc_relationships
    assert any("归属不明确" in warning for warning in warnings)


def test_f3_finite_matrix_names_every_public_state_delta_field():
    from pathlib import Path
    import re
    path = Path(__file__).resolve().parents[3] / "docs" / "F3_ACCEPTANCE_MATRIX.md"
    section = path.read_text(encoding="utf-8").split("## 1. 公开 StateDelta 全字段", 1)[1].split("## 2.", 1)[0]
    fields = re.findall(r"^\| `([a-z_]+)` \|", section, re.MULTILINE)
    assert len(fields) == len(set(fields))
    assert set(fields) == set(StateDelta.model_fields)
