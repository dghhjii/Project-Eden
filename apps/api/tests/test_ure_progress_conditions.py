from copy import deepcopy

import pytest

from app.services.objective_work import ObjectiveWorkSpec
from app.services.rule_engine import ActionRule, AttributeSpec, Condition, RulePackage
from app.services.ure_progress_conditions import evaluate_progress_conditions


def progress_work() -> ObjectiveWorkSpec:
    return ObjectiveWorkSpec(
        kind="progress",
        profile_version="fixture-v1",
        output_attribute="progress",
        output_unit="tick",
        base_rate=1,
        parameter_source="reviewed_setting",
        source_note="Synthetic reviewed Progress rate",
        public_trace=True,
    )


def package_with(conditions=(), *, requires_target=False) -> RulePackage:
    return RulePackage(
        attributes={
            "progress": AttributeSpec(
                label="Progress", kind="integer", default=0, minimum=0, maximum=100,
                unit="tick",
            ),
            "readiness": AttributeSpec(
                label="Readiness", kind="integer", default=0, minimum=0, maximum=100,
                unit="point",
            ),
            "enabled": AttributeSpec(
                label="Enabled", kind="boolean", default=False,
            ),
            "status": AttributeSpec(
                label="Status", kind="label", default="idle", allowed=["idle", "ready"],
            ),
        },
        actions={
            "work": ActionRule(
                label="Work",
                requires_target=requires_target,
                conditions=list(conditions),
                minutes=8,
                objective_work=progress_work(),
            )
        },
    )


def test_no_conditions_pass_without_reading_or_mutating_actor_values():
    package = package_with()
    values = {"readiness": 12}
    before = deepcopy(values)

    assert evaluate_progress_conditions(package, "work", values) is True
    assert values == before


@pytest.mark.parametrize(
    ("op", "actual", "expected", "passed"),
    [
        ("eq", 5, 5, True),
        ("eq", 4, 5, False),
        ("ne", 4, 5, True),
        ("ne", 5, 5, False),
        ("gte", 5, 5, True),
        ("gte", 4, 5, False),
        ("lte", 5, 5, True),
        ("lte", 6, 5, False),
    ],
)
def test_existing_condition_operators_match_exact_actor_semantics(op, actual, expected, passed):
    package = package_with([Condition(attribute="readiness", op=op, value=expected)])

    assert evaluate_progress_conditions(package, "work", {"readiness": actual}) is passed


@pytest.mark.parametrize(
    ("op", "actual", "expected"),
    [
        ("gte", 100, 100),
        ("lte", 0, 0),
        ("eq", 0, 0),
        ("ne", 100, 99),
    ],
)
def test_condition_boundaries_use_attribute_spec_limits(op, actual, expected):
    package = package_with([Condition(attribute="readiness", op=op, value=expected)])

    assert evaluate_progress_conditions(package, "work", {"readiness": actual}) is True


def test_multiple_conditions_are_anded_and_each_uses_its_declared_role():
    package = package_with([
        Condition(attribute="readiness", op="gte", value=50),
        Condition(attribute="enabled", op="eq", value=True),
        Condition(attribute="status", op="ne", value="idle"),
    ])

    assert evaluate_progress_conditions(
        package, "work", {"readiness": 50, "enabled": True, "status": "ready"}
    ) is True
    assert evaluate_progress_conditions(
        package, "work", {"readiness": 49, "enabled": True, "status": "ready"}
    ) is False
    assert evaluate_progress_conditions(
        package, "work", {"readiness": 50, "enabled": False, "status": "ready"}
    ) is False


def test_missing_condition_value_fails_closed_without_defaulting():
    package = package_with([Condition(attribute="readiness", op="gte", value=1)])

    assert evaluate_progress_conditions(package, "work", {}) is False


def test_unknown_rule_fails_closed():
    package = package_with([Condition(attribute="readiness", op="gte", value=1)])

    assert evaluate_progress_conditions(package, "missing", {"readiness": 1}) is False


def test_unknown_condition_attribute_fails_closed_even_for_malformed_package():
    package = package_with()
    bad_condition = Condition.model_construct(
        role="actor", attribute="unregistered", op="eq", value=1,
    )
    bad_rule = ActionRule.model_construct(
        label="Work", requires_target=False, same_location=False,
        conditions=[bad_condition], objective_work=progress_work(),
    )
    malformed = RulePackage.model_construct(
        version=1, attributes=package.attributes, actions={"work": bad_rule},
    )

    assert evaluate_progress_conditions(malformed, "work", {"unregistered": 1}) is False


@pytest.mark.parametrize("actual", ["50", True, -1, 101, None])
def test_invalid_or_out_of_range_actor_values_fail_closed(actual):
    package = package_with([Condition(attribute="readiness", op="gte", value=50)])

    assert evaluate_progress_conditions(package, "work", {"readiness": actual}) is False


