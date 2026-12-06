"""N15-04: pinned NPL2 bounds and maximum-load performance profile.

Synthetic reviewed worlds only. The workload exercises real N06 compilation,
real N08 owning consumers, and the real N10 due-queue selector. No provider,
live save, wall-clock game timer, or GitHub Actions dependency is used.
"""
from collections import Counter
from copy import deepcopy
import json
import time
import tracemalloc

import pytest
from pydantic import ValidationError

from app.domain import narrative_dsl as dsl
from app.schemas import (
    NplCompositionObservation,
    NplProgramContinuationFrame,
    NplProgramInstanceRecord,
    NplProgramWaitBoundaryRecord,
    NplWaitObservation,
    WorldState,
)
from app.services import (
    npl_composition_executor as executor,
    npl_dsl_compiler as compiler,
    npl_program_lifecycle as lifecycle,
    npl_program_scheduler as scheduler,
    opportunity_rules as op,
)
from app.services.state_transition import StateTransitionService
from test_npl2_n06_typed_dsl import install
from test_npl2_n08_composition import fixture as n08_fixture
from test_npl2_n10_scheduler import _seeded_delay_case


PROGRAM_CAP = 8
DUE_PER_TURN_CAP = 8
ACTIVE_DUE_PROCESSES = 64
DUE_TURNS = ACTIVE_DUE_PROCESSES // DUE_PER_TURN_CAP
DELAY_CAP_MINUTES = 7 * 24 * 60
REPEAT_CAP = 8
STAGE_LEDGER_CAP = 64


def _install_program_fanout(world, entry, count=PROGRAM_CAP):
    base = deepcopy(entry.components[compiler.CONFIG].data)
    for index in range(1, count):
        raw = deepcopy(base)
        raw["program_id"] = f"mixed-load-{index}"
        install(world, raw)
    return world


def _delay_boundary(program, due_minute):
    frame = NplProgramContinuationFrame(
        program_id=program.program_id,
        fingerprint=program.fingerprint,
        node_id="root",
        kind="sequence",
        child_id="temporal",
        child_index=2,
    )
    return NplProgramWaitBoundaryRecord(
        root_program_id=program.program_id,
        program_id=program.program_id,
        fingerprint=program.fingerprint,
        node_id="temporal",
        child_id="c",
        kind="delay",
        due_minute=due_minute,
        remaining_iterations=0,
        trial_iterations=0,
        committed_iterations=0,
        continuation=[frame],
    )


def _waiting_observation(program, state):
    return NplCompositionObservation(
        program_id=program.program_id,
        status="waiting",
        boundary=NplWaitObservation(
            root_program_id=program.program_id,
            program_id=program.program_id,
            fingerprint=program.fingerprint,
            node_id="temporal",
            child_id="c",
            kind="delay",
            due_minute=op.clock(state) + 5,
            remaining_iterations=0,
            trial_iterations=0,
            committed_iterations=0,
        ),
    )


def _seed_one_waiting_process():
    world, initial, program, _thread_id = _seeded_delay_case()
    candidate = initial.model_copy(
        update={"turn_index": initial.turn_index + 1}, deep=True,
    )
    started, warnings = StateTransitionService.apply_npl_program_instance_reconciliation(
        world, initial, candidate, (_waiting_observation(program, initial),),
    )
    assert not warnings, warnings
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


def _scheduler_stress_state(count=ACTIVE_DUE_PROCESSES):
    world, initial, program, thread_id = _seeded_delay_case()
    base_thread = next(row for row in initial.story_threads if row.id == thread_id)
    event_id = base_thread.last_progress_event_id or base_thread.evidence_event_ids[-1]
    boundary = _delay_boundary(program, op.clock(initial))
    threads = []
    instances = []
    goal = base_thread.goal_keys[0]
    for index in range(count):
        current_thread_id = f"n15-04-due-thread-{index:02d}"
        thread = base_thread.model_copy(
            update={"id": current_thread_id}, deep=True,
        )
        threads.append(thread)
        instances.append(NplProgramInstanceRecord(
            id=lifecycle._instance_id(
                world.id, program.program_id, program.fingerprint, current_thread_id,
            ),
            program_id=program.program_id,
            program_fingerprint=program.fingerprint,
            thread_id=current_thread_id,
            thread_goal={
                "character_id": goal.character_id,
                "goal_id": goal.goal_id,
            },
            status="active",
            execution_status="active",
            start_event_id=event_id,
            parent_event_ids=list(thread.evidence_event_ids),
            remaining_effect_budget=program.max_effects,
            last_transition_event_ids=[event_id],
            wait_boundary=boundary,
            created_turn=initial.turn_index,
            updated_turn=initial.turn_index,
        ))
    stress = initial.model_copy(update={
        "story_threads": threads,
        "npl_program_instances": instances,
    }, deep=True)
    return world, stress, program


def test_npl2_eight_reviewed_programs_compile_and_ninth_is_rejected():
    world, _state, entry = n08_fixture(kind="sequence")
    _install_program_fanout(world, entry, PROGRAM_CAP)
    compiled = compiler.compile_world_programs(world)
    assert len(compiled) == PROGRAM_CAP
    assert {row.program_id for row in compiled} == {
        "mixed", *(f"mixed-load-{index}" for index in range(1, PROGRAM_CAP))
    }

    overflow = deepcopy(entry.components[compiler.CONFIG].data)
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


