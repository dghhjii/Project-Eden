"""U03 public boundary: a real, otherwise valid promotion cannot be future evidence."""
from copy import deepcopy

from app.schemas import WorldState
from app.repositories import sessions
from app.services.ure_cohort_initialization import cohort_read_summary
from test_ure_cohort_initialization import start
from test_world_review_lifecycle import api, ok
from test_structured_actions import (
    choose, saved_options, saved_turn, ephemeral_options, ephemeral_turn,
)
from test_director_opportunities import configure_api


def test_public_ephemeral_api_rejects_authentic_but_future_cohort_fact(api, monkeypatch):
    # Use real F5-confirmed synthetic world and real persisted F2/F3 promotion.
    # Existing test fixture isolates SQLite and model ports only; do not mock
    # cohort validators, action options, coordinator or state transition.
    saved, world = start(api, monkeypatch)
    sid, initial = saved["session_id"], saved["world_state"]
    fake, _ = configure_api(monkeypatch, {"time_advance_minutes": 0})
    selection = choose(saved_options(api, sid), "meet_member")
    done = ok(saved_turn(api, sid, selection, "promotion-review-first"))
    committed = done["world_state"]
    assert committed["turn_index"] == initial["turn_index"] + 1
    summary = cohort_read_summary(world, WorldState.model_validate(committed))
    assert len(summary.promoted) == 1
    assert summary.promoted[0].promoted_turn == committed["turn_index"]
    assert summary.population == summary.remaining + len(summary.promoted)
    # Positive control: the actual committed snapshot remains eligible
    # for the next promotion. No fabricated identity or changed member tick.
    next_selection = choose(ephemeral_options(api, world, committed), "meet_member")

    # Change ONLY the public snapshot turn index. The real member, accepted
    # event ID, source_action_id, actor and location are otherwise unchanged.
    forged = deepcopy(committed)
    forged["turn_index"] = initial["turn_index"]
    assert ephemeral_options(api, world, forged)["options"] == []
    # Free text exercises coordinator admission (not only option-token checks).
    response = api.post("/api/game/turn", json={
        "world": saved["world"], "world_state": forged,
        "player_action": "认识群体成员",
    })
    assert response.status_code == 409, response.text
    # A legitimate selection issued for the earlier initialized snapshot
    # must also be unusable with the forged future member state.
    old_selection = choose(ephemeral_options(api, world, initial), "meet_member")
    response = ephemeral_turn(api, world, forged, old_selection)
    assert response.status_code == 409, response.text

    # The rejected stateless attempts cannot mutate the real saved facts.
    actual = sessions.get_session(sid)["world_state"]
    assert actual.model_dump(mode="json") == committed
    assert cohort_read_summary(world, actual) == summary
    assert choose(ephemeral_options(api, world, committed), "meet_member") == next_selection
    assert not fake.calls
