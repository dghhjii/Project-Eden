"""N05 exact reviewed lifecycle, eligibility, accepted time and saved API tests."""
import json

import pytest

from app.domain.entities import ComponentInstance, EntityDefinition, EntityProvenance, EntityRef
from app.schemas import StateDelta, WorldState, WorldEventRecord
from app.services import npl_constraints_scheduling as n05
from app.services import opportunity_rules as op
from app.services.action_executor import ActionExecutor
from app.services.action_preconditions import build_action_validation_context, validate_action_preconditions
from app.services.state_transition import StateTransitionService, migrate_world_state
from app.services.structured_actions import action_options
from test_npl2_n04_environment_task import rule_fixture, rule_check, initial_stage, accepted_actor_event
from test_director_opportunities import both, configure_api, configure
from test_f6_exit_matrix import seed, NEUTRAL
from test_local_npc_behavior import offline


def contract(world, key, operation, source, actor="mira", **params):
    world.world_bible.entities.append(EntityDefinition(
        ref=EntityRef(kind=n05.KIND, id=key), name="Reviewed " + key,
        provenance=EntityProvenance(source_kind="creative_addition", note="Manual N05 authority"),
        components={n05.CONFIG: ComponentInstance(type_id=n05.CONFIG, data={
            "operation": operation, "actor_id": actor, "source_event_id": source, **params,
        })},
    ))


def start(world, key, operation="schedule", source="start-source", **extra):
    params = {"rule_id":"work","location_id":"port","duration_minutes":30}
    if operation != "apply":
        params["delay_minutes"] = 20
    params.update(extra)
    contract(world,key,operation,source,**params)


def advance(world,state,minutes=0):
    result = StateTransitionService.apply_with_outcome(
        world,state,StateDelta(time_advance_minutes=minutes),state.turn_index+1)
    assert result.status == "accepted", result.warnings
    return result.state


def settle(world,state,key,stage="accept",*,prunes=False):
    proposal = next(p for p in n05.proposals_for(world,state)
                    if (p.payload.definition_id,p.payload.stage)==(key,stage))
    before = state.model_dump_json()
    request = n05.request_for(world,state,proposal)
    ctx = build_action_validation_context(world,state)
    check = validate_action_preconditions(ctx,request,proposal)
    assert check.is_valid, check.issues
    f2 = ActionExecutor().execute(ctx,request,proposal,check)
    assert f2.status=="accepted"
    accepted,event = StateTransitionService.apply_reviewed_constraint_schedule(world,state,proposal)
    assert event is not None and event.id==n05.occurrence(key,stage)
    if not prunes:
        assert accepted.model_copy(update={"events":state.events}) == f2.candidate_state
    assert accepted.turn_index==state.turn_index and op.clock(accepted)==op.clock(state)
    assert state.model_dump_json()==before
    assert migrate_world_state(world,accepted.model_dump(mode="json"))==(accepted,False)
    assert StateTransitionService.apply_reviewed_constraint_schedule(world,accepted,proposal)==(accepted,None)
    return accepted


def assert_available(world,state,available):
    ctx,req,prop,checked=rule_check(world,state)
    assert checked.is_valid == available, checked.issues
    result=ActionExecutor().execute(ctx,req,prop,checked)
    assert (result.status=="accepted")==available
    if not available:
        assert "n05_action_restricted" in {i.code for i in checked.issues}
        assert result.candidate_state==state
    else:
        assert result.candidate_state.entity_attributes["character:hero"]["stock"] == 1
    assert ("work" in {o.selection.action_id for o in action_options(world,state,("ephemeral",))})==available


def test_direct_constraint_remove_restores_actual_f2_and_f8_eligibility():
    world,initial=rule_fixture()
    start(world,"restriction","apply")
    contract(world,"release","remove","release-source",target_id="restriction")
    state=initial_stage(world,initial)
    assert_available(world,state,True)
    state.events.append(accepted_actor_event(state,"start-source"))
    active=settle(world,state,"restriction")
    assert_available(world,active,False)
    denied = StateTransitionService.apply_with_outcome(
        world, active, StateDelta(time_advance_minutes=0, rule_actions=[
            {"action_id":"work","summary":"整理物资"},
        ]), active.turn_index+1, player_action="整理物资",
    )
    assert denied.state.entity_attributes==active.entity_attributes
    assert not any(r.kind=="rule_action" for r in denied.receipts)
    later=advance(world,active)
    later.events.append(accepted_actor_event(later,"release-source"))
    removed=settle(world,later,"release")
    assert n05.row_for(world,removed,"restriction").status=="removed"
    assert_available(world,removed,True)


