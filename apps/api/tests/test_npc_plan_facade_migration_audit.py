"""NPC plan-step facade delegation and accepted-event boundary regressions."""
from app.domain.entities import EntityRef
from app.schemas import (
    CharacterProfile,
    NPCActionProposal,
    NPCPlanRecord,
    NPCPlanStepRecord,
    NPCScheduleEntry,
    NPCTravelRecord,
    StateDelta,
    WorldBible,
    WorldDefinition,
    WorldEventRecord,
    WorldLocation,
    WorldState,
)
from app.services.action_executor import ActionExecutor
from app.services.state_engine import apply_state_delta


def make_case(*, travel=False, source_turn=2, travel_count=0):
    def schedule(character_id):
        return [
            NPCScheduleEntry(
                id=f"{character_id}-shift",
                start_minute=480,
                end_minute=720,
                location_id="square",
                activity="working",
            )
        ]

    world = WorldDefinition(
        id="npc-plan-facade",
        title="NPC plan facade",
        tagline="Test",
        premise="Test",
        setting="Any genre",
        protagonist_name="Player",
        protagonist_role="protagonist",
        opening_narration="",
        opening_line="",
        world_bible=WorldBible(
            characters=[
                CharacterProfile(id="player", name="Player"),
                CharacterProfile(id="npc", name="NPC", daily_schedule=schedule("npc")),
                CharacterProfile(id="witness", name="Witness", daily_schedule=schedule("witness")),
            ],
            locations=[
                WorldLocation(id="square", name="Square", description="Square"),
                WorldLocation(id="archive", name="Archive", description="Archive"),
            ],
        ),
    )
    plan_step = NPCPlanStepRecord(
        id="step",
        title="Step",
        action_type="travel" if travel else "investigate",
        location_id="archive" if travel else "square",
        depends_on_step_ids=["prep"],
    )
    plan = NPCPlanRecord(
        id="plan",
        character_id="npc",
        goal_id="goal",
        title="Plan",
        status="active",
        current_step_id="step",
        steps=[
            NPCPlanStepRecord(
                id="prep",
                title="Preparation",
                action_type="prepare",
                status="completed",
                progress=100,
            ),
            plan_step,
        ],
    )
    events = []
    if source_turn is not None:
        events.append(WorldEventRecord(
            id="cause",
            turn_index=source_turn,
            summary="Evidence known by the NPC",
            participant_character_ids=["npc"],
            known_by_character_ids=["npc"],
            event_type="story_event",
        ))
    travel_records = [
        NPCTravelRecord(
            character_id="npc",
            plan_id="plan",
            step_id="step",
            from_location_id="square",
            to_location_id="archive",
            departure_absolute_minute=index,
            arrival_absolute_minute=index + 60,
            status="arrived",
        )
        for index in range(travel_count)
    ]
    state = WorldState(
        turn_index=3,
        day_index=1,
        minute_of_day=480,
        world_time="第 1 天 08:00",
        current_location_id="square",
        events=events,
        npc_plans=[plan],
        npc_travel=travel_records,
    )
    return world, state


def make_action(source_event_id="cause", *, travel=False):
    return NPCActionProposal(
        id="step-attempt",
        character_id="npc",
        plan_id="plan",
        step_id="step",
        action_type="travel" if travel else "investigate",
        status="in_progress" if travel else "completed",
        progress=0 if travel else 100,
        summary="NPC departs for the archive" if travel else "NPC completes the investigation",
        source_event_id=source_event_id,
        travel_minutes=75,
    )


def test_npc_plan_facade_delegates_candidate_and_preserves_acceptance_metadata(monkeypatch):
    world, initial = make_case()
    original = initial.model_dump(mode="json")
    calls = []
    real_execute = ActionExecutor.execute

    def capture(self, context, request, proposal, precondition_result):
        before = context.state.model_dump(mode="json")
        result = real_execute(self, context, request, proposal, precondition_result)
        calls.append((request, proposal, context, result))
        assert context.state.model_dump(mode="json") == before
        assert result.candidate_state.events == context.state.events
        assert result.candidate_state.npc_memories == context.state.npc_memories
        assert result.candidate_state.minute_of_day == context.state.minute_of_day
        assert result.candidate_state.npc_plans[0].steps[1].progress == 100
        return result

    monkeypatch.setattr(ActionExecutor, "execute", capture)
    result, warnings = apply_state_delta(
        world,
        initial,
        StateDelta(time_advance_minutes=0, npc_actions=[make_action()]),
        turn_index=4,
    )

    assert warnings == []
    assert len(calls) == 1
    request, proposal, context, execution = calls[0]
    assert request.actor_ref == EntityRef(kind="character", id="npc")
    assert request.evidence_event_ids == ["cause"]
    assert proposal.payload.plan_id == "plan"
    assert execution.status == "accepted"
    assert context.accepted_same_turn_event_ids == frozenset()

    event_id = "turn-4-npc-action-step-attempt"
    event = next(item for item in result.events if item.id == event_id)
    plan = result.npc_plans[0]
    step = plan.steps[1]
    assert event.event_type == "npc_action"
    assert event.caused_by_event_ids == ["cause"]
    assert event.participant_character_ids == ["npc"]
    assert set(event.known_by_character_ids) == {"npc", "witness"}
    assert plan.status == "completed"
    assert plan.current_step_id == ""
    assert plan.last_event_id == event_id
    assert plan.updated_turn == 4
    assert step.status == "completed"
    assert step.progress == 100
    assert step.last_event_id == event_id
    assert step.updated_turn == 4
    assert {item.character_id for item in result.npc_memories if item.source_event_id == event_id} == {
        "npc", "witness",
    }
    assert result.minute_of_day == initial.minute_of_day
    assert initial.model_dump(mode="json") == original


