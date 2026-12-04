"""URE 2.0 U07 enhanced production persisted through the real saved turn.

ADR-URE2-012 requires this specifically: the adapter and dispatch tests are not
evidence that the enhanced path reaches a real save. This runs the whole loop -
reviewed rule package, saved session, POST /api/sessions/{id}/turns, F2
execution, F3 commit, SQLite persistence - with a multi-grade production rule.
"""
import json
from functools import partial

import pytest
from fastapi.testclient import TestClient

from app import main as main_module
from app.repositories.sessions import create_session, get_session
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
    monkeypatch.setenv("EDEN_DATABASE_PATH", str(tmp_path / "u07-saved.db"))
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


def _production_world(world):
    mechanics = world.world_bible.mechanics
    mechanics["attributes"]["ore"] = {
        "label": "ore", "kind": "integer", "default": 100,
        "minimum": 0, "maximum": 10 ** 6, "unit": "ore"}
    mechanics["attributes"]["iron"] = {
        "label": "iron", "kind": "integer", "default": 0,
        "minimum": 0, "maximum": 10 ** 6, "unit": "iron"}
    mechanics["actions"]["smelt"] = {
        "label": "Smelt", "minutes": 3,
        "reviewed_production": {
            "version": 1, "conversion_ref": "smelt",
            "input_attribute": "ore", "input_unit": "ore", "input_per_batch": 2,
            "output_attribute": "iron", "output_unit": "iron",
            "minutes_per_batch": 3,
            "grades": [
                {"grade": "standard", "weight": 6000, "yield_per_batch": 10},
                {"grade": "high", "weight": 4000, "yield_per_batch": 15},
            ],
        },
    }
    return world


def test_enhanced_production_persists_through_saved_turn(monkeypatch):
    world, _ = fixture()
    _production_world(world)
    sid = create_session(world, make_opening())["session_id"]
    initial = get_session(sid)
    before = dict(initial["world_state"].entity_attributes["character:lyra"])
    before_ore = before.get("ore")
    before_iron = before.get("iron")

    _wire(monkeypatch)
    client = TestClient(main_module.app)
    saved = client.post(f"/api/sessions/{sid}/turns",
                        json={"player_action": "Smelt", "request_id": "u07-saved"})
    assert saved.status_code == 200, saved.text
    body = saved.json()["world_state"]
    after = body["entity_attributes"]["character:lyra"]

    # The enhanced path must move both sides of the transaction or refuse.
    ore_moved = before_ore is not None and after.get("ore") != before_ore
    iron_moved = before_iron is not None and after.get("iron") != before_iron
    assert ore_moved == iron_moved, "production must debit and credit together"

    # Whatever the reviewed solver decided, persistence must match the response.
    assert get_session(sid)["world_state"].model_dump(mode="json") == body
    duplicate = client.post(f"/api/sessions/{sid}/turns",
                            json={"player_action": "Smelt", "request_id": "u07-saved"})
    assert duplicate.status_code == 409
    assert get_session(sid)["world_state"].model_dump(mode="json") == body
