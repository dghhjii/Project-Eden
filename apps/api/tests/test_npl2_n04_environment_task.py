"""N04: actual F2/F3 environment, rule eligibility, tasks and opportunity lifecycle."""
import pytest

from app.domain.actions import ActionProposal, ActionRequest, OpportunityOpenPayload, RuleActionPayload
from app.domain.entities import ComponentInstance, EntityDefinition, EntityProvenance, EntityRef
from app.schemas import StateDelta, WorldEventRecord, WorldLocation, WorldState
from app.services import npl_environment_task as n04
from app.services import opportunity_rules as op
from app.services.action_executor import ActionExecutor
from app.services.action_preconditions import build_action_validation_context, validate_action_preconditions
from app.services.state_transition import StateTransitionService, migrate_world_state
from app.services.structured_actions import action_options
from test_director_opportunities import prepare, configure, both, configure_api
from test_f6_exit_matrix import seed
from test_local_npc_behavior import offline


def contract(world, key, operation, source, actor="mira", **params):
    world.world_bible.entities.append(EntityDefinition(
        ref=EntityRef(kind=n04.KIND, id=key), name="Reviewed " + key,
        provenance=EntityProvenance(source_kind="creative_addition", note="Manually reviewed N04"),
        components={n04.CONFIG: ComponentInstance(type_id=n04.CONFIG, data={
            "operation": operation, "actor_id": actor, "source_event_id": source, **params,
        })},
    ))


def accepted_actor_event(state, key, actor="mira", *, player_knows=True):
    ref = EntityRef(kind="character", id=actor)
    return WorldEventRecord(
        id=key, source_action_id=key, event_type="npc_interaction",
        turn_index=state.turn_index, summary="已接受的独立角色行为",
        actor_ref=ref, target_refs=[EntityRef(kind="character", id="worker")],
        participant_character_ids=[actor, "worker"],
        known_by_character_ids=list(dict.fromkeys([actor, "worker"] + (["hero"] if player_knows else []))),
        location_id="port", world_time=state.world_time,
        day_index=state.day_index, minute_of_day=state.minute_of_day,
    )


def initial_stage(world, initial):
    outcome = StateTransitionService.apply_with_outcome(
        world, initial, StateDelta(time_advance_minutes=0), initial.turn_index + 1,
    )
    assert outcome.status == "accepted"
    return outcome.state


def settle(world, stage):
    proposed, = n04.proposals_for(world, stage)
    before = stage.model_dump_json()
    request = n04.request_for(world, stage, proposed)
    ctx = build_action_validation_context(world, stage)
    checked = validate_action_preconditions(ctx, request, proposed)
    assert checked.is_valid, checked.issues
    f2 = ActionExecutor().execute(ctx, request, proposed, checked)
    assert f2.status == "accepted"
    result, receipt = StateTransitionService.apply_reviewed_environment_task(world, stage, proposed)
    assert receipt is not None and receipt in result.events
    assert stage.model_dump_json() == before
    assert result.model_copy(update={"events": stage.events}) == f2.candidate_state
    assert n04.proposals_for(world, result) == ()
    assert migrate_world_state(world, result.model_dump(mode="json")) == (result, False)
    return result, receipt


def test_location_closure_blocks_real_movement_then_expires_without_rewriting_clock():
    world, initial, _ = prepare()
    world.world_bible.locations.append(WorldLocation(id="warehouse", name="仓库", description="测试地点"))
    contract(world, "gate", "location_state_change", "gate-source",
             location_id="warehouse", duration_minutes=30)
    stage = initial_stage(world, initial)
    stage.events.append(accepted_actor_event(stage, "gate-source"))
    closed, _ = settle(world, stage)
    assert not n04.location_available(world, closed, "warehouse")
    assert closed.current_location_id == "port"
    denied = StateTransitionService.apply_with_outcome(
        world, closed, StateDelta(time_advance_minutes=0, current_location_id="warehouse"),
        closed.turn_index + 1,
    )
    assert denied.state.current_location_id == "port"
    assert denied.state.minute_of_day == closed.minute_of_day
    later = StateTransitionService.apply_with_outcome(
        world, denied.state, StateDelta(time_advance_minutes=30, current_location_id="warehouse"),
        denied.state.turn_index + 1,
    )
    assert later.state.current_location_id == "warehouse"
    assert n04.location_available(world, later.state, "warehouse")


