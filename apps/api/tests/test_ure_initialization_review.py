"""Actual local F5 review -> U03 -> new save -> F2/F3/F8, no real providers."""
from copy import deepcopy

import pytest

from app.schemas import WorldDefinition
from app.services.ure_math import Quantity
from app.services.world_profile import resolve_world_profile
from app.services.rule_engine import resolve_attribute_space
from test_mixed_attributes import layered_world
from test_world_review_lifecycle import api, install_mock, compile_draft, confirm, counts, ok
from test_structured_actions import saved_options, ephemeral_options, choose, saved_turn, ephemeral_turn
from test_director_opportunities import configure_api

SOURCE = "Lyra practiced in the harbor. Mira studied independently."


def review_fixture(api, monkeypatch):
    authored = layered_world().model_dump(mode="json")
    mock = install_mock(monkeypatch, authored)
    draft = ok(compile_draft(api, source=SOURCE))
    world = deepcopy(draft["world"])
    world["world_bible"]["mechanics"] = deepcopy(authored["world_bible"]["mechanics"])
    plan = {
        "version": 1, "attribute_id": "aptitude",
        "variables": [
            {"key": "character:lyra", "lower": 20, "upper": 100, "critical": True},
            {"key": "character:mira", "lower": 20, "upper": 100,
             "template": {"reference": "ordinary-study", "lower": 45, "upper": 45}},
        ],
        "constraints": [{"reference": "source-fact", "kind": "fact",
            "confidence_bp": 10000, "left": "character:lyra",
            "lower": 60, "upper": 60, "hard": True,
            "span": {"char_start": 0, "char_end": 28}}],
    }
    return draft, world, plan, mock


def edit_plan(api, draft, world, plan):
    return api.post("/api/worlds/review/" + draft["draft_id"] + "/edit", json={
        "expected_revision_id": draft["revision"]["revision_id"],
        "world": world, "calibration_plan": plan,
    })


def test_actual_named_calibration_review_start_and_resume(api, monkeypatch):
    draft, world, plan, mock = review_fixture(api, monkeypatch)
    pending = ok(edit_plan(api, draft, world, plan))
    assert pending["candidates"]["calibration"]["status"] == "review_required"
    assert counts() == (0, 0, 0, 0, 0)
    assert confirm(api, draft).status_code == 409
    assert confirm(api, pending, confirmed=False).status_code == 409
    saved = ok(confirm(api, pending))
    sid = saved["session_id"]
    state = saved["world_state"]
    assert state["entity_attributes"]["character:lyra"]["aptitude"] == 60
    assert state["entity_attributes"]["character:mira"]["aptitude"] == 45
    assert saved["world"] == pending["world"]
    from app.services.ure_initialization import read_initialization_record
    record = read_initialization_record(WorldDefinition.model_validate(saved["world"]))
    assert {item.key: item.tick for item in record.values} == {"character:lyra": 60, "character:mira": 45}
    assert all(item.lower <= item.tick <= item.upper for item in record.values)
    assert state["turn_index"] == 0
    actual_world = WorldDefinition.model_validate(saved["world"])
    bridge = resolve_attribute_space(resolve_world_profile(actual_world.world_bible).rule_package,
                                     "aptitude", actual_world.id)
    assert bridge.quantity(60) == Quantity(60, 10, "skill-point")
    assert ok(api.get("/api/sessions/" + sid))["world_state"] == state
    assert confirm(api, pending).status_code == 409
    assert api.post("/api/sessions", json={
        "world": saved["world"], "opening_turn": saved["opening_turn"],
        "source_text": SOURCE, "source_name": "原文.txt"}).status_code == 409
    assert api.post("/api/game/action-options", json={"world": saved["world"]}).status_code == 409
    fake, calls = configure_api(monkeypatch, {"time_advance_minutes": 0})
    ep_selection = choose(ephemeral_options(api, actual_world, state), "practice")
    selection = choose(saved_options(api, sid), "practice")
    ephemeral = ok(ephemeral_turn(api, actual_world, state, ep_selection))
    advanced = ok(saved_turn(api, sid, selection, "u03-practice"))
    assert ephemeral["world_state"]["entity_attributes"]["character:lyra"]["aptitude"] == 61
    assert advanced["world_state"]["entity_attributes"]["character:lyra"]["aptitude"] == 61
    assert ok(api.get("/api/sessions/" + sid))["world_state"] == advanced["world_state"]
    assert saved_turn(api, sid, selection, "u03-practice").status_code == 409
    assert len(mock.calls) == 1 and not fake.calls


@pytest.mark.parametrize("fault", ["infeasible", "underdetermined", "span", "review_flag", "foreign_record"])
def test_unresolved_or_forged_initialization_never_creates_save(api, monkeypatch, fault):
    draft, world, plan, _ = review_fixture(api, monkeypatch)
    if fault == "infeasible":
        constraint = deepcopy(plan["constraints"][0])
        constraint.update(reference="contradiction", lower=61, upper=61)
        plan["constraints"].append(constraint)
    elif fault == "underdetermined":
        plan["constraints"] = []
    elif fault == "span":
        plan["constraints"][0]["span"]["char_end"] = 999
    elif fault == "review_flag":
        plan["constraints"][0]["reviewed"] = True
    else:
        pending = ok(edit_plan(api, draft, world, plan))
        forged = deepcopy(pending["world"])
        component = next(e for e in forged["world_bible"]["entities"]
                         if e["ref"]["id"] == "ure-initialization")
        component["components"]["eden_ure_initialization"]["data"]["candidate_digest"] = "0"*64
        assert edit_plan(api, pending, forged, plan).status_code == 409
        assert counts() == (0, 0, 0, 0, 0)
        return
    response = edit_plan(api, draft, world, plan)
    if fault in ("infeasible", "underdetermined"):
        pending = ok(response)
        assert pending["candidates"]["calibration"]["status"] == fault
        assert confirm(api, pending).status_code == 409
    else:
        assert response.status_code == (422 if fault == "review_flag" else 409)
    assert counts() == (0, 0, 0, 0, 0)
