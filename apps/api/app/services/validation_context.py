"""Explicit, transaction-local validation context for private audit history.

Reading one save can touch the same immutable inputs many times inside a single
SQLite transaction: the composition validator decodes retained bundles while the
merged contest walk reads those same bundles, and both resolve the reviewed world
profile. Repeating that pure work is wasteful, but caching it *across* requests
would be wrong: a later external edit must never be served a stale proof, and a
process-wide cache can leak one database's proof into another.

This context therefore exists only for one transactional read. It:

- is created explicitly by the caller (never keyed by a connection object/id and
  never shared between requests),
- holds at most the rows actually read in that transaction,
- returns immutable decoded values and immutable profile objects,
- grants no execution permission: every caller still rechecks the actual
  scope/turn/order/cursor/baseline/tail on each invocation.

Nothing here is durable and nothing here can authorize a new action.
"""
from __future__ import annotations

from hashlib import sha256

MAX_DECODED_BUNDLES = 512


class LocalValidationContext:
    """Short-lived memoization of pure historical reads inside one transaction."""

    __slots__ = ("_bundles", "_profiles")

    def __init__(self):
        self._bundles = {}
        self._profiles = {}

    def decode_bundle(self, payload, commitment, *, world_digest, review_digest):
        """Decode one retained bundle at most once within this transaction.

        The key is the exact payload, the stored commitment and the immutable
        world/review identities, so two different rows can never alias and any
        input change is a different key. A cached value is a decoded historical
        proof, never an execution permission.
        """
        key = (payload, commitment, world_digest, review_digest)
        cached = self._bundles.get(key)
        if cached is not None:
            return cached
        from app.repositories.composition_audits import _decode_bundle_uncached
        body = _decode_bundle_uncached(payload, commitment)
        if len(self._bundles) >= MAX_DECODED_BUNDLES:
            # Bound memory even inside one pathological transaction. Dropping the
            # oldest entry only costs a re-decode; it never weakens a check.
            self._bundles.pop(next(iter(self._bundles)), None)
        self._bundles[key] = body
        return body

    def world_profile(self, world):
        """Resolve one reviewed world's profile at most once per transaction.

        The world definition is immutable for the lifetime of this transaction, so
        two calls with the same stored world must agree. The key includes the exact
        serialized world and its id, never a mutable object identity.
        """
        key = (world.id, sha256(world.model_dump_json().encode("utf-8")).hexdigest())
        cached = self._profiles.get(key)
        if cached is not None:
            return cached
        from app.services.world_profile import resolve_world_profile
        profile = resolve_world_profile(world.world_bible)
        self._profiles[key] = profile
        return profile


def new_context() -> LocalValidationContext:
    return LocalValidationContext()