def rule_fixture():
    world, initial, _ = prepare()
    world.world_bible.mechanics = {
        "version": 1, "attributes": {"stock": {
            "label": "物资", "kind": "integer", "default": 0, "minimum": 0, "maximum": 20}},
        "actions": {"work": {"label": "整理物资", "minutes": 5,
            "success_effects": [{"role": "actor", "attribute": "stock", "op": "add", "value": 1}]}},
    }
    initial.entity_attributes = {
        **{f"character:{c.id}": {"stock": 0} for c in world.world_bible.characters},
        **{f"faction:{f.id}": {"stock": 0} for f in world.world_bible.factions},
    }
    return world, initial


def rule_check(world, state):
    request = ActionRequest(
        action_id="n04-work", intent="整理物资", actor_ref=EntityRef(kind="character", id="hero"),
        requested_by="player", expected_turn_index=state.turn_index, rule_version=1,
    )
    proposal = ActionProposal(
        action_id=request.action_id, proposal_id=request.action_id, action_kind="player.rule",
        payload=RuleActionPayload(rule_id="work"),
    )
    context = build_action_validation_context(world, state)
    return context, request, proposal, validate_action_preconditions(context, request, proposal)


@pytest.mark.parametrize("remove", [True, False])
def test_modifier_blocks_real_f2_then_owner_removes_or_game_clock_expires(remove):
    world, initial = rule_fixture()
    contract(world, "storm", "modifier_apply", "storm-source",
             location_id="port", rule_id="work", duration_minutes=30)
    if remove:
        contract(world, "clear", "modifier_remove", "clear-source", modifier_id="storm")
    stage = initial_stage(world, initial)
    assert rule_check(world, stage)[3].is_valid
    stage.events.append(accepted_actor_event(stage, "storm-source"))
    blocked, _ = settle(world, stage)
    assert blocked.entity_attributes == stage.entity_attributes
    ctx, req, prop, check = rule_check(world, blocked)
    assert "n04_environment_modifier" in {i.code for i in check.issues}
    rejected = ActionExecutor().execute(ctx, req, prop, check)
    assert rejected.status == "blocked" and rejected.candidate_state == blocked
    assert "work" not in {option.selection.action_id for option in action_options(world, blocked, ("ephemeral",))}
    if remove:
        next_state = blocked.model_copy(deep=True)
        next_state.turn_index += 1
        next_state.events.append(accepted_actor_event(next_state, "clear-source"))
        ready, _ = settle(world, next_state)
    else:
        ready = StateTransitionService.apply_with_outcome(
            world, blocked, StateDelta(time_advance_minutes=30), blocked.turn_index+1,
        ).state
    ctx, req, prop, check = rule_check(world, ready)
    assert check.is_valid
    success = ActionExecutor().execute(ctx, req, prop, check)
    assert success.status == "accepted"
    assert success.candidate_state.entity_attributes["character:hero"]["stock"] == 1


def test_opportunity_close_is_neither_player_refusal_nor_expiry():
    world, initial, _ = prepare()
    configure(world, goal="g2")
    contract(world, "withdraw", "opportunity_close", "issuer-withdraws", opportunity_id="slot")
    stage = initial_stage(world, initial)
    entity, spec, _ = op.config_for(world, "slot")
    rid = op.event_id("slot", stage.turn_index)
    proposal = ActionProposal(
        action_id=rid, proposal_id=rid, action_kind="system.opportunity_open",
        target_refs=[entity.ref], location_ref=EntityRef(kind="location", id=spec.location_id),
        payload=OpportunityOpenPayload(opportunity_id="slot", base_digest=op.snapshot_digest(stage)),
    )
    opened, opening = StateTransitionService.apply_director_opportunity(world, stage, proposal)
    assert opening is not None and op.claim_available(world, opened, "slot")
    advance = opened.model_copy(deep=True)
    advance.turn_index += 1
    advance.events.append(accepted_actor_event(advance, "issuer-withdraws"))
    closed, receipt = settle(world, advance)
    record = op.read_record(world, closed, "slot", spec)
    assert op.closed_turn(record) == closed.turn_index and record.close_receipt_id == receipt.id
    assert record.claimed_turn is None and op.declined_turn(record) is None and op.expired_turn(record) is None
    assert not op.claim_available(world, closed, "slot")
    assert not op.open_legal(world, closed, "slot")
    from app.services.story_graph import build_story_graph
    from app.services.story_threads import summarize_goal_threads
    graph = build_story_graph(world, closed)
    assert any(n.key == ("opportunity", "slot") and n.status == "closed" for n in graph.nodes)
    row = next(t for t in summarize_goal_threads(graph) if t.goal_key == ("mira", "g2"))
    assert ("slot", "closed") in row.opportunity_states
    assert "opportunity_closed" in row.branch_predicates
    assert any(m.kind == "opportunity_closed" and receipt.id in m.evidence_ids for m in row.milestones)
    corrupt = closed.model_copy(deep=True)
    corrupt.entity_states = [e for e in corrupt.entity_states if e.ref.kind != n04.KIND]
    with pytest.raises(ValueError):
        migrate_world_state(world, corrupt)


