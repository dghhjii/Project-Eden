"""Version-appropriate typed view of an archived ``WorldState`` snapshot.

Old private audit receipts embed the *full* canonical WorldState that existed
when the receipt was written. A later schema may add a field with a neutral
default. Re-validating the old bytes with the current model and then demanding a
byte-identical round trip rejects the genuine old receipt even though nothing
about it changed (the new field simply did not exist yet).

This module restores such a snapshot under the canonical field set that its own
``schema_version`` owned, without weakening anything else:

- the declared version must be a supported historical integer (1..current);
- a snapshot that self-claims a field introduced *after* its declared version is
  rejected -- it was never authoritative under that schema and must not be
  promoted into new authority;
- every field owned by the archived schema must be present and byte-identical;
- nothing outside that field set is accepted (no broad unknown-field dropping);
- the returned value keeps its ORIGINAL ``schema_version`` so a downstream
  replay identity/hash still uses the archived algorithm rather than a current
  model dump that has grown new default fields.

This is a *read* projection for archival evidence only. It is never handed to a
save writer and never migrates state.
"""
from __future__ import annotations

import json

from app.schemas import WorldState

# Top-level WorldState fields introduced by a later schema version. A snapshot
# declared at or after the listed version owns the field; an older one does not.
_FIELD_INTRODUCED_AT = {
    "story_threads": 14,
    "ure_progress_checkpoints_json": 15,
    "ure_evolution_checkpoints_json": 16,
    "ure_composition_checkpoints_json": 17,
    "npl_program_instances": 18,
    "npl_event_relations": 19,
    "director_last_intervention_minute": 20,
    "director_last_intervention_turn": 20,
    "director_cooldown_until_minute": 20,
}

# The current schema default, read from the model itself so this module stays
# independent of the state-transition service (which imports it in turn).
CURRENT_VERSION = WorldState.model_fields["schema_version"].default

# Event reference fields entered the wire contract at schema 13. A snapshot
# older than that predates canonical event identity, so it cannot be restored
# under the current strict event model without silently inventing references.
_MIN_SUPPORTED_VERSION = 13


class LegacyStateViewError(ValueError):
    """The archived snapshot is not a canonical snapshot of its declared schema."""


def _canonical(value):
    return json.dumps(value, ensure_ascii=True, sort_keys=True,
                      separators=(",", ":"), allow_nan=False)


def _require(ok, reason):
    if not ok:
        raise LegacyStateViewError(reason)


def fields_owned_by_version(version: int) -> frozenset[str]:
    """Field names a canonical snapshot of ``version`` is expected to carry."""
    return frozenset(
        name for name in WorldState.model_fields
        if _FIELD_INTRODUCED_AT.get(name, 0) <= version
    )


def restore_versioned_world_state(raw, *, model=WorldState) -> WorldState:
    """Restore one archived snapshot under its own canonical field set.

    Raises ``LegacyStateViewError`` on any deviation. The returned model keeps
    the snapshot's declared ``schema_version``.
    """
    _require(type(raw) is dict, "archived world-state snapshot must be an object")
    version = raw.get("schema_version", 1)
    _require(type(version) is int, "archived world-state version must be an integer")
    _require(_MIN_SUPPORTED_VERSION <= version <= CURRENT_VERSION,
             "unsupported historical world-state snapshot version")

    owned = fields_owned_by_version(version)
    unknown = set(raw) - owned
    _require(not unknown, "archived world-state snapshot carries a field its schema did not own")
    missing = owned - set(raw)
    _require(not missing, "archived world-state snapshot is missing an owned field")

    value = model.model_validate_json(_canonical(raw))
    _require(value.schema_version == version,
             "archived world-state version was rewritten during restore")
    dumped = value.model_dump(mode="json")
    expected = {name: dumped[name] for name in owned}
    _require(_canonical(expected) == _canonical(raw),
             "noncanonical archived world-state snapshot")
    return value