def test_npl2_scheduler_attempts_only_one_sibling_process_per_f7_thread(monkeypatch):
    world, initial, program, thread_id = _seeded_delay_case()
    base = next(
        row for row in world.world_bible.entities
        if row.ref.kind == compiler.KIND and row.ref.id == program.program_id
    )
    sibling = deepcopy(base.components[compiler.CONFIG].data)
    sibling["program_id"] = "mixed-sibling"
    install(world, sibling)
    compiled = {
        row.program_id: row for row in compiler.compile_world_programs(world)
    }
    thread = next(row for row in initial.story_threads if row.id == thread_id)
    event_id = thread.last_progress_event_id or thread.evidence_event_ids[-1]
    goal = thread.goal_keys[0]
    instances = []
    for program_id in ("mixed", "mixed-sibling"):
        definition = compiled[program_id]
        boundary = _delay_boundary(definition, op.clock(initial))
        instances.append(NplProgramInstanceRecord(
            id=lifecycle._instance_id(
                world.id, program_id, definition.fingerprint, thread_id,
            ),
            program_id=program_id,
            program_fingerprint=definition.fingerprint,
            thread_id=thread_id,
            thread_goal={
                "character_id": goal.character_id,
                "goal_id": goal.goal_id,
            },
            status="active",
            start_event_id=event_id,
            parent_event_ids=list(thread.evidence_event_ids),
            remaining_effect_budget=definition.max_effects,
            last_transition_event_ids=[event_id],
            wait_boundary=boundary,
            created_turn=initial.turn_index,
            updated_turn=initial.turn_index,
        ))
    state = initial.model_copy(
        update={"npl_program_instances": instances}, deep=True,
    )
    calls = []

    def fake_resume(world_arg, state_arg, instance, observer_id, *, director=None):
        calls.append(instance.id)
        return executor.CompositionResult(
            status="accepted", state=state_arg,
            stage_keys=(f"sibling:{instance.id}",),
        )

    monkeypatch.setattr(executor, "resume_waiting_stage", fake_resume)
    result = scheduler.resume_due_processes(world, state)
    assert len(result.patches) == 1
    assert len(calls) == 1
    assert any("second process on the same F7 thread" in row for row in result.warnings)


def test_npl2_maximum_load_profile_meets_pinned_latency_and_memory_budget(monkeypatch):
    import gc

    gc.collect()
    tracemalloc.start()
    try:
        world, state, entry = n08_fixture(kind="sequence")
        _install_program_fanout(world, entry, PROGRAM_CAP)

        started = time.perf_counter()
        compiled = compiler.compile_world_programs(world)
        catalog_seconds = time.perf_counter() - started
        assert len(compiled) == PROGRAM_CAP

        started = time.perf_counter()
        receipt_observations = 0
        for definition in compiled:
            binding = compiler.bind_reviewed_program(
                world, state, definition.program_id, definition.fingerprint,
            )
            result = executor.execute_reviewed_stage(
                world, state.model_copy(deep=True), binding, "hero",
            )
            assert result.status == "accepted", (definition.program_id, result)
            assert len(result.receipt_ids) == 3
            receipt_observations += len(result.receipt_ids)
        composition_seconds = time.perf_counter() - started

        queue_world, queue_state, _program = _scheduler_stress_state()
        calls = []

        def fake_resume(world_arg, state_arg, instance, observer_id, *, director=None):
            calls.append(instance.id)
            return executor.CompositionResult(
                status="accepted", state=state_arg,
                stage_keys=(f"n15-04-load:{instance.id}",),
            )

        monkeypatch.setattr(executor, "resume_waiting_stage", fake_resume)
        selected = []
        started = time.perf_counter()
        for _ in range(DUE_TURNS):
            result = scheduler.resume_due_processes(queue_world, queue_state)
            assert len(result.patches) == DUE_PER_TURN_CAP
            batch = [patch.instance_id for patch in result.patches]
            assert len(set(batch)) == DUE_PER_TURN_CAP
            assert not set(batch).intersection(selected)
            selected.extend(batch)
            queue_state = queue_state.model_copy(
                update={"turn_index": queue_state.turn_index + 1}, deep=True,
            )
        queue_seconds = time.perf_counter() - started
        assert len(selected) == ACTIVE_DUE_PROCESSES
        assert len(set(selected)) == ACTIVE_DUE_PROCESSES
        assert Counter(calls) == Counter(selected)

        _current, peak_bytes = tracemalloc.get_traced_memory()
    finally:
        if tracemalloc.is_tracing():
            _current, peak_bytes = tracemalloc.get_traced_memory()
            tracemalloc.stop()

    metrics = {
        "reviewed_programs": len(compiled),
        "catalog_compile_seconds": round(catalog_seconds, 6),
        "actual_n08_composition_stages": len(compiled),
        "accepted_effect_receipts_observed_on_isolated_snapshots": receipt_observations,
        "composition_seconds": round(composition_seconds, 6),
        "composition_stages_per_second": round(
            len(compiled) / max(composition_seconds, 1e-9), 3,
        ),
        "due_processes": ACTIVE_DUE_PROCESSES,
        "due_queue_turns": DUE_TURNS,
        "due_process_attempts": len(calls),
        "scheduler_seconds": round(queue_seconds, 6),
        "scheduler_attempts_per_second": round(
            len(calls) / max(queue_seconds, 1e-9), 3,
        ),
        "peak_traced_python_bytes": peak_bytes,
        "provider_calls": 0,
        "fake_decision_calls": 0,
    }
    print("N15-04-PERFORMANCE " + json.dumps(metrics, sort_keys=True))

    assert catalog_seconds <= 5.0, metrics
    assert composition_seconds <= 20.0, metrics
    assert len(compiled) / max(composition_seconds, 1e-9) >= 0.4, metrics
    assert queue_seconds <= 10.0, metrics
    assert len(calls) / max(queue_seconds, 1e-9) >= 6.4, metrics
    assert peak_bytes <= 128 * 1024 * 1024, metrics
