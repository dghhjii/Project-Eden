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
