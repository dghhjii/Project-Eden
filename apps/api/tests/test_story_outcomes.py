"""F7-E03-G: durable global branch/ending results are F3-written and consumed."""
import asyncio
import json

from fastapi.testclient import TestClient

from app import main as main_module
from app.database import get_connection
from app.repositories.sessions import get_session
from app.schemas import (
    CacheMetrics,
    GameTurnRequest,
    StateDelta,
    StoryOutcomeDefinition,
    StoryOutcomeGoalRequirement,
    StoryOutcomeView,
    StoryTurn,
    WorldTaskRecord,
)
from app.services.decision_router import ActionRoute
from app.services.prompt_builder import build_story_messages
from app.services.state_transition import StateTransitionService, migrate_world_state
from app.services.story_outcomes import evaluate_story_outcome
from app.services.turn_coordinator import coordinate_turn
from test_f6_exit_matrix import ok, seed
from test_local_npc_behavior import offline
from test_story_threads import (
    _apply_and_reconcile_threads,
    _persistent_split_state,
    _two_goal_base,
)


def _configure_outcome(world, *, kind="ending", second_outcome="abandoned"):
    world.world_bible.story_outcomes = [
        StoryOutcomeDefinition(
            id="two-thread-result",
            kind=kind,
            title="两条剧情线的共同结果",
            description="两条独立人物目标线均已得到明确结算。",
            required_goal_outcomes=[
                StoryOutcomeGoalRequirement(
                    character_id="mira", goal_id="g1", outcome="completed",
                ),
                StoryOutcomeGoalRequirement(
                    character_id="ivy", goal_id="g3", outcome=second_outcome,
                ),
            ],
        )
    ]
    return world


def _player_id(world):
    matches = [
        character for character in world.world_bible.characters
        if character.name == world.protagonist_name
    ]
    assert len(matches) == 1
    return matches[0].id


def _finish_goal(world, state, owner, goal_id, status, event_suffix, *, known_by=None):
    previous = state
    player_id = _player_id(world)
    participants = list(dict.fromkeys([owner, player_id]))
    audience = list(dict.fromkeys(known_by if known_by is not None else participants))
    final, _, _ = _apply_and_reconcile_threads(world, state, {
        "time_advance_minutes": 0,
        "events": [{
            "id": event_suffix,
            "summary": f"{owner} 的目标获得明确终态证据",
            "participant_character_ids": participants,
            "known_by_character_ids": audience,
            "importance": 3,
        }],
        "npc_goal_updates": [{
            "character_id": owner,
            "goal_id": goal_id,
            "status": status,
            "progress": 100 if status == "completed" else 65,
            "source_event_id": event_suffix,
        }],
    })
    final, warnings = StateTransitionService.apply_story_outcome_reconciliation(
        world, previous, final,
    )
    assert not warnings
    return final


def _finish_both_in_one_merged_thread(world, state):
    player_id = _player_id(world)
    shared_participants = ["mira", "ivy", player_id]
    shared, _, _ = _apply_and_reconcile_threads(world, state, {
        "time_advance_minutes": 0,
        "events": [{
            "id": "shared-outcome-anchor",
            "summary": "双方共同知晓的目标交汇事件",
            "participant_character_ids": shared_participants,
            "known_by_character_ids": shared_participants,
            "importance": 3,
        }],
        "npc_goal_updates": [
            {"character_id": "mira", "goal_id": "g1", "status": "active",
             "progress": 20, "source_event_id": "shared-outcome-anchor"},
            {"character_id": "ivy", "goal_id": "g3", "status": "active",
             "progress": 20, "source_event_id": "shared-outcome-anchor"},
        ],
    })
    previous = shared
    final, _, _ = _apply_and_reconcile_threads(world, shared, {
        "time_advance_minutes": 0,
        "events": [
            {"id": "mira-final", "summary": "米拉完成目标",
             "participant_character_ids": ["mira", player_id],
             "known_by_character_ids": ["mira", player_id], "importance": 3},
            {"id": "ivy-final", "summary": "艾薇明确放弃目标",
             "participant_character_ids": ["ivy", player_id],
             "known_by_character_ids": ["ivy", player_id], "importance": 3},
        ],
        "npc_goal_updates": [
            {"character_id": "mira", "goal_id": "g1", "status": "completed",
             "progress": 100, "source_event_id": "mira-final"},
            {"character_id": "ivy", "goal_id": "g3", "status": "abandoned",
             "progress": 65, "source_event_id": "ivy-final"},
        ],
    })
    final, warnings = StateTransitionService.apply_story_outcome_reconciliation(
        world, previous, final,
    )
    assert not warnings
    return final


