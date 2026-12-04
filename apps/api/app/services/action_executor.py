"""Typed action execution over private WorldState candidate snapshots.

The executor is deliberately in-memory only. It dispatches by the typed payload
kind and does not persist, create accepted events, or advance authoritative time.
"""
from __future__ import annotations

import hashlib
import re
from collections.abc import Mapping

from pydantic import ValidationError

from app.services.world_profile import resolve_world_profile

from app.compat.legacy_entities import build_legacy_entity_states
from app.domain.action_results import (
    ActionExecutionContext,
    ActionExecutionResult,
    ActionHandler,
    ActionPreconditionResult,
)
from app.domain.actions import (
    ActionProposal, ActionRequest, GroupOperationActionPayload, OpportunityOpenPayload, OpportunityNpcClaimPayload, PlanStepActionPayload, RuleActionPayload,
)
from app.domain.entities import EntityRef
from app.schemas import FactionRelationRecord, NPCPresenceRecord, WorldDefinition, WorldState
from app.services.group_resource_rules import GroupResourceError, validate_group_resource_deltas
from app.services.group_settlement_rules import GroupSocialError, calculate_group_social_values, faction_relation_label
from app.services.npc_interaction_handler import InteractionActionHandler
from app.services.npc_plan_rules import (
    apply_plan_departure, apply_plan_step_progress, build_plan_departure,
)
from app.services.rule_engine import (
    EntityState as MechanicsEntityState,
    MechanicsState,
    RuleActionRequest,
    RuleError,
    RulePackage, GradedActionRule, DirectedContestActionRule, ReviewedProductionActionRule, ReviewedAllocationActionRule, ReviewedEvolutionActionRule, ReviewedCompositionActionRule,
    execute_action,
    resolve_objective_check,
    is_v2_check, check_replay_identity, protected_layered_keys, validate_layered_values,
    resolve_objective_work,
    resolve_objective_contest,
    resolve_allocation_gate,
)


_RULE_PAYLOAD_KIND = "rule"
_RULE_ACTION_KIND = "player.rule"


def _validate_correlation(
    request: ActionRequest,
    proposal: ActionProposal,
    precondition_result: ActionPreconditionResult,
) -> None:
    """Reject cross-request results before dispatching any handler."""
    if request.action_id != proposal.action_id:
        raise ValueError("proposal action_id does not match trusted request")
    if precondition_result.action_id != request.action_id:
        raise ValueError("precondition result action_id does not match trusted request")
    if precondition_result.proposal_id != proposal.proposal_id:
        raise ValueError("precondition result proposal_id does not match proposal")


def _blocked_result(
    context: ActionExecutionContext,
    request: ActionRequest,
    proposal: ActionProposal,
    precondition_result: ActionPreconditionResult,
    reason_code: str,
    warnings: tuple[str, ...] = (),
) -> ActionExecutionResult:
    return ActionExecutionResult(
        action_id=request.action_id,
        proposal_id=proposal.proposal_id,
        precondition_result=precondition_result,
        status="blocked",
        outcome=None,
        reason_code=reason_code,
        warnings=warnings[:32],
        consumed_minutes=0,
        candidate_state=context.state.model_copy(deep=True),
    )


def _initialize_rule_attributes(
    state: WorldState,
    world: WorldDefinition,
    package: RulePackage,
) -> tuple[str, ...]:
    """Preserve the legacy StateEngine initialization / sanitization contract."""
    warnings: list[str] = []
    valid_entities = {
        *(
            EntityRef(kind="character", id=item.id).storage_key
            for item in world.world_bible.characters
        ),
        *(
            EntityRef(kind="faction", id=item.id).storage_key
            for item in world.world_bible.factions
        ),
    }
    retained: dict[str, dict[str, int | bool | str]] = {}
    protect = bool(protected_layered_keys(package))
    for entity_id in sorted(valid_entities):
        current = state.entity_attributes.get(entity_id, {})
        if protect:
            validate_layered_values(package, current)
        values: dict[str, int | bool | str] = {}
        for attribute_id, spec in package.attributes.items():
            value = current.get(attribute_id, spec.default)
            try:
                spec.check(value)
            except RuleError:
                value = spec.default
                warnings.append(
                    f"实体 {entity_id} 的属性 {attribute_id} 无效，已恢复默认值。"
                )
            values[attribute_id] = value
        if values:
            retained[entity_id] = values
    state.entity_attributes = retained
    return tuple(warnings[:20])


def _build_mechanics_state(
    world: WorldDefinition,
    state: WorldState,
    presence_by_id: Mapping[str, NPCPresenceRecord] | None,
) -> MechanicsState:
    """Project a sanitized private snapshot and trusted presence into RulePackage state.

    Clear the cached WorldState presence before projection so stale persisted presence
    cannot override the authoritative schedule / travel snapshot from validation.
    """
    projection_state = state.model_copy(deep=True)
    projection_state.npc_presence = []
    generic_states = build_legacy_entity_states(
        world,
        projection_state,
        dict(presence_by_id) if presence_by_id is not None else {},
    )
    entities: dict[str, MechanicsEntityState] = {}
    for entity_state in generic_states:
        if entity_state.ref.kind not in {"character", "faction"}:
            continue
        entities[entity_state.ref.storage_key] = MechanicsEntityState(
            location_id=(
                entity_state.location_ref.id
                if entity_state.location_ref is not None
                else None
            ),
            attributes=dict(entity_state.attributes),
        )
    return MechanicsState(entities=entities)


def _store_mechanics_state(
    state: WorldState,
    mechanics: MechanicsState,
    package: RulePackage,
) -> None:
    """Copy only legacy RulePackage attributes into the private candidate snapshot."""
    state.entity_attributes = {
        entity_id: {
            key: value
            for key, value in entity.attributes.items()
            if key in package.attributes
        }
        for entity_id, entity in mechanics.entities.items()
        if entity.attributes
    }


def _derive_rule_seed(world_id: str, execution_turn_index: int, rule_id: str) -> int:
    """Preserve the legacy seed contract using the turn being applied."""
    material = f"{world_id}:{execution_turn_index}:{rule_id}".encode("utf-8")
    return int.from_bytes(hashlib.sha256(material).digest()[:8], "big")


