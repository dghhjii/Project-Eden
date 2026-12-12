"""N15-04: bounded NPL2 performance on the real N08/N09/N10 path.

The maximum-load profile uses eight reviewed roots, eight separately accepted
N05 schedules and eight distinct F7 goal threads. N08 produces real waiting
cursors, N09 persists them through the F3 transition, and N10 resumes the due
queue through the real composition executor before F3 commits the FIRE receipts. The saved
turn path uses the test suite's disposable SQLite database and fake completion
port; no provider or real player save is involved.
"""
from copy import deepcopy
import gc
import json
import time
import tracemalloc

import pytest
from pydantic import ValidationError

from app.domain import narrative_dsl as dsl
from app.repositories.sessions import get_session
from app.schemas import (
    NPCGoalDefinition,
    NPCGoalRecord,
    NplCompositionObservation,
    NplWaitObservation,
    StoryThreadGoalRef,
    StoryThreadRecord,
    WorldEventRecord,
    WorldState,
)
from app.services import (
    npl_composition_executor as executor,
    npl_constraints_scheduling as n05,
    npl_dsl_compiler as compiler,
    npl_program_scheduler as scheduler,
    opportunity_rules as op,
)
from app.services.completion_port import ModelResult
from app.services.state_transition import StateTransitionService
from app.services.story_threads import _stable_id
from test_director_opportunities import configure_api
from test_f6_exit_matrix import NEUTRAL, ok
from test_local_npc_behavior import offline
from test_npl2_n04_environment_task import accepted_actor_event, initial_stage
from test_npl2_n05_constraints_scheduling import (
    settle as settle_schedule,
    start as start_schedule,
)
from test_npl2_n06_typed_dsl import install
from test_npl2_n08_composition import (
    _review_and_seed,
    fixture as n08_fixture,
)

PROGRAM_CAP = 8
DUE_PER_TURN_CAP = 8
DUE_DELAY_MINUTES = 5
DELAY_CAP_MINUTES = 7 * 24 * 60
REPEAT_CAP = 8
STAGE_LEDGER_CAP = 64

# Frozen before the Windows run. These apply to the real saved-turn path,
# including real N08 execution, N09 reconciliation, N10 resume and F3 commit.
MAX_COMPILE_SECONDS = 5.0
MAX_N08_N09_START_TURN_SECONDS = 30.0
MAX_N10_DUE_TURN_SECONDS = 30.0
MAX_END_TO_END_SECONDS = 60.0
MIN_N10_DUE_THROUGHPUT = 0.25
MAX_TRACED_PEAK_BYTES = 128 * 1024 * 1024


def _allocate_goal_owners(world, goal_count):
    """Allocate synthetic F7 goals without exceeding each character's schema cap."""
    protagonist = op.protagonist(world)
    candidates = [
        row for row in world.world_bible.characters
        if protagonist is None or row.id != protagonist.id
    ]
    candidates.sort(key=lambda row: (row.id != "mira", row.id))
    owners = []
    for owner in candidates:
        available = max(0, 8 - len(owner.goals))
        owners.extend([owner.id] * min(available, goal_count - len(owners)))
        if len(owners) == goal_count:
            return owners
    raise ValueError("N15-04 fixture lacks enough owner-qualified F7 goal capacity")


