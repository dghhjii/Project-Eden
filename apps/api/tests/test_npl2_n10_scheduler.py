"""N10: real multi-turn game-time Delay scheduling through both API entries."""
import json

from app.schemas import (
    NplCompositionObservation, NplWaitObservation, StateDelta, WorldState,
    NplProgramContinuationFrame, NplProgramInstanceRecord,
    NplProgramWaitBoundaryRecord, StoryThreadGoalRef, StoryThreadRecord,
)
from app.repositories.sessions import get_session
from app.services.state_transition import StateTransitionService, migrate_world_state
from app.services import npl_dsl_compiler as compiler
from app.services import opportunity_rules as op
from app.services.completion_port import ModelResult
from test_director_opportunities import configure_api
from test_f6_exit_matrix import NEUTRAL, ok
from test_local_npc_behavior import offline
from test_npl2_n08_composition import _actor_payload, _review_and_seed, fixture as n08_fixture, n05
from test_npl2_n06_typed_dsl import install
from test_npl2_n09_lifecycle import _add_f7_goal_thread, _seeded_waiting_case
from test_npl2_n04_environment_task import accepted_actor_event


def _seeded_delay_case(delay_minutes=5, schedule_delay_minutes=None):
    world, initial, _ = n08_fixture(live=True, activate=True)
    initial, thread_id, _ = _add_f7_goal_thread(world, initial)

    # A previously accepted N05 schedule is due at the same F4 game minute
    # as the N09 Delay cursor. N10 must consume its FIRE stage, not replay its
    # one-turn ACCEPT stage or depend on a stale authored source event.
    schedule_entity = next(row for row in world.world_bible.entities
                           if row.ref.id == "meeting" and n05.CONFIG in row.components)
    schedule_data = schedule_entity.components[n05.CONFIG].data
    schedule_delay_minutes = delay_minutes if schedule_delay_minutes is None else schedule_delay_minutes
    schedule_data.update(
        operation="schedule", source_event_id="n10-schedule-source",
        delay_minutes=schedule_delay_minutes,
    )
    initial.events.append(accepted_actor_event(initial, "n10-schedule-source"))
    proposal = next(row for row in n05.proposals_for(world, initial)
                    if row.payload.definition_id == "meeting"
                    and row.payload.stage == "accept")
    initial, accepted_schedule = StateTransitionService.apply_reviewed_constraint_schedule(
        world, initial, proposal,
    )
    assert accepted_schedule is not None
    due = op.clock(initial) + schedule_delay_minutes
    assert n05.row_for(world, initial, "meeting").due == due

    program_entity = next(row for row in world.world_bible.entities
                          if row.ref.id == "mixed" and compiler.CONFIG in row.components)
    raw = program_entity.components[compiler.CONFIG].data
    temporal = {
        "kind": "delay", "id": "temporal",
        "minutes": delay_minutes, "child": "c",
    }
    raw["budget"]["horizon_minutes"] = max(raw["budget"]["horizon_minutes"], delay_minutes)
    child = next(node for node in raw["nodes"] if node["id"] == temporal["child"])
    child["capability"]["family"] = "scheduling"
    child["capability"]["operation"] = "schedule"
    raw["root"] = "root"
    raw["thread_goal"] = {"character_id": "mira", "goal_id": "n09-goal"}
    root_node = next(node for node in raw["nodes"] if node["id"] == "root")
    root_node["children"] = ["a", "b", temporal["id"]]
    raw["nodes"].append(temporal)
    raw["budget"]["effects"] = 3
    compiled, = [row for row in compiler.compile_world_programs(world)
                 if row.program_id == "mixed"]
    return world, initial, compiled, thread_id


def _configure_turn_clock(monkeypatch, first_turn_index, first_advance=4, second_advance=1, *, third_advance=0):
    fake, _ = configure_api(monkeypatch, _actor_payload())

    async def complete(messages, **kwargs):
        turn_index = json.loads(messages[2]["content"].split("\n", 1)[1])["turn_index"] + 1
        if turn_index == first_turn_index:
            delta = _actor_payload()
        elif turn_index == first_turn_index + 1:
            delta = {"time_advance_minutes": first_advance}
        elif turn_index == first_turn_index + 2:
            delta = {"time_advance_minutes": second_advance}
        elif turn_index == first_turn_index + 3:
            delta = {"time_advance_minutes": third_advance}
        else:
            delta = {"time_advance_minutes": 0}
        return ModelResult(
            content=json.dumps({
                "turn": NEUTRAL.model_dump(mode="json"),
                "state_delta": delta,
            }),
            model=fake.model,
            usage={"prompt_tokens": 24, "completion_tokens": 12},
        )

    monkeypatch.setattr(fake, "complete", complete)


def _both_turn(offline, world, snapshot, sid, action, request_id):
    ephemeral = ok(offline.post("/api/game/turn", json={
        "world": world.model_dump(mode="json"),
        "world_state": snapshot,
        "player_action": action,
    }))
    saved = ok(offline.post(f"/api/sessions/{sid}/turns", json={
        "player_action": action, "request_id": request_id,
    }))
    assert ephemeral["world_state"] == saved["world_state"]
    assert ephemeral["turn"] == saved["turn"]
    return saved


def test_n10_delay_waits_for_accepted_game_time_then_resumes_once_saved_and_ephemeral(
    offline, monkeypatch,
):
    world, initial, compiled, thread_id = _seeded_delay_case()
    sid, world, initial = _review_and_seed(offline, monkeypatch, world, initial)
    _configure_turn_clock(monkeypatch, initial.turn_index + 1)

    first = _both_turn(
        offline, world, initial.model_dump(mode="json"), sid, "我想与在场同伴谈谈近况", "n10-delay-start",
    )
    first_state = WorldState.model_validate(first["world_state"])
    process, = first_state.npl_program_instances
    assert process.thread_id == thread_id
    assert process.wait_boundary is not None
    assert len(process.wait_boundary.continuation) == 1
    frame, = process.wait_boundary.continuation
    assert (frame.program_id, frame.node_id, frame.kind, frame.child_id, frame.child_index) == (
        "mixed", "root", "sequence", "temporal", 2,
    )
    due = process.wait_boundary.due_minute
    assert due == op.clock(first_state) + 5
    assert process.completed_stage_keys == []
    assert process.remaining_effect_budget == compiled.max_effects
    restored, _ = migrate_world_state(world, first_state.model_dump(mode="json"))
    assert restored.npl_program_instances[0].wait_boundary == process.wait_boundary
    assert get_session(sid)["world_state"] == first_state
    assert n05.rule_available(world, first_state, "work", "port")

    # Four game minutes are insufficient: no execution, no cursor consumption.
    second = _both_turn(
        offline, world, first_state.model_dump(mode="json"), sid, "继续等待",
        "n10-delay-not-due",
    )
    second_state = WorldState.model_validate(second["world_state"])
    second_process, = second_state.npl_program_instances
    assert op.clock(second_state) == due - 1
    assert second_process.wait_boundary == process.wait_boundary
    assert second_process.completed_stage_keys == []
    assert n05.rule_available(world, second_state, "work", "port")

    # The next accepted minute crosses the persisted game-time boundary.
    third = _both_turn(
        offline, world, second_state.model_dump(mode="json"), sid, "继续等待",
        "n10-delay-due",
    )
    third_state = WorldState.model_validate(third["world_state"])
    third_process, = third_state.npl_program_instances
    assert op.clock(third_state) == due
    assert third_process.wait_boundary is None
    assert third_process.status == "active"
    assert third_process.completed_stage_keys == ["n10-delay:mixed:temporal"]
    assert third_process.remaining_effect_budget == compiled.max_effects - 1
    assert not n05.rule_available(world, third_state, "work", "port")
    receipt_id = n05.occurrence("meeting", "fire")
    assert receipt_id in {event.id for event in third_state.events}
    receipt = next(event for event in third_state.events if event.id == receipt_id)
    assert {"mira", "hero"}.issubset(receipt.known_by_character_ids)
    assert n05.occurrence("meeting") in receipt.caused_by_event_ids
    assert n05.row_for(world, third_state, "meeting").status == "active"
    assert WorldState.model_validate(third_state.model_dump(mode="python")) == third_state

    # A later accepted turn cannot replay a consumed cursor or duplicate the receipt.
    fourth = _both_turn(
        offline, world, third_state.model_dump(mode="json"), sid, "继续等待",
        "n10-delay-replay-guard",
    )
    fourth_state = WorldState.model_validate(fourth["world_state"])
    assert fourth_state.npl_program_instances[0].completed_stage_keys == third_process.completed_stage_keys
    assert sum(event.id == receipt_id for event in fourth_state.events) == 1
    assert fourth_state == WorldState.model_validate(fourth_state.model_dump(mode="python"))