def _rule_block_reason_code(reason: str) -> str:
    """Normalize RuleError details to stable, non-localized result codes."""
    exact = {
        "unknown_rule": "rule_not_found",
        "unknown_actor": "actor_unresolved",
        "unknown_target": "target_unresolved",
        "unexpected_target": "rule_target_unexpected",
        "same_entity": "rule_target_not_distinct",
        "not_co_present": "same_location_required",
        "cannot transfer to self": "self_transfer_forbidden",
        "insufficient transferable balance": "insufficient_resource",
    }
    if reason in exact:
        return exact[reason]
    if reason.startswith("condition_failed:"):
        return "condition_failed"
    return "rule_execution_blocked"


class RulePackageActionHandler:
    """Execute only the player RulePackage payload using the existing interpreter."""

    def __init__(self, *, execution_turn_index: int | None = None,
                 replay_scope: tuple[str, str] | None = None, contest_review=None,
                 contest_rule_id: str | None = None, contest_disengage: bool = False,
                 player_action: str | None = None) -> None:
        # Trusted legacy facade may explicitly name its execution turn.
        # This is never read from model parameters or the action proposal.
        self._execution_turn_index = execution_turn_index
        self._replay_scope = replay_scope
        self._contest_review = contest_review
        self._contest_rule_id = contest_rule_id
        self._contest_disengage = contest_disengage
        self._player_action = player_action

    def handle(
        self,
        context: ActionExecutionContext,
        request: ActionRequest,
        proposal: ActionProposal,
        precondition_result: ActionPreconditionResult,
    ) -> ActionExecutionResult:
        _validate_correlation(request, proposal, precondition_result)

        if not precondition_result.is_valid:
            reason_code = (
                precondition_result.issues[0].code
                if precondition_result.issues
                else "precondition_failed"
            )
            return _blocked_result(
                context, request, proposal, precondition_result, reason_code
            )

        if request.expected_turn_index != context.state.turn_index:
            return _blocked_result(
                context, request, proposal, precondition_result, "stale_turn"
            )
        if request.requested_by != "player" or request.actor_ref.kind != "character":
            return _blocked_result(
                context, request, proposal, precondition_result, "action_source_mismatch"
            )
        if proposal.action_kind != _RULE_ACTION_KIND or not isinstance(
            proposal.payload, RuleActionPayload
        ):
            return _blocked_result(
                context, request, proposal, precondition_result, "handler_payload_mismatch"
            )
        if proposal.payload.parameters and not (
            len(proposal.payload.parameters) == 1
            and proposal.payload.parameters[0].key == "importance"
            and type(proposal.payload.parameters[0].value) is int
            and 1 <= proposal.payload.parameters[0].value <= 5
        ):
            return _blocked_result(
                context, request, proposal, precondition_result, "rule_parameters_unsupported"
            )
        # The legacy player-rule adapter carries importance as a bounded hint.
        # It is preserved for the downstream transition layer, not applied as a DSL input.
        package = resolve_world_profile(context.world.world_bible).rule_package
        if package is None:
            return _blocked_result(
                context, request, proposal, precondition_result, "rule_package_invalid"
            )

        if request.rule_version is None:
            return _blocked_result(
                context, request, proposal, precondition_result, "rule_version_missing"
            )
        if request.rule_version != package.version:
            return _blocked_result(
                context, request, proposal, precondition_result, "rule_version_mismatch"
            )

        rule = package.actions.get(proposal.payload.rule_id)
        if rule is None:
            return _blocked_result(
                context, request, proposal, precondition_result, "rule_not_found"
            )
        if (request.participant_refs or proposal.participant_refs) and not isinstance(rule, DirectedContestActionRule):
            return _blocked_result(
                context, request, proposal, precondition_result, "rule_participants_unsupported"
            )
        if proposal.target_refs != request.target_refs:
            return _blocked_result(
                context, request, proposal, precondition_result, "proposal_request_mismatch"
            )
        if rule.requires_target:
            if len(request.target_refs) != 1:
                return _blocked_result(
                    context, request, proposal, precondition_result, "rule_target_required"
                )
            if request.target_refs[0].kind not in {"character", "faction"}:
                return _blocked_result(
                    context, request, proposal, precondition_result, "rule_target_kind_unsupported"
                )
        elif request.target_refs:
            return _blocked_result(
                context, request, proposal, precondition_result, "rule_target_unexpected"
            )

        presence_by_id = getattr(context, "npc_presence_by_id", None)
        if presence_by_id is not None and not isinstance(presence_by_id, Mapping):
            return _blocked_result(
                context, request, proposal, precondition_result, "presence_context_invalid"
            )
        if rule.same_location and not isinstance(presence_by_id, Mapping):
            return _blocked_result(
                context, request, proposal, precondition_result, "presence_context_required"
            )

        if isinstance(rule, ReviewedCompositionActionRule):
            # ADR-URE2-013: one player action settles a whole reviewed recipe.
            # Each node delegates to the reviewed rule it names, so there is no
            # second arithmetic authority and no parallel DAG definition.
            try:
                from app.services.ure_composition_rule import (
                    CompositionStage, prepare_plan, settle_composition,
                )

                spec = rule.reviewed_composition
                by_id = {item.node_id: item for item in spec.nodes}
                node_by_id = by_id
                stages = tuple(
                    CompositionStage(item.node_id, item.operation, item.minutes,
                                     tuple(item.writes), item.repeat)
                    for item in spec.nodes)
                requests = {}
                # Build one typed request per node from its referenced rule.
                built = {}
                for stage_item in spec.nodes:
                    bound = package.actions.get(stage_item.node_id)
                    if bound is None:
                        raise ValueError("composition node target missing")
                    if isinstance(bound, ReviewedAllocationActionRule):
                        from app.services.ure_allocation import (
                            AllocationClaim, AllocationRequest,
                        )
                        from app.services.ure_math import Quantity
                        sub = bound.reviewed_allocation
                        claims = tuple(AllocationClaim(
                            c.claimant_key, c.demand_ticks, c.capacity_ticks,
                            c.reserved_ticks, c.eligible, c.priority)
                            for c in sub.claimants)
                        built[stage_item.node_id] = (
                            AllocationRequest(
                                sub.resource_attribute,
                                Quantity(sub.stock_ticks, 1, sub.resource_unit),
                                Quantity(sub.capacity_ticks, 1, sub.resource_unit),
                                claims, sub.policy, 1),
                            request.actor_ref.storage_key)
                    elif isinstance(bound, ReviewedEvolutionActionRule):
                        from app.services.ure_evolution import EvolutionRequest
                        from app.services.ure_math import Quantity
                        sub = bound.reviewed_evolution
                        live = context.state.entity_attributes.get(
                            sub.owner_key, {}).get(sub.attribute)
                        if type(live) is not int:
                            raise ValueError("composition evolution target missing")
                        built[stage_item.node_id] = (
                            EvolutionRequest(
                                f"{sub.attribute}:{sub.owner_key}",
                                Quantity(live, 1, sub.unit),
                                Quantity(sub.lower_ticks, 1, sub.unit),
                                Quantity(sub.upper_ticks, 1, sub.unit),
                                Quantity(sub.rate_ticks_per_minute, 1, sub.unit),
                                sub.direction, min(stage_item.minutes, 720),
                                0, 1, 1),
                            sub.owner_key, sub.attribute)
                    elif isinstance(bound, ReviewedProductionActionRule):
                        # ADR-URE2-014 P0-03: production must be a real
                        # composition node, not only a standalone action.
                        from app.services.ure_production_adapter import (
                            ProductionPlan, build_replay_identity, plan_digest,
                        )
                        from app.services.ure_math import Quantity
                        import json as _snapshot_json
                        sub = bound.reviewed_production
                        actor = request.actor_ref.storage_key
                        live = context.state.entity_attributes.get(actor, {})
                        _need = (sub.input_attribute, sub.output_attribute)
                        if any(type(live.get(k)) is not int for k in _need):
                            raise ValueError("composition production inventory missing")
                        # This branch is a separate scope from the standalone
                        # production path, so it needs its own import. Reaching
                        # for the other branch's alias raised UnboundLocalError
                        # the first time a production composition actually ran.
                        _snapshot = _snapshot_json.dumps(
                            {"world": context.world.id,
                             "turn": context.state.turn_index,
                             "values": {k: live.get(k) for k in _need}},
                            sort_keys=True, separators=(",", ":"))
                        from hashlib import sha256 as _sha
                        _plan = ProductionPlan(
                            conversion_ref=sub.conversion_ref,
                            minutes_per_batch=sub.minutes_per_batch,
                            input_key=sub.input_attribute, input_unit=sub.input_unit,
                            input_per_batch=sub.input_per_batch,
                            output_key=sub.output_attribute, output_unit=sub.output_unit,
                            grades=tuple((g.grade, g.weight, g.yield_per_batch)
                                         for g in sub.grades),
                            failure_authorized=sub.failure_authorized,
                        )
                        if self._replay_scope is None:
                            raise ValueError("composition production requires a scope")
                        _ident = build_replay_identity(
                            world_id=context.world.id, scope=self._replay_scope,
                            attempt_id=f"{request.action_id}:{stage_item.node_id}",
                            actor_key=actor, plan=_plan,
                            snapshot_digest=_sha(_snapshot.encode("utf-8")).hexdigest(),
                            configuration_digest=plan_digest(_plan),
                        )
                        built[stage_item.node_id] = (
                            _plan, _ident, sub.requested_batches)
                    elif isinstance(bound, DirectedContestActionRule):
                        # ADR-URE2-015: a contest is a real composition node.
                        # The node id names the stage; the reviewed rule's own
                        # rule_id is what the store review binds. Treating them
                        # as the same value would silently pick the wrong plan.
                        from app.services.ure_contest_public_runtime import (
                            bind_public_contest,
                        )
                        contest_rule_id = bound.rule_id
                        if type(contest_rule_id) is not str or not contest_rule_id.strip():
                            raise ValueError(
                                "composition contest node has no reviewed rule id")
                        # The store review is world-scoped and covers every
                        # reviewed contest in it, so a recipe may settle several
                        # distinct contests as long as each names its own rule.
                        binding = bind_public_contest(
                            context.world, context.state, self._contest_review,
                            self._replay_scope, contest_rule_id)
                        if self._contest_rule_id is not None and (
                                self._contest_rule_id != contest_rule_id):
                            raise ValueError(
                                "composition contest node conflicts with the "
                                "selected contest review")
                        if self._contest_disengage:
                            raise ValueError(
                                "a composition contest node cannot disengage")
                        built[stage_item.node_id] = (
                            binding, request, proposal, self._replay_scope, False)
                    else:
                        raise ValueError("composition node type unsupported")
                plan = prepare_plan(
                    recipe_id=spec.recipe_id, stages=stages,
                    edges=tuple((e[0], e[1]) for e in spec.edges),
                    requests=built, max_total_minutes=spec.max_total_minutes)
                composed = settle_composition(plan, context.state,
                                              world=context.world)
                return ActionExecutionResult(
                    action_id=request.action_id, proposal_id=proposal.proposal_id,
                    precondition_result=precondition_result, status="accepted",
                    outcome="success",
                    candidate_state=composed.candidate_state,
                    # ADR-URE2-015: the executor is the single authority for the
                    # interval actually settled. It already charges a stage once
                    # per executed iteration, excludes instant and shared-interval
                    # stages, and excludes anything a branch skipped.
                    consumed_minutes=composed.result.elapsed_minutes)
            except (ImportError, ValueError, TypeError, KeyError):
                return _blocked_result(context, request, proposal,
                                       precondition_result, "composition_blocked")

        if isinstance(rule, ReviewedEvolutionActionRule):
            # ADR-URE2-013: the persisted carry must take part in the real
            # execution, not only in a unit helper. This routes through
            # apply_chunk so a fractional remainder accumulates across turns and
            # a repeated interval is rejected rather than charged twice.
            try:
                from app.services.ure_evolution import EvolutionRequest
                from app.services.ure_evolution_checkpoint import apply_chunk
                from app.services.ure_evolution_consumer import settle_evolution
                from app.services.ure_math import Quantity

                spec = rule.reviewed_evolution
                owner = spec.owner_key
                current = context.state.entity_attributes.get(owner, {}).get(spec.attribute)
                if type(current) is not int:
                    raise ValueError("evolution target attribute missing")
                minutes = min(rule.minutes, 720)
                settle_request = EvolutionRequest(
                    f"{spec.attribute}:{owner}", Quantity(current, 1, spec.unit),
                    Quantity(spec.lower_ticks, 1, spec.unit),
                    Quantity(spec.upper_ticks, 1, spec.unit),
                    Quantity(spec.rate_ticks_per_minute, 1, spec.unit),
                    spec.direction, minutes, 0, 1, 1)
                candidate, interval = apply_chunk(
                    context.state, owner, spec.attribute, settle_request,
                    settle=settle_evolution)
                if not interval.after != interval.before and interval.carry == 0:
                    # No whole tick moved and no remainder is outstanding: the
                    # interval genuinely had no effect.
                    return _blocked_result(context, request, proposal,
                                           precondition_result, "evolution_noop")
                return ActionExecutionResult(
                    action_id=request.action_id, proposal_id=proposal.proposal_id,
                    precondition_result=precondition_result, status="accepted",
                    outcome="success", candidate_state=candidate,
                    consumed_minutes=interval.minutes)
            except (ImportError, ValueError, TypeError, KeyError):
                return _blocked_result(context, request, proposal,
                                       precondition_result, "evolution_blocked")

        if isinstance(rule, ReviewedAllocationActionRule):
            # ADR-URE2-010: reviewed allocation executes against the real state.
            # The stock source is debited and every claimant credited, so the
            # world reflects an actual transfer rather than only a suggestion.
            try:
                from app.services.ure_allocation import (
                    AllocationClaim, AllocationRequest,
                )
                from app.services.ure_allocation_consumer import settle_allocation
                from app.services.ure_math import Quantity

                spec = rule.reviewed_allocation
                claims = tuple(AllocationClaim(
                    item.claimant_key, item.demand_ticks, item.capacity_ticks,
                    item.reserved_ticks, item.eligible, item.priority,
                ) for item in spec.claimants)
                # ADR-URE2-014 P1-02: the effective stock is the holder's real
                # balance bounded by the reviewed ceiling, not the configured
                # number alone, so one entity's stock cannot fund another's.
                holder_key = request.actor_ref.storage_key
                live = context.state.entity_attributes.get(holder_key, {})
                actual = live.get(spec.resource_attribute)
                if type(actual) is not int:
                    raise ValueError("allocation holder is missing the resource")
                effective = min(actual, spec.stock_ticks)
                if effective <= 0:
                    return _blocked_result(context, request, proposal,
                                           precondition_result, "allocation_empty")
                settle_request = AllocationRequest(
                    spec.resource_attribute,
                    Quantity(effective, 1, spec.resource_unit),
                    Quantity(min(effective, spec.capacity_ticks), 1, spec.resource_unit),
                    claims, spec.policy, 1)
                settlement = settle_allocation(
                    context.world, context.state, settle_request,
                    attribute=spec.resource_attribute)
                granted = sum(share.granted_ticks for share in settlement.result.shares)
                if granted <= 0:
                    return _blocked_result(context, request, proposal,
                                           precondition_result, "allocation_empty")
                candidate = settlement.candidate_state
                # The stock owner pays exactly what the claimants receive.
                source_key = settle_request.resource_key
                holder = candidate.entity_attributes.setdefault(
                    request.actor_ref.storage_key, {})
                holder[source_key] = holder.get(source_key, 0) - granted
                if holder[source_key] < 0:
                    return _blocked_result(context, request, proposal,
                                           precondition_result, "allocation_overdraw")
                return ActionExecutionResult(
                    action_id=request.action_id, proposal_id=proposal.proposal_id,
                    precondition_result=precondition_result, status="accepted",
                    outcome="success", candidate_state=candidate,
                    consumed_minutes=0)
            except (ImportError, ValueError, TypeError, KeyError):
                return _blocked_result(context, request, proposal,
                                       precondition_result, "allocation_blocked")

        if isinstance(rule, ReviewedProductionActionRule):
            # ADR-URE2-011: dedicated trusted-production path. The identity is
            # built only from the real execution context; a missing scope or a
            # plan mismatch rejects the action instead of falling back.
            try:
                from app.services.ure_production_adapter import (
                    ProductionPlan, build_replay_identity, plan_digest,
                    settle_production,
                )
                from app.services.ure_math import Quantity
                from hashlib import sha256
                import json as _json

                if self._replay_scope is None:
                    raise RuleError("trusted production replay scope required")
                spec = rule.reviewed_production
                plan = ProductionPlan(
                    conversion_ref=spec.conversion_ref,
                    minutes_per_batch=spec.minutes_per_batch,
                    input_key=spec.input_attribute, input_unit=spec.input_unit,
                    input_per_batch=spec.input_per_batch,
                    output_key=spec.output_attribute, output_unit=spec.output_unit,
                    grades=tuple((item.grade, item.weight, item.yield_per_batch)
                                 for item in spec.grades),
                    failure_authorized=spec.failure_authorized,
                )
                actor_key = request.actor_ref.storage_key
                values = context.state.entity_attributes.get(actor_key, {})
                snapshot = sha256(_json.dumps(
                    {"world": context.world.id, "turn": context.state.turn_index,
                     "values": {k: values.get(k) for k in (
                         spec.input_attribute, spec.output_attribute)}},
                    sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()
                identity = build_replay_identity(
                    world_id=context.world.id, scope=self._replay_scope,
                    attempt_id=request.action_id, actor_key=actor_key, plan=plan,
                    snapshot_digest=snapshot, configuration_digest=plan_digest(plan),
                )
                inventory = {
                    spec.input_attribute: values.get(spec.input_attribute, 0),
                    spec.output_attribute: values.get(spec.output_attribute, 0),
                }
                probe, settled = settle_production(
                    plan, inventory, batches=spec.requested_batches,
                    identity=identity)
                if probe.status != "ready" or settled is None:
                    return _blocked_result(context, request, proposal,
                                           precondition_result, "production_blocked")
                if settled.outcome == "blocked":
                    return _blocked_result(context, request, proposal,
                                           precondition_result, "production_blocked")
                # ADR-URE2-014 P1-01: no genre-specific resource names. The
                # reviewed output attribute is the only primary channel; solver
                # byproduct keys are matched strictly and never guessed.
                candidate = context.state.model_copy(deep=True)
                bucket = candidate.entity_attributes.setdefault(actor_key, {})
                for receipt in settled.batches:
                    for effect in receipt.outputs:
                        if effect.key == spec.output_attribute:
                            if effect.amount.unit != spec.output_unit:
                                raise ValueError("production output unit mismatch")
                            bucket[spec.output_attribute] = (
                                bucket.get(spec.output_attribute, 0)
                                + effect.amount.mantissa)
                        elif effect.key == spec.output_attribute + "-executed_failure":
                            # Reviewed byproduct channel: recorded but not credited
                            # to the primary output.
                            continue
                        else:
                            raise ValueError("undeclared production output channel")
                    for debit in receipt.inputs:
                        if debit.key != spec.input_attribute:
                            raise ValueError("undeclared production input channel")
                        if debit.consumed.unit != spec.input_unit:
                            raise ValueError("production input unit mismatch")
                        bucket[spec.input_attribute] = (
                            bucket.get(spec.input_attribute, 0)
                            - debit.consumed.mantissa)
                return ActionExecutionResult(
                    action_id=request.action_id, proposal_id=proposal.proposal_id,
                    precondition_result=precondition_result, status="accepted",
                    outcome="success" if settled.outcome == "success" else "partial",
                    candidate_state=candidate,
                    consumed_minutes=settled.probe.minutes)
            except (ImportError, ValueError, TypeError, KeyError, RuleError):
                return _blocked_result(context, request, proposal,
                                       precondition_result, "production_blocked")

        if isinstance(rule, DirectedContestActionRule):
            from app.services.ure_contest_public_runtime import bind_public_contest, contest_action_outcome
            try:
                if self._contest_rule_id != proposal.payload.rule_id:
                    raise RuleError("directed contest requires a trusted structured choice")
                from app.services.ure_contest_settlement import settle_reviewed_contest
                binding = bind_public_contest(context.world, context.state, self._contest_review,
                                              self._replay_scope, self._contest_rule_id)
                from app.services.ure_contest_disengagement import settle_disengagement
                settle = settle_disengagement if self._contest_disengage else settle_reviewed_contest
                candidate, receipt = settle(context.world, context.state, binding,
                    request, proposal, scope=self._replay_scope)
                return ActionExecutionResult(action_id=request.action_id, proposal_id=proposal.proposal_id,
                    precondition_result=precondition_result, status="accepted",
                    outcome=contest_action_outcome(receipt), candidate_state=candidate,
                    consumed_minutes=receipt.result.minutes, contest_receipt=receipt)
            except (ImportError, ValueError, TypeError, KeyError):
                return _blocked_result(context, request, proposal, precondition_result, "directed_contest_blocked")

        if isinstance(rule, GradedActionRule):
            from app.services.ure_check_settlement import settle_graded_action, outcome_for_grade
            try:
                settled, receipt = settle_graded_action(
                    context.world, context.state, request, proposal, scope=self._replay_scope)
                candidate = context.state.model_copy(deep=True)
                key = request.actor_ref.storage_key
                candidate.entity_attributes[key] = dict(settled.state.entities[key].attributes)
                return ActionExecutionResult(action_id=request.action_id, proposal_id=proposal.proposal_id,
                    precondition_result=precondition_result, status="accepted",
                    outcome=outcome_for_grade(receipt.receipt.grade), candidate_state=candidate,
                    consumed_minutes=settled.minutes, graded_receipt=receipt)
            except (ValueError, TypeError, KeyError):
                return _blocked_result(context, request, proposal, precondition_result, "graded_check_blocked")

        candidate_state = context.state.model_copy(deep=True)
        replay_identity = None
        from app.services.ure_cohort_initialization import promotion_candidate, is_cohort_promotion_rule
        promotion = None
        try:
            if is_cohort_promotion_rule(context.world, proposal.payload.rule_id):
                promotion = promotion_candidate(context.world, context.state, proposal.payload.rule_id,
                    request.expected_turn_index + 1 if self._execution_turn_index is None else self._execution_turn_index)
            if is_v2_check(rule):
                replay_identity = check_replay_identity(
                    package, proposal.payload.rule_id,
                    context.state.entity_attributes.get(request.actor_ref.storage_key, {}),
                    context.state.current_location_id, world_id=context.world.id,
                    scope=self._replay_scope, attempt_id=request.action_id,
                    actor_key=request.actor_ref.storage_key,
                )
            # Do not let legacy attribute sanitation choose a value for an
            # invalid authored objective capability at execution time.
            resolve_objective_check(package, rule, context.state.entity_attributes.get(request.actor_ref.storage_key, {}),
                                    location_id=context.state.current_location_id)
            resolve_objective_work(package, rule, context.state.entity_attributes.get(request.actor_ref.storage_key, {}))
            gate = resolve_allocation_gate(package, proposal.payload.rule_id, rule,
                context.state.entity_attributes.get(request.actor_ref.storage_key, {}))
            if gate is not None and not gate.success:
                raise RuleError("allocation_gate_not_met")
            if rule.objective_contest is not None:
                target_key = request.target_refs[0].storage_key
                resolve_objective_contest(package, rule,
                    context.state.entity_attributes.get(request.actor_ref.storage_key, {}),
                    context.state.entity_attributes.get(target_key, {}), target_key=target_key)
            warnings = _initialize_rule_attributes(candidate_state, context.world, package)
            mechanics = _build_mechanics_state(
                context.world, candidate_state, presence_by_id
            )
            rule_request = RuleActionRequest(
                rule_id=proposal.payload.rule_id,
                actor_id=request.actor_ref.storage_key,
                target_id=(
                    request.target_refs[0].storage_key
                    if request.target_refs
                    else None
                ),
            )
        except (ValidationError, ValueError, TypeError, RuleError) as exc:
            return _blocked_result(
                context,
                request,
                proposal,
                precondition_result,
                "invalid_execution_context",
                warnings=(str(exc)[:240],),
            )

        # expected_turn_index identifies the input snapshot. The legacy
        # StateEngine seeded the action with the next turn index it was applying.
        seed = _derive_rule_seed(
            context.world.id,
            (request.expected_turn_index + 1 if self._execution_turn_index is None
             else self._execution_turn_index),
            proposal.payload.rule_id,
        )
        try:
            result = execute_action(package, mechanics, rule_request, seed=seed,
                                    **({"replay_identity": replay_identity} if replay_identity else {}))
        except (ValidationError, ValueError, TypeError, RuleError) as exc:
            return _blocked_result(
                context,
                request,
                proposal,
                precondition_result,
                "rule_execution_invalid",
                warnings=(str(exc)[:240],),
            )

        if result.status == "blocked":
            return _blocked_result(
                context,
                request,
                proposal,
                precondition_result,
                _rule_block_reason_code(result.reason),
                warnings=tuple([*warnings, result.reason[:240]]),
            )

        if promotion is not None:
            if result.status != "success":
                return _blocked_result(context, request, proposal, precondition_result,
                                       "cohort_promotion_unavailable")
            candidate_state.entity_states = promotion.entity_states

        # Claim the single optional slot only on a successful configured rule.
        # F3 independently checks the exact component update before acceptance.
        from app.services.opportunity_rules import opportunity_rule_candidate, is_opportunity_rule
        if is_opportunity_rule(context.world, proposal.payload.rule_id):
            try:
                if result.status != "success":
                    raise ValueError("configured opportunity rule must succeed")
                claim = opportunity_rule_candidate(
                    context.world, context.state, proposal.payload.rule_id,
                    request.expected_turn_index + 1 if self._execution_turn_index is None
                    else self._execution_turn_index,
                )
                candidate_state.entity_states = claim.entity_states
            except (ValueError, TypeError):
                return _blocked_result(context, request, proposal, precondition_result,
                                       "opportunity_claim_unavailable")

        # Costs and effects are already applied atomically by execute_action().
        # Time is reported separately; F3 owns its eventual acceptance.
        try:
            _store_mechanics_state(candidate_state, result.state, package)
        except (ValidationError, ValueError, TypeError) as exc:
            return _blocked_result(
                context,
                request,
                proposal,
                precondition_result,
                "candidate_state_invalid",
                warnings=(str(exc)[:240],),
            )
        consumed_minutes = result.minutes
        if (self._replay_scope is not None and self._replay_scope[0] == "saved"
                and rule.objective_work is not None and rule.objective_work.kind == "progress"
                and self._player_action is not None
                and self._player_action.strip() == rule.label.strip()):
            try:
                from app.services.ure_progress_saved_consumer import prepare_saved_progress_candidate
                saved_progress = prepare_saved_progress_candidate(
                    context.world, context.state, request, proposal, scope=self._replay_scope,
                )
                if saved_progress is not None:
                    if saved_progress.status == "blocked" or saved_progress.elapsed_minutes <= 0:
                        return _blocked_result(context, request, proposal, precondition_result,
                                               "progress_blocked")
                    work_keys = (rule.objective_work.output_attribute,
                                 *(item.attribute for item in rule.objective_work.inputs))
                    actor_values = saved_progress.state.entity_attributes.get(request.actor_ref.storage_key, {})
                    legacy_values = candidate_state.entity_attributes.get(request.actor_ref.storage_key, {})
                    if (saved_progress.elapsed_minutes != result.minutes
                            or any(actor_values.get(key) != legacy_values.get(key) for key in work_keys)):
                        raise ValueError("U06 saved candidate differs from canonical Work-v1 effects")
                    candidate_state.ure_progress_checkpoints_json = saved_progress.state.ure_progress_checkpoints_json
                    consumed_minutes = saved_progress.elapsed_minutes
            except (ImportError, ValueError, TypeError, KeyError) as exc:
                return _blocked_result(context, request, proposal, precondition_result,
                                       "progress_saved_commit_blocked", warnings=(str(exc)[:240],))
        return ActionExecutionResult(
            action_id=request.action_id,
            proposal_id=proposal.proposal_id,
            precondition_result=precondition_result,
            status="accepted",
            outcome=result.status,
            reason_code="rule_outcome_failure" if result.status == "failure" else None,
            warnings=warnings,
            consumed_minutes=consumed_minutes,
            candidate_state=candidate_state,
            objective_replay_commitment=result.replay.commitment() if result.replay is not None else None,
        )


class GroupOperationHandler:
    """Apply only validated group effects to a private candidate snapshot."""

    def handle(self, context: ActionExecutionContext, request: ActionRequest,
               proposal: ActionProposal, precondition_result: ActionPreconditionResult
               ) -> ActionExecutionResult:
        # Avoid a module import cycle with the legacy facade in F2.4-D.
        from app.services.action_preconditions import (
            ActionValidationContext, validate_action_preconditions,
        )

        _validate_correlation(request, proposal, precondition_result)

        def blocked(code, warning=None):
            return _blocked_result(context, request, proposal, precondition_result,
                                   code, warnings=(warning,) if warning else ())

        if not precondition_result.is_valid:
            return blocked(precondition_result.issues[0].code)
        if not isinstance(proposal.payload, GroupOperationActionPayload):
            return blocked("handler_payload_mismatch")
        if request.requested_by != "group" or request.actor_ref.kind != "faction":
            return blocked("action_source_mismatch")
        if not isinstance(context, ActionValidationContext):
            return blocked("group_validation_context_required")
        checked = validate_action_preconditions(context, request, proposal)
        if not checked.is_valid:
            return blocked(checked.issues[0].code)

        payload = proposal.payload
        params = {item.key: item.value for item in payload.parameters}
        if len(params) != len(payload.parameters) or set(params) - {
            "legacy_proposal_id", "source_event_id", "influence_delta",
            "cohesion_delta", "relation_delta",
        }:
            return blocked("group_parameters_unsupported")
        legacy_id = params.get("legacy_proposal_id")
        if legacy_id is not None and (
            type(legacy_id) is not str or not legacy_id.strip() or len(legacy_id) > 64
        ):
            return blocked("group_parameters_invalid")
        source_id = params.get("source_event_id")
        # A legacy adapter supplies the exact selected source. A generic proposal
        # can infer it only when the trusted request has exactly one evidence ID.
        if source_id is None and len(request.evidence_event_ids) == 1:
            source_id = request.evidence_event_ids[0]
        if (type(source_id) is not str or source_id not in request.evidence_event_ids
                or source_id not in context.events_by_id):
            return blocked("group_source_evidence_required")
        for key, bound in (("influence_delta", 10), ("cohesion_delta", 10), ("relation_delta", 15)):
            value = params.get(key, 0)
            if type(value) is not int or not -bound <= value <= bound:
                return blocked("group_parameters_invalid")

        candidate = context.state.model_copy(deep=True)
        actor_id = request.actor_ref.id
        candidate_factions_by_id = {
            item.faction_id: item for item in candidate.faction_states
        }
        actor = candidate_factions_by_id.get(actor_id)
        actor_definition = context.factions_by_id.get(actor_id)
        target_id = next((ref.id for ref in request.target_refs if ref.kind == "faction"), None)
        target = candidate_factions_by_id.get(target_id) if target_id else None
        target_definition = context.factions_by_id.get(target_id) if target_id else None
        if actor is None or actor_definition is None:
            return blocked("group_actor_state_missing")
        if target_id and target_definition is None:
            return blocked("group_target_state_missing")
        if target_id and target is None and payload.target_resource_deltas:
            return blocked("group_target_state_missing")
        pair = tuple(sorted((actor_id, target_id))) if target_id else None
        candidate_relations_by_pair = {
            tuple(sorted((item.faction_a_id, item.faction_b_id))): item
            for item in candidate.faction_relations
            if item.faction_a_id != item.faction_b_id
        }
        relation = candidate_relations_by_pair.get(pair) if pair else None
        try:
            changes, target_changes = validate_group_resource_deltas(
                action_type=payload.operation_kind,
                changes={item.resource_key: item.amount for item in payload.resource_deltas},
                resources=actor_definition.resources,
                balances=actor.resource_levels,
                target_changes={item.resource_key: item.amount for item in payload.target_resource_deltas},
                target_present=target_id is not None,
                target_resources=target_definition.resources if target_definition else None,
                target_balances=target.resource_levels if target else None,
            )
            influence, cohesion, score = calculate_group_social_values(
                influence=actor.influence, cohesion=actor.cohesion,
                influence_delta=params.get("influence_delta", 0),
                cohesion_delta=params.get("cohesion_delta", 0),
                target_present=target_id is not None,
                relation_score=relation.score if relation else 0,
                relation_delta=params.get("relation_delta", 0),
            )
        except GroupResourceError as exc:
            return blocked("group_resource_invalid", str(exc))
        except GroupSocialError as exc:
            return blocked("group_social_invalid", str(exc))
        actor.influence = influence
        actor.cohesion = cohesion
        for key, amount in changes.items():
            actor.resource_levels[key] += amount
        if target is not None:
            for key, amount in target_changes.items():
                target.resource_levels[key] += amount
        if pair is not None:
            if relation is None:
                relation = FactionRelationRecord(faction_a_id=pair[0], faction_b_id=pair[1])
                candidate.faction_relations.append(relation)
            relation.score = score
            relation.label = faction_relation_label(score)
        # Event IDs, per-turn deduplication, last_updated_turn and memories
        # belong to the acceptance layer, not this numeric candidate.
        return ActionExecutionResult(
            action_id=request.action_id, proposal_id=proposal.proposal_id,
            precondition_result=precondition_result, status="accepted",
            outcome="success", candidate_state=candidate,
        )


class NpcPlanStepHandler:
    """Advance an NPC plan only on a private candidate state."""

    def handle(
        self, context: ActionExecutionContext, request: ActionRequest,
        proposal: ActionProposal, precondition_result: ActionPreconditionResult,
    ) -> ActionExecutionResult:
        from app.services.action_preconditions import (
            ActionValidationContext, validate_action_preconditions,
        )

        _validate_correlation(request, proposal, precondition_result)

        def blocked(code: str) -> ActionExecutionResult:
            return _blocked_result(context, request, proposal, precondition_result, code)

        if not precondition_result.is_valid:
            return blocked(precondition_result.issues[0].code)
        if not isinstance(proposal.payload, PlanStepActionPayload):
            return blocked("handler_payload_mismatch")
        if request.requested_by != "npc" or request.actor_ref.kind != "character":
            return blocked("action_source_mismatch")
        if not isinstance(context, ActionValidationContext):
            return blocked("npc_plan_validation_context_required")
        checked = validate_action_preconditions(context, request, proposal)
        if not checked.is_valid:
            return blocked(checked.issues[0].code)

        payload = proposal.payload
        params = {item.key: item.value for item in payload.parameters}
        if len(params) != len(payload.parameters) or set(params) - {
            "legacy_proposal_id", "source_event_id", "status", "progress", "travel_minutes",
        }:
            return blocked("npc_plan_parameters_unsupported")
        legacy_id = params.get("legacy_proposal_id")
        if legacy_id is not None and (
            type(legacy_id) is not str or not re.fullmatch(r"[a-zA-Z0-9_-]{1,64}", legacy_id.strip())
            or legacy_id.strip() != legacy_id or legacy_id.startswith(("-", "_"))
            or legacy_id.endswith(("-", "_"))
        ):
            return blocked("npc_plan_parameters_invalid")
        if not proposal.rationale.strip():
            return blocked("npc_plan_summary_required")
        source_id = params.get("source_event_id")
        if source_id is None and len(request.evidence_event_ids) == 1:
            source_id = request.evidence_event_ids[0]
        if (type(source_id) is not str or source_id not in request.evidence_event_ids
                or source_id not in context.events_by_id):
            return blocked("npc_plan_source_evidence_required")
        # Shared preconditions already validate ownership, dependencies, progress,
        # completion, and travel duration, as well as knowledge of each evidence.
        actor_id = request.actor_ref.id
        if actor_id not in context.events_by_id[source_id].known_by_character_ids:
            return blocked("npc_plan_source_evidence_required")
        candidate = context.state.model_copy(deep=True)
        plan = next(item for item in candidate.npc_plans if item.id == payload.plan_id)
        step = next(item for item in plan.steps if item.id == payload.step_id)
        presence = context.npc_presence_by_id.get(actor_id)
        if presence is None or presence.location_id not in context.locations_by_id:
            return blocked("npc_plan_actor_not_present")
        if payload.operation_kind == "travel":
            # The old engine appends then compacts its accepted journey history.
            # Do not exceed the candidate schema bound before that acceptance.
            if len(candidate.npc_travel) >= 100:
                return blocked("npc_travel_candidate_capacity")
            departure = build_plan_departure(
                plan, step, presence.location_id, step.location_id,
                (candidate.day_index - 1) * 1440 + candidate.minute_of_day,
                params["travel_minutes"],
            )
            candidate.npc_travel.append(departure)
            apply_plan_departure(plan, step)
        else:
            # A missing request location must not bypass the actual step location.
            if step.location_id and presence.location_id != step.location_id:
                return blocked("npc_plan_location_mismatch")
            duration = params.get("travel_minutes", 60)
            if type(duration) is not int or not 15 <= duration <= 360:
                return blocked("npc_plan_parameters_invalid")
            apply_plan_step_progress(plan, step, params["status"], params["progress"])
        return ActionExecutionResult(
            action_id=request.action_id,
            proposal_id=proposal.proposal_id,
            precondition_result=precondition_result,
            status="accepted",
            outcome="success",
            candidate_state=candidate,
        )


class OpportunityOpenHandler:
    """Prepare one detached opening only; F3 creates the actual occurrence."""

    def handle(self, context: ActionExecutionContext, request: ActionRequest,
               proposal: ActionProposal, precondition_result: ActionPreconditionResult) -> ActionExecutionResult:
        from app.services.opportunity_rules import open_candidate, validate_open_binding
        _validate_correlation(request, proposal, precondition_result)
        if (not precondition_result.is_valid or not isinstance(proposal.payload, OpportunityOpenPayload)
                or not validate_open_binding(context.world, context.state, request, proposal)):
            return _blocked_result(context, request, proposal, precondition_result,
                                   "opportunity_not_eligible")
        try:
            candidate = open_candidate(context.world, context.state, proposal.payload.opportunity_id)
        except (ValueError, TypeError):
            return _blocked_result(context, request, proposal, precondition_result,
                                   "opportunity_not_eligible")
        return ActionExecutionResult(action_id=request.action_id, proposal_id=proposal.proposal_id,
                                     precondition_result=precondition_result, status="accepted",
                                     outcome="success", candidate_state=candidate)


class OpportunityNpcClaimHandler:
    """Detached allocation and configured NPC reward; F3 accepts the event."""

    def handle(self, context: ActionExecutionContext, request: ActionRequest,
               proposal: ActionProposal, precondition_result: ActionPreconditionResult) -> ActionExecutionResult:
        from app.services.local_opportunity_behavior import npc_claim_candidate, validate_npc_claim_binding
        _validate_correlation(request, proposal, precondition_result)
        if (not precondition_result.is_valid or not isinstance(proposal.payload, OpportunityNpcClaimPayload)
                or not validate_npc_claim_binding(context.world, context.state, request, proposal)):
            return _blocked_result(context, request, proposal, precondition_result, "npc_opportunity_not_eligible")
        try:
            candidate = npc_claim_candidate(context.world, context.state, proposal.payload.opportunity_id)
        except (ValueError, TypeError, KeyError):
            return _blocked_result(context, request, proposal, precondition_result, "npc_opportunity_not_eligible")
        return ActionExecutionResult(action_id=request.action_id, proposal_id=proposal.proposal_id,
                                     precondition_result=precondition_result, status="accepted",
                                     outcome="success", candidate_state=candidate)


class ResourceGrantHandler:
    """Prepare one detached, authorized resource change; F3 accepts its event."""

    def handle(self, context: ActionExecutionContext, request: ActionRequest,
               proposal: ActionProposal, precondition_result: ActionPreconditionResult) -> ActionExecutionResult:
        from app.services.external_resource_grant import grant_candidate, validate_binding
        _validate_correlation(request, proposal, precondition_result)
        if not precondition_result.is_valid or not validate_binding(context.world, context.state, request, proposal):
            return _blocked_result(context, request, proposal, precondition_result, "resource_grant_not_eligible")
        try:
            candidate = grant_candidate(context.world, context.state, proposal.payload.grant_id)
        except (ValueError, TypeError, KeyError):
            return _blocked_result(context, request, proposal, precondition_result, "resource_grant_not_eligible")
        return ActionExecutionResult(action_id=request.action_id, proposal_id=proposal.proposal_id,
                                     precondition_result=precondition_result, status="accepted",
                                     outcome="success", candidate_state=candidate)


class ExternalPairHandler:
    """One detached two-effect candidate through the common F2 executor."""

    def handle(self, context: ActionExecutionContext, request: ActionRequest,
               proposal: ActionProposal, precondition_result: ActionPreconditionResult) -> ActionExecutionResult:
        from app.services.external_pair import candidate, validate_binding
        _validate_correlation(request, proposal, precondition_result)
        if not precondition_result.is_valid or not validate_binding(context.world, context.state, request, proposal):
            return _blocked_result(context, request, proposal, precondition_result, "external_pair_not_eligible")
        try:
            prepared = candidate(context.world, context.state, proposal)
        except (ValueError, TypeError, KeyError):
            return _blocked_result(context, request, proposal, precondition_result, "external_pair_not_eligible")
        return ActionExecutionResult(action_id=request.action_id, proposal_id=proposal.proposal_id,
                                     precondition_result=precondition_result, status="accepted",
                                     outcome="success", candidate_state=prepared)


class ActionExecutor:
    """Dispatch typed payloads to explicitly registered deterministic handlers."""

    def __init__(
        self,
        handlers: Mapping[str, ActionHandler] | None = None,
    ) -> None:
        self._handlers: dict[str, ActionHandler] = (
            dict(handlers)
            if handlers is not None
            else {
                _RULE_PAYLOAD_KIND: RulePackageActionHandler(),
                "group_operation": GroupOperationHandler(),
                "plan_step": NpcPlanStepHandler(),
                "interaction": InteractionActionHandler(),
                "opportunity_open": OpportunityOpenHandler(),
                "opportunity_npc_claim": OpportunityNpcClaimHandler(),
                "resource_grant": ResourceGrantHandler(),
                "external_pair": ExternalPairHandler(),
            }
        )

    def execute(
        self,
        context: ActionExecutionContext,
        request: ActionRequest,
        proposal: ActionProposal,
        precondition_result: ActionPreconditionResult,
    ) -> ActionExecutionResult:
        _validate_correlation(request, proposal, precondition_result)

        if not precondition_result.is_valid:
            reason_code = (
                precondition_result.issues[0].code
                if precondition_result.issues
                else "precondition_failed"
            )
            return _blocked_result(
                context, request, proposal, precondition_result, reason_code
            )
        if request.expected_turn_index != context.state.turn_index:
            return _blocked_result(
                context, request, proposal, precondition_result, "stale_turn"
            )

        handler = self._handlers.get(proposal.payload.kind)
        if handler is None:
            return _blocked_result(
                context, request, proposal, precondition_result, "handler_unavailable"
            )

        original_state = context.state.model_dump(mode="json")
        result = handler.handle(context, request, proposal, precondition_result)
        if context.state.model_dump(mode="json") != original_state:
            raise ValueError("handler mutated the supplied context state")
        if result.candidate_state is context.state:
            raise ValueError("handler result must contain an independent candidate state")
        if (
            result.status == "blocked"
            and result.candidate_state.model_dump(mode="json") != original_state
        ):
            raise ValueError("blocked handler result changed the candidate state")
        if result.action_id != request.action_id:
            raise ValueError("handler result action_id does not match trusted request")
        if result.proposal_id != proposal.proposal_id:
            raise ValueError("handler result proposal_id does not match proposal")
        if result.precondition_result != precondition_result:
            raise ValueError("handler result precondition result does not match validated result")
        return result
