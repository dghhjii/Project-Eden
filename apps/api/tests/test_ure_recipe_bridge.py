"""URE 2.0 U11 bridge: a model answer becomes an admitted recipe or a refusal.

The admission layer is already covered; this proves the bridge cannot be used to
smuggle a recipe through prose, that a forged payload is refused with a reason,
and that the no-provider path yields no proposal rather than a fabricated one.
"""
import pytest

from app.services.ure_recipe_bridge import (
    RECIPE_QUESTION, admit_answer, extract_proposal, no_provider_outcome,
)


def proposal(**overrides):
    base = {
        "version": 1, "recipe_id": "ai-craft",
        "nodes": [{"node_id": "gather", "operation": "production",
                   "minutes": 30, "writes": ["ore"]}],
        "edges": [], "max_total_minutes": 240,
    }
    base.update(overrides)
    return base


def answer(payload):
    return {RECIPE_QUESTION: payload}


def test_valid_proposal_is_admitted_through_the_bridge():
    outcome = admit_answer(answer(proposal()))
    assert outcome.ok is True
    assert outcome.admitted.source == "jev"
    assert outcome.admitted.graph.recipe_id == "ai-craft"


def test_narration_without_a_recipe_is_refused():
    outcome = admit_answer({"answer": "The hero should gather ore."})
    assert outcome.ok is False
    assert "no recipe proposal" in outcome.reason


def test_prose_inside_the_key_is_refused():
    outcome = admit_answer(answer("just gather some ore"))
    assert outcome.ok is False
    assert "not a mapping" in outcome.reason


def test_forged_capability_is_refused_with_a_reason():
    bad = proposal()
    bad["nodes"][0]["operation"] = "summon_dragon"
    outcome = admit_answer(answer(bad))
    assert outcome.ok is False
    assert "unregistered composition operation" in outcome.reason


def test_extra_keys_are_refused_not_ignored():
    bad = proposal()
    bad["grant_authority"] = True
    outcome = admit_answer(answer(bad))
    assert outcome.ok is False
    assert "unsupported keys" in outcome.reason


def test_oversized_payload_is_refused_before_parsing():
    bloated = {f"k{i}": i for i in range(20)}
    outcome = admit_answer(answer(bloated))
    assert outcome.ok is False
    assert "too many keys" in outcome.reason


def test_non_mapping_answer_is_refused():
    outcome = admit_answer("plain string")
    assert outcome.ok is False
    assert "not a mapping" in outcome.reason


def test_no_provider_yields_no_proposal():
    outcome = no_provider_outcome()
    assert outcome.ok is False
    assert outcome.admitted is None
    assert "no provider" in outcome.reason


def test_extract_reports_missing_and_wrong_type_distinctly():
    assert extract_proposal({})[0] is None
    assert "no recipe proposal" in extract_proposal({})[1]
    assert "not a mapping" in extract_proposal(answer([1, 2]))[1]


def test_admitted_recipe_carries_no_outcome_or_authority():
    outcome = admit_answer(answer(proposal()))
    admitted = outcome.admitted
    assert not hasattr(admitted, "outcome")
    assert not hasattr(admitted, "authorized")
    assert not hasattr(admitted, "granted")
