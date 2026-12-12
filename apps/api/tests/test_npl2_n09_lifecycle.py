"""N09: F7-linked persisted NPL process identity and lifecycle projection."""
import json

import pytest

from app.schemas import (
    CharacterProfile,
    NPCGoalDefinition,
    NPCGoalRecord,
    NplCompositionObservation,
    NplWaitObservation,
    StateDelta,
    StoryThreadGoalRef,
    StoryThreadRecord,
    WorldEventRecord,
    WorldState,
)
from app.services import npl_dsl_compiler as compiler
from app.services import npl_program_lifecycle as lifecycle
from app.services import opportunity_rules as op
from app.services.completion_port import ModelResult
from app.services.state_transition import (
    CURRENT_WORLD_STATE_SCHEMA_VERSION, StateTransitionService, migrate_world_state,
)
from app.services.narrative_consistency import newly_accepted_event_ids
from app.services import story_threads as story_thread_service
from app.services.story_threads import _stable_id
from test_npl2_n08_composition import (
    _actor_payload,
    _review_and_seed,
    fixture as n08_fixture,
)
from test_director_opportunities import configure_api
from test_local_npc_behavior import offline
from test_f6_exit_matrix import NEUTRAL, ok


def _add_f7_goal_thread(world, state, goal_id="n09-goal"):
    owner = next(item for item in world.world_bible.characters if item.id == "mira")
    if not any(item.id == goal_id for item in owner.goals):
        owner.goals.append(NPCGoalDefinition(
            id=goal_id, title="持续调查", description="沿已接受证据推进调查",
        ))
    if not any((item.character_id, item.goal_id) == ("mira", goal_id)
               for item in state.npc_goals):
        state.npc_goals.append(NPCGoalRecord(
            character_id="mira", goal_id=goal_id, status="active", progress=20,
            last_event_id="n09-thread-start", last_updated_turn=state.turn_index,
        ))
    event_id = "n09-thread-start"
    if not any(item.id == event_id for item in state.events):
        state.events.append(WorldEventRecord(
            id=event_id,
            turn_index=state.turn_index,
            event_type="story_event",
            summary="米拉开始调查港口失踪的物资",
            participant_character_ids=["mira"],
            known_by_character_ids=["mira", "hero"],
            location_id="port",
            importance=2,
            day_index=state.day_index,
            minute_of_day=state.minute_of_day,
            world_time=state.world_time,
        ))
    thread_id = _stable_id("goal-thread", "mira", goal_id)
    if not any(item.id == thread_id for item in state.story_threads):
        state.story_threads.append(StoryThreadRecord(
            id=thread_id,
            lineage_kind="goal",
            goal_keys=[StoryThreadGoalRef(character_id="mira", goal_id=goal_id)],
            state="developing",
            evidence_event_ids=[event_id],
            last_progress_turn=state.turn_index,
            last_progress_event_id=event_id,
            created_turn=state.turn_index,
            updated_turn=state.turn_index,
        ))
    return WorldState.model_validate(state.model_dump(mode="python")), thread_id, event_id


def _install_waiting_program(world, entry, goal_id="n09-goal"):
    raw = entry.components[compiler.CONFIG].data
    raw["nodes"][0]["children"] = ["a", "b", "temporal"]
    raw["nodes"].append({
        "kind": "delay", "id": "temporal", "minutes": 5, "child": "c",
    })
    raw["budget"]["effects"] = 4
    raw["thread_goal"] = {"character_id": "mira", "goal_id": goal_id}
    compiled = {row.program_id: row for row in compiler.compile_world_programs(world)}["mixed"]
    return compiled


def _waiting_observation(compiled, due_minute):
    return NplCompositionObservation(
        program_id=compiled.program_id,
        status="waiting",
        boundary=NplWaitObservation(
            root_program_id=compiled.program_id,
            program_id=compiled.program_id,
            fingerprint=compiled.fingerprint,
            node_id="temporal",
            child_id="c",
            kind="delay",
            due_minute=due_minute,
            remaining_iterations=0,
            trial_iterations=0,
            committed_iterations=0,
        ),
    )


def _seeded_waiting_case(*, include_ivy=False):
    world, initial, entry = n08_fixture(live=True, activate=True)
    initial, thread_id, start_event_id = _add_f7_goal_thread(world, initial)
    # The compiler fingerprint pins the complete authored character/goal
    # identity contract. Install every F7 lineage participant before compiling
    # the waiting root and minting its persisted wait cursor.
    if include_ivy:
        _add_ivy_goal_and_evidence(world, initial)
    compiled = _install_waiting_program(world, entry)
    observation = _waiting_observation(compiled, op.clock(initial) + 5)
    return world, initial, compiled, observation, thread_id, start_event_id




def _add_ivy_goal_and_evidence(world, state):
    ivy = CharacterProfile(
        id="ivy", name="艾薇", role="supporting NPC",
        goals=[NPCGoalDefinition(id="n09-ivy-goal", title="独立调查", description="以独立证据推进")],
    )
    if not any(item.id == "ivy" for item in world.world_bible.characters):
        world.world_bible.characters.append(ivy)
    if not any((item.character_id, item.goal_id) == ("ivy", "n09-ivy-goal")
               for item in state.npc_goals):
        state.npc_goals.append(NPCGoalRecord(
            character_id="ivy", goal_id="n09-ivy-goal", status="active",
            progress=20, last_event_id="n09-ivy-parent-evidence",
            last_updated_turn=state.turn_index,
        ))
    event_id = "n09-ivy-parent-evidence"
    if not any(item.id == event_id for item in state.events):
        state.events.append(WorldEventRecord(
            id=event_id, turn_index=state.turn_index, event_type="story_event",
            summary="艾薇获得独立调查证据", participant_character_ids=["ivy"],
            known_by_character_ids=["ivy", "hero"], location_id="port",
            importance=2, day_index=state.day_index, minute_of_day=state.minute_of_day,
            world_time=state.world_time,
        ))
    ivy_thread_id = "n09-ivy-goal-thread"
    if not any(item.id == ivy_thread_id for item in state.story_threads):
        state.story_threads.append(StoryThreadRecord(
            id=ivy_thread_id, lineage_kind="goal",
            goal_keys=[StoryThreadGoalRef(character_id="ivy", goal_id="n09-ivy-goal")],
            state="developing", evidence_event_ids=[event_id],
            last_progress_turn=state.turn_index, last_progress_event_id=event_id,
            created_turn=state.turn_index, updated_turn=state.turn_index,
        ))
    return ivy_thread_id, event_id


