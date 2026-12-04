"""URE 2.0 U10 trusted composition runtime: one deterministic recipe settlement.

This module is the single authority that builds the typed request for every
reviewed node and settles the recipe against an authoritative snapshot. It was
extracted from the F2 executor so that F3 can recompute the *same* settlement
without calling the injected executor, its handler, or anything it returned.

Contract:
- preparation reads only the reviewed ``RulePackage``, the authoritative
  ``WorldState``, the actor key and the backend-owned attempt identity; it never
  reads the model proposal, provider output or the F2 result
- settlement is pure over those inputs: no world writes, no clock advance, no
  database, no RNG, no provider call
- the whole recipe is charged its own elapsed interval, and every evolution node
  is bound to the exact node-local absolute game interval so U09 carry continues
  across turns instead of being re-integrated from zero
- a contest node is refused here as well as in the adapter, because a composition
  settled contest still has no accepted event or per-node audit capture
"""
from __future__ import annotations

from dataclasses import dataclass

from app.schemas import WorldState
from app.services.rule_engine import (
    DirectedContestActionRule,
    ReviewedAllocationActionRule,
    ReviewedCompositionActionRule,
    ReviewedEvolutionActionRule,
    ReviewedProductionActionRule,
    RulePackage,
)
from app.services.ure_composition import CompositionContractError
from app.services.ure_composition_rule import (
    CompositionStage, prepare_plan, settle_composition,
)
from app.services.ure_composition_states import ComposedState

# The only WorldState surfaces a reviewed recipe may settle. Anything else means
# a stage wrote outside its declared authority, which must fail closed rather
# than be silently dropped when F3 copies the recomputed fields.
AUTHORITATIVE_FIELDS = frozenset({
    "entity_attributes",
    "ure_progress_checkpoints_json",
    "ure_evolution_checkpoints_json",
})


@dataclass(frozen=True)
class CompositionSettlement:
    """Detached recomputation of one reviewed recipe."""

    candidate_state: WorldState
    baseline_state: WorldState
    elapsed_minutes: int
    baseline_minute: int
    lineage: tuple
    composed: ComposedState

    @property
    def accepted(self):
        """A stopped or wholly ineffective recipe is never an accepted success.

        ``stopped`` covers a lawful refusal (a fatal contract abort raises
        instead). A recipe that used no time and changed no authoritative field
        did nothing; a fractional stage that spent real minutes and persisted its
        carry is a real effect even when the integer attribute is unchanged, so
        elapsed time itself counts as effect.
        """
        if self.composed.stopped:
            return False
        if self.elapsed_minutes > 0:
            return True
        return any(getattr(self.candidate_state, field)
                   != getattr(self.baseline_state, field)
                   for field in AUTHORITATIVE_FIELDS)


@dataclass(frozen=True)
class ReviewedEvolutionSettlement:
    """Detached recomputation of one standalone reviewed evolution interval."""

    candidate_state: WorldState
    baseline_state: WorldState
    before: int
    after: int
    minutes: int
    carry: int
    carry_scale: int
    baseline_minute: int
    scope: tuple | None
    attempt_id: str

    @property
    def elapsed_minutes(self):
        """The interval this recomputation actually settled."""
        return self.minutes

    @property
    def accepted(self):
        """A zero-time, fully unchanged interval is not a success."""
        return self.minutes > 0 or self.after != self.before


def absolute_minute(state: WorldState) -> int:
    """The authoritative absolute game minute of a snapshot (clock read only)."""
    return (state.day_index - 1) * 1440 + state.minute_of_day


