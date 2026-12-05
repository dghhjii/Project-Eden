"""URE2-U11 bridge: strict answer extraction and live capability admission."""
from __future__ import annotations
from dataclasses import dataclass

from app.services.ure_recipe_admission import AdmittedRecipe, ProposalRejected, admit_recipe_proposal
from app.services.ure_recipe_capabilities import RegisteredRecipeCapability
from app.services.ure_recipe_dependencies import CachedRecipe, RecipeDependencies, DependencyCheckedCache

RECIPE_QUESTION = "recipe_proposal"
MAX_PROPOSAL_KEYS = 8


@dataclass(frozen=True)
class ProposalOutcome:
    admitted: AdmittedRecipe | None
    reason: str
    used_cache: bool = False

    @property
    def ok(self):
        return self.admitted is not None


def extract_proposal(answer):
    if type(answer) is not dict:
        return None, "answer is not a mapping"
    payload = answer.get(RECIPE_QUESTION)
    if payload is None:
        return None, "no recipe proposal supplied"
    if type(payload) is not dict:
        return None, "recipe proposal is not a mapping"
    if len(payload) > MAX_PROPOSAL_KEYS:
        return None, "recipe proposal carries too many keys"
    return payload, ""


def admit_answer(answer, *, source="jev", registered_capabilities):
    payload, reason = extract_proposal(answer)
    if payload is None:
        return ProposalOutcome(None, reason)
    try:
        admitted = admit_recipe_proposal(
            payload, source=source, registered_capabilities=registered_capabilities,
        )
    except ProposalRejected as error:
        return ProposalOutcome(None, str(error))
    return ProposalOutcome(admitted, "")


def admit_answer_for_context(
    answer, *, dependencies, registered_capabilities, cache=None, source="jev",
):
    if type(dependencies) is not RecipeDependencies:
        return ProposalOutcome(None, "typed recipe dependencies required")
    payload, reason = extract_proposal(answer)
    if payload is None:
        return ProposalOutcome(None, reason)
    try:
        admitted = admit_recipe_proposal(
            payload, source=source, registered_capabilities=registered_capabilities,
        )
    except ProposalRejected as error:
        return ProposalOutcome(None, str(error))
    if cache is None:
        return ProposalOutcome(admitted, "")
    if type(cache) is not DependencyCheckedCache:
        return ProposalOutcome(None, "typed dependency cache required")
    if cache.get(admitted.structure_digest, dependencies) is not None:
        # The live answer was re-admitted above; the cache is structure-only.
        return ProposalOutcome(admitted, "", True)
    cache.put(CachedRecipe(admitted, dependencies))
    return ProposalOutcome(admitted, "structure admitted; no compatible cache entry", False)


def no_provider_outcome():
    return ProposalOutcome(None, "no provider configured")
