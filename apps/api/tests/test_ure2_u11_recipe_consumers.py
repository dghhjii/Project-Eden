"""U11 actual player and F6 consumers with fake JEV and disposable state/SQLite."""
from copy import deepcopy
from contextlib import contextmanager
import sqlite3
from dataclasses import replace
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app import main as main_module
from app.repositories.sessions import get_session, create_session, append_turn
from app.database import get_database_path
from app.repositories import sessions as sessions_repo
from app.services.ure_recipe_preview_usage import load_pending
from app.repositories.composition_audits import read_composition_audit
from app.schemas import WorldState, StoryTurn, StateDelta, CacheMetrics
from app.services import decision_router, jev_simulation
from app.services.jev_port import JevResult, prepare_jev_batch
from app.services.ure_recipe_bridge import RECIPE_QUESTION
from app.services.ure_npc_recipe import NPC_RECIPE_QUESTION
from app.services.state_transition import StateTransitionService
from test_local_npc_planner import due, propose, setup
from test_local_npc_behavior import at_boundary, offline  # noqa: F401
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


def sql_snapshot():
    with sqlite3.connect(get_database_path().as_uri() + "?mode=ro", uri=True) as con:
        return tuple(con.iterdump())


@contextmanager
def strict_preview_connections(monkeypatch):
    # This asserts the actual production repository opens only the readonly
    # connection, not merely that it later rolled back a mutation.
    original = sessions_repo.get_connection
    @contextmanager
    def checked(*, read_only=False):
        assert read_only, "preview opened a writable SQLite connection"
        with original(read_only=True) as con:
            assert con.execute("PRAGMA query_only").fetchone()[0] == 1
            yield con
            assert con.total_changes == 0
    with monkeypatch.context() as patch:
        patch.setattr(sessions_repo, "get_connection", checked)
        patch.setattr(main_module, "append_turn", lambda *a, **kw: pytest.fail("preview attempted a turn commit"))
        patch.setattr(main_module, "retrieve_source_context", lambda *a, **kw: pytest.fail("preview used writable retrieval"))
        yield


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

    sql_before = sql_snapshot()
    with strict_preview_connections(monkeypatch):
        planned = call(before, {"player_action": "设计一套生产工序"}, "u11-plan")
    assert sql_snapshot() == sql_before
    assert planned.status_code == 200, planned.text
    preview = planned.json()["recipe_proposal"]
    assert preview and preview["recipe_id"] == "new-workflow"
    assert len(fake.calls) == 1 and RECIPE_QUESTION in fake.calls[0]
    planning = WorldState.model_validate(planned.json()["world_state"])
    assert_no_simulated_effect(before, planning)
    assert planning.turn_index == before.turn_index
    assert planned.json()["recipe_usage"]["pending_calls"] == 1
    assert planning.model_usage_total_calls == before.model_usage_total_calls + int(not saved_scope)
    if saved_scope:
        assert planning == before
        pending, journal = load_pending(sid, get_session(sid, read_only=True))
        assert journal is not None and pending.total_calls == before.model_usage_total_calls + 1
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
    assert settled.model_usage_total_calls == before.model_usage_total_calls + 1
    assert call(settled, {"structured_action": preview["selection"]}, "u11-replay").status_code == 409
    if not saved_scope:
        assert call(planning, {"structured_action": preview["selection"]}, "u11-rewind").status_code == 409
    if saved_scope:
        assert get_session(sid)["world_state"] == settled
        pending, journal = load_pending(sid, get_session(sid, read_only=True))
        assert journal is None and pending.total_calls == settled.model_usage_total_calls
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
    sql_before = sql_snapshot()
    with strict_preview_connections(monkeypatch):
        response = TestClient(main_module.app).post(f"/api/sessions/{sid}/turns",
            json={"player_action": "制定生产计划", "request_id": "u11-refusal"})
    assert sql_snapshot() == sql_before
    assert response.status_code == 200, response.text
    assert response.json()["recipe_proposal"] is None
    after = get_session(sid)["world_state"]
    assert_no_simulated_effect(before, after)
    attempted = mode not in {"denied", "disabled"}
    assert len(fake.calls) == int(attempted)
    assert after == before
    assert response.json()["recipe_usage"]["pending_calls"] == int(attempted)