def _valid_merge_parent_transition(world, started, thread_id, start_event_id):
    candidate = started.model_copy(deep=True)
    candidate.turn_index += 1
    ivy_thread_id, ivy_event_id = _add_ivy_goal_and_evidence(world, candidate)
    merge_id = "n09-valid-merge-child"
    parent_ids = sorted([thread_id, ivy_thread_id])
    parents = []
    for parent_id in parent_ids:
        parent = next(row for row in candidate.story_threads if row.id == parent_id)
        parents.append(parent.model_copy(update={
            "state": "merged", "terminal_outcome": None,
            "child_thread_ids": [merge_id], "updated_turn": candidate.turn_index,
        }))
    by_id = {row.id: row for row in candidate.story_threads}
    by_id.update({row.id: row for row in parents})
    merge = StoryThreadRecord(
        id=merge_id, lineage_kind="merge",
        goal_keys=[
            StoryThreadGoalRef(character_id="ivy", goal_id="n09-ivy-goal"),
            StoryThreadGoalRef(character_id="mira", goal_id="n09-goal"),
        ],
        state="developing", parent_thread_ids=parent_ids,
        evidence_event_ids=sorted([start_event_id, ivy_event_id]),
        last_progress_turn=candidate.turn_index,
        last_progress_event_id=start_event_id,
        created_turn=candidate.turn_index, updated_turn=candidate.turn_index,
    )
    by_id[merge_id] = merge
    candidate.story_threads = list(by_id.values())
    return candidate


def _valid_split_start_state(world, initial, thread_id, start_event_id):
    candidate = initial.model_copy(deep=True)
    ivy_thread_id, ivy_event_id = _add_ivy_goal_and_evidence(world, candidate)
    merge_id = "n09-valid-merge-parent"
    parent_ids = sorted([thread_id, ivy_thread_id])
    by_id = {row.id: row for row in candidate.story_threads}
    for parent_id in parent_ids:
        parent = by_id[parent_id]
        by_id[parent_id] = parent.model_copy(update={
            "state": "merged", "terminal_outcome": None,
            "child_thread_ids": [merge_id], "updated_turn": candidate.turn_index,
        })
    by_id[merge_id] = StoryThreadRecord(
        id=merge_id, lineage_kind="merge",
        goal_keys=[
            StoryThreadGoalRef(character_id="ivy", goal_id="n09-ivy-goal"),
            StoryThreadGoalRef(character_id="mira", goal_id="n09-goal"),
        ],
        state="developing", parent_thread_ids=parent_ids,
        evidence_event_ids=sorted([start_event_id, ivy_event_id]),
        last_progress_turn=candidate.turn_index,
        last_progress_event_id=start_event_id,
        created_turn=candidate.turn_index, updated_turn=candidate.turn_index,
    )
    candidate.story_threads = list(by_id.values())
    return candidate, merge_id


def _valid_split_parent_transition(started, merge_id, start_event_id):
    candidate = started.model_copy(deep=True)
    candidate.turn_index += 1
    split_ids = ["n09-valid-split-ivy", "n09-valid-split-mira"]
    by_id = {row.id: row for row in candidate.story_threads}
    parent = by_id[merge_id]
    by_id[merge_id] = parent.model_copy(update={
        "state": "split", "terminal_outcome": None,
        "child_thread_ids": split_ids, "updated_turn": candidate.turn_index,
        "last_progress_turn": candidate.turn_index,
        "last_progress_event_id": start_event_id,
    })
    children = [
        StoryThreadRecord(
            id="n09-valid-split-ivy", lineage_kind="split",
            goal_keys=[StoryThreadGoalRef(character_id="ivy", goal_id="n09-ivy-goal")],
            state="developing", parent_thread_ids=[merge_id],
            evidence_event_ids=["n09-ivy-parent-evidence"],
            last_progress_turn=candidate.turn_index,
            last_progress_event_id="n09-ivy-parent-evidence",
            created_turn=candidate.turn_index, updated_turn=candidate.turn_index,
        ),
        StoryThreadRecord(
            id="n09-valid-split-mira", lineage_kind="split",
            goal_keys=[StoryThreadGoalRef(character_id="mira", goal_id="n09-goal")],
            state="developing", parent_thread_ids=[merge_id],
            evidence_event_ids=[start_event_id],
            last_progress_turn=candidate.turn_index,
            last_progress_event_id=start_event_id,
            created_turn=candidate.turn_index, updated_turn=candidate.turn_index,
        ),
    ]
    by_id.update({row.id: row for row in children})
    candidate.story_threads = list(by_id.values())
    return candidate