def _add_goal_thread(world, state, owner_id, goal_id, index):
    owner = next(row for row in world.world_bible.characters if row.id == owner_id)
    owner.goals.append(NPCGoalDefinition(
        id=goal_id,
        title=f"N15-04 synthetic goal {index}",
        description="Synthetic accepted evidence for bounded NPL scheduling",
    ))
    event_id = f"n15-04-goal-evidence-{index:02d}"
    state.npc_goals.append(NPCGoalRecord(
        character_id=owner_id,
        goal_id=goal_id,
        status="active",
        progress=20,
        last_event_id=event_id,
        last_updated_turn=state.turn_index,
    ))
    state.events.append(WorldEventRecord(
        id=event_id,
        turn_index=state.turn_index,
        event_type="story_event",
        summary=f"Synthetic F7 parent evidence {index}",
        participant_character_ids=[owner_id],
        known_by_character_ids=list(dict.fromkeys([owner_id, "hero"])),
        location_id="port",
        importance=2,
        day_index=state.day_index,
        minute_of_day=state.minute_of_day,
        world_time=state.world_time,
    ))
    thread_id = _stable_id("goal-thread", owner_id, goal_id)
    state.story_threads.append(StoryThreadRecord(
        id=thread_id,
        lineage_kind="goal",
        goal_keys=[StoryThreadGoalRef(character_id=owner_id, goal_id=goal_id)],
        state="developing",
        evidence_event_ids=[event_id],
        last_progress_turn=state.turn_index,
        last_progress_event_id=event_id,
        created_turn=state.turn_index,
        updated_turn=state.turn_index,
    ))
    return thread_id, {"character_id": owner_id, "goal_id": goal_id}


def _prepare_real_due_workload(program_count=PROGRAM_CAP, goal_count=None, delay_minutes=5):
    """Build valid reviewed roots, unique owner effects and canonical F7 threads."""
    goal_count = program_count if goal_count is None else goal_count
    if not 1 <= goal_count <= program_count <= PROGRAM_CAP:
        raise ValueError("N15-04 workload must fit the reviewed program cap")

    world, initial, base_entry = n08_fixture(
        kind="sequence", live=True, activate=True,
    )
    base_program = deepcopy(base_entry.components[compiler.CONFIG].data)
    goal_owners = _allocate_goal_owners(world, goal_count)
    assert len(goal_owners) == goal_count
    assert all(
        len(owner.goals) + goal_owners.count(owner.id) <= 8
        for owner in world.world_bible.characters
    )
    goal_threads = [
        _add_goal_thread(
            world, initial, goal_owners[index],
            f"n15-04-goal-{index:02d}", index,
        )
        for index in range(goal_count)
    ]
    thread_ids = [row[0] for row in goal_threads]
    thread_goal_refs = [row[1] for row in goal_threads]
    assert len(set(thread_ids)) == goal_count
    assert len({(row["character_id"], row["goal_id"]) for row in thread_goal_refs}) == goal_count
    constraint_ids = []

    for index in range(program_count):
        suffix = f"{index:02d}"
        constraint_id = "meeting" if index == 0 else f"n15-schedule-{suffix}"
        constraint_source = f"n15-04-schedule-source-{suffix}"
        constraint_ids.append(constraint_id)
        if index == 0:
            schedule_entity = next(
                row for row in world.world_bible.entities
                if row.ref.id == constraint_id and n05.CONFIG in row.components
            )
            schedule_entity.components[n05.CONFIG].data.update({
                "operation": "schedule",
                "source_event_id": constraint_source,
                "delay_minutes": delay_minutes,
            })
        else:
            start_schedule(
                world, constraint_id, operation="schedule",
                source=constraint_source, delay_minutes=delay_minutes,
            )

        raw = deepcopy(base_program)
        raw["program_id"] = "mixed" if index == 0 else f"mixed-load-{index}"
        raw["thread_goal"] = deepcopy(thread_goal_refs[index % goal_count])
        raw["budget"]["effects"] = 1
        raw["budget"]["horizon_minutes"] = max(
            raw["budget"]["horizon_minutes"], delay_minutes,
        )
        root = next(node for node in raw["nodes"] if node["id"] == raw["root"])
        nodes = {node["id"]: node for node in raw["nodes"]}
        root["children"] = ["temporal"]
        nodes["c"]["capability"]["definition"]["id"] = constraint_id
        nodes["c"]["capability"]["family"] = "scheduling"
        nodes["c"]["capability"]["operation"] = "schedule"
        assert raw["thread_goal"]["character_id"] in {
            ref["id"] for ref in raw["scope"] if ref["kind"] == "character"
        }
        raw["nodes"] = [
            root,
            {"kind": "delay", "id": "temporal", "minutes": delay_minutes, "child": "c"},
            nodes["c"],
        ]
        raw["scope"] = [
            item for item in raw["scope"]
            if item["kind"] not in {"npl_social_info", "npl_environment_task", n05.KIND}
        ]
        raw["scope"].append({"kind": n05.KIND, "id": constraint_id})
        if index == 0:
            base_entry.components[compiler.CONFIG].data = raw
        else:
            install(world, raw)

    # Accept each pending schedule through its real F2/F3 owner on a distinct
    # game turn. The clock is held fixed, so all eight due times are identical.
    for index, constraint_id in enumerate(constraint_ids):
        stage = initial_stage(world, initial)
        stage.events.append(accepted_actor_event(
            stage, f"n15-04-schedule-source-{index:02d}",
        ))
        initial = settle_schedule(world, stage, constraint_id)

    compiled = compiler.compile_world_programs(world)
    assert len(compiled) == program_count
    plans = compiler.activation_plans(world)
    assert len(plans) == program_count
    assert not any(plan.needs_director for plan in plans)
    assert all(
        n05.row_for(world, initial, key).status == "pending"
        and n05.row_for(world, initial, key).due == op.clock(initial) + delay_minutes
        and n05.occurrence(key, "accept") in {event.id for event in initial.events}
        and n05.occurrence(key, "fire") not in {event.id for event in initial.events}
        for key in constraint_ids
    )
    return world, initial, tuple(constraint_ids), tuple(thread_ids)


