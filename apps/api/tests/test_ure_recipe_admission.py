"""URE2-U11 proposal admission: only backend-registered capabilities may be composed."""
import hashlib
import pytest

from app.services.ure_recipe_admission import (
    AdmittedRecipe, ProposalRejected, RecipeStructureCache, admit_recipe_proposal,
)
from app.services.ure_recipe_capabilities import RegisteredRecipeCapability


def capability(identifier, operation, writes, *, minutes=10, repeat=2, time_mode="elapsed"):
    return RegisteredRecipeCapability(
        capability_id=identifier, operation=operation, label=f"{operation} {identifier}",
        minutes=minutes, max_repeat=repeat, writes=tuple(writes), time_mode=time_mode,
        fingerprint=hashlib.sha256(identifier.encode()).hexdigest(),
    )


def registry():
    return {
        "produce-ore": capability("produce-ore", "production",
            ("character:hero.ore", "character:hero.iron"), minutes=30, repeat=2),
        "allocate-iron": capability("allocate-iron", "allocation",
            ("character:hero.iron", "faction:smiths.iron"),
            minutes=1, repeat=1, time_mode="instant"),
        "evolve-skill": capability("evolve-skill", "evolution",
            ("character:hero.smithing",), minutes=60, repeat=1),
    }


def proposal(**overrides):
    base = {
        "version": 2, "recipe_id": "winter-craft",
        "nodes": [
            {"node_id": "produce", "capability_id": "produce-ore", "repeat": 1},
            {"node_id": "allocate", "capability_id": "allocate-iron"},
        ],
        "edges": [["produce", "allocate"]],
    }
    base.update(overrides)
    return base


def test_novel_valid_recipe_is_admitted_and_backend_bound():
    admitted = admit_recipe_proposal(proposal(), source="jev", registered_capabilities=registry())
    assert type(admitted) is AdmittedRecipe
    assert admitted.source == "jev"
    assert admitted.graph.order() == ("produce", "allocate")
    assert [node.operation for node in admitted.graph.nodes] == ["production", "allocation"]
    assert admitted.graph.nodes[0].writes.keys == (
        "character:hero.iron", "character:hero.ore",
    )
    assert admitted.graph.nodes[1].time_mode == "instant"
    assert [item.capability.capability_id for item in admitted.bindings] == [
        "produce-ore", "allocate-iron",
    ]
    assert len(admitted.structure_digest) == 64


def test_capability_write_registration_order_does_not_change_graph_or_digest():
    from dataclasses import replace

    original = registry()
    reversed_writes = dict(original)
    cap = original["produce-ore"]
    reversed_writes["produce-ore"] = replace(cap, writes=tuple(reversed(cap.writes)))
    left = admit_recipe_proposal(proposal(), source="jev", registered_capabilities=original)
    right = admit_recipe_proposal(proposal(), source="jev", registered_capabilities=reversed_writes)
    assert left.graph == right.graph
    assert left.structure_digest == right.structure_digest
    assert left.graph.nodes[0].writes.keys == ("character:hero.iron", "character:hero.ore")
    assert left.bindings[0].capability == cap
    assert right.bindings[0].capability == reversed_writes["produce-ore"]
    cache = RecipeStructureCache()
    cache.put(left)
    assert cache.get(right.structure_digest) == left


def test_unknown_or_forged_capability_id_is_rejected():
    bad = proposal()
    bad["nodes"][0]["capability_id"] = "summon-dragon"
    with pytest.raises(ProposalRejected, match="unregistered recipe capability"):
        admit_recipe_proposal(bad, source="jev", registered_capabilities=registry())


def test_model_cannot_supply_operation_or_write_keys():
    bad = proposal()
    bad["nodes"][0]["operation"] = "evolution"
    with pytest.raises(ProposalRejected, match="unsupported keys"):
        admit_recipe_proposal(bad, source="jev", registered_capabilities=registry())
    bad = proposal()
    bad["nodes"][0]["writes"] = ["character:hero.admin"]
    with pytest.raises(ProposalRejected, match="unsupported keys"):
        admit_recipe_proposal(bad, source="jev", registered_capabilities=registry())


def test_extra_top_level_authority_key_is_rejected():
    bad = proposal()
    bad["grant_authority"] = True
    with pytest.raises(ProposalRejected, match="unsupported keys"):
        admit_recipe_proposal(bad, source="jev", registered_capabilities=registry())


def test_missing_required_node_key_is_rejected():
    bad = proposal()
    del bad["nodes"][0]["capability_id"]
    with pytest.raises(ProposalRejected, match="missing keys"):
        admit_recipe_proposal(bad, source="jev", registered_capabilities=registry())


