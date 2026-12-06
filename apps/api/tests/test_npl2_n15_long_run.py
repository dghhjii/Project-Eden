"""N15-03/N15-08: multi-process NPL lifecycle, full-horizon partition equivalence and long-run save durability.

Two independently reviewed N09 processes follow real F3/F7 goal-thread
creation, merge, split and terminal outcomes. The accepted terminal history is
then persisted through 7/30/365 game-day advances, compared across equivalent
clock chunking, and verified through SQLite backup/restore. Synthetic worlds,
fake review completion and disposable SQLite only.
"""
from collections import Counter

from app.repositories.sessions import append_turn, get_session
from app.schemas import (
    NPCScheduleEntry,
    NplCompositionObservation,
    NplWaitObservation,
    StateDelta,
    WorldState,
)
from app.services import npl_dsl_compiler as compiler
from app.services import npl_social_information as n03
from app.services.narrative_consistency import newly_accepted_event_ids
from app.services.state_transition import StateTransitionService, migrate_world_state
from test_f6_exit_matrix import NEUTRAL
from test_local_npc_behavior import offline  # noqa: F401
from test_npl2_n03_social_information import contract as social_contract
from test_npl2_n06_typed_dsl import effect, install, ref
from test_npl2_n08_composition import _review_and_seed
from test_story_threads import _two_goal_base


DAY = 1440
LONG_DELAY = 7 * DAY


def _clock(state):
    return (state.day_index - 1) * DAY + state.minute_of_day


def _event_with_suffix(state, suffix):
    rows = [event for event in state.events if event.id.endswith(suffix)]
    assert len(rows) == 1, (suffix, [event.id for event in rows])
    return rows[0]


def _install_waiting_program(world, program_id, owner, goal_id, capability_id):
    raw = {
        "schema_version": 2,
        "program_id": program_id,
        "root": "temporal",
        "nodes": [
            {"kind": "delay", "id": "temporal", "minutes": LONG_DELAY,
             "child": "effect"},
            effect("effect", "social", "relationship_change", "npl_social_info", capability_id),
        ],
        "scope": [
            ref("npl_social_info", capability_id),
            ref("character", owner),
            ref("character", "hero"),
            ref("location", "port"),
        ],
        "audience": [ref("character", "hero")],
        "budget": {"effects": 1, "horizon_minutes": LONG_DELAY},
        "provenance": "Manually reviewed N15 multi-process long-run fixture",
        "execution_mode": "atomic_stage",
        "thread_goal": {"character_id": owner, "goal_id": goal_id},
    }
    install(world, raw)


def _waiting_observation(compiled, state):
    return NplCompositionObservation(
        program_id=compiled.program_id,
        status="waiting",
        boundary=NplWaitObservation(
            root_program_id=compiled.program_id,
            program_id=compiled.program_id,
            fingerprint=compiled.fingerprint,
            node_id="temporal",
            child_id="effect",
            kind="delay",
            due_minute=_clock(state) + LONG_DELAY,
            remaining_iterations=0,
            trial_iterations=0,
            committed_iterations=0,
        ),
    )


def _accept_f3_and_reconcile(world, previous, payload):
    delta = StateDelta.model_validate(payload)
    outcome = StateTransitionService.apply_with_outcome(
        world, previous, delta, previous.turn_index + 1,
    )
    assert outcome.status == "accepted", outcome
    assert not outcome.warnings, outcome.warnings
    accepted_ids = newly_accepted_event_ids(previous, outcome.state)
    f7_state, warnings = StateTransitionService.apply_story_thread_reconciliation(
        world, previous, outcome.state, delta, outcome.receipts,
        accepted_ids, accepted_ids, defer_npl_reconciliation=True,
    )
    assert not warnings, warnings
    final, warnings = StateTransitionService.apply_npl_program_instance_reconciliation(
        world, previous, f7_state, (),
    )
    assert not warnings, warnings
    return final


def _start_two_processes(world, state, compiled):
    candidate = state.model_copy(update={"turn_index": state.turn_index + 1})
    observations = tuple(
        _waiting_observation(compiled[key], state)
        for key in ("mira-longrun", "ivy-longrun")
    )
    started, warnings = StateTransitionService.apply_npl_program_instance_reconciliation(
        world, state, candidate, observations,
    )
    assert not warnings, warnings
    return started


