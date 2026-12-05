"""URE2-U11 dependency digests: revalidation, invalidation and cache bounds."""
import hashlib
from types import SimpleNamespace
import pytest

from app.services.ure_recipe_admission import ProposalRejected, admit_recipe_proposal
from app.services.ure_recipe_capabilities import RegisteredRecipeCapability
from app.services.ure_recipe_dependencies import (
    CachedRecipe, DependencyCheckedCache, RecipeDependencies, build_recipe_dependencies,
    check_dependencies,
)

DIGESTS = {
    "schema_digest": "a" * 64, "formula_digest": "b" * 64,
    "world_digest": "c" * 64, "permission_digest": "d" * 64,
}


def deps(**overrides):
    values = dict(DIGESTS)
    values.update(overrides)
    return RecipeDependencies(**values)


def capabilities():
    return {
        "produce": RegisteredRecipeCapability(
            "produce", "production", "Produce", 30, 2,
            ("character:hero.ore", "character:hero.iron"), "elapsed",
            hashlib.sha256(b"produce").hexdigest(),
        ),
        "allocate": RegisteredRecipeCapability(
            "allocate", "allocation", "Allocate", 1, 1,
            ("character:hero.iron", "faction:smiths.iron"), "instant",
            hashlib.sha256(b"allocate").hexdigest(),
        ),
    }


def proposal(**overrides):
    base = {
        "version": 2, "recipe_id": "dep-craft",
        "nodes": [
            {"node_id": "make", "capability_id": "produce"},
            {"node_id": "share", "capability_id": "allocate"},
        ],
        "edges": [["make", "share"]],
    }
    base.update(overrides)
    return base


def cached(**overrides):
    admitted = admit_recipe_proposal(proposal(), source="jev",
                                     registered_capabilities=capabilities())
    return CachedRecipe(admitted, deps(**overrides))


def test_every_dependency_must_be_a_real_digest():
    for kind in ("schema_digest", "formula_digest", "world_digest", "permission_digest"):
        with pytest.raises(ValueError, match="real sha256 hex"):
            deps(**{kind: "tooshort"})


def test_identical_dependencies_report_no_difference():
    assert deps().differences(deps()) == ()
    assert check_dependencies(cached(), deps()) == ()


def test_each_changed_dependency_is_named():
    for kind in ("schema_digest", "formula_digest", "world_digest", "permission_digest"):
        changed = deps(**{kind: "e" * 64})
        assert deps().differences(changed) == (kind.split("_")[0],)
        with pytest.raises(ProposalRejected, match="stale"):
            check_dependencies(cached(), changed)


def test_multiple_changes_are_all_named_in_stable_order():
    changed = deps(schema_digest="1" * 64, permission_digest="2" * 64)
    assert deps().differences(changed) == ("schema", "permission")


def test_commitment_changes_with_any_dependency():
    first = deps().commitment()
    assert deps().commitment() == first and len(first) == 64
    for kind in DIGESTS:
        assert deps(**{kind: "9" * 64}).commitment() != first


def test_cache_key_binds_structure_to_dependencies():
    a, b = cached(), cached(world_digest="f" * 64)
    assert a.key != b.key
    assert a.key.startswith(a.admitted.structure_digest)


def test_cache_hit_requires_matching_dependencies_and_invalidates_stale_entry():
    cache, entry = DependencyCheckedCache(), cached()
    cache.put(entry)
    digest = entry.admitted.structure_digest
    assert cache.get(digest, deps()) is entry
    assert cache.get(digest, deps(world_digest="f" * 64)) is None
    assert len(cache) == 0


def test_cache_is_bounded_and_evicts_oldest():
    cache = DependencyCheckedCache(limit=2)
    first = cached()
    second = CachedRecipe(admit_recipe_proposal(
        proposal(recipe_id="dep-craft-2"), source="jev",
        registered_capabilities=capabilities()), deps())
    third = CachedRecipe(admit_recipe_proposal(
        proposal(recipe_id="dep-craft-3"), source="jev",
        registered_capabilities=capabilities()), deps())
    cache.put(first); cache.put(second); cache.put(third)
    assert len(cache) == 2
    assert cache.get(first.admitted.structure_digest, deps()) is None


def test_cached_entry_carries_no_outcome_or_authority():
    entry = cached()
    for name in ("outcome", "authorized", "granted", "approved"):
        assert not hasattr(entry.admitted, name)
        assert not hasattr(entry, name)


def test_structure_digest_is_independent_of_dependency_set():
    assert cached().admitted.structure_digest == cached(world_digest="f" * 64).admitted.structure_digest


def test_live_dependency_builder_binds_world_actor_scope_and_capability():
    world = SimpleNamespace(id="world-1")
    state = SimpleNamespace(turn_index=2, world_time=120, day_index=1,
                            minute_of_day=120, entity_attributes={"character:hero": {"ore": 8}})
    caps = capabilities()
    first = build_recipe_dependencies(world, state, actor_key="character:hero",
                                      scope=("saved", "session-1"), capabilities=caps)
    again = build_recipe_dependencies(world, state, actor_key="character:hero",
                                      scope=("saved", "session-1"), capabilities=caps)
    assert first == again
    changed_state = SimpleNamespace(**{**state.__dict__, "entity_attributes":
                                       {"character:hero": {"ore": 7}}})
    changed_world = build_recipe_dependencies(world, changed_state, actor_key="character:hero",
                                              scope=("saved", "session-1"), capabilities=caps)
    assert changed_world.world_digest != first.world_digest
    changed_scope = build_recipe_dependencies(world, state, actor_key="character:hero",
                                              scope=("ephemeral", "world-1"), capabilities=caps)
    assert changed_scope.permission_digest != first.permission_digest
    changed_caps = dict(caps)
    changed_caps["produce"] = RegisteredRecipeCapability(
        "produce", "production", "Produce", 31, 2,
        ("character:hero.ore", "character:hero.iron"), "elapsed",
        hashlib.sha256(b"new-produce").hexdigest(),
    )
    changed_rules = build_recipe_dependencies(world, state, actor_key="character:hero",
                                               scope=("saved", "session-1"), capabilities=changed_caps)
    assert changed_rules.permission_digest != first.permission_digest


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