def _configure_fake_turn_clock(monkeypatch, initial_turn_index, due_advance_minutes):
    fake, fake_social_calls = configure_api(monkeypatch, {"time_advance_minutes": 0})
    calls = []

    async def complete(messages, **kwargs):
        prompt = json.loads(messages[2]["content"].split("\n", 1)[1])
        next_turn = prompt["turn_index"] + 1
        calls.append(next_turn)
        delta = {
            "time_advance_minutes": (
                due_advance_minutes if next_turn == initial_turn_index + 2 else 0
            ),
        }
        return ModelResult(
            content=json.dumps({
                "turn": NEUTRAL.model_dump(mode="json"),
                "state_delta": delta,
            }),
            model=fake.model,
            usage={"prompt_tokens": 24, "completion_tokens": 12},
        )

    monkeypatch.setattr(fake, "complete", complete)
    return calls, fake_social_calls


def _saved_turn(offline, session_id, request_id):
    response = offline.post(
        f"/api/sessions/{session_id}/turns",
        json={"player_action": "我想与在场同伴谈谈近况", "request_id": request_id},
    )
    return ok(response)


def _seed_one_waiting_process():
    world, initial, _constraint_ids, _thread_ids = _prepare_real_due_workload(1, 1)
    # N05 acceptance is a prior accepted owner receipt. N08 activation must
    # happen on the next F3 turn, not in the same revision as that receipt.
    activation_state = initial_stage(world, initial)
    plans = {row.program.program_id: row for row in compiler.activation_plans(world)}
    plan = plans["mixed"]
    result = executor.execute_activated(world, activation_state, plan)
    assert result.status == "waiting" and result.boundary is not None
    observation = NplCompositionObservation(
        program_id="mixed",
        status="waiting",
        boundary=NplWaitObservation.model_validate(
            {
                **result.boundary.__dict__,
                "continuation": [
                    frame.__dict__ for frame in result.boundary.continuation
                ],
            },
        ),
    )
    candidate = activation_state.model_copy(
        update={"turn_index": activation_state.turn_index + 1}, deep=True,
    )
    started, warnings = StateTransitionService.apply_npl_program_instance_reconciliation(
        world, activation_state, candidate, (observation,),
    )
    assert not warnings
    process, = started.npl_program_instances
    return world, started, process


def _with_stage_keys(state, process, count):
    row = process.model_copy(update={
        "completed_stage_keys": [f"accepted-stage-{index}" for index in range(count)],
    }, deep=True)
    return WorldState.model_validate(state.model_copy(
        update={"npl_program_instances": [row]}, deep=True,
    ).model_dump(mode="python"))


def _stage_patch(process, stage_key):
    return scheduler.N10ExecutionPatch(
        instance_id=process.id,
        expected_boundary=process.wait_boundary,
        next_boundary=process.wait_boundary,
        stage_keys=(stage_key,),
        effects_used=0,
        receipt_ids=(),
    )