def test_task_and_owned_objective_actual_consumers_and_terminal_guard():
    world, initial, _ = prepare()
    contract(world, "task", "task_introduce", "task-source",
             location_id="port", goal_id="g1", task_title="核对物资")
    contract(world, "suspend", "objective_change", "pause-source",
             goal_id="g1", goal_status="suspended")
    contract(world, "resume", "objective_change", "resume-source",
             goal_id="g1", goal_status="active")
    stage = initial_stage(world, initial)
    stage.events.append(accepted_actor_event(stage, "task-source"))
    tasked, _ = settle(world, stage)
    task = next(t for t in tasked.tasks if t.id == n04.receipt_id("task"))
    assert task.status == "open" and task.progress == 0 and task.owner_character_ids == ["mira"]
    assert task.goal_id == "g1"
    pause = tasked.model_copy(deep=True)
    pause.turn_index += 1
    pause.events.append(accepted_actor_event(pause, "pause-source"))
    paused, _ = settle(world, pause)
    goal = next(g for g in paused.npc_goals if (g.character_id,g.goal_id) == ("mira","g1"))
    assert goal.status == "suspended" and goal.progress == 0
    assert not n04.objective_available(world, paused, "mira", "g1")
    later = paused.model_copy(deep=True)
    later.turn_index += 1
    later.events.append(accepted_actor_event(later, "resume-source"))
    terminal = later.model_copy(deep=True)
    next(g for g in terminal.npc_goals if g.character_id == "mira" and g.goal_id == "g1").status = "completed"
    assert n04.proposals_for(world, terminal) == ()
    resumed, _ = settle(world, later)
    assert n04.objective_available(world, resumed, "mira", "g1")
    assert next(g for g in resumed.npc_goals if g.character_id == "mira" and g.goal_id == "g1").progress == 0


@pytest.mark.parametrize("fault", ["wrong_actor", "private", "unaccepted", "stale", "digest"])
def test_n04_environment_authority_rejects_bad_evidence(fault):
    world, initial = rule_fixture()
    contract(world, "storm", "modifier_apply", "storm-source",
             location_id="port", rule_id="work", duration_minutes=30)
    stage = initial_stage(world, initial)
    event = accepted_actor_event(stage, "storm-source", actor="worker" if fault=="wrong_actor" else "mira",
                                 player_knows=fault!="private")
    if fault == "unaccepted":
        event.source_action_id = None
    if fault == "stale":
        event.turn_index -= 1
    stage.events.append(event)
    before = stage.model_dump_json()
    if fault == "digest":
        proposal, = n04.proposals_for(world, stage)
        forged = proposal.model_copy(update={"payload": proposal.payload.model_copy(
            update={"base_digest": "0"*64})})
        assert StateTransitionService.apply_reviewed_environment_task(world, stage, forged) == (stage, None)
    else:
        assert n04.proposals_for(world, stage) == ()
    assert stage.model_dump_json() == before


