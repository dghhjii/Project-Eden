"""URE 2.0 U10: one real F5-reviewed v2 recipe using ALL six families, saved.

This is the acceptance module for the complete remaining-U10 batch. It drives the
*actual* F5 manual-review HTTP pipeline (compile -> manual edit with contest and
composition plans -> confirm) so the contest and composition reviews are genuine,
then runs a real saved HTTP turn (no provider) whose v2 recipe settles all six
reviewed families. It proves:

- a v2 recipe binds explicit ``rule_id`` values distinct from the ``node_id`` and
  reuses one rule across two nodes;
- all six reviewed families (Check, Contest, Progress, Production, Allocation,
  Evolution) settle in one saved workshop/project turn with fresh downstream
  effects;
- the accepted turn produces typed per-node receipts and a private audit bundle,
  and a reload persists exactly what the response returned.

The world is the real U05 contest review fixture (so the contest is a genuine F5
binding) with the other five families layered on it before the manual edit.
"""
from copy import deepcopy
import json

import pytest
from fastapi.testclient import TestClient

from app import main as main_module
from app.domain.world_review import digest_text
from app.schemas import WorldDefinition, WorldState
from app.services.decision_router import ActionRoute
from app.services.mock_deepseek_client import MockDeepSeekClient
from app.services.mock_jev_client import MockJevClient
from app.services.story_director import direct_story_turn
from app.services.social_transition import run_jev_social_simulation
from app.services.ure_composition_review import (
    normalize_recipe_entry,
)
from app.repositories.sessions import get_session
from app.repositories.composition_audits import read_composition_audit
from test_completion_port import envelope

from test_ure_contest_review_binding import pending_world, SOURCE as CONTEST_SOURCE
from test_world_review_lifecycle import api, ok, confirm  # noqa: F401


@pytest.fixture(autouse=True)
def isolated_db(tmp_path, monkeypatch):
    monkeypatch.setenv("EDEN_DATABASE_PATH", str(tmp_path / "u10-all-six.db"))
    monkeypatch.setenv("EDEN_BUDGET_ENABLED", "false")


def _attr(label, default, low, high, unit):
    return {"label": label, "kind": "integer", "default": default,
            "minimum": low, "maximum": high, "unit": unit}