def test_reviewed_thread_goal_is_fingerprint_bound_and_must_be_in_scope():
    world, initial, entry = n08_fixture(live=True, activate=True)
    _add_f7_goal_thread(world, initial)
    compiled = _install_waiting_program(world, entry)
    assert compiled.normalized()["thread_goal"] == {
        "character_id": "mira", "goal_id": "n09-goal",
    }
    before = compiled.fingerprint
    raw = entry.components[compiler.CONFIG].data
    raw["thread_goal"]["goal_id"] = "unknown-goal"
    with pytest.raises(ValueError, match="reviewed F7 goal"):
        compiler.compile_world_programs(world)
    raw["thread_goal"]["goal_id"] = "n09-goal"
    raw["scope"] = [ref for ref in raw["scope"]
                    if ref != {"kind": "character", "id": "mira"}]
    with pytest.raises(ValueError, match="owner must be included"):
        compiler.compile_world_programs(world)
    raw["scope"].append({"kind": "character", "id": "mira"})
    assert compiler.compile_world_programs(world)[-1].fingerprint == before


def test_n09_starts_waiting_instance_and_maps_f7_pause_resume_terminal_aftermath():
    world, previous, compiled, observation, thread_id, start_event_id = _seeded_waiting_case()
    candidate = previous.model_copy(deep=True)
    candidate.turn_index += 1
    started, warnings = StateTransitionService.apply_npl_program_instance_reconciliation(
        world, previous, candidate, (observation,),
    )
    assert not warnings
    instance, = started.npl_program_instances
    assert instance.program_id == "mixed"
    assert instance.program_fingerprint == compiled.fingerprint
    assert instance.thread_id == thread_id
    assert instance.thread_goal.model_dump(mode="json") == {
        "character_id": "mira", "goal_id": "n09-goal",
    }
    assert instance.status == "active" and instance.pause_reason is None
    assert instance.start_event_id == start_event_id
    assert instance.parent_event_ids == [start_event_id]
    assert instance.completed_stage_keys == []
    assert instance.remaining_effect_budget == compiled.max_effects
    assert instance.wait_boundary.due_minute == observation.boundary.due_minute
    assert migrate_world_state(world, started)[0] == started
    model_deletion = started.model_copy(deep=True)
    model_deletion.turn_index += 1
    model_deletion.npl_program_instances = []
    preserved, _ = StateTransitionService.apply_npl_program_instance_reconciliation(
        world, started, model_deletion, (),
    )
    assert preserved.npl_program_instances == started.npl_program_instances
    pruned = started.model_copy(deep=True)
    pruned.events = []
    restored = WorldState.model_validate_json(pruned.model_dump_json())
    assert restored.npl_program_instances == started.npl_program_instances

    paused_candidate = started.model_copy(deep=True)
    paused_candidate.turn_index += 1
    thread_index = next(i for i, row in enumerate(paused_candidate.story_threads)
                        if row.id == thread_id)
    paused_candidate.story_threads[thread_index] = paused_candidate.story_threads[thread_index].model_copy(update={
        "state": "stalled", "updated_turn": paused_candidate.turn_index,
    })
    paused, _ = StateTransitionService.apply_npl_program_instance_reconciliation(
        world, started, paused_candidate, (),
    )
    assert paused.npl_program_instances[0].status == "paused"
    assert paused.npl_program_instances[0].pause_reason == "thread_stalled"
    assert paused.npl_program_instances[0].wait_boundary == instance.wait_boundary

    resumed_candidate = paused.model_copy(deep=True)
    resumed_candidate.turn_index += 1
    thread_index = next(i for i, row in enumerate(resumed_candidate.story_threads)
                        if row.id == thread_id)
    resumed_candidate.story_threads[thread_index] = resumed_candidate.story_threads[thread_index].model_copy(update={
        "state": "developing", "updated_turn": resumed_candidate.turn_index,
    })
    resumed, _ = StateTransitionService.apply_npl_program_instance_reconciliation(
        world, paused, resumed_candidate, (),
    )
    assert resumed.npl_program_instances[0].status == "active"
    assert resumed.npl_program_instances[0].pause_reason is None

    terminal_candidate = resumed.model_copy(deep=True)
    terminal_candidate.turn_index += 1
    terminal_candidate.story_threads[thread_index] = terminal_candidate.story_threads[thread_index].model_copy(update={
        "state": "resolved", "terminal_outcome": "completed",
        "updated_turn": terminal_candidate.turn_index,
    })
    terminal, _ = StateTransitionService.apply_npl_program_instance_reconciliation(
        world, resumed, terminal_candidate, (),
    )
    ended = terminal.npl_program_instances[0]
    assert ended.status == "terminal" and ended.terminal_outcome == "resolved"
    assert ended.wait_boundary is None
    assert ended.aftermath_event_ids == [start_event_id]

    reopen_candidate = terminal.model_copy(deep=True)
    reopen_candidate.turn_index += 1
    reopen_candidate.story_threads[thread_index] = reopen_candidate.story_threads[thread_index].model_copy(update={
        "state": "developing", "terminal_outcome": None,
        "updated_turn": reopen_candidate.turn_index,
    })
    with pytest.raises(ValueError, match="lifecycle does not match"):
        StateTransitionService.apply_npl_program_instance_reconciliation(
            world, terminal, reopen_candidate, (),
        )


