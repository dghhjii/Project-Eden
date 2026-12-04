"""URE 2.0 U11: route an AI recipe proposal through admission.

The model proposes; the backend decides. This module is the single bridge from a
JEV answer to an admitted recipe: it extracts the structured proposal, runs the
strict admission layer, and hands back either a validated graph or a refusal.

Contract (docs/URE_2_ARCHITECTURE.md U11):
- a proposal is a versioned recipe over registered capabilities, never narration
- unknown mechanics suggest review, not an invented capability
- local exact action/recipe runs first; model proposals are budgeted and optional
- a model answer can never carry an outcome, a grant or an authorisation
"""
from __future__ import annotations

from dataclasses import dataclass

from app.services.ure_recipe_admission import (
    AdmittedRecipe, ProposalRejected, admit_recipe_proposal,
)

RECIPE_QUESTION = "recipe_proposal"
MAX_PROPOSAL_KEYS = 8


@dataclass(frozen=True)
class ProposalOutcome:
    """Either an admitted recipe or a documented refusal. Never both."""

    admitted: AdmittedRecipe | None
    reason: str

    @property
    def ok(self):
        return self.admitted is not None


def extract_proposal(answer):
    """Pull the structured recipe out of one JEV answer payload.

    Accepts only an explicit mapping under the reserved question key. Anything
    else - narration, a bare string, a missing entry - is a refusal, because a
    model must never smuggle a recipe through prose.
    """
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


def admit_answer(answer, *, source="jev"):
    """Admit the recipe inside one JEV answer, or explain the refusal."""
    payload, reason = extract_proposal(answer)
    if payload is None:
        return ProposalOutcome(None, reason)
    try:
        admitted = admit_recipe_proposal(payload, source=source)
    except ProposalRejected as error:
        return ProposalOutcome(None, str(error))
    return ProposalOutcome(admitted, "")


def admit_answer_for_context(answer, *, dependencies, cache=None, source="jev"):
    """Admit a proposal and bind it to the live dependency set.

    ADR-URE2 U11 requires the structure cache to carry schema/formula/world/
    permission digests and to be rechecked on every invocation. This is that
    checksite: the cached structure may be reused only when every dependency
    still matches, and even then the live proposal is re-admitted so a stale or
    tampered payload cannot ride a valid cache entry.

    ``dependencies`` must be a ``RecipeDependencies``. When ``cache`` is supplied
    a compatible entry is reused for comparison; it never substitutes for
    admitting the live payload.
    """
    from app.services.ure_recipe_dependencies import (
        CachedRecipe, RecipeDependencies,
    )

    if type(dependencies) is not RecipeDependencies:
        return ProposalOutcome(None, "typed recipe dependencies required")
    payload, reason = extract_proposal(answer)
    if payload is None:
        return ProposalOutcome(None, reason)
    try:
        admitted = admit_recipe_proposal(payload, source=source)
    except ProposalRejected as error:
        return ProposalOutcome(None, str(error))
    if cache is not None:
        hit = cache.get(admitted.structure_digest, dependencies)
        if hit is None:
            cache.put(CachedRecipe(admitted, dependencies))
            # A miss means the structure changed or the world moved on. The
            # caller still proceeds with the freshly admitted graph, but the
            # absence of a compatible entry is worth reporting.
            return ProposalOutcome(admitted, "structure admitted; no compatible cache entry")
    return ProposalOutcome(admitted, "")


def no_provider_outcome():
    """Deterministic fallback when no provider is configured.

    ADR-URE2-011 keeps the local path authoritative: with no provider there is
    simply no proposal, and the caller continues with local exact actions.
    """
    return ProposalOutcome(None, "no provider configured")