def _layer(mechanics):
    mechanics.setdefault("attributes", {})
    mechanics.setdefault("actions", {})
    mechanics["attributes"].update({
        "ore": _attr("ore", 100, 0, 10 ** 6, "ore"),
        "iron": _attr("iron", 0, 0, 10 ** 6, "iron"),
        "ration": _attr("ration", 40, 0, 10 ** 6, "ration"),
        "skill": _attr("skill", 10, 0, 1000, "point"),
        "project_progress": _attr("project_progress", 0, 0, 1000, "point"),
    })
    mechanics["actions"]["smelt"] = {
        "label": "Smelt", "minutes": 3,
        "reviewed_production": {
            "version": 1, "conversion_ref": "smelt",
            "input_attribute": "ore", "input_unit": "ore", "input_per_batch": 2,
            "output_attribute": "iron", "output_unit": "iron",
            "minutes_per_batch": 3, "requested_batches": 1,
            "grades": [{"grade": "standard", "weight": 10000, "yield_per_batch": 10}],
        },
    }
    mechanics["actions"]["train"] = {
        "label": "Train", "minutes": 5,
        "reviewed_evolution": {
            "version": 1, "owner_key": "character:lyra", "attribute": "skill",
            "unit": "point", "lower_ticks": 0, "upper_ticks": 1000,
            "rate_ticks_per_minute": 10, "direction": "increase",
        },
    }
    mechanics["actions"]["share_rations"] = {
        "label": "Share rations", "minutes": 1,
        "reviewed_allocation": {
            "version": 1, "resource_attribute": "ration",
            "resource_unit": "ration", "stock_ticks": 40, "capacity_ticks": 40,
            "policy": "max_min",
            "claimants": [{"claimant_key": "character:rival", "demand_ticks": 20,
                           "capacity_ticks": 20}],
        },
    }
    mechanics["actions"]["study"] = {
        "label": "Study", "minutes": 6,
        "objective_work": {
            "kind": "progress", "profile_version": "v1",
            "output_attribute": "project_progress", "output_unit": "point",
            "base_rate": 2, "efficiency_bp": 10000, "compatibility_bp": 10000,
            "parameter_source": "reviewed_setting", "source_note": "study",
            "public_trace": True,
        },
    }
    # Reuse the genuine deterministic U04 graded-check fixture so the saved
    # composition proves Check and Contest together, not just the other families.
    from test_ure_check_settlement import graded_world
    check_world = graded_world()
    check_mechanics = check_world.world_bible.mechanics
    for key in ("aptitude", "gear_slot", "lens_slot", "owned_tool", "owned_lens",
                "readiness", "focus", "permitted", "energy", "progress"):
        mechanics["attributes"][key] = deepcopy(check_mechanics["attributes"][key])
    mechanics["actions"]["practice"] = deepcopy(check_mechanics["actions"]["practice"])
    mechanics["actions"]["plan"] = {
        "label": "Run workshop", "minutes": 40,
        "reviewed_composition": {
            "version": 2, "recipe_id": "workshop-day",
            "nodes": [
                {"node_id": "craft", "rule_id": "smelt", "operation": "production",
                 "minutes": 3, "writes": ["iron", "ore"]},
                {"node_id": "share", "rule_id": "share_rations",
                 "operation": "allocation", "minutes": 1, "writes": ["ration"]},
                {"node_id": "work", "rule_id": "study", "operation": "progress",
                 "minutes": 6, "writes": ["project_progress"]},
                {"node_id": "drill", "rule_id": "train", "operation": "evolution",
                 "minutes": 5, "writes": ["skill"]},
                {"node_id": "grow", "rule_id": "train", "operation": "evolution",
                 "minutes": 5, "writes": ["skill"]},
                {"node_id": "check", "rule_id": "practice", "operation": "check",
                 "minutes": 15, "writes": ["energy", "progress"]},
                # Contest family: a real directed contest action to drive the recipe.
                {"node_id": "judge", "rule_id": "contest", "operation": "contest",
                 "minutes": 2, "writes": ["contest_credits", "craft_progress",
                                          "craft_shield", "craft_carry"]},
            ],
            "edges": [["craft", "share"], ["share", "work"], ["work", "drill"],
                      ["drill", "grow"], ["grow", "check"], ["check", "judge"]],
            "max_total_minutes": 120,
        },
    }
    return mechanics


def _composition_plan(world):
    entry = normalize_recipe_entry(world, "plan", source_revision=digest_text(CONTEST_SOURCE))
    return {
        "version": 1,
        "source_revision": digest_text(CONTEST_SOURCE),
        "recipes": [{
            "rule_id": entry.rule_id, "recipe_id": entry.recipe_id,
            "spec_version": entry.spec_version,
            "recipe_digest": entry.recipe_digest,
            "dependency_digest": entry.dependency_digest,
            "bindings": [b.model_dump(mode="json") for b in entry.bindings],
            "attributes": [a.model_dump(mode="json") for a in entry.attributes],
            "evidence": [{"note": "manual composition review"}],
            "initialization_revision": entry.initialization_revision,
            "contest_review_revision": entry.contest_review_revision,
        }],
    }


SOURCE = "Workshop, training and a friendly duel by the harbor."


def _wire(monkeypatch):
    payload = {
        "turn": {"chapter": "x", "narration": "UNTRUSTED_ALL_DONE",
                 "speaker_name": "Lyra", "speaker_role": "Player",
                 "dialogue": "ok", "choices": []},
        "state_delta": {"time_advance_minutes": 0},
    }
    primary = MockDeepSeekClient([envelope(json.dumps(payload, ensure_ascii=False))])
    jev = MockJevClient(configured=False)

    async def route(request, *, runtime_metadata=None):
        # Route the exact composition label to the real local deterministic rule,
        # so the reviewed recipe actually settles through F2/F3.
        from app.services.decision_router import route_player_action
        return await route_player_action(request, runtime_metadata=runtime_metadata,
                                         jev_client=jev)

    monkeypatch.setattr(main_module, "route_player_action", route)
    monkeypatch.setattr(main_module, "direct_story_turn",
                        lambda request, **kw: direct_story_turn(
                            request, completion_client=primary, **kw))
    monkeypatch.setattr(main_module, "run_jev_social_simulation",
                        lambda *a, **k: run_jev_social_simulation(*a, jev_client=jev, **k))


