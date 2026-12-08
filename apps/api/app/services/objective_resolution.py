"""URE-01: bounded, pure, deterministic capability-vs-difficulty calculation.

No provider, clock, state mutation, effects or authorization. The existing F2
interpreter consumes the outcome and F3 independently binds the public trace
to an actual accepted rule occurrence. Integer basis points avoid float drift.
"""
from __future__ import annotations

from base64 import urlsafe_b64decode, urlsafe_b64encode
from dataclasses import dataclass
from hashlib import sha256
import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictInt, model_validator

from app.services.ure_math import (
    BASIS_POINTS, Quantity, Probability, ReplayIdentity, ReplaySample, sample_replay, REPLAY_ALGORITHM,
)

from app.services.mixed_attributes import MixedCapabilitySpec, LayeredCapabilitySpec, LayeredCapabilityV3Spec

MAX_CHECK_VALUE = 1_000_000_000
DENOMINATOR = BASIS_POINTS * BASIS_POINTS


class ObjectiveCheckSpec(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)

    formula_version: Literal[1] = 1
    profile_version: str = Field(min_length=1, max_length=32, pattern=r"^[A-Za-z0-9_-]+$")
    capability_attribute: str = Field(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")
    unit: str = Field(min_length=1, max_length=24, pattern=r"^[A-Za-z0-9_-]+$")
    difficulty: StrictInt = Field(ge=0, le=MAX_CHECK_VALUE)
    efficiency_bp: StrictInt = Field(ge=0, le=20_000)
    compatibility_bp: StrictInt = Field(ge=0, le=20_000)
    parameter_source: Literal["curated_default", "reviewed_setting"]
    source_note: str = Field(min_length=1, max_length=120)
    # This finite slice only supports an explicitly authored PUBLIC check.
    # Private numerical reports, hidden opponent values and beliefs are not
    # supported by v1; never assume ordinary event witnesses know those.
    public_trace: StrictBool

    @model_validator(mode="after")
    def validate_public_scope(self):
        if not self.public_trace or not self.source_note.strip():
            raise ValueError("objective check requires explicit public inputs and a source note")
        return self


class ObjectiveCheckV2Spec(ObjectiveCheckSpec):
    """Explicit reviewed nonlinear probability; legacy gates still use v1 only."""

    formula_version: Literal[2]
    probability_exponent: StrictInt = Field(ge=1, le=4)

    @model_validator(mode="before")
    @classmethod
    def validate_explicit_version(cls, value):
        if isinstance(value, dict) and (type(value.get("formula_version")) is not int
                                        or value["formula_version"] != 2):
            raise ValueError("v2 check requires the explicit integer formula version 2")
        return value


class MixedObjectiveCheckSpec(ObjectiveCheckV2Spec):
    """Separate opt-in subtype; pre-U02 check serialization remains exact."""

    mixed_attributes: MixedCapabilitySpec


class LayeredObjectiveCheckSpec(ObjectiveCheckV2Spec):
    """Versioned owned-equipment projection over a reviewed reference scale."""

    layered_attributes: LayeredCapabilitySpec | LayeredCapabilityV3Spec


@dataclass(frozen=True)
class ObjectiveCheckResult:
    spec: ObjectiveCheckSpec
    capability: int
    value_source: Literal["snapshot", "configured_default"]
    effective_numerator: int
    success: bool

    def public_summary(self) -> str:
        """Exact bounded arithmetic, no raw source note or unrelated attributes."""
        whole, fraction = divmod(self.effective_numerator, DENOMINATOR)
        effective = str(whole) if not fraction else f"{whole}.{fraction:08d}".rstrip("0")
        origin = "当前状态" if self.value_source == "snapshot" else "配置初值"
        source = "设计默认参数" if self.spec.parameter_source == "curated_default" else "审核设定参数"
        return (
            f"【URE Check-v{self.spec.formula_version}/{self.spec.profile_version}；{source}；"
            f"能力={self.capability}（{origin}）；效率={self.spec.efficiency_bp}/10000；"
            f"兼容={self.spec.compatibility_bp}/10000；有效值={effective}；"
            f"难度={self.spec.difficulty}；单位={self.spec.unit}；"
            f"{'通过' if self.success else '未通过'}】"
        )


def compute_check(spec: ObjectiveCheckSpec, capability: int, *, unit: str,
                  value_source: Literal["snapshot", "configured_default"]) -> ObjectiveCheckResult:
    """Exact B * F * K >= D; eligibility and costs are outside this function."""
    # The public function also refuses a malformed/mutated caller spec.
    spec = ObjectiveCheckSpec.model_validate(spec.model_dump())
    if type(capability) is not int or not 0 <= capability <= MAX_CHECK_VALUE:
        raise ValueError("invalid objective capability")
    if unit != spec.unit:
        raise ValueError("incompatible objective units")
    if value_source not in ("snapshot", "configured_default"):
        raise ValueError("invalid capability provenance")
    effective = Quantity(capability, 1, unit).scaled(spec.efficiency_bp, spec.compatibility_bp)
    return ObjectiveCheckResult(spec, capability, value_source, effective.mantissa,
                                effective.at_least(Quantity(spec.difficulty, 1, unit)))


def _digest_token(digest: str) -> str:
    """Canonical unpadded base64url for a complete SHA-256 digest."""
    if type(digest) is not str or not re.fullmatch(r"[0-9a-f]{64}", digest):
        raise ValueError("invalid check evidence digest")
    return urlsafe_b64encode(bytes.fromhex(digest)).decode("ascii").rstrip("=")


def _digest_hex(token: str) -> str:
    if not re.fullmatch(r"[A-Za-z0-9_-]{43}", token):
        raise ValueError("invalid check evidence token")
    digest = urlsafe_b64decode(token + "=").hex()
    if _digest_token(digest) != token:
        raise ValueError("noncanonical check evidence token")
    return digest


@dataclass(frozen=True)
class ObjectiveCheckV2Result:
    """Read-only probability. No outcome exists until the authorized attempt."""

    spec: ObjectiveCheckV2Spec
    capability: int
    probability: Probability

    def public_summary(self, identity: ReplayIdentity, sample: ReplaySample) -> str:
        # Compact hexadecimal exact integers leave room for worst-case ratios,
        # three full digests, RNG version, source classification and formula inputs.
        if (sample.algorithm != REPLAY_ALGORITHM or identity.formula_version != 2
                or identity.node_id != "check"
                or sample.identity_digest != sha256(identity.canonical_bytes()).hexdigest()
                or sample.numerator != self.probability.numerator
                or sample.denominator != self.probability.denominator):
            raise ValueError("replay probability mismatch")
        draw = "-" if sample.draw is None else format(sample.draw, "x")
        block = "-" if sample.block_index is None else str(sample.block_index)
        source = "R" if self.spec.parameter_source == "reviewed_setting" else "D"
        trace = (
            f"【URE Check-v2/{self.spec.profile_version}；{source}；"
            f"A={self.capability}*{self.spec.efficiency_bp}*{self.spec.compatibility_bp}/100000000；"
            f"D={self.spec.difficulty}；k={self.spec.probability_exponent}；unit={self.spec.unit}；"
            f"p16={sample.numerator:x}/{sample.denominator:x}；draw16={draw}；i={block}；"
            f"rng=1；id={_digest_token(sample.identity_digest)}；"
            f"s={_digest_token(identity.snapshot_digest)}；c={_digest_token(identity.configuration_digest)}；"
            f"{'通过' if sample.accepted else '未通过'}】"
        )
        if len(trace) > 500:
            raise ValueError("objective replay trace exceeds event bound")
        return trace


def compute_check_v2(spec: ObjectiveCheckV2Spec, capability: int, *, unit: str) -> ObjectiveCheckV2Result:
    """Exact ratio probability; zero compatibility is an absolute gate."""
    spec = ObjectiveCheckV2Spec.model_validate(spec.model_dump())
    if type(capability) is not int or not 0 <= capability <= MAX_CHECK_VALUE:
        raise ValueError("invalid objective capability")
    if unit != spec.unit:
        raise ValueError("incompatible objective units")
    if spec.compatibility_bp == 0:
        raise ValueError("absolute incompatibility")
    effective = Quantity(capability, 1, unit).scaled(spec.efficiency_bp, spec.compatibility_bp)
    chance = Probability.capability_ratio(effective, Quantity(spec.difficulty, 1, unit),
                                        exponent=spec.probability_exponent)
    return ObjectiveCheckV2Result(spec, capability, chance)


# This is a diagnostic reader of an accepted, retained rule event, never an
# authorization parser for model prose or client-carried ephemeral history.
# D/R denote curated design defaults/reviewed setting; hexadecimal p and draw
# are exact integers, not rounded display percentages.
_CHECK_V2_TRACE = re.compile(
    r"【URE Check-v2/[A-Za-z0-9_-]{1,32}；[DR]；"
    r"A=(\d{1,10})\*(\d{1,5})\*(\d{1,5})/100000000；"
    r"D=(\d{1,10})；k=([1-4])；unit=([A-Za-z0-9_-]{1,24})；"
    r"p16=([0-9a-f]{1,64})/([0-9a-f]{1,64})；draw16=([0-9a-f]{1,64}|-)；"
    r"i=([0-7]|-)；rng=1；id=([A-Za-z0-9_-]{43})；"
    r"s=([A-Za-z0-9_-]{43})；c=([A-Za-z0-9_-]{43})；(通过|未通过)】\Z"
)


def replay_public_check(summary: str, *, world_id: str, scope: tuple[str, str],
                        attempt_id: str, actor_key: str) -> ReplaySample:
    """Reproduce an accepted public check's exact probability/draw from retained evidence.

    Caller must obtain event identity and scope from the trusted saved record.
    This verifies arithmetic and deterministic replay, not the truth of a hash
    commitment without the historical inputs or the authority of supplied prose.
    """
    if type(summary) is not str or len(summary) > 500:
        raise ValueError("invalid retained check summary")
    match = _CHECK_V2_TRACE.search(summary)
    if match is None:
        raise ValueError("missing versioned check replay evidence")
    a, eff, compat, difficulty, exponent = map(int, match.groups()[:5])
    unit, p, denominator, draw, block, identity_token, snapshot, config, outcome = match.groups()[5:]
    if not (0 <= a <= MAX_CHECK_VALUE and 0 <= difficulty <= MAX_CHECK_VALUE
            and 0 <= eff <= 20000 and 1 <= compat <= 20000):
        raise ValueError("invalid retained check inputs")
    chance = Probability.capability_ratio(Quantity(a, 1, unit).scaled(eff, compat),
                                        Quantity(difficulty, 1, unit), exponent=exponent)
    if (int(p, 16), int(denominator, 16)) != (chance.numerator, chance.denominator):
        raise ValueError("retained check probability mismatch")
    if not isinstance(scope, tuple) or len(scope) != 2:
        raise ValueError("trusted retained check scope required")
    identity = ReplayIdentity(world_id, scope[0], scope[1], attempt_id, actor_key,
                              "check", 2, _digest_hex(snapshot), _digest_hex(config))
    if sha256(identity.canonical_bytes()).hexdigest() != _digest_hex(identity_token):
        raise ValueError("retained check identity mismatch")
    receipt = sample_replay(chance, identity)
    if (receipt.draw != (None if draw == "-" else int(draw, 16))
            or receipt.block_index != (None if block == "-" else int(block))
            or receipt.accepted != (outcome == "通过")):
        raise ValueError("retained check replay mismatch")
    return receipt


def has_configured_objective_action(mechanics: dict) -> bool:
    actions = mechanics.get("actions") if isinstance(mechanics, dict) else None
    return isinstance(actions, dict) and any(
        isinstance(action, dict) and (action.get("objective_check") is not None
                                      or action.get("objective_work") is not None
                                      or action.get("objective_work_gate") is not None
                                      or action.get("objective_allocation_gate") is not None
                                      or action.get("objective_contest") is not None
                                      or "directed_contest" in action
                                      or bool(action.get("objective_parameter_evidence")))
        for action in actions.values()
    )
