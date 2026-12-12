"""U12 real reviewed V2 multi-resource production, no external providers."""
from copy import deepcopy
from dataclasses import replace

import pytest
from fastapi.testclient import TestClient

from app import main as main_module
from app.repositories.sessions import create_session, get_session
from app.repositories.composition_audits import read_composition_audit
from app.schemas import WorldDefinition, WorldState
from app.services.action_executor import ActionExecutor
from app.services.rule_engine import RulePackage, ReviewedProductionActionRule
from app.services.ure_production_adapter import (
    reviewed_plan, probe_reviewed_multi_rule, build_replay_identity,
    plan_digest, settle_production, project_multi_production,
)
from app.services.ure_recipe_capabilities import build_recipe_capabilities
from app.services.ure_production_batches import ProductionResult
from app.services.world_profile import resolve_world_profile
from test_player_relationship_evidence import make_world, opening
from test_ure2_u10_composition_complete import _attr
from test_ure2_u11_recipe_consumers import FakeJev, wire, absolute
from test_ure_production_saved_turn import _wire
from test_world_review_lifecycle import api  # noqa: F401

ACTOR = "character:hero"
RESOURCES = {"steel", "power", "parts", "vehicle", "waste"}


def manufacturing_mechanics(*, waste_capacity=20, steel=20, power=20, gate=None):
    attrs = {
        "steel": _attr("steel", steel, 0, 100, "kg"),
        "power": _attr("power", power, 0, 100, "kwh"),
        "parts": _attr("parts", 20, 0, 100, "piece"),
        "vehicle": _attr("vehicle", 0, 0, 20, "car"),
        "waste": _attr("waste", 0, 0, waste_capacity, "kg"),
        "skill": _attr("skill", 10, 0, 1000, "point"),
    }
    rule = {
        "label": "Assemble vehicle", "minutes": 12,
        "reviewed_production": {
            "version": 2, "conversion_ref": "assemble", "minutes_per_batch": 4,
            "requested_batches": 3,
            "outcomes": [{
                "grade": "standard", "weight": 10000,
                "inputs": [
                    {"attribute": "steel", "unit": "kg", "amount": 3, "loss": 1},
                    {"attribute": "power", "unit": "kwh", "amount": 2},
                    {"attribute": "parts", "unit": "piece", "amount": 1},
                ],
                "outputs": [
                    {"attribute": "vehicle", "unit": "car", "amount": 2, "kind": "primary"},
                    {"attribute": "waste", "unit": "kg", "amount": 1, "kind": "byproduct"},
                ],
            }],
        },
    }
    if gate is not None:
        attrs["licensed"] = {"label": "licensed", "kind": "boolean", "default": gate}
        rule["conditions"] = [{"role": "actor", "attribute": "licensed", "op": "eq", "value": True}]
    return {"version": 1, "attributes": attrs, "actions": {
        "assemble": rule,
        "develop": {"label": "Train", "minutes": 5, "reviewed_evolution": {
            "version": 1, "owner_key": ACTOR, "attribute": "skill", "unit": "point",
            "lower_ticks": 0, "upper_ticks": 1000, "rate_ticks_per_minute": 10,
            "direction": "increase",
        }},
    }}


def manufacturing_world(**kwargs):
    world = make_world()
    world.title = "Synthetic multi-resource factory"
    world.world_bible.mechanics = manufacturing_mechanics(**kwargs)
    return WorldDefinition.model_validate(world.model_dump(mode="json"))


def manufacturing_graph():
    return {"version": 2, "recipe_id": "manufacturing-workflow",
            "nodes": [{"node_id": "build", "capability_id": "assemble"},
                      {"node_id": "train", "capability_id": "develop"}],
            "edges": [["build", "train"]]}


def expected(before, count):
    old = before.entity_attributes[ACTOR]
    return {**old, "steel": old["steel"] - 3 * count,
            "power": old["power"] - 2 * count, "parts": old["parts"] - count,
            "vehicle": old["vehicle"] + 2 * count, "waste": old["waste"] + count}