def test_npl2_eight_reviewed_programs_compile_and_ninth_is_rejected():
    world, _state, _constraint_ids, _thread_ids = _prepare_real_due_workload(
        PROGRAM_CAP, PROGRAM_CAP,
    )
    compiled = compiler.compile_world_programs(world)
    assert len(compiled) == PROGRAM_CAP
    assert len(compiler.activation_plans(world)) == PROGRAM_CAP

    overflow = deepcopy(
        next(
            row for row in world.world_bible.entities
            if row.ref.id == "mixed" and compiler.CONFIG in row.components
        ).components[compiler.CONFIG].data
    )
    overflow["program_id"] = "mixed-over-capacity"
    install(world, overflow)
    with pytest.raises(ValueError, match="capacity"):
        compiler.compile_world_programs(world)


def test_npl2_delay_repeat_and_stage_ledger_exact_boundaries():
    delay = dsl.Delay.model_validate({
        "kind": "delay", "id": "maximum-delay",
        "minutes": DELAY_CAP_MINUTES, "child": "effect",
    })
    assert delay.minutes == DELAY_CAP_MINUTES
    with pytest.raises(ValidationError):
        dsl.Delay.model_validate({
            "kind": "delay", "id": "over-delay",
            "minutes": DELAY_CAP_MINUTES + 1, "child": "effect",
        })

    repeat = dsl.Repeat.model_validate({
        "kind": "repeat", "id": "maximum-repeat",
        "maximum": REPEAT_CAP, "interval_minutes": 1440,
        "stop_when": "stop", "child": "effect",
    })
    assert repeat.maximum == REPEAT_CAP
    with pytest.raises(ValidationError):
        dsl.Repeat.model_validate({
            "kind": "repeat", "id": "over-repeat",
            "maximum": REPEAT_CAP + 1, "interval_minutes": 1440,
            "stop_when": "stop", "child": "effect",
        })

    world, waiting, process = _seed_one_waiting_process()
    at_63 = _with_stage_keys(waiting, process, STAGE_LEDGER_CAP - 1)
    row_63, = at_63.npl_program_instances
    candidate_64 = at_63.model_copy(
        update={"turn_index": at_63.turn_index + 1}, deep=True,
    )
    accepted_64 = scheduler.apply_execution_patches(
        world, at_63, candidate_64,
        (_stage_patch(row_63, "accepted-stage-64"),),
    )
    row_64, = accepted_64.npl_program_instances
    assert len(row_64.completed_stage_keys) == STAGE_LEDGER_CAP

    candidate_65 = accepted_64.model_copy(
        update={"turn_index": accepted_64.turn_index + 1}, deep=True,
    )
    with pytest.raises(ValueError, match="stage/effect budget exceeded"):
        scheduler.apply_execution_patches(
            world, accepted_64, candidate_65,
            (_stage_patch(row_64, "accepted-stage-65"),),
        )