def test_n09_tracks_new_f7_progress_without_rewriting_start_evidence():
    world, previous, _, observation, thread_id, start_event_id = _seeded_waiting_case()
    candidate = previous.model_copy(deep=True)
    candidate.turn_index += 1
    started, _ = StateTransitionService.apply_npl_program_instance_reconciliation(
        world, previous, candidate, (observation,),
    )
    progressed = started.model_copy(deep=True)
    progressed.turn_index += 1
    progress_event_id = "n09-thread-progress"
    progressed.events.append(WorldEventRecord(
        id=progress_event_id,
        turn_index=progressed.turn_index,
        event_type="story_event",
        summary="调查取得新进展",
        participant_character_ids=["mira"],
        known_by_character_ids=["mira", "hero"],
        location_id="port",
        importance=3,
        day_index=progressed.day_index,
        minute_of_day=progressed.minute_of_day,
        world_time=progressed.world_time,
    ))
    thread_index = next(i for i, row in enumerate(progressed.story_threads)
                        if row.id == thread_id)
    progressed.story_threads[thread_index] = progressed.story_threads[thread_index].model_copy(update={
        "last_progress_event_id": progress_event_id,
        "last_progress_turn": progressed.turn_index,
        "updated_turn": progressed.turn_index,
    })
    updated, _ = StateTransitionService.apply_npl_program_instance_reconciliation(
        world, started, progressed, (),
    )
    instance, = updated.npl_program_instances
    assert instance.start_event_id == start_event_id
    assert instance.parent_event_ids == [start_event_id]
    assert instance.last_transition_event_ids == [progress_event_id]
    assert instance.updated_turn == progressed.turn_index


def test_n09_requires_one_unambiguous_active_f7_thread():
    world, previous, _, observation, thread_id, _ = _seeded_waiting_case()
    candidate = previous.model_copy(deep=True)
    original = next(row for row in candidate.story_threads if row.id == thread_id)
    duplicate = original.model_copy(update={"id": "ambiguous-f7-thread"})
    candidate.story_threads.append(duplicate)
    candidate.turn_index += 1
    with pytest.raises(ValueError, match="exactly one active F7 thread"):
        StateTransitionService.apply_npl_program_instance_reconciliation(
            world, previous, candidate, (observation,),
        )


def test_unbound_n08_wait_remains_response_only_without_forged_process_identity():
    world, previous, _, _, _, _ = _seeded_waiting_case()
    entity = next(item for item in world.world_bible.entities
                  if item.ref.kind == compiler.KIND and item.ref.id == "mixed")
    entity.components[compiler.CONFIG].data.pop("thread_goal")
    compiled = {row.program_id: row for row in compiler.compile_world_programs(world)}["mixed"]
    observation = _waiting_observation(compiled, op.clock(previous) + 5)
    candidate = previous.model_copy(deep=True)
    candidate.turn_index += 1
    result, warnings = StateTransitionService.apply_npl_program_instance_reconciliation(
        world, previous, candidate, (observation,),
    )
    assert result.npl_program_instances == []
    assert warnings == ("N08 wait remains response-only: reviewed F7 thread binding is absent.",)


def test_n09_definition_change_pauses_without_rebinding_existing_process():
    world, previous, compiled, observation, _, _ = _seeded_waiting_case()
    candidate = previous.model_copy(deep=True)
    candidate.turn_index += 1
    started, _ = StateTransitionService.apply_npl_program_instance_reconciliation(
        world, previous, candidate, (observation,),
    )
    raw = next(item for item in world.world_bible.entities
               if item.ref.kind == compiler.KIND and item.ref.id == "mixed").components[compiler.CONFIG].data
    raw["provenance"] = "A changed reviewed definition must not silently rebind an old process"
    changed = started.model_copy(deep=True)
    changed.turn_index += 1
    paused, _ = StateTransitionService.apply_npl_program_instance_reconciliation(
        world, started, changed, (),
    )
    instance = paused.npl_program_instances[0]
    assert instance.status == "paused"
    assert instance.pause_reason == "definition_changed"
    assert instance.program_fingerprint == compiled.fingerprint
    assert instance.wait_boundary is not None


def test_v17_save_drops_untrusted_n09_process_extension_and_upgrades_to_current_schema():
    world, state, _, _, _, _ = _seeded_waiting_case()
    raw = state.model_dump(mode="json")
    raw["schema_version"] = 17
    raw["npl_program_instances"] = [{
        "id": "forged", "program_id": "mixed", "program_fingerprint": "0" * 64,
    }]
    migrated, changed = migrate_world_state(world, raw)
    assert changed
    assert migrated.schema_version == CURRENT_WORLD_STATE_SCHEMA_VERSION
    assert migrated.npl_program_instances == []
    assert migrated.story_threads == state.story_threads


def test_saved_and_ephemeral_waiting_process_identity_parity_and_replay_filter(offline, monkeypatch):
    from app.repositories.sessions import get_session
    original_f7_reconcile = StateTransitionService.apply_story_thread_reconciliation
    defer_flags = []

    def capture_f7_reconcile(*args, **kwargs):
        defer_flags.append(kwargs.get("defer_npl_reconciliation", False))
        return original_f7_reconcile(*args, **kwargs)

    monkeypatch.setattr(
        StateTransitionService, "apply_story_thread_reconciliation",
        staticmethod(capture_f7_reconcile),
    )
    world, initial, compiled, _, thread_id, start_event_id = _seeded_waiting_case()
    sid, world, initial = _review_and_seed(offline, monkeypatch, world, initial)
    configure_api(monkeypatch, _actor_payload())
    ephemeral = ok(offline.post("/api/game/turn", json={
        "world": world.model_dump(mode="json"),
        "world_state": initial.model_dump(mode="json"),
        "player_action": "我想与在场同伴谈谈近况",
    }))
    saved = ok(offline.post(f"/api/sessions/{sid}/turns", json={
        "player_action": "我想与在场同伴谈谈近况", "request_id": "n09-waiting-start",
    }))
    assert defer_flags == [True, True]
    assert ephemeral["world_state"] == saved["world_state"]
    state = WorldState.model_validate(saved["world_state"])
    instance, = state.npl_program_instances
    assert instance.program_id == compiled.program_id
    assert instance.thread_id == thread_id
    assert instance.start_event_id == start_event_id
    assert instance.wait_boundary.kind == "delay"
    assert get_session(sid)["world_state"].npl_program_instances == state.npl_program_instances

    all_plans = compiler.activation_plans(world)
    filtered = lifecycle.filter_started_activations(world, state, all_plans)
    assert filtered == ()
    # The owning plan still reserves its exact N04/N05/social sources while
    # execution is suppressed, so independent consumers cannot leak a stage.
    assert len(all_plans) == 1 and len(all_plans[0].reserved) == 3
    assert offline.post(f"/api/sessions/{sid}/turns", json={
        "player_action": "我想与在场同伴谈谈近况", "request_id": "n09-waiting-start",
    }).status_code == 409