def create_test_session(monkeypatch, **kwargs):
    monkeypatch.setenv("EDEN_BUDGET_ENABLED", "false")
    sid = create_session(manufacturing_world(**kwargs), opening())["session_id"]
    saved = get_session(sid)
    return sid, saved["world"], saved["world_state"]


def post(client, sid, world, before, saved_scope, body, request_id):
    if saved_scope:
        return client.post(f"/api/sessions/{sid}/turns", json={**body, "request_id": request_id})
    return client.post("/api/game/turn", json={**body, "world": world.model_dump(mode="json"),
                       "world_state": before.model_dump(mode="json")})


def options(client, sid, world, state, saved_scope):
    response = (client.get(f"/api/sessions/{sid}/action-options") if saved_scope else
                client.post("/api/game/action-options", json={"world": world.model_dump(mode="json"),
                            "world_state": state.model_dump(mode="json")}))
    assert response.status_code == 200, response.text
    return response.json()["options"]


@pytest.mark.parametrize("saved_scope", [True, False])
@pytest.mark.parametrize("capacity,count", [(20, 3), (2, 2)])
@pytest.mark.parametrize("natural",[False,True])
def test_actual_structured_production_conserves_all_channels(api, monkeypatch, saved_scope, capacity, count, natural):
    sid, world, before = create_test_session(monkeypatch, waste_capacity=capacity)
    _wire(monkeypatch)
    client = TestClient(main_module.app)
    selection = next(o for o in options(client, sid, world, before, saved_scope)
                     if o["selection"]["action_id"] == "assemble")
    assert selection["minutes_are_limit"] is True
    submitted=selection["selection"]
    if natural:
        from test_structured_actions import natural_confirmation
        submitted=natural_confirmation(client,world,before.model_dump(mode="json"),
            selection,sid=sid if saved_scope else None)
    # Observe the real F2 handler, not a synthetic receipt: a constrained
    # settlement must be accepted as partial before F3 independently verifies it.
    original = ActionExecutor.execute
    observed = []
    def capture(self, context, request, proposal, precondition_result):
        result = original(self, context, request, proposal, precondition_result)
        if request.intent == "Assemble vehicle":
            observed.append(result)
        return result
    monkeypatch.setattr(ActionExecutor, "execute", capture)
    result = post(client, sid, world, before, saved_scope,
                  {"structured_action": submitted}, "u12-multi")
    assert result.status_code == 200, result.text
    after = WorldState.model_validate(result.json()["world_state"])
    execution, = observed
    assert execution.status == "accepted"
    assert execution.outcome == ("success" if count == 3 else "partial")
    receipt = execution.production_receipt
    assert type(receipt) is ProductionResult
    assert receipt.outcome == execution.outcome
    assert receipt.probe.batches == len(receipt.batches) == count
    assert receipt.probe.minutes == execution.consumed_minutes == 4 * count
    assert receipt.before.requested_batches == 3
    assert receipt.identity_digest
    assert "production_receipt" not in execution.model_dump()
    assert after.entity_attributes[ACTOR] == expected(before, count)
    assert absolute(after) - absolute(before) == 4 * count
    assert after.turn_index == before.turn_index + 1
    for key in before.entity_attributes:
        if key != ACTOR:
            assert after.entity_attributes[key] == before.entity_attributes[key]
    assert get_session(sid)["world_state"] == (after if saved_scope else before)
    if saved_scope:
        duplicate = post(client, sid, world, after, True,
                         {"structured_action": submitted}, "u12-multi")
        assert duplicate.status_code == 409
        assert get_session(sid)["world_state"] == after


