"""NPC interaction facade delegation and causal-boundary regressions."""
import pytest

from app.domain.entities import EntityRef
from app.schemas import (
    CharacterProfile,
    NPCScheduleEntry,
    StateDelta,
    WorldBible,
    WorldDefinition,
    WorldEventRecord,
    WorldLocation,
    WorldState,
)
from app.services.action_executor import ActionExecutor
from app.services.state_engine import apply_state_delta


def make_case(*, cause_turn=None, cause_known_by=("a", "b")):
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
        id="npc-interaction-facade",
        title="NPC interaction facade",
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
                CharacterProfile(id="a", name="A", daily_schedule=schedule("a")),
                CharacterProfile(id="b", name="B", daily_schedule=schedule("b")),
                CharacterProfile(id="witness", name="Witness", daily_schedule=schedule("witness")),
            ],
            locations=[
                WorldLocation(id="square", name="Square", description="Square"),
            ],
        ),
    )
    events = []
    if cause_turn is not None:
        events.append(WorldEventRecord(
            id="cause",
            turn_index=cause_turn,
            summary="A shared clue",
            participant_character_ids=list(cause_known_by),
            known_by_character_ids=list(cause_known_by),
            event_type="story_event",
        ))
    state = WorldState(
        turn_index=3,
        day_index=1,
        minute_of_day=480,
        world_time="第 1 天 08:00",
        current_location_id="square",
        events=events,
    )
    return world, state


def interaction(
    proposal_id,
    actor="a",
    target="b",
    *,
    causes=(),
    summary="A and B discuss the clue",
):
    return {
        "id": proposal_id,
        "actor_character_id": actor,
        "target_character_id": target,
        "location_id": "square",
        "interaction_type": "conversation",
        "summary": summary,
        "importance": 3,
        "caused_by_event_ids": list(causes),
    }


def test_npc_interaction_facade_delegates_validation_without_candidate_side_effects(monkeypatch):
    world, initial = make_case(cause_turn=2)
    original = initial.model_dump(mode="json")
    calls = []
    real_execute = ActionExecutor.execute

    def capture(self, context, request, proposal, precondition_result):
        before = context.state.model_dump(mode="json")
        result = real_execute(self, context, request, proposal, precondition_result)
        calls.append((request, proposal, context, result))
        assert context.state.model_dump(mode="json") == before
        assert result.candidate_state.model_dump(mode="json") == before
        return result

    monkeypatch.setattr(ActionExecutor, "execute", capture)
    result, warnings = apply_state_delta(
        world,
        initial,
        StateDelta(
            time_advance_minutes=0,
            npc_interactions=[interaction("talk", causes=["cause"])],
        ),
        turn_index=4,
    )

    assert warnings == []
    assert len(calls) == 1
    request, proposal, context, execution = calls[0]
    assert request.actor_ref == EntityRef(kind="character", id="a")
    assert request.target_refs == [EntityRef(kind="character", id="b")]
    assert request.location_ref == EntityRef(kind="location", id="square")
    assert request.requested_by == "npc"
    assert request.evidence_event_ids == ["cause"]
    assert proposal.payload.caused_by_event_ids == ["cause"]
    assert execution.status == "accepted"
    assert context.accepted_same_turn_event_ids == frozenset()

    event_id = "turn-4-npc-interaction-talk"
    event = next(item for item in result.events if item.id == event_id)
    assert event.event_type == "npc_interaction"
    assert event.caused_by_event_ids == ["cause"]
    assert event.participant_character_ids == ["a", "b"]
    assert set(event.known_by_character_ids) == {"a", "b", "witness", "player"}
    assert event.importance == 3
    assert {item.character_id for item in result.npc_memories if item.source_event_id == event_id} == {
        "a", "b", "witness", "player",
    }
    assert result.minute_of_day == initial.minute_of_day
    assert initial.model_dump(mode="json") == original


