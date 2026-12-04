"""URE 2.0 U12: a reviewed composition containing production reaches a real save.

The production saved-turn test proves the standalone enhanced path, and the
three-solver chain test proves the reviewed configuration and the engine. Neither
proves that a *composition* whose first stage is production reaches a persisted
session through POST /api/sessions/{id}/turns. This module closes that gap.

The recipe is produce -> train, which is the smallest chain that still crosses two
solvers and makes the second stage depend on the first stage's state.
"""
import json
from functools import partial

import pytest
from fastapi.testclient import TestClient

from app import main as main_module
from app.repositories.sessions import create_session, get_session
from app.schemas import WorldState
from app.services.decision_router import route_player_action
from app.services.mock_deepseek_client import MockDeepSeekClient
from app.services.mock_jev_client import MockJevClient
from app.services.social_transition import run_jev_social_simulation
from app.services.story_director import direct_story_turn
from app.services.state_transition import CURRENT_WORLD_STATE_SCHEMA_VERSION
from test_completion_port import envelope
from test_source_claim_integrity import fixture
from test_state_engine import make_opening


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    monkeypatch.setenv("EDEN_DATABASE_PATH", str(tmp_path / "u10-composition.db"))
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


def _composition_world(world):
    """Smelt ore into iron, then train on the result.

    Both stages are declared in one reviewed recipe, so the executor builds each
    typed request from the bound sibling rule rather than from caller input.
    """
    mechanics = world.world_bible.mechanics
    mechanics["attributes"]["ore"] = {
        "label": "ore", "kind": "integer", "default": 100,
        "minimum": 0, "maximum": 10 ** 6, "unit": "ore"}
    mechanics["attributes"]["iron"] = {
        "label": "iron", "kind": "integer", "default": 0,
        "minimum": 0, "maximum": 10 ** 6, "unit": "iron"}
    mechanics["attributes"].setdefault("skill", {
        "label": "skill", "kind": "integer", "default": 10,
        "minimum": 0, "maximum": 1000, "unit": "point"})
    mechanics["actions"]["smelt"] = {
        "label": "Smelt", "minutes": 3,
        "reviewed_production": {
            "version": 1, "conversion_ref": "smelt",
            "input_attribute": "ore", "input_unit": "ore", "input_per_batch": 2,
            "output_attribute": "iron", "output_unit": "iron",
            "minutes_per_batch": 3, "requested_batches": 1,
            "grades": [
                {"grade": "standard", "weight": 10000, "yield_per_batch": 10},
            ],
        },
    }
    mechanics["actions"]["train"] = {
        "label": "Train", "minutes": 5,
        "reviewed_evolution": {
            "version": 1, "owner_key": "character:lyra",
            "attribute": "skill", "unit": "point",
            "lower_ticks": 0, "upper_ticks": 1000,
            "rate_ticks_per_minute": 10, "direction": "increase",
        },
    }
    mechanics["actions"]["forge"] = {
        "label": "Forge", "minutes": 6,
        "reviewed_composition": {
            "version": 1, "recipe_id": "smelt-then-train",
            "nodes": [
                {"node_id": "smelt", "operation": "production", "minutes": 3,
                 "writes": ["iron", "ore"]},
                {"node_id": "train", "operation": "evolution", "minutes": 5,
                 "writes": ["skill"]},
            ],
            "edges": [["smelt", "train"]],
            "max_total_minutes": 120,
        },
    }
    mechanics["actions"]["train_only"] = {
        "label": "Train only", "minutes": 5,
        "reviewed_composition": {
            "version": 1, "recipe_id": "train-only",
            "nodes": [
                {"node_id": "train", "operation": "evolution", "minutes": 5,
                 "writes": ["skill"]},
            ],
            "edges": [],
            "max_total_minutes": 60,
        },
    }
    # Allocation: the acting character holds the stock and a fixed reviewed
    # claimant receives it. Both sides need a real attribute slot.
    mechanics["attributes"]["ration"] = {
        "label": "ration", "kind": "integer", "default": 40,
        "minimum": 0, "maximum": 10 ** 6, "unit": "ration"}
    mechanics["actions"]["share_rations"] = {
        "label": "Share rations", "minutes": 1,
        "reviewed_allocation": {
            "version": 1, "resource_attribute": "ration",
            "resource_unit": "ration", "stock_ticks": 40,
            "capacity_ticks": 40, "policy": "max_min",
            "claimants": [{"claimant_key": "character:mira",
                           "demand_ticks": 20, "capacity_ticks": 20}],
        },
    }
    mechanics["actions"]["share_only"] = {
        "label": "Share only", "minutes": 1,
        "reviewed_composition": {
            "version": 1, "recipe_id": "share-only",
            "nodes": [
                {"node_id": "share_rations", "operation": "allocation",
                 "minutes": 1, "writes": ["ration"]},
            ],
            "edges": [],
            "max_total_minutes": 60,
        },
    }
    return world


def test_a_production_led_composition_persists_through_a_real_saved_turn(monkeypatch):
    world, _ = fixture()
    _composition_world(world)
    sid = create_session(world, make_opening())["session_id"]
    before = dict(get_session(sid)["world_state"].entity_attributes["character:lyra"])
    before_ore = before.get("ore")
    before_skill = before.get("skill")

    _wire(monkeypatch)
    client = TestClient(main_module.app)
    saved = client.post(f"/api/sessions/{sid}/turns",
                        json={"player_action": "Forge", "request_id": "u12-forge"})
    assert saved.status_code == 200, saved.text
    body = saved.json()["world_state"]
    state = WorldState.model_validate(body)
    after = state.entity_attributes["character:lyra"]

    assert state.schema_version == CURRENT_WORLD_STATE_SCHEMA_VERSION
    # The chain really settled: ore was consumed and skill advanced.
    assert after["ore"] == before_ore - 2
    assert after["skill"] == before_skill + 50
    # Production credited iron as part of the same commit.
    assert after["iron"] >= 10

    # Persistence must match the response exactly; the run is the record.
    assert get_session(sid)["world_state"].model_dump(mode="json") == body