def configure_npc_recipe(world, *snapshots):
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
    for snapshot in snapshots:
        snapshot.tasks[0].title = "设计一套生产工序"
        for actor in ("character:hero", "character:mira"):
            snapshot.entity_attributes[actor] = {"ore": 100, "iron": 0, "skill": 10}


@pytest.mark.parametrize("mode", ["valid", "forged", "denied"])
def test_existing_f6_batch_admits_pending_recipe_only_through_f6(monkeypatch, mode):
    world, previous, state = due()
    configure_npc_recipe(world, previous, state)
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


def test_saved_preview_usage_survives_repeat_refusal_and_next_commit(api, monkeypatch):
    sid = _review(api, monkeypatch)["session_id"]
    before = get_session(sid)
    fake = FakeJev(graph())
    wire(monkeypatch, fake)
    observed = []
    def budget(b, *args, **kwargs):
        observed.append(b.spent_usd)
        return SimpleNamespace(allowed=True, estimated_cost_usd=0.001)
    monkeypatch.setenv("EDEN_BUDGET_ENABLED", "true")
    monkeypatch.setenv("EDEN_SESSION_BUDGET_USD", "1")
    monkeypatch.setattr(decision_router, "check_runtime_budget", budget)
    sql_before = sql_snapshot()
    client = TestClient(main_module.app)
    endpoint = f"/api/sessions/{sid}/turns"
    with strict_preview_connections(monkeypatch):
        first = client.post(endpoint, json={"player_action": "制定生产计划", "request_id": "p1"})
        assert first.status_code == 200, first.text
        replay = client.post(endpoint, json={"player_action": "制定生产计划", "request_id": "p1"})
        assert replay.status_code == 409
        second = client.post(endpoint, json={"player_action": "制定生产计划", "request_id": "p2"})
        assert second.status_code == 200, second.text
    assert sql_snapshot() == sql_before
    assert len(fake.calls) == 2 and observed[1] > observed[0]
    assert second.json()["recipe_usage"]["pending_calls"] == 2
    selection = second.json()["recipe_proposal"]["selection"]
    done = client.post(endpoint, json={"structured_action": selection, "request_id": "accept"})
    assert done.status_code == 200, done.text
    saved = get_session(sid)
    assert saved["turn_count"] == before["turn_count"] + 1
    assert saved["runtime_metadata"].total_calls == before["runtime_metadata"].total_calls + 2
    assert saved["runtime_metadata"].budget.spent_usd > 0
    assert len({e.id for e in saved["runtime_metadata"].usage_ledger[-2:]}) == 2
    assert load_pending(sid, saved)[1] is None


