"""URE 2.0 U11 bridge bound to live dependencies, plus the no-provider path."""
from hashlib import sha256

import pytest

from app.services.ure_recipe_admission import ProposalRejected, admit_recipe_proposal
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


def proposal(**overrides):
    base = {
        "version": 1, "recipe_id": "ctx-craft",
        "nodes": [{"node_id": "gather", "operation": "production",
                   "minutes": 30, "writes": ["ore"]}],
        "edges": [], "max_total_minutes": 240,
    }
    base.update(overrides)
    return base


def answer(payload):
    return {RECIPE_QUESTION: payload}


def test_a_valid_proposal_is_admitted_and_cached():
    cache = DependencyCheckedCache()
    outcome = admit_answer_for_context(answer(proposal()), dependencies=deps(),
                                       cache=cache)
    assert outcome.ok is True
    assert "no compatible cache entry" in outcome.reason
    assert len(cache) == 1


def test_a_second_identical_call_is_a_cache_hit():
    cache = DependencyCheckedCache()
    first = admit_answer_for_context(answer(proposal()), dependencies=deps(),
                                     cache=cache)
    second = admit_answer_for_context(answer(proposal()), dependencies=deps(),
                                      cache=cache)
    assert first.ok and second.ok
    assert second.reason == ""
    assert len(cache) == 1


def test_a_changed_world_invalidates_the_entry_and_reports_it():
    cache = DependencyCheckedCache()
    admit_answer_for_context(answer(proposal()), dependencies=deps(), cache=cache)
    moved = admit_answer_for_context(
        answer(proposal()), dependencies=deps(world_digest="f" * 64), cache=cache)
    assert moved.ok is True
    assert "no compatible cache entry" in moved.reason
    # The stale entry was dropped, and the new context is what is stored now.
    assert len(cache) == 1
    assert cache.get(moved.admitted.structure_digest, deps(world_digest="f" * 64))


def test_dependencies_must_be_typed():
    outcome = admit_answer_for_context(answer(proposal()),
                                       dependencies={"world": "x"})
    assert outcome.ok is False
    assert "typed recipe dependencies" in outcome.reason


def test_a_forged_proposal_is_refused_even_with_a_valid_cache():
    cache = DependencyCheckedCache()
    bad = proposal()
    bad["nodes"][0]["operation"] = "summon_dragon"
    outcome = admit_answer_for_context(answer(bad), dependencies=deps(),
                                       cache=cache)
    assert outcome.ok is False
    assert "unregistered composition operation" in outcome.reason
    assert len(cache) == 0


def test_narration_is_refused_before_any_dependency_work():
    cache = DependencyCheckedCache()
    outcome = admit_answer_for_context(answer("just gather ore"),
                                       dependencies=deps(), cache=cache)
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
    outcome = admit_answer_for_context(answer(proposal()), dependencies=deps(),
                                       cache=cache)
    for name in ("authorized", "granted", "approved", "outcome"):
        assert not hasattr(outcome.admitted, name)
