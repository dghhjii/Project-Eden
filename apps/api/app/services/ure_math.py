"""URE 2.0 U01-A: exact, bounded, dimension-tagged fixed-point arithmetic.

Pure bounded arithmetic and deterministic replay only. No world reads, effects,
permission, ambient randomness, clock or persistence. A quantity's unit is an opaque, explicitly reviewed identity:
no implicit cross-world/unit conversion, no coercion of bool or float.
"""
from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256, shake_256
import json
from math import gcd, prod
import re

BASIS_POINTS = 10_000
MAX_MANTISSA = 10 ** 32
MAX_SCALE = 10 ** 16
MAX_INTERVAL_MINUTES = 720
_SCALES = frozenset(10 ** power for power in range(17))


def _integer(value: int, minimum: int, maximum: int) -> int:
    if type(value) is not int or not minimum <= value <= maximum:
        raise ValueError("invalid bounded integer")
    return value


@dataclass(frozen=True)
class Quantity:
    """Nonnegative amount, mantissa / scale; no rounding before a consumer boundary."""

    mantissa: int
    scale: int
    unit: str

    def __post_init__(self):
        _integer(self.mantissa, 0, MAX_MANTISSA)
        if type(self.scale) is not int or self.scale not in _SCALES:
            raise ValueError("unsupported fixed-point scale")
        if not isinstance(self.unit, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,24}", self.unit):
            raise ValueError("invalid quantity unit")

    def scaled(self, *factors_bp: int) -> Quantity:
        """Apply bounded dimensionless factors once, retaining exact numerator."""
        if not 1 <= len(factors_bp) <= 4:
            raise ValueError("invalid factor count")
        scale = self.scale * BASIS_POINTS ** len(factors_bp)
        if scale > MAX_SCALE:
            raise ValueError("fixed-point precision limit")
        # Validate every operand first. Exact bounded multiplication must
        # not depend on factor order (including an explicit zero factor).
        for factor in factors_bp:
            _integer(factor, 0, 2 * BASIS_POINTS)
        mantissa = self.mantissa * prod(factors_bp)
        _integer(mantissa, 0, MAX_MANTISSA)
        return Quantity(mantissa, scale, self.unit)

    def at_least(self, other: Quantity) -> bool:
        if not isinstance(other, Quantity) or self.unit != other.unit:
            raise ValueError("incompatible quantity units")
        return self.mantissa * other.scale >= other.mantissa * self.scale

    def floor(self) -> int:
        return self.mantissa // self.scale


@dataclass(frozen=True)
class IntegratedAmount:
    """Whole output units and an exact remainder in the rate's denominator."""

    whole: int
    remainder: int
    scale: int
    unit: str


def integrate_rate(rate_per_minute: Quantity, minutes: int, *,
                   remainder: int = 0) -> IntegratedAmount:
    """Integrate one approved interval; caller owns the single authoritative clock.

    Remainder belongs to exactly the same unit and scale and is supplied by a
    trusted consumer. This helper does not allocate time or persist a remainder.
    """
    if not isinstance(rate_per_minute, Quantity):
        raise ValueError("expected a typed rate")
    _integer(minutes, 0, MAX_INTERVAL_MINUTES)
    _integer(remainder, 0, rate_per_minute.scale - 1)
    total = rate_per_minute.mantissa * minutes + remainder
    _integer(total, 0, MAX_MANTISSA)
    whole, residual = divmod(total, rate_per_minute.scale)
    return IntegratedAmount(whole, residual, rate_per_minute.scale, rate_per_minute.unit)


# Cross-products of two valid Quantity values, raised to at most power 4,
# remain bounded even for extreme ratios. Never round to a percent or float.
MAX_PROBABILITY_DENOMINATOR = 2 * (MAX_MANTISSA * MAX_SCALE) ** 4


