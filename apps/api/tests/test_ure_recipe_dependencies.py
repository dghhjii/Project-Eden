"""URE 2.0 U11 dependency digests: revalidation, invalidation, and caching limits.

docs/URE_2_ARCHITECTURE.md U11: cache the normalized structure "plus schema/formula/
world/permission dependency digests; never cache outcome or permanent authorization.
Recheck eligibility, stale refs, budgets and snapshot each invocation; invalidate on
incompatible change."
"""
from hashlib import sha256

import pytest

from app.services.ure_recipe_admission import ProposalRejected, admit_recipe_proposal
from app.services.ure_recipe_dependencies import (
    CachedRecipe, DependencyCheckedCache, RecipeDependencies, check_dependencies,
)

DIGESTS = {
    "schema_digest": "a" * 64,
    "formula_digest": "b" * 64,
    "world_digest": "c" * 64,
    "permission_digest": "d" * 64,
}


def deps(**overrides):
    values = dict(DIGESTS)
    values.update(overrides)
    return RecipeDependencies(**values)


def proposal(**overrides):
    base = {
        "version": 1, "recipe_id": "dep-craft",
        "nodes": [{"node_id": "gather", "operation": "production",
                   "minutes": 30, "writes": ["ore"]}],
        "edges": [], "max_total_minutes": 240,
    }
    base.update(overrides)
    return base


def cached(**overrides):
    return CachedRecipe(admit_recipe_proposal(proposal(), source="jev"),
                        deps(**overrides))


def test_every_dependency_must_be_a_real_digest():
    for kind in ("schema_digest", "formula_digest", "world_digest",
                 "permission_digest"):
        with pytest.raises(ValueError, match="real sha256 hex"):
            deps(**{kind: "tooshort"})


def test_identical_dependencies_report_no_difference():
    assert deps().differences(deps()) == ()
    assert check_dependencies(cached(), deps()) == ()


def test_each_changed_dependency_is_named():
    for kind in ("schema_digest", "formula_digest", "world_digest",
                 "permission_digest"):
        changed = deps(**{kind: "e" * 64})
        assert deps().differences(changed) == (kind.split("_")[0],)
        with pytest.raises(ProposalRejected, match="stale"):
            check_dependencies(cached(), changed)


def test_a_world_change_alone_invalidates_the_structure():
    """The whole point: same recipe, different world, not the same decision."""
    entry = cached()
    with pytest.raises(ProposalRejected, match="world"):
        check_dependencies(entry, deps(world_digest="f" * 64))


def test_multiple_changes_are_all_named_in_a_stable_order():
    changed = deps(schema_digest="1" * 64, permission_digest="2" * 64)
    assert deps().differences(changed) == ("schema", "permission")


def test_commitment_is_stable_and_changes_with_any_field():
    first = deps().commitment()
    assert deps().commitment() == first
    assert len(first) == 64
    for kind in DIGESTS:
        assert deps(**{kind: "9" * 64}).commitment() != first


def test_cache_key_binds_structure_to_dependencies():
    a = cached()
    b = cached(world_digest="f" * 64)
    assert a.key != b.key
    assert a.key.startswith(a.admitted.structure_digest)


def test_cache_hit_requires_matching_dependencies():
    cache = DependencyCheckedCache()
    entry = cached()
    cache.put(entry)
    digest = entry.admitted.structure_digest
    assert cache.get(digest, deps()) is entry
    # A different world is a miss, and the stale entry is discarded.
    assert cache.get(digest, deps(world_digest="f" * 64)) is None
    assert len(cache) == 0


def test_cache_is_bounded_and_evicts_the_oldest():
    cache = DependencyCheckedCache(limit=2)
    first = cached()
    second = CachedRecipe(
        admit_recipe_proposal(proposal(recipe_id="dep-craft-2"), source="jev"),
        deps())
    third = CachedRecipe(
        admit_recipe_proposal(proposal(recipe_id="dep-craft-3"), source="jev"),
        deps())
    cache.put(first)
    cache.put(second)
    cache.put(third)
    assert len(cache) == 2
    assert cache.get(first.admitted.structure_digest, deps()) is None


def test_a_cached_entry_still_carries_no_outcome_or_authority():
    entry = cached()
    for name in ("outcome", "authorized", "granted", "approved"):
        assert not hasattr(entry.admitted, name)
        assert not hasattr(entry, name)


def test_structure_digest_is_independent_of_dependencies():
    """The structure digest must describe the graph only, not the world."""
    one = cached()
    two = cached(world_digest="f" * 64)
    assert one.admitted.structure_digest == two.admitted.structure_digest


def test_get_rejects_untyped_inputs():
    cache = DependencyCheckedCache()
    with pytest.raises(ValueError, match="live recipe dependencies"):
        cache.get("a" * 64, {"world": "x"})
    with pytest.raises(ValueError, match="invalid structure digest"):
        cache.get(123, deps())


def test_put_rejects_an_untyped_entry():
    cache = DependencyCheckedCache()
    with pytest.raises(ValueError, match="cached recipe entry required"):
        cache.put(deps())