@pytest.mark.parametrize("control",["none","reschedule","cancel"])
def test_schedule_exact_due_and_control_without_rewriting_history(control):
    world,initial=rule_fixture()
    start(world,"meeting")
    if control=="reschedule":
        contract(world,"control","reschedule","control-source",target_id="meeting",delay_minutes=40)
    elif control=="cancel":
        contract(world,"control","cancel","control-source",target_id="meeting")
    stage=initial_stage(world,initial)
    stage.events.append(accepted_actor_event(stage,"start-source"))
    pending=settle(world,stage,"meeting")
    first_receipt=next(e.model_dump_json() for e in pending.events if e.id==n05.occurrence("meeting"))
    original_due=op.clock(pending)+20
    assert n05.row_for(world,pending,"meeting").due==original_due
    assert_available(world,pending,True)
    next_state=advance(world,pending,5)
    if control!="none":
        next_state.events.append(accepted_actor_event(next_state,"control-source"))
        next_state=settle(world,next_state,"control")
    if control=="cancel":
        after=advance(world,next_state,60)
        assert n05.row_for(world,after,"meeting").status=="canceled"
        assert not n05.proposals_for(world,after)
        assert_available(world,after,True)
        return
    due=original_due if control=="none" else op.clock(next_state)+40
    assert n05.row_for(world,next_state,"meeting").due==due
    before=advance(world,next_state,due-op.clock(next_state)-1)
    assert not n05.proposals_for(world,before)
    assert_available(world,before,True)
    at_due=advance(world,before,1)
    active=settle(world,at_due,"meeting","fire")
    assert n05.row_for(world,active,"meeting").fired_minute==due
    assert_available(world,active,False)
    assert next(e.model_dump_json() for e in active.events if e.id==n05.occurrence("meeting"))==first_receipt
    expired=advance(world,active,30)
    done=settle(world,expired,"meeting","expire")
    assert n05.row_for(world,done,"meeting").status=="expired"
    assert_available(world,done,True)
    assert not n05.proposals_for(world,advance(world,done,60))


@pytest.mark.parametrize("mode",["trigger","wrong_actor","private","expiry","stale"])
def test_watch_only_fresh_owner_evidence_before_deadline(mode):
    world,initial=rule_fixture()
    start(world,"watch","condition_watch",goal_id="g2",goal_status="suspended")
    state=initial_stage(world,initial)
    state.events.append(accepted_actor_event(state,"start-source"))
    pending=settle(world,state,"watch")
    later=advance(world,pending,20 if mode=="expiry" else 5)
    goal=next(g for g in later.npc_goals if (g.character_id,g.goal_id)==("mira","g2"))
    goal.status="suspended"
    goal.last_updated_turn=later.turn_index
    goal.last_event_id="watch-source"
    ev=accepted_actor_event(later,"watch-source",actor="worker" if mode=="wrong_actor" else "mira",
                            player_knows=mode!="private")
    if mode=="stale":
        ev.turn_index-=1
    later.events.append(ev)
    if mode=="trigger":
        fired=settle(world,later,"watch","fire")
        assert_available(world,fired,False)
        assert "watch-source" in next(e.caused_by_event_ids for e in fired.events if e.id==n05.occurrence("watch","fire"))
    elif mode=="expiry":
        expired=settle(world,later,"watch","expire")
        assert n05.row_for(world,expired,"watch").fired_turn is None
        assert_available(world,expired,True)
    else:
        assert not n05.proposals_for(world,later)
        assert_available(world,later,True)


def test_owner_and_dedicated_decline_protection():
    world,initial=rule_fixture()
    start(world,"meeting")
    contract(world,"foreign","cancel","foreign-source",actor="worker",target_id="meeting")
    with pytest.raises(ValueError,match="control ownership"):
        n05.validate_definitions(world)
    world.world_bible.entities.clear()
    configure(world,goal="g2")
    decline=op.decline_rule_id("slot")
    world.world_bible.mechanics["actions"][decline]={"label":"同名普通规则","minutes":5}
    contract(world,"protected","apply","refusal-source",rule_id=decline,location_id="port",duration_minutes=10)
    with pytest.raises(ValueError,match="dedicated authority"):
        n05.validate_definitions(world)


@pytest.mark.parametrize("fault",["due","fire","receipt","digest"])
def test_persisted_schedule_cannot_be_rewritten_or_fabricated(fault):
    world,initial=rule_fixture()
    start(world,"meeting")
    state=initial_stage(world,initial)
    state.events.append(accepted_actor_event(state,"start-source"))
    pending=settle(world,state,"meeting")
    corrupt=pending.model_copy(deep=True)
    row=next(r for r in corrupt.entity_states if r.ref.kind==n05.KIND)
    data=row.components[n05.STATE].data
    if fault=="due":
        data["due"]+=1
    elif fault=="fire":
        data.update(status="active",fired_turn=corrupt.turn_index,fired_minute=op.clock(corrupt))
    elif fault=="receipt":
        corrupt.events=[e for e in corrupt.events if e.id!=n05.occurrence("meeting")]
    else:
        data["digest"]="0"*64
    with pytest.raises(ValueError):
        migrate_world_state(world,corrupt)