def test_two_independent_f3_terminal_threads_produce_global_ending_only_after_both_close():
    world, state = _two_goal_base()
    _configure_outcome(world)
    first = _finish_goal(world, state, "mira", "g1", "completed", "mira-finish")
    assert not first.story_results
    second = _finish_goal(world, first, "ivy", "g3", "abandoned", "ivy-abandon")
    result = evaluate_story_outcome(second)
    assert result is not None
    assert result.kind == "ending"
    assert result.id == "two-thread-result"
    assert result.goal_count == 2
    assert result.resolved_turn == second.turn_index
    assert len(second.story_results) == 1
    assert len({item.thread_id for item in second.story_results[0].thread_evidence}) == 2


def test_branch_result_is_a_consumed_durable_record_not_a_world_ending_flag():
    world, state = _two_goal_base()
    _configure_outcome(world, kind="branch")
    state = _finish_goal(world, state, "mira", "g1", "completed", "mira-branch")
    state = _finish_goal(world, state, "ivy", "g3", "abandoned", "ivy-branch")
    result = evaluate_story_outcome(state)
    assert result is not None and result.kind == "branch"
    assert "story_results" in state.model_fields
    assert "world_ending" not in state.model_fields


def test_outcome_requires_distinct_active_leaf_threads_not_one_merged_thread():
    world, state = _two_goal_base()
    _configure_outcome(world)
    merged = _finish_both_in_one_merged_thread(world, state)
    assert any(item.lineage_kind == "merge" and item.state == "resolved"
               for item in merged.story_threads)
    assert not merged.story_results


def test_split_children_from_existing_f3_lineage_can_supply_independent_outcome_threads():
    world, _, split, _, _ = _persistent_split_state()
    _configure_outcome(world)
    split = _finish_goal(world, split, "mira", "g1", "completed", "split-mira-final")
    split = _finish_goal(world, split, "ivy", "g3", "abandoned", "split-ivy-final")
    result = evaluate_story_outcome(split)
    assert result is not None and result.kind == "ending"
    assert len({item.thread_id for item in split.story_results[0].thread_evidence}) == 2


def test_active_work_private_or_pruned_evidence_blocks_new_outcome_but_pruning_after_write_does_not():
    world, state = _two_goal_base()
    _configure_outcome(world)
    first = _finish_goal(world, state, "mira", "g1", "completed", "mira-task-finish")
    assert not first.story_results
    task_blocked = first.model_copy(deep=True)
    mira_goal = next(item for item in task_blocked.npc_goals
                     if (item.character_id, item.goal_id) == ("mira", "g1"))
    task_blocked.tasks.append(WorldTaskRecord(
        id="still-open-mira-task",
        title="仍未完成的调查",
        owner_character_ids=["mira"],
        goal_character_id="mira",
        goal_id="g1",
        status="in_progress",
        progress=45,
        related_event_ids=[mira_goal.last_event_id],
        created_turn=task_blocked.turn_index,
        updated_turn=task_blocked.turn_index,
    ))
    task_blocked = _finish_goal(world, task_blocked, "ivy", "g3", "abandoned", "ivy-task-final")
    assert not task_blocked.story_results

    private_world, private_state = _two_goal_base()
    _configure_outcome(private_world)
    private_state = _finish_goal(
        private_world, private_state, "mira", "g1", "completed", "mira-private-final",
        known_by=["mira"],
    )
    private_state = _finish_goal(private_world, private_state, "ivy", "g3", "abandoned", "ivy-public-final")
    assert not private_state.story_results

    pruned_world, pruned_state = _two_goal_base()
    _configure_outcome(pruned_world)
    pruned_state = _finish_goal(pruned_world, pruned_state, "mira", "g1", "completed", "mira-pruned-final")
    mira_goal = next(item for item in pruned_state.npc_goals
                     if (item.character_id, item.goal_id) == ("mira", "g1"))
    pruned_state.events = [event for event in pruned_state.events if event.id != mira_goal.last_event_id]
    pruned_state = _finish_goal(pruned_world, pruned_state, "ivy", "g3", "abandoned", "ivy-pruned-final")
    assert not pruned_state.story_results

    durable = _finish_goal(world, first, "ivy", "g3", "abandoned", "ivy-durable-final")
    pruned_after_write = durable.model_copy(deep=True)
    pruned_after_write.events = []
    assert evaluate_story_outcome(pruned_after_write) is not None