def test_real_saved_ephemeral_task_offer_is_voluntary_and_not_premature(offline, monkeypatch):
    world, initial, _ = prepare()
    configure(world, goal="g2")
    contract(world, "task", "task_introduce", "turn-5-npc-interaction-n04-task",
             location_id="port", goal_id="g2", task_title="核查名额", opportunity_id="slot")
    assert not n04.task_offer_available(world, initial, "slot")
    configure_api(monkeypatch, {"time_advance_minutes": 0, "npc_interactions": [{
        "id": "n04-task", "actor_character_id": "mira", "target_character_id": "worker",
        "interaction_type": "conversation", "location_id": "port", "summary": "发布任务",
    }]})
    sid = seed(world, initial)
    reply = both(offline, world, initial.model_dump(mode="json"), sid, "我想与在场同伴谈谈近况", "n04-task")
    final = WorldState.model_validate(reply["world_state"])
    assert any(t.id == n04.receipt_id("task") and t.status == "open" and t.progress == 0 for t in final.tasks)
    assert op.claim_available(world, final, "slot")
    assert any(c["id"] == "director-opportunity-slot" for c in reply["turn"]["choices"])
    assert final.entity_attributes["character:hero"]["credit"] == 0
    assert offline.post(f"/api/sessions/{sid}/turns", json={
        "player_action": "我想与在场同伴谈谈近况", "request_id": "n04-task"}).status_code == 409
    from test_director_opportunities import LABEL
    from test_structured_actions import saved_options, ephemeral_options, choose
    for pool in (saved_options(offline, sid),
                 ephemeral_options(offline, world, reply["world_state"])):
        assert choose(pool, "opportunity_slot")["action_id"] == "opportunity_slot"
    claimed = both(offline, world, reply["world_state"], sid, LABEL, "n04-voluntary-claim")
    assert claimed["world_state"]["entity_attributes"]["character:hero"]["credit"] == 1
    assert not any(c["id"] == "director-opportunity-slot" for c in claimed["turn"]["choices"])
    # Claiming the offer is not evidence that the associated task is complete.
    task = next(t for t in claimed["world_state"]["tasks"] if t["id"] == n04.receipt_id("task"))
    assert task["status"] == "open" and task["progress"] == 0


def test_real_saved_task_and_offer_rollback_with_same_request_retry(offline, monkeypatch):
    from app.main import app
    from app.database import get_connection
    from app.repositories.sessions import get_session
    from fastapi.testclient import TestClient

    world, initial, _ = prepare()
    configure(world, goal="g2")
    contract(world, "task", "task_introduce", "turn-5-npc-interaction-n04-task",
             location_id="port", goal_id="g2", task_title="核查名额", opportunity_id="slot")
    configure_api(monkeypatch, {"time_advance_minutes": 0, "npc_interactions": [{
        "id": "n04-task", "actor_character_id": "mira", "target_character_id": "worker",
        "interaction_type": "conversation", "location_id": "port", "summary": "发布任务",
    }]})
    sid = seed(world, initial)
    before = get_session(sid)
    with get_connection() as db:
        db.execute("CREATE TRIGGER n04_abort_turn BEFORE INSERT ON session_turns "
                   "BEGIN SELECT RAISE(ABORT, 'n04 rollback'); END")
    client = TestClient(app, raise_server_exceptions=False)
    url = f"/api/sessions/{sid}/turns"
    payload = {"player_action": "我想与在场同伴谈谈近况", "request_id": "n04-rollback"}
    try:
        assert client.post(url, json=payload).status_code == 500
        after = get_session(sid)
        for key in ("world_state", "runtime_metadata", "history", "turn_count"):
            assert after[key] == before[key]
    finally:
        with get_connection() as db:
            db.execute("DROP TRIGGER IF EXISTS n04_abort_turn")
    accepted = client.post(url, json=payload)
    assert accepted.status_code == 200, accepted.text
    snapshot = get_session(sid)["world_state"]
    assert any(t.id == n04.receipt_id("task") and t.status == "open" for t in snapshot.tasks)
    assert op.claim_available(world, snapshot, "slot")
    assert client.post(url, json=payload).status_code == 409


def test_n04_owned_suspension_blocks_actual_f6_plan_action():
    world, initial, action_payload = prepare()
    contract(world, "pause", "objective_change", "pause-source",
             goal_id="g1", goal_status="suspended")
    stage = initial_stage(world, initial)
    stage.events.append(accepted_actor_event(stage, "pause-source"))
    paused, _ = settle(world, stage)
    outcome = StateTransitionService.apply_with_outcome(
        world, paused, StateDelta.model_validate(action_payload), paused.turn_index + 1,
    )
    assert outcome.status == "accepted"
    assert not any(e.id == f"turn-{paused.turn_index+1}-npc-action-exchange-step"
                   for e in outcome.state.events)
    plan = next(p for p in outcome.state.npc_plans if p.id == "inspect")
    assert plan.steps[0].progress == 0


def test_n04_wrong_modifier_owner_and_overlap_never_grant_removal():
    world, initial = rule_fixture()
    contract(world, "storm", "modifier_apply", "storm-source",
             location_id="port", rule_id="work", duration_minutes=30)
    contract(world, "bad-clear", "modifier_remove", "clear-source", actor="worker",
             modifier_id="storm")
    with pytest.raises(ValueError, match="original modifier issuer"):
        n04.validate_definitions(world)
    world.world_bible.entities.pop()
    contract(world, "overlap", "modifier_apply", "other-source",
             location_id="port", rule_id="work", duration_minutes=30)
    stage = initial_stage(world, initial)
    stage.events.append(accepted_actor_event(stage, "storm-source"))
    applied, _ = settle(world, stage)
    next_state = applied.model_copy(deep=True)
    next_state.turn_index += 1
    next_state.events.append(accepted_actor_event(next_state, "other-source"))
    assert n04.proposals_for(world, next_state) == ()
    assert not n04.rule_available(world, next_state, "work", "port")


