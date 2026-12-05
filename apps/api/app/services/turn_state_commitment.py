"""Private per-turn accepted post-state commitment (SQLite schema 10).

One accepted turn writes exactly one canonical projected ``WorldState``. A
commitment to that exact value closes the tail/interleaving boundary between a
composed v2 recipe and later ordinary turns *without* storing a second copy of
the state and *without* becoming a second balance/state authority.

The format is versioned and domain-separated, and records the canonical
algorithm plus the WorldState schema version used to produce the digest, so a
future additive schema field cannot silently re-hash an old row.
"""
from __future__ import annotations

import json
from hashlib import sha256

COMMITMENT_VERSION = 1
COMMITMENT_ALGORITHM = "eden/turn-post-state/canonical-worldstate-v1"
MAX_COMMITMENT_BYTES = 512


class StateCommitmentError(ValueError):
    """A malformed or inconsistent per-turn post-state commitment."""


def _canonical(value):
    return json.dumps(value, ensure_ascii=True, sort_keys=True,
                      separators=(",", ":"), allow_nan=False)


def state_digest(world_id: str, session_id: str, turn_index: int,
                 state_json: dict) -> str:
    """Digest of the exact canonical post-turn state bound to its turn identity."""
    payload = [
        COMMITMENT_ALGORITHM, world_id, session_id, turn_index, state_json,
    ]
    return sha256(_canonical(payload).encode("ascii")).hexdigest()


def build_state_commitment(world_id: str, session_id: str, turn_index: int,
                           state) -> str:
    """Build the stored commitment text from the repository's final value."""
    if type(turn_index) is not int or turn_index < 0:
        raise StateCommitmentError("invalid commitment turn index")
    dumped = state.model_dump(mode="json")
    schema = dumped.get("schema_version")
    if type(schema) is not int or schema < 1:
        raise StateCommitmentError("invalid commitment state schema version")
    record = {
        "version": COMMITMENT_VERSION,
        "algorithm": COMMITMENT_ALGORITHM,
        "state_schema": schema,
        "digest": state_digest(world_id, session_id, turn_index, dumped),
    }
    text = _canonical(record)
    if len(text.encode("utf-8")) > MAX_COMMITMENT_BYTES:
        raise StateCommitmentError("commitment exceeds its byte envelope")
    return text


def parse_state_commitment(raw) -> dict:
    """Strictly parse a stored commitment; any deviation fails closed."""
    if type(raw) is not str or not raw or not raw.isascii():
        raise StateCommitmentError("missing or noncanonical state commitment")
    if len(raw.encode("utf-8")) > MAX_COMMITMENT_BYTES:
        raise StateCommitmentError("state commitment exceeds its byte envelope")
    try:
        record = json.loads(raw)
    except (TypeError, ValueError) as error:
        raise StateCommitmentError("invalid state commitment") from error
    if (type(record) is not dict
            or set(record) != {"version", "algorithm", "state_schema", "digest"}):
        raise StateCommitmentError("unexpected state commitment fields")
    if record["version"] != COMMITMENT_VERSION or record["algorithm"] != COMMITMENT_ALGORITHM:
        raise StateCommitmentError("unsupported state commitment version")
    schema = record["state_schema"]
    digest = record["digest"]
    if type(schema) is not int or schema < 1:
        raise StateCommitmentError("invalid commitment state schema")
    if (type(digest) is not str or len(digest) != 64
            or any(c not in "0123456789abcdef" for c in digest)):
        raise StateCommitmentError("invalid commitment digest")
    if _canonical(record) != raw:
        raise StateCommitmentError("noncanonical state commitment encoding")
    return record


def verify_state_commitment(raw, world_id: str, session_id: str,
                            turn_index: int, state) -> None:
    """Require a stored commitment to match the exact provided state."""
    record = parse_state_commitment(raw)
    actual = parse_state_commitment(
        build_state_commitment(world_id, session_id, turn_index, state))
    if record != actual:
        raise StateCommitmentError("state commitment does not match the stored state")
