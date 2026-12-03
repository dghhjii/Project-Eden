"""Local admission contract, using real rule/state/binding types.

No public admission or receipt integration is claimed before A's wiring.
"""
from dataclasses import replace

import pytest

from app.services.rule_engine import RulePackage, Condition
from app.services.ure_contest_admission import evaluate_contest_admission
from test_ure_contest_adapter import setup


def fixture(conditions=(), *, group=False):
    world, state, binding, _, _ = setup(group=group)
    raw = world.world_bible.mechanics
    raw["actions"]["contest"]["conditions"] = list(conditions)
    raw["attributes"].update({
        "permit": dict(label="Permit", kind="boolean", default=True),
        "rank": dict(label="Rank", kind="label", default="licensed",
                     allowed=["licensed", "novice"]),
    })
    package = RulePackage.model_validate(raw)
    for values in state.entity_attributes.values():
        values.update(permit=True, rank="licensed")
    return package, state, binding


def condition(attribute, op, value, role="actor"):
    return dict(attribute=attribute, op=op, value=value, role=role)


@pytest.mark.parametrize("op,wanted,expected", [
    ("eq", 10, True), ("eq", 9, False),
    ("ne", 9, True), ("ne", 10, False),
    ("gte", 10, True), ("gte", 11, False),
    ("lte", 10, True), ("lte", 9, False),
])
def test_four_integer_operators(op, wanted, expected):
    package, state, binding = fixture([condition("contest_credits", op, wanted)])
    before = state.model_dump(mode="python")
    rules = package.model_dump(mode="python")
    assert evaluate_contest_admission(package, state, binding) is expected
    assert state.model_dump(mode="python") == before
    assert package.model_dump(mode="python") == rules


@pytest.mark.parametrize("group", [False, True])
def test_and_uses_bound_owner_not_named_member_and_reads_current_state(group):
    package, state, binding = fixture([
        condition("permit", "eq", True),
        condition("rank", "ne", "novice", "target"),
        condition("contest_credits", "gte", 10, "target"),
    ], group=group)
    assert evaluate_contest_admission(package, state, binding) is True
    if group:
        state.entity_attributes["character:rival"]["rank"] = "novice"
        assert evaluate_contest_admission(package, state, binding) is True
    target = state.entity_attributes[binding.target.entity_key]
    target["rank"] = "novice"
    assert evaluate_contest_admission(package, state, binding) is False
    target["rank"] = "licensed"
    state.entity_attributes[binding.actor.entity_key]["permit"] = False
    assert evaluate_contest_admission(package, state, binding) is False
    state.entity_attributes[binding.actor.entity_key]["permit"] = True
    assert evaluate_contest_admission(package, state, binding) is True


@pytest.mark.parametrize("op", ["eq", "ne", "gte", "lte"])
@pytest.mark.parametrize("fault", ["missing", "missing_owner", "bool", "string", "bounds", "unknown_spec"])
def test_invalid_or_missing_never_passes(op, fault):
    package, state, binding = fixture([condition("contest_credits", op, 10, "target")])
    key = binding.target.entity_key
    values = state.entity_attributes[key]
    if fault == "missing":
        del values["contest_credits"]
    elif fault == "missing_owner":
        del state.entity_attributes[key]
    elif fault == "bool":
        values["contest_credits"] = True
    elif fault == "string":
        values["contest_credits"] = "10"
    elif fault == "bounds":
        values["contest_credits"] = 101
    else:
        del package.attributes["contest_credits"]
    before = state.model_dump(mode="python")
    assert evaluate_contest_admission(package, state, binding) is None
    assert state.model_dump(mode="python") == before


@pytest.mark.parametrize("reverse", [False, True])
def test_unknown_is_not_masked_by_known_mismatch(reverse):
    conditions = [
        condition("permit", "eq", False),
        condition("rank", "ne", "novice", "target"),
    ]
    if reverse:
        conditions.reverse()
    package, state, binding = fixture(conditions)
    del state.entity_attributes[binding.target.entity_key]["rank"]
    assert evaluate_contest_admission(package, state, binding) is None


@pytest.mark.parametrize("fault", ["op", "role", "wanted", "ordered_label", "raw", "unknown_label"])
def test_invalid_nested_condition_or_value(fault):
    package, state, binding = fixture([condition("rank", "ne", "novice")])
    rule = package.actions[binding.rule_id]
    original = rule.conditions[0]
    if fault == "op":
        rule.conditions[0] = original.model_copy(update={"op": "gt"})
    elif fault == "role":
        rule.conditions[0] = original.model_copy(update={"role": "member"})
    elif fault == "wanted":
        rule.conditions[0] = original.model_copy(update={"value": True})
    elif fault == "ordered_label":
        rule.conditions[0] = Condition(attribute="rank", op="gte", value="novice")
    elif fault == "raw":
        rule.conditions[0] = original.model_dump()
    else:
        state.entity_attributes[binding.actor.entity_key]["rank"] = "unknown"
    assert evaluate_contest_admission(package, state, binding) is None


@pytest.mark.parametrize("key", ["rival", "location:rival", "character: rival", "character:lyra"])
def test_invalid_or_aliased_target_ref(key):
    package, state, binding = fixture([condition("permit", "eq", True, "target")])
    state.entity_attributes[key] = {"permit": True}
    binding = replace(binding, target=replace(binding.target, entity_key=key))
    assert evaluate_contest_admission(package, state, binding) is None


def test_no_conditions_legacy_and_missing_rule():
    package, state, binding = fixture()
    assert evaluate_contest_admission(package, state, binding) is True
    assert evaluate_contest_admission(package, state, replace(binding, rule_id="absent")) is None