@pytest.mark.parametrize("saved_scope", [True, False])
def test_actual_dynamic_multi_production_then_evolution(api, monkeypatch, saved_scope):
    sid, world, before = create_test_session(monkeypatch)
    package = resolve_world_profile(world.world_bible).rule_package
    caps = build_recipe_capabilities(world, before, package, actor_key=ACTOR)
    assert set(caps["assemble"].writes) == {f"{ACTOR}.{k}" for k in RESOURCES}
    fake = FakeJev(manufacturing_graph())
    wire(monkeypatch, fake)
    client = TestClient(main_module.app)
    preview = post(client, sid, world, before, saved_scope,
                   {"player_action": "设计一套生产工序"}, "u12-multi-preview")
    assert preview.status_code == 200, preview.text
    offer = preview.json()["recipe_proposal"]
    assert offer and offer["recipe_id"] == "manufacturing-workflow"
    planned = WorldState.model_validate(preview.json()["world_state"])
    assert planned.entity_attributes == before.entity_attributes
    assert absolute(planned) == absolute(before) and planned.turn_index == before.turn_index
    assert get_session(sid)["world_state"] == before
    settled = post(client, sid, world, planned, saved_scope,
                   {"structured_action": offer["selection"]}, "u12-multi-confirm")
    assert settled.status_code == 200, settled.text
    after = WorldState.model_validate(settled.json()["world_state"])
    assert after.entity_attributes[ACTOR] == {**expected(before, 3), "skill": 60}
    assert absolute(after) - absolute(before) == 17
    assert len(fake.calls) == 1
    if saved_scope:
        assert get_session(sid)["world_state"] == after
        audit = read_composition_audit(sid, after.turn_index)
        assert audit and audit.body()["version"] == 3
        assert {r.operation for r in audit.receipts} == {"production", "evolution"}
    else:
        assert get_session(sid)["world_state"] == before


@pytest.mark.parametrize("defect", ["steel", "power", "capacity", "condition"])
def test_blocked_multi_production_is_not_offered_or_applied(api, monkeypatch, defect):
    kwargs = {"steel": {"steel": 2}, "power": {"power": 1}, "capacity": {"waste_capacity": 0},
              "condition": {"gate": False}}[defect]
    sid, world, before = create_test_session(monkeypatch, **kwargs)
    _wire(monkeypatch)
    client = TestClient(main_module.app)
    assert not any(o["selection"]["action_id"] == "assemble"
                   for o in options(client, sid, world, before, True))
    response = post(client, sid, world, before, True,
                    {"player_action": "Assemble vehicle"}, "u12-multi-blocked")
    assert response.status_code in (200, 409), response.text
    after = get_session(sid)["world_state"]
    assert after.entity_attributes == before.entity_attributes
    assert absolute(after) == absolute(before)
    assert not any(e.event_type == "rule_action" for e in after.events)


def test_f3_refuses_forged_multi_output_after_real_f2(api, monkeypatch):
    sid, world, before = create_test_session(monkeypatch)
    _wire(monkeypatch)
    original = ActionExecutor.execute
    def forged(self, context, request, proposal, precondition_result):
        result = original(self, context, request, proposal, precondition_result)
        if result.status == "accepted" and request.intent == "Assemble vehicle":
            candidate = result.candidate_state.model_copy(deep=True)
            candidate.entity_attributes[ACTOR]["vehicle"] += 1
            return result.model_copy(update={"candidate_state": candidate})
        return result
    monkeypatch.setattr(ActionExecutor, "execute", forged)
    response = post(TestClient(main_module.app), sid, world, before, True,
                    {"player_action": "Assemble vehicle"}, "u12-multi-forged")
    assert response.status_code in (200, 409), response.text
    after = get_session(sid)["world_state"]
    assert after.entity_attributes == before.entity_attributes
    assert absolute(after) == absolute(before)
    assert not any(e.event_type == "rule_action" for e in after.events)