def _install_root_repeat_stopped_by_due_time(world, initial):
    entry = next(row for row in world.world_bible.entities
                 if row.ref.id == "mixed" and compiler.CONFIG in row.components)
    raw = entry.components[compiler.CONFIG].data
    delay = next(node for node in raw["nodes"] if node["kind"] == "delay")
    child = next(node for node in raw["nodes"] if node["id"] == delay["child"])
    raw["root"] = "temporal"
    raw["nodes"] = [{
        "kind": "repeat", "id": "temporal", "maximum": 2,
        "interval_minutes": 5, "stop_when": "due", "child": child["id"],
    }, child]
    raw["conditions"] = [{
        "kind": "game_time", "id": "due", "comparison": "ge",
        "minute": op.clock(initial) + 5,
    }]
    raw["budget"]["effects"] = 2
    compiled, = [row for row in compiler.compile_world_programs(world)
                 if row.program_id == "mixed"]
    return compiled


def test_n10_repeat_rechecks_stop_condition_at_due_boundary_without_effect():
    world, initial, _, _, _, _ = _seeded_waiting_case()
    compiled = _install_root_repeat_stopped_by_due_time(world, initial)
    from app.services.npl_program_scheduler import resume_due_processes
    from app.services.state_transition import StateTransitionService

    candidate = initial.model_copy(deep=True)
    candidate.turn_index += 1
    started, warnings = StateTransitionService.apply_npl_program_instance_reconciliation(
        world, initial, candidate,
        (NplCompositionObservation(
            program_id="mixed", status="waiting",
            boundary=NplWaitObservation(
                root_program_id="mixed", program_id="mixed",
                fingerprint=compiled.fingerprint, node_id="temporal",
                child_id="c", kind="repeat", due_minute=op.clock(initial) + 5,
                remaining_iterations=2, trial_iterations=1, committed_iterations=0,
            ),
        ),),
    )
    assert not warnings
    process, = started.npl_program_instances
    assert process.wait_boundary is not None
    assert process.wait_boundary.kind == "repeat"

    not_due = started.model_copy(deep=True)
    not_due.turn_index += 1
    # Advance only the canonical game clock using the same F3 time owner.
    outcome = StateTransitionService.apply_with_outcome(
        world, started, StateDelta(time_advance_minutes=4), not_due.turn_index,
    )
    assert outcome.status == "accepted"
    waiting = resume_due_processes(world, outcome.state)
    assert waiting.patches == ()
    assert waiting.state == outcome.state
    assert waiting.state.npl_program_instances[0].wait_boundary is not None

    due_candidate = outcome.state.model_copy(deep=True)
    due_candidate.turn_index += 1
    due_outcome = StateTransitionService.apply_with_outcome(
        world, outcome.state, StateDelta(time_advance_minutes=1), due_candidate.turn_index,
    )
    assert due_outcome.status == "accepted"
    due = resume_due_processes(world, due_outcome.state)
    assert due.receipt_ids == ()
    assert len(due.patches) == 1
    assert due.patches[0].next_boundary is None
    consumed = StateTransitionService.apply_npl_program_execution_patches(
        world, outcome.state, due.state, due.patches,
    )
    final = consumed.npl_program_instances[0]
    assert final.wait_boundary is None
    assert final.execution_status == "completed"
    assert final.completed_stage_keys == ["n10-repeat:mixed:temporal:1"]
    assert final.remaining_effect_budget == compiled.max_effects


def test_n10_due_stage_failure_rolls_back_saved_and_ephemeral_then_retries_once(
    offline, monkeypatch,
):
    world, initial, _, _ = _seeded_delay_case()
    sid, world, initial = _review_and_seed(offline, monkeypatch, world, initial)
    _configure_turn_clock(monkeypatch, initial.turn_index + 1)

    first = _both_turn(
        offline, world, initial.model_dump(mode="json"), sid, "我想与在场同伴谈谈近况", "n10-rollback-start",
    )
    first_state = WorldState.model_validate(first["world_state"])
    second = _both_turn(
        offline, world, first_state.model_dump(mode="json"), sid, "继续等待",
        "n10-rollback-not-due",
    )
    second_state = WorldState.model_validate(second["world_state"])
    before = get_session(sid)
    before_state = before["world_state"].model_dump(mode="json")
    before_history = list(before["history"])
    before_turn_count = before["turn_count"]
    before_runtime = before["runtime_metadata"]
    before_generation = before["database_generation"]
    assert second_state.npl_program_instances[0].wait_boundary is not None
    assert n05.rule_available(world, second_state, "work", "port")

    original = StateTransitionService.apply_npl_program_execution_patches

    def reject_n10(*args, **kwargs):
        raise ValueError("injected N10 cursor-commit failure")

    monkeypatch.setattr(
        StateTransitionService, "apply_npl_program_execution_patches",
        staticmethod(reject_n10),
    )
    ephemeral_rejected = offline.post("/api/game/turn", json={
        "world": world.model_dump(mode="json"),
        "world_state": second_state.model_dump(mode="json"),
        "player_action": "继续等待",
    })
    saved_rejected = offline.post(f"/api/sessions/{sid}/turns", json={
        "player_action": "继续等待", "request_id": "n10-rollback-due",
    })
    assert ephemeral_rejected.status_code == 409
    assert saved_rejected.status_code == 409
    after = get_session(sid)
    assert after["world_state"].model_dump(mode="json") == before_state
    assert after["history"] == before_history
    assert after["turn_count"] == before_turn_count
    assert after["runtime_metadata"] == before_runtime
    assert after["database_generation"] == before_generation
    assert n05.rule_available(world, after["world_state"], "work", "port")

    monkeypatch.setattr(
        StateTransitionService, "apply_npl_program_execution_patches",
        staticmethod(original),
    )
    retried = _both_turn(
        offline, world, second_state.model_dump(mode="json"), sid, "继续等待",
        "n10-rollback-due",
    )
    final = WorldState.model_validate(retried["world_state"])
    assert final.npl_program_instances[0].wait_boundary is None
    assert final.npl_program_instances[0].completed_stage_keys == [
        "n10-delay:mixed:temporal",
    ]
    receipt_id = n05.occurrence("meeting", "fire")
    assert sum(event.id == receipt_id for event in final.events) == 1