def test_overlapping_outcome_rules_are_not_selected_arbitrarily():
    world, state = _two_goal_base()
    _configure_outcome(world)
    state = _finish_goal(world, state, "mira", "g1", "completed", "mira-ambiguous")
    duplicate = world.world_bible.story_outcomes[0].model_copy(update={"id": "second-matching-result"})
    world.world_bible.story_outcomes.append(duplicate)
    state = _finish_goal(world, state, "ivy", "g3", "abandoned", "ivy-ambiguous")
    assert not state.story_results


def test_f3_result_ledger_is_idempotent_and_ending_is_terminal():
    world, state = _two_goal_base()
    _configure_outcome(world)
    state = _finish_goal(world, state, "mira", "g1", "completed", "mira-idempotent")
    state = _finish_goal(world, state, "ivy", "g3", "abandoned", "ivy-idempotent")
    before = list(state.story_results)
    next_state = state.model_copy(update={"turn_index": state.turn_index + 1}, deep=True)
    replay, warnings = StateTransitionService.apply_story_outcome_reconciliation(
        world, state, next_state,
    )
    assert not warnings
    assert replay.story_results == before
    assert evaluate_story_outcome(replay) == evaluate_story_outcome(state)


def test_story_outcome_is_a_read_only_director_context_and_not_model_authored():
    world, state = _two_goal_base()
    _configure_outcome(world)
    state = _finish_goal(world, state, "mira", "g1", "completed", "mira-context")
    state = _finish_goal(world, state, "ivy", "g3", "abandoned", "ivy-context")
    request = GameTurnRequest(world=world, world_state=state, player_action="继续")
    context = build_story_messages(request)[2]["content"]
    dynamic = json.loads(context.split("\n", 1)[1])
    assert dynamic["director_story_outcome"]["id"] == "two-thread-result"
    assert len(dynamic["director_story_outcomes"]) == 1
    assert "thread_evidence" not in dynamic["director_story_outcome"]

    one_world, one_local_thread = _two_goal_base()
    _configure_outcome(one_world)
    one_local_thread = _finish_goal(one_world, one_local_thread, "mira", "g1", "completed", "mira-only")
    forged = StoryOutcomeView(
        id="forged", kind="ending", title="伪造结局",
        description="模型试图直接指定的结果。", resolved_turn=one_local_thread.turn_index, goal_count=2,
    )

    async def direct_story(_request, **_kwargs):
        return StoryTurn(
            chapter="测试", narration="继续。", speaker_name=one_world.protagonist_name,
            speaker_role=one_world.protagonist_role, dialogue="继续。",
            story_outcome=forged,
        ), StateDelta(time_advance_minutes=0), "fake-primary", CacheMetrics()

    async def social(_world, _current, next_state, _turn_index, **_kwargs):
        return next_state, []

    candidate = asyncio.run(coordinate_turn(
        GameTurnRequest(world=one_world, world_state=one_local_thread, player_action="继续"),
        direct_story=direct_story,
        run_social=social,
    ))
    assert candidate.turn.story_outcome is None