def test_npc_interaction_facade_accepts_only_earlier_same_turn_causal_chain(monkeypatch):
    world, initial = make_case(cause_turn=None)
    world.protagonist_name = "A"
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
            npc_interactions=[
                interaction("first", actor="a", target="b", summary="A tells B the clue"),
                interaction("second", actor="b", target="a", causes=["first"], summary="B responds to A"),
            ],
        ),
        turn_index=4,
    )

    assert warnings == []
    # The first interaction belongs to the player protagonist and stays on
    # the legacy player path. The second is an NPC action and uses ActionExecutor.
    assert len(calls) == 1
    request, context, execution = calls[0]
    first_event_id = "turn-4-npc-interaction-first"
    assert request.actor_ref == EntityRef(kind="character", id="b")
    assert request.target_refs == [EntityRef(kind="character", id="a")]
    assert request.evidence_event_ids == [first_event_id]
    assert context.accepted_same_turn_event_ids == frozenset({first_event_id})
    assert context.application_turn_index == 4
    assert execution.status == "accepted"
    second_event = next(item for item in result.events if item.id == "turn-4-npc-interaction-second")
    assert second_event.caused_by_event_ids == [first_event_id]


@pytest.mark.parametrize("protagonist_name", ["Player", "A"])
def test_npc_interaction_facade_rejects_preexisting_future_evidence_for_both_actor_paths(
    monkeypatch, protagonist_name,
):
    world, initial = make_case(cause_turn=4)
    world.protagonist_name = protagonist_name

    def unexpected_executor_call(*args, **kwargs):
        raise AssertionError("A pre-existing future event must be rejected before execution")

    monkeypatch.setattr(ActionExecutor, "execute", unexpected_executor_call)
    result, warnings = apply_state_delta(
        world,
        initial,
        StateDelta(
            time_advance_minutes=0,
            npc_interactions=[interaction("future-talk", causes=["cause"])],
        ),
        turn_index=4,
    )

    assert not any(item.id == "turn-4-npc-interaction-future-talk" for item in result.events)
    assert result.npc_memories == initial.npc_memories
    assert any("未来事件" in warning for warning in warnings)


def test_npc_interaction_facade_keeps_legacy_shared_knowledge_requirement(monkeypatch):
    world, initial = make_case(cause_turn=2, cause_known_by=("a",))
    original = initial.model_dump(mode="json")
    calls = []
    real_execute = ActionExecutor.execute

    def capture(self, context, request, proposal, precondition_result):
        result = real_execute(self, context, request, proposal, precondition_result)
        calls.append((request, precondition_result, result))
        return result

    monkeypatch.setattr(ActionExecutor, "execute", capture)
    result, warnings = apply_state_delta(
        world,
        initial,
        StateDelta(
            time_advance_minutes=0,
            npc_interactions=[interaction("unshared-cause", causes=["cause"])],
        ),
        turn_index=4,
    )

    assert len(calls) == 1
    request, preconditions, execution = calls[0]
    assert request.evidence_event_ids == ["cause"]
    assert not preconditions.is_valid
    assert any(issue.code == "evidence_not_known" for issue in preconditions.issues)
    assert execution.status == "blocked"
    assert not any(item.id == "turn-4-npc-interaction-unshared-cause" for item in result.events)
    assert result.npc_memories == initial.npc_memories
    assert any("知情前因" in warning for warning in warnings)
    assert initial.model_dump(mode="json") == original


def test_protagonist_interaction_remains_on_legacy_player_path(monkeypatch):
    world, initial = make_case(cause_turn=2)
    world.protagonist_name = "A"

    def unexpected_executor_call(*args, **kwargs):
        raise AssertionError("The player protagonist must not be routed through the NPC executor")

    monkeypatch.setattr(ActionExecutor, "execute", unexpected_executor_call)
    result, warnings = apply_state_delta(
        world,
        initial,
        StateDelta(
            time_advance_minutes=0,
            npc_interactions=[interaction("player-talk", causes=["cause"])],
        ),
        turn_index=4,
    )

    assert warnings == []
    assert any(item.id == "turn-4-npc-interaction-player-talk" for item in result.events)


def test_protagonist_actor_uses_authoritative_current_location_without_npc_schedule(monkeypatch):
    world, initial = make_case(cause_turn=None)
    assert world.world_bible.characters[0].daily_schedule == []

    def unexpected_executor_call(*args, **kwargs):
        raise AssertionError("The player protagonist must not be routed through the NPC executor")

    monkeypatch.setattr(ActionExecutor, "execute", unexpected_executor_call)
    result, warnings = apply_state_delta(
        world,
        initial,
        StateDelta(
            time_advance_minutes=0,
            npc_interactions=[
                interaction(
                    "player-current-location",
                    actor="player",
                    target="a",
                    summary="Player speaks with A",
                )
            ],
        ),
        turn_index=4,
    )

    assert warnings == []
    event = next(
        item for item in result.events
        if item.id == "turn-4-npc-interaction-player-current-location"
    )
    assert event.participant_character_ids == ["player", "a"]
    assert set(event.known_by_character_ids) == {"player", "a", "b", "witness"}


