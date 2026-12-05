"""U11 actual player and F6 consumers with fake JEV and disposable state/SQLite."""
from copy import deepcopy
from dataclasses import replace
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app import main as main_module
from app.repositories.sessions import get_session
from app.repositories.composition_audits import read_composition_audit
from app.schemas import WorldState
from app.services import decision_router, jev_simulation
from app.services.jev_port import JevResult, prepare_jev_batch
from app.services.ure_recipe_bridge import RECIPE_QUESTION
from app.services.ure_npc_recipe import NPC_RECIPE_QUESTION
from app.services.state_transition import StateTransitionService
from test_local_npc_planner import due, propose
from test_ure2_u10_composition_matrix import _review
from test_ure2_u10_composition_complete import _attr, _layer
from test_world_review_lifecycle import api  # noqa: F401


@pytest.fixture(autouse=True)
def isolated_db(tmp_path, monkeypatch):
    monkeypatch.setenv("EDEN_DATABASE_PATH", str(tmp_path / "u11.db"))
    monkeypatch.setenv("EDEN_BUDGET_ENABLED", "false")


def graph(evolution="train"):
    return {
        "version": 2, "recipe_id": "new-workflow",
        "nodes": [{"node_id": "craft", "capability_id": "smelt"},
                  {"node_id": "grow", "capability_id": evolution}],
        "edges": [["craft", "grow"]],
    }


class FakeJev:
    model = "fake-u11"
    configured = True

    def __init__(self, payload):
        self.payload = payload
        self.calls = []

    async def evaluate(self, state, questions):
        prepare_jev_batch(state, questions)
        self.calls.append(deepcopy(questions))
        return JevResult(model=self.model,
                         answers={key: deepcopy(self.payload) if spec["type"] == "recipe" else
                                  {"type": "choice", "choice": "none", "confidence": 0}
                                  for key, spec in questions.items()},
                         usage={"input_tokens": 120, "output_tokens": 40})


def wire(monkeypatch, fake, *, allowed=True):
    async def unexpected(*args, **kwargs):
        pytest.fail("planning/explicit recipe must not call a prose or second social provider")
    monkeypatch.setattr(decision_router, "JevClient", lambda: fake)
    monkeypatch.setattr(decision_router, "check_runtime_budget",
                        lambda *a, **k: SimpleNamespace(allowed=allowed, estimated_cost_usd=0.001))
    monkeypatch.setattr(main_module, "direct_story_turn", unexpected)
    monkeypatch.setattr(main_module, "run_jev_social_simulation", unexpected)


def absolute(state):
    return (state.day_index - 1) * 1440 + state.minute_of_day


def assert_no_simulated_effect(before, after):
    for field in ("entity_attributes", "events", "npc_plans", "npc_goals", "tasks",
                  "ure_composition_checkpoints_json", "ure_progress_checkpoints_json",
                  "ure_evolution_checkpoints_json"):
        assert getattr(after, field) == getattr(before, field), field
    assert absolute(after) == absolute(before)


@pytest.mark.parametrize("saved_scope", [True, False])
def test_actual_player_propose_confirm_and_refuse_replay(api, monkeypatch, saved_scope):
    sid = _review(api, monkeypatch)["session_id"]
    session = get_session(sid)
    world, before = session["world"], session["world_state"]
    proposal = graph()
    proposal["nodes"].append({"node_id": "share", "capability_id": "share_rations"})
    proposal["edges"].append(["grow", "share"])
    fake = FakeJev(proposal)
    wire(monkeypatch, fake)
    client = TestClient(main_module.app)
    endpoint = f"/api/sessions/{sid}/turns" if saved_scope else "/api/game/turn"

    def call(state, body, identity):
        body = dict(body)
        if saved_scope:
            body["request_id"] = identity
        else:
            body.update(world=world.model_dump(mode="json"), world_state=state.model_dump(mode="json"))
        return client.post(endpoint, json=body)

    planned = call(before, {"player_action": "设计一套生产工序"}, "u11-plan")
    assert planned.status_code == 200, planned.text
    preview = planned.json()["recipe_proposal"]
    assert preview and preview["recipe_id"] == "new-workflow"
    assert len(fake.calls) == 1 and RECIPE_QUESTION in fake.calls[0]
    planning = WorldState.model_validate(planned.json()["world_state"])
    assert_no_simulated_effect(before, planning)
    assert planning.model_usage_total_calls == before.model_usage_total_calls + 1
    assert preview["selection"]["revision"] == planning.turn_index
    assert preview["selection"]["action_id"].startswith("u11-")

    forged = dict(preview["selection"], option_id="0" * 64)
    assert call(planning, {"structured_action": forged}, "u11-forged").status_code == 409
    if saved_scope:
        assert get_session(sid)["world_state"] == planning
    else:
        stale = planning.model_copy(deep=True)
        stale.entity_attributes["character:lyra"]["ore"] -= 1
        assert call(stale, {"structured_action": preview["selection"]}, "u11-stale").status_code == 409

    accepted = call(planning, {"structured_action": preview["selection"]}, "u11-accept")
    assert accepted.status_code == 200, accepted.text
    settled = WorldState.model_validate(accepted.json()["world_state"])
    old = planning.entity_attributes["character:lyra"]
    new = settled.entity_attributes["character:lyra"]
    assert new["ore"] == old["ore"] - 2
    assert new["iron"] == old["iron"] + 10
    assert new["skill"] == old["skill"] + 50
    assert new["ration"] == old["ration"] - 20
    assert settled.entity_attributes["character:rival"]["ration"] == planning.entity_attributes["character:rival"]["ration"] + 20
    assert absolute(settled) - absolute(planning) == 8
    assert len(fake.calls) == 1
    assert settled.model_usage_total_calls == planning.model_usage_total_calls
    assert call(settled, {"structured_action": preview["selection"]}, "u11-replay").status_code == 409
    if not saved_scope:
        assert call(planning, {"structured_action": preview["selection"]}, "u11-rewind").status_code == 409
    if saved_scope:
        assert get_session(sid)["world_state"] == settled
        audit = read_composition_audit(sid, settled.turn_index)
        assert audit.body()["version"] == 3
        assert audit.dynamic_proposal["recipe_id"] == "new-workflow"
        assert len(audit.receipts) == 3
        assert {r.operation for r in audit.receipts} == {"production", "allocation", "evolution"}
        assert audit.elapsed_minutes == 8


