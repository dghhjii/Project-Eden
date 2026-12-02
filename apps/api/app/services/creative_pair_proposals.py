"""F7-E09: invocation-local creative references, not effects or facts.

Only explicitly authored V3 opportunity/grant alternatives are exposed. A
primary completion may suggest one reference pair; the final ranked candidate
pool and the existing, independently admitted director choice retain authority.
"""
from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, StrictInt, StrictStr, ValidationError

from app.domain.actions import ExternalPairPayload
from app.domain.narrative_program import NarrativeProgram
from app.services import external_resource_grant as grant, opportunity_rules as op


class CreativePairSpec(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    schema_version: StrictInt = Field(ge=1, le=1)
    kind: Literal["external_pair"]
    source_turn: StrictInt = Field(ge=0)
    grant_id: StrictStr = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]{0,47}$")
    opportunity_id: StrictStr = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]{0,47}$")


@dataclass(frozen=True)
class BoundCreativePair:
    spec: CreativePairSpec
    source_digest: str
    config_digest: str


def authorized_creative_pairs(world):
    """Bounded compatible configured references, not present eligibility."""
    entries = grant.definitions(world)
    if len(entries) != 1:
        return ()
    key = entries[0].ref.id
    try:
        _, spec, _, _, _, _, _ = grant.config_for(world, key)
    except (ValueError, TypeError, KeyError):
        return ()
    if not isinstance(spec, grant.ComposableResourceGrantConfig) or spec.mode != "optional":
        return ()
    rows = []
    for slot in grant.authorized_keys(spec):
        try:
            *_, digest = grant.config_for(world, key, slot)
        except (ValueError, TypeError, KeyError):
            continue
        rows.append((key, slot, digest))
    return tuple(rows)


def bind_creative_pair(raw, source_turn, source_digest, authorized):
    if not isinstance(raw, dict):
        return None
    try:
        spec = CreativePairSpec.model_validate(raw)
    except ValidationError:
        return None
    if spec.source_turn != source_turn:
        return None
    matches = [digest for key, slot, digest in authorized
               if (key, slot) == (spec.grant_id, spec.opportunity_id)]
    if len(matches) != 1:
        return None
    return BoundCreativePair(spec, source_digest, matches[0])


def resolve_creative_pair(bound, previous, final, candidates):
    """Map to one already legal, deduplicated final proposal; never construct one."""
    if not isinstance(bound, BoundCreativePair):
        return None
    spec = bound.spec
    if (spec.source_turn != previous.turn_index
            or bound.source_digest != op.snapshot_digest(previous)
            or final.turn_index != previous.turn_index + 1):
        return None
    digest = op.snapshot_digest(final)
    matches = [p for p in candidates
               if isinstance(p.payload, ExternalPairPayload)
               and (p.payload.grant_id, p.payload.opportunity_id) == (spec.grant_id, spec.opportunity_id)
               and p.payload.config_digest == bound.config_digest
               and p.payload.base_digest == digest]
    return matches[0] if len(matches) == 1 else None


class NarrativeProgramProposal(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    schema_version: StrictInt = Field(ge=2, le=2)
    kind: Literal["narrative_program"]
    source_turn: StrictInt = Field(ge=0)
    program: NarrativeProgram


def authorized_narrative_programs(world):
    entries = grant.definitions(world)
    if len(entries) != 1:
        return ()
    key = entries[0].ref.id
    try:
        _, spec, *_ = grant.config_for(world, key)
        if not isinstance(spec, grant.ComposableResourceDebitConfig) or spec.mode != "optional":
            return ()
        return tuple((p, grant.config_for(world, key, p.opening_id)[-1])
                     for p in sorted(spec.programs, key=lambda p: p.identity()))
    except (ValueError, TypeError, KeyError):
        return ()


def bind_narrative_program(raw, source_turn, source_digest, authorized):
    """Normalize typed references, then use the existing exact pair fence."""
    if not isinstance(raw, dict):
        return None
    try:
        proposed = NarrativeProgramProposal.model_validate(raw)
    except ValidationError:
        return None
    if proposed.source_turn != source_turn:
        return None
    matches = [digest for p, digest in authorized if p.identity() == proposed.program.identity()]
    if len(matches) != 1:
        return None
    spec = CreativePairSpec(schema_version=1, kind="external_pair", source_turn=source_turn,
                           grant_id=proposed.program.debit_id, opportunity_id=proposed.program.opening_id)
    return BoundCreativePair(spec, source_digest, matches[0])
