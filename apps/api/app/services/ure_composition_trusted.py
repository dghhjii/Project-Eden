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
- v2 binds each node to its explicit ``rule_id``; v1 uses the stage id, which is
  its frozen legacy contract. A v2 recipe without a matching content review, and
  any v2 recipe with a contest node that is not reviewed, is refused before any
  stage runs
- a resumable chunk reads its cursor from the protected WorldState document and
  never replays a completed instance

ADR-CODEX-05 lifts the earlier "contest composition is not auditable" refusal:
a composition contest now produces a typed ``NodeReceipt`` bound to an accepted
event id by the bundle, so the settlement is independently replayable.
"""
from __future__ import annotations

from dataclasses import dataclass

from app.schemas import WorldDefinition, WorldState
from app.services.rule_engine import (
    DirectedContestActionRule,
    GradedActionRule,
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
from app.services.ure_composition_states import ComposedState, ResumeState

# The only WorldState surfaces a reviewed recipe may settle. Anything else means
# a stage wrote outside its declared authority, which must fail closed rather
# than be silently dropped when F3 copies the recomputed fields.
AUTHORITATIVE_FIELDS = frozenset({
    "entity_attributes",
    "ure_progress_checkpoints_json",
    "ure_evolution_checkpoints_json",
    "ure_composition_checkpoints_json",
})
PER_TURN_BUDGET_MINUTES = 720


@dataclass(frozen=True)
class CompositionSettlement:
    """Detached recomputation of one reviewed recipe chunk."""

    candidate_state: WorldState
    baseline_state: WorldState
    elapsed_minutes: int
    baseline_minute: int
    lineage: tuple
    composed: ComposedState
    activity_id: str | None = None
    cursor_after: tuple[str, ...] = ()
    status: str = "completed"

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

    @property
    def outcome(self):
        """Honest aggregate outcome from the actual accepted family results.

        ``success`` only when every executed objective succeeded/complete;
        ``partial`` for a paused/unfinished activity or a mix of partial/graded
        results; ``failure`` when a relevant executed objective failed without a
        success. A skipped branch is not a failure. An accepted interval alone is
        never a victory.

        Only the contest family carries a multi-valued outcome that affects the
        aggregate verdict. Diagnostic outcome strings from production/allocation/
        evolution must not turn a plain successful recipe into ``partial``.
        """
        if self.composed.stopped:
            return "failure"
        if self.status == "paused":
            return "partial"
        observations = dict(self.composed.family_observations)
        grades = [obs.get("grade") for obs in observations.values()]
        if any(g == "executed_failure" for g in grades if g):
            has_success = any(g in ("success", "partial") for g in grades if g)
            return "partial" if has_success else "failure"
        if any(g == "partial" for g in grades if g):
            return "partial"
        contested = [obs.get("outcome") for node_id, obs in observations.items()
                     if node_id in self._contest_nodes()]
        if contested and not any(
                o in ("actor_objective", "target_objective", "mutual_objective")
                for o in contested):
            return "partial"
        return "success"

    def _contest_nodes(self):
        return {receipt.node_id for receipt in self.composed.receipts
                if receipt.operation == "contest"}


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


def _bounded_composition_key(value: str) -> str:
    """Preserve existing short IDs; digest long namespaced identifiers."""
    if len(value) <= 96:
        return value
    from hashlib import sha256
    return "u10:" + sha256(value.encode("utf-8")).hexdigest()


def _bound_rule(package, node, spec_version):
    """Resolve the reviewed rule a node binds, refusing a family mismatch."""
    if spec_version == 2:
        rule_id = node.rule_id
    else:
        rule_id = node.node_id
    bound = package.actions.get(rule_id)
    if bound is None:
        raise ValueError("composition node target missing")
    expected = {
        "production": ReviewedProductionActionRule,
        "allocation": ReviewedAllocationActionRule,
        "evolution": ReviewedEvolutionActionRule,
        "contest": DirectedContestActionRule,
        "check": GradedActionRule,
    }
    if node.operation != "progress":
        want = expected.get(node.operation)
        if want is None or not isinstance(bound, want):
            raise ValueError(
                f"composition node operation {node.operation} does not match its rule family")
    else:
        work = bound.objective_work
        if (work is None or work.kind != "progress" or bound.requires_target):
            raise ValueError("composition progress node requires a progress work rule")
    return rule_id, bound


def _build_requests(world, state, package, spec, *, actor_key, replay_scope,
                    attempt_id, spec_version, review_receipt=None):
    """Build one typed request per reviewed node from its bound sibling rule."""
    from app.services.ure_math import Quantity

    built = {}
    for node in spec.nodes:
        rule_id, bound = _bound_rule(package, node, spec_version)
        from app.services.npl3_effects import ability_rule_available
        if not ability_rule_available(world,state,actor_key.split(":",1)[1],rule_id):
            raise ValueError("composition requires owned ability")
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
            if bound.reviewed_production.version == 2 and spec_version != 2:
                raise ValueError("multi-resource production requires reviewed v2 composition")
            if bound.reviewed_production.version == 2 and bound.conditions:
                raise ValueError("conditional multi-resource production cannot be composed without instance-local gates")
            built[node.node_id] = _production_request(
                world, state, bound, node, actor_key=actor_key,
                replay_scope=replay_scope, attempt_id=attempt_id)
        elif isinstance(bound, DirectedContestActionRule):
            built[node.node_id] = _contest_request(
                world, state, bound, node, rule_id=rule_id, actor_key=actor_key,
                replay_scope=replay_scope, attempt_id=attempt_id,
                review_receipt=review_receipt)
        elif isinstance(bound, GradedActionRule) and node.operation == "check":
            built[node.node_id] = _check_request(
                bound, node, rule_id=rule_id, actor_key=actor_key,
                attempt_id=attempt_id, state=state)
        elif node.operation == "progress":
            built[node.node_id] = _progress_request(
                bound, node, rule_id=rule_id, actor_key=actor_key,
                replay_scope=replay_scope, state=state)
        else:
            raise ValueError("composition node type unsupported")
    return built


def _production_request(world, state, bound, node, *, actor_key, replay_scope,
                        attempt_id):
    from hashlib import sha256
    import json
    from app.services.ure_production_adapter import (
        reviewed_plan, build_replay_identity, plan_digest,
    )
    sub = bound.reviewed_production
    live = state.entity_attributes.get(actor_key, {})
    from app.services.world_profile import resolve_world_profile
    package = resolve_world_profile(world.world_bible).rule_package
    if package is None:
        raise ValueError("production rule package missing")
    plan = reviewed_plan(sub, package.attributes)
    needed = plan.world_keys()
    if plan.multi is not None and (set(node.writes) != set(needed)
            or node.minutes != sub.minutes_per_batch * sub.requested_batches
            or getattr(node, "time_mode", None) not in (None, "elapsed")):
        raise ValueError("composition multi-production write set and duration must match reviewed resources")
    if any(type(live.get(key)) is not int for key in needed):
        raise ValueError("composition production inventory missing")
    snapshot = json.dumps(
        {"world": world.id, "turn": state.turn_index,
         "values": {key: live.get(key) for key in needed}},
        sort_keys=True, separators=(",", ":"))
    if replay_scope is None:
        raise ValueError("composition production requires a scope")
    identity = build_replay_identity(
        world_id=world.id, scope=replay_scope,
        attempt_id=f"{attempt_id}:{node.node_id}",
        actor_key=actor_key, plan=plan,
        snapshot_digest=sha256(snapshot.encode("utf-8")).hexdigest(),
        configuration_digest=plan_digest(plan))
    return plan, identity, sub.requested_batches


def _contest_request(world, state, bound, node, *, rule_id, actor_key,
                     replay_scope, attempt_id, review_receipt=None):
    """Build the typed U05 settlement inputs for one reviewed contest node.

    The reviewed binding comes from the same public runtime the standalone path
    uses, then ``build_directed_action_pair`` constructs the exact backend role
    references. Nothing here is caller-supplied or model-chosen. Both save scopes
    are supported: a saved turn binds the immutable stored F5 receipt, while a
    stateless ephemeral turn binds the in-world review record structurally (it is
    only ever installed by the trusted manual F5 path) and claims no anti-replay.
    """
    from app.services.ure_contest_public_runtime import (
        build_directed_action_pair, bind_public_contest,
    )
    from app.services.ure_contest_review_binding import read_contest_review_record

    record = read_contest_review_record(world)
    if record is None:
        raise CompositionContractError(
            "contest composition node requires a reviewed contest record")
    if replay_scope is None or replay_scope[0] not in ("saved", "ephemeral"):
        raise CompositionContractError(
            "contest composition node requires a trusted save scope")
    binding = bind_public_contest(
        world, state, review_receipt, replay_scope, rule_id)
    # The legacy identity the pair builder expects: a reviewed rule id, label,
    # reviewed target and reviewed location.
    config = record.plan.config
    from app.schemas import RuleActionProposal
    legacy = RuleActionProposal(
        action_id=rule_id, summary=bound.label,
        target_entity_id=config.target.entity_key, location_id=config.location_id)
    from app.services.action_preconditions import build_action_validation_context
    context = build_action_validation_context(world, state)
    action_request, proposal = build_directed_action_pair(
        world, state, binding, legacy, context)
    return (review_receipt, action_request, proposal, replay_scope, False)


def _check_request(bound, node, *, rule_id, actor_key, attempt_id, state):
    """Build the typed U04 settlement inputs for one reviewed graded node."""
    from app.domain.actions import ActionProposal, ActionRequest, RuleActionPayload
    from app.domain.entities import EntityRef
    instance = 0  # a single-instance check node; repeats get distinct attempts
    identity = _bounded_composition_key(f"{attempt_id}:{node.node_id}:{instance}")
    location = state.current_location_id
    location_ref = EntityRef(kind="location", id=location) if location else None
    action_request = ActionRequest(
        action_id=identity, intent=bound.label,
        actor_ref=EntityRef(kind="character", id=actor_key.split(":", 1)[1]),
        location_ref=location_ref, requested_by="player",
        expected_turn_index=state.turn_index, rule_version=1)
    proposal = ActionProposal(
        proposal_id=_bounded_composition_key(f"composition-{node.node_id}"), action_id=identity,
        action_kind="player.rule", location_ref=location_ref,
        rationale=bound.label, payload=RuleActionPayload(rule_id=rule_id))
    return action_request, proposal, identity


def _progress_request(bound, node, *, rule_id, actor_key, replay_scope, state):
    """Build the typed U06 settlement inputs for one reviewed progress node."""
    from app.domain.actions import ActionProposal, ActionRequest, RuleActionPayload
    from app.domain.entities import EntityRef
    if replay_scope is None:
        raise CompositionContractError("progress composition requires a save scope")
    location = state.current_location_id
    location_ref = EntityRef(kind="location", id=location) if location else None
    identity = _bounded_composition_key(f"u10-progress:{node.node_id}")
    action_request = ActionRequest(
        action_id=identity, intent=bound.label,
        actor_ref=EntityRef(kind="character", id=actor_key.split(":", 1)[1]),
        location_ref=location_ref, requested_by="player",
        expected_turn_index=state.turn_index, rule_version=1)
    proposal = ActionProposal(
        proposal_id=_bounded_composition_key(f"composition-{node.node_id}"),
        action_id=identity, action_kind="player.rule",
        location_ref=location_ref, rationale=bound.label,
        payload=RuleActionPayload(rule_id=rule_id))
    return action_request, proposal, replay_scope


def _resume_state(state, activity_id, stages=()):
    """Read the resume cursor and its exact reviewed node interval map."""
    from app.services.ure_composition_checkpoint import decode_activities
    if activity_id is None:
        return ResumeState(), None
    entries = decode_activities(state)
    entry = entries.get(activity_id)
    if entry is None:
        return ResumeState(), None
    operations = {stage.node_id: stage.operation for stage in stages}
    audited = sum(
        1 for item in entry.cursor
        if operations.get(item.split("#", 1)[0]) in ("check", "contest"))
    return ResumeState(
        completed=frozenset(entry.cursor),
        decisions=entry.decisions,
        skipped=entry.skipped,
        continuation=entry.continuation,
        executed_minutes=entry.elapsed_minutes,
        completed_instances=len(entry.cursor),
        audited_instances=audited,
        windows=entry.windows,
        turn_index=entry.turn_index,
    ), entry

def prepare_reviewed_composition(world, package, state, rule, *,
                                 actor_key, replay_scope, attempt_id,
                                 review_receipt=None):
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
    version = spec.version
    if version == 1:
        # The finite legacy exemption: a v1 recipe keeps only its pre-existing
        # limited behaviour. Contest was refused at the accepted baseline and
        # stays refused, so v1 can never bypass the reviewed v2 contest path by
        # changing a version. Neither F2 nor F3 may dispatch it.
        if any(node.operation == "contest" for node in spec.nodes):
            raise CompositionContractError(
                "v1 composition remains refused for contest; use a reviewed v2 recipe")
    if version == 2:
        # New v2 content is never admitted unreviewed. The gate fails closed on a
        # missing/stale/forged record and is re-run at execution/resume.
        from app.services.ure_composition_review import (
            reviewed_recipe_entry,
        )
        if reviewed_recipe_entry(
                world, _rule_id_of_rule(package, rule),
                receipt=review_receipt) is None:
            from app.services.ure_composition_review import (
                CompositionReviewRequired,
            )
            raise CompositionReviewRequired(
                "v2 composition requires a current content review")
    # A recipe reference expands statically into flat reviewed family nodes before
    # validation/execution. There is no runtime recursion or generated code, and
    # the expanded graph is what F5 reviewed and what the budget/audit count.
    spec = _expand_if_needed(spec, package)
    stages = tuple(
        CompositionStage(
            item.node_id, item.operation, item.minutes, tuple(item.writes),
            item.repeat, getattr(item, "time_mode", None),
            getattr(item, "interval_source_node_id", None),
            getattr(item, "rule_id", None))
        for item in spec.nodes)
    built = _build_requests(world, state, package, spec,
                            actor_key=actor_key, replay_scope=replay_scope,
                            attempt_id=attempt_id, spec_version=version,
                            review_receipt=review_receipt)
    branches = _branch_plans(spec)
    return prepare_plan(
        recipe_id=spec.recipe_id, stages=stages,
        edges=tuple((edge[0], edge[1]) for edge in spec.edges),
        requests=built, max_total_minutes=spec.max_total_minutes,
        branches=branches, spec_version=version)


def _rule_id_of_rule(package, rule):
    for rule_id, candidate in package.actions.items():
        if candidate is rule:
            return rule_id
    raise ValueError("composition rule is not in its package")


def _expand_if_needed(spec, package):
    """Use the exact same flat graph F5 binds, without rebuilding wire models.

    Namespaced internal node ids intentionally use dots; user-authored v2 node
    ids keep their existing stricter schema. The internal graph validates the
    expanded ids and bounds instead.
    """
    from app.services.ure_composition_expand import expand_for_package
    return expand_for_package(spec, package)


def _branch_plans(spec):
    plans = []
    for item in getattr(spec, "branches", ()):
        from app.services.ure_composition_branch import BranchOn, BranchPlan
        condition = BranchOn(
            item.source_node_id, item.fact, item.operator,
            item.threshold if item.threshold is not None else 0,
            enum_value=item.enum_value)
        plans.append(BranchPlan(item.branch_id, condition,
                                tuple(item.when_true), tuple(item.when_false)))
    return tuple(plans)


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
                                actor_key, replay_scope, attempt_id,
                                activity_id=None, budget_minutes=PER_TURN_BUDGET_MINUTES,
                                turn_index=None, review_receipt=None,
                                composition_event_id=None):
    """Recompute the whole reviewed recipe chunk from the authoritative snapshot.

    ``activity_id`` selects a resumable activity. When it is not supplied, an
    in-flight activity for this (scope, actor, recipe digest) is resumed, or a
    fresh deterministic one is started from the authorized attempt identity. The
    identity is derived *inside* this function so F2 and F3 always agree by
    construction rather than by caller cooperation. A completed activity refuses
    to resume: a fresh repeat mints a new invocation-scoped activity.
    """
    rule = package.actions.get(rule_id)
    if not isinstance(rule, ReviewedCompositionActionRule):
        raise ValueError("reviewed composition rule required")
    if type(attempt_id) is not str or not attempt_id.strip():
        raise ValueError("composition attempt identity required")
    if type(budget_minutes) is not int or not 0 <= budget_minutes <= PER_TURN_BUDGET_MINUTES:
        raise ValueError("invalid per-turn composition budget")
    baseline = state.model_copy(deep=True)
    start = absolute_minute(baseline)
    # Resumable cursor semantics are a v2 feature. A legacy v1 recipe keeps its
    # original behaviour: each explicit turn re-settles from the live state with
    # no persisted cursor, and its whole chunk must fit the turn budget.
    resumable = rule.reviewed_composition.version == 2
    if not resumable:
        activity_id = None
    elif activity_id is None:
        activity_id = _resolve_activity_id(
            baseline, world, rule_id, actor_key, replay_scope, attempt_id)
    activity = None
    if resumable and activity_id is not None:
        from app.services.ure_composition_checkpoint import decode_activities
        activity = decode_activities(baseline).get(activity_id)
    if activity is not None and activity.completed:
        raise CompositionContractError(
            "composition activity is already completed; start a new invocation")
    if activity is not None:
        # Revalidate the exact dependencies/owner/scope before continuing. A stale
        # review/config/owner cannot silently restart a completed node.
        from app.services.ure_composition_review import (
            CompositionReviewRequired, composition_review_digest,
        )
        if (activity.world_id != world.id or activity.scope != replay_scope
                or activity.actor_key != actor_key):
            raise CompositionContractError(
                "composition activity does not belong to this world/scope/actor")
        if (activity.recipe_digest != composition_review_digest(world, rule_id)
                or activity.review_revision != _review_revision(world)):
            raise CompositionReviewRequired(
                "composition activity review is stale; re-review is required")
    plan = prepare_reviewed_composition(
        world, package, baseline, rule, actor_key=actor_key,
        replay_scope=replay_scope, attempt_id=attempt_id,
        review_receipt=review_receipt)
    resume, activity = (_resume_state(baseline, activity_id, plan.stages)
                        if resumable else (ResumeState(), None))
    composed = settle_composition(
        plan, baseline, world=world, checkpoint_scope=replay_scope,
        interval_start_minute=start, resume=resume,
        budget_minutes=budget_minutes, allow_chunking=resumable,
        review_receipt=review_receipt, composition_event_id=composition_event_id,
        activity_id=activity_id)
    elapsed = int(composed.result.elapsed_minutes)
    # Defence in depth: nothing may settle more than the authoritative per-turn
    # game-minute budget. The engine already refuses a non-chunked overflow; this
    # also stops a future caller from reaching F3 with an over-budget chunk.
    if elapsed > budget_minutes:
        raise CompositionContractError(
            "composition chunk exceeds the authoritative turn budget")
    _assert_authoritative_effects(baseline, composed.candidate_state)
    return CompositionSettlement(
        candidate_state=composed.candidate_state,
        baseline_state=baseline,
        elapsed_minutes=elapsed,
        baseline_minute=start,
        lineage=tuple(composed.lineage),
        composed=composed,
        activity_id=activity_id,
        cursor_after=composed.cursor,
        status=composed.status)

def _review_revision(world):
    """A stable review revision digest for the world's composition review."""
    from app.services.ure_composition_review import read_composition_review_record
    record = read_composition_review_record(world)
    if record is None:
        return "0" * 64
    return record.plan.source_revision