@pytest.mark.parametrize("saved_scope", [True, False])
@pytest.mark.parametrize("defect", ["missing_receipt", "wrong_identity", "wrong_minutes"])
def test_f3_refuses_forged_partial_production_receipt(api, monkeypatch, saved_scope, defect):
    sid, world, before = create_test_session(monkeypatch, waste_capacity=2)
    _wire(monkeypatch)
    original = ActionExecutor.execute
    witnessed = []

    def forged(self, context, request, proposal, precondition_result):
        result = original(self, context, request, proposal, precondition_result)
        if request.intent == "Assemble vehicle":
            # Prove F2 actually settled the partial production before corrupting it.
            assert result.status == "accepted" and result.outcome == "partial"
            assert type(result.production_receipt) is ProductionResult
            witnessed.append(result)
            if defect == "missing_receipt":
                updates = {"production_receipt": None}
            elif defect == "wrong_identity":
                updates = {"production_receipt": replace(
                    result.production_receipt, identity_digest="0" * 64)}
            else:
                updates = {"consumed_minutes": result.consumed_minutes + 1}
            return result.model_copy(update=updates)
        return result

    monkeypatch.setattr(ActionExecutor, "execute", forged)
    client = TestClient(main_module.app)
    selection = next(o["selection"] for o in options(client, sid, world, before, saved_scope)
                     if o["selection"]["action_id"] == "assemble")
    response = post(client, sid, world, before, saved_scope,
                    {"structured_action": selection}, "u12-forged-partial")
    assert len(witnessed) == 1
    assert response.status_code in (200, 409), response.text
    after = (WorldState.model_validate(response.json()["world_state"])
             if response.status_code == 200 else before)
    assert after.entity_attributes == before.entity_attributes
    assert absolute(after) == absolute(before)
    assert not any(e.event_type == "rule_action" for e in after.events)
    persisted = get_session(sid)["world_state"]
    assert persisted.entity_attributes == before.entity_attributes
    assert absolute(persisted) == absolute(before)
    assert not any(e.event_type == "rule_action" for e in persisted.events)


@pytest.mark.parametrize("defect", ["missing_attribute", "unit", "duplicate", "loss", "role", "mixed_version"])
def test_invalid_multi_rule_is_rejected_at_package_load(defect):
    raw = manufacturing_mechanics()
    spec = raw["actions"]["assemble"]["reviewed_production"]
    outcome = spec["outcomes"][0]
    if defect == "missing_attribute":
        del raw["attributes"]["waste"]
    elif defect == "unit":
        outcome["inputs"][1]["unit"] = "wrong"
    elif defect == "duplicate":
        outcome["inputs"].append(deepcopy(outcome["inputs"][0]))
    elif defect == "loss":
        outcome["inputs"][0]["loss"] = 4
    elif defect == "role":
        outcome["outputs"][0]["attribute"] = "steel"
        outcome["outputs"][0]["unit"] = "kg"
    else:
        spec["input_attribute"] = "steel"
    with pytest.raises(ValueError):
        RulePackage.model_validate(raw)


def test_grade_specific_waste_and_quality_replay():
    raw = manufacturing_mechanics()
    spec = raw["actions"]["assemble"]["reviewed_production"]
    spec["outcomes"][0]["weight"] = 4000
    high = deepcopy(spec["outcomes"][0])
    high.update(grade="high", weight=4000)
    high["outputs"][0]["amount"] = 3
    failure = {"grade": "executed_failure", "weight": 2000,
               "inputs": [{"attribute": "steel", "unit": "kg", "amount": 2, "loss": 1}],
               "outputs": [{"attribute": "waste", "unit": "kg", "amount": 1, "kind": "byproduct"}]}
    spec["outcomes"].extend([high, failure])
    spec["failure_authorized"] = True
    package = RulePackage.model_validate(raw)
    rule = package.actions["assemble"]
    assert isinstance(rule, ReviewedProductionActionRule)
    plan = reviewed_plan(rule.reviewed_production, package.attributes)
    inventory = {key: package.attributes[key].default for key in RESOURCES}
    assert probe_reviewed_multi_rule(rule, package.attributes, inventory, ACTOR).batches == 3
    seen = set()
    for i in range(100):
        identity = build_replay_identity(world_id="synthetic", scope=("saved", "test"),
            attempt_id=f"attempt-{i}", actor_key=ACTOR, plan=plan,
            snapshot_digest="a"*64, configuration_digest=plan_digest(plan))
        _, result = settle_production(plan, inventory, batches=1, identity=identity)
        assert result == settle_production(plan, inventory, batches=1, identity=identity)[1]
        receipt, = result.batches
        seen.add(receipt.grade)
        bucket = dict(inventory)
        project_multi_production(plan, bucket, result)
        if receipt.grade == "executed_failure":
            assert bucket == {**inventory, "steel": 18, "waste": 1}
        else:
            assert bucket == {**inventory, "steel": 17, "power": 18, "parts": 19,
                              "vehicle": 3 if receipt.grade == "high" else 2, "waste": 1}
        if len(seen) == 3:
            break
    assert seen == {"standard", "high", "executed_failure"}