def test_invalid_condition_value_fails_closed_even_for_malformed_package():
    package = package_with()
    bad_condition = Condition.model_construct(
        role="actor", attribute="readiness", op="gte", value="50",
    )
    bad_rule = ActionRule.model_construct(
        label="Work", requires_target=False, same_location=False,
        conditions=[bad_condition], objective_work=progress_work(),
    )
    malformed = RulePackage.model_construct(
        version=1, attributes=package.attributes, actions={"work": bad_rule},
    )

    assert evaluate_progress_conditions(malformed, "work", {"readiness": 60}) is False


def test_target_role_condition_is_rejected_for_actor_only_progress():
    package = package_with()
    target_rule = ActionRule.model_construct(
        label="Work",
        requires_target=True,
        same_location=False,
        conditions=[Condition(role="target", attribute="readiness", op="gte", value=50)],
        costs=[],
        success_effects=[],
        failure_effects=[],
        success_percent=100,
        minutes=8,
        objective_work=progress_work(),
    )
    malformed = RulePackage.model_construct(
        version=1, attributes=package.attributes, actions={"work": target_rule},
    )

    assert evaluate_progress_conditions(malformed, "work", {"readiness": 60}) is False


def test_non_progress_action_is_rejected():
    package = RulePackage(
        attributes={
            "progress": AttributeSpec(
                label="Progress", kind="integer", default=0, minimum=0, maximum=100,
                unit="tick",
            ),
            "readiness": AttributeSpec(
                label="Readiness", kind="integer", default=0, minimum=0, maximum=100,
                unit="point",
            ),
        },
        actions={
            "ordinary": ActionRule(
                label="Ordinary",
                conditions=[Condition(attribute="readiness", op="gte", value=1)],
            )
        },
    )

    assert evaluate_progress_conditions(package, "ordinary", {"readiness": 1}) is False


def test_input_mapping_is_unchanged_on_success_and_failure():
    package = package_with([Condition(attribute="readiness", op="gte", value=50)])
    success = {"readiness": 75}
    failure = {"readiness": 25}
    success_before = deepcopy(success)
    failure_before = deepcopy(failure)

    assert evaluate_progress_conditions(package, "work", success) is True
    assert evaluate_progress_conditions(package, "work", failure) is False
    assert success == success_before
    assert failure == failure_before



def malformed_package_with_ordered_condition(attribute_spec, condition):
    """Build the condition shape the scalar interpreter itself can evaluate.

    RulePackage's current parser separately rejects non-integer gte/lte
    conditions; model_construct isolates the helper's comparison parity with
    execute_action's same-type Python comparisons.
    """
    attributes = {
        "progress": AttributeSpec(
            label="Progress", kind="integer", default=0, minimum=0, maximum=100,
            unit="tick",
        ),
        "value": attribute_spec,
    }
    rule = ActionRule.model_construct(
        label="Work",
        requires_target=False,
        same_location=False,
        conditions=[condition],
        costs=[],
        success_effects=[],
        failure_effects=[],
        success_percent=100,
        minutes=8,
        objective_work=progress_work(),
    )
    return RulePackage.model_construct(
        version=1, attributes=attributes, actions={"work": rule},
    )


@pytest.mark.parametrize(
    ("kind", "default", "allowed", "op", "actual", "expected", "passed"),
    [
        ("label", "idle", ["idle", "ready", "waiting"], "gte", "ready", "idle", True),
        ("label", "idle", ["idle", "ready", "waiting"], "lte", "idle", "ready", True),
        ("label", "idle", ["idle", "ready", "waiting"], "gte", "idle", "ready", False),
        ("boolean", False, [], "gte", True, False, True),
        ("boolean", False, [], "lte", False, True, True),
        ("boolean", False, [], "gte", False, True, False),
    ],
)
def test_ordered_comparisons_preserve_same_typed_scalar_interpreter_semantics(
    kind, default, allowed, op, actual, expected, passed
):
    spec = AttributeSpec(
        label="Value", kind=kind, default=default, allowed=allowed,
    )
    package = malformed_package_with_ordered_condition(
        spec, Condition(attribute="value", op=op, value=expected)
    )

    assert evaluate_progress_conditions(package, "work", {"value": actual}) is passed


class TrackingValues(dict):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.checked_keys = []

    def __contains__(self, key):
        self.checked_keys.append(key)
        return super().__contains__(key)

    def __getitem__(self, key):
        self.checked_keys.append(key)
        return super().__getitem__(key)


def test_later_missing_condition_is_validated_after_earlier_well_typed_mismatch():
    package = package_with([
        Condition(attribute="readiness", op="eq", value=99),
        Condition(attribute="status", op="eq", value="ready"),
    ])
    values = TrackingValues({"readiness": 1})

    assert evaluate_progress_conditions(package, "work", values) is False
    assert "status" in values.checked_keys


def test_later_invalid_condition_is_validated_after_earlier_well_typed_mismatch():
    package = package_with([
        Condition(attribute="readiness", op="eq", value=99),
        Condition(attribute="enabled", op="eq", value=True),
    ])
    values = TrackingValues({"readiness": 1, "enabled": "true"})

    assert evaluate_progress_conditions(package, "work", values) is False
    assert "enabled" in values.checked_keys