def test_npl2_real_n08_n09_n10_maximum_load_sqlite_performance(
    offline, monkeypatch,
):
    gc.collect()
    tracemalloc.start()
    try:
        world, initial, constraint_ids, thread_ids = _prepare_real_due_workload(
            PROGRAM_CAP, PROGRAM_CAP,
        )
        session_id, world, initial = _review_and_seed(
            offline, monkeypatch, world, initial,
        )
        fake_calls, fake_social_calls = _configure_fake_turn_clock(
            monkeypatch, initial.turn_index, DUE_DELAY_MINUTES,
        )

        started = time.perf_counter()
        compiled = compiler.compile_world_programs(world)
        compile_seconds = time.perf_counter() - started
        assert len(compiled) == PROGRAM_CAP

        started = time.perf_counter()
        first = _saved_turn(offline, session_id, "n15-04-real-n08-n09-start")
        n08_n09_seconds = time.perf_counter() - started
        first_state = WorldState.model_validate(first["world_state"])
        assert PROGRAM_CAP == DUE_PER_TURN_CAP
        assert len(first_state.npl_program_instances) == DUE_PER_TURN_CAP
        assert {row.thread_id for row in first_state.npl_program_instances} == set(thread_ids)
        assert all(row.status == "active" and row.wait_boundary is not None
                   for row in first_state.npl_program_instances)
        assert all(
            row.wait_boundary.kind == "delay"
            and row.wait_boundary.node_id == "temporal"
            and row.wait_boundary.child_id == "c"
            and row.wait_boundary.due_minute == n05.row_for(
                world, first_state, constraint_ids[index],
            ).due
            for index, row in enumerate(sorted(
                first_state.npl_program_instances, key=lambda item: item.program_id,
            ))
        )
        assert all(not row.completed_stage_keys and not row.execution_receipt_ids
                   for row in first_state.npl_program_instances)
        assert all(
            n05.row_for(world, first_state, key).status == "pending"
            and n05.occurrence(key, "fire") not in {event.id for event in first_state.events}
            for key in constraint_ids
        )
        assert op.clock(first_state) < min(
            n05.row_for(world, first_state, key).due for key in constraint_ids
        )
        assert get_session(session_id)["world_state"] == first_state
        assert WorldState.model_validate_json(
            first_state.model_dump_json(),
        ) == first_state

        started = time.perf_counter()
        second = _saved_turn(offline, session_id, "n15-04-real-n10-due")
        n10_seconds = time.perf_counter() - started
        final_state = get_session(session_id)["world_state"]
        response_state = WorldState.model_validate(second["world_state"])
        assert final_state == response_state
        assert len(final_state.npl_program_instances) == PROGRAM_CAP
        assert all(row.status == "active" and row.wait_boundary is None
                   and row.execution_status == "completed"
                   for row in final_state.npl_program_instances)
        assert all(
            row.completed_stage_keys == [f"n10-delay:{row.program_id}:temporal"]
            and len(row.execution_receipt_ids) == 1
            and row.execution_receipt_ids[0] == n05.occurrence(
                constraint_ids[index], "fire",
            )
            for index, row in enumerate(sorted(
                final_state.npl_program_instances, key=lambda item: item.program_id,
            ))
        )
        assert all(
            n05.row_for(world, final_state, key).status == "active"
            and n05.row_for(world, final_state, key).fired_turn == final_state.turn_index
            and n05.row_for(world, final_state, key).fired_minute == op.clock(final_state)
            and n05.occurrence(key, "fire") in {event.id for event in final_state.events}
            for key in constraint_ids
        )
        assert op.clock(final_state) >= max(
            n05.row_for(world, final_state, key).due for key in constraint_ids
        )
        assert len({event.id for event in final_state.events}) == len(final_state.events)
        assert WorldState.model_validate_json(
            final_state.model_dump_json(),
        ) == final_state
        assert len(fake_calls) == 2

        _current, peak_bytes = tracemalloc.get_traced_memory()
    finally:
        if tracemalloc.is_tracing():
            _current, peak_bytes = tracemalloc.get_traced_memory()
            tracemalloc.stop()

    end_to_end_seconds = compile_seconds + n08_n09_seconds + n10_seconds
    metrics = {
        "reviewed_programs": len(compiled),
        "n10_due_process_cap": DUE_PER_TURN_CAP,
        "compile_seconds": round(compile_seconds, 6),
        "actual_n08_n09_waiting_roots": len(first_state.npl_program_instances),
        "n08_n09_saved_turn_seconds": round(n08_n09_seconds, 6),
        "n09_sqlite_persisted_instances": len(first_state.npl_program_instances),
        "actual_n10_due_processes_completed": len(final_state.npl_program_instances),
        "actual_n10_due_turn_seconds": round(n10_seconds, 6),
        "actual_n10_accepted_constraint_receipts": sum(
            len(row.execution_receipt_ids) for row in final_state.npl_program_instances
        ),
        "n10_due_processes_per_second": round(
            PROGRAM_CAP / max(n10_seconds, 1e-9), 3,
        ),
        "saved_sqlite_turns": 2,
        "fake_primary_completion_calls": len(fake_calls),
        "fake_jev_social_simulation_calls": len(fake_social_calls),
        "provider_calls": 0,
        "peak_traced_python_bytes": peak_bytes,
        "end_to_end_seconds": round(end_to_end_seconds, 6),
    }
    print("N15-04-PERFORMANCE " + json.dumps(metrics, sort_keys=True))

    assert compile_seconds <= MAX_COMPILE_SECONDS, metrics
    assert n08_n09_seconds <= MAX_N08_N09_START_TURN_SECONDS, metrics
    assert n10_seconds <= MAX_N10_DUE_TURN_SECONDS, metrics
    assert end_to_end_seconds <= MAX_END_TO_END_SECONDS, metrics
    assert PROGRAM_CAP / max(n10_seconds, 1e-9) >= MIN_N10_DUE_THROUGHPUT, metrics
    assert peak_bytes <= MAX_TRACED_PEAK_BYTES, metrics