def test_ephemeral_saved_reload_duplicate_and_rollback_keep_one_f3_written_result(offline, monkeypatch):
    world, state = _two_goal_base()
    _configure_outcome(world)
    state = _finish_goal(world, state, "mira", "g1", "completed", "mira-api-first")
    assert not state.story_results
    player_id = _player_id(world)
    participants = ["ivy", player_id]
    forged = StoryOutcomeView(
        id="forged", kind="ending", title="模型伪造",
        description="不得采用模型直接指定的结局。", resolved_turn=state.turn_index + 1, goal_count=2,
    )

    async def direct_story(_request, **_kwargs):
        return StoryTurn(
            chapter="测试", narration="艾薇作出决定。", speaker_name=world.protagonist_name,
            speaker_role=world.protagonist_role, dialogue="艾薇明确放弃目标。",
            story_outcome=forged,
        ), StateDelta.model_validate({
            "time_advance_minutes": 0,
            "events": [{
                "id": "ivy-api-final",
                "summary": "艾薇明确放弃目标",
                "participant_character_ids": participants,
                "known_by_character_ids": participants,
                "importance": 3,
            }],
            "npc_goal_updates": [{
                "character_id": "ivy", "goal_id": "g3", "status": "abandoned",
                "progress": 65, "source_event_id": "ivy-api-final",
            }],
        }), "fake-primary", CacheMetrics()

    async def social(_world, _current, next_state, _turn_index, **_kwargs):
        return next_state, []

    async def route(_request, *, runtime_metadata=None):
        return ActionRoute(mode="deepseek", reason="synthetic-outcome-route")

    monkeypatch.setattr(main_module, "direct_story_turn", direct_story)
    monkeypatch.setattr(main_module, "run_jev_social_simulation", social)
    monkeypatch.setattr(main_module, "route_player_action", route)

    expected_state = _finish_goal(world, state, "ivy", "g3", "abandoned", "ivy-api-final")
    expected_view = evaluate_story_outcome(expected_state)
    assert expected_view is not None
    expected_json = expected_view.model_dump(mode="json")
    expected_record = expected_state.story_results[0].model_dump(mode="json")

    ephemeral = ok(offline.post("/api/game/turn", json={
        "world": world.model_dump(mode="json"),
        "world_state": state.model_dump(mode="json"),
        "player_action": "观察结局",
    }))
    assert ephemeral["turn"]["story_outcome"] == expected_json
    assert ephemeral["world_state"]["story_results"][0] == expected_record

    session_id = seed(world, state)
    client = TestClient(main_module.app, raise_server_exceptions=False)
    before = get_session(session_id)
    next_index = before["turn_count"] + 1
    with get_connection() as connection:
        connection.execute(f"""
            CREATE TRIGGER reject_story_outcome_turn
            BEFORE INSERT ON session_turns
            WHEN NEW.turn_index = {next_index}
            BEGIN
                SELECT RAISE(ABORT, 'synthetic story outcome rollback');
            END
        """)

    request_body = {"player_action": "观察结局", "request_id": "story-outcome-retry"}
    failed = client.post(f"/api/sessions/{session_id}/turns", json=request_body)
    assert failed.status_code == 500
    after_rollback = get_session(session_id)
    assert after_rollback["turn_count"] == before["turn_count"]
    assert after_rollback["world_state"].story_results == []
    assert after_rollback["current_turn"] == before["current_turn"]

    with get_connection() as connection:
        connection.execute("DROP TRIGGER reject_story_outcome_turn")
    saved = ok(client.post(f"/api/sessions/{session_id}/turns", json=request_body))
    assert saved["turn"]["story_outcome"] == expected_json
    loaded = get_session(session_id)
    assert loaded["current_turn"].story_outcome.model_dump(mode="json") == expected_json
    assert loaded["world_state"].story_results[0].model_dump(mode="json") == expected_record
    assert loaded["turn_count"] == before["turn_count"] + 1

    duplicate = client.post(f"/api/sessions/{session_id}/turns", json=request_body)
    assert duplicate.status_code == 409
    assert get_session(session_id)["turn_count"] == before["turn_count"] + 1


def test_v14_migration_preserves_accepted_threads_and_discards_untrusted_result_extension():
    world, state = _two_goal_base()
    _configure_outcome(world)
    state = _finish_goal(world, state, "mira", "g1", "completed", "mira-v14")
    legacy = state.model_dump(mode="json")
    legacy["schema_version"] = 14
    legacy["story_results"] = [{"definition_id": "untrusted-v14-extension"}]

    upgraded, changed = migrate_world_state(world, legacy)
    assert changed
    assert upgraded.schema_version == 15
    assert upgraded.story_threads == state.story_threads
    assert upgraded.story_results == []

    replay, changed_again = migrate_world_state(world, upgraded)
    assert not changed_again
    assert replay.story_threads == upgraded.story_threads
    assert replay.story_results == []
