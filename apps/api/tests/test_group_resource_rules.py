from copy import deepcopy

import pytest

from app.services.group_resource_rules import (
    GroupResourceError,
    validate_group_resource_deltas,
)


def trade_inputs():
    return {
        "action_type": "trade",
        "changes": {" food ": -10, "tools": 10},
        "resources": {"food", "tools"},
        "balances": {"food": 60, "tools": 20},
        "target_changes": {"food": 10, "tools": -10},
        "target_present": True,
        "target_resources": {"food", "tools"},
        "target_balances": {"food": 30, "tools": 50},
    }


def test_trade_validates_both_sides_without_mutation_or_aliasing():
    data = trade_inputs()
    before = deepcopy(data)
    actor, target = validate_group_resource_deltas(**data)
    assert actor == {"food": -10, "tools": 10}
    assert target == {"food": 10, "tools": -10}
    actor["food"] = 0
    target["tools"] = 0
    assert data == before


@pytest.mark.parametrize(
    ("overrides", "message"),
    [
        ({"changes": {"unknown": 1}}, "势力行动的资源名称"),
        ({"changes": {"food": True}}, "势力行动的资源名称"),
        ({"changes": {"food": -21}}, "势力行动的资源名称"),
        ({"balances": {"food": 9, "tools": 20}}, "势力行动的资源名称"),
        ({"balances": {"food": 60, "tools": 95}}, "势力行动的资源名称"),
        ({"target_balances": {"food": 30, "tools": 9}}, "目标势力的资源名称"),
        ({"target_resources": None}, "目标势力的资源名称"),
        ({"target_changes": {"food": 10, "tools": True}}, "目标势力的资源名称"),
        ({"target_changes": {"food": 9, "tools": -9}}, "贸易必须"),
        ({"changes": {"food": -10}, "target_changes": {"food": 10}}, "贸易必须"),
        ({"target_present": False}, "贸易必须"),
        ({"action_type": "diplomacy"}, "只有贸易行动"),
    ],
)
def test_rejected_resource_proposal_leaves_both_inputs_unchanged(overrides, message):
    data = trade_inputs()
    data.update(overrides)
    before = deepcopy(data)
    with pytest.raises(GroupResourceError, match=message):
        validate_group_resource_deltas(**data)
    assert data == before


def test_non_trade_allows_actor_only_change():
    data = trade_inputs()
    data.update(action_type="develop", changes={"food": 20}, target_changes={},
                target_present=False, target_resources=None, target_balances=None)
    assert validate_group_resource_deltas(**data) == ({"food": 20}, {})
