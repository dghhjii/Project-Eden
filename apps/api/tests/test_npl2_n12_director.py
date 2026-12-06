from types import SimpleNamespace

from app.domain.actions import (
    ExternalPairPayload, OpportunityOpenPayload, ResourceGrantPayload,
)
from app.schemas import (
    GameTurnRequest, StateDelta, StoryTurn, NplEventRelationRecord, NplProgramInstanceRecord,
    NplProgramWaitBoundaryRecord, RelationshipRecord, StoryThreadGoalRef, WorldState,
)
from app.repositories.sessions import _request_hash
from app.services.director_opportunities import ranked_opportunity_candidates, select_opportunity
from app.services.state_transition import StateTransitionService, migrate_world_state
from app.services.narrative_consistency import AcceptedNarrativeContext, reconcile_director_opening
from test_director_opportunities import configure as configure_opportunity, prepare as prepare_director_world
from test_local_npc_behavior import offline
from test_source_claim_integrity import fixture as source_fixture
from app.services.director_policy import (
    CATEGORIES, DIRECTOR_COOLDOWN_MINUTES, FAMILIES, STRATEGIES,
    derive_director_direction, director_cooldown_active, director_policy_context,
    local_director_choice_allowed, order_director_candidates, record_director_intervention,
)


DIGEST = "a" * 64


def candidate(kind, identifier):
    payload = {
        "opportunity": OpportunityOpenPayload(opportunity_id=identifier, base_digest=DIGEST),
        "grant": ResourceGrantPayload(grant_id=identifier, base_digest=DIGEST, config_digest=DIGEST),
        "pair": ExternalPairPayload(
            grant_id=identifier, opportunity_id="slot", base_digest=DIGEST,
            config_digest=DIGEST, mechanism_digest=DIGEST,
        ),
    }[kind]
    return SimpleNamespace(payload=payload)


def test_n12_taxonomy_and_observe_are_explicit():
    state = WorldState()
    policy = director_policy_context(state)
    assert tuple(policy["available_strategies"]) == STRATEGIES
    assert tuple(policy["intervention_categories"]) == CATEGORIES
    assert tuple(policy["evidence_families"]) == FAMILIES
    assert policy["strategy"] == "observe"
    assert policy["evidence_family"] is None
    assert policy["category"] is None
    assert policy["cooldown_active"] is False
    styles = [director_policy_context(state, style=style)["style_guidance"]
              for style in ("natural_simulation", "daily_life", "balanced", "epic", "high_pressure")]
    assert len(set(styles)) == 5


def test_n12_six_strategy_directions_use_typed_evidence_only():
    state = WorldState()
    assert derive_director_direction(state) == (None, "observe", None)

    pair = candidate("pair", "pair1")
    assert derive_director_direction(state, candidates=(pair,)) == (
        "competition", "raise_pressure", "threat"
    )

    opening = candidate("opportunity", "open1")
    assert derive_director_direction(state, candidates=(opening,)) == (
        "opportunity", "alleviate", "opportunity"
    )

    grant = candidate("grant", "grant1")
    assert derive_director_direction(state, candidates=(grant,)) == (
        "opportunity", "alleviate", "recovery"
    )

    # Malformed duck-typed values are not accepted as N11/N10 evidence.
    state.npl_event_relations = [SimpleNamespace(kind="merge")]
    assert derive_director_direction(state) == (None, "observe", None)

    state.npl_event_relations = [NplEventRelationRecord(
        id="relation-1", thread_id="thread-1",
        goal=StoryThreadGoalRef(character_id="mira", goal_id="g1"),
        kind="reinforce", source_event_id="source-1", target_event_id="target-1",
        progress_before=20, progress_after=30, status_before="active",
        status_after="active", created_turn=2,
    )]
    assert derive_director_direction(state) == ("revelation", "foreshadow", "discovery")

    state.npl_event_relations = []
    state.npl_program_instances = [SimpleNamespace(status="active", wait_boundary=object())]
    assert derive_director_direction(state) == (None, "observe", None)
    wait = NplProgramWaitBoundaryRecord(
        root_program_id="root", program_id="program", fingerprint=DIGEST,
        node_id="delay-node", child_id="child", kind="delay", due_minute=10,
        remaining_iterations=0, trial_iterations=0, committed_iterations=0,
    )
    state.npl_program_instances = [NplProgramInstanceRecord(
        id="instance-1", program_id="program", program_fingerprint=DIGEST,
        thread_id="thread-1",
        thread_goal=StoryThreadGoalRef(character_id="mira", goal_id="g1"),
        status="active", start_event_id="start-1", parent_event_ids=["start-1"],
        remaining_effect_budget=4, created_turn=1, updated_turn=1,
        wait_boundary=wait,
    )]
    assert derive_director_direction(state) == ("foreshadow", "foreshadow", "discovery")

    state.npl_program_instances = []
    state.events = [SimpleNamespace(source_action_id="turn-3-rule-decline_opportunity_slot")]
    assert derive_director_direction(state) == ("decline", "advance_existing_story", "turning_point")

    from app.services.story_patterns import GoalExecutionObstruction
    obstruction = GoalExecutionObstruction(
        kind="goal_execution_obstruction", turn_index=5, event_id="e2", anchor_event_id="e1",
        actor_id="mira", goal_key=("mira", "g1"), plan_id="p1", step_id="s1",
        task_id="t1", unchanged_progress=20,
    )
    assert derive_director_direction(state, patterns=(obstruction,)) == (
        "obstruction", "raise_pressure", "threat"
    )

    state.events = []
    state.npc_goals = [SimpleNamespace(character_id="mira", goal_id="g1", status="completed")]
    assert derive_director_direction(state) == (None, "resolve", "turning_point")

    state.npc_goals = [SimpleNamespace(character_id="mira", goal_id="g1", status="active")]
    assert derive_director_direction(state) == (None, "advance_existing_story", "turning_point")
    state.relationships = [RelationshipRecord(
        character_id="mira", score=35, label="信任", last_updated_turn=4,
    )]
    assert derive_director_direction(state) == (
        None, "advance_existing_story", "relationship"
    )