@pytest.mark.parametrize("saved_scope", [True, False])
@pytest.mark.parametrize("growth_feedback",[False,True])
def test_actual_npc_f6_to_math_and_audit(offline, monkeypatch, saved_scope,growth_feedback):
    world, state = setup()
    configure_npc_recipe(world, state)
    if growth_feedback:
        from test_npl3_lineage import edge
        from test_npl3_growth import feedback
        world.world_bible.entities.extend([edge("hero","mira",["skill"]),feedback("hero")])
    at_boundary(world, state)
    fake = FakeJev(graph())
    monkeypatch.setattr(jev_simulation, "JevClient", lambda: fake)
    monkeypatch.setattr(jev_simulation, "check_runtime_budget",
        lambda *a, **k: SimpleNamespace(allowed=True, estimated_cost_usd=0.001))
    opening = StoryTurn(chapter="序章", narration="开始", speaker_name="主角", speaker_role="玩家", dialogue="继续")
    async def story(*args, **kwargs):
        return opening, StateDelta(time_advance_minutes=15), "local-fallback", CacheMetrics()
    monkeypatch.setattr(main_module, "direct_story_turn", story)
    if saved_scope:
        sid = create_session(world, opening)["session_id"]
        for index in range(1, 5):
            prior = (get_session(sid)["world_state"].model_copy(update={"turn_index": index})
                     if index < 4 else state)
            assert append_turn(sid, "fixture", opening, ["fixture"] * index, prior, index - 1) == index
        state = get_session(sid)["world_state"]
        endpoint = f"/api/sessions/{sid}/turns"
    else:
        endpoint = "/api/game/turn"

    def call(snapshot, action, identity):
        payload = {"player_action": action}
        if saved_scope:
            payload["request_id"] = identity
        else:
            payload.update(world=world.model_dump(mode="json"), world_state=snapshot.model_dump(mode="json"))
        return offline.post(endpoint, json=payload)

    planned = call(state, "等待15分钟", "f6-create")
    assert planned.status_code == 200, planned.text
    accepted = WorldState.model_validate(planned.json()["world_state"])
    plan, = accepted.npc_plans
    assert plan.rationale.startswith("u11-recipe:")
    assert all(s.status == "pending" and s.progress == 0 for s in plan.steps)
    assert accepted.entity_attributes["character:mira"] == state.entity_attributes["character:mira"]
    assert len(fake.calls) == 1 and NPC_RECIPE_QUESTION in fake.calls[0]

    async def forbidden(*args, **kwargs):
        pytest.fail("NPC local math called a model or social batch")
    monkeypatch.setattr(main_module, "direct_story_turn", forbidden)
    monkeypatch.setattr(main_module, "run_jev_social_simulation", forbidden)
    completed = call(accepted, "等待", "f6-execute")
    assert completed.status_code == 200, completed.text
    after = WorldState.model_validate(completed.json()["world_state"])
    assert after.turn_index == accepted.turn_index + 1
    assert absolute(after) - absolute(accepted) == 8
    old = accepted.entity_attributes["character:mira"]
    assert after.entity_attributes["character:mira"] == {
        **old, "ore": old["ore"] - 2, "iron": old["iron"] + 10, "skill": old["skill"] + 50}
    hero=dict(accepted.entity_attributes["character:hero"])
    if growth_feedback:
        hero["skill"]+=25
    assert after.entity_attributes["character:hero"] == hero
    assert after.npc_plans[0].status == "completed"
    assert all(s.status == "completed" and s.progress == 100 for s in after.npc_plans[0].steps)
    assert after.npc_goals == accepted.npc_goals
    assert after.model_usage_total_calls == accepted.model_usage_total_calls
    if saved_scope:
        assert get_session(sid)["world_state"] == after
        audit = read_composition_audit(sid, after.turn_index)
        assert audit.body()["version"] == 5
        assert audit.integrated_npc_turn
        from app.services.ure_composition_receipts import decode_composition_audit
        legacy=replace(audit,integrated_npc_turn=False)
        from app.services.ure_composition_receipts import canonical
        raw=canonical({"body":legacy.body(),"commitment":legacy.commitment()}).decode("ascii")
        assert decode_composition_audit(raw,expected_commitment=legacy.commitment())==legacy
        assert legacy.body()["version"]==4
        assert audit.npc_plan_id == plan.id and audit.actor_key == "character:mira"
        assert {r.operation for r in audit.receipts} == {"production", "evolution"}
        from app.database import get_connection
        from app.repositories.composition_audits import validate_saved_composition_audits
        with get_connection(read_only=True) as con:
            validate_saved_composition_audits(con)


def test_f6_recipe_cannot_be_minted_by_ordinary_story_or_execute_twice(monkeypatch):
    world, previous, state = due()
    configure_npc_recipe(world, previous, state)
    monkeypatch.setattr(jev_simulation, "check_runtime_budget",
        lambda *a, **k: SimpleNamespace(allowed=True, estimated_cost_usd=0.001))
    batch, _ = propose(world, previous, state, FakeJev(graph()))
    plan, = batch.npc_plan_creations
    assert plan.rationale.startswith("u11-recipe:")
    refused, _ = StateTransitionService.apply_legacy_delta(world, state,
        StateDelta(time_advance_minutes=0, npc_plan_creations=[plan]), state.turn_index + 1)
    assert not refused.npc_plans
    unapproved, _ = StateTransitionService.apply_social_proposal(world, state,
        replace(batch, npc_recipe_admissions=()))
    assert not unapproved.npc_plans
    accepted, _ = StateTransitionService.apply_social_proposal(world, state, batch)
    outcome = StateTransitionService.apply_npc_recipe_turn(world, accepted, plan.id,
        scope=("ephemeral", "ephemeral"))
    assert outcome.status == "accepted", outcome.warnings
    replay = StateTransitionService.apply_npc_recipe_turn(world, outcome.state, plan.id,
        scope=("ephemeral", "ephemeral"))
    assert replay.status == "rejected" and replay.state == outcome.state
    stale = accepted.model_copy(deep=True)
    stale.tasks[0].status = "completed"
    refused = StateTransitionService.apply_npc_recipe_turn(world, stale, plan.id,
        scope=("ephemeral", "ephemeral"))
    assert refused.status == "rejected" and refused.state == stale
