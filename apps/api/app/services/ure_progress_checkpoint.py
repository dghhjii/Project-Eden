"""Private bounded checkpoint codec. Not a durable schema or authorization."""
from dataclasses import asdict
import json

from app.services.ure_progress import ProgressCheckpoint, ProgressIdentity

# Local candidate validation ceilings only; not a storage budget.
MAX_RECORDS = 64
MAX_RECORD_BYTES = 4096
MAX_COLLECTION_BYTES = MAX_RECORDS * MAX_RECORD_BYTES + 1024
_FIELDS = frozenset(("identity", "configuration_digest", "progress_witness",
                     "carry", "last_end_minute", "last_attempt_id", "version"))
_ID_FIELDS = frozenset(("world_id", "scope_kind", "scope_id", "actor_key", "project_id"))


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate checkpoint field")
        result[key] = value
    return result


def _dump(value):
    return json.dumps(value, ensure_ascii=True, sort_keys=True, separators=(",", ":"), allow_nan=False)


def _record(raw):
    if type(raw) is not dict or raw.keys() != _FIELDS:
        raise ValueError("invalid checkpoint fields")
    identity = raw["identity"]
    if type(identity) is not dict or identity.keys() != _ID_FIELDS:
        raise ValueError("invalid checkpoint identity fields")
    if any(type(value) is not str for value in identity.values()):
        raise ValueError("invalid checkpoint identity type")
    if any(type(raw[key]) is not int for key in
           ("progress_witness", "carry", "last_end_minute", "version")):
        raise ValueError("invalid checkpoint integer")
    if type(raw["configuration_digest"]) is not str or (
            raw["last_attempt_id"] is not None and type(raw["last_attempt_id"]) is not str):
        raise ValueError("invalid checkpoint string")
    if len(_dump(raw)) > MAX_RECORD_BYTES:
        raise ValueError("checkpoint record capacity")
    return ProgressCheckpoint(**{**raw, "identity": ProgressIdentity(**identity)})


def validate_checkpoints(records, *, world_id, scope):
    """Validate detached records, never infer a missing record from attributes."""
    if (type(world_id) is not str or type(scope) is not tuple or len(scope) != 2
            or any(type(item) is not str for item in scope)
            or scope[0] not in ("saved", "ephemeral")
            or not scope[1] or (scope[0] == "ephemeral" and scope[1] != "ephemeral")):
        raise ValueError("invalid checkpoint scope")
    if type(records) is not tuple or len(records) > MAX_RECORDS:
        raise ValueError("checkpoint collection capacity or type")
    seen = set()
    for record in records:
        if type(record) is not ProgressCheckpoint or type(record.identity) is not ProgressIdentity:
            raise ValueError("typed checkpoint required")
        if _record(asdict(record)) != record:
            raise ValueError("noncanonical checkpoint")
        identity = record.identity
        if (identity.world_id, identity.scope_kind, identity.scope_id) != (world_id, *scope):
            raise ValueError("checkpoint scope mismatch")
        if identity in seen:
            raise ValueError("duplicate checkpoint identity")
        seen.add(identity)
    return records


def encode_checkpoints(records, *, world_id, scope):
    """Canonical JSON for a bounded detached checkpoint collection."""
    validate_checkpoints(records, world_id=world_id, scope=scope)
    payload = _dump([asdict(record) for record in records])
    if len(payload) > MAX_COLLECTION_BYTES:
        raise ValueError("checkpoint collection capacity")
    return payload


def decode_checkpoints(payload, *, world_id, scope):
    """None represents absent legacy data, not permission to resume or begin."""
    if payload is None:
        return validate_checkpoints((), world_id=world_id, scope=scope)
    if type(payload) is not str or len(payload) > MAX_COLLECTION_BYTES:
        raise ValueError("invalid checkpoint payload or capacity")
    if len(payload.encode("utf-8")) > MAX_COLLECTION_BYTES:
        raise ValueError("checkpoint collection capacity")
    try:
        raw = json.loads(payload, object_pairs_hook=_unique_object)
        if type(raw) is not list or len(raw) > MAX_RECORDS:
            raise ValueError("checkpoint collection capacity or type")
        # Accept only the exact canonical representation emitted by encode.
        # This rejects whitespace, alternate key ordering/escaping and other
        # byte-level aliases for the same logical checkpoint collection.
        if _dump(raw) != payload:
            raise ValueError("noncanonical checkpoint encoding")
        records = tuple(_record(record) for record in raw)
    except (RecursionError, TypeError, OverflowError) as error:
        raise ValueError("invalid checkpoint payload") from error
    return validate_checkpoints(records, world_id=world_id, scope=scope)