def test_n12_styles_change_order_but_not_eligibility():
    candidates = (candidate("opportunity", "o1"), candidate("grant", "g1"), candidate("pair", "p1"))
    assert order_director_candidates("balanced", candidates) == (candidates[0], candidates[2], candidates[1])
    assert order_director_candidates("daily_life", candidates) == (candidates[1], candidates[0], candidates[2])
    assert order_director_candidates("epic", candidates) == (candidates[2], candidates[1], candidates[0])
    assert order_director_candidates("high_pressure", candidates) == (candidates[2], candidates[0], candidates[1])
    assert not local_director_choice_allowed("natural_simulation", (), (candidates[0],))
    assert local_director_choice_allowed("natural_simulation", (), (candidates[2],))
    assert not local_director_choice_allowed("high_pressure", (), (candidates[0],))
    assert local_director_choice_allowed("high_pressure", (), (candidates[2],))
    assert local_director_choice_allowed("balanced", (), candidates)


def test_n12_cooldown_is_game_time_based_and_natural_turns_do_not_consume_it():
    state = WorldState(turn_index=5, day_index=2, minute_of_day=100)
    assert not director_cooldown_active(state)
    record_director_intervention(state)
    assert state.director_last_intervention_turn == 5
    assert state.director_last_intervention_minute == 1540
    assert state.director_cooldown_until_minute == 1540 + DIRECTOR_COOLDOWN_MINUTES
    assert director_cooldown_active(state)

    natural = state.model_copy(deep=True)
    natural.turn_index += 1
    natural.minute_of_day += 1
    assert director_cooldown_active(natural)

    expired = natural.model_copy(update={"minute_of_day": 161}, deep=True)
    assert not director_cooldown_active(expired)


def test_n12_v19_unknown_cooldown_fields_are_not_promoted():
    legacy = WorldState().model_dump(mode="json")
    legacy["schema_version"] = 19
    legacy["director_last_intervention_minute"] = 123
    legacy["director_last_intervention_turn"] = 4
    legacy["director_cooldown_until_minute"] = 183
    migrated = WorldState.model_validate(legacy)
    assert migrated.director_last_intervention_minute == 0
    assert migrated.director_last_intervention_turn == 0
    assert migrated.director_cooldown_until_minute == 0


def test_n12_actual_f3_receipt_starts_cooldown_and_blocks_repeat_intervention():
    world, previous, _ = prepare_director_world()
    configure_opportunity(world)
    final = previous.model_copy(deep=True)
    final.turn_index = previous.turn_index + 1
    proposal = select_opportunity(world, previous, final, (), frozenset())
    assert proposal is not None

    accepted, event = StateTransitionService.apply_director_opportunity(world, final, proposal)
    assert event is not None
    assert accepted.director_last_intervention_turn == accepted.turn_index
    assert accepted.director_last_intervention_minute == (
        (accepted.day_index - 1) * 1440 + accepted.minute_of_day
    )
    assert director_cooldown_active(accepted)

    # Reconciliation must rebuild the same F3-owned cooldown metadata before
    # comparing the complete accepted state; otherwise it suppresses the
    # player's existing claim choice despite a valid opening receipt.
    context = AcceptedNarrativeContext(
        world=world,
        current_state=previous,
        proposed_delta=StateDelta(),
        accepted_state=accepted,
        accepted_proposal_event_ids=frozenset(),
        proposal_receipts=(),
    )
    turn = StoryTurn(
        chapter="测试", narration="", speaker_name="主角",
        speaker_role="玩家", dialogue="", choices=[],
    )
    reconciled, denied = reconcile_director_opening(
        turn, context, final, "slot", event.model_dump_json(),
    )
    assert denied == frozenset()
    assert event.summary in reconciled.narration

    assert ranked_opportunity_candidates(
        world, previous, accepted, (), frozenset(),
    ) == ()
    unchanged, rejected = StateTransitionService.apply_director_opportunity(
        world, accepted, proposal,
    )
    assert unchanged == accepted
    assert rejected is None


