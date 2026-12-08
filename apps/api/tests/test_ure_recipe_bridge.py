"""URE2-U11 bridge: strict extraction and capability-bound admission."""
import hashlib
from app.services.ure_recipe_bridge import (
    RECIPE_QUESTION, admit_answer, extract_proposal, no_provider_outcome,
)
from app.services.ure_recipe_capabilities import RegisteredRecipeCapability


def caps():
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
        "version": 2, "recipe_id": "ai-craft",
        "nodes": [
            {"node_id": "make", "capability_id": "produce"},
            {"node_id": "share", "capability_id": "allocate"},
        ],
        "edges": [["make", "share"]],
    }
    base.update(overrides)
    return base


def answer(payload):
    return {RECIPE_QUESTION: payload}


def test_valid_proposal_is_admitted_through_bridge():
    outcome = admit_answer(answer(proposal()), registered_capabilities=caps())
    assert outcome.ok
    assert outcome.admitted.source == "jev"
    assert outcome.admitted.graph.recipe_id == "ai-craft"


def test_narration_without_recipe_is_refused():
    outcome = admit_answer({"answer": "The hero should gather ore."},
                           registered_capabilities=caps())
    assert not outcome.ok
    assert "no recipe proposal" in outcome.reason


def test_prose_inside_recipe_key_is_refused():
    outcome = admit_answer(answer("just gather some ore"), registered_capabilities=caps())
    assert not outcome.ok
    assert "not a mapping" in outcome.reason


def test_forged_capability_is_refused_with_reason():
    bad = proposal()
    bad["nodes"][0]["capability_id"] = "summon-dragon"
    outcome = admit_answer(answer(bad), registered_capabilities=caps())
    assert not outcome.ok
    assert "unregistered recipe capability" in outcome.reason


def test_extra_keys_are_refused_not_ignored():
    bad = proposal()
    bad["grant_authority"] = True
    outcome = admit_answer(answer(bad), registered_capabilities=caps())
    assert not outcome.ok
    assert "unsupported keys" in outcome.reason


def test_oversized_payload_is_refused_before_parsing():
    outcome = admit_answer(answer({f"k{i}": i for i in range(20)}),
                           registered_capabilities=caps())
    assert not outcome.ok
    assert "too many keys" in outcome.reason


def test_no_provider_yields_no_proposal():
    outcome = no_provider_outcome()
    assert not outcome.ok and outcome.admitted is None
    assert "no provider" in outcome.reason


def test_extract_reports_missing_and_wrong_type():
    assert extract_proposal({})[0] is None
    assert "no recipe proposal" in extract_proposal({})[1]
    assert "not a mapping" in extract_proposal(answer([1, 2]))[1]


def test_admitted_recipe_carries_no_outcome_or_authority():
    admitted = admit_answer(answer(proposal()), registered_capabilities=caps()).admitted
    assert not hasattr(admitted, "outcome")
    assert not hasattr(admitted, "authorized")
    assert not hasattr(admitted, "granted")