def test_n04_tampered_f2_result_is_rejected_without_partial_task(monkeypatch):
    world, initial, _ = prepare()
    contract(world, "task", "task_introduce", "task-source",
             location_id="port", goal_id="g2", task_title="核查名额")
    stage = initial_stage(world, initial)
    stage.events.append(accepted_actor_event(stage, "task-source"))
    proposal, = n04.proposals_for(world, stage)
    actual = ActionExecutor.execute
    def corrupt(self, context, request, proposal, checks):
        result = actual(self, context, request, proposal, checks)
        if proposal.payload.kind == "environment_task":
            wrong = result.candidate_state.model_copy(deep=True)
            wrong.tasks[-1].status = "completed"
            wrong.tasks[-1].progress = 100
            return result.model_copy(update={"candidate_state": wrong})
        return result
    monkeypatch.setattr(ActionExecutor, "execute", corrupt)
    before = stage.model_dump_json()
    assert StateTransitionService.apply_reviewed_environment_task(world, stage, proposal) == (stage, None)
    assert stage.model_dump_json() == before


def test_closed_location_blocks_real_npc_departure_until_expiry():
    world, initial, _ = prepare()
    world.world_bible.locations.append(WorldLocation(id="warehouse", name="仓库", description="测试地点"))
    plan = next(p for p in initial.npc_plans if p.id == "inspect")
    step = plan.steps[0]
    step.action_type = "travel"
    step.location_id = "warehouse"
    step.target_character_id = None
    contract(world, "gate", "location_state_change", "gate-source",
             location_id="warehouse", duration_minutes=30)
    stage = initial_stage(world, initial)
    stage.events.append(accepted_actor_event(stage, "gate-source"))
    blocked, _ = settle(world, stage)
    delta = StateDelta.model_validate({"time_advance_minutes": 0, "npc_actions": [{
        "id": "n04-departure", "character_id": "mira", "plan_id": "inspect",
        "step_id": "start", "action_type": "travel", "status": "in_progress",
        "progress": 0, "travel_minutes": 30, "summary": "前往仓库",
        "source_event_id": "market-dispute",
    }]})
    rejected = StateTransitionService.apply_with_outcome(world, blocked, delta, blocked.turn_index+1)
    assert rejected.status == "accepted"
    assert not any(t.character_id == "mira" for t in rejected.state.npc_travel)
    expired = StateTransitionService.apply_with_outcome(
        world, rejected.state, StateDelta(time_advance_minutes=30),
        rejected.state.turn_index+1,
    ).state
    assert n04.location_available(world, expired, "warehouse")
    accepted = StateTransitionService.apply_with_outcome(world, expired, delta, expired.turn_index+1)
    assert accepted.status == "accepted"
    assert any(t.character_id == "mira" and t.to_location_id == "warehouse"
               for t in accepted.state.npc_travel)


def test_real_dual_api_modifier_hides_previously_eligible_structured_action(offline, monkeypatch):
    from test_structured_actions import saved_options, ephemeral_options

    world, initial = rule_fixture()
    contract(world, "storm", "modifier_apply", "turn-5-npc-interaction-n04-storm",
             location_id="port", rule_id="work", duration_minutes=30)
    configure_api(monkeypatch, {"time_advance_minutes": 0, "npc_interactions": [{
        "id": "n04-storm", "actor_character_id": "mira", "target_character_id": "hero",
        "interaction_type": "conversation", "location_id": "port", "summary": "物资整理暂时不可行",
    }]})
    sid = seed(world, initial)
    assert "work" in {o["selection"]["action_id"] for o in saved_options(offline, sid)["options"]}
    result = both(offline, world, initial.model_dump(mode="json"), sid, "我想与在场同伴谈谈近况", "n04-storm")
    snapshot = result["world_state"]
    assert any(e["id"] == n04.receipt_id("storm") for e in snapshot["events"])
    for pool in (saved_options(offline, sid), ephemeral_options(offline, world, snapshot)):
        assert "work" not in {o["selection"]["action_id"] for o in pool["options"]}
    assert snapshot["entity_attributes"]["character:hero"]["stock"] == 0
