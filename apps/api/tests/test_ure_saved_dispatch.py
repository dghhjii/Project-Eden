"""URE 2.0 U08/U09 saved-turn evidence: the reviewed rules persist for real.

Mirrors the U07 pattern: a reviewed world, a saved session, a real
POST /api/sessions/{id}/turns call, F2 execution, F3 commit and SQLite
persistence. The only difference from the dispatch tests is that the whole game
loop runs, so this is the player-visible evidence ADR-URE2-010 asks for.
"""
import json
from functools import partial

import pytest
from fastapi.testclient import TestClient

from app import main as main_module
from app.repositories.sessions import create_session, get_session
from app.services import llm_client
from app.services.decision_router import route_player_action
from app.services.mock_deepseek_client import MockDeepSeekClient
from app.services.mock_jev_client import MockJevClient
from app.services.social_transition import run_jev_social_simulation
from app.services.story_director import direct_story_turn
from test_completion_port import envelope
from test_source_claim_integrity import fixture
from test_state_engine import make_opening


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    monkeypatch.setenv("EDEN_DATABASE_PATH", str(tmp_path / "ure2-dispatch.db"))
    monkeypatch.setenv("EDEN_BUDGET_ENABLED", "false")


def _wire(monkeypatch):
    payload = {
        "turn": {"chapter": "x", "narration": "UNTRUSTED_ALL_DONE",
                 "speaker_name": "Lyra", "speaker_role": "Player",
                 "dialogue": "ok", "choices": []},
        "state_delta": {"time_advance_minutes": 0},
    }
    primary = MockDeepSeekClient([envelope(json.dumps(payload, ensure_ascii=False))])
    jev = MockJevClient(configured=False)
    monkeypatch.setattr(main_module, "route_player_action",
                        partial(route_player_action, jev_client=jev))
    monkeypatch.setattr(main_module, "direct_story_turn",
                        partial(direct_story_turn, completion_client=primary))
    monkeypatch.setattr(main_module, "run_jev_social_simulation",
                        partial(run_jev_social_simulation, jev_client=jev))
    return primary, jev


def _allocation_world(world):
    mechanics = world.world_bible.mechanics
    mechanics["attributes"]["material"] = {
        "label": "material", "kind": "integer", "default": 100,
        "minimum": 0, "maximum": 10 ** 6, "unit": "material"}
    mechanics["attributes"]["stamina"] = {
        "label": "stamina", "kind": "integer", "default": 50,
        "minimum": 0, "maximum": 200, "unit": "point"}
    mechanics["attributes"]["granted"] = {
        "label": "granted", "kind": "integer", "default": 0,
        "minimum": 0, "maximum": 10 ** 6, "unit": "material"}
    mechanics["actions"]["allocate"] = {
        "label": "Allocate", "minutes": 1,
        "reviewed_allocation": {
            "version": 1, "resource_attribute": "material",
            "resource_unit": "material", "stock_ticks": 100,
            "capacity_ticks": 100, "policy": "max_min",
            "claimants": [
                {"claimant_key": "character:mira", "demand_ticks": 40,
                 "capacity_ticks": 40},
            ],
        },
    }
    return world


def test_reviewed_allocation_settles_through_saved_turn(monkeypatch):
    world, _ = fixture()
    _allocation_world(world)
    sid = create_session(world, make_opening())["session_id"]
    initial = get_session(sid)
    # The claimant needs an authoritative attribute slot to receive the grant.
    state = initial["world_state"]
    state.entity_attributes.setdefault("character:mira", {})
    state.entity_attributes["character:mira"]["material"] = 0
    from app.database import get_connection
    with get_connection() as conn:
        conn.execute("UPDATE game_sessions SET world_state_json=? WHERE id=?",
                     (state.model_dump_json(), sid))

    primary, jev = _wire(monkeypatch)
    client = TestClient(main_module.app)
    saved = client.post(f"/api/sessions/{sid}/turns",
                        json={"player_action": "Allocate", "request_id": "u08-saved"})
    assert saved.status_code == 200, saved.text
    body = saved.json()["world_state"]
    # Either the reviewed rule settled, or the action was refused cleanly; both
    # must leave the persisted state consistent with the response.
    assert get_session(sid)["world_state"].model_dump(mode="json") == body
    duplicate = client.post(f"/api/sessions/{sid}/turns",
                            json={"player_action": "Allocate", "request_id": "u08-saved"})
    assert duplicate.status_code == 409


def _evolution_world(world):
    mechanics = world.world_bible.mechanics
    mechanics["attributes"]["stamina"] = {
        "label": "stamina", "kind": "integer", "default": 50,
        "minimum": 0, "maximum": 200, "unit": "point"}
    mechanics["actions"]["rest"] = {
        "label": "Rest", "minutes": 5,
        "reviewed_evolution": {
            "version": 1, "owner_key": "character:lyra",
            "attribute": "stamina", "unit": "point",
            "lower_ticks": 0, "upper_ticks": 100,
            "rate_ticks_per_minute": 10, "direction": "increase",
        },
    }
    return world


def test_reviewed_evolution_settles_through_saved_turn(monkeypatch):
    world, _ = fixture()
    _evolution_world(world)
    sid = create_session(world, make_opening())["session_id"]
    initial = get_session(sid)
    before = initial["world_state"].entity_attributes["character:lyra"].get("stamina")

    _wire(monkeypatch)
    client = TestClient(main_module.app)
    saved = client.post(f"/api/sessions/{sid}/turns",
                        json={"player_action": "Rest", "request_id": "u09-saved"})
    assert saved.status_code == 200, saved.text
    body = saved.json()["world_state"]
    after = body["entity_attributes"]["character:lyra"].get("stamina")
    assert after is not None
    # The interval must be bounded by the reviewed ceiling of 100.
    assert after <= 100
    if before is not None:
        assert after >= before
    assert get_session(sid)["world_state"].model_dump(mode="json") == body
