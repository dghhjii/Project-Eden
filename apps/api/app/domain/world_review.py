"""Durable confirmation receipt for an immutable WorldDefinition snapshot.

This records a local client's explicit confirmation, not semantic/source truth,
authentication, or model approval. Legacy worlds have no fabricated receipt.
"""
from __future__ import annotations

import hashlib
import json
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.schemas import WorldDefinition

MAX_REVIEW_REVISIONS = 12


def digest_text(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def stored_world_digest(world_json: str) -> str:
    # Digest the exact stored JSON snapshot, not newly supplied schema defaults
    # on later reads. Canonical key ordering is independent of SQL serialization.
    return digest_text(json.dumps(json.loads(world_json), ensure_ascii=False,
                                  sort_keys=True, separators=(",", ":")))


def world_digest(world: WorldDefinition) -> str:
    return stored_world_digest(world.model_dump_json())


class RevisionIdentity(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", frozen=True)

    revision_id: str = Field(pattern=r"^[0-9a-f]{32}$")
    parent_revision_id: str | None = Field(default=None, pattern=r"^[0-9a-f]{32}$")
    number: int = Field(ge=1, le=MAX_REVIEW_REVISIONS)
    origin: Literal["compile", "recompile", "manual_edit"]
    world_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    source_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    input_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    source_name: str = Field(max_length=240)


class WorldReviewReceipt(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", frozen=True)

    schema_version: Literal[1] = 1
    status: Literal["user_confirmed"] = "user_confirmed"
    draft_id: str = Field(pattern=r"^[0-9a-f]{32}$")
    confirmed_revision_id: str = Field(pattern=r"^[0-9a-f]{32}$")
    history: tuple[RevisionIdentity, ...] = Field(min_length=1, max_length=MAX_REVIEW_REVISIONS)

    @model_validator(mode="after")
    def check_lineage(self):
        seen = set()
        parent = None
        for number, item in enumerate(self.history, 1):
            if (item.number != number or item.parent_revision_id != parent
                    or item.revision_id in seen
                    or (item.origin == "compile") != (number == 1)):
                raise ValueError("invalid review revision lineage")
            if item.origin == "manual_edit":
                previous = self.history[number - 2]
                if (item.source_sha256, item.source_name, item.input_sha256) != (
                    previous.source_sha256, previous.source_name, previous.input_sha256
                ):
                    raise ValueError("manual revision changed its compilation input")
            seen.add(item.revision_id)
            parent = item.revision_id
        if self.confirmed_revision_id != parent:
            raise ValueError("confirmation is not the current revision")
        return self


def validate_review_snapshot(world_json: str, receipt: WorldReviewReceipt,
                             source_text: str, source_name: str) -> None:
    current = receipt.history[-1]
    if (current.world_sha256 != stored_world_digest(world_json)
            or current.source_sha256 != digest_text(source_text)
            or current.source_name != source_name):
        raise ValueError("review receipt does not match the saved world/source")