def test_n09_real_f3_merge_and_split_reconcile_active_process_atomically():
    world, initial, entry = n08_fixture(live=True, activate=True)
    initial, mira_thread_id, _ = _add_f7_goal_thread(world, initial)
    _add_ivy_goal_and_evidence(world, initial)
    compiled = _install_waiting_program(world, entry)

    # First create an actual waiting N09 process bound to Mira's active F7 goal.
    start_candidate = initial.model_copy(deep=True)
    start_candidate.turn_index += 1
    start_observation = _waiting_observation(compiled, op.clock(initial) + 5)
    active, _ = StateTransitionService.apply_npl_program_instance_reconciliation(
        world, initial, start_candidate, (start_observation,),
    )
    root_process = next(row for row in active.npl_program_instances
                        if row.thread_id == mira_thread_id)
    assert root_process.status == "active"

    # Actual accepted F3 event + goal updates create a shared occurrence and
    # real F7 merge via reconcile_persistent_story_threads (no mocked F7 logic).
    merge_delta = StateDelta.model_validate({
        "time_advance_minutes": 0,
        "events": [{
            "id": "n09-actual-shared",
            "summary": "双方共同确认的线索",
            "participant_character_ids": ["mira", "ivy"],
            "known_by_character_ids": ["mira", "ivy"],
            "importance": 2,
        }],
        "npc_goal_updates": [
            {"character_id": "mira", "goal_id": "n09-goal", "status": "active",
             "progress": 40, "source_event_id": "n09-actual-shared"},
            {"character_id": "ivy", "goal_id": "n09-ivy-goal", "status": "active",
             "progress": 40, "source_event_id": "n09-actual-shared"},
        ],
    })
    merge_outcome = StateTransitionService.apply_with_outcome(
        world, active, merge_delta, active.turn_index + 1,
    )
    assert merge_outcome.status == "accepted" and not merge_outcome.warnings
    merge_event_ids = newly_accepted_event_ids(active, merge_outcome.state)
    merged_f7, warnings = StateTransitionService.apply_story_thread_reconciliation(
        world, active, merge_outcome.state, merge_delta, merge_outcome.receipts,
        merge_event_ids, merge_event_ids, defer_npl_reconciliation=True,
    )
    assert not warnings
    merged_thread = next(row for row in merged_f7.story_threads
                         if row.lineage_kind == "merge" and row.state == "developing")
    mira_root = next(row for row in merged_f7.story_threads if row.id == mira_thread_id)
    assert mira_root.state == "merged"
    # The cross-record intermediate is intentionally not serializable yet.
    assert next(row for row in merged_f7.npl_program_instances
                if row.thread_id == mira_thread_id).status == "active"
    merged, _ = StateTransitionService.apply_npl_program_instance_reconciliation(
        world, active, merged_f7, (),
    )
    superseded_root = next(row for row in merged.npl_program_instances
                           if row.thread_id == mira_thread_id)
    assert superseded_root.status == "terminal"
    assert superseded_root.terminal_outcome == "superseded"
    assert WorldState.model_validate(merged.model_dump(mode="python")) == merged

    # Start a second process on the now-active merge thread, then produce a
    # real accepted causal fork so F7 splits that parent in the next F3 turn.
    merge_start_candidate = merged.model_copy(deep=True)
    merge_start_candidate.turn_index += 1
    merge_process_state, _ = StateTransitionService.apply_npl_program_instance_reconciliation(
        world, merged, merge_start_candidate, (start_observation,),
    )
    merge_process = next(row for row in merge_process_state.npl_program_instances
                         if row.thread_id == merged_thread.id)
    assert merge_process.status == "active"

    source_event_id = merged_thread.evidence_event_ids[-1]
    split_delta = StateDelta.model_validate({
        "time_advance_minutes": 0,
        "events": [
            {"id": "n09-actual-mira-branch", "summary": "Mira 的后续分支",
             "participant_character_ids": ["mira", "ivy"],
             "known_by_character_ids": ["mira", "ivy"],
             "caused_by_event_ids": [source_event_id], "importance": 2},
            {"id": "n09-actual-ivy-branch", "summary": "Ivy 的后续分支",
             "participant_character_ids": ["mira", "ivy"],
             "known_by_character_ids": ["mira", "ivy"],
             "caused_by_event_ids": [source_event_id], "importance": 2},
        ],
        "npc_goal_updates": [
            {"character_id": "mira", "goal_id": "n09-goal", "status": "active",
             "progress": 60, "source_event_id": "n09-actual-mira-branch"},
            {"character_id": "ivy", "goal_id": "n09-ivy-goal", "status": "active",
             "progress": 60, "source_event_id": "n09-actual-ivy-branch"},
        ],
    })
    split_outcome = StateTransitionService.apply_with_outcome(
        world, merge_process_state, split_delta, merge_process_state.turn_index + 1,
    )
    assert split_outcome.status == "accepted" and not split_outcome.warnings
    split_event_ids = newly_accepted_event_ids(merge_process_state, split_outcome.state)
    split_f7, warnings = StateTransitionService.apply_story_thread_reconciliation(
        world, merge_process_state, split_outcome.state, split_delta, split_outcome.receipts,
        split_event_ids, split_event_ids, defer_npl_reconciliation=True,
    )
    assert not warnings
    split_parent = next(row for row in split_f7.story_threads if row.id == merged_thread.id)
    assert split_parent.state == "split" and len(split_parent.child_thread_ids) == 2
    assert next(row for row in split_f7.npl_program_instances
                if row.thread_id == merged_thread.id).status == "active"
    split, _ = StateTransitionService.apply_npl_program_instance_reconciliation(
        world, merge_process_state, split_f7, (),
    )
    superseded_merge = next(row for row in split.npl_program_instances
                            if row.thread_id == merged_thread.id)
    assert superseded_merge.status == "terminal"
    assert superseded_merge.terminal_outcome == "superseded"
    assert WorldState.model_validate(split.model_dump(mode="python")) == split