def _seeded_repeat_delay_case():
    world, initial, _, thread_id = _seeded_delay_case()
    entry = next(row for row in world.world_bible.entities
                 if row.ref.id == "mixed" and compiler.CONFIG in row.components)
    raw = entry.components[compiler.CONFIG].data
    delay = next(node for node in raw["nodes"] if node["kind"] == "delay")
    child = next(node for node in raw["nodes"] if node["id"] == delay["child"])
    raw["root"] = "repeat"
    raw["nodes"] = [
        {"kind": "repeat", "id": "repeat", "maximum": 3,
         "interval_minutes": 5, "stop_when": "stopped", "child": delay["id"]},
        delay, child,
    ]
    raw["conditions"] = [
        {"kind": "not", "id": "stopped", "child": "available"},
        {"kind": "environment", "id": "available",
         "location": {"kind": "location", "id": "port"},
         "predicate": "rule_available", "rule_id": "work"},
    ]
    raw["budget"]["effects"] = 3
    compiled, = [row for row in compiler.compile_world_programs(world)
                 if row.program_id == "mixed"]
    return world, initial, compiled, thread_id


def test_n10_repeat_waits_inside_delay_then_rechecks_stop_after_real_fire(
    offline, monkeypatch,
):
    world, initial, compiled, thread_id = _seeded_repeat_delay_case()
    sid, world, initial = _review_and_seed(offline, monkeypatch, world, initial)
    _configure_turn_clock(monkeypatch, initial.turn_index + 1)

    first = _both_turn(
        offline, world, initial.model_dump(mode="json"), sid, "我想与在场同伴谈谈近况", "n10-repeat-start",
    )
    first_state = WorldState.model_validate(first["world_state"])
    process, = first_state.npl_program_instances
    assert process.thread_id == thread_id
    assert process.wait_boundary.kind == "delay"
    repeat_frame, = process.wait_boundary.continuation
    assert (repeat_frame.kind, repeat_frame.node_id, repeat_frame.child_id) == (
        "repeat", "repeat", "temporal",
    )
    due = process.wait_boundary.due_minute
    assert process.completed_stage_keys == []
    assert process.remaining_effect_budget == compiled.max_effects
    assert n05.rule_available(world, first_state, "work", "port")

    second = _both_turn(
        offline, world, first_state.model_dump(mode="json"), sid, "继续等待",
        "n10-repeat-not-due",
    )
    second_state = WorldState.model_validate(second["world_state"])
    assert op.clock(second_state) == due - 1
    assert second_state.npl_program_instances[0].wait_boundary == process.wait_boundary
    assert n05.rule_available(world, second_state, "work", "port")

    third = _both_turn(
        offline, world, second_state.model_dump(mode="json"), sid, "继续等待",
        "n10-repeat-due",
    )
    final = WorldState.model_validate(third["world_state"])
    completed, = final.npl_program_instances
    assert op.clock(final) == due
    assert completed.wait_boundary is None
    assert completed.execution_status == "completed"
    assert completed.completed_stage_keys == [
        "n10-delay:mixed:temporal",
        "n10-repeat:mixed:repeat:1",
    ]
    assert completed.remaining_effect_budget == compiled.max_effects - 1
    assert not n05.rule_available(world, final, "work", "port")
    fire_id = n05.occurrence("meeting", "fire")
    assert sum(event.id == fire_id for event in final.events) == 1

    fourth = _both_turn(
        offline, world, final.model_dump(mode="json"), sid, "继续",
        "n10-repeat-no-replay",
    )
    replayed = WorldState.model_validate(fourth["world_state"])
    assert replayed.npl_program_instances[0].completed_stage_keys == completed.completed_stage_keys
    assert sum(event.id == fire_id for event in replayed.events) == 1


def _seeded_sequence_suffix_case():
    world, initial, _, thread_id = _seeded_delay_case()
    entry = next(row for row in world.world_bible.entities
                 if row.ref.id == "mixed" and compiler.CONFIG in row.components)
    raw = entry.components[compiler.CONFIG].data
    delay = next(node for node in raw["nodes"] if node["kind"] == "delay")
    child = next(node for node in raw["nodes"] if node["id"] == delay["child"])
    suffix_effect = dict(child)
    suffix_effect["id"] = "c2"
    raw["root"] = "root"
    raw["nodes"] = [
        {"kind": "sequence", "id": "root", "children": [delay["id"], "after"]},
        delay, child,
        {"kind": "repeat", "id": "after", "maximum": 1,
         "interval_minutes": 5, "stop_when": "stopped", "child": "c2"},
        suffix_effect,
    ]
    raw["conditions"] = [
        {"kind": "not", "id": "stopped", "child": "available"},
        {"kind": "environment", "id": "available",
         "location": {"kind": "location", "id": "port"},
         "predicate": "rule_available", "rule_id": "work"},
    ]
    raw["budget"]["effects"] = 2
    compiled, = [row for row in compiler.compile_world_programs(world)
                 if row.program_id == "mixed"]
    return world, initial, compiled, thread_id


def test_n10_sequence_suffix_rechecks_condition_after_due_child(offline, monkeypatch):
    world, initial, compiled, thread_id = _seeded_sequence_suffix_case()
    sid, world, initial = _review_and_seed(offline, monkeypatch, world, initial)
    _configure_turn_clock(monkeypatch, initial.turn_index + 1)

    first = _both_turn(
        offline, world, initial.model_dump(mode="json"), sid, "我想与在场同伴谈谈近况",
        "n10-sequence-suffix-start",
    )
    first_state = WorldState.model_validate(first["world_state"])
    process, = first_state.npl_program_instances
    assert process.thread_id == thread_id
    frame, = process.wait_boundary.continuation
    assert (frame.kind, frame.node_id, frame.child_id, frame.child_index) == (
        "sequence", "root", "temporal", 0,
    )

    second = _both_turn(
        offline, world, first_state.model_dump(mode="json"), sid, "继续等待",
        "n10-sequence-suffix-not-due",
    )
    second_state = WorldState.model_validate(second["world_state"])
    third = _both_turn(
        offline, world, second_state.model_dump(mode="json"), sid, "继续等待",
        "n10-sequence-suffix-due",
    )
    final = WorldState.model_validate(third["world_state"])
    completed, = final.npl_program_instances
    assert completed.wait_boundary is None
    assert completed.execution_status == "completed"
    assert completed.completed_stage_keys == ["n10-delay:mixed:temporal"]
    assert completed.remaining_effect_budget == compiled.max_effects - 1
    fire_id = n05.occurrence("meeting", "fire")
    assert sum(event.id == fire_id for event in final.events) == 1
    assert not n05.rule_available(world, final, "work", "port")


