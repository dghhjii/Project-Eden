"""Bounded private checkpoint codec tests, no durable schema promise."""
from dataclasses import replace
import json

import pytest

from app.services.ure_progress_checkpoint import (
    MAX_RECORDS, MAX_RECORD_BYTES, MAX_COLLECTION_BYTES,
    encode_checkpoints, decode_checkpoints,
)
from test_ure_progress_runtime import context, begin, SCOPE


def test_strict_round_trip_and_legacy_absence():
    args = context()
    cp = begin(args)
    kwargs = dict(world_id=args[0].id, scope=SCOPE)
    payload = encode_checkpoints((cp,), **kwargs)
    assert decode_checkpoints(payload, **kwargs) == (cp,)
    assert encode_checkpoints(decode_checkpoints(payload, **kwargs), **kwargs) == payload
    assert decode_checkpoints(None, **kwargs) == ()
    assert decode_checkpoints("[]", **kwargs) == ()
    with pytest.raises(ValueError):
        decode_checkpoints("null", **kwargs)


def test_scope_and_duplicate_identity():
    args = context()
    cp = begin(args)
    kwargs = dict(world_id=args[0].id, scope=SCOPE)
    with pytest.raises(ValueError):
        encode_checkpoints((cp, replace(cp, carry=1)), **kwargs)
    payload = encode_checkpoints((cp,), **kwargs)
    with pytest.raises(ValueError):
        decode_checkpoints(payload, world_id=args[0].id, scope=("saved", "other"))
    with pytest.raises(ValueError):
        decode_checkpoints(payload, world_id="foreign", scope=SCOPE)
    with pytest.raises(ValueError):
        decode_checkpoints(json.dumps(json.loads(payload)*2), **kwargs)


@pytest.mark.parametrize("key,value", [
    ("version", 999), ("version", True), ("carry", True), ("carry", -1),
    ("progress_witness", 1.0), ("last_end_minute", -1),
    ("configuration_digest", "invalid"), ("last_attempt_id", 7),
    ("unknown", 0), ("last_attempt_id", "x"*MAX_RECORD_BYTES),
])
def test_malformed_record(key, value):
    args = context()
    kwargs = dict(world_id=args[0].id, scope=SCOPE)
    raw = json.loads(encode_checkpoints((begin(args),), **kwargs))
    raw[0][key] = value
    with pytest.raises(ValueError):
        decode_checkpoints(json.dumps(raw), **kwargs)


def test_local_capacity_and_duplicate_json_fields():
    args = context()
    cp = begin(args)
    kwargs = dict(world_id=args[0].id, scope=SCOPE)
    records = tuple(replace(cp, identity=replace(cp.identity, project_id=f"project-{i}"))
                    for i in range(MAX_RECORDS))
    assert MAX_RECORDS == 64 and MAX_RECORD_BYTES == 4096
    assert decode_checkpoints(encode_checkpoints(records, **kwargs), **kwargs) == records
    with pytest.raises(ValueError):
        encode_checkpoints(records + (cp,), **kwargs)
    with pytest.raises(ValueError):
        decode_checkpoints(" "* (MAX_COLLECTION_BYTES + 1), **kwargs)
    payload = encode_checkpoints((cp,), **kwargs)
    with pytest.raises(ValueError):
        decode_checkpoints(payload.replace('"carry":0', '"carry":0,"carry":0'), **kwargs)



def test_decoder_rejects_noncanonical_json_aliases():
    args = context()
    kwargs = dict(world_id=args[0].id, scope=SCOPE)
    payload = encode_checkpoints((begin(args),), **kwargs)

    with pytest.raises(ValueError, match="noncanonical"):
        decode_checkpoints(payload + " ", **kwargs)
    with pytest.raises(ValueError, match="noncanonical"):
        decode_checkpoints(payload.replace('{"carry":', '{ "carry":', 1), **kwargs)


def test_codec_accepts_only_the_current_explicit_checkpoint_version():
    args = context()
    kwargs = dict(world_id=args[0].id, scope=SCOPE)
    raw = json.loads(encode_checkpoints((begin(args),), **kwargs))
    assert raw[0]["version"] == 2
    raw[0]["version"] = 3
    with pytest.raises(ValueError):
        decode_checkpoints(json.dumps(raw, sort_keys=True, separators=(",", ":")), **kwargs)
    raw[0]["version"] = True
    with pytest.raises(ValueError):
        decode_checkpoints(json.dumps(raw, sort_keys=True, separators=(",", ":")), **kwargs)