def _multi_process_lineage():
    world, state = _two_goal_base()
    state.current_location_id = "port"
    ivy = next(character for character in world.world_bible.characters if character.id == "ivy")
    ivy.daily_schedule = [NPCScheduleEntry(
        id="n15-ivy-presence", start_minute=0, end_minute=DAY,
        location_id="port", activity="present",
    )]

    social_contract(
        world, "n15-mira-effect", "relationship_change", "n15-mira-effect-source",
        actor="mira", target="hero",
    )
    social_contract(
        world, "n15-ivy-effect", "relationship_change", "n15-ivy-effect-source",
        actor="ivy", target="hero",
    )
    _install_waiting_program(world, "mira-longrun", "mira", "g1", "n15-mira-effect")
    _install_waiting_program(world, "ivy-longrun", "ivy", "g3", "n15-ivy-effect")
    compiled = {row.program_id: row for row in compiler.compile_world_programs(world)}
    assert set(compiled) == {"mira-longrun", "ivy-longrun"}

    # Create two distinct F3-accepted goal roots before either process starts.
    state = _accept_f3_and_reconcile(world, state, {
        "time_advance_minutes": 0,
        "events": [
            {"id": "n15-mira-root", "summary": "Mira begins an independent inquiry",
             "participant_character_ids": ["mira"],
             "known_by_character_ids": ["mira"], "importance": 2},
            {"id": "n15-ivy-root", "summary": "Ivy begins an independent inquiry",
             "participant_character_ids": ["ivy"],
             "known_by_character_ids": ["ivy"], "importance": 2},
        ],
        "npc_goal_updates": [
            {"character_id": "mira", "goal_id": "g1", "status": "active",
             "progress": 20, "source_event_id": "n15-mira-root"},
            {"character_id": "ivy", "goal_id": "g3", "status": "active",
             "progress": 20, "source_event_id": "n15-ivy-root"},
        ],
    })
    roots = {
        (goal.character_id, goal.goal_id)
        for thread in state.story_threads for goal in thread.goal_keys
        if thread.lineage_kind == "goal"
    }
    assert {("mira", "g1"), ("ivy", "g3")} <= roots

    separate_active = _start_two_processes(world, state, compiled)
    assert len(separate_active.npl_program_instances) == 2
    assert all(row.status == "active" and row.wait_boundary is not None
               for row in separate_active.npl_program_instances)

    # One jointly-known accepted occurrence merges the two F7 goal roots.
    merged = _accept_f3_and_reconcile(world, separate_active, {
        "time_advance_minutes": 0,
        "events": [{
            "id": "n15-shared-occurrence", "summary": "Both investigators witness the same event",
            "participant_character_ids": ["mira", "ivy"],
            "known_by_character_ids": ["mira", "ivy"], "importance": 2,
        }],
        "npc_goal_updates": [
            {"character_id": "mira", "goal_id": "g1", "status": "active",
             "progress": 35, "source_event_id": "n15-shared-occurrence"},
            {"character_id": "ivy", "goal_id": "g3", "status": "active",
             "progress": 35, "source_event_id": "n15-shared-occurrence"},
        ],
    })
    merge_thread, = [row for row in merged.story_threads if row.lineage_kind == "merge"]
    assert merge_thread.state == "developing"
    assert all(row.status == "terminal" and row.terminal_outcome == "superseded"
               for row in merged.npl_program_instances)

    merged_active = _start_two_processes(world, merged, compiled)
    assert len(merged_active.npl_program_instances) == 4
    assert sum(row.status == "active" for row in merged_active.npl_program_instances) == 2
    assert {row.thread_id for row in merged_active.npl_program_instances
            if row.status == "active"} == {merge_thread.id}

    # Two distinct accepted causal continuations split the shared F7 thread.
    shared_event_id = _event_with_suffix(merged_active, "n15-shared-occurrence").id
    split = _accept_f3_and_reconcile(world, merged_active, {
        "time_advance_minutes": 0,
        "events": [
            {"id": "n15-split-mira", "summary": "Mira follows a separate lead",
             "participant_character_ids": ["mira", "ivy"],
             "known_by_character_ids": ["mira", "ivy"],
             "caused_by_event_ids": [shared_event_id], "importance": 2},
            {"id": "n15-split-ivy", "summary": "Ivy follows another lead",
             "participant_character_ids": ["mira", "ivy"],
             "known_by_character_ids": ["mira", "ivy"],
             "caused_by_event_ids": [shared_event_id], "importance": 2},
        ],
        "npc_goal_updates": [
            {"character_id": "mira", "goal_id": "g1", "status": "active",
             "progress": 55, "source_event_id": "n15-split-mira"},
            {"character_id": "ivy", "goal_id": "g3", "status": "active",
             "progress": 55, "source_event_id": "n15-split-ivy"},
        ],
    })
    split_parent, = [row for row in split.story_threads
                     if row.lineage_kind == "merge" and row.state == "split"]
    split_children = [row for row in split.story_threads
                      if row.id in split_parent.child_thread_ids]
    assert len(split_children) == 2
    assert all(row.lineage_kind == "split" for row in split_children)
    assert all(row.status == "terminal" and row.terminal_outcome == "superseded"
               for row in split.npl_program_instances)

    split_active = _start_two_processes(world, split, compiled)
    assert len(split_active.npl_program_instances) == 6
    assert sum(row.status == "active" for row in split_active.npl_program_instances) == 2
    assert {row.thread_id for row in split_active.npl_program_instances
            if row.status == "active"} == {row.id for row in split_children}

    terminal = _accept_f3_and_reconcile(world, split_active, {
        "time_advance_minutes": 0,
        "events": [
            {"id": "n15-mira-terminal", "summary": "Mira completes her inquiry",
             "participant_character_ids": ["mira"],
             "known_by_character_ids": ["mira"], "importance": 2},
            {"id": "n15-ivy-terminal", "summary": "Ivy's inquiry fails",
             "participant_character_ids": ["ivy"],
             "known_by_character_ids": ["ivy"], "importance": 2},
        ],
        "npc_goal_updates": [
            {"character_id": "mira", "goal_id": "g1", "status": "completed",
             "progress": 100, "source_event_id": "n15-mira-terminal"},
            {"character_id": "ivy", "goal_id": "g3", "status": "failed",
             "progress": 90, "source_event_id": "n15-ivy-terminal"},
        ],
    })
    assert len(terminal.npl_program_instances) == 6
    assert all(row.status == "terminal" and row.wait_boundary is None
               for row in terminal.npl_program_instances)
    assert Counter(row.terminal_outcome for row in terminal.npl_program_instances) == {
        "superseded": 4, "resolved": 1, "failed": 1,
    }
    return world, terminal