def _seeded_nested_delay_case():
    world, initial, compiled, thread_id = _seeded_delay_case()
    child_entry = next(row for row in world.world_bible.entities
                       if row.ref.id == "mixed" and compiler.CONFIG in row.components)
    child_raw = child_entry.components[compiler.CONFIG].data
    child_raw.pop("thread_goal", None)
    child_raw.pop("execution_mode", None)
    child_compiled, = [row for row in compiler.compile_world_programs(world)
                       if row.program_id == "mixed"]
    parent = {
        "schema_version": 2, "program_id": "parent", "root": "nested",
        "nodes": [{
            "kind": "nested", "id": "nested", "program_id": "mixed",
            "version": 2, "dependency_digest": child_compiled.fingerprint,
        }],
        "scope": child_raw["scope"], "audience": child_raw["audience"],
        "budget": {"effects": 3, "horizon_minutes": 60},
        "provenance": "N10 nested continuation integration fixture",
        "thread_goal": {"character_id": "mira", "goal_id": "n09-goal"},
        "execution_mode": "atomic_stage",
    }
    install(world, parent)
    parent_compiled, = [row for row in compiler.compile_world_programs(world)
                        if row.program_id == "parent"]
    return world, initial, parent_compiled, thread_id


def test_n10_nested_program_cursor_resumes_through_parent_thread_and_saved_api(
    offline, monkeypatch,
):
    world, initial, compiled, thread_id = _seeded_nested_delay_case()
    sid, world, initial = _review_and_seed(offline, monkeypatch, world, initial)
    _configure_turn_clock(monkeypatch, initial.turn_index + 1)

    first = _both_turn(
        offline, world, initial.model_dump(mode="json"), sid, "我想与在场同伴谈谈近况",
        "n10-nested-start",
    )
    first_state = WorldState.model_validate(first["world_state"])
    process, = first_state.npl_program_instances
    assert process.program_id == "parent"
    assert process.thread_id == thread_id
    assert process.wait_boundary.program_id == "mixed"
    nested_frame, sequence_frame = process.wait_boundary.continuation
    assert (nested_frame.program_id, nested_frame.node_id,
            nested_frame.kind, nested_frame.child_id) == (
        "parent", "nested", "nested", "mixed",
    )
    assert (sequence_frame.program_id, sequence_frame.node_id,
            sequence_frame.kind, sequence_frame.child_id, sequence_frame.child_index) == (
        "mixed", "root", "sequence", "temporal", 2,
    )
    assert process.program_fingerprint == compiled.fingerprint

    second = _both_turn(
        offline, world, first_state.model_dump(mode="json"), sid, "继续等待",
        "n10-nested-not-due",
    )
    second_state = WorldState.model_validate(second["world_state"])
    third = _both_turn(
        offline, world, second_state.model_dump(mode="json"), sid, "继续等待",
        "n10-nested-due",
    )
    final = WorldState.model_validate(third["world_state"])
    completed, = final.npl_program_instances
    assert completed.wait_boundary is None
    assert completed.execution_status == "completed"
    assert completed.completed_stage_keys == ["n10-delay:mixed:temporal"]
    fire_id = n05.occurrence("meeting", "fire")
    assert sum(event.id == fire_id for event in final.events) == 1
    assert not n05.rule_available(world, final, "work", "port")


def _seeded_branch_recheck_case():
    world, initial, _, thread_id = _seeded_delay_case()
    entry = next(row for row in world.world_bible.entities
                 if row.ref.id == "mixed" and compiler.CONFIG in row.components)
    raw = entry.components[compiler.CONFIG].data
    delay = next(node for node in raw["nodes"] if node["kind"] == "delay")
    child = next(node for node in raw["nodes"] if node["id"] == delay["child"])
    else_effect = dict(child)
    else_effect["id"] = "c2"
    raw["root"] = "root"
    raw["nodes"] = [
        {"kind": "branch", "id": "root", "condition": "before_due",
         "then": delay["id"], "otherwise": "c2"},
        delay, child, else_effect,
    ]
    raw["conditions"] = [{
        "kind": "game_time", "id": "before_due", "comparison": "lt",
        "minute": op.clock(initial) + 5,
    }]
    raw["budget"]["effects"] = 1
    compiled, = [row for row in compiler.compile_world_programs(world)
                 if row.program_id == "mixed"]
    return world, initial, compiled, thread_id


def test_n10_branch_reselects_against_due_turn_snapshot(offline, monkeypatch):
    world, initial, compiled, thread_id = _seeded_branch_recheck_case()
    sid, world, initial = _review_and_seed(offline, monkeypatch, world, initial)
    _configure_turn_clock(monkeypatch, initial.turn_index + 1)

    first = _both_turn(
        offline, world, initial.model_dump(mode="json"), sid, "我想与在场同伴谈谈近况",
        "n10-branch-start",
    )
    first_state = WorldState.model_validate(first["world_state"])
    process, = first_state.npl_program_instances
    assert process.thread_id == thread_id
    frame, = process.wait_boundary.continuation
    assert (frame.kind, frame.node_id, frame.child_id, frame.child_index) == (
        "branch", "root", "temporal", 0,
    )

    second = _both_turn(
        offline, world, first_state.model_dump(mode="json"), sid, "继续等待",
        "n10-branch-not-due",
    )
    second_state = WorldState.model_validate(second["world_state"])
    third = _both_turn(
        offline, world, second_state.model_dump(mode="json"), sid, "继续等待",
        "n10-branch-due",
    )
    final = WorldState.model_validate(third["world_state"])
    completed, = final.npl_program_instances
    assert completed.wait_boundary is None
    assert completed.execution_status == "completed"
    assert completed.completed_stage_keys == ["n10-delay:mixed:temporal"]
    assert completed.remaining_effect_budget == compiled.max_effects - 1
    fire_id = n05.occurrence("meeting", "fire")
    assert sum(event.id == fire_id for event in final.events) == 1
    assert not n05.rule_available(world, final, "work", "port")


