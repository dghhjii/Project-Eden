"""URE 2.0 U11 dependency digests and execution-time revalidation.

docs/URE_2_ARCHITECTURE.md U11 requires the cache to carry "schema/formula/world/
permission dependency digests", and requires eligibility, stale references,
budgets and the snapshot to be rechecked on **every** invocation, with
invalidation on any incompatible change.

The structure cache in ``ure_recipe_admission`` deliberately stores no outcome and
no permission. That is necessary but not sufficient: a structure admitted against
one schema/world/permission set may be invalid against another. This module makes
the dependency set explicit so a cache hit can be *structurally* reused while the
execution decision is recomputed from the live context.

Nothing here grants authority. ``check_dependencies`` is a refusal gate, and a
match means "no incompatibility found", never "approved".
"""
from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
import json

from app.services.ure_recipe_admission import (
    AdmittedRecipe, ProposalRejected,
)

DEPENDENCY_VERSION = 1
DEPENDENCY_KINDS = ("schema", "formula", "world", "permission")


def _digest(value):
    if type(value) is not str or len(value) != 64:
        raise ValueError("dependency digests must be real sha256 hex values")
    return value


@dataclass(frozen=True)
class RecipeDependencies:
    """The exact context a proposal was admitted against.

    Each field is a digest of the live authority, so equality means "identical
    inputs". A changed digest is an incompatible change and must invalidate the
    cached structure rather than being silently tolerated.
    """

    schema_digest: str
    formula_digest: str
    world_digest: str
    permission_digest: str

    def __post_init__(self):
        for kind in DEPENDENCY_KINDS:
            _digest(getattr(self, f"{kind}_digest"))

    def commitment(self):
        """Stable digest over all four, for storage beside a cached structure."""
        payload = {kind: getattr(self, f"{kind}_digest")
                   for kind in DEPENDENCY_KINDS}
        return sha256(json.dumps(payload, sort_keys=True, separators=(",", ":"),
                                 ensure_ascii=True).encode("ascii")).hexdigest()

    def differences(self, other):
        """Names of the dependencies that changed, in a stable order."""
        if type(other) is not RecipeDependencies:
            raise ValueError("typed recipe dependencies required")
        return tuple(kind for kind in DEPENDENCY_KINDS
                     if getattr(self, f"{kind}_digest")
                     != getattr(other, f"{kind}_digest"))


@dataclass(frozen=True)
class CachedRecipe:
    """A validated structure plus the dependency set it was validated against."""

    admitted: AdmittedRecipe
    dependencies: RecipeDependencies

    def __post_init__(self):
        if type(self.admitted) is not AdmittedRecipe:
            raise ValueError("admitted recipe required")
        if type(self.dependencies) is not RecipeDependencies:
            raise ValueError("typed recipe dependencies required")

    @property
    def key(self):
        """Structure digest plus dependency commitment.

        Keying on the structure alone would let a stale entry answer for a new
        world; keying on the pair makes an incompatible change a cache miss.
        """
        return f"{self.admitted.structure_digest}:{self.dependencies.commitment()}"


def check_dependencies(cached, live):
    """Refuse a cached structure whose dependencies no longer match.

    Returns the names of changed dependencies, empty when compatible. This is a
    gate: a match is not an authorisation, and the caller must still re-admit the
    proposal's live parameters against the current snapshot.
    """
    if type(cached) is not CachedRecipe:
        raise ProposalRejected("cached recipe entry required")
    if type(live) is not RecipeDependencies:
        raise ProposalRejected("live recipe dependencies required")
    changed = cached.dependencies.differences(live)
    if changed:
        raise ProposalRejected(
            "cached recipe is stale for changed dependencies: "
            + ", ".join(changed))
    return ()