def test_n12_style_is_part_of_saved_turn_idempotency_and_api_input():
    world, state, _ = prepare_director_world()
    balanced = GameTurnRequest(world=world, world_state=state, player_action="继续")
    daily = GameTurnRequest(world=world, world_state=state, player_action="继续",
                            director_style="daily_life")
    assert balanced.director_style == "balanced"
    assert daily.director_style == "daily_life"
    assert _request_hash("继续") == _request_hash("继续", director_style="balanced")
    assert _request_hash("继续") != _request_hash("继续", director_style="daily_life")


def test_n12_v19_migration_drops_untrusted_cooldown_extension():
    world, _ = source_fixture()
    legacy = WorldState().model_dump(mode="json")
    legacy["schema_version"] = 19
    legacy["director_last_intervention_minute"] = 1200
    legacy["director_last_intervention_turn"] = 8
    legacy["director_cooldown_until_minute"] = 1260
    migrated, changed = migrate_world_state(world, legacy)
    assert changed
    assert migrated.schema_version == 20
    assert migrated.director_last_intervention_minute == 0
    assert migrated.director_last_intervention_turn == 0
    assert migrated.director_cooldown_until_minute == 0


def test_n12_competition_family_uses_the_existing_capacity_one_definition():
    from test_director_competition import setup as setup_competition
    world, previous = setup_competition()
    final = previous.model_copy(deep=True)
    final.turn_index = previous.turn_index + 1
    candidates = ranked_opportunity_candidates(
        world, previous, final, (), frozenset(),
    )
    assert candidates
    family, strategy, category = derive_director_direction(
        previous, candidates=candidates, world=world,
    )
    assert (family, strategy, category) == ("competition", "raise_pressure", "threat")
    assert local_director_choice_allowed(
        "natural_simulation", (), candidates, world,
    )


def test_n12_style_is_accepted_by_saved_and_ephemeral_http_consumers(offline, monkeypatch):
    from test_director_opportunities import configure_api
    from test_f6_exit_matrix import ok, seed

    world, initial, payload = prepare_director_world()
    configure_api(monkeypatch, payload)
    session_id = seed(world, initial)
    ephemeral = ok(offline.post("/api/game/turn", json={
        "world": world.model_dump(mode="json"),
        "world_state": initial.model_dump(mode="json"),
        "player_action": "观察",
        "director_style": "daily_life",
    }))
    saved = ok(offline.post(f"/api/sessions/{session_id}/turns", json={
        "player_action": "观察",
        "request_id": "n12-style-saved",
        "director_style": "daily_life",
    }))
    assert ephemeral["world_state"] == saved["world_state"]
    assert ephemeral["turn"] == saved["turn"]


def test_n12_cooldown_does_not_suppress_natural_n04_environment_consequences():
    from app.schemas import WorldLocation
    from app.services import npl_environment_task as n04
    from test_npl2_n04_environment_task import (
        accepted_actor_event, contract, initial_stage, settle,
    )

    world, initial, _ = prepare_director_world()
    world.world_bible.locations.append(
        WorldLocation(id="warehouse", name="仓库", description="合成验收地点")
    )
    contract(world, "gate", "location_state_change", "n12-natural-source",
             location_id="warehouse", duration_minutes=30)
    stage = initial_stage(world, initial)
    now = (stage.day_index - 1) * 1440 + stage.minute_of_day
    stage.director_last_intervention_minute = now
    stage.director_last_intervention_turn = stage.turn_index
    stage.director_cooldown_until_minute = now + DIRECTOR_COOLDOWN_MINUTES
    stage.events.append(accepted_actor_event(stage, "n12-natural-source"))
    updated, _ = settle(world, stage)
    assert director_cooldown_active(updated)
    assert not n04.location_available(world, updated, "warehouse")