def _seeded_parallel_delay_case():
    world, initial, _, thread_id = _seeded_delay_case()
    entry = next(row for row in world.world_bible.entities
                 if row.ref.id == "mixed" and compiler.CONFIG in row.components)
    raw = entry.components[compiler.CONFIG].data
    delay = next(node for node in raw["nodes"] if node["kind"] == "delay")
    child = next(node for node in raw["nodes"] if node["id"] == delay["child"])
    noop_effect = dict(child)
    noop_effect["id"] = "c2"
    raw["root"] = "root"
    raw["nodes"] = [
        {"kind": "parallel", "id": "root",
         "required": [delay["id"], "noop"], "optional": []},
        delay, child,
        {"kind": "repeat", "id": "noop", "maximum": 1,
         "interval_minutes": 5, "stop_when": "always", "child": "c2"},
        noop_effect,
    ]
    raw["conditions"] = [{
        "kind": "game_time", "id": "always", "comparison": "ge", "minute": 0,
    }]
    raw["budget"]["effects"] = 2
    compiled, = [row for row in compiler.compile_world_programs(world)
                 if row.program_id == "mixed"]
    return world, initial, compiled, thread_id


def test_n10_parallel_delay_replays_required_legs_from_one_snapshot(offline, monkeypatch):
    world, initial, compiled, thread_id = _seeded_parallel_delay_case()
    sid, world, initial = _review_and_seed(offline, monkeypatch, world, initial)
    _configure_turn_clock(monkeypatch, initial.turn_index + 1)

    first = _both_turn(
        offline, world, initial.model_dump(mode="json"), sid, "我想与在场同伴谈谈近况",
        "n10-parallel-start",
    )
    first_state = WorldState.model_validate(first["world_state"])
    process, = first_state.npl_program_instances
    assert process.thread_id == thread_id
    frame, = process.wait_boundary.continuation
    canonical_parallel = next(
        node for node in compiled.normalized()["nodes"]
        if node["id"] == "root" and node["kind"] == "parallel"
    )
    assert (frame.kind, frame.node_id, frame.child_id, frame.child_index) == (
        "parallel", "root", "temporal", canonical_parallel["required"].index("temporal"),
    )

    second = _both_turn(
        offline, world, first_state.model_dump(mode="json"), sid, "继续等待",
        "n10-parallel-not-due",
    )
    second_state = WorldState.model_validate(second["world_state"])
    third = _both_turn(
        offline, world, second_state.model_dump(mode="json"), sid, "继续等待",
        "n10-parallel-due",
    )
    final = WorldState.model_validate(third["world_state"])
    completed, = final.npl_program_instances
    assert completed.wait_boundary is None
    assert completed.execution_status == "completed"
    assert completed.completed_stage_keys == ["n10-delay:mixed:temporal"]
    assert completed.remaining_effect_budget == compiled.max_effects - 1
    fire_id = n05.occurrence("meeting", "fire")
    assert sum(event.id == fire_id for event in final.events) == 1
    assert not n05.rule_available(world, final, "work", "port")


def test_n10_terminal_f7_thread_cancels_due_cursor_before_fire(offline, monkeypatch):
    world, initial, _, _ = _seeded_delay_case()
    sid, world, initial = _review_and_seed(offline, monkeypatch, world, initial)
    _configure_turn_clock(monkeypatch, initial.turn_index + 1)
    first = _both_turn(
        offline, world, initial.model_dump(mode="json"), sid, "我想与在场同伴谈谈近况",
        "n10-terminal-start",
    )
    waiting = WorldState.model_validate(first["world_state"])
    process, = waiting.npl_program_instances
    assert process.wait_boundary is not None

    abandoned_candidate = waiting.model_copy(deep=True)
    abandoned_candidate.turn_index += 1
    thread_index = next(i for i, row in enumerate(abandoned_candidate.story_threads)
                        if row.id == process.thread_id)
    abandoned_candidate.story_threads[thread_index] = (
        abandoned_candidate.story_threads[thread_index].model_copy(update={
            "state": "abandoned", "terminal_outcome": "abandoned",
            "updated_turn": abandoned_candidate.turn_index,
        })
    )
    terminal, _ = StateTransitionService.apply_npl_program_instance_reconciliation(
        world, waiting, abandoned_candidate, (),
    )
    ended = terminal.npl_program_instances[0]
    assert ended.status == "terminal"
    assert ended.wait_boundary is None

    due_candidate = terminal.model_copy(deep=True)
    due_candidate.turn_index += 1
    due_outcome = StateTransitionService.apply_with_outcome(
        world, terminal, StateDelta(time_advance_minutes=5), due_candidate.turn_index,
    )
    assert due_outcome.status == "accepted"
    from app.services.npl_program_scheduler import resume_due_processes
    result = resume_due_processes(world, due_outcome.state)
    assert result.patches == ()
    assert result.receipt_ids == ()
    assert n05.row_for(world, due_outcome.state, "meeting").status == "pending"
    assert n05.occurrence("meeting", "fire") not in {
        event.id for event in due_outcome.state.events
    }


def test_n10_paused_f7_cursor_is_not_run_until_thread_resumes():
    world, initial, _, thread_id = _seeded_delay_case()
    from app.services.npl_program_scheduler import resume_due_processes
    candidate = initial.model_copy(deep=True)
    candidate.turn_index += 1
    thread_index = next(i for i, row in enumerate(candidate.story_threads)
                        if row.id == thread_id)
    candidate.story_threads[thread_index] = candidate.story_threads[thread_index].model_copy(update={
        "state": "stalled", "updated_turn": candidate.turn_index,
    })
    # Construct the actual accepted waiting identity through the same N09
    # F3 path before exercising pause/resume transitions.
    from app.schemas import NplCompositionObservation, NplWaitObservation
    compiled = next(row for row in compiler.compile_world_programs(world)
                    if row.program_id == "mixed")
    waiting_observation = NplCompositionObservation(
        program_id="mixed", status="waiting",
        boundary=NplWaitObservation(
            root_program_id="mixed", program_id="mixed",
            fingerprint=compiled.fingerprint, node_id="temporal",
            child_id="c", kind="delay", due_minute=op.clock(initial) + 5,
            remaining_iterations=0, trial_iterations=0, committed_iterations=0,
        ),
    )
    # The fixture's actual root is a Sequence; persist its validated path frame.
    from app.schemas import NplProgramContinuationFrame
    waiting_observation = waiting_observation.model_copy(update={
        "boundary": waiting_observation.boundary.model_copy(update={
            "continuation": [NplProgramContinuationFrame(
                program_id="mixed", fingerprint=compiled.fingerprint,
                node_id="root", kind="sequence", child_id="temporal", child_index=2,
            )],
        }),
    })
    started, _ = StateTransitionService.apply_npl_program_instance_reconciliation(
        world, initial, candidate, (waiting_observation,),
    )
    paused = started.npl_program_instances[0]
    assert paused.status == "paused"
    assert paused.wait_boundary is not None

    due_candidate = started.model_copy(deep=True)
    due_candidate.turn_index += 1
    due_outcome = StateTransitionService.apply_with_outcome(
        world, started, StateDelta(time_advance_minutes=5), due_candidate.turn_index,
    )
    assert due_outcome.status == "accepted"
    still_paused, _ = StateTransitionService.apply_npl_program_instance_reconciliation(
        world, started, due_outcome.state, (),
    )
    assert still_paused.npl_program_instances[0].status == "paused"
    assert resume_due_processes(world, still_paused).patches == ()
    assert n05.row_for(world, still_paused, "meeting").status == "pending"

    resume_candidate = still_paused.model_copy(deep=True)
    resume_candidate.turn_index += 1
    thread_index = next(i for i, row in enumerate(resume_candidate.story_threads)
                        if row.id == thread_id)
    resume_candidate.story_threads[thread_index] = resume_candidate.story_threads[thread_index].model_copy(update={
        "state": "developing", "updated_turn": resume_candidate.turn_index,
    })
    resumed, _ = StateTransitionService.apply_npl_program_instance_reconciliation(
        world, still_paused, resume_candidate, (),
    )
    assert resumed.npl_program_instances[0].status == "active"
    assert resumed.npl_program_instances[0].wait_boundary == paused.wait_boundary
    due = resume_due_processes(world, resumed)
    assert len(due.patches) == 1
    fire_id = n05.occurrence("meeting", "fire")
    assert due.patches[0].receipt_ids == (fire_id,)
    import pytest
    unchanged = resumed.model_dump_json()
    with pytest.raises(ValueError, match="lacks exact newly accepted effect receipts"):
        StateTransitionService.apply_npl_program_execution_patches(
            world, still_paused, resumed, due.patches,
        )
    assert resumed.model_dump_json() == unchanged
    assert resumed.npl_program_instances[0].wait_boundary == paused.wait_boundary
    assert n05.row_for(world, resumed, "meeting").status == "pending"
    final = StateTransitionService.apply_npl_program_execution_patches(
        world, still_paused, due.state, due.patches,
    )
    assert final.npl_program_instances[0].wait_boundary is None
    assert n05.row_for(world, final, "meeting").status == "active"
    assert final.npl_program_instances[0].execution_receipt_ids == [fire_id]