def test_due_stage_rejects_stale_and_tampered_f2_without_partial_write(monkeypatch):
    world,initial=rule_fixture()
    start(world,"meeting")
    state=initial_stage(world,initial)
    state.events.append(accepted_actor_event(state,"start-source"))
    pending=settle(world,state,"meeting")
    due=advance(world,pending,20)
    proposed,=n05.proposals_for(world,due)
    before=due.model_dump_json()
    forged=proposed.model_copy(update={"payload":proposed.payload.model_copy(update={"base_digest":"0"*64})})
    assert StateTransitionService.apply_reviewed_constraint_schedule(world,due,forged)==(due,None)
    original=ActionExecutor.execute
    def corrupt(self,context,request,proposal,checked):
        actual=original(self,context,request,proposal,checked)
        if proposal.payload.kind=="constraint_schedule":
            wrong=actual.candidate_state.model_copy(deep=True)
            wrong.entity_attributes["character:hero"]["stock"]=19
            return actual.model_copy(update={"candidate_state":wrong})
        return actual
    monkeypatch.setattr(ActionExecutor,"execute",corrupt)
    assert StateTransitionService.apply_reviewed_constraint_schedule(world,due,proposed)==(due,None)
    assert due.model_dump_json()==before


def test_schedule_fires_with_full_retained_history_and_survives_pruning():
    world,initial=rule_fixture()
    start(world,"meeting")
    state=initial_stage(world,initial)
    state.events.append(accepted_actor_event(state,"start-source"))
    pending=settle(world,state,"meeting")
    due=advance(world,pending,20)
    # A full newer retained window legitimately prunes the registration.
    due.events=[WorldEventRecord(id=f"later-{i}",turn_index=due.turn_index,
                                 day_index=due.day_index,minute_of_day=due.minute_of_day,
                                 summary="bounded history") for i in range(200)]
    # Make every retained revision strictly newer than the registration.
    due.turn_index+=2
    assert n05.row_for(world,due,"meeting").status=="pending"
    fired=settle(world,due,"meeting","fire",prunes=True)
    assert len(fired.events)==200
    assert sum(e.id==n05.occurrence("meeting","fire") for e in fired.events)==1
    assert_available(world,fired,False)


def setup_api(monkeypatch):
    world,initial=rule_fixture()
    start(world,"meeting",source="turn-5-npc-interaction-n05-schedule")
    fake,_=configure_api(monkeypatch,{"time_advance_minutes":0,"npc_interactions":[{
        "id":"n05-schedule","actor_character_id":"mira","target_character_id":"hero",
        "interaction_type":"conversation","location_id":"port","summary":"预定物资行动限制",
    }]})
    complete=fake.complete
    from app.services.completion_port import ModelResult
    async def reply(messages,**kwargs):
        revision=json.loads(messages[2]["content"].split("\n",1)[1])["turn_index"]
        if revision==4:
            return await complete(messages,**kwargs)
        fake.calls.append(revision)
        return ModelResult(content=json.dumps({"turn":NEUTRAL.model_dump(mode="json"),
            "state_delta":{"time_advance_minutes":20 if revision==5 else 30 if revision==6 else 0}}),
            model=fake.model,usage={"prompt_tokens":20,"completion_tokens":10})
    monkeypatch.setattr(fake,"complete",reply)
    return world,initial


def test_real_saved_ephemeral_scheduler_changes_options_and_no_extra_turn_clock(offline,monkeypatch):
    from test_structured_actions import saved_options,ephemeral_options
    world,initial=setup_api(monkeypatch)
    sid=seed(world,initial)
    registered=both(offline,world,initial.model_dump(mode="json"),sid,"观察","n05-registered")
    state=WorldState.model_validate(registered["world_state"])
    assert n05.row_for(world,state,"meeting").status=="pending"
    assert_available(world,state,True)
    fired=both(offline,world,registered["world_state"],sid,"等待","n05-fired")
    state=WorldState.model_validate(fired["world_state"])
    assert op.clock(state)==op.clock(initial)+20
    assert n05.row_for(world,state,"meeting").status=="active"
    for pool in (saved_options(offline,sid),ephemeral_options(offline,world,fired["world_state"])):
        assert "work" not in {o["selection"]["action_id"] for o in pool["options"]}
    assert sum(e.id==n05.occurrence("meeting","fire") for e in state.events)==1
    expired=both(offline,world,fired["world_state"],sid,"等待","n05-expired")
    state=WorldState.model_validate(expired["world_state"])
    assert op.clock(state)==op.clock(initial)+50
    assert n05.row_for(world,state,"meeting").status=="expired"
    assert_available(world,state,True)


