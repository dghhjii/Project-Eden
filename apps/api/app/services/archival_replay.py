"""Explicit scope for replaying an archived audit at its ORIGINAL schema version.

A saved private audit receipt embeds the exact snapshot that existed when the
receipt was written, including that snapshot's ``schema_version``. The runtime's
replay identity hashes that version, so a faithful replay must present the
archived version -- not silently upgrade it, which would change every historical
commitment.

Live turns always migrate to the current schema before preconditions run. The one
legitimate exception is *archival verification*, which has already proved (via
``legacy_state_view``) that the snapshot is canonical for its declared version.
Only the two audit verifiers enter this scope, and only around their own replay;
nothing here grants effects, writes state, or relaxes any live-turn gate.
"""
from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar

ARCHIVAL_REPLAY = ContextVar("eden_archival_replay", default=False)


@contextmanager
def archival_replay():
    token = ARCHIVAL_REPLAY.set(True)
    try:
        yield
    finally:
        ARCHIVAL_REPLAY.reset(token)


def is_archival_replay() -> bool:
    return bool(ARCHIVAL_REPLAY.get())