def test_n10_due_queue_caps_eight_and_rotates_oldest_due_batch(monkeypatch):
    world, initial, compiled, _ = _seeded_delay_case()
    from app.services import npl_composition_executor as executor
    from app.services.npl_program_lifecycle import _instance_id
    from app.services.npl_program_scheduler import MAX_DUE_PROCESSES_PER_TURN, resume_due_processes

    frame = NplProgramContinuationFrame(
        program_id="mixed", fingerprint=compiled.fingerprint,
        node_id="root", kind="sequence", child_id="temporal", child_index=2,
    )
    boundary = NplProgramWaitBoundaryRecord(
        root_program_id="mixed", program_id="mixed",
        fingerprint=compiled.fingerprint, node_id="temporal", child_id="c",
        kind="delay", due_minute=0, remaining_iterations=0,
        trial_iterations=0, committed_iterations=0, continuation=[frame],
    )
    event_id = "n09-thread-start"
    assert any(event.id == event_id for event in initial.events)
    threads = []
    instances = []
    for index in range(10):
        thread_id = f"n10-stress-thread-{index}"
        threads.append(StoryThreadRecord(
            id=thread_id, lineage_kind="goal",
            goal_keys=[StoryThreadGoalRef(character_id="mira", goal_id="n09-goal")],
            state="developing", evidence_event_ids=[event_id],
            last_progress_turn=initial.turn_index, last_progress_event_id=event_id,
            created_turn=initial.turn_index, updated_turn=initial.turn_index,
        ))
        instances.append(NplProgramInstanceRecord(
            id=_instance_id(world.id, "mixed", compiled.fingerprint, thread_id),
            program_id="mixed", program_fingerprint=compiled.fingerprint,
            thread_id=thread_id,
            thread_goal={"character_id": "mira", "goal_id": "n09-goal"},
            status="active", start_event_id=event_id, parent_event_ids=[event_id],
            remaining_effect_budget=compiled.max_effects,
            last_transition_event_ids=[event_id], wait_boundary=boundary,
            created_turn=initial.turn_index, updated_turn=initial.turn_index,
        ))
    stress = initial.model_copy(update={
        "story_threads": threads, "npl_program_instances": instances,
    }, deep=True)
    calls = []

    def fake_resume(world_arg, state_arg, instance, observer_id, *, director=None):
        calls.append(instance.id)
        return executor.CompositionResult(
            status="accepted", state=state_arg,
            stage_keys=(f"stress:{instance.id}",),
        )

    monkeypatch.setattr(executor, "resume_waiting_stage", fake_resume)
    first = resume_due_processes(world, stress)
    assert len(first.patches) == MAX_DUE_PROCESSES_PER_TURN == 8
    first_ids = {patch.instance_id for patch in first.patches}
    assert len(first_ids) == 8

    next_turn = stress.model_copy(update={"turn_index": stress.turn_index + 1}, deep=True)
    second = resume_due_processes(world, next_turn)
    second_ids = {patch.instance_id for patch in second.patches}
    assert len(second_ids) == 8
    assert first_ids | second_ids == {row.id for row in instances}


def test_n10_f3_cursor_validation_rejects_forged_sequence_child_index():
    world, initial, compiled, _ = _seeded_delay_case()
    from app.services.npl_program_lifecycle import _validate_pinned_wait_boundary

    valid = NplProgramWaitBoundaryRecord(
        root_program_id="mixed", program_id="mixed",
        fingerprint=compiled.fingerprint, node_id="temporal", child_id="c",
        kind="delay", due_minute=op.clock(initial) + 5,
        remaining_iterations=0, trial_iterations=0, committed_iterations=0,
        continuation=[NplProgramContinuationFrame(
            program_id="mixed", fingerprint=compiled.fingerprint,
            node_id="root", kind="sequence", child_id="temporal", child_index=2,
        )],
    )
    compiled_map = {row.program_id: row for row in compiler.compile_world_programs(world)}
    _validate_pinned_wait_boundary(compiled, valid, compiled_map)
    forged = valid.model_copy(update={
        "continuation": [valid.continuation[0].model_copy(update={"child_index": 1})],
    })
    import pytest
    with pytest.raises(ValueError, match="Sequence continuation edge mismatch"):
        _validate_pinned_wait_boundary(compiled, forged, compiled_map)


