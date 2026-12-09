"""URS R01: reviewed, genre-neutral entitlement pools on existing EntityState.

This slice exposes facts, not action authority. R02 must add trusted transitions
before a pool can change; R03 must bind governance consumers explicitly.
"""
from __future__ import annotations

import json
from fractions import Fraction
from typing import Literal

from pydantic import Field, model_validator

from app.domain.entities import ComponentInstance, DomainModel, EntityRef, EntityState

KIND = "rights_pool"
CONFIG = "eden_urs_rights"
STATE = "eden_urs_rights_state"
MAX_POOLS = 64
MAX_HOLDERS = 100
MAX_UNITS = 10**9

Right = Literal["ownership", "revenue", "vote", "root_authority", "use"]


class Holding(DomainModel):
    holder: EntityRef
    units: int = Field(ge=1, le=MAX_UNITS)


class Term(DomainModel):
    operation: Literal["transfer", "grant", "issue", "inherit", "distribute"]
    source: EntityRef | None = None
    recipient: EntityRef | None = None
    units: int = Field(default=0, ge=0, le=MAX_UNITS)
    cash: int = Field(default=0, ge=0, le=MAX_UNITS)
    # Review supplies subjective opportunity values, not consent or profit.
    npc_values: dict[str, int] = Field(default_factory=dict, max_length=32)


class StandingDistribution(DomainModel):
    """Explicit reviewed mandate, never inferred from ownership or cash alone."""
    market: str | None = Field(default=None,min_length=1,max_length=64)
    interval_minutes: int = Field(default=60,ge=15,le=10080)
    action: Literal["trade","internal_reform","other"] = "trade"
    rate_bp: int = Field(ge=1, le=10000)
    cash_reserve: int = Field(default=0, ge=0, le=MAX_UNITS)
    max_payment: int = Field(ge=1, le=MAX_UNITS)


class InvestmentPolicy(DomainModel):
    """Reviewed opportunity bounds, not a fixed deal or pre-signed consent."""
    market: str | None = Field(default=None,min_length=1,max_length=64)
    signal_attribute: str | None = None
    candidate_attribute: str | None = None
    minimum_candidate_value: int = Field(default=0,ge=0,le=MAX_UNITS)
    interval_minutes: int = Field(default=60,ge=15,le=10080)
    action: Literal["trade","internal_reform","other"] = "trade"
    subscribers: list[EntityRef] = Field(min_length=1, max_length=8)
    issue_units: int = Field(ge=1, le=MAX_UNITS)
    min_payment: int = Field(ge=0, le=MAX_UNITS)
    max_payment: int = Field(ge=0, le=MAX_UNITS)
    cash_target: int = Field(default=MAX_UNITS,ge=1,le=MAX_UNITS)
    investor_reserve: int = Field(default=0, ge=0, le=MAX_UNITS)
    min_yield_bp: int = Field(default=500, ge=0, le=10000)

    @model_validator(mode="after")
    def bounds(self):
        if bool(self.market)==bool(self.signal_attribute) or self.min_payment>self.max_payment or len({r.storage_key for r in self.subscribers})!=len(self.subscribers):
            raise ValueError("invalid investment policy bounds")
        return self


class RightsPool(DomainModel):
    target: EntityRef
    mode: Literal["share", "exclusive", "eligibility"]
    rights: list[Right] = Field(min_length=1, max_length=5)
    issued_units: int = Field(ge=1, le=MAX_UNITS)
    holders: list[Holding] = Field(min_length=1, max_length=MAX_HOLDERS)
    transfer_rule: Literal["none", "consent", "approved"] = "none"
    succession_rule: Literal["none", "approved"] = "none"
    investment_policy: InvestmentPolicy | None = None
    financial_approval: Literal["unanimous", "charter"] = "unanimous"
    standing_distribution: StandingDistribution | None = None
    cash_attribute: str | None = None
    distribution_budget_attribute: str | None = None
    representatives: dict[str, str] = Field(default_factory=dict, max_length=32)
    terms: dict[str, Term] = Field(default_factory=dict, max_length=16)
    governs_offices: list[str] = Field(default_factory=list, max_length=16)
    board_offices: list[str] = Field(default_factory=list, max_length=16)
    managed_offices: list[str] = Field(default_factory=list, max_length=16)
    board_approval_bp: int = Field(default=5001, ge=1, le=10000)
    board_quorum_bp: int = Field(default=5000, ge=1, le=10000)


    @model_validator(mode="after")
    def validate_pool(self):
        if len(self.rights) != len(set(self.rights)):
            raise ValueError("duplicate right")
        keys = [h.holder.storage_key for h in self.holders]
        if len(keys) != len(set(keys)):
            raise ValueError("duplicate holder")
        if any(h.holder.kind not in {"character", "faction"} for h in self.holders):
            raise ValueError("rights holders must be persons or organizations")
        if any(h.holder == self.target for h in self.holders):
            raise ValueError("self holding")
        if sum(h.units for h in self.holders) != self.issued_units:
            raise ValueError("issued units must equal recorded holdings")
        if self.mode == "exclusive" and self.issued_units != 1:
            raise ValueError("exclusive rights require one indivisible unit")
        if self.mode == "eligibility" and any(h.units != 1 for h in self.holders):
            raise ValueError("eligibility is not a weighted share")
        if "root_authority" in self.rights and (
            self.mode != "exclusive" or self.rights != ["root_authority"]
            or self.transfer_rule != "none"
        ):
            raise ValueError("root authority is exclusive, independent and non-tradable")
        if "ownership" in self.rights and self.mode == "eligibility":
            raise ValueError("eligibility does not confer ownership")
        return self