def test_npc_plan_facade_accepts_travel_candidate_only_with_legacy_event_metadata(monkeypatch):
    world, initial = make_case(travel=True)
    original = initial.model_dump(mode="json")
    calls = []
    real_execute = ActionExecutor.execute

    def capture(self, context, request, proposal, precondition_result):
        result = real_execute(self, context, request, proposal, precondition_result)
        calls.append((request, result))
        assert result.status == "accepted"
        assert result.candidate_state.events == context.state.events
        assert result.candidate_state.npc_memories == context.state.npc_memories
        assert result.candidate_state.npc_travel[0].departure_event_id == ""
        assert result.candidate_state.npc_travel[0].created_turn == 0
        return result

    monkeypatch.setattr(ActionExecutor, "execute", capture)
    result, warnings = apply_state_delta(
        world,
        initial,
        StateDelta(time_advance_minutes=0, npc_actions=[make_action(travel=True)]),
        turn_index=4,
    )

    assert warnings == []
    assert len(calls) == 1
    request, execution = calls[0]
    assert request.location_ref == EntityRef(kind="location", id="archive")
    assert execution.candidate_state.npc_travel[0].arrival_absolute_minute == 555
    event_id = "turn-4-npc-action-step-attempt"
    departure = result.npc_travel[0]
    assert departure.departure_event_id == event_id
    assert departure.created_turn == 4
    assert departure.status == "traveling"
    assert (departure.from_location_id, departure.to_location_id) == ("square", "archive")
    assert result.npc_plans[0].steps[1].status == "in_progress"
    assert result.npc_plans[0].steps[1].last_event_id == event_id
    assert any(memory.source_event_id == event_id for memory in result.npc_memories)
    assert result.minute_of_day == initial.minute_of_day
    assert initial.model_dump(mode="json") == original


def test_npc_plan_facade_allows_only_earlier_accepted_same_turn_evidence(monkeypatch):
    world, initial = make_case(source_turn=None)
    calls = []
    real_execute = ActionExecutor.execute

    def capture(self, context, request, proposal, precondition_result):
        result = real_execute(self, context, request, proposal, precondition_result)
        calls.append((request, context, result))
        return result

    monkeypatch.setattr(ActionExecutor, "execute", capture)
    result, warnings = apply_state_delta(
        world,
        initial,
        StateDelta(
            time_advance_minutes=0,
            npc_interactions=[{
                "id": "talk",
                "actor_character_id": "npc",
                "target_character_id": "witness",
                "location_id": "square",
                "summary": "NPC and witness discuss the clue",
            }],
            npc_actions=[make_action("talk")],
        ),
        turn_index=4,
    )

    assert warnings == []
    assert len(calls) == 2
    accepted_interaction_id = "turn-4-npc-interaction-talk"
    interaction_call = next(item for item in calls if item[0].action_id == accepted_interaction_id)
    plan_call = next(
        item for item in calls
        if item[0].action_id == "turn-4-npc-action-step-attempt"
    )
    assert interaction_call[0].evidence_event_ids == []
    assert interaction_call[2].status == "accepted"
    request, context, execution = plan_call
    assert request.evidence_event_ids == [accepted_interaction_id]
    assert context.accepted_same_turn_event_ids == frozenset({accepted_interaction_id})
    assert context.application_turn_index == 4
    assert execution.status == "accepted"
    action = next(item for item in result.events if item.id == "turn-4-npc-action-step-attempt")
    assert action.caused_by_event_ids == [accepted_interaction_id]


def test_npc_plan_facade_does_not_trust_preexisting_future_events():
    world, initial = make_case(source_turn=4)
    result, warnings = apply_state_delta(
        world,
        initial,
        StateDelta(time_advance_minutes=0, npc_actions=[make_action()]),
        turn_index=4,
    )

    assert not any(item.id == "turn-4-npc-action-step-attempt" for item in result.events)
    assert result.npc_plans[0].steps[1].status == "pending"
    assert result.npc_plans[0].steps[1].progress == 0
    assert result.npc_memories == initial.npc_memories
    assert any("未来事件" in warning for warning in warnings)


def test_npc_plan_facade_fails_closed_at_travel_candidate_capacity():
    world, initial = make_case(travel=True, travel_count=100)
    before = initial.model_dump(mode="json")
    result, warnings = apply_state_delta(
        world,
        initial,
        StateDelta(time_advance_minutes=0, npc_actions=[make_action(travel=True)]),
        turn_index=4,
    )

    # The facade compacts accepted travel history to the latest journey per NPC.
    assert len(result.npc_travel) == 1
    assert result.npc_travel[0] == initial.npc_travel[-1]
    assert result.npc_plans == initial.npc_plans
    assert not any(item.id == "turn-4-npc-action-step-attempt" for item in result.events)
    assert any("上限" in warning for warning in warnings)
    assert initial.model_dump(mode="json") == before



def test_protagonist_plan_step_remains_on_legacy_player_path(monkeypatch):
    world, initial = make_case()
    world.protagonist_name = "NPC"

    def unexpected_executor_call(*args, **kwargs):
        raise AssertionError("The protagonist plan must not be routed through the NPC executor")

    monkeypatch.setattr(ActionExecutor, "execute", unexpected_executor_call)
    result, warnings = apply_state_delta(
        world,
        initial,
        StateDelta(time_advance_minutes=0, npc_actions=[make_action()]),
        turn_index=4,
    )

    assert warnings == []
    assert result.npc_plans[0].steps[1].status == "completed"
    assert result.npc_plans[0].steps[1].progress == 100
    assert any(item.id == "turn-4-npc-action-step-attempt" for item in result.events)