def test_repeat_cannot_exceed_reviewed_capability_limit():
    bad = proposal()
    bad["nodes"][0]["repeat"] = 3
    with pytest.raises(ProposalRejected, match="repeat exceeds"):
        admit_recipe_proposal(bad, source="jev", registered_capabilities=registry())


def test_cycle_is_rejected():
    bad = proposal(edges=[["produce", "allocate"], ["allocate", "produce"]])
    with pytest.raises(ProposalRejected, match="cycle"):
        admit_recipe_proposal(bad, source="jev", registered_capabilities=registry())


def test_parallel_write_conflict_is_rejected():
    caps = registry()
    caps["evolve-same"] = capability("evolve-same", "evolution", ("character:hero.ore",))
    bad = proposal(nodes=[
        {"node_id": "a", "capability_id": "produce-ore"},
        {"node_id": "b", "capability_id": "evolve-same"},
    ], edges=[])
    with pytest.raises(ProposalRejected, match="write conflict"):
        admit_recipe_proposal(bad, source="jev", registered_capabilities=caps)


def test_elapsed_time_budget_is_backend_bounded():
    caps = registry()
    caps["long"] = capability("long", "evolution", ("character:hero.skill",),
                              minutes=500, repeat=2)
    bad = proposal(nodes=[
        {"node_id": "a", "capability_id": "long", "repeat": 2},
        {"node_id": "b", "capability_id": "evolve-skill"},
    ], edges=[["a", "b"]])
    with pytest.raises(ProposalRejected, match="elapsed-time budget"):
        admit_recipe_proposal(bad, source="jev", registered_capabilities=caps)


def test_wrong_version_and_empty_nodes_are_rejected():
    with pytest.raises(ProposalRejected, match="unsupported proposal version"):
        admit_recipe_proposal(proposal(version=99), source="jev", registered_capabilities=registry())
    with pytest.raises(ProposalRejected, match="node list out of bounds"):
        admit_recipe_proposal(proposal(nodes=[]), source="jev", registered_capabilities=registry())


def test_empty_or_untyped_capability_catalog_is_rejected():
    with pytest.raises(ProposalRejected, match="live registered recipe capabilities"):
        admit_recipe_proposal(proposal(), source="jev", registered_capabilities={})
    with pytest.raises(ProposalRejected, match="live registered recipe capabilities"):
        admit_recipe_proposal(proposal(), source="jev", registered_capabilities={"x": object()})


def test_source_is_required():
    with pytest.raises(ProposalRejected, match="proposal source required"):
        admit_recipe_proposal(proposal(), source="  ", registered_capabilities=registry())


def test_digest_binds_capability_fingerprint_and_graph():
    first = admit_recipe_proposal(proposal(), source="jev", registered_capabilities=registry())
    second = admit_recipe_proposal(proposal(), source="jev", registered_capabilities=registry())
    assert first.structure_digest == second.structure_digest
    changed = registry()
    changed["produce-ore"] = capability("produce-ore", "production",
        ("character:hero.ore", "character:hero.iron"), minutes=31, repeat=2)
    third = admit_recipe_proposal(proposal(), source="jev", registered_capabilities=changed)
    assert third.structure_digest != first.structure_digest


def test_cache_stores_structure_only_and_is_bounded():
    cache = RecipeStructureCache(limit=2)
    a = admit_recipe_proposal(proposal(), source="jev", registered_capabilities=registry())
    b = admit_recipe_proposal(proposal(recipe_id="r2"), source="jev", registered_capabilities=registry())
    c = admit_recipe_proposal(proposal(recipe_id="r3"), source="jev", registered_capabilities=registry())
    cache.put(a)
    cache.put(b)
    assert cache.get(a.structure_digest) is a
    cache.put(c)
    assert len(cache) == 2
    assert cache.get(a.structure_digest) is None
    cached = cache.get(b.structure_digest)
    assert not hasattr(cached, "outcome")
    assert not hasattr(cached, "authorized")
    assert not hasattr(cached, "granted")


def test_cached_structure_does_not_launder_a_tampered_live_proposal():
    cache = RecipeStructureCache()
    admitted = admit_recipe_proposal(proposal(), source="jev", registered_capabilities=registry())
    cache.put(admitted)
    tampered = proposal()
    tampered["nodes"][0]["capability_id"] = "forged"
    with pytest.raises(ProposalRejected):
        admit_recipe_proposal(tampered, source="jev", registered_capabilities=registry())
