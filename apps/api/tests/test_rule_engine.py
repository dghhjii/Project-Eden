import pytest
from pydantic import ValidationError

from app.services.rule_engine import (
    ActionRequest, MechanicsState, RuleActionRequest, RulePackage, execute_action,
)


def package(label="考试", resource="精力", progress="学业"):
    return RulePackage.model_validate({
        "attributes": {
            "resource": {"label": resource, "kind": "integer", "default": 40, "minimum": 0, "maximum": 100},
            "progress": {"label": progress, "kind": "integer", "default": 0, "minimum": 0, "maximum": 100},
        },
        "actions": {
            "advance": {
                "label": label,
                "conditions": [{"attribute": "resource", "op": "gte", "value": 20}],
                "costs": [{"attribute": "resource", "op": "add", "value": -20}],
                "success_effects": [{"attribute": "progress", "op": "add", "value": 10}],
                "minutes": 60,
            },
            "exchange": {
                "label": "转移",
                "requires_target": True,
                "same_location": True,
                "success_effects": [{"attribute": "resource", "op": "transfer", "value": 15}],
            },
        },
    })


def state(resource=40, target_resource=30, target_location="room"):
    return MechanicsState.model_validate({"entities": {
        "a": {"location_id": "room", "attributes": {"resource": resource}},
        "b": {"location_id": target_location, "attributes": {"resource": target_resource}},
    }})


@pytest.mark.parametrize("label,resource,progress", [
    ("考试", "精力", "学业"),
    ("职业训练", "体力", "工作技能"),
    ("法术学习", "魔力", "熟练度"),
    ("科研", "能源", "研究进度"),
    ("修炼", "灵力", "修为"),
])
def test_one_mechanism_five_genres(label, resource, progress):
    initial = state()
    before = initial.model_dump(mode="json")
    result = execute_action(package(label, resource, progress), initial,
                            ActionRequest(rule_id="advance", actor_id="a"), seed=7)
    assert result.status == "success"
    assert result.minutes == 60
    assert result.state.entities["a"].attributes == {"resource": 20, "progress": 10}
    assert result.state is not initial
    assert initial.model_dump(mode="json") == before


def test_insufficient_resource_blocks_without_mutation():
    initial = state(resource=10)
    result = execute_action(package(), initial, ActionRequest(rule_id="advance", actor_id="a"), seed=1)
    assert result.status == "blocked"
    assert result.minutes == 0
    assert result.state == initial
    assert result.state is not initial


def test_transfer_conserves_balance():
    initial = state()
    result = execute_action(package(), initial,
                            ActionRequest(rule_id="exchange", actor_id="a", target_id="b"), seed=1)
    assert result.status == "success"
    assert result.state.entities["a"].attributes["resource"] == 25
    assert result.state.entities["b"].attributes["resource"] == 45
    assert initial.entities["a"].attributes["resource"] == 40


@pytest.mark.parametrize("initial", [state(target_resource=95), state(target_location="away")])
def test_transfer_block_is_atomic(initial):
    before = initial.model_dump(mode="json")
    result = execute_action(package(), initial,
                            ActionRequest(rule_id="exchange", actor_id="a", target_id="b"), seed=1)
    assert result.status == "blocked"
    assert result.state == initial
    assert result.state is not initial
    assert initial.model_dump(mode="json") == before


def test_self_transfer_and_unknown_target_block():
    initial = state()
    for target in ("a", "missing", None):
        result = execute_action(package(), initial,
                                ActionRequest(rule_id="exchange", actor_id="a", target_id=target), seed=1)
        assert result.status == "blocked"
        assert result.state == initial


def test_failed_attempt_still_pays_cost():
    data = package().model_dump()
    data["actions"]["advance"]["success_percent"] = 0
    rule_package = RulePackage.model_validate(data)
    result = execute_action(rule_package, state(), ActionRequest(rule_id="advance", actor_id="a"), seed=42)
    assert result.status == "failure"
    assert result.state.entities["a"].attributes == {"resource": 20}


def test_seed_replays_same_outcome():
    data = package().model_dump()
    data["actions"]["advance"]["success_percent"] = 50
    rule_package = RulePackage.model_validate(data)
    request = ActionRequest(rule_id="advance", actor_id="a")
    initial = state()
    before = initial.model_dump(mode="json")

    first = execute_action(rule_package, initial, request, seed=42)
    second = execute_action(rule_package, initial, request, seed=42)

    assert first == second
    assert first.state is not initial
    assert second.state is not initial
    assert initial.model_dump(mode="json") == before


@pytest.mark.parametrize("change", ["unknown_attribute", "boolean_arithmetic", "arbitrary_code", "positive_cost"])
def test_reject_invalid_config(change):
    data = package().model_dump()
    effect = data["actions"]["advance"]["costs"][0]
    if change == "unknown_attribute":
        effect["attribute"] = "missing"
    elif change == "boolean_arithmetic":
        effect["value"] = True
    elif change == "arbitrary_code":
        effect["op"] = "exec"
    else:
        effect["value"] = 20
    with pytest.raises(ValidationError):
        RulePackage.model_validate(data)


def test_failed_effect_rolls_back_paid_cost():
    initial = state()
    initial.entities["a"].attributes["progress"] = 95
    before = initial.model_dump(mode="json")
    result = execute_action(package(), initial, ActionRequest(rule_id="advance", actor_id="a"), seed=1)
    assert result.status == "blocked"
    assert result.state == initial
    assert result.state is not initial
    assert initial.model_dump(mode="json") == before
    assert result.minutes == 0



def test_legacy_action_request_alias_remains_compatible():
    assert ActionRequest is RuleActionRequest