def test_n10_maximum_one_day_n05_schedule_fires_only_at_exact_game_minute(offline, monkeypatch):
    # N05's own reviewed delay bound is 1,440 minutes; N06 Delay permits a
    # longer wait, but this exact FIRE-stage fixture is bounded by N05.
    world, initial, compiled, thread_id = _seeded_delay_case(delay_minutes=1440)
    sid, world, initial = _review_and_seed(offline, monkeypatch, world, initial)
    _configure_turn_clock(
        monkeypatch, initial.turn_index + 1, first_advance=720, second_advance=719, third_advance=1,
    )
    first = _both_turn(
        offline, world, initial.model_dump(mode="json"), sid, "我想与在场同伴谈谈近况",
        "n10-seven-day-start",
    )
    first_state = WorldState.model_validate(first["world_state"])
    process, = first_state.npl_program_instances
    assert process.thread_id == thread_id
    due_minute = process.wait_boundary.due_minute
    assert due_minute == op.clock(first_state) + 1440
    assert process.remaining_effect_budget == compiled.max_effects

    second = _both_turn(
        offline, world, first_state.model_dump(mode="json"), sid, f"界面行动 {first_state.turn_index} 等待 720",
        "n10-seven-day-before-due",
    )
    second_state = WorldState.model_validate(second["world_state"])
    assert op.clock(second_state) == due_minute - 720
    assert second_state.npl_program_instances[0].wait_boundary == process.wait_boundary
    assert n05.rule_available(world, second_state, "work", "port")

    before_due = _both_turn(
        offline, world, second_state.model_dump(mode="json"), sid, f"界面行动 {second_state.turn_index} 等待 719",
        "n10-one-day-last-minute",
    )
    before_due_state = WorldState.model_validate(before_due["world_state"])
    assert op.clock(before_due_state) == due_minute - 1
    assert before_due_state.npl_program_instances[0].wait_boundary == process.wait_boundary
    assert n05.rule_available(world, before_due_state, "work", "port")
    third = _both_turn(
        offline, world, before_due_state.model_dump(mode="json"), sid, f"界面行动 {before_due_state.turn_index} 等待 1",
        "n10-seven-day-due",
    )
    final = WorldState.model_validate(third["world_state"])
    assert op.clock(final) == due_minute
    completed, = final.npl_program_instances
    assert completed.wait_boundary is None
    assert completed.execution_status == "completed"
    assert completed.completed_stage_keys == ["n10-delay:mixed:temporal"]
    assert completed.remaining_effect_budget == compiled.max_effects - 1
    fire_id = n05.occurrence("meeting", "fire")
    assert sum(event.id == fire_id for event in final.events) == 1


def test_n10_terminal_history_survives_thirty_and_365_game_day_advances(offline, monkeypatch):
    world, initial, _, _ = _seeded_delay_case(delay_minutes=1440)
    sid, world, initial = _review_and_seed(offline, monkeypatch, world, initial)
    _configure_turn_clock(
        monkeypatch, initial.turn_index + 1, first_advance=720, second_advance=719, third_advance=1,
    )
    first = _both_turn(
        offline, world, initial.model_dump(mode="json"), sid, "我想与在场同伴谈谈近况",
        "n10-longrun-start",
    )
    first_state = WorldState.model_validate(first["world_state"])
    second = _both_turn(
        offline, world, first_state.model_dump(mode="json"), sid, "等待",
        "n10-longrun-before-due",
    )
    second_state = WorldState.model_validate(second["world_state"])
    before_due = _both_turn(
        offline, world, second_state.model_dump(mode="json"), sid, "等待",
        "n10-longrun-last-minute",
    )
    before_due_state = WorldState.model_validate(before_due["world_state"])
    assert op.clock(before_due_state) == op.clock(first_state) + 1439
    third = _both_turn(
        offline, world, before_due_state.model_dump(mode="json"), sid, "到期",
        "n10-longrun-due",
    )
    completed = WorldState.model_validate(third["world_state"])
    fire_id = n05.occurrence("meeting", "fire")
    assert sum(event.id == fire_id for event in completed.events) == 1

    terminal_candidate = completed.model_copy(deep=True)
    terminal_candidate.turn_index += 1
    process, = terminal_candidate.npl_program_instances
    thread_index = next(i for i, row in enumerate(terminal_candidate.story_threads)
                        if row.id == process.thread_id)
    terminal_candidate.story_threads[thread_index] = (
        terminal_candidate.story_threads[thread_index].model_copy(update={
            "state": "abandoned", "terminal_outcome": "abandoned",
            "updated_turn": terminal_candidate.turn_index,
        })
    )
    terminal, _ = StateTransitionService.apply_npl_program_instance_reconciliation(
        world, completed, terminal_candidate, (),
    )
    assert terminal.npl_program_instances[0].status == "terminal"
    assert terminal.npl_program_instances[0].wait_boundary is None

    from app.services.npl_program_scheduler import resume_due_processes
    state = terminal
    checkpoints = {30, 365}
    for day in range(1, 366):
        for _ in range(2):
            outcome = StateTransitionService.apply_with_outcome(
                world, state, StateDelta(time_advance_minutes=720), state.turn_index + 1,
            )
            assert outcome.status == "accepted"
            state = outcome.state
        if day in checkpoints:
            result = resume_due_processes(world, state)
            assert result.patches == ()
            assert result.receipt_ids == ()
            assert sum(event.id == fire_id for event in state.events) == 1
            from app.services.state_transition import MAX_WORLD_EVENTS
            assert len(state.events) <= MAX_WORLD_EVENTS == 200
            assert state.npl_program_instances[0].execution_receipt_ids == [fire_id]
            assert n05.retained_n10_fire_ids(state) == {fire_id}
            restored, _ = migrate_world_state(world, state.model_dump(mode="json"))
            assert restored == state
            assert WorldState.model_validate_json(state.model_dump_json()) == state
    assert op.clock(state) >= op.clock(terminal) + 365 * 1440
    assert state.npl_program_instances[0].status == "terminal"
    assert state.npl_program_instances[0].wait_boundary is None


def _seeded_two_delay_chain_case():
    world, initial, _, thread_id = _seeded_delay_case(delay_minutes=10)
    entry = next(row for row in world.world_bible.entities
                 if row.ref.id == "mixed" and compiler.CONFIG in row.components)
    raw = entry.components[compiler.CONFIG].data
    original_delay = next(node for node in raw["nodes"] if node["kind"] == "delay")
    child = next(node for node in raw["nodes"] if node["id"] == original_delay["child"])
    first_delay = {
        "kind": "delay", "id": "temporal1", "minutes": 5, "child": "temporal2",
    }
    second_delay = {
        "kind": "delay", "id": "temporal2", "minutes": 5, "child": child["id"],
    }
    raw["root"] = "root"
    raw["nodes"] = [
        {"kind": "sequence", "id": "root", "children": ["temporal1"]},
        first_delay, second_delay, child,
    ]
    raw["budget"]["effects"] = 1
    compiled, = [row for row in compiler.compile_world_programs(world)
                 if row.program_id == "mixed"]
    return world, initial, compiled, thread_id