def _schedule_partition_projection(state, initial, minutes):
    # A schedule event's absolute time is partition-independent, but its
    # turn_index identifies the actual accepting transaction. Check that
    # revision on each path before comparing every other event field.
    initial_ids = {event.id for event in initial.events}
    rows = []
    for event in state.events:
        row = event.model_dump(mode="json")
        if event.id not in initial_ids and event.event_type == "npc_schedule":
            elapsed = (event.day_index - 1) * DAY + event.minute_of_day - _clock(initial)
            assert 0 < elapsed <= _clock(state) - _clock(initial)
            expected_turn = initial.turn_index + (elapsed + minutes - 1) // minutes
            assert event.turn_index == expected_turn, (event.id, event.turn_index, expected_turn)
            del row["turn_index"]
        rows.append(row)
    return rows


def _canonical_long_run_state(state, initial, minutes):
    return {
        "clock": (state.world_time, state.day_index, state.minute_of_day),
        "events": _schedule_partition_projection(state, initial, minutes),
        "goals": state.npc_goals,
        "threads": state.story_threads,
        "relations": state.npl_event_relations,
        "processes": state.npl_program_instances,
        "tasks": state.tasks,
        "plans": state.npc_plans,
        "entity_states": state.entity_states,
        "entity_attributes": state.entity_attributes,
    }