def _activity_attempt_digest(attempt_id):
    """Stable short digest of the authorized attempt identity."""
    from hashlib import sha256
    return sha256(("eden/ure2/u10-activity-attempt-v1\0" + attempt_id)
                  .encode("utf-8")).hexdigest()[:16]


def _activity_base(rule_id, actor_key, recipe_digest, attempt_id):
    """Fresh invocation identity: recipe + authorized attempt/action identity.

    A completed activity must never permanently block a lawful fresh run. The
    fixed ``act:<rule>:<actor>:<digest>`` id could not distinguish a second
    authorized invocation from the first, so it collided forever. The attempt
    digest is derived from the actual backend attempt identity, never from model
    text.
    """
    value = (f"act:{rule_id}:{actor_key}:{recipe_digest[:16]}:"
             f"{_activity_attempt_digest(attempt_id)}")
    return _bounded_composition_key(value)


def resolve_activity_id(state, world, rule_id, actor_key, replay_scope, attempt_id):
    """Pick the resumable activity identity deterministically.

    One in-flight activity per (scope, actor, recipe digest): an unfinished one is
    resumed regardless of which later attempt asks for it; otherwise a fresh
    activity is minted from this authorized attempt. A finished one is never
    reused (that would replay a completed recipe).
    """
    from app.services.ure_composition_checkpoint import decode_activities
    from app.services.ure_composition_review import composition_review_digest
    recipe_digest = composition_review_digest(world, rule_id)
    base = _activity_base(rule_id, actor_key, recipe_digest, attempt_id)
    try:
        entries = decode_activities(state)
    except ValueError:
        return base
    for activity_id in sorted(entries):
        entry = entries[activity_id]
        if (entry.recipe_digest == recipe_digest and entry.actor_key == actor_key
                and entry.scope == replay_scope and not entry.completed):
            return activity_id
    return base


def _resolve_activity_id(state, world, rule_id, actor_key, replay_scope, attempt_id):
    return resolve_activity_id(state, world, rule_id, actor_key, replay_scope,
                               attempt_id)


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