def test_n10_sequence_can_persist_multiple_temporal_boundaries(offline, monkeypatch):
    world, initial, compiled, thread_id = _seeded_two_delay_chain_case()
    sid, world, initial = _review_and_seed(offline, monkeypatch, world, initial)
    _configure_turn_clock(monkeypatch, initial.turn_index + 1, first_advance=5, second_advance=5)

    first = _both_turn(
        offline, world, initial.model_dump(mode="json"), sid, "我想与在场同伴谈谈近况",
        "n10-two-delay-start",
    )
    first_state = WorldState.model_validate(first["world_state"])
    process, = first_state.npl_program_instances
    assert process.thread_id == thread_id
    assert process.wait_boundary.node_id == "temporal1"
    assert process.wait_boundary.due_minute == op.clock(first_state) + 5

    second = _both_turn(
        offline, world, first_state.model_dump(mode="json"), sid, "等待第一段",
        "n10-two-delay-first",
    )
    second_state = WorldState.model_validate(second["world_state"])
    process = second_state.npl_program_instances[0]
    assert op.clock(second_state) == op.clock(first_state) + 5
    assert process.wait_boundary.node_id == "temporal2"
    assert process.wait_boundary.due_minute == op.clock(second_state) + 5
    assert process.completed_stage_keys == ["n10-delay:mixed:temporal1"]
    sequence_frame, delay_frame = process.wait_boundary.continuation
    assert (sequence_frame.kind, sequence_frame.child_id, sequence_frame.child_index) == (
        "sequence", "temporal1", 0,
    )
    assert (delay_frame.kind, delay_frame.node_id, delay_frame.child_id) == (
        "delay", "temporal1", "temporal2",
    )
    assert n05.row_for(world, second_state, "meeting").status == "pending"

    third = _both_turn(
        offline, world, second_state.model_dump(mode="json"), sid, "等待第二段",
        "n10-two-delay-second",
    )
    final = WorldState.model_validate(third["world_state"])
    completed, = final.npl_program_instances
    assert completed.wait_boundary is None
    assert completed.execution_status == "completed"
    assert completed.completed_stage_keys == [
        "n10-delay:mixed:temporal1", "n10-delay:mixed:temporal2",
    ]
    assert completed.remaining_effect_budget == compiled.max_effects - 1
    fire_id = n05.occurrence("meeting", "fire")
    assert sum(event.id == fire_id for event in final.events) == 1


def _seeded_branch_parallel_delay_case():
    world, initial, _, thread_id = _seeded_delay_case(
        delay_minutes=5, schedule_delay_minutes=10,
    )
    entry = next(row for row in world.world_bible.entities
                 if row.ref.id == "mixed" and compiler.CONFIG in row.components)
    raw = entry.components[compiler.CONFIG].data
    delay = next(node for node in raw["nodes"] if node["kind"] == "delay")
    child = next(node for node in raw["nodes"] if node["id"] == delay["child"])
    noop_effect = dict(child)
    noop_effect["id"] = "c2"
    cancel_effect = dict(child)
    cancel_effect["id"] = "c3"
    raw["root"] = "root"
    raw["nodes"] = [
        {"kind": "branch", "id": "root", "condition": "before_due",
         "then": "parallel", "otherwise": "cancel"},
        {"kind": "parallel", "id": "parallel",
         "required": [delay["id"], "noop"], "optional": []},
        delay, child,
        {"kind": "repeat", "id": "noop", "maximum": 1,
         "interval_minutes": 5, "stop_when": "always", "child": "c2"},
        noop_effect,
        {"kind": "repeat", "id": "cancel", "maximum": 1,
         "interval_minutes": 5, "stop_when": "always", "child": "c3"},
        cancel_effect,
    ]
    raw["conditions"] = [
        {"kind": "game_time", "id": "before_due", "comparison": "lt",
         "minute": op.clock(initial) + 5},
        {"kind": "game_time", "id": "always", "comparison": "ge", "minute": 0},
    ]
    raw["budget"]["effects"] = 2
    compiled, = [row for row in compiler.compile_world_programs(world)
                 if row.program_id == "mixed"]
    return world, initial, compiled, thread_id


def test_n10_rechecks_outer_branch_before_replaying_parallel_wait(offline, monkeypatch):
    world, initial, _, thread_id = _seeded_branch_parallel_delay_case()
    sid, world, initial = _review_and_seed(offline, monkeypatch, world, initial)
    _configure_turn_clock(monkeypatch, initial.turn_index + 1)

    first = _both_turn(
        offline, world, initial.model_dump(mode="json"), sid, "我想与在场同伴谈谈近况",
        "n10-branch-parallel-start",
    )
    first_state = WorldState.model_validate(first["world_state"])
    process, = first_state.npl_program_instances
    assert process.thread_id == thread_id
    assert [frame.kind for frame in process.wait_boundary.continuation] == [
        "branch", "parallel",
    ]

    second = _both_turn(
        offline, world, first_state.model_dump(mode="json"), sid, "等待",
        "n10-branch-parallel-not-due",
    )
    second_state = WorldState.model_validate(second["world_state"])
    third = _both_turn(
        offline, world, second_state.model_dump(mode="json"), sid, "等待到期",
        "n10-branch-parallel-due",
    )
    final = WorldState.model_validate(third["world_state"])
    completed, = final.npl_program_instances
    assert completed.wait_boundary is None
    assert completed.execution_status == "completed"
    assert completed.completed_stage_keys == ["n10-delay:mixed:temporal"]
    assert n05.row_for(world, final, "meeting").status == "pending"
    assert n05.occurrence("meeting", "fire") not in {
        event.id for event in final.events
    }


def test_n10_parallel_delay_resumes_nested_sequence_child_atomically(offline, monkeypatch):
    world, initial, _, thread_id = _seeded_parallel_delay_case()
    entry = next(row for row in world.world_bible.entities
                 if row.ref.id == "mixed" and compiler.CONFIG in row.components)
    raw = entry.components[compiler.CONFIG].data
    delay = next(node for node in raw["nodes"] if node["kind"] == "delay")
    child_id = delay["child"]
    delay["child"] = "delayed-sequence"
    raw["nodes"].append({
        "kind": "sequence", "id": "delayed-sequence", "children": [child_id],
    })
    compiled, = [row for row in compiler.compile_world_programs(world)
                 if row.program_id == "mixed"]
    sid, world, initial = _review_and_seed(offline, monkeypatch, world, initial)
    _configure_turn_clock(monkeypatch, initial.turn_index + 1)

    first = _both_turn(
        offline, world, initial.model_dump(mode="json"), sid, "我想与在场同伴谈谈近况",
        "n10-parallel-sequence-start",
    )
    first_state = WorldState.model_validate(first["world_state"])
    process, = first_state.npl_program_instances
    assert process.thread_id == thread_id
    assert process.wait_boundary.child_id == "delayed-sequence"
    assert process.wait_boundary.continuation[0].kind == "parallel"

    second = _both_turn(
        offline, world, first_state.model_dump(mode="json"), sid, "等待",
        "n10-parallel-sequence-not-due",
    )
    second_state = WorldState.model_validate(second["world_state"])
    third = _both_turn(
        offline, world, second_state.model_dump(mode="json"), sid, "等待到期",
        "n10-parallel-sequence-due",
    )
    final = WorldState.model_validate(third["world_state"])
    completed, = final.npl_program_instances
    assert completed.wait_boundary is None
    assert completed.execution_status == "completed"
    assert completed.completed_stage_keys == ["n10-delay:mixed:temporal"]
    assert completed.remaining_effect_budget == compiled.max_effects - 1
    fire_id = n05.occurrence("meeting", "fire")
    assert sum(event.id == fire_id for event in final.events) == 1
    assert not n05.rule_available(world, final, "work", "port")