def _advance_memory_only(world, state, minutes, count):
    current = state
    for _ in range(count):
        outcome = StateTransitionService.apply_with_outcome(
            world, current, StateDelta(time_advance_minutes=minutes),
            current.turn_index + 1,
        )
        assert outcome.status == "accepted", outcome
        assert not outcome.warnings, outcome.warnings
        current = outcome.state
    return current


def test_npl2_multiple_processes_follow_f7_merge_split_and_terminal_outcomes():
    _world, terminal = _multi_process_lineage()
    assert len(terminal.story_threads) >= 5
    assert {row.terminal_outcome for row in terminal.npl_program_instances} == {
        "superseded", "resolved", "failed",
    }
    assert all(row.aftermath_event_ids for row in terminal.npl_program_instances)


def test_npl2_multiprocess_history_survives_7_30_365_days_and_backup_restore(
    offline, monkeypatch,
):
    world, initial = _multi_process_lineage()
    sid, reviewed_world, state = _review_and_seed(offline, monkeypatch, world, initial)
    assert state == initial
    assert len(state.npl_program_instances) == 6

    saved = get_session(sid)
    history = list(saved["history"])
    turn_count = saved["turn_count"]
    database_generation = saved["database_generation"]
    # Compare two legal partitions over the entire horizon, not only the
    # first seven days: 2 x 720-minute saved turns versus 4 x 360-minute
    # in-memory turns for every equivalent game day.
    chunked_360 = state.model_copy(deep=True)
    checkpoints = {7, 30, 365}
    for day in range(1, 366):
        for half_day in range(2):
            action = f"N15-03 advance day {day} half {half_day + 1}"
            outcome = StateTransitionService.apply_with_outcome(
                reviewed_world, state, StateDelta(time_advance_minutes=720),
                state.turn_index + 1,
            )
            assert outcome.status == "accepted", outcome
            assert not outcome.warnings, outcome.warnings
            state = outcome.state
            committed = append_turn(
                sid, action, NEUTRAL, history + [action], state, turn_count,
                request_id=f"n15-03-clock-{state.turn_index}",
                expected_database_generation=database_generation,
            )
            assert committed == state.turn_index
            turn_count += 1
            history.append(action)

        chunked_360 = _advance_memory_only(reviewed_world, chunked_360, 360, 4)
        if day in checkpoints:
            # Schedule receipts are checked against each partition's real
            # accepting turn; only that partition-specific revision is
            # normalized before comparing every canonical world effect.
            assert _clock(chunked_360) == _clock(state)
            assert _canonical_long_run_state(chunked_360, initial, 360) == (
                _canonical_long_run_state(state, initial, 720)
            )

            loaded = get_session(sid)
            assert loaded["turn_count"] == state.turn_index
            assert loaded["world_state"] == state
            migrated, _ = migrate_world_state(reviewed_world, state.model_dump(mode="json"))
            assert migrated == state
            assert WorldState.model_validate_json(state.model_dump_json()) == state
            assert len(state.npl_program_instances) == 6
            assert all(row.status == "terminal" and row.wait_boundary is None
                       for row in state.npl_program_instances)
            assert len(state.events) <= 200

    assert _clock(state) == _clock(initial) + 365 * DAY
    assert Counter(row.terminal_outcome for row in state.npl_program_instances) == {
        "superseded": 4, "resolved": 1, "failed": 1,
    }

    # Exercise the real database backup/restore endpoints against the complete
    # 365-day, 730-turn accepted-state commitment chain.
    backup = offline.get("/api/system/backup")
    assert backup.status_code == 200, backup.text
    assert backup.headers["content-type"].startswith("application/vnd.sqlite3")
    deleted = offline.delete(f"/api/sessions/{sid}")
    assert deleted.status_code == 200, deleted.text
    assert get_session(sid) is None
    restored = offline.post(
        "/api/system/restore",
        content=backup.content,
        headers={"Content-Type": "application/vnd.sqlite3"},
    )
    assert restored.status_code == 200, restored.text
    loaded = get_session(sid)
    assert loaded is not None
    assert loaded["world_state"] == state
    assert loaded["turn_count"] == state.turn_index
    assert Counter(row.terminal_outcome for row in loaded["world_state"].npl_program_instances) == {
        "superseded": 4, "resolved": 1, "failed": 1,
    }
