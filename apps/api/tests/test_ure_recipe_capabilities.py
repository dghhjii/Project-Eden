"""U11 capability catalogue is derived only from live reviewed U07/U08/U09 rules."""
from app.schemas import WorldDefinition, WorldState
from app.services.rule_engine import (
    RulePackage, ProductionSpec, ProductionGrade, AllocationSpec, AllocationClaimant,
    EvolutionSpec, ReviewedProductionActionRule, ReviewedAllocationActionRule,
    ReviewedEvolutionActionRule,
)
from app.services.ure_recipe_capabilities import build_recipe_capabilities


def _world_state(*, ore=8, smithing=20):
    world = WorldDefinition.model_construct(id="world-1")
    state = WorldState.model_construct(entity_attributes={
        "character:hero": {"ore": ore, "iron": 0, "smithing": smithing},
        "faction:smiths": {"iron": 0},
    })
    production = ReviewedProductionActionRule.model_construct(
        label="Smelt ore", minutes=60,
        reviewed_production=ProductionSpec.model_construct(
            version=1, conversion_ref="ore-smelt",
            input_attribute="ore", input_unit="ore", input_per_batch=2,
            output_attribute="iron", output_unit="ingot", output_per_batch=1,
            minutes_per_batch=30, requested_batches=2,
            grades=[ProductionGrade.model_construct(
                grade="standard", weight=10000, yield_per_batch=1,
            )],
        ),
    )
    allocation = ReviewedAllocationActionRule.model_construct(
        label="Distribute iron", minutes=1,
        reviewed_allocation=AllocationSpec.model_construct(
            version=1, resource_attribute="iron", resource_unit="ingot",
            stock_ticks=100, capacity_ticks=50, policy="priority",
            claimants=[
                AllocationClaimant.model_construct(
                    claimant_key="character:hero", demand_ticks=20, capacity_ticks=20,
                    eligible=True,
                ),
                AllocationClaimant.model_construct(
                    claimant_key="faction:smiths", demand_ticks=30, capacity_ticks=30,
                    eligible=True,
                ),
            ],
        ),
    )
    evolution = ReviewedEvolutionActionRule.model_construct(
        label="Improve smithing", minutes=60,
        reviewed_evolution=EvolutionSpec.model_construct(
            version=1, owner_key="character:hero", attribute="smithing", unit="point",
            lower_ticks=0, upper_ticks=100, rate_ticks_per_minute=1,
            rate_scale=1, direction="increase",
        ),
    )
    package = RulePackage.model_construct(actions={
        "smelt": production, "distribute": allocation, "train": evolution,
        "untrusted": object(),
    })
    return world, state, package


def test_only_live_actor_eligible_reviewed_capabilities_are_exposed():
    world, state, package = _world_state()
    caps = build_recipe_capabilities(world, state, package, actor_key="character:hero")
    assert set(caps) == {"smelt", "distribute", "train"}
    assert caps["smelt"].operation == "production"
    assert caps["smelt"].minutes == 60
    assert caps["smelt"].max_repeat == 1
    assert caps["smelt"].writes == ("character:hero.iron", "character:hero.ore")
    assert caps["distribute"].operation == "allocation"
    assert caps["distribute"].time_mode == "instant"
    assert set(caps["distribute"].writes) == {
        "character:hero.iron", "faction:smiths.iron",
    }
    assert caps["train"].operation == "evolution"
    assert caps["train"].writes == ("character:hero.smithing",)


def test_unavailable_production_stock_and_evolution_boundary_remove_capability():
    world, state, package = _world_state(ore=1, smithing=100)
    caps = build_recipe_capabilities(world, state, package, actor_key="character:hero")
    assert "smelt" not in caps
    assert "train" not in caps
    assert "distribute" in caps


def test_evolution_owned_by_another_actor_is_not_exposed():
    world, state, package = _world_state()
    evolution = package.actions["train"].model_copy(update={
        "reviewed_evolution": package.actions["train"].reviewed_evolution.model_copy(
            update={"owner_key": "character:other"}
        )
    })
    package = RulePackage.model_construct(actions={**package.actions, "train": evolution})
    caps = build_recipe_capabilities(world, state, package, actor_key="character:hero")
    assert "train" not in caps


def test_non_reviewed_and_untrusted_rules_are_never_model_capabilities():
    world, state, package = _world_state()
    caps = build_recipe_capabilities(world, state, package, actor_key="character:hero")
    assert "untrusted" not in caps