@pytest.mark.parametrize("entry",["button","explicit_confirmation"])
def test_all_six_families_settle_in_a_reviewed_v2_saved_turn(api, monkeypatch, entry):
    draft, world, raw, _action, _proposal = pending_world(api, monkeypatch)
    # Layer the five additional families + the recipe on the genuine contest world.
    mechanics = world.world_bible.mechanics
    _layer(mechanics)
    proposed = deepcopy(draft["world"])
    proposed["world_bible"]["mechanics"] = deepcopy(mechanics)
    world = WorldDefinition.model_validate(proposed)
    # Install the contest review on this copy first so the composition entry can
    # bind its contest-node dependency (the edit endpoint re-installs from raw).
    from app.services.ure_contest_review_binding import (
        install_contest_review_record, prepare_contest_review_record,
        remove_contest_review_record,
    )
    contest_record = prepare_contest_review_record(world, raw, CONTEST_SOURCE)
    install_contest_review_record(world, contest_record)
    composition = _composition_plan(world)
    remove_contest_review_record(world)

    pending = ok(api.post(
        f"/api/worlds/review/{draft['draft_id']}/edit",
        json={"expected_revision_id": draft["revision"]["revision_id"],
              "world": proposed, "contest_plan": raw,
              "composition_plan": composition}))
    confirmed = ok(confirm(api, pending))
    sid = confirmed["session_id"]
    before = get_session(sid)["world_state"]
    before_lyra = dict(before.entity_attributes["character:lyra"])
    before_rival = dict(before.entity_attributes["character:rival"])

    _wire(monkeypatch)
    client = TestClient(main_module.app)
    text_request=client.post(f"/api/sessions/{sid}/turns",json={"player_action":"Run workshop",
                                                              "request_id":"u10-no-implicit-selection"})
    assert text_request.status_code==200 and text_request.json()["execution_status"]=="read_only"
    assert get_session(sid)["world_state"]==before
    catalogue=ok(client.get(f"/api/sessions/{sid}/action-options"))
    reviewed=next(o for o in catalogue["options"] if o["selection"]["action_id"]=="plan")
    selection=reviewed["selection"]
    if entry=="explicit_confirmation":
        from test_structured_actions import natural_confirmation
        selection=natural_confirmation(client,world,before.model_dump(mode="json"),reviewed,sid=sid)
    response = client.post(f"/api/sessions/{sid}/turns",
                           json={"structured_action":selection,"request_id":"u10-six-1"})
    assert response.status_code == 200, response.text

    after = WorldState.model_validate(response.json()["world_state"])
    lyra = after.entity_attributes["character:lyra"]
    rival = after.entity_attributes["character:rival"]
    assert lyra["ore"] == before_lyra["ore"] - 2
    assert lyra["iron"] >= 10
    assert lyra["ration"] == before_lyra["ration"] - 20
    assert rival["ration"] == before_rival["ration"] + 20
    assert lyra["skill"] == before_lyra["skill"] + 100
    assert lyra["project_progress"] > 0
    assert lyra["energy"] == before_lyra["energy"] - 2
    assert lyra["progress"] == before_lyra["progress"] + 2
    assert get_session(sid)["world_state"].model_dump(mode="json") == \
        response.json()["world_state"]

    audit = read_composition_audit(sid, 1)
    assert audit is not None
    assert audit.spec_version == 2 and audit.status == "completed"
    assert {r.operation for r in audit.receipts} >= {
        "check", "contest", "progress", "production", "allocation", "evolution"}
    evolution = [r for r in audit.receipts if r.operation == "evolution"]
    assert {r.node_id for r in evolution} == {"drill", "grow"}
    assert {r.rule_id for r in evolution} == {"train"}
    check_receipt = next(r for r in audit.receipts if r.operation == "check")
    assert check_receipt.grade == "partial"