def test_npl2_real_n10_attempts_one_sibling_process_per_f7_thread_then_drains(
    offline, monkeypatch,
):
    world, initial, constraint_ids, thread_ids = _prepare_real_due_workload(
        program_count=2, goal_count=1,
    )
    session_id, world, initial = _review_and_seed(
        offline, monkeypatch, world, initial,
    )
    fake_calls, _fake_social_calls = _configure_fake_turn_clock(monkeypatch, initial.turn_index, 5)

    first = _saved_turn(offline, session_id, "n15-04-sibling-start")
    started = WorldState.model_validate(first["world_state"])
    assert len(started.npl_program_instances) == 2
    assert {row.thread_id for row in started.npl_program_instances} == {thread_ids[0]}
    assert all(row.wait_boundary is not None for row in started.npl_program_instances)

    second = _saved_turn(offline, session_id, "n15-04-sibling-first-due")
    once = get_session(session_id)["world_state"]
    completed = [row for row in once.npl_program_instances if row.wait_boundary is None]
    deferred = [row for row in once.npl_program_instances if row.wait_boundary is not None]
    assert len(completed) == 1
    assert len(deferred) == 1
    assert completed[0].execution_status == "completed"
    assert deferred[0].execution_status == "active"
    assert deferred[0].wait_boundary.due_minute <= op.clock(once)
    assert any(
        "second process on the same F7 thread" in warning
        for warning in second["state_warnings"]
    )
    process_to_constraint = {
        "mixed": constraint_ids[0],
        "mixed-load-1": constraint_ids[1],
    }
    deferred_key = process_to_constraint[deferred[0].program_id]
    completed_key = process_to_constraint[completed[0].program_id]
    assert n05.row_for(world, once, deferred_key).status == "pending"
    assert n05.occurrence(deferred_key, "fire") not in {event.id for event in once.events}
    assert n05.row_for(world, once, completed_key).status == "active"
    assert n05.occurrence(completed_key, "fire") in {event.id for event in once.events}
    assert completed[0].execution_receipt_ids == [n05.occurrence(completed_key, "fire")]

    third = _saved_turn(offline, session_id, "n15-04-sibling-second-due")
    drained = get_session(session_id)["world_state"]
    assert all(row.wait_boundary is None and row.execution_status == "completed"
               for row in drained.npl_program_instances)
    assert sum(len(row.execution_receipt_ids) for row in drained.npl_program_instances) == 2
    assert {
        receipt_id
        for row in drained.npl_program_instances
        for receipt_id in row.execution_receipt_ids
    } == {n05.occurrence(key, "fire") for key in constraint_ids}
    assert all(
        row.execution_receipt_ids == [n05.occurrence(
            process_to_constraint[row.program_id], "fire",
        )]
        for row in drained.npl_program_instances
    )
    assert all(
        n05.row_for(world, drained, key).status == "active"
        and n05.row_for(world, drained, key).fired_turn <= drained.turn_index
        and n05.row_for(world, drained, key).fired_minute <= op.clock(drained)
        for key in constraint_ids
    )
    assert len(fake_calls) == 3
    assert WorldState.model_validate_json(drained.model_dump_json()) == drained