def test_saved_due_trigger_sqlite_rollback_retry_once(offline,monkeypatch):
    from app.main import app
    from app.database import get_connection
    from app.repositories.sessions import get_session
    from fastapi.testclient import TestClient
    world,initial=setup_api(monkeypatch)
    sid=seed(world,initial)
    registered=both(offline,world,initial.model_dump(mode="json"),sid,"观察","n05-registered")
    before=get_session(sid)
    with get_connection() as db:
        db.execute("CREATE TRIGGER n05_abort_turn BEFORE INSERT ON session_turns "
                   "BEGIN SELECT RAISE(ABORT, 'n05 injected rollback'); END")
    client=TestClient(app,raise_server_exceptions=False)
    url=f"/api/sessions/{sid}/turns"
    body={"player_action":"等待","request_id":"n05-due"}
    try:
        assert client.post(url,json=body).status_code==500
        after=get_session(sid)
        for k in ("world_state","runtime_metadata","history","turn_count"):
            assert after[k]==before[k]
        assert n05.row_for(world,after["world_state"],"meeting").status=="pending"
    finally:
        with get_connection() as db:
            db.execute("DROP TRIGGER IF EXISTS n05_abort_turn")
    accepted=client.post(url,json=body)
    assert accepted.status_code==200,accepted.text
    state=get_session(sid)["world_state"]
    assert n05.row_for(world,state,"meeting").status=="active"
    assert sum(e.id==n05.occurrence("meeting","fire") for e in state.events)==1
    assert op.clock(state)==op.clock(initial)+20
    assert client.post(url,json=body).status_code==409


@pytest.mark.parametrize("operation",["cancel","reschedule","condition_watch"])
def test_real_dual_api_owner_control_or_fresh_goal_watch(offline,monkeypatch,operation):
    world,initial=rule_fixture()
    watch=operation=="condition_watch"
    start(world,"meeting",operation if watch else "schedule",
          source="turn-5-npc-interaction-n05-register",
          **({"goal_id":"g2","goal_status":"suspended"} if watch else {}))
    if not watch:
        contract(world,"control",operation,"turn-6-npc-interaction-n05-control",
                 target_id="meeting",**({"delay_minutes":40} if operation=="reschedule" else {}))
    def actor_delta(key,minutes=0):
        return {"time_advance_minutes":minutes,"npc_interactions":[{
            "id":key,"actor_character_id":"mira","target_character_id":"hero",
            "interaction_type":"conversation","location_id":"port","summary":"负责人自主决定",
        }]}
    fake,_=configure_api(monkeypatch,actor_delta("n05-register"))
    first_complete=fake.complete
    from app.services.completion_port import ModelResult
    async def reply(messages,**kwargs):
        revision=json.loads(messages[2]["content"].split("\n",1)[1])["turn_index"]
        if revision==4:
            return await first_complete(messages,**kwargs)
        fake.calls.append(revision)
        delta=actor_delta("n05-control",5) if revision==5 else {"time_advance_minutes":40}
        if watch and revision==5:
            delta["npc_goal_updates"]=[{"character_id":"mira","goal_id":"g2",
                "status":"suspended","progress":0,"source_event_id":"n05-control"}]
        return ModelResult(content=json.dumps({"turn":NEUTRAL.model_dump(mode="json"),"state_delta":delta}),
            model=fake.model,usage={"prompt_tokens":20,"completion_tokens":10})
    monkeypatch.setattr(fake,"complete",reply)
    sid=seed(world,initial)
    registered=both(offline,world,initial.model_dump(mode="json"),sid,"观察","n05-register")
    updated=both(offline,world,registered["world_state"],sid,"观察","n05-control")
    state=WorldState.model_validate(updated["world_state"])
    row=n05.row_for(world,state,"meeting")
    if watch:
        assert row.status=="active"
        assert row.fired_source_id=="turn-6-npc-interaction-n05-control"
        assert_available(world,state,False)
    elif operation=="cancel":
        assert row.status=="canceled"
        assert_available(world,state,True)
    else:
        assert row.status=="pending" and row.due==op.clock(state)+40
        assert_available(world,state,True)
    if not watch:
        next_turn=both(offline,world,updated["world_state"],sid,"等待","n05-later")
        state=WorldState.model_validate(next_turn["world_state"])
        assert n05.row_for(world,state,"meeting").status==("canceled" if operation=="cancel" else "active")
        assert_available(world,state,operation=="cancel")
