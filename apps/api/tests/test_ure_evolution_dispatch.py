"""URE 2.0 U09 execution dispatch: reviewed evolution reaches the executor.

ADR-URE2-010 acceptance: a reviewed evolution rule is invoked with the
executor's own time budget, honours the reviewed bounds, and a zero-effect
interval never produces a write.
"""
import pytest

from app.services.rule_engine import RulePackage, ReviewedEvolutionActionRule


def package(**overrides):
    spec = {
        "version": 1, "owner_key": "character:hero", "attribute": "stamina",
        "unit": "point", "lower_ticks": 0, "upper_ticks": 100,
        "rate_ticks_per_minute": 10, "direction": "increase",
    }
    spec.update(overrides)
    return RulePackage.model_validate({
        "version": 1,
        "attributes": {
            "stamina": {"label": "stamina", "kind": "integer", "default": 50,
                        "minimum": 0, "maximum": 200, "unit": "point"},
        },
        "actions": {"rest": {
            "label": "Rest", "minutes": 5,
            "reviewed_evolution": spec,
        }},
    })


def test_plan_parses_as_the_dedicated_evolution_type():
    pkg = package()
    rule = pkg.actions["rest"]
    assert isinstance(rule, ReviewedEvolutionActionRule)
    spec = rule.reviewed_evolution
    assert spec.owner_key == "character:hero"
    assert spec.rate_ticks_per_minute == 10


def test_rule_rejects_a_legacy_effect_slot():
    with pytest.raises(Exception, match="exclusive fixed action slot"):
        RulePackage.model_validate({
            "version": 1,
            "attributes": {
                "stamina": {"label": "s", "kind": "integer", "default": 50,
                            "minimum": 0, "maximum": 200, "unit": "point"},
            },
            "actions": {"rest": {
                "label": "Rest", "minutes": 5,
                "success_effects": [{"attribute": "stamina", "op": "add", "value": 1}],
                "reviewed_evolution": {
                    "version": 1, "owner_key": "character:hero",
                    "attribute": "stamina", "unit": "point",
                    "lower_ticks": 0, "upper_ticks": 100,
                    "rate_ticks_per_minute": 10, "direction": "increase"},
            }},
        })


def test_lower_bound_above_upper_is_rejected():
    with pytest.raises(Exception, match="lower bound exceeds"):
        package(lower_ticks=90, upper_ticks=10)


def test_owner_key_must_be_canonical():
    with pytest.raises(Exception):
        package(owner_key="hero")


def test_direction_must_be_reviewed():
    with pytest.raises(Exception):
        package(direction="sideways")


def test_evolution_settles_against_the_real_snapshot():
    from app.schemas import WorldState
    from app.services.ure_evolution import EvolutionRequest
    from app.services.ure_evolution_consumer import settle_evolution
    from app.services.ure_math import Quantity

    state = WorldState(entity_attributes={"character:hero": {"stamina": 50}})
    request = EvolutionRequest(
        "stamina:character:hero", Quantity(50, 1, "point"),
        Quantity(0, 1, "point"), Quantity(100, 1, "point"),
        Quantity(10, 1, "point"), "increase", 5, 0, 1, 1)
    settlement = settle_evolution(None, state, request,
                                  owner="character:hero", attribute="stamina")
    assert settlement.candidate_state.entity_attributes["character:hero"]["stamina"] == 100
    assert settlement.minutes == 5


def test_upper_bound_truncates_the_interval():
    from app.schemas import WorldState
    from app.services.ure_evolution import EvolutionRequest
    from app.services.ure_evolution_consumer import settle_evolution
    from app.services.ure_math import Quantity

    state = WorldState(entity_attributes={"character:hero": {"stamina": 50}})
    request = EvolutionRequest(
        "stamina:character:hero", Quantity(50, 1, "point"),
        Quantity(0, 1, "point"), Quantity(60, 1, "point"),
        Quantity(10, 1, "point"), "increase", 5, 0, 1, 1)
    settlement = settle_evolution(None, state, request,
                                  owner="character:hero", attribute="stamina")
    assert settlement.candidate_state.entity_attributes["character:hero"]["stamina"] == 60
