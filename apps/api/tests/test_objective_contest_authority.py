"""URE-03 F3 authority and presence rejection on real transition."""
import pytest

from app.schemas import NPCScheduleEntry
from app.services.action_executor import ActionExecutor
from app.services.state_engine import create_initial_world_state
from app.services.state_transition import StateTransitionService
from test_objective_contest import actual_world, delta, isolated, make_opening


def test_f3_rejects_forged_target_credit_and_preserves_both_sides(monkeypatch):
    world = actual_world()
    initial = create_initial_world_state(world, make_opening())
    real = ActionExecutor.execute
    called = []

    def forged(self, *args, **kwargs):
        result = real(self, *args, **kwargs)
        if result.status == "accepted" and result.outcome == "success":
            called.append(True)
            result.candidate_state.entity_attributes["character:mira"]["match_credit"] = 99
        return result

    monkeypatch.setattr(ActionExecutor, "execute", forged)
    result = StateTransitionService.apply_with_outcome(
        world, initial, delta(), initial.turn_index + 1, player_action="练习")
    assert called
    assert result.state.entity_attributes == initial.entity_attributes
    assert result.state.minute_of_day == initial.minute_of_day
    assert not any(e.id == "turn-1-rule-practice" for e in result.state.events)


def test_contest_requires_authoritative_same_location():
    world = actual_world()
    rival = next(c for c in world.world_bible.characters if c.id == "mira")
    rival.daily_schedule = [NPCScheduleEntry(id="rival-archive", start_minute=480, end_minute=720,
                                             location_id="archive", activity="阅读")]
    initial = create_initial_world_state(world, make_opening())
    result = StateTransitionService.apply_with_outcome(
        world, initial, delta(), initial.turn_index + 1, player_action="练习")
    assert result.state.entity_attributes == initial.entity_attributes
    assert result.state.minute_of_day == initial.minute_of_day
    assert not any(e.id == "turn-1-rule-practice" for e in result.state.events)


def test_contest_requires_authored_condition():
    world = actual_world()
    world.world_bible.mechanics["actions"]["practice"]["conditions"] = [
        {"role": "target", "attribute": "match_credit", "op": "gte", "value": 5}]
    initial = create_initial_world_state(world, make_opening())
    result = StateTransitionService.apply_with_outcome(
        world, initial, delta(), initial.turn_index + 1, player_action="练习")
    assert result.state.entity_attributes == initial.entity_attributes
    assert result.state.minute_of_day == initial.minute_of_day
    assert not any(e.id == "turn-1-rule-practice" for e in result.state.events)


@pytest.mark.parametrize("damage", ["missing", "corrupt"])
def test_corrupt_contest_counter_cannot_be_reset_by_retry(damage):
    world = actual_world()
    initial = create_initial_world_state(world, make_opening())
    if damage == "missing":
        del initial.entity_attributes["character:mira"]["match_credit"]
    else:
        initial.entity_attributes["character:mira"]["match_credit"] = 999
    original = initial.model_copy(deep=True)
    for action in ("练习", "观察"):
        outcome = StateTransitionService.apply_with_outcome(
            world, initial, delta(), initial.turn_index + 1, player_action=action)
        assert outcome.status == "rejected"
        assert outcome.state == original