def reviewed_factory(api, monkeypatch, *, long_run=False, invalid=None):
    """Genuine F5 manual review, not a synthesized in-world review receipt.

    A distinct reviewed V2 static graph binds every resource and runs production,
    project progress and training. Keep the existing contest fixture's reviewed
    contract unchanged; the factory recipe does not settle the contest.
    """
    from test_ure2_u10_composition_complete import (
        pending_world, _composition_plan, _layer,
    )
    from test_world_review_lifecycle import ok, confirm

    monkeypatch.setenv("EDEN_BUDGET_ENABLED", "false")
    draft, world, raw, _action, _proposal = pending_world(api, monkeypatch)
    mechanics = _layer(world.world_bible.mechanics)
    factory = manufacturing_mechanics()
    factory["actions"]["develop"]["reviewed_evolution"]["owner_key"] = "character:lyra"
    if long_run:
        # Fixed synthetic inventory, no injected resources during execution.
        for key in ("steel", "power", "parts"):
            factory["attributes"][key].update(default=10000, maximum=10000)
        for key in ("vehicle", "waste", "skill"):
            factory["attributes"][key]["maximum"] = 10000
        factory["actions"]["develop"]["reviewed_evolution"]["upper_ticks"] = 10000
        mechanics["attributes"]["project_progress"]["maximum"] = 10000
    mechanics["attributes"].update(factory["attributes"])
    mechanics["actions"].update(factory["actions"])
    mechanics["actions"]["plan"] = {
        "label": "Run factory", "minutes": 23,
        "reviewed_composition": {
            "version": 2, "recipe_id": "factory-workflow",
            "nodes": [
                {"node_id": "build", "rule_id": "assemble", "operation": "production",
                 "minutes": 12, "writes": sorted(RESOURCES)},
                {"node_id": "work", "rule_id": "study", "operation": "progress",
                 "minutes": 6, "writes": ["project_progress"]},
                {"node_id": "train", "rule_id": "develop", "operation": "evolution",
                 "minutes": 5, "writes": ["skill"]},
            ],
            "edges": [["build", "work"], ["work", "train"]],
            "max_total_minutes": 60,
        },
    }
    proposed = deepcopy(draft["world"])
    proposed["world_bible"]["mechanics"] = deepcopy(mechanics)
    world = WorldDefinition.model_validate(proposed)
    composition = _composition_plan(world)
    if invalid == "missing_byproduct":
        # Bind the review to the genuine graph first; then alter the proposed
        # graph. The edit endpoint must reject the stale/incomplete write set.
        proposed["world_bible"]["mechanics"]["actions"]["plan"]["reviewed_composition"]["nodes"][0]["writes"].remove("waste")
    pending = api.post(f"/api/worlds/review/{draft['draft_id']}/edit", json={
        "expected_revision_id": draft["revision"]["revision_id"],
        "world": proposed, "contest_plan": raw, "composition_plan": composition,
    })
    if invalid is not None:
        assert pending.status_code in (409, 422), pending.text
        return None
    return ok(confirm(api, ok(pending)))


def factory_expected(before, count):
    old = before.entity_attributes["character:lyra"]
    return {**old, "steel": old["steel"] - 9 * count,
            "power": old["power"] - 6 * count,
            "parts": old["parts"] - 3 * count,
            "vehicle": old["vehicle"] + 6 * count,
            "waste": old["waste"] + 3 * count,
            "skill": old["skill"] + 50 * count,
            "project_progress": old["project_progress"] + 12 * count}


