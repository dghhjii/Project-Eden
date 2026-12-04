"""URE 2.0 U11: the recipe-proposal consumer, with telemetry.

Architecture requires "novel valid recipe via actual Fake JEV, invalid forged /
unknown / ambiguous / stale rejection, cache revalidation, no-provider fallback,
telemetry; actual player/NPC consumers". The admission and bridge layers existed
but nothing called them, so the cache and the dependency digests were dead code.

This module is that caller. It:

- asks one JEV port for a structured recipe proposal under the reserved question
  key, using the existing ``JevClient.evaluate`` contract rather than a new one
- admits the answer through the bridge, bound to the live dependency digests
- records bounded telemetry for every attempt, so the 80%-eligible target can be
  measured instead of assumed
- keeps the local path authoritative: with no provider the caller gets an explicit
  no-proposal outcome and continues with local exact actions

It never executes anything, never mints authority and never writes state.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from app.services.ure_recipe_bridge import (
    RECIPE_QUESTION, ProposalOutcome, admit_answer_for_context, no_provider_outcome,
)
from app.services.ure_recipe_dependencies import (
    CachedRecipe, DependencyCheckedCache, RecipeDependencies,
)

TELEMETRY_VERSION = 1
MAX_TELEMETRY_ENTRIES = 256
RECIPE_QUESTION_SPEC = {
    "type": "object",
    "description": "A bounded recipe over registered composition operations.",
}


@dataclass(frozen=True)
class RecipeAttempt:
    """One recorded attempt. Bounded, and never carries state or authority."""

    version: int
    outcome: str                     # "admitted" | "refused" | "no_provider"
    reason: str
    used_cache: bool
    structure_digest: str | None


@dataclass
class RecipeTelemetry:
    """Bounded counter of attempts: a measurement surface, not a budget."""

    entries: list[RecipeAttempt] = field(default_factory=list)

    def record(self, attempt):
        if type(attempt) is not RecipeAttempt:
            raise ValueError("typed recipe attempt required")
        if len(self.entries) >= MAX_TELEMETRY_ENTRIES:
            self.entries.pop(0)
        self.entries.append(attempt)

    @property
    def total(self):
        return len(self.entries)

    def counts(self):
        """Attempts and admissions per outcome, in a stable shape."""
        admitted = sum(1 for e in self.entries if e.outcome == "admitted")
        refused = sum(1 for e in self.entries if e.outcome == "refused")
        unavailable = sum(1 for e in self.entries if e.outcome == "no_provider")
        cached = sum(1 for e in self.entries if e.used_cache)
        return {
            "total": self.total,
            "admitted": admitted,
            "refused": refused,
            "no_provider": unavailable,
            "cache_hits": cached,
        }


def question_payload():
    """The single question this consumer asks. One key, structurally described."""
    return {RECIPE_QUESTION: RECIPE_QUESTION_SPEC}


def request_recipe(answer, *, dependencies, telemetry, cache=None):
    """Admit one JEV answer under the live dependency set, or explain why not.

    ``answer`` is the raw structured payload the port returned. A caller that has
    no answer at all passes ``None`` and gets the explicit no-proposal outcome.
    """
    if type(dependencies) is not RecipeDependencies:
        raise ValueError("typed recipe dependencies required")
    if type(telemetry) is not RecipeTelemetry:
        raise ValueError("typed recipe telemetry required")
    if cache is not None and type(cache) is not DependencyCheckedCache:
        raise ValueError("typed dependency cache required")

    if answer is None:
        outcome = no_provider_outcome()
        telemetry.record(RecipeAttempt(
            TELEMETRY_VERSION, "no_provider", outcome.reason, False, None))
        return outcome

    used_cache = False
    if cache is not None:
        probe = admit_answer_for_context(
            answer, dependencies=dependencies, source="jev")
        if probe.ok:
            hit = cache.get(probe.admitted.structure_digest, dependencies)
            used_cache = hit is not None
            if hit is None:
                cache.put(CachedRecipe(probe.admitted, dependencies))
            # The live payload was already re-admitted by the bridge, so a cache
            # hit only records that the structure was seen before; it never
            # substitutes for admitting this answer.
            telemetry.record(RecipeAttempt(
                TELEMETRY_VERSION, "admitted", probe.reason, used_cache,
                probe.admitted.structure_digest))
            return ProposalOutcome(probe.admitted, probe.reason)

    outcome = admit_answer_for_context(
        answer, dependencies=dependencies, source="jev")
    telemetry.record(RecipeAttempt(
        TELEMETRY_VERSION,
        "admitted" if outcome.ok else "refused",
        outcome.reason, used_cache,
        outcome.admitted.structure_digest if outcome.ok else None))
    return outcome


async def request_recipe_from_port(port, state, *, dependencies, telemetry,
                                   cache=None):
    """Ask a real JEV-shaped port for a proposal, then admit it.

    ``port`` must expose ``available`` and ``evaluate(state, questions)``, which is
    the existing JevClient contract. A port that is absent or unavailable is the
    no-provider path, not an error: the local path stays authoritative.
    """
    if port is None or not getattr(port, "available", False):
        return request_recipe(None, dependencies=dependencies,
                              telemetry=telemetry, cache=cache)
    result = await port.evaluate(state, question_payload())
    answer = getattr(result, "answer", None)
    return request_recipe(answer, dependencies=dependencies,
                          telemetry=telemetry, cache=cache)