@pytest.mark.parametrize("mode", ["unknown", "authority", "cycle", "denied", "disabled"])
def test_actual_player_refusal_keeps_simulated_state(api, monkeypatch, mode):
    sid = _review(api, monkeypatch)["session_id"]
    before = get_session(sid)["world_state"]
    payload = graph()
    if mode == "unknown":
        payload["nodes"][0]["capability_id"] = "not-in-catalog"
    elif mode == "authority":
        payload["nodes"][0]["writes"] = ["character:lyra.ore"]
    elif mode == "cycle":
        payload["edges"].append(["grow", "craft"])
    fake = FakeJev(payload)
    fake.configured = mode != "disabled"
    wire(monkeypatch, fake, allowed=mode != "denied")
    response = TestClient(main_module.app).post(f"/api/sessions/{sid}/turns",
        json={"player_action": "制定生产计划", "request_id": "u11-refusal"})
    assert response.status_code == 200, response.text
    assert response.json()["recipe_proposal"] is None
    after = get_session(sid)["world_state"]
    assert_no_simulated_effect(before, after)
    attempted = mode not in {"denied", "disabled"}
    assert len(fake.calls) == int(attempted)
    assert after.model_usage_total_calls == before.model_usage_total_calls + int(attempted)


@pytest.mark.parametrize("mode", ["valid", "forged", "denied"])
def test_existing_f6_batch_admits_pending_recipe_only_through_f6(monkeypatch, mode):
    world, previous, state = due()
    # A real existing evidence-bound local task now explicitly requests a workflow.
    # Only two existing reviewed actor-local families are offered to Mira.
    template = _layer({})
    actions = {key: deepcopy(template["actions"][key]) for key in ("smelt", "train")}
    actions["train"]["reviewed_evolution"]["owner_key"] = "character:mira"
    world.world_bible.mechanics = {
        "version": 1,
        "attributes": {key: deepcopy(template["attributes"][key]) for key in ("ore", "iron", "skill")},
        "actions": actions,
    }
    for snapshot in (previous, state):
        snapshot.tasks[0].title = "设计一套生产工序"
        for actor in ("character:hero", "character:mira"):
            snapshot.entity_attributes[actor] = {"ore": 100, "iron": 0, "skill": 10}
    payload = graph()
    if mode == "forged":
        payload["nodes"][0]["capability_id"] = "contest"
    fake = FakeJev(payload)
    monkeypatch.setattr(jev_simulation, "check_runtime_budget",
                        lambda *a, **k: SimpleNamespace(allowed=mode != "denied", estimated_cost_usd=0.001))
    before = state.model_dump_json()
    batch, runtime = propose(world, previous, state, fake)
    assert batch is not None
    assert state.model_dump_json() == before
    assert len(fake.calls) == int(mode != "denied") == runtime.total_calls
    if fake.calls:
        assert NPC_RECIPE_QUESTION in fake.calls[0]
    plan, = batch.npc_plan_creations
    assert [s.action_type for s in plan.steps] == (["other", "other"] if mode == "valid"
                                                   else ["investigate", "prepare"])
    accepted, warnings = StateTransitionService.apply_social_proposal(world, state, batch)
    assert accepted.npc_plans[0].id == plan.id, warnings
    assert all(s.status == "pending" and s.progress == 0 for s in accepted.npc_plans[0].steps)
    assert accepted.entity_attributes["character:mira"] == state.entity_attributes["character:mira"]
    stale = state.model_copy(deep=True)
    stale.tasks[0].title = "changed"
    rejected, _ = StateTransitionService.apply_social_proposal(world, stale, batch)
    assert not rejected.npc_plans
