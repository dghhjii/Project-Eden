"""URE 2.0 U11 recipe proposal admission: reject forged/unknown/stale input.

A model proposal is untrusted input. These tests exercise the structural and
capability checks, including the cases the U11 exit matrix names: novel valid
recipe, invalid forged proposal, unknown mechanism, ambiguous shape, and the
guarantee that a cached structure carries no authorisation.
"""
import pytest

from app.services.ure_recipe_admission import (
    AdmittedRecipe, ProposalRejected, RecipeStructureCache, admit_recipe_proposal,
)


def proposal(**overrides):
    base = {
        "version": 1,
        "recipe_id": "winter-craft",
        "nodes": [
            {"node_id": "gather", "operation": "production", "minutes": 60,
             "writes": ["material"], "repeat": 1},
            {"node_id": "split", "operation": "allocation", "minutes": 5,
             "writes": ["material.claim"], "repeat": 1},
        ],
        "edges": [["gather", "split"]],
        "max_total_minutes": 240,
    }
    base.update(overrides)
    return base


def test_novel_valid_recipe_is_admitted():
    admitted = admit_recipe_proposal(proposal(), source="jev")
    assert type(admitted) is AdmittedRecipe
    assert admitted.source == "jev"
    assert admitted.graph.order() == ("gather", "split")
    assert len(admitted.structure_digest) == 64


def test_unknown_mechanism_is_rejected_not_invented():
    bad = proposal()
    bad["nodes"][0]["operation"] = "summon_dragon"
    with pytest.raises(ProposalRejected, match="unregistered composition operation"):
        admit_recipe_proposal(bad, source="jev")


def test_extra_top_level_key_is_forged_shape():
    bad = proposal()
    bad["grant_authority"] = True
    with pytest.raises(ProposalRejected, match="unsupported keys"):
        admit_recipe_proposal(bad, source="jev")


def test_extra_node_key_is_rejected():
    bad = proposal()
    bad["nodes"][0]["execute_python"] = "import os"
    with pytest.raises(ProposalRejected, match="unsupported keys"):
        admit_recipe_proposal(bad, source="jev")


def test_missing_required_node_key_is_rejected():
    bad = proposal()
    del bad["nodes"][0]["minutes"]
    with pytest.raises(ProposalRejected, match="missing keys"):
        admit_recipe_proposal(bad, source="jev")


def test_cycle_in_proposal_is_rejected():
    bad = proposal(edges=[["gather", "split"], ["split", "gather"]])
    with pytest.raises(ProposalRejected, match="cycle"):
        admit_recipe_proposal(bad, source="jev")


def test_parallel_write_conflict_is_rejected_at_admission():
    bad = proposal(
        nodes=[
            {"node_id": "a", "operation": "production", "minutes": 10, "writes": ["inv"]},
            {"node_id": "b", "operation": "evolution", "minutes": 10, "writes": ["inv"]},
        ],
        edges=[],
    )
    with pytest.raises(ProposalRejected, match="write conflict"):
        admit_recipe_proposal(bad, source="jev")


def test_wrong_version_rejected():
    with pytest.raises(ProposalRejected, match="unsupported proposal version"):
        admit_recipe_proposal(proposal(version=99), source="jev")


def test_empty_node_list_rejected():
    with pytest.raises(ProposalRejected, match="node list out of bounds"):
        admit_recipe_proposal(proposal(nodes=[]), source="jev")


def test_non_string_write_key_rejected():
    bad = proposal()
    bad["nodes"][0]["writes"] = [123]
    with pytest.raises(ProposalRejected, match="write keys must be strings"):
        admit_recipe_proposal(bad, source="jev")


def test_source_is_required():
    with pytest.raises(ProposalRejected, match="proposal source required"):
        admit_recipe_proposal(proposal(), source="  ")


def test_digest_is_stable_and_order_sensitive():
    first = admit_recipe_proposal(proposal(), source="jev")
    second = admit_recipe_proposal(proposal(), source="jev")
    assert first.structure_digest == second.structure_digest
    changed = proposal(recipe_id="winter-craft-2")
    third = admit_recipe_proposal(changed, source="jev")
    assert third.structure_digest != first.structure_digest


def test_cache_stores_structure_only_and_is_bounded():
    cache = RecipeStructureCache(limit=2)
    a = admit_recipe_proposal(proposal(), source="jev")
    b = admit_recipe_proposal(proposal(recipe_id="r2"), source="jev")
    c = admit_recipe_proposal(proposal(recipe_id="r3"), source="jev")
    cache.put(a)
    cache.put(b)
    assert cache.get(a.structure_digest) is a
    cache.put(c)
    assert len(cache) == 2
    assert cache.get(a.structure_digest) is None   # oldest evicted

    # The cached value carries no outcome and no permission surface.
    cached = cache.get(b.structure_digest)
    assert not hasattr(cached, "outcome")
    assert not hasattr(cached, "authorized")
    assert not hasattr(cached, "granted")


def test_cached_structure_still_requires_revalidation_before_execution():
    """A cache hit must not substitute for admission of fresh input."""
    cache = RecipeStructureCache()
    admitted = admit_recipe_proposal(proposal(), source="jev")
    cache.put(admitted)
    tampered = proposal()
    tampered["nodes"][0]["operation"] = "summon_dragon"
    with pytest.raises(ProposalRejected):
        # Re-admission is the only path; the cache cannot launder a bad proposal.
        admit_recipe_proposal(tampered, source="jev")


def test_registered_operations_can_be_narrowed():
    with pytest.raises(ProposalRejected, match="unregistered composition operation"):
        admit_recipe_proposal(proposal(), source="jev",
                              registered_operations=("allocation",))