class DependencyCheckedCache:
    """Bounded cache that can only answer within its dependency set.

    A hit still requires the caller to revalidate eligibility, references,
    budget and snapshot. This class exists so a stale structure cannot be used
    even accidentally: ``get`` takes the live dependencies and returns None the
    moment they differ.
    """

    def __init__(self, limit=32):
        if type(limit) is not int or not 1 <= limit <= 128:
            raise ValueError("invalid dependency cache limit")
        self._limit = limit
        self._entries = {}

    def put(self, cached):
        if type(cached) is not CachedRecipe:
            raise ValueError("cached recipe entry required")
        if len(self._entries) >= self._limit:
            self._entries.pop(next(iter(self._entries)), None)
        self._entries[cached.key] = cached

    def get(self, structure_digest, live):
        """Return the entry only when every dependency still matches."""
        if type(structure_digest) is not str:
            raise ValueError("invalid structure digest")
        if type(live) is not RecipeDependencies:
            raise ValueError("live recipe dependencies required")
        for key, cached in list(self._entries.items()):
            if cached.admitted.structure_digest != structure_digest:
                continue
            if cached.dependencies.differences(live):
                # Remove stale entries safely while iterating and continue in
                # case another dependency-compatible variant exists.
                self._entries.pop(key, None)
                continue
            return cached
        return None

    def __len__(self):
        return len(self._entries)


def _context_digest(value):
    return sha256(json.dumps(value, sort_keys=True, separators=(",", ":"),
                             ensure_ascii=False, default=str).encode("utf-8")).hexdigest()


def build_recipe_dependencies(world, state, *, actor_key, scope, capabilities):
    """Compute current schema/formula/world/permission digests for every proposal attempt."""
    from app.services.ure_composition import COMPOSITION_VERSION
    from app.services.ure_recipe_admission import (PROPOSAL_VERSION, MAX_PROPOSAL_NODES, MAX_PROPOSAL_EDGES, MAX_PROPOSAL_TOTAL_MINUTES)
    from app.services.ure_recipe_capabilities import RegisteredRecipeCapability

    if (type(actor_key) is not str or not actor_key
            or type(scope) is not tuple or len(scope) != 2
            or any(type(item) is not str or not item for item in scope)
            or type(capabilities) is not dict
            or any(type(item) is not RegisteredRecipeCapability or key != item.capability_id
                   for key, item in capabilities.items())
            or scope[0] not in {"saved", "ephemeral"}):
        raise ValueError("live recipe context required")
    from app.services.urc_catalogue import CATALOGUE_VERSION
    schema_digest = _context_digest({
        "urc_catalogue_version": CATALOGUE_VERSION,
        "dependency_version": DEPENDENCY_VERSION,
        "proposal_version": PROPOSAL_VERSION,
        "composition_version": COMPOSITION_VERSION,
        "node_keys": ("node_id", "capability_id", "repeat"),
        "max_nodes": MAX_PROPOSAL_NODES,
        "max_edges": MAX_PROPOSAL_EDGES,
        "max_total_minutes": MAX_PROPOSAL_TOTAL_MINUTES,
        "max_repeat": 16,
    })
    formula_digest = _context_digest({
        "production": "ure-production-batches-v2",
        "allocation": "ure-allocation-v1",
        "evolution": "ure-evolution-v1",
        "composition": COMPOSITION_VERSION,
    })
    world_digest = _context_digest({
        "world_id": getattr(world, "id", ""),
        "turn_index": getattr(state, "turn_index", None),
        "world_time": getattr(state, "world_time", None),
        "day_index": getattr(state, "day_index", None),
        "minute_of_day": getattr(state, "minute_of_day", None),
        "entity_attributes": getattr(state, "entity_attributes", {}),
        "world_definition": world.model_dump(mode="json") if hasattr(world, "model_dump") else None,
        "snapshot": state.model_dump(mode="json", exclude={
            "model_usage", "model_usage_total_calls", "total_estimated_cost_usd",
            "unpriced_model_calls", "budget_enabled", "budget_limit_usd",
            "budget_tracking_started_turn", "budget_spent_usd", "budget_unpriced_calls",
        }) if hasattr(state, "model_dump") else None,
    })
    permission_digest = _context_digest({
        "actor_key": actor_key,
        "scope": list(scope),
        "capabilities": [(key, capabilities[key].fingerprint) for key in sorted(capabilities)],
    })
    return RecipeDependencies(
        schema_digest=schema_digest,
        formula_digest=formula_digest,
        world_digest=world_digest,
        permission_digest=permission_digest,
    )