def _ownership_edges(entries):
    """Direct ownership edges are holder -> target; never administrative edges."""
    edges = {}
    for _, spec in entries.values():
        if "ownership" not in spec.rights or spec.target.kind != "faction":
            continue
        for h in spec.holders:
            if h.holder.kind == "faction":
                edges.setdefault(h.holder.storage_key, set()).add(spec.target.storage_key)
    return edges


def _reject_cycles(edges):
    active, finished = set(), set()

    def visit(node):
        if node in active:
            raise ValueError("cyclic organizational ownership is not supported")
        if node in finished:
            return
        active.add(node)
        for child in sorted(edges.get(node, ())):
            visit(child)
        active.remove(node)
        finished.add(node)

    for node in sorted(edges):
        visit(node)


def configurations(world):
    bible = world.world_bible
    candidates = [
        e for e in bible.entities
        if e.ref.kind == KIND or CONFIG in e.components or STATE in e.components
    ]
    if not candidates:
        return {}
    if len(candidates) > MAX_POOLS:
        raise ValueError("rights pool capacity")
    people = {"character:" + p.id for p in bible.characters if p.id}
    organizations = {"faction:" + f.id for f in bible.factions if f.id}
    targets = people | organizations | {
        "location:" + loc.id for loc in bible.locations if loc.id
    } | {e.ref.storage_key for e in bible.entities if e.ref.kind != KIND}
    entries, occupied = {}, set()
    for e in candidates:
        if (
            e.ref.kind != KIND or set(e.components) != {CONFIG}
            or e.attribute_schema or e.components[CONFIG].schema_version != 1
            or e.ref.id in entries
            or e.provenance.source_kind != "creative_addition"
            or not e.provenance.note.strip()
        ):
            raise ValueError("rights pool must be a reviewed native extension")
        spec = RightsPool.model_validate(e.components[CONFIG].data)
        # A person can hold rights, but is not a transferable rights object.
        if spec.target.storage_key not in targets or spec.target.kind in {"character", KIND}:
            raise ValueError("unknown or invalid rights target")
        if "root_authority" in spec.rights and spec.target.kind != "faction":
            raise ValueError("root authority must bind an organization")
        if any(h.holder.storage_key not in people | organizations for h in spec.holders):
            raise ValueError("unknown reviewed rights holder")
        # One pool per target and right in V1. Separate revenue/vote pools are
        # permitted, without equating a vote with ownership or a management job.
        for right in spec.rights:
            key = (spec.target.storage_key, right)
            if key in occupied:
                raise ValueError("overlapping rights pools")
            occupied.add(key)
        entries[e.ref.id] = (e, spec)
    _reject_cycles(_ownership_edges(entries))
    from app.services.urs_transactions import validate_terms
    validate_terms(world, entries, people, organizations)
    return entries


def _initial(entity, spec):
    return EntityState(
        ref=entity.ref,
        components={
            STATE: ComponentInstance(
                type_id=STATE, data={
                    "issued_units": spec.issued_units,
                    "holders": [
                        h.model_dump(mode="json")
                        for h in sorted(spec.holders, key=lambda x: x.holder.storage_key)
                    ],
                },
            )
        },
    )


def initialize(world, state):
    entries = configurations(world)
    if not entries:
        return
    if any(
        r.ref.kind == KIND or CONFIG in r.components or STATE in r.components
        for r in state.entity_states
    ):
        raise ValueError("rights initialization must not overwrite an existing pool")
    state.entity_states = state.entity_states + [
        _initial(e, spec) for e, spec in entries.values()
    ]


def current_entries(world, state, *, through_turn=None):
    from app.services.urs_transactions import replay
    return replay(world, state, through_turn=through_turn)


def validate_snapshot(world, state):
    entries = current_entries(world, state)
    from app.services.urs_capital import validate_snapshot as validate_capital
    validate_capital(world, state, entries)


def direct_fraction(world, state, holder: EntityRef, target: EntityRef, right: Right):
    """Exact share of one right, independent of membership and office.

    An eligibility pool is not a transferable proportion, so query units instead.
    """
    for _, spec in current_entries(world, state).values():
        if spec.target == target and right in spec.rights:
            if spec.mode == "eligibility":
                raise ValueError("eligibility is not a fractional interest")
            units = next((h.units for h in spec.holders if h.holder == holder), 0)
            return Fraction(units, spec.issued_units)
    return Fraction(0)


def has_right(world, state, holder: EntityRef, target: EntityRef, right: Right):
    """Membership-independent entitlement fact; never an F2 permission grant."""
    return any(
        spec.target == target and right in spec.rights
        and any(h.holder == holder for h in spec.holders)
        for _, spec in current_entries(world, state).values()
    )


def indirect_ownership(world, state, holder: EntityRef, target: EntityRef):
    """Exact ownership through the acyclic organization graph, including direct paths.

    This is economic ownership exposure, NOT voting control or a right to spend
    company assets. Distinct convergent paths are summed once per edge.
    """
    pools = {
        spec.target.storage_key: spec
        for _, spec in current_entries(world, state).values() if "ownership" in spec.rights
    }
    memo = {}

    def exposure(key):
        if key == holder.storage_key:
            return Fraction(1)
        if key in memo:
            return memo[key]
        spec = pools.get(key)
        total = Fraction(0)
        if spec:
            for h in spec.holders:
                weight = Fraction(h.units, spec.issued_units)
                if h.holder == holder:
                    total += weight
                elif h.holder.kind == "faction":
                    total += weight * exposure(h.holder.storage_key)
        memo[key] = total
        return total

    if target == holder:
        return Fraction(0)
    return exposure(target.storage_key)