def _build_requests(world, state, package, nodes, *, actor_key, replay_scope,
                    attempt_id):
    """Build one typed request per reviewed node from its bound sibling rule."""
    from app.services.ure_math import Quantity

    built = {}
    for node in nodes:
        bound = package.actions.get(node.node_id)
        if bound is None:
            raise ValueError("composition node target missing")
        if isinstance(bound, ReviewedAllocationActionRule):
            from app.services.ure_allocation import AllocationClaim, AllocationRequest
            sub = bound.reviewed_allocation
            claims = tuple(
                AllocationClaim(c.claimant_key, c.demand_ticks, c.capacity_ticks,
                                c.reserved_ticks, c.eligible, c.priority)
                for c in sub.claimants)
            built[node.node_id] = (
                AllocationRequest(
                    sub.resource_attribute,
                    Quantity(sub.stock_ticks, 1, sub.resource_unit),
                    Quantity(sub.capacity_ticks, 1, sub.resource_unit),
                    claims, sub.policy, 1),
                actor_key)
        elif isinstance(bound, ReviewedEvolutionActionRule):
            from app.services.ure_evolution_checkpoint import (
                reviewed_evolution_request,
            )
            sub = bound.reviewed_evolution
            live = state.entity_attributes.get(sub.owner_key, {}).get(sub.attribute)
            if type(live) is not int:
                raise ValueError("composition evolution target missing")
            built[node.node_id] = (
                reviewed_evolution_request(
                    sub, current=live, minutes=min(node.minutes, 720)),
                sub.owner_key, sub.attribute)
        elif isinstance(bound, ReviewedProductionActionRule):
            from hashlib import sha256
            import json
            from app.services.ure_production_adapter import (
                ProductionPlan, build_replay_identity, plan_digest,
            )
            sub = bound.reviewed_production
            live = state.entity_attributes.get(actor_key, {})
            needed = (sub.input_attribute, sub.output_attribute)
            if any(type(live.get(key)) is not int for key in needed):
                raise ValueError("composition production inventory missing")
            snapshot = json.dumps(
                {"world": world.id, "turn": state.turn_index,
                 "values": {key: live.get(key) for key in needed}},
                sort_keys=True, separators=(",", ":"))
            if replay_scope is None:
                raise ValueError("composition production requires a scope")
            plan = ProductionPlan(
                conversion_ref=sub.conversion_ref,
                minutes_per_batch=sub.minutes_per_batch,
                input_key=sub.input_attribute, input_unit=sub.input_unit,
                input_per_batch=sub.input_per_batch,
                output_key=sub.output_attribute, output_unit=sub.output_unit,
                grades=tuple((g.grade, g.weight, g.yield_per_batch)
                             for g in sub.grades),
                failure_authorized=sub.failure_authorized,
            )
            built[node.node_id] = (
                plan,
                build_replay_identity(
                    world_id=world.id, scope=replay_scope,
                    attempt_id=f"{attempt_id}:{node.node_id}",
                    actor_key=actor_key, plan=plan,
                    snapshot_digest=sha256(snapshot.encode("utf-8")).hexdigest(),
                    configuration_digest=plan_digest(plan)),
                sub.requested_batches)
        elif isinstance(bound, DirectedContestActionRule):
            # Kept refused: settling a contest here would change reviewed counters
            # with no accepted event and no ContestAuditCapture, which the F3
            # standalone path owns. Refusing is recoverable; an unaudited
            # settlement is not. ADR-URE2-015 defers this to a later task.
            raise CompositionContractError(
                "contest composition stage is not auditable yet: no accepted "
                "event or audit capture is produced on this path")
        else:
            raise ValueError("composition node type unsupported")
    return built


def prepare_reviewed_composition(world, package, state, rule, *,
                                 actor_key, replay_scope, attempt_id):
    """Validate and prepare the reviewed recipe for one attempt.

    Returns a ``ReviewedCompositionPlan``. Nothing is executed and no state is
    touched, so F2 and F3 both start from the identical prepared contract.
    """
    if type(package) is not RulePackage:
        raise ValueError("reviewed rule package required")
    if type(state) is not WorldState:
        raise ValueError("authoritative composition state required")
    if type(rule) is not ReviewedCompositionActionRule:
        raise ValueError("reviewed composition rule required")
    if type(actor_key) is not str or not actor_key.strip():
        raise ValueError("composition actor required")
    if type(attempt_id) is not str or not attempt_id.strip():
        raise ValueError("composition attempt identity required")

    spec = rule.reviewed_composition
    stages = tuple(
        CompositionStage(item.node_id, item.operation, item.minutes,
                         tuple(item.writes), item.repeat)
        for item in spec.nodes)
    built = _build_requests(world, state, package, spec.nodes,
                            actor_key=actor_key, replay_scope=replay_scope,
                            attempt_id=attempt_id)
    return prepare_plan(
        recipe_id=spec.recipe_id, stages=stages,
        edges=tuple((edge[0], edge[1]) for edge in spec.edges),
        requests=built, max_total_minutes=spec.max_total_minutes)