@dataclass(frozen=True)
class Probability:
    """Exact rational probability; a trusted caller supplies a uniform draw."""

    numerator: int
    denominator: int

    def __post_init__(self):
        _integer(self.denominator, 1, MAX_PROBABILITY_DENOMINATOR)
        _integer(self.numerator, 0, self.denominator)

    def accepts(self, draw: int) -> bool:
        return _integer(draw, 0, self.denominator - 1) < self.numerator

    @classmethod
    def capability_ratio(cls, capability: Quantity, difficulty: Quantity, *,
                         exponent: int = 1) -> Probability:
        """A^k / (A^k + D^k), in one compatible channel; both zero means zero.

        This is a probability calculation, NOT eligibility or a random draw.
        The caller must validate hard gates and bind an authorized attempt
        before sampling. Do not infer units, world scale, or exponent.
        """
        _integer(exponent, 1, 4)
        if (not isinstance(capability, Quantity) or not isinstance(difficulty, Quantity)
                or capability.unit != difficulty.unit):
            raise ValueError("incompatible probability inputs")
        a = capability.mantissa * difficulty.scale
        d = difficulty.mantissa * capability.scale
        if a == 0:
            return cls(0, 1)
        if d == 0:
            return cls(1, 1)
        common = gcd(a, d)
        a, d = (a // common) ** exponent, (d // common) ** exponent
        return cls(a, a + d)


# Versioned replay kernel for explicitly authorized future v2 consumers.
# SHAKE256 yields a fixed 768-bit block; the largest valid denominator is
# under 2**640. Reject the incomplete top interval before taking modulo.
# A bounded failure is an error, never a biased fallback or a reroll.
REPLAY_ALGORITHM = "eden/ure2/replay-v1"
REPLAY_BLOCK_BYTES = 96
MAX_REPLAY_BLOCKS = 8


@dataclass(frozen=True)
class ReplayIdentity:
    """Trusted, invocation-local identity, NOT a player/model request field.

    The caller must bind a real attempt and supply mechanical snapshot/config
    digests. For saved turns scope_id is the persistent save identity; the
    ephemeral scope is explicitly stateless and offers no anti-replay ledger.
    """

    world_id: str
    scope_kind: str
    scope_id: str
    attempt_id: str
    actor_key: str
    node_id: str
    formula_version: int
    snapshot_digest: str
    configuration_digest: str

    def __post_init__(self):
        if self.scope_kind not in ("saved", "ephemeral"):
            raise ValueError("invalid replay scope")
        for item in (self.world_id, self.scope_id, self.attempt_id,
                     self.actor_key, self.node_id):
            if (type(item) is not str or not 1 <= len(item) <= 256
                    or not item.isprintable() or not item.strip()):
                raise ValueError("invalid replay identity field")
        if self.scope_kind == "ephemeral" and self.scope_id != "ephemeral":
            raise ValueError("ephemeral replay has no persistent save identity")
        _integer(self.formula_version, 2, 2 ** 31 - 1)
        for digest in (self.snapshot_digest, self.configuration_digest):
            if type(digest) is not str or not re.fullmatch(r"[0-9a-f]{64}", digest):
                raise ValueError("invalid replay digest")

    def canonical_bytes(self) -> bytes:
        # JSON array is ordered and unambiguous even when IDs contain separators.
        return json.dumps([
            REPLAY_ALGORITHM, self.world_id, self.scope_kind, self.scope_id,
            self.attempt_id, self.actor_key, self.node_id, self.formula_version,
            self.snapshot_digest, self.configuration_digest,
        ], ensure_ascii=True, separators=(",", ":")).encode("ascii")


@dataclass(frozen=True)
class ReplaySample:
    """Pure receipt candidate; it cannot authorize an effect or persist itself."""

    identity_digest: str
    numerator: int
    denominator: int
    draw: int | None
    block_index: int | None
    accepted: bool
    algorithm: str = REPLAY_ALGORITHM

    def commitment(self) -> str:
        """Backend-only exact F2/F3 receipt correlation, not an authorization."""
        material = json.dumps([
            self.algorithm, self.identity_digest, self.numerator, self.denominator,
            self.draw, self.block_index, self.accepted,
        ], ensure_ascii=True, separators=(",", ":")).encode("ascii")
        return sha256(material).hexdigest()


def sample_replay(chance: Probability, identity: ReplayIdentity) -> ReplaySample:
    """Sample a reduced exact rational probability from one replay substream.

    Eligibility, legal costs, and attempt identity must already be verified.
    This is not a preview API. No global RNG, float, or ambient entropy; the
    same inputs reproduce the receipt independent of invocation order.
    """
    if not isinstance(chance, Probability) or not isinstance(identity, ReplayIdentity):
        raise ValueError("invalid replay inputs")
    common = gcd(chance.numerator, chance.denominator)
    probability = Probability(chance.numerator // common, chance.denominator // common)
    material = identity.canonical_bytes()
    digest = sha256(material).hexdigest()
    if probability.numerator in (0, probability.denominator):
        return ReplaySample(digest, probability.numerator, probability.denominator,
                            None, None, probability.numerator != 0)
    space = 1 << (REPLAY_BLOCK_BYTES * 8)
    limit = space - space % probability.denominator
    for block in range(MAX_REPLAY_BLOCKS):
        value = int.from_bytes(
            shake_256(material + b"\x00" + block.to_bytes(1, "big")).digest(REPLAY_BLOCK_BYTES),
            "big",
        )
        if value < limit:
            draw = value % probability.denominator
            return ReplaySample(digest, probability.numerator, probability.denominator,
                                draw, block, probability.accepts(draw))
    raise ValueError("bounded replay sampling exhausted")