def test_a_replayed_composition_turn_is_refused(monkeypatch):
    world, _ = fixture()
    _composition_world(world)
    sid = create_session(world, make_opening())["session_id"]
    _wire(monkeypatch)
    client = TestClient(main_module.app)

    first = client.post(f"/api/sessions/{sid}/turns",
                        json={"player_action": "Forge", "request_id": "u12-forge-dup"})
    assert first.status_code == 200, first.text
    body = first.json()["world_state"]

    duplicate = client.post(f"/api/sessions/{sid}/turns",
                            json={"player_action": "Forge", "request_id": "u12-forge-dup"})
    assert duplicate.status_code == 409
    assert get_session(sid)["world_state"].model_dump(mode="json") == body


def test_the_composition_bills_its_own_stage_sum_not_the_action_slot(monkeypatch):
    """Records a real inconsistency rather than asserting it away.

    The action slot declares 6 minutes, but the recipe's stages total 8
    (production 3 + evolution 5). The executor now reports
    composed.result.elapsed_minutes, so the persisted clock advances by 8 and the
    action slot's own ``minutes`` is not consulted at all.

    Which value is authoritative is an architecture decision: either the slot is
    a ceiling the recipe must fit inside, or the slot is decorative for
    composition actions and the stage sum wins. Both are defensible; silently
    accepting one is not. This test pins the behaviour that exists today so the
    decision cannot change unnoticed.
    """
    world, _ = fixture()
    _composition_world(world)
    sid = create_session(world, make_opening())["session_id"]
    before = get_session(sid)["world_state"]
    before_minutes = (before.day_index - 1) * 1440 + before.minute_of_day

    _wire(monkeypatch)
    client = TestClient(main_module.app)
    saved = client.post(f"/api/sessions/{sid}/turns",
                        json={"player_action": "Forge", "request_id": "u12-forge-time"})
    assert saved.status_code == 200, saved.text
    after = WorldState.model_validate(saved.json()["world_state"])
    after_minutes = (after.day_index - 1) * 1440 + after.minute_of_day
    elapsed = after_minutes - before_minutes

    # Current behaviour: the stage sum is charged (3 + 5) and the slot's 6 is
    # ignored. Change this assertion only together with a decision about which
    # value should win.
    assert elapsed == 8
    # The authored slot is genuinely different, so this is not a coincidence.
    slot_minutes = world.world_bible.mechanics["actions"]["forge"]["minutes"]
    assert slot_minutes == 6


def test_an_evolution_only_composition_reaches_a_real_save(monkeypatch):
    """The evolution branch of the executor must also run, not just parse.

    This mirrors the production case deliberately. A branch that parses and has
    engine-level tests can still crash on the real path, which is exactly what
    happened to production; so each operation reachable from reviewed
    configuration gets its own end-to-end assertion.
    """
    world, _ = fixture()
    _composition_world(world)
    sid = create_session(world, make_opening())["session_id"]
    before = dict(get_session(sid)["world_state"].entity_attributes["character:lyra"])
    before_skill = before.get("skill")

    _wire(monkeypatch)
    client = TestClient(main_module.app)
    saved = client.post(f"/api/sessions/{sid}/turns",
                        json={"player_action": "Train only",
                              "request_id": "u12-train-only"})
    assert saved.status_code == 200, saved.text
    state = WorldState.model_validate(saved.json()["world_state"])
    after = state.entity_attributes["character:lyra"]
    # 10 per minute over 5 minutes, from the reviewed rate.
    assert after["skill"] == before_skill + 50
    assert get_session(sid)["world_state"].model_dump(mode="json") == \
        state.model_dump(mode="json")


def test_an_allocation_only_composition_reaches_a_real_save(monkeypatch):
    """The last executable branch: allocation through the real saved path.

    The acting character holds the stock and a reviewed claimant receives it, so
    both sides need a real attribute slot. Those slots come from the reviewed
    attribute defaults at initial-state time, which is how a real world would
    provide them - not by rewriting a stored session.
    """
    world, _ = fixture()
    _composition_world(world)
    sid = create_session(world, make_opening())["session_id"]
    initial = get_session(sid)["world_state"]
    # The reviewed default applies to every entity that has the slot, so both
    # start at 40. The settlement must still move exactly 20 across.
    assert initial.entity_attributes["character:lyra"]["ration"] == 40
    assert initial.entity_attributes["character:mira"]["ration"] == 40

    _wire(monkeypatch)
    client = TestClient(main_module.app)
    saved = client.post(f"/api/sessions/{sid}/turns",
                        json={"player_action": "Share only",
                              "request_id": "u12-share-only"})
    assert saved.status_code == 200, saved.text
    state = WorldState.model_validate(saved.json()["world_state"])
    values = state.entity_attributes
    # The holder paid 20 and the recipient received 20: a real transfer.
    assert values["character:lyra"]["ration"] == 20
    assert values["character:mira"]["ration"] == 60
    assert get_session(sid)["world_state"].model_dump(mode="json") == \
        state.model_dump(mode="json")
