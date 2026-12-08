"""U06 saved-game consumer: prepare a progress settlement for F3's existing atomic turn commit.

This adapter owns no database transaction. It returns a detached WorldState
candidate; StateTransitionService independently recomputes it and append_turn
persists it with the same CAS as the accepted turn, time and resources.
"""
from __future__ import annotations

from dataclasses import dataclass

from app.domain.actions import ActionProposal, ActionRequest, RuleActionPayload
from app.domain.entities import EntityRef
from app.schemas import WorldDefinition, WorldState
from app.services.ure_progress_checkpoint import decode_checkpoints, encode_checkpoints
from app.services.ure_progress_commit import prepare_progress_commit
from app.services.ure_progress_runtime import (
    AdmittedProgressLimits,
    ReviewedProgressBinding,
    begin_progress_runtime,
    compute_progress_runtime,
    prepare_progress_runtime,
    FIXED_RATE,
)
from app.services.world_profile import resolve_world_profile
from app.domain.world_review import world_digest


@dataclass(frozen=True)
class SavedProgressCandidate:
    state: WorldState
    status: str
    elapsed_minutes: int
    writes: tuple[tuple[str, str, int, int], ...]


def prepare_saved_progress_candidate(
    world: WorldDefinition,
    state: WorldState,
    request: ActionRequest,
    proposal: ActionProposal,
    *,
    scope: tuple[str, str],
) -> SavedProgressCandidate | None:
    """Prepare one explicitly selected saved Progress Work action.

    Existing non-zero Work-v1 progress without a checkpoint stays on the
    legacy path; it is never silently migrated or assigned a fabricated
    checkpoint. New U06 projects use the reviewed output maximum as their
    single terminal milestone because the current ObjectiveWorkSpec has no
    separate public stage-plan field. Multi-stage authoring remains pending.
    """
    if (not isinstance(world, WorldDefinition) or not isinstance(state, WorldState)
            or not isinstance(request, ActionRequest) or not isinstance(proposal, ActionProposal)
            or type(scope) is not tuple or len(scope) != 2
            or scope[0] not in ("saved", "ephemeral")
            or type(scope[1]) is not str or not scope[1].strip()
            or (scope[0] == "ephemeral" and scope[1] != "ephemeral")):
        raise ValueError("trusted U06 progress scope and typed inputs required")
    if (request.requested_by != "player" or request.actor_ref.kind != "character"
            or request.expected_turn_index != state.turn_index
            or request.target_refs or request.participant_refs
            or proposal.target_refs or proposal.participant_refs
            or not isinstance(proposal.payload, RuleActionPayload)):
        raise ValueError("saved player actor-only Progress Work action required")
    parameters = proposal.payload.parameters
    if parameters and not (
        len(parameters) == 1 and parameters[0].key == "importance"
        and type(parameters[0].value) is int and 1 <= parameters[0].value <= 5
    ):
        raise ValueError("unsupported saved Progress Work parameters")
    package = resolve_world_profile(world.world_bible).rule_package
    if package is None:
        raise ValueError("reviewed RulePackage required")
    rule_id = proposal.payload.rule_id
    from app.services.npl3_modifiers import project_package
    package = project_package(world,state,package,request.actor_ref.id,rule_id)
    rule = package.actions.get(rule_id)
    work = None if rule is None else rule.objective_work
    if (work is None or work.kind != "progress" or rule.requires_target
            or request.intent != rule.label or not rule.label.strip()
            or sum(item.label.strip().casefold() == rule.label.strip().casefold()
                   for item in package.actions.values()) != 1):
        raise ValueError("exclusive reviewed Progress Work rule required")
    location_id = state.current_location_id
    if type(location_id) is not str or not location_id:
        raise ValueError("saved Progress Work requires an authoritative current location")
    location_ref = EntityRef(kind="location", id=location_id)
    # StateTransitionService may omit optional location refs for ordinary
    # actor-only rules. Bind omissions from the authoritative current snapshot;
    # never replace an explicit mismatching reference.
    if request.location_ref is None:
        request = request.model_copy(update={"location_ref": location_ref})
    if proposal.location_ref is None:
        proposal = proposal.model_copy(update={"location_ref": location_ref})
    if request.location_ref != location_ref or proposal.location_ref != location_ref:
        raise ValueError("saved Progress Work location mismatch")
    # Importance is a bounded legacy presentation hint, not a U06 DSL input.
    # Strip it only from the private candidate proposal; F2 already validated
    # and executed the original proposal with its canonical correlation.
    progress_proposal = proposal.model_copy(update={
        "payload": proposal.payload.model_copy(update={"parameters": []})
    })

    output = package.attributes.get(work.output_attribute)
    if output is None:
        raise ValueError("reviewed progress output attribute missing")
    actor_values = state.entity_attributes.get(request.actor_ref.storage_key)
    if actor_values is None or type(actor_values.get(work.output_attribute)) is not int:
        raise ValueError("materialized saved progress output required")
    records = decode_checkpoints(
        state.ure_progress_checkpoints_json, world_id=world.id, scope=scope,
    )
    binding = ReviewedProgressBinding(
        world_id=world.id,
        project_id=rule_id,
        work_rule_id=rule_id,
        location_id=location_id,
        stage_targets=(output.maximum,),
        carry_scale=1,
        rate_policy=FIXED_RATE,
        projection_rule_id=None,
        review_digest=world_digest(world),
    )
    limits = AdmittedProgressLimits(rule.minutes, rule.minutes, rule.minutes, rule.minutes)
    prepared = prepare_progress_runtime(
        world, state, request, progress_proposal, binding, scope=scope, limits=limits,
    )
    identity = prepared.plan.identity
    existing = next((item for item in records if item.identity == identity), None)
    # Do not infer a prior activity from a non-zero legacy attribute. Old saves
    # continue using Work-v1 until a future explicit migration is reviewed.
    if existing is None and actor_values[work.output_attribute] != 0:
        return None
    checkpoint = (existing if existing is not None else
                  begin_progress_runtime(world, state, request, progress_proposal, binding,
                                         scope=scope, limits=limits))
    candidate = compute_progress_runtime(
        world, state, request, progress_proposal, binding, scope=scope, limits=limits,
        checkpoint=checkpoint,
    )
    commit = prepare_progress_commit(
        candidate, world, state, request, progress_proposal, binding,
        scope=scope, limits=limits, checkpoints=records,
        expected_revision=state.turn_index, new_authorized=(existing is None),
    )
    if candidate.result.status == "blocked":
        if (commit.elapsed_minutes != 0 or commit.writes
                or commit.checkpoints_after != commit.checkpoints_before):
            raise ValueError("blocked saved progress must remain a no-op")
        return SavedProgressCandidate(state.model_copy(deep=True), "blocked", 0, ())

    if (commit.elapsed_minutes <= 0
            or commit.elapsed_minutes != candidate.result.minutes
            or commit.writes != candidate.writes):
        raise ValueError("saved progress commit does not match its recomputed candidate")
    settled = state.model_copy(deep=True)
    for owner, key, before, after in commit.writes:
        raw = settled.entity_attributes.get(owner)
        if raw is None or type(raw.get(key)) is not int or raw[key] != before:
            raise ValueError("saved progress write witness is stale")
        raw[key] = after
    settled.ure_progress_checkpoints_json = encode_checkpoints(
        commit.checkpoints_after, world_id=world.id, scope=scope,
    )
    return SavedProgressCandidate(settled, candidate.result.status,
                                  commit.elapsed_minutes, commit.writes)
