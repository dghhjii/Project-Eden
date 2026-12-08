"""URE 2.0 U12: an F5-reviewed world can actually run a URE2 recipe.

U12 requires F5 compatibility. Nothing in the tree proved that, so this module
does the narrow, checkable part: take a world produced by the real F5 review
pipeline, add a reviewed composition to it, and confirm the recipe survives
resolution into the rule package and executes against the state that review
produced.

It deliberately does not claim that the review *approves* a recipe's content. See
the note at the end of the module: `reviewed_composition` is validated by
`RulePackage.model_validate` (including cycle and parallel-conflict checks since
151a0b2), but the F5 review flow itself does not inspect composition specs. That
is an open design question reported to the architect, not something a test can
settle.
"""
import pytest

from app.schemas import WorldDefinition, WorldState
from app.services.rule_engine import ReviewedCompositionActionRule
from app.services.ure_composition_states import compose_states
from app.services.ure_evolution import EvolutionRequest
from app.services.ure_math import Quantity
from app.services.world_profile import resolve_world_profile

from test_ure_initialization_review import api, review_fixture, edit_plan, confirm, ok
from test_director_opportunities import configure_api


def _composition_world(world, *, minutes=5):
    mechanics = world["world_bible"]["mechanics"]
    mechanics["attributes"]["skill"] = {
        "label": "skill", "kind": "integer", "default": 10,
        "minimum": 0, "maximum": 1000, "unit": "point"}
    mechanics["actions"]["train"] = {
        "label": "Train", "minutes": minutes,
        "reviewed_evolution": {
            "version": 1, "owner_key": "character:lyra",
            "attribute": "skill", "unit": "point",
            "lower_ticks": 0, "upper_ticks": 1000,
            "rate_ticks_per_minute": 10, "direction": "increase",
        },
    }
    mechanics["actions"]["plan"] = {
        "label": "Plan", "minutes": minutes,
        "reviewed_composition": {
            "version": 1, "recipe_id": "train-plan",
            "nodes": [
                {"node_id": "train", "operation": "evolution",
                 "minutes": minutes, "writes": ["skill"]},
            ],
            "edges": [],
            "max_total_minutes": 60,
        },
    }
    return world


def _reviewed(api, monkeypatch):
    draft, world_source, plan, model_mock = review_fixture(api, monkeypatch)
    configure_api(monkeypatch, {"time_advance_minutes": 0})
    _composition_world(world_source)
    pending = ok(edit_plan(api, draft, world_source, plan))
    saved = ok(confirm(api, pending))
    return saved


def test_an_f5_reviewed_world_resolves_the_composition_rule(api, monkeypatch):
    """The reviewed world must round-trip into a rule package that carries it."""
    saved = _reviewed(api, monkeypatch)
    world = WorldDefinition.model_validate(saved["world"])
    package = resolve_world_profile(world.world_bible).rule_package
    assert package is not None
    rule = package.actions.get("plan")
    assert isinstance(rule, ReviewedCompositionActionRule)
    assert [n.operation for n in rule.reviewed_composition.nodes] == ["evolution"]


def test_the_composition_executes_against_the_reviewed_state(api, monkeypatch):
    """The state F5 produced is a valid input for the composition engine."""
    saved = _reviewed(api, monkeypatch)
    world = WorldDefinition.model_validate(saved["world"])
    state = WorldState.model_validate(saved["world_state"])
    package = resolve_world_profile(world.world_bible).rule_package
    spec = package.actions["plan"].reviewed_composition
    live = state.entity_attributes["character:lyra"]["skill"]

    from app.services.ure_composition import (
        COMPOSITION_VERSION, RecipeGraph, RecipeNode, StageWrites,
    )
    graph = RecipeGraph(
        COMPOSITION_VERSION, spec.recipe_id,
        tuple(RecipeNode(n.node_id, n.operation, n.minutes,
                         StageWrites(tuple(n.writes)), n.repeat)
              for n in spec.nodes),
        tuple(tuple(e) for e in spec.edges), spec.max_total_minutes)
    composed = compose_states(graph, state, {
        "train": (EvolutionRequest(
            f"skill:character:lyra", Quantity(live, 1, "point"),
            Quantity(0, 1, "point"), Quantity(1000, 1, "point"),
            Quantity(10, 1, "point"), "increase", 5, 0, 1, 1),
            "character:lyra", "skill"),
    })
    assert composed.stopped is False
    assert composed.candidate_state.entity_attributes["character:lyra"]["skill"] == \
        live + 50


def test_an_invalid_composition_cannot_be_stored_in_a_reviewed_world(api, monkeypatch):
    """A cycle must be refused before the world is saved, not at execution."""
    draft, world_source, plan, model_mock = review_fixture(api, monkeypatch)
    configure_api(monkeypatch, {"time_advance_minutes": 0})
    mechanics = world_source["world_bible"]["mechanics"]
    mechanics["attributes"]["skill"] = {
        "label": "skill", "kind": "integer", "default": 10,
        "minimum": 0, "maximum": 1000, "unit": "point"}
    mechanics["actions"]["train"] = {
        "label": "Train", "minutes": 5,
        "reviewed_evolution": {
            "version": 1, "owner_key": "character:lyra",
            "attribute": "skill", "unit": "point",
            "lower_ticks": 0, "upper_ticks": 1000,
            "rate_ticks_per_minute": 10, "direction": "increase",
        },
    }
    mechanics["actions"]["plan"] = {
        "label": "Plan", "minutes": 5,
        "reviewed_composition": {
            "version": 1, "recipe_id": "cyclic",
            "nodes": [
                {"node_id": "a", "operation": "evolution", "minutes": 5,
                 "writes": ["skill"]},
                {"node_id": "b", "operation": "evolution", "minutes": 5,
                 "writes": ["skill"]},
            ],
            "edges": [["a", "b"], ["b", "a"]],
            "max_total_minutes": 60,
        },
    }
    # The cycle must be refused while the plan is being applied, so the reviewed
    # world cannot be saved containing an unexecutable recipe.
    response = edit_plan(api, draft, world_source, plan)
    assert response.status_code >= 400
