"""P1-8: v1 Contest stays refused; v2 Contest is a real reviewed path.

The accepted baseline refused a v1 composition containing Contest because it
could not produce accepted per-node evidence. ADR-CODEX-05 grants that evidence
to *reviewed v2* recipes only. A v1 recipe must therefore keep refusing Contest,
and must not be able to bypass content review by switching its declared version.
The pure engine still settles a trusted v2 Contest (proved elsewhere); this file
pins the finite legacy exemption and that F2/F3 both honour it.
"""
import pytest

from app.schemas import WorldDefinition, WorldState
from app.services.ure_composition import CompositionContractError
from app.services.ure_composition_trusted import (
    prepare_reviewed_composition, settle_reviewed_composition,
)
from app.services.world_profile import resolve_world_profile


def _world(version):
    from test_ure2_review_repair import _world as base
    world = base()
    mechanics = world.world_bible.mechanics
    mechanics["attributes"].update({
        "craft": {"label": "craft", "kind": "integer", "default": 10,
                  "minimum": 0, "maximum": 1000, "unit": "tick"},
        "contest_credits": {
            "label": "contest_credits", "kind": "integer", "default": 10,
            "minimum": 0, "maximum": 100, "unit": "contest_credit"},
    })
    mechanics["actions"]["duel"] = {
        "label": "Duel", "minutes": 2, "requires_target": True,
        "directed_contest": {"version": 1,
                             "counter_keys": ["contest_credits"]}}
    if version == 1:
        mechanics["actions"]["plan"] = {
            "label": "Legacy plan", "minutes": 1,
            "reviewed_composition": {
                "version": 1, "recipe_id": "legacy-contest-recipe",
                "nodes": [
                    {"node_id": "practice_node", "operation": "evolution",
                     "minutes": 1, "writes": ["craft"]},
                    {"node_id": "duel", "operation": "contest", "minutes": 2,
                     "writes": ["contest_credits"]}],
                "edges": [["practice_node", "duel"]], "max_total_minutes": 60}}
    else:
        mechanics["actions"]["plan"] = {
            "label": "Reviewed plan", "minutes": 1,
            "reviewed_composition": {
                "version": 2, "recipe_id": "reviewed-contest-recipe",
                "nodes": [
                    {"node_id": "grow", "rule_id": "practice_node",
                     "operation": "evolution", "minutes": 1, "writes": ["craft"]},
                    {"node_id": "duel", "rule_id": "duel",
                     "operation": "contest", "minutes": 2,
                     "writes": ["contest_credits"]}],
                "edges": [["grow", "duel"]], "max_total_minutes": 60}}
    return WorldDefinition.model_validate(world.model_dump(mode="json"))


def test_a_v1_recipe_containing_contest_is_refused_before_dispatch():
    world = _world(1)
    state = WorldState(schema_version=17, turn_index=0,
                       entity_attributes={"character:lyra": {"craft": 10,
                                                             "contest_credits": 10}})
    package = resolve_world_profile(world.world_bible).rule_package
    assert package is not None
    rule = package.actions["plan"]
    with pytest.raises(CompositionContractError, match="v1 composition remains refused"):
        prepare_reviewed_composition(
            world, package, state, rule, actor_key="character:lyra",
            replay_scope=("saved", "s1"), attempt_id="turn-1-rule-plan")
    # The settlement entry point must refuse identically, so F2 and F3 agree.
    with pytest.raises(CompositionContractError, match="v1 composition remains refused"):
        settle_reviewed_composition(
            world, package, state, "plan", actor_key="character:lyra",
            replay_scope=("saved", "s1"), attempt_id="turn-1-rule-plan")


def test_a_v1_recipe_without_contest_keeps_its_legacy_behaviour():
    """The finite exemption must not turn into a blanket v1 refusal."""
    world = _world(1)
    spec = world.world_bible.mechanics["actions"]["plan"]["reviewed_composition"]
    spec["nodes"] = [spec["nodes"][0]]
    spec["edges"] = []
    world = WorldDefinition.model_validate(world.model_dump(mode="json"))
    state = WorldState(schema_version=17, turn_index=0,
                       entity_attributes={"character:lyra": {"craft": 10}})
    package = resolve_world_profile(world.world_bible).rule_package
    plan = prepare_reviewed_composition(
        world, package, state, package.actions["plan"],
        actor_key="character:lyra", replay_scope=("saved", "s1"),
        attempt_id="turn-1-rule-plan")
    assert plan.spec_version == 1


def test_a_world_cannot_downgrade_v2_to_v1_to_bypass_review():
    """A v2-reviewed record does not make a v1 contest recipe executable."""
    v2 = _world(2)
    spec = v2.world_bible.mechanics["actions"]["plan"]["reviewed_composition"]
    spec["version"] = 1
    spec["nodes"] = [
        {"node_id": n["node_id"], "operation": n["operation"],
         "minutes": n["minutes"], "writes": n["writes"]} for n in spec["nodes"]]
    v1 = WorldDefinition.model_validate(v2.model_dump(mode="json"))
    state = WorldState(schema_version=17, turn_index=0,
                       entity_attributes={"character:lyra": {"craft": 10,
                                                             "contest_credits": 10}})
    package = resolve_world_profile(v1.world_bible).rule_package
    with pytest.raises(CompositionContractError, match="v1 composition remains refused"):
        prepare_reviewed_composition(
            v1, package, state, package.actions["plan"],
            actor_key="character:lyra", replay_scope=("saved", "s1"),
            attempt_id="turn-1-rule-plan")