@pytest.mark.parametrize(
    ("thread_state", "thread_outcome", "expected_status", "expected_pause", "expected_outcome"),
    [
        ("stalled", None, "paused", "thread_stalled", None),
        ("dormant", None, "paused", "thread_dormant", None),
        ("resolved", "completed", "terminal", None, "resolved"),
        ("failed", "failed", "terminal", None, "failed"),
        ("abandoned", "abandoned", "terminal", None, "abandoned"),
        ("merged", None, "terminal", None, "superseded"),
        ("split", None, "terminal", None, "superseded"),
    ],
)


def test_n09_projects_all_f7_pause_and_terminal_outcomes_without_rebinding(
    monkeypatch, thread_state, thread_outcome, expected_status, expected_pause, expected_outcome,
):
    world, previous, _, observation, thread_id, start_event_id = _seeded_waiting_case(
        include_ivy=thread_state in {"merged", "split"},
    )
    if thread_state == "split":
        previous, thread_id = _valid_split_start_state(world, previous, thread_id, start_event_id)
    candidate = previous.model_copy(deep=True)
    candidate.turn_index += 1
    started, _ = StateTransitionService.apply_npl_program_instance_reconciliation(
        world, previous, candidate, (observation,),
    )
    before, = started.npl_program_instances

    if thread_state == "merged":
        changed = _valid_merge_parent_transition(world, started, thread_id, start_event_id)
    elif thread_state == "split":
        changed = _valid_split_parent_transition(started, thread_id, start_event_id)
    else:
        changed = started.model_copy(deep=True)
        changed.turn_index += 1
        thread_index = next(i for i, row in enumerate(changed.story_threads) if row.id == thread_id)
        changed.story_threads[thread_index] = changed.story_threads[thread_index].model_copy(update={
            "state": thread_state,
            "terminal_outcome": thread_outcome,
            "updated_turn": changed.turn_index,
        })
    if thread_state in {"merged", "split"}:
        # Exercise the production F7 -> N09 transaction seam: F7 has produced
        # a valid terminal graph, but the active N09 projection must remain
        # temporarily unvalidated until N09 consumes that exact graph.
        monkeypatch.setattr(
            story_thread_service, "reconcile_persistent_story_threads",
            lambda *args, **kwargs: (tuple(changed.story_threads), ()),
        )
        monkeypatch.setattr(
            StateTransitionService, "_validate_story_thread_lineage",
            staticmethod(lambda *args, **kwargs: None),
        )
        f7_state, f7_warnings = StateTransitionService.apply_story_thread_reconciliation(
            world, started, changed, StateDelta(time_advance_minutes=0), (),
            frozenset(), frozenset(), defer_npl_reconciliation=True,
        )
        assert not f7_warnings
        f7_thread = next(row for row in f7_state.story_threads if row.id == thread_id)
        assert f7_thread.state == thread_state
        # This is an intentional in-transaction intermediate: N09 still has
        # the previous active projection. It must not escape the coordinator.
        assert f7_state.npl_program_instances[0].status == "active"
        projected, _ = StateTransitionService.apply_npl_program_instance_reconciliation(
            world, started, f7_state, (),
        )
    else:
        projected, _ = StateTransitionService.apply_npl_program_instance_reconciliation(
            world, started, changed, (),
        )
    instance, = projected.npl_program_instances

    assert instance.id == before.id
    assert instance.program_fingerprint == before.program_fingerprint
    assert instance.thread_id == before.thread_id
    assert instance.start_event_id == start_event_id
    assert instance.parent_event_ids == before.parent_event_ids
    assert instance.status == expected_status
    assert instance.pause_reason == expected_pause
    assert instance.terminal_outcome == expected_outcome
    assert instance.last_transition_event_ids == [start_event_id]
    if expected_status == "terminal":
        assert instance.wait_boundary is None
        assert instance.aftermath_event_ids == [start_event_id]
    else:
        assert instance.wait_boundary == before.wait_boundary
        assert instance.aftermath_event_ids == []


def test_n09_missing_reviewed_definition_pauses_without_discarding_pinned_identity():
    world, previous, compiled, observation, _, _ = _seeded_waiting_case()
    candidate = previous.model_copy(deep=True)
    candidate.turn_index += 1
    started, _ = StateTransitionService.apply_npl_program_instance_reconciliation(
        world, previous, candidate, (observation,),
    )
    before, = started.npl_program_instances

    world.world_bible.entities[:] = [
        entity for entity in world.world_bible.entities
        if not (entity.ref.kind == compiler.KIND and entity.ref.id == compiled.program_id)
    ]
    next_candidate = started.model_copy(deep=True)
    next_candidate.turn_index += 1
    paused, _ = StateTransitionService.apply_npl_program_instance_reconciliation(
        world, started, next_candidate, (),
    )
    instance, = paused.npl_program_instances
    assert instance.status == "paused"
    assert instance.pause_reason == "definition_missing"
    assert instance.program_fingerprint == compiled.fingerprint
    assert instance.wait_boundary == before.wait_boundary
    assert instance.thread_id == before.thread_id
    assert instance.parent_event_ids == before.parent_event_ids


