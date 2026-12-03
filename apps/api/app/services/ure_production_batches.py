"""URE2 U07: pure bounded multi-output production, not a second inventory.

Approved recipe/quality parameters and original snapshot are trusted adapter
inputs. No provider, clock, persistent writes, authorization or preview RNG.
The accepted objective_work.compute_work v1 remains unchanged.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, replace
from hashlib import sha256
import json
import re
from typing import Literal

from app.services.ure_math import Probability, Quantity, ReplayIdentity, ReplaySample, sample_replay

MAX_TICKS = 10**9
MAX_BATCHES = 720
MAX_MINUTES = 720
MAX_RESOURCES = 16
MAX_WEIGHT_SUM = 10**9
PRODUCTION_NODE = "production-batches"
PRODUCTION_FORMULA_VERSION = 2
Grade = Literal["standard", "high", "executed_failure"]
Status = Literal["ready", "blocked", "insufficient_data"]


def _int(value, low, high):
    if type(value) is not int or not low <= value <= high:
        raise ValueError("invalid bounded production integer")


def _key(value):
    if type(value) is not str or not re.fullmatch(r"[A-Za-z0-9_:-]{1,64}", value):
        raise ValueError("invalid production key")


def _ticks(value, *, positive=False):
    if type(value) is not Quantity:
        raise ValueError("typed production quantity required")
    Quantity(value.mantissa, value.scale, value.unit)
    if value.scale != 1:
        raise ValueError("production requires reviewed integer ticks")
    _int(value.mantissa, int(positive), MAX_TICKS)


def _tuple(items, cls, low, high):
    if type(items) is not tuple or not low <= len(items) <= high:
        raise ValueError("invalid production collection")
    for item in items:
        if type(item) is not cls:
            raise ValueError("invalid production entry")
        item.__post_init__()


@dataclass(frozen=True)
class InventorySlot:
    key: str
    balance: Quantity
    capacity: Quantity

    def __post_init__(self):
        _key(self.key)
        _ticks(self.balance)
        _ticks(self.capacity)
        if self.balance.unit != self.capacity.unit or not self.capacity.at_least(self.balance):
            raise ValueError("invalid production stock capacity")


@dataclass(frozen=True)
class InputDebit:
    key: str
    consumed: Quantity
    loss: Quantity

    def __post_init__(self):
        _key(self.key)
        _ticks(self.consumed, positive=True)
        _ticks(self.loss)
        if self.consumed.unit != self.loss.unit or not self.consumed.at_least(self.loss):
            raise ValueError("loss must be subset of input debit")


@dataclass(frozen=True)
class OutputYield:
    key: str
    amount: Quantity
    kind: Literal["primary", "byproduct"]

    def __post_init__(self):
        _key(self.key)
        _ticks(self.amount, positive=True)
        if self.kind not in ("primary", "byproduct"):
            raise ValueError("invalid production output role")


@dataclass(frozen=True)
class BatchOutcome:
    grade: Grade
    weight: int
    inputs: tuple[InputDebit, ...]
    outputs: tuple[OutputYield, ...]

    def __post_init__(self):
        if self.grade not in ("standard", "high", "executed_failure"):
            raise ValueError("invalid production grade")
        _int(self.weight, 1, MAX_WEIGHT_SUM)
        _tuple(self.inputs, InputDebit, 0, MAX_RESOURCES)
        _tuple(self.outputs, OutputYield, 0, MAX_RESOURCES)
        for items in (self.inputs, self.outputs):
            if len({x.key for x in items}) != len(items):
                raise ValueError("duplicate production branch resource")
        primary = any(x.kind == "primary" for x in self.outputs)
        if primary != (self.grade != "executed_failure"):
            raise ValueError("failure cannot yield primary product; success requires one")
        if self.outputs and not any(x.consumed.mantissa > x.loss.mantissa for x in self.inputs):
            raise ValueError("output requires explicit non-loss consumed input")


@dataclass(frozen=True)
class ProductionRecipe:
    key: str
    conversion_ref: str
    minutes_per_batch: int
    outcomes: tuple[BatchOutcome, ...]
    failure_authorized: bool = False

    def __post_init__(self):
        _key(self.key)
        _key(self.conversion_ref)
        _int(self.minutes_per_batch, 1, MAX_MINUTES)
        _tuple(self.outcomes, BatchOutcome, 1, 3)
        if type(self.failure_authorized) is not bool:
            raise ValueError("typed failure authorization required")
        if len({b.grade for b in self.outcomes}) != len(self.outcomes):
            raise ValueError("duplicate production grade")
        if sum(b.weight for b in self.outcomes) > MAX_WEIGHT_SUM:
            raise ValueError("production weight sum exceeds bound")
        if any(b.grade == "executed_failure" for b in self.outcomes) and not self.failure_authorized:
            raise ValueError("unapproved executed failure branch")
        if not any(b.grade != "executed_failure" for b in self.outcomes):
            raise ValueError("recipe requires a reachable product grade")
        roles = {}
        for branch in self.outcomes:
            entries = [(x.key, ("input", x.consumed.unit)) for x in branch.inputs]
            entries += [(x.key, (x.kind, x.amount.unit)) for x in branch.outputs]
            for key, role in entries:
                if key in roles and roles[key] != role:
                    raise ValueError("incompatible production resource role or unit")
                roles[key] = role
        if len(roles) > MAX_RESOURCES:
            raise ValueError("production resource count exceeds bound")

    def resources(self) -> dict[str, str]:
        return {key: unit for b in self.outcomes for key, unit in (
            [(x.key, x.consumed.unit) for x in b.inputs]
            + [(x.key, x.amount.unit) for x in b.outputs])}


@dataclass(frozen=True)
class ProductionRequest:
    actor_key: str
    recipe: ProductionRecipe
    inventory: tuple[InventorySlot, ...]
    requested_batches: int
    capacity_batches: int
    requested_minutes: int
    admitted: bool | None

    def __post_init__(self):
        _key(self.actor_key)
        if type(self.recipe) is not ProductionRecipe:
            raise ValueError("reviewed production recipe required")
        self.recipe.__post_init__()
        _tuple(self.inventory, InventorySlot, 0, MAX_RESOURCES)
        _int(self.requested_batches, 1, MAX_BATCHES)
        _int(self.capacity_batches, 0, MAX_BATCHES)
        _int(self.requested_minutes, 1, MAX_MINUTES)
        if self.admitted is not None and type(self.admitted) is not bool:
            raise ValueError("typed production admission required")
        units = self.recipe.resources()
        if len({s.key for s in self.inventory}) != len(self.inventory):
            raise ValueError("duplicate production stock")
        for stock in self.inventory:
            if stock.key not in units or stock.balance.unit != units[stock.key]:
                raise ValueError("unexpected production stock identity or unit")


@dataclass(frozen=True)
class ProductionProbe:
    status: Status
    batches: int
    minutes: int
    limits: tuple[tuple[str, int], ...]
    reasons: tuple[str, ...]


def _canonical(request: ProductionRequest) -> ProductionRequest:
    branches = tuple(replace(b, inputs=tuple(sorted(b.inputs, key=lambda x: x.key)),
                             outputs=tuple(sorted(b.outputs, key=lambda x: x.key)))
                     for b in sorted(request.recipe.outcomes, key=lambda b: b.grade))
    return replace(request, recipe=replace(request.recipe, outcomes=branches),
                   inventory=tuple(sorted(request.inventory, key=lambda s: s.key)))


def probe_production(request: ProductionRequest) -> ProductionProbe:
    """Worst-case preflight across every reachable grade, no draw or effect."""
    if type(request) is not ProductionRequest:
        raise ValueError("typed production request required")
    request.__post_init__()
    if request.admitted is False:
        return ProductionProbe("blocked", 0, 0, (), ("hard_gate",))
    if request.admitted is None:
        return ProductionProbe("insufficient_data", 0, 0, (), ("unknown_gate",))
    stocks = {s.key: s for s in request.inventory}
    missing = tuple("stock:" + key for key in sorted(set(request.recipe.resources()) - set(stocks)))
    if missing:
        return ProductionProbe("insufficient_data", 0, 0, (), missing)
    debit, output = {}, {}
    for branch in request.recipe.outcomes:
        for x in branch.inputs:
            debit[x.key] = max(debit.get(x.key, 0), x.consumed.mantissa)
        for x in branch.outputs:
            output[x.key] = max(output.get(x.key, 0), x.amount.mantissa)
    limits = (("requested_batches", request.requested_batches),
              ("batch_capacity", request.capacity_batches),
              ("time_budget", request.requested_minutes // request.recipe.minutes_per_batch))
    limits += tuple(("input:" + k, stocks[k].balance.mantissa // amount)
                    for k, amount in sorted(debit.items()))
    limits += tuple(("output:" + k, (stocks[k].capacity.mantissa - stocks[k].balance.mantissa) // amount)
                    for k, amount in sorted(output.items()))
    batches = min(n for _, n in limits)
    return ProductionProbe("ready" if batches else "blocked", batches,
                           batches * request.recipe.minutes_per_batch, limits,
                           tuple(k for k, n in limits if n == batches))


@dataclass(frozen=True)
class BatchReceipt:
    index: int
    grade: Grade
    inputs: tuple[InputDebit, ...]
    outputs: tuple[OutputYield, ...]
    minutes: int
    sample: ReplaySample | None


@dataclass(frozen=True)
class ProductionResult:
    before: ProductionRequest
    probe: ProductionProbe
    after: tuple[InventorySlot, ...]
    outcome: Literal["blocked", "insufficient_data", "success", "partial", "executed_failure"]
    batches: tuple[BatchReceipt, ...]
    identity_digest: str | None

    def commitment(self) -> str:
        """Detached correlation candidate; trusted F3 must recompute, not trust hash."""
        material = ["eden/ure2/production-batches-candidate-v1", asdict(self)]
        return sha256(json.dumps(material, ensure_ascii=True, sort_keys=True,
                                 separators=(",", ":")).encode("ascii")).hexdigest()


def _select(branches: tuple[BatchOutcome, ...], identity: ReplayIdentity, index: int):
    if len(branches) == 1:
        return branches[0], None
    denominator = sum(b.weight for b in branches)
    sub = replace(identity, node_id=f"{PRODUCTION_NODE}:{index}")
    sample = sample_replay(Probability(1, denominator), sub)
    digest = sha256(sub.canonical_bytes()).hexdigest()
    if (sample.identity_digest != digest or sample.numerator != 1
            or sample.denominator != denominator or sample.draw is None):
        raise ValueError("invalid production replay sample")
    draw = sample.draw
    Probability(0, denominator).accepts(draw)  # validates draw bounds
    cumulative = 0
    for branch in branches:
        cumulative += branch.weight
        if draw < cumulative:
            return branch, sample
    raise ValueError("invalid production grade draw")


def compute_production(request: ProductionRequest, identity: ReplayIdentity | None) -> ProductionResult:
    """Detached execution candidate after trusted authorization of all branches.

    Preflight reserves worst-case consumptions/outputs for the entire batch
    count. No branch can exceed original inventory room or create inputs.
    F3 owns exact recomputation, atomic acceptance and time/cost settlement.
    """
    probe = probe_production(request)
    request = _canonical(request)
    if probe.status != "ready":
        return ProductionResult(request, probe, request.inventory, probe.status, (), None)
    if type(identity) is not ReplayIdentity:
        raise ValueError("trusted production replay identity required")
    identity.__post_init__()
    if (identity.node_id != PRODUCTION_NODE or identity.formula_version != PRODUCTION_FORMULA_VERSION
            or identity.actor_key != request.actor_key):
        raise ValueError("wrong production replay domain or actor")
    digest = sha256(identity.canonical_bytes()).hexdigest()
    balances = {s.key: s.balance.mantissa for s in request.inventory}
    receipts = []
    for i in range(probe.batches):
        branch, sample = _select(request.recipe.outcomes, identity, i)
        for x in branch.inputs:
            balances[x.key] -= x.consumed.mantissa
        for x in branch.outputs:
            balances[x.key] += x.amount.mantissa
        receipts.append(BatchReceipt(i, branch.grade, branch.inputs, branch.outputs,
                                     request.recipe.minutes_per_batch, sample))
    # Revalidate every resulting bound; never silently clamp or grant partial
    # output on a technical error.
    after = tuple(replace(s, balance=Quantity(balances[s.key], 1, s.balance.unit))
                  for s in request.inventory)
    failed = sum(b.grade == "executed_failure" for b in receipts)
    outcome = ("executed_failure" if failed == len(receipts) else
               "partial" if failed or probe.batches < request.requested_batches else "success")
    return ProductionResult(request, probe, after, outcome, tuple(receipts), digest)