def _assert_authoritative_effects(baseline: WorldState, candidate: WorldState):
    """Refuse a settlement that touched any state surface it may not write."""
    for field in type(baseline).model_fields:
        if field in AUTHORITATIVE_FIELDS or field == "schema_version":
            # A schema version is a load-time property, never a stage effect.
            continue
        if getattr(baseline, field) != getattr(candidate, field):
            raise ValueError(
                f"composition settlement changed a non-authoritative field {field}")


def settle_reviewed_composition(world, package, state, rule_id, *,
                                actor_key, replay_scope, attempt_id):
    """Recompute the whole reviewed recipe from the authoritative snapshot."""
    rule = package.actions.get(rule_id)
    if not isinstance(rule, ReviewedCompositionActionRule):
        raise ValueError("reviewed composition rule required")
    baseline = state.model_copy(deep=True)
    start = absolute_minute(baseline)
    plan = prepare_reviewed_composition(
        world, package, baseline, rule, actor_key=actor_key,
        replay_scope=replay_scope, attempt_id=attempt_id)
    composed = settle_composition(
        plan, baseline, world=world, checkpoint_scope=replay_scope,
        interval_start_minute=start)
    _assert_authoritative_effects(baseline, composed.candidate_state)
    return CompositionSettlement(
        candidate_state=composed.candidate_state,
        baseline_state=baseline,
        elapsed_minutes=int(composed.result.elapsed_minutes),
        baseline_minute=start,
        lineage=tuple(composed.lineage),
        composed=composed)


def settle_reviewed_evolution(package, state, rule_id, *, owner_key,
                              absolute_start_minute, replay_scope, attempt_id):
    """Recompute one standalone reviewed evolution interval from authority.

    This mirrors the F2 handler exactly: the reviewed ``EvolutionSpec`` and the
    reviewed action minutes are the only source, the interval starts at the
    authoritative absolute game minute, and the persisted U09 carry participates.
    It never calls the injected executor, reads its candidate or trusts a receipt.

    ``replay_scope`` and ``attempt_id`` are the backend-owned attempt identity F2
    also used. They are recorded on the settlement so the verifier can prove it
    was bound to this attempt rather than to a caller-supplied value.
    """
    from app.services.ure_evolution_checkpoint import (
        apply_chunk, reviewed_evolution_request,
    )
    from app.services.ure_evolution_consumer import settle_evolution

    rule = package.actions.get(rule_id)
    if not isinstance(rule, ReviewedEvolutionActionRule):
        raise ValueError("reviewed evolution rule required")
    if type(state) is not WorldState:
        raise ValueError("authoritative evolution state required")
    if type(absolute_start_minute) is not int or absolute_start_minute < 0:
        raise ValueError("authoritative evolution start required")
    if type(attempt_id) is not str or not attempt_id.strip():
        raise ValueError("evolution attempt identity required")
    spec = rule.reviewed_evolution
    baseline = state.model_copy(deep=True)
    if owner_key != spec.owner_key:
        raise ValueError("reviewed evolution owner mismatch")
    before = baseline.entity_attributes.get(spec.owner_key, {}).get(spec.attribute)
    if type(before) is not int:
        raise ValueError("reviewed evolution target missing")
    request = reviewed_evolution_request(
        spec, current=before, minutes=min(rule.minutes, 720))
    candidate, interval = apply_chunk(
        baseline, spec.owner_key, spec.attribute, request,
        settle=settle_evolution, interval_start_minute=absolute_start_minute)
    return ReviewedEvolutionSettlement(
        candidate_state=candidate,
        baseline_state=baseline,
        before=interval.before,
        after=interval.after,
        minutes=interval.minutes,
        carry=interval.carry,
        carry_scale=interval.carry_scale,
        baseline_minute=absolute_start_minute,
        scope=replay_scope,
        attempt_id=attempt_id)