def test_n09_rejects_duplicate_wait_observations_for_one_root():
    world, previous, _, observation, _, _ = _seeded_waiting_case()
    candidate = previous.model_copy(deep=True)
    candidate.turn_index += 1
    with pytest.raises(ValueError, match="duplicate composition observation"):
        StateTransitionService.apply_npl_program_instance_reconciliation(
            world, previous, candidate, (observation, observation),
        )


def test_n09_terminal_f7_goal_is_not_resurrected_by_a_true_n07_trigger():
    world, state, _, _, thread_id, _ = _seeded_waiting_case()
    terminal = state.model_copy(deep=True)
    thread_index = next(i for i, row in enumerate(terminal.story_threads) if row.id == thread_id)
    terminal.story_threads[thread_index] = terminal.story_threads[thread_index].model_copy(update={
        "state": "resolved",
        "terminal_outcome": "completed",
    })
    plans = compiler.activation_plans(world)
    assert plans
    assert lifecycle.filter_started_activations(world, terminal, plans) == ()


def _accepted_terminal_n09_state():
    world, previous, _, observation, thread_id, _ = _seeded_waiting_case()
    candidate = previous.model_copy(deep=True)
    candidate.turn_index += 1
    started, _ = StateTransitionService.apply_npl_program_instance_reconciliation(
        world, previous, candidate, (observation,),
    )
    terminal_candidate = started.model_copy(deep=True)
    terminal_candidate.turn_index += 1
    thread_index = next(
        i for i, row in enumerate(terminal_candidate.story_threads) if row.id == thread_id
    )
    terminal_candidate.story_threads[thread_index] = (
        terminal_candidate.story_threads[thread_index].model_copy(update={
            "state": "resolved",
            "terminal_outcome": "completed",
            "updated_turn": terminal_candidate.turn_index,
        })
    )
    terminal, _ = StateTransitionService.apply_npl_program_instance_reconciliation(
        world, started, terminal_candidate, (),
    )
    return terminal


def test_n09_saved_terminal_outcome_must_match_canonical_f7_state():
    raw = _accepted_terminal_n09_state().model_dump(mode="json")
    raw["npl_program_instances"][0]["terminal_outcome"] = "failed"
    with pytest.raises(ValueError, match="NPL terminal outcome must match canonical F7 thread state"):
        WorldState.model_validate(raw)


def test_n09_saved_terminal_aftermath_must_match_exact_f7_progress_evidence():
    raw = _accepted_terminal_n09_state().model_dump(mode="json")
    instance = raw["npl_program_instances"][0]
    thread = next(row for row in raw["story_threads"] if row["id"] == instance["thread_id"])
    # A retained but non-current historical reference is valid F7 evidence, but
    # it cannot replace the exact progress event that ended this process.
    thread["evidence_event_ids"].append("n09-extra-aftermath")
    instance["aftermath_event_ids"] = ["n09-extra-aftermath"]
    with pytest.raises(ValueError, match="NPL terminal aftermath must match exact F7 progress evidence"):
        WorldState.model_validate(raw)

def _configure_two_turn_n09_api(monkeypatch, first_turn_index, first_delta, terminal_delta):
    fake, _ = configure_api(monkeypatch, first_delta)

    async def complete(messages, **kwargs):
        turn_index = json.loads(messages[2]["content"].split("\n", 1)[1])["turn_index"]
        delta = first_delta if turn_index == first_turn_index else terminal_delta
        return ModelResult(
            content=json.dumps({
                "turn": NEUTRAL.model_dump(mode="json"),
                "state_delta": delta,
            }),
            model=fake.model,
            usage={"prompt_tokens": 20, "completion_tokens": 10},
        )

    monkeypatch.setattr(fake, "complete", complete)
    return fake


def _n09_complete_goal_delta():
    return {
        "time_advance_minutes": 0,
        "events": [{
            "id": "n09-goal-completed",
            "summary": "米拉完成了已登记的调查目标",
            "participant_character_ids": ["mira"],
            "known_by_character_ids": ["mira", "hero"],
            "importance": 3,
        }],
        "npc_goal_updates": [{
            "character_id": "mira",
            "goal_id": "n09-goal",
            "status": "completed",
            "progress": 100,
            "source_event_id": "n09-goal-completed",
        }],
    }