def test_npc_interaction_resolves_protagonist_target_from_current_location(monkeypatch):
    world, initial = make_case(cause_turn=None)
    calls = []
    real_execute = ActionExecutor.execute

    def capture(self, context, request, proposal, precondition_result):
        result = real_execute(self, context, request, proposal, precondition_result)
        calls.append((request, precondition_result, result))
        return result

    monkeypatch.setattr(ActionExecutor, "execute", capture)
    result, warnings = apply_state_delta(
        world,
        initial,
        StateDelta(
            time_advance_minutes=0,
            npc_interactions=[interaction(
                "npc-to-player",
                actor="a",
                target="player",
                summary="A speaks with Player",
            )],
        ),
        turn_index=4,
    )

    assert warnings == []
    assert len(calls) == 1
    request, preconditions, execution = calls[0]
    assert request.target_refs == [EntityRef(kind="character", id="player")]
    assert preconditions.is_valid
    assert execution.status == "accepted"
    event = next(
        item for item in result.events
        if item.id == "turn-4-npc-interaction-npc-to-player"
    )
    assert "player" in event.known_by_character_ids


def test_protagonist_at_current_location_is_recorded_as_interaction_witness():
    world, initial = make_case(cause_turn=None)
    result, warnings = apply_state_delta(
        world,
        initial,
        StateDelta(
            time_advance_minutes=0,
            npc_interactions=[interaction("npc-talk", actor="a", target="b")],
        ),
        turn_index=4,
    )

    assert warnings == []
    event = next(
        item for item in result.events
        if item.id == "turn-4-npc-interaction-npc-talk"
    )
    assert "player" in event.known_by_character_ids
    assert any(
        memory.character_id == "player" and memory.source_event_id == event.id
        for memory in result.npc_memories
    )


@pytest.mark.parametrize("protagonist_name", ["Player", "A"])
@pytest.mark.parametrize(
    "cause_turn,cause_known_by,expected_for_npc,expected_for_player",
    [
        (2, ("a", "b"), True, True),
        (2, ("a",), False, True),
        (2, ("b",), False, True),
        (2, ("witness",), False, False),
        (4, ("a", "b"), False, False),
        (5, ("a", "b"), False, False),
    ],
)
def test_interaction_compatibility_replay_preserves_distinct_knowledge_boundaries(
    protagonist_name, cause_turn, cause_known_by, expected_for_npc,
    expected_for_player,
):
    """Replay both paths without normalizing away their documented differences."""
    world, initial = make_case(cause_turn=cause_turn, cause_known_by=cause_known_by)
    world.protagonist_name = protagonist_name
    delta = StateDelta(
        time_advance_minutes=0,
        npc_interactions=[interaction("compatibility", causes=["cause"])],
    )
    original_world = world.model_dump(mode="json")
    original_state = initial.model_dump(mode="json")
    original_delta = delta.model_dump(mode="json")
    first, first_warnings = apply_state_delta(world, initial, delta, turn_index=4)
    second, second_warnings = apply_state_delta(world, initial, delta, turn_index=4)

    assert first.model_dump(mode="json") == second.model_dump(mode="json")
    assert first_warnings == second_warnings
    assert world.model_dump(mode="json") == original_world
    assert initial.model_dump(mode="json") == original_state
    assert delta.model_dump(mode="json") == original_delta
    assert first.minute_of_day == initial.minute_of_day

    expected = expected_for_player if protagonist_name == "A" else expected_for_npc
    event_id = "turn-4-npc-interaction-compatibility"
    accepted = [event for event in first.events if event.id == event_id]
    memories = [memory for memory in first.npc_memories if memory.source_event_id == event_id]
    if expected:
        assert first_warnings == []
        assert len(accepted) == 1
        assert accepted[0].turn_index == 4
        assert accepted[0].caused_by_event_ids == ["cause"]
        assert accepted[0].participant_character_ids == ["a", "b"]
        assert {memory.character_id for memory in memories} == set(
            accepted[0].known_by_character_ids
        )
    else:
        assert accepted == []
        assert memories == []
        assert first.npc_memories == initial.npc_memories
        assert first_warnings
        if cause_turn > initial.turn_index:
            assert any("未来事件" in warning for warning in first_warnings)
        else:
            assert any("知情" in warning for warning in first_warnings)