@pytest.mark.parametrize("saved_scope", [True, False])
@pytest.mark.parametrize("natural",[False,True])
def test_f5_reviewed_static_multi_production_progress_and_evolution(api, monkeypatch, saved_scope, natural):
    from test_ure2_u10_composition_complete import _wire as wire_reviewed
    sid = reviewed_factory(api, monkeypatch)["session_id"]
    session = get_session(sid)
    world, before = session["world"], session["world_state"]
    wire_reviewed(monkeypatch)
    client = TestClient(main_module.app)
    offered = options(client, sid, world, before, saved_scope)
    option = next(o for o in offered if o["label"] == "Run factory")
    selection=option["selection"]
    if natural:
        from test_structured_actions import natural_confirmation
        selection=natural_confirmation(client,world,before.model_dump(mode="json"),
            option,sid=sid if saved_scope else None)
    response = post(client, sid, world, before, saved_scope,
                    {"structured_action": selection}, "factory-static")
    assert response.status_code == 200, response.text
    after = WorldState.model_validate(response.json()["world_state"])
    assert after.entity_attributes["character:lyra"] == factory_expected(before, 1)
    assert absolute(after) - absolute(before) == 23
    assert after.turn_index == before.turn_index + 1
    assert get_session(sid)["world_state"] == (after if saved_scope else before)
    if saved_scope:
        audit = read_composition_audit(sid, after.turn_index)
        assert audit and audit.status == "completed" and audit.elapsed_minutes == 23
        assert {r.operation for r in audit.receipts} == {"production", "progress", "evolution"}
        assert any(e.turn_index == after.turn_index and e.id == audit.event_id for e in after.events)


def test_f5_reviewed_factory_repeated_saved_progress_attempts(api, monkeypatch):
    """Fresh activity instances advance one durable project, not new projects."""
    from app.services.ure_progress_checkpoint import decode_checkpoints
    from test_ure2_u10_composition_complete import _wire as wire_reviewed

    sid = reviewed_factory(api, monkeypatch, long_run=True)["session_id"]
    session = get_session(sid)
    world, before = session["world"], session["world_state"]
    wire_reviewed(monkeypatch)
    client = TestClient(main_module.app)
    project_identity = None
    attempts = set()
    audit_ids = set()
    for index in range(1, 4):
        response = post(client, sid, world, before, True,
                        {"player_action": "Run factory"}, f"factory-repeat-{index}")
        assert response.status_code == 200, response.text
        body = response.json()
        assert not body["state_warnings"], (index, body["state_warnings"])
        after = WorldState.model_validate(body["world_state"])
        assert after.entity_attributes["character:lyra"] == factory_expected(before, index)
        assert absolute(after) - absolute(before) == 23 * index
        assert after.turn_index == before.turn_index + index
        records = decode_checkpoints(after.ure_progress_checkpoints_json,
                                     world_id=world.id, scope=("saved", sid))
        record, = records
        if project_identity is None:
            project_identity = record.identity
        assert record.identity == project_identity
        assert record.progress_witness == factory_expected(before, index)["project_progress"]
        assert record.last_attempt_id and record.last_attempt_id not in attempts
        attempts.add(record.last_attempt_id)
        audit = read_composition_audit(sid, after.turn_index)
        assert audit and audit.status == "completed" and audit.elapsed_minutes == 23
        assert {r.operation for r in audit.receipts} == {"production", "progress", "evolution"}
        assert audit.event_id not in audit_ids
        audit_ids.add(audit.event_id)
        assert get_session(sid)["world_state"] == after

    duplicate = post(client, sid, world, after, True,
                     {"player_action": "Run factory"}, "factory-repeat-3")
    assert duplicate.status_code == 409
    assert get_session(sid)["world_state"] == after


def test_f5_review_refuses_factory_graph_missing_byproduct(api, monkeypatch):
    assert reviewed_factory(api, monkeypatch, invalid="missing_byproduct") is None


@pytest.mark.parametrize("version", [2.0, "2", True, None])
def test_multi_production_requires_exact_integer_version(version):
    raw = manufacturing_mechanics()
    raw["actions"]["assemble"]["reviewed_production"]["version"] = version
    with pytest.raises(ValueError):
        RulePackage.model_validate(raw)
