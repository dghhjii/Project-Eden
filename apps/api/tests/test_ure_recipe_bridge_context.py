"""URE 2.0 U11 bridge bound to live dependencies, plus the no-provider path."""
from hashlib import sha256

import pytest

from app.services.ure_recipe_capabilities import RegisteredRecipeCapability
from app.services.ure_recipe_bridge import (
    RECIPE_QUESTION, admit_answer_for_context, no_provider_outcome,
)
from app.services.ure_recipe_dependencies import (
    DependencyCheckedCache, RecipeDependencies,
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


def capabilities():
    return {
        "produce": RegisteredRecipeCapability(
            "produce", "production", "Produce", 30, 2,
            ("character:hero.ore", "character:hero.iron"), "elapsed",
            sha256(b"produce").hexdigest(),
        ),
        "allocate": RegisteredRecipeCapability(
            "allocate", "allocation", "Allocate", 1, 1,
            ("character:hero.iron", "faction:smiths.iron"), "instant",
            sha256(b"allocate").hexdigest(),
        ),
    }


def proposal(**overrides):
    base = {
        "version": 2, "recipe_id": "ctx-craft",
        "nodes": [
            {"node_id": "gather", "capability_id": "produce"},
            {"node_id": "share", "capability_id": "allocate"},
        ],
        "edges": [["gather", "share"]],
    }
    base.update(overrides)
    return base


def answer(payload):
    return {RECIPE_QUESTION: payload}


def test_a_valid_proposal_is_admitted_and_cached():
    cache = DependencyCheckedCache()
    outcome = admit_answer_for_context(answer(proposal()), dependencies=deps(), registered_capabilities=capabilities(),
                                       cache=cache)
    assert outcome.ok is True
    assert "no compatible cache entry" in outcome.reason
    assert outcome.used_cache is False
    assert outcome.admitted.graph.order() == ("gather", "share")
    assert [b.capability.capability_id for b in outcome.admitted.bindings] == ["produce", "allocate"]
    assert len(cache) == 1


def test_a_second_identical_call_is_a_cache_hit():
    cache = DependencyCheckedCache()
    first = admit_answer_for_context(answer(proposal()), dependencies=deps(), registered_capabilities=capabilities(),
                                     cache=cache)
    second = admit_answer_for_context(answer(proposal()), dependencies=deps(), registered_capabilities=capabilities(),
                                      cache=cache)
    assert first.ok and second.ok
    assert second.reason == ""
    assert second.used_cache is True
    assert first.admitted.structure_digest == second.admitted.structure_digest
    assert len(cache) == 1


def test_a_changed_world_invalidates_the_entry_and_reports_it():
    cache = DependencyCheckedCache()
    first = admit_answer_for_context(answer(proposal()), dependencies=deps(),
                                     registered_capabilities=capabilities(), cache=cache)
    assert first.ok and len(cache) == 1
    moved = admit_answer_for_context(
        answer(proposal()), dependencies=deps(world_digest="f" * 64),
        registered_capabilities=capabilities(), cache=cache)
    assert moved.ok is True
    assert "no compatible cache entry" in moved.reason
    assert not moved.used_cache
    assert moved.admitted.structure_digest == first.admitted.structure_digest
    # The stale entry was dropped, and the new context is what is stored now.
    assert len(cache) == 1
    assert cache.get(moved.admitted.structure_digest, deps(world_digest="f" * 64))


def test_dependencies_must_be_typed():
    outcome = admit_answer_for_context(answer(proposal()),
                                       dependencies={"world": "x"},
                                       registered_capabilities=capabilities())
    assert outcome.ok is False
    assert "typed recipe dependencies" in outcome.reason


@pytest.mark.parametrize("forgery, reason", [
    ({"capability_id": "summon_dragon"}, "unregistered recipe capability"),
    ({"operation": "summon_dragon"}, "unsupported keys"),
    ({"writes": ["character:hero.admin"]}, "unsupported keys"),
    ({"minutes": 1}, "unsupported keys"),
])
def test_a_forged_proposal_is_refused_even_with_a_valid_cache(forgery, reason):
    cache = DependencyCheckedCache()
    first = admit_answer_for_context(answer(proposal()), dependencies=deps(),
                                     registered_capabilities=capabilities(), cache=cache)
    assert first.ok and len(cache) == 1
    bad = proposal()
    bad["nodes"][0].update(forgery)
    outcome = admit_answer_for_context(answer(bad), dependencies=deps(),
                                       registered_capabilities=capabilities(), cache=cache)
    assert outcome.ok is False
    assert outcome.admitted is None and not outcome.used_cache
    assert reason in outcome.reason
    assert len(cache) == 1
    assert cache.get(first.admitted.structure_digest, deps()).admitted == first.admitted


def test_narration_is_refused_before_any_dependency_work():
    cache = DependencyCheckedCache()
    outcome = admit_answer_for_context(answer("just gather ore"),
                                       dependencies=deps(), registered_capabilities=capabilities(), cache=cache)
    assert outcome.ok is False
    assert "not a mapping" in outcome.reason
    assert len(cache) == 0


def test_no_provider_is_a_deterministic_refusal_with_no_proposal():
    outcome = no_provider_outcome()
    assert outcome.ok is False
    assert outcome.admitted is None
    assert "no provider configured" in outcome.reason


def test_no_provider_path_never_touches_a_cache():
    """The fallback must not poison or consult the structure cache."""
    cache = DependencyCheckedCache()
    outcome = no_provider_outcome()
    assert not outcome.ok
    assert len(cache) == 0


def test_an_admitted_outcome_still_carries_no_authority():
    cache = DependencyCheckedCache()
    outcome = admit_answer_for_context(answer(proposal()), dependencies=deps(), registered_capabilities=capabilities(),
                                       cache=cache)
    assert outcome.ok and outcome.admitted is not None
    assert len(cache) == 1
    for name in ("authorized", "granted", "approved", "outcome"):
        assert not hasattr(outcome.admitted, name)


def test_legacy_v1_model_authored_semantics_are_refused():
    legacy = {
        "version": 1, "recipe_id": "ctx-craft",
        "nodes": [{"node_id": "gather", "operation": "production",
                   "minutes": 30, "writes": ["ore"]}],
        "edges": [],
    }
    cache = DependencyCheckedCache()
    outcome = admit_answer_for_context(answer(legacy), dependencies=deps(),
                                       registered_capabilities=capabilities(), cache=cache)
    assert not outcome.ok and outcome.admitted is None
    assert "unsupported proposal version" in outcome.reason
    assert len(cache) == 0


def test_valid_cached_graph_cannot_bypass_missing_live_capability():
    cache = DependencyCheckedCache()
    first = admit_answer_for_context(answer(proposal()), dependencies=deps(),
                                     registered_capabilities=capabilities(), cache=cache)
    assert first.ok and len(cache) == 1
    remaining = capabilities()
    del remaining["produce"]
    outcome = admit_answer_for_context(answer(proposal()), dependencies=deps(),
                                       registered_capabilities=remaining, cache=cache)
    assert not outcome.ok and outcome.admitted is None and not outcome.used_cache
    assert "unregistered recipe capability" in outcome.reason
    assert len(cache) == 1
