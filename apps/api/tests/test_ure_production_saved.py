"""URE 2.0 U07-R07: graded production persists through the real Saved Turn.

The same real stack as the historical production test: F5-reviewed world,
saved session, POST /api/sessions/{id}/turns, F2 rule execution, F3 commit and
SQLite persistence. The only difference is the multi-grade output plan, so this
proves the U07 enrichment is reachable from the actual game entry rather than
only from the pure solver.
"""
import json
from functools import partial

import pytest
from fastapi.testclient import TestClient

from app import main as main_module
from app.repositories.sessions import create_session, get_session
from app.schemas import StoryTurn
from app.services.decision_router import route_player_action
from app.services.mock_deepseek_client import MockDeepSeekClient
from app.services.mock_jev_client import MockJevClient
from app.services.social_transition import run_jev_social_simulation
from app.services.story_director import direct_story_turn
from test_objective_work import mechanics, fixture
from test_world_review_lifecycle import envelope


GRADED = [
    {"grade": "standard", "weight": 6000, "yield_per_batch": 10},
    {"grade": "fine", "weight": 3000, "yield_per_batch": 25},
    {"grade": "superb", "weight": 1000, "yield_per_batch": 60},
]


def graded_mechanics():
    config = mechanics("production")
    config["attributes"]["progress"]["maximum"] = 1000
    config["actions"]["practice"]["objective_work"]["graded_outputs"] = GRADED
    return config


def make_opening():
    return StoryTurn(chapter="Start", narration="Opening", speaker_name="Lyra",
                     speaker_role="Player", dialogue="Hello")


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    monkeypatch.setenv("EDEN_DATABASE_PATH", str(tmp_path / "u07-graded.db"))
    monkeypatch.setenv("EDEN_BUDGET_ENABLED", "false")


def test_graded_production_persists_through_saved_turn(monkeypatch):
    world, _ = fixture()
    world.world_bible.mechanics = graded_mechanics()
    sid = create_session(world, make_opening())["session_id"]
    initial = get_session(sid)

    fake_payload = {
        "turn": {"chapter": "x", "narration": "UNTRUSTED_ALL_WORK_DONE",
                 "speaker_name": "Lyra", "speaker_role": "Player",
                 "dialogue": "ok", "choices": []},
        "state_delta": {"time_advance_minutes": 99},
    }
    primary = MockDeepSeekClient([envelope(json.dumps(fake_payload, ensure_ascii=False))])
    jev = MockJevClient(configured=False)
    monkeypatch.setattr(main_module, "route_player_action",
                        partial(route_player_action, jev_client=jev))
    monkeypatch.setattr(main_module, "direct_story_turn",
                        partial(direct_story_turn, completion_client=primary))
    monkeypatch.setattr(main_module, "run_jev_social_simulation",
                        partial(run_jev_social_simulation, jev_client=jev))

    client = TestClient(main_module.app)
    saved = client.post(f"/api/sessions/{sid}/turns",
                        json={"player_action": "练习", "request_id": "u07-graded"})
    assert saved.status_code == 200, saved.text

    before = initial["world_state"]
    state = saved.json()["world_state"]
    attributes = state["entity_attributes"]["character:lyra"]
    # The fixture starts with 5 energy and each batch costs 2, so only 2 of the
    # 3 requested batches are affordable; the limit is the resource, not time.
    assert attributes["energy"] == before.entity_attributes["character:lyra"]["energy"] - 4
    assert attributes["progress"] > 2      # materially above the legacy yield
    elapsed = ((state["day_index"] - before.day_index) * 1440
               + state["minute_of_day"] - before.minute_of_day)
    assert elapsed == 4
    event = next(e for e in state["events"] if e["id"] == "turn-1-rule-practice")
    assert "URE Work-v1" in event["summary"] and "resource_limit" in event["summary"]

    # Persisted exactly as returned, and a replay of the same request is refused.
    assert get_session(sid)["world_state"].model_dump(mode="json") == state
    duplicate = client.post(f"/api/sessions/{sid}/turns",
                            json={"player_action": "练习", "request_id": "u07-graded"})
    assert duplicate.status_code == 409
    assert get_session(sid)["world_state"].model_dump(mode="json") == state


def test_graded_production_replay_is_identical(monkeypatch):
    """Two independent saved sessions from the same world settle identically."""
    results = []
    for run in ("a", "b"):
        world, _ = fixture()
        world.world_bible.mechanics = graded_mechanics()
        sid = create_session(world, make_opening())["session_id"]
        fake = MockDeepSeekClient([envelope(json.dumps({
            "turn": {"chapter": "x", "narration": "ok", "speaker_name": "Lyra",
                     "speaker_role": "Player", "dialogue": "ok", "choices": []},
            "state_delta": {"time_advance_minutes": 0},
        }, ensure_ascii=False))])
        jev = MockJevClient(configured=False)
        monkeypatch.setattr(main_module, "route_player_action",
                            partial(route_player_action, jev_client=jev))
        monkeypatch.setattr(main_module, "direct_story_turn",
                            partial(direct_story_turn, completion_client=fake))
        monkeypatch.setattr(main_module, "run_jev_social_simulation",
                            partial(run_jev_social_simulation, jev_client=jev))
        client = TestClient(main_module.app)
        saved = client.post(f"/api/sessions/{sid}/turns",
                            json={"player_action": "练习", "request_id": f"u07-{run}"})
        assert saved.status_code == 200, saved.text
        results.append(saved.json()["world_state"]["entity_attributes"]["character:lyra"])

    assert results[0] == results[1]