def test_n09_real_resolved_goal_flows_through_saved_and_ephemeral_coordinator(
    offline, monkeypatch,
):
    from app.repositories.sessions import get_session

    world, initial, _, _, thread_id, _ = _seeded_waiting_case()
    sid, world, initial = _review_and_seed(offline, monkeypatch, world, initial)
    first_delta = _actor_payload()
    terminal_delta = _n09_complete_goal_delta()
    _configure_two_turn_n09_api(monkeypatch, initial.turn_index, first_delta, terminal_delta)

    ephemeral_start = ok(offline.post("/api/game/turn", json={
        "world": world.model_dump(mode="json"),
        "world_state": initial.model_dump(mode="json"),
        "player_action": "我想与在场同伴谈谈近况",
    }))
    saved_start = ok(offline.post(f"/api/sessions/{sid}/turns", json={
        "player_action": "我想与在场同伴谈谈近况", "request_id": "n09-resolved-start",
    }))
    assert ephemeral_start["world_state"] == saved_start["world_state"]
    started = WorldState.model_validate(saved_start["world_state"])
    active = next(row for row in started.npl_program_instances if row.thread_id == thread_id)
    assert active.status == "active"

    ephemeral_terminal = ok(offline.post("/api/game/turn", json={
        "world": world.model_dump(mode="json"),
        "world_state": ephemeral_start["world_state"],
        "player_action": "继续调查",
    }))
    saved_terminal = ok(offline.post(f"/api/sessions/{sid}/turns", json={
        "player_action": "继续调查", "request_id": "n09-resolved-terminal",
    }))
    assert ephemeral_terminal["world_state"] == saved_terminal["world_state"]

    final = WorldState.model_validate(saved_terminal["world_state"])
    thread = next(row for row in final.story_threads if row.id == thread_id)
    instance = next(row for row in final.npl_program_instances if row.thread_id == thread_id)
    assert thread.state == "resolved"
    assert instance.status == "terminal"
    assert instance.terminal_outcome == "resolved"
    assert instance.wait_boundary is None
    # F3 canonicalizes authored event aliases to turn-scoped accepted IDs.
    # F7's last_progress_event_id is selected from accepted goal evidence;
    # N09 aftermath must reference that exact canonical event, not the raw
    # model-proposed alias.
    accepted_completion_events = [
        event for event in final.events
        if event.id == "turn-6-n09-goal-completed"
        and event.turn_index == final.turn_index
        and event.summary == "米拉完成了已登记的调查目标"
    ]
    assert len(accepted_completion_events) == 1
    accepted_completion = accepted_completion_events[0]
    assert thread.last_progress_event_id == accepted_completion.id
    assert instance.last_transition_event_ids == [accepted_completion.id]
    assert instance.aftermath_event_ids == [accepted_completion.id]
    assert WorldState.model_validate(final.model_dump(mode="python")) == final
    assert get_session(sid)["world_state"] == final


def test_n09_failure_after_real_f7_resolution_rolls_back_saved_and_ephemeral_turns(
    offline, monkeypatch,
):
    from app.repositories.sessions import get_session

    world, initial, _, _, thread_id, _ = _seeded_waiting_case()
    sid, world, initial = _review_and_seed(offline, monkeypatch, world, initial)
    first_delta = _actor_payload()
    terminal_delta = _n09_complete_goal_delta()
    _configure_two_turn_n09_api(monkeypatch, initial.turn_index, first_delta, terminal_delta)

    ephemeral_start = ok(offline.post("/api/game/turn", json={
        "world": world.model_dump(mode="json"),
        "world_state": initial.model_dump(mode="json"),
        "player_action": "我想与在场同伴谈谈近况",
    }))
    saved_start = ok(offline.post(f"/api/sessions/{sid}/turns", json={
        "player_action": "我想与在场同伴谈谈近况", "request_id": "n09-rollback-start",
    }))
    assert ephemeral_start["world_state"] == saved_start["world_state"]

    before = get_session(sid)
    before_state = before["world_state"].model_dump(mode="json")
    before_history = list(before["history"])
    before_turn_count = before["turn_count"]
    before_runtime = before["runtime_metadata"]
    before_generation = before["database_generation"]
    before_thread = next(row for row in before["world_state"].story_threads if row.id == thread_id)
    before_process = next(row for row in before["world_state"].npl_program_instances
                          if row.thread_id == thread_id)
    assert before_thread.state == "developing" and before_process.status == "active"

    original_f7 = StateTransitionService.apply_story_thread_reconciliation
    f7_candidates = []

    def capture_f7_candidate(*args, **kwargs):
        candidate, warnings = original_f7(*args, **kwargs)
        f7_candidates.append(candidate)
        return candidate, warnings

    def reject_n09(*args, **kwargs):
        raise ValueError("injected N09 lifecycle validation failure")

    monkeypatch.setattr(
        StateTransitionService, "apply_story_thread_reconciliation",
        staticmethod(capture_f7_candidate),
    )
    monkeypatch.setattr(
        StateTransitionService, "apply_npl_program_instance_reconciliation",
        staticmethod(reject_n09),
    )

    ephemeral_rejected = offline.post("/api/game/turn", json={
        "world": world.model_dump(mode="json"),
        "world_state": ephemeral_start["world_state"],
        "player_action": "继续调查",
    })
    assert ephemeral_rejected.status_code == 409

    saved_rejected = offline.post(f"/api/sessions/{sid}/turns", json={
        "player_action": "继续调查", "request_id": "n09-rollback-terminal",
    })
    assert saved_rejected.status_code == 409
    assert len(f7_candidates) == 2
    for candidate in f7_candidates:
        thread = next(row for row in candidate.story_threads if row.id == thread_id)
        assert thread.state == "resolved"

    after = get_session(sid)
    assert after["world_state"].model_dump(mode="json") == before_state
    assert after["history"] == before_history
    assert after["turn_count"] == before_turn_count
    assert after["runtime_metadata"] == before_runtime
    assert after["database_generation"] == before_generation
    retained_thread = next(row for row in after["world_state"].story_threads if row.id == thread_id)
    retained_process = next(row for row in after["world_state"].npl_program_instances
                            if row.thread_id == thread_id)
    assert retained_thread.state == "developing"
    assert retained_process.status == "active"

def test_v18_n10_save_preserves_process_but_drops_untrusted_n11_relation_extension():
    world, state, _, _, _, _ = _seeded_waiting_case()
    raw = state.model_dump(mode="json")
    raw["schema_version"] = 18
    raw["npl_event_relations"] = [{"id": "untrusted-v18-extra"}]
    migrated, changed = migrate_world_state(world, raw)
    assert changed
    assert migrated.schema_version == CURRENT_WORLD_STATE_SCHEMA_VERSION
    assert migrated.npl_program_instances == state.npl_program_instances
    assert migrated.npl_event_relations == []
