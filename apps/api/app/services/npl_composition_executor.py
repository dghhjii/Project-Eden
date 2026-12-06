"""N08 detached composition engine reused by the N10 due-stage adapter.

Internal engine, not a public execution endpoint or an independent state writer.
F4 owns time, N09 owns durable process identity, N10 owns due-time continuation,
and F3 remains the only state writer.
"""
import logging
from dataclasses import dataclass, replace

from app.domain import narrative_dsl as dsl
from app.domain.actions import ExternalPairPayload, OpportunityOpenPayload, ResourceGrantPayload
from app.services import npl_dsl_compiler as compiler
from app.services import npl_condition_evaluator as conditions
from app.services import npl_entity_capabilities as entities
from app.services import npl_social_information as social
from app.services import npl_environment_task as environment
from app.services import npl_constraints_scheduling as scheduling
from app.services import opportunity_rules as op
from app.services.director_opportunities import ranked_opportunity_candidates
from app.services.director_policy import local_director_choice_allowed
from app.services.state_transition import StateTransitionService as F3

logger = logging.getLogger(__name__)


class Refused(ValueError):
    """No authorized complete stage; discard the detached invocation."""


@dataclass(frozen=True)
class WaitBoundary:
    """Detached wait result; N09 persists it only after F7 acceptance.

    All speculative effects (including a Repeat probe) are discarded. N10
    later re-enters the pinned owner path from the accepted continuation frames.
    """
    # program_id/fingerprint/node_id identify the program that owns the wait node.
    # root_program_id identifies the active root attempt observed by the coordinator.
    root_program_id: str
    program_id: str
    fingerprint: str
    node_id: str
    child_id: str
    kind: str
    due_minute: int
    remaining_iterations: int = 0
    trial_iterations: int = 0
    committed_iterations: int = 0
    continuation: tuple["ContinuationFrame", ...] = ()


@dataclass(frozen=True)
class ContinuationFrame:
    program_id: str
    fingerprint: str
    node_id: str
    kind: str
    child_id: str
    child_index: int = -1


def _prepend_continuation(pending, frame):
    return Deferred(replace(
        pending.boundary,
        continuation=(frame,) + tuple(pending.boundary.continuation),
    ))


class Deferred(Refused):
    def __init__(self, boundary):
        self.boundary = boundary
        super().__init__("N08 needs an accepted game-time continuation")


@dataclass(frozen=True)
class DirectorStep:
    before: object
    after: object
    proposal: object
    events: tuple


@dataclass(frozen=True)
class CompositionResult:
    status: str
    state: object
    receipt_ids: tuple[str, ...] = ()
    director_steps: tuple[DirectorStep, ...] = ()
    boundary: WaitBoundary | None = None
    stage_keys: tuple[str, ...] = ()


@dataclass(frozen=True)
class DirectorContext:
    """Internal, post-primary accepted context; no model or client input."""
    previous: object
    patterns: object
    primary_event_ids: frozenset[str]
    delta: object = None
    receipts: object = None
    style: str = "balanced"


def _one(candidates):
    candidates = tuple(candidates)
    if len(candidates) != 1:
        raise Refused("N08 exact legal proposal unavailable")
    return candidates[0]


def _match(proposals, ref, operation_field=True, accept_only=False):
    return _one(p for p in proposals
                if ref.definition in p.target_refs
                and (not operation_field or p.payload.operation == ref.operation)
                and (not accept_only or p.payload.stage == "accept"))


def _accepted(world, state, proposal, handler, *, intervention=False):
    changed, occurrence = handler(world, state, proposal)
    if occurrence is None:
        raise Refused("N08 owning F3 refused")
    events = occurrence if isinstance(occurrence, tuple) else (occurrence,)
    if (not events or changed.turn_index != state.turn_index
            or op.clock(changed) != op.clock(state)
            or any(event not in changed.events for event in events)):
        raise Refused("N08 invalid accepted stage")
    trace = (DirectorStep(state, changed, proposal, events),) if intervention else ()
    return changed, tuple(event.id for event in events), trace


def _append_only(base, changed):
    return isinstance(base, list) and isinstance(changed, list) and changed[:len(base)] == base


def _merge_independent(base, legs):
    """Conservative observed-write merge. No implicit overwrite or last-wins.

    Existing row rewrites and shared scalar/map fields are exclusive. Only
    disjoint append-only event/entity rows may share a field. The constructed
    value is a comparison oracle, never an accepted state by itself.
    """
    original = base.model_dump(mode="python")
    merged = base.model_dump(mode="python")
    written = set()
    append_fields = {"events", "entity_states"}
    for leg in legs:
        data = leg.model_dump(mode="python")
        for name, value in data.items():
            prior = original[name]
            if prior == value:
                continue
            if name in append_fields and _append_only(prior, value):
                if name in written:
                    raise Refused("N08 parallel append/replace conflict")
                added = value[len(prior):]
                key = "id" if name == "events" else "ref"
                keys = [row[key] for row in merged[name]]
                for row in added:
                    if row[key] in keys:
                        raise Refused("N08 parallel occurrence/entity collision")
                    keys.append(row[key])
                    merged[name].append(row)
            else:
                if name in written or merged[name] != prior:
                    raise Refused("N08 parallel shared write conflict")
                written.add(name)
                merged[name] = value
    return type(base).model_validate(merged)


class _Invocation:
    def __init__(self, world, observer_id, director, *, due_mode=False, dynamic_programs=None):
        self.world = world
        self.observer_id = observer_id
        self.director = director
        self.due_mode = due_mode
        self.dynamic_programs = dict(dynamic_programs or {})
        # Bound evaluation work as well as the final effect budget. Parallel
        # rechecks may visit a node more than once; no unbounded expansion.
        self.remaining_visits = dsl.MAX_EXPANSION * 8

    def _ranked(self, state):
        if self.director is None:
            raise Refused("N08 requires accepted director context")
        c = self.director
        candidates = ranked_opportunity_candidates(
            self.world, c.previous, state, c.patterns, c.primary_event_ids,
            delta=c.delta, receipts=c.receipts, director_style=c.style,
        )
        if not local_director_choice_allowed(c.style, c.patterns, candidates, self.world):
            return ()
        return candidates

    def _effect(self, state, node, bound):
        world = self.world
        ref = node.capability
        family = ref.family
        if bound.pair_key is not None:
            raise Refused("N08 mandatory pair cannot execute independently")
        if bound.authority != "reviewed_system":
            # A reviewed program is not a player action or consent token.
            raise Refused("N08 player authority requires actual player-action consumer")
        if family == "entity":
            if self.director is None or not entities.capacity_available(world, state):
                raise Refused("N08 item director capacity unavailable")
            p = _match(entities.proposals_for(world, state), ref)
            return _accepted(world, state, p, F3.apply_director_entity_lifecycle, intervention=True)
        if family in {"social", "information"}:
            p = _match(social.proposals_for(world, state), ref)
            return _accepted(world, state, p, F3.apply_reviewed_social_information)
        if family in {"constraint", "scheduling"}:
            proposals = scheduling.proposals_for(world, state)
            if self.due_mode:
                # N10 may consume only the exact due FIRE stage of an
                # already accepted N05 schedule/watch. It cannot create,
                # rewrite, cancel or reschedule the underlying registration.
                p = _one(row for row in proposals
                         if ref.definition in row.target_refs
                         and row.payload.operation == ref.operation
                         and row.payload.stage == "fire")
            else:
                # N08 owns authored acceptance, never the later due/expiry.
                p = _match(proposals, ref, accept_only=True)
            return _accepted(world, state, p, F3.apply_reviewed_constraint_schedule)
        if family == "resource":
            p = _one(p for p in self._ranked(state)
                     if isinstance(p.payload, ResourceGrantPayload)
                     and p.payload.grant_id == ref.definition.id)
            return _accepted(world, state, p, F3.apply_director_resource_grant, intervention=True)
        if (family, ref.operation) == ("opportunity_task", "opportunity_open"):
            p = _one(p for p in self._ranked(state)
                     if isinstance(p.payload, OpportunityOpenPayload)
                     and p.payload.opportunity_id == ref.definition.id)
            return _accepted(world, state, p, F3.apply_director_opportunity, intervention=True)
        if family in {"environment", "opportunity_task"}:
            p = _match(environment.proposals_for(world, state), ref)
            return _accepted(world, state, p, F3.apply_reviewed_environment_task)
        raise Refused("N08 unsupported owning dispatch")

    def _pair(self, state, refs):
        resource = _one(r for r in refs if r.family == "resource")
        opening = _one(r for r in refs if r.family == "opportunity_task")
        if resource.pair_key != opening.pair_key:
            raise Refused("N08 mismatched pair")
        p = _one(p for p in self._ranked(state)
                 if isinstance(p.payload, ExternalPairPayload)
                 and p.payload.grant_id == resource.source_key.split(":", 1)[1]
                 and p.payload.opportunity_id == resource.pair_key)
        return _accepted(self.world, state, p, F3.apply_director_external_pair, intervention=True)

    def run(self, program_id, fingerprint, state, node_id=None, *, root_program_id=None, resume_boundary=None):
        root_program_id = root_program_id or program_id
        self.remaining_visits -= 1
        if self.remaining_visits < 0:
            raise ValueError("N08 invocation work budget exceeded")
        dynamic = self.dynamic_programs.get(program_id)
        if dynamic is not None:
            if dynamic.fingerprint != fingerprint:
                raise ValueError("N13 dynamic program fingerprint mismatch")
            from app.services.opportunity_rules import snapshot_digest
            binding = compiler.ProgramBinding(
                dynamic, snapshot_digest(state), state.turn_index, True,
            )
        else:
            binding = compiler.bind_reviewed_program(self.world, state, program_id, fingerprint)
        evaluation = conditions.Evaluation(self.world, state, binding, self.observer_id)
        program = evaluation.program
        key = node_id or program.root
        # A program trigger admits its root once. Descendants re-evaluate
        # stop and branch predicates on actual accepted prior effects, not
        # the now-consumed admission condition. Nested roots admit separately.
        decision = evaluation.decide(key, check_trigger=node_id is None)
        if decision.status in {"no_op", "stopped"}:
            return state, (), ()
        if decision.status not in {"ready", "selected"}:
            raise Refused("N08 trigger/stop/unknown condition blocked")
        node = evaluation.nodes[key]
        refs = {ref.node_id: ref for ref in binding.compiled.dependencies}

        def child(snapshot, child_id):
            # No caller-chosen branch entry point: all edges come from the
            # freshly bound reviewed graph, starting at the root.
            return self.run(program_id, fingerprint, snapshot, child_id,
                            root_program_id=root_program_id,
                            resume_boundary=resume_boundary)

        def guarded_child(snapshot, child_id, kind, child_index=-1):
            try:
                return child(snapshot, child_id)
            except Deferred as pending:
                frame = ContinuationFrame(
                    program_id=program_id, fingerprint=fingerprint,
                    node_id=key, kind=kind, child_id=child_id,
                    child_index=child_index,
                )
                raise _prepend_continuation(pending, frame)

        if isinstance(node, dsl.Effect):
            return self._effect(state, node, refs[key])
        if isinstance(node, dsl.Branch):
            return guarded_child(state, decision.selected_node_id, "branch",
                                 0 if decision.selected_node_id == node.then else 1)
        if isinstance(node, dsl.Nested):
            try:
                return self.run(node.program_id, node.dependency_digest, state,
                                root_program_id=root_program_id,
                                resume_boundary=resume_boundary)
            except Deferred as pending:
                raise _prepend_continuation(pending, ContinuationFrame(
                    program_id=program_id, fingerprint=fingerprint,
                    node_id=key, kind="nested", child_id=node.program_id,
                ))
        if isinstance(node, dsl.Sequence):
            current, ids, trace = state, (), ()
            for index, child_id in enumerate(node.children):
                current, accepted, steps = guarded_child(
                    current, child_id, "sequence", index,
                )
                ids += accepted
                trace += steps
                if len(trace) > 1:
                    raise Refused("N08 shared director slot exceeded")
            return current, ids, trace
        if isinstance(node, dsl.Parallel):
            pair_refs = [refs[k] for k in node.required if k in refs and refs[k].pair_key]
            if pair_refs:
                if len(pair_refs) != 2 or len(node.required) != 2 or node.optional:
                    raise Refused("N08 invalid atomic pair structure")
                return self._pair(state, pair_refs)

            def confirm(legs):
                try:
                    expected = _merge_independent(state, [leg[1] for leg in legs])
                except (ValueError, TypeError, KeyError) as error:
                    raise Refused("N08 parallel observed-write conflict") from error
                # Each leg must be legal on the SAME pre-stage snapshot.
                current, all_ids, trace = state, (), ()
                for child_id, _, ids, step_count in legs:
                    current, actual, steps = child(current, child_id)
                    if actual != ids or len(steps) != step_count:
                        raise Refused("N08 parallel dependency or receipt changed")
                    all_ids += actual
                    trace += steps
                    if len(trace) > 1:
                        raise Refused("N08 shared director slot exceeded")
                if current != expected or len(all_ids) != len(set(all_ids)):
                    raise Refused("N08 parallel combined result disagrees")
                return current, all_ids, trace

            selected = []
            for index, child_id in enumerate(node.required):
                try:
                    candidate, ids, steps = child(state, child_id)
                except Deferred as pending:
                    raise _prepend_continuation(pending, ContinuationFrame(
                        program_id=program_id, fingerprint=fingerprint,
                        node_id=key, kind="parallel", child_id=child_id,
                        child_index=index,
                    ))
                selected.append((child_id, candidate, ids, len(steps)))
            accepted = confirm(selected)
            for index, child_id in enumerate(node.optional):
                try:
                    candidate, ids, steps = child(state, child_id)
                    trial = selected + [(child_id, candidate, ids, len(steps))]
                    merged = confirm(trial)
                except Refused:
                    continue
                selected, accepted = trial, merged
            return accepted
        if isinstance(node, dsl.Repeat):
            stop = evaluation.evaluate(node.stop_when)
            if stop == conditions.T:
                return state, (), ()
            if stop == conditions.U:
                raise Refused("N08 unknown repeat stop")
            resuming = (
                resume_boundary is not None
                and resume_boundary.program_id == program_id
                and resume_boundary.fingerprint == fingerprint
                and resume_boundary.node_id == key
                and resume_boundary.kind == "repeat"
            )
            try:
                changed, ids, trace = child(state, node.child)
            except Deferred as pending:
                raise _prepend_continuation(pending, ContinuationFrame(
                    program_id=program_id, fingerprint=fingerprint,
                    node_id=key, kind="repeat", child_id=node.child,
                ))
            if node.maximum == 1:
                return changed, ids, trace
            rebound = compiler.bind_reviewed_program(self.world, changed, program_id, fingerprint)
            after = conditions.Evaluation(self.world, changed, rebound, self.observer_id)
            stop = after.evaluate(node.stop_when)
            if stop == conditions.T:
                return changed, ids, trace
            if stop == conditions.U:
                raise Refused("N08 unknown repeat stop after effect")
            if resuming:
                raise Deferred(WaitBoundary(root_program_id=root_program_id,
                    program_id=program_id, fingerprint=fingerprint, node_id=key,
                    child_id=node.child, kind="repeat",
                    due_minute=op.clock(changed) + node.interval_minutes,
                    remaining_iterations=resume_boundary.remaining_iterations,
                    trial_iterations=1,
                    continuation=tuple(resume_boundary.continuation)))
            raise Deferred(WaitBoundary(root_program_id=root_program_id,
                program_id=program_id, fingerprint=fingerprint, node_id=key,
                child_id=node.child, kind="repeat",
                due_minute=op.clock(state) + node.interval_minutes,
                remaining_iterations=node.maximum, trial_iterations=1))
        if isinstance(node, dsl.Delay):
            resuming = (
                resume_boundary is not None
                and resume_boundary.program_id == program_id
                and resume_boundary.fingerprint == fingerprint
                and resume_boundary.node_id == key
                and resume_boundary.kind == "delay"
            )
            if resuming:
                try:
                    return child(state, node.child)
                except Deferred as pending:
                    raise _prepend_continuation(pending, ContinuationFrame(
                        program_id=program_id, fingerprint=fingerprint,
                        node_id=key, kind="delay", child_id=node.child,
                    ))
            raise Deferred(WaitBoundary(root_program_id=root_program_id,
                program_id=program_id, fingerprint=fingerprint, node_id=key,
                child_id=node.child, kind="delay", due_minute=op.clock(state) + node.minutes))
        raise Refused("N08 unknown structure")


def _same_stage_receipt(world, state, root, dynamic_compiled=None):
    """Use existing canonical owner occurrences, not a new process ledger.

    Even a freshly rebound root cannot choose a second branch in the same
    revision after any of its reachable reviewed effects has been accepted.
    Long-lived process identity and cross-turn cursors remain N09's owner.
    """
    compiled = {p.program_id: p for p in compiler.compile_world_programs(world)}
    if dynamic_compiled is not None:
        compiled[dynamic_compiled.program_id] = dynamic_compiled
    visited, sources = set(), set()

    def collect(program):
        if program.program_id in visited:
            return
        visited.add(program.program_id)
        sources.update(r.source_key for r in program.dependencies)
        for child_id, _ in program.nested_dependencies:
            collect(compiled[child_id])

    collect(root)
    return any(e.turn_index == state.turn_index and e.event_type == "story_event"
               and e.source_action_id == e.id
               and any(ref.storage_key in sources for ref in e.target_refs)
               for e in state.events)


def _same_stage_receipt_for_subtree(world, state, compiled, program_id, node_id):
    """Recognize only an exact already-fired N05 leaf, never registration.

    Composite nodes must still evaluate their conditions and temporal edges.
    Other owner families retain their own replay guards.
    """
    program = compiled[program_id]
    node = next((row for row in program.normalized()["nodes"]
                 if row["id"] == node_id), None)
    if node is None:
        raise Refused("N10 child subtree references a missing reviewed node")
    if node["kind"] != "effect":
        return False
    ref = next((row for row in program.dependencies if row.node_id == node_id), None)
    if ref is None:
        raise Refused("N10 child effect has no compiled dependency")
    if ref.family != "scheduling" or ref.operation not in {"schedule", "condition_watch"}:
        return False
    key = node["capability"]["definition"]["id"]
    receipt_id = scheduling.occurrence(key, "fire")
    return any(event.id == receipt_id and event.source_action_id == receipt_id
               and event.event_type == "story_event"
               and any(target.storage_key == ref.source_key for target in event.target_refs)
               for event in state.events)


def execute_reviewed_stage(world, state, binding, observer_id, *, director=None):
    """Execute a reviewed root on detached copies, all or nothing.

    Returns no candidate effects on a refusal, including a late sequence
    failure. The caller may not persist a result without the owning turn
    transaction. A stale binding cannot be silently replaced at root entry.
    """
    try:
        compiler.revalidate_binding(world, state, binding)
        dynamic_compiled = binding.compiled if binding.dynamic else None
        if (not binding.dynamic
                and _same_stage_receipt(world, state, binding.compiled, dynamic_compiled)):
            raise Refused("N08 root already has a current-stage owner receipt")
        if director is not None and state.turn_index != director.previous.turn_index + 1:
            raise Refused("N08 director revision mismatch")
        dynamic_programs = ({binding.compiled.program_id: binding.compiled}
                            if binding.dynamic else None)
        engine = _Invocation(
            world.model_copy(deep=True), observer_id, director,
            dynamic_programs=dynamic_programs,
        )
        changed, ids, trace = engine.run(binding.compiled.program_id,
                                  binding.compiled.fingerprint,
                                  state.model_copy(deep=True))
        if (len(ids) > binding.compiled.max_effects
                or len(ids) != len(set(ids))
                or any(event.id in ids for event in state.events)
                or not set(ids).issubset({event.id for event in changed.events})
                or (len(trace) > 1 and not binding.dynamic)
                or (not ids and changed != state)):
            raise Refused("N08 expanded effect budget or replay")
        return CompositionResult("accepted" if ids else "no_op", changed, ids, trace)
    except Deferred as pending:
        return CompositionResult("waiting", state, boundary=pending.boundary)
    except (ValueError, TypeError, KeyError, AttributeError) as error:
        logger.warning(
            "N08 reviewed composition blocked for %s (%s): %s",
            binding.compiled.program_id, type(error).__name__, error,
        )
        return CompositionResult("blocked", state)


def execute_dynamic_recipe(world, state, recipe_binding, observer_id, *, director=None):
    """Compile and execute one N13 recipe through N06, N08 and owning F3 handlers."""
    from app.services import npl_dynamic_recipe as n13
    from app.services.state_transition import StateTransitionService as F3
    try:
        binding = n13.compile_dynamic_program(world, state, recipe_binding)
        action = n13.NplRecipeAction(n13.NplRecipeActionPayload(
            kind="npl_dynamic_recipe",
            recipe_id=recipe_binding.admitted.payload()["recipe_id"],
            structure_digest=recipe_binding.admitted.structure_digest,
        ))
    except (ValueError, TypeError, KeyError, AttributeError):
        return CompositionResult("blocked", state)
    result = execute_reviewed_stage(
        world, state, binding, observer_id, director=director,
    )
    if result.status != "accepted" or not result.receipt_ids:
        return result
    accepted, events = F3.apply_director_dynamic_recipe(
        world, state, result.state, result.receipt_ids,
    )
    if not events:
        return CompositionResult("blocked", state)
    step = DirectorStep(state, accepted, action, events)
    return CompositionResult(
        "accepted", accepted, result.receipt_ids, (step,), stage_keys=result.stage_keys,
    )


def proposal_reserved(proposal, reserved):
    """An activated root owns its authored accept operation, not N05 due/expiry."""
    if not reserved:
        return False
    payload = proposal.payload
    if getattr(payload, "stage", "accept") != "accept":
        return False
    operation = getattr(payload, "operation", None)
    targets = {ref.storage_key for ref in proposal.target_refs}
    return any(key in targets and (operation is None or operation == op_name)
               for key, op_name in reserved)


def execute_activated(world, state, plan, *, director=None):
    """Only the actual coordinator calls this for reviewed activation plans."""
    if plan not in compiler.activation_plans(world) or plan.player_rule is not None:
        return CompositionResult("blocked", state)
    player = op.protagonist(world)
    if player is None:
        return CompositionResult("blocked", state)
    binding = compiler.bind_reviewed_program(world, state, plan.program.program_id,
                                             plan.program.fingerprint)
    return execute_reviewed_stage(world, state, binding, player.id, director=director)


def player_plan_for_rule(world, rule_id):
    matches = [p for p in compiler.activation_plans(world) if p.player_rule == rule_id]
    if len(matches) > 1:
        raise Refused("N08 ambiguous player entry")
    return matches[0] if matches else None


def probe_player_entry(world, state, plan):
    """Detached read-only F2 probe; this does not grant player consent.

    The F8 selection binds the entire reviewed world, target and snapshot.
    F3 still settles the action and the complete composition atomically.
    """
    from app.domain.actions import ActionRequest, ActionProposal, RuleActionPayload
    from app.domain.entities import EntityRef
    from app.services.npl_resource_capabilities import (
        configuration_digest, reviewed_player_transfer,
    )
    from app.services.world_profile import resolve_world_profile

    if plan not in compiler.activation_plans(world) or not plan.player_rule:
        raise Refused("N08 missing reviewed player entry")
    player = op.protagonist(world)
    if player is None:
        raise Refused("N08 player unavailable")
    binding = compiler.bind_reviewed_program(world, state, plan.program.program_id,
                                             plan.program.fingerprint)
    evaluation = conditions.Evaluation(world, state, binding, player.id)
    if (evaluation.decide().status != "ready"
            or evaluation.decide(plan.player_node, check_trigger=False).status != "ready"):
        raise Refused("N08 player entry trigger/stop unavailable")
    package = resolve_world_profile(world.world_bible).rule_package
    rule = package.actions[plan.player_rule]
    kind, identifier = plan.player_target.split(":", 1)
    target = EntityRef(kind=kind, id=identifier)
    actor = EntityRef(kind="character", id=player.id)
    location = EntityRef(kind="location", id=state.current_location_id) if state.current_location_id else None
    request = ActionRequest(action_id="n08-transfer-probe", intent=rule.label,
        actor_ref=actor, target_refs=[target], location_ref=location,
        requested_by="player", expected_turn_index=state.turn_index, rule_version=package.version)
    proposal = ActionProposal(action_id=request.action_id, proposal_id=request.action_id,
        action_kind="player.rule", target_refs=[target], location_ref=location,
        payload=RuleActionPayload(rule_id=plan.player_rule))
    candidate = reviewed_player_transfer(world, state, request, proposal,
        expected_snapshot_digest=op.snapshot_digest(state),
        expected_configuration_digest=configuration_digest(world))
    if candidate.consumed_minutes != rule.minutes:
        raise Refused("N08 transfer time mismatch")
    return candidate


def complete_player_stage(world, before, primary, plan, delta, *, director=None):
    """Complete the one selected player entry using actual F3 outcome evidence.

    Called only in the shared coordinator before dispatch/social or persistence.
    The transfer is the normal time-bearing primary action; the descendants
    use same-revision owner F3. Failure invalidates the ENTIRE candidate turn.
    """
    from app.services.state_transition import RuleActionAcceptance
    from app.services.world_profile import resolve_world_profile

    try:
        candidate = probe_player_entry(world, before, plan)
        state = primary.state
        player = op.protagonist(world)
        rule = resolve_world_profile(world.world_bible).rule_package.actions[plan.player_rule]
        submitted = delta.rule_actions
        if (primary.status != "accepted" or len(submitted) != 1
                or submitted[0].action_id != plan.player_rule
                or submitted[0].target_entity_id != plan.player_target
                or submitted[0].summary != rule.label
                or delta.time_advance_minutes != 0
                or state.turn_index != before.turn_index + 1
                or op.clock(state) != op.clock(before) + candidate.consumed_minutes
                or state.entity_attributes != candidate.state.entity_attributes):
            raise Refused("N08 primary transfer did not match verified F2 settlement")
        receipt = _one(r for r in primary.receipts if isinstance(r, RuleActionAcceptance))
        event = _one(e for e in state.events if e.id == receipt.event_id)
        if (receipt.rule_id != plan.player_rule or receipt.outcome != "success"
                or receipt.proposal_index != 0
                or receipt.proposal_json != submitted[0].model_dump_json()
                or receipt.actor_key != "character:" + player.id
                or receipt.target_keys != (plan.player_target,)
                or event.model_dump_json() != receipt.event_json
                or event.turn_index != state.turn_index
                or event.event_type != "rule_action"
                or event.id in {e.id for e in before.events}):
            raise Refused("N08 missing exact F3 player receipt")
        ast = dsl.ProgramDefinition.model_validate(plan.program.normalized())
        root = next(n for n in ast.nodes if n.id == ast.root)
        remaining = root.children[1:] if isinstance(root, dsl.Sequence) else ()
        engine = _Invocation(world.model_copy(deep=True), player.id, director)
        current, ids, trace = state.model_copy(deep=True), (receipt.event_id,), ()
        for child in remaining:
            current, accepted, steps = engine.run(plan.program.program_id,
                                                  plan.program.fingerprint, current, child)
            ids += accepted
            trace += steps
            if len(trace) > 1:
                raise Refused("N08 shared director slot exceeded")
        if (len(ids) > plan.program.max_effects or len(ids) != len(set(ids))
                or not set(ids).issubset({e.id for e in current.events})
                or set(ids) & {e.id for e in before.events}
                or current.turn_index != state.turn_index or op.clock(current) != op.clock(state)):
            raise Refused("N08 player composition receipt or time mismatch")
        return CompositionResult("accepted", current, ids, trace)
    except (ValueError, TypeError, KeyError, AttributeError):
        return CompositionResult("blocked", before)


def validate_player_entry_delta(world, state, delta, plan=None):
    """Shared F3 entry fence; only the trusted turn coordinator supplies plan."""
    from app.schemas import StateDelta
    from app.services.world_profile import resolve_world_profile

    reserved = {p.player_rule: p for p in compiler.activation_plans(world) if p.player_rule}
    matches = [p for p in delta.rule_actions if p.action_id in reserved]
    if not matches and plan is None:
        return
    if (len(matches) != 1 or len(delta.rule_actions) != 1
            or plan is None or plan != reserved.get(matches[0].action_id)
            or delta != StateDelta(time_advance_minutes=0, rule_actions=delta.rule_actions)):
        raise Refused("N08 reserved transfer requires isolated structured entry")
    rule = resolve_world_profile(world.world_bible).rule_package.actions[plan.player_rule]
    action = matches[0]
    if (action.target_entity_id != plan.player_target or action.summary != rule.label
            or action.location_id != state.current_location_id):
        raise Refused("N08 structured transfer parameters mismatch")
    probe_player_entry(world, state, plan)


def resume_waiting_stage(world, state, instance, observer_id, *, director=None):
    """Resume a pinned N09 cursor and unwind its reviewed composition path.

    Sequence suffixes, nested-program returns, elapsed Delay parents, and
    Repeat parents are resumed from the exact persisted AST path. A required
    Parallel Delay is replayed as one complete detached same-snapshot group;
    unsupported Repeat/complex Parallel continuations remain fail-closed.
    """
    from app.services import npl_program_lifecycle as lifecycle
    from app.schemas import WorldState

    boundary = instance.wait_boundary
    if (instance.status != "active" or boundary is None
            or boundary.root_program_id != instance.program_id):
        raise Refused("N10 process is not a resumable root cursor")

    compiled = {row.program_id: row for row in compiler.compile_world_programs(world)}
    root = compiled.get(instance.program_id)
    owner = compiled.get(boundary.program_id)
    if (root is None or root.fingerprint != instance.program_fingerprint
            or owner is None or owner.fingerprint != boundary.fingerprint):
        raise Refused("N10 root or temporal owner definition is stale")
    lifecycle._validate_pinned_wait_boundary(root, boundary, compiled)
    raw = owner.normalized()
    nodes = {node["id"]: node for node in raw["nodes"]}
    temporal = nodes.get(boundary.node_id)
    child = nodes.get(boundary.child_id)
    if (temporal is None or temporal.get("kind") != boundary.kind
            or child is None or child.get("id") != boundary.child_id):
        raise Refused("N10 temporal cursor no longer matches its reviewed AST")

    root_binding = compiler.bind_reviewed_program(
        world, state, instance.program_id, instance.program_fingerprint,
    )
    compiler.revalidate_binding(world, state, root_binding)
    frames = tuple(boundary.continuation)
    engine = _Invocation(world.model_copy(deep=True), observer_id, director, due_mode=True)

    def stage_key(kind, program_id, node_id, iteration=None):
        if kind == "repeat":
            return f"n10-repeat:{program_id}:{node_id}:{iteration}"
        return f"n10-delay:{program_id}:{node_id}"

    def iteration_for(program_id, node_id):
        prefix = f"n10-repeat:{program_id}:{node_id}:"
        return sum(key.startswith(prefix) for key in instance.completed_stage_keys)

    def bind_eval(program_id, fingerprint, snapshot):
        binding = compiler.bind_reviewed_program(world, snapshot, program_id, fingerprint)
        compiler.revalidate_binding(world, snapshot, binding)
        return conditions.Evaluation(world, snapshot, binding, observer_id)

    def blocked():
        return CompositionResult("blocked", state)

    def checked(result):
        if result.status == "blocked":
            return result
        ids = tuple(result.receipt_ids)
        trace = tuple(result.director_steps)
        changed = result.state
        if (len(ids) > root.max_effects or len(ids) != len(set(ids))
                or any(event.id in ids for event in state.events)
                or not set(ids).issubset({event.id for event in changed.events})
                or len(trace) > 1 or (not ids and changed != state)):
            return blocked()
        return result

    def unwind(changed, ids, trace, frames_to_unwind, keys):
        return checked(_unwind_continuation(
            world, engine, compiled, instance, state, changed, ids, trace,
            frames_to_unwind, keys, observer_id,
        ))

    boundary_iteration = iteration_for(boundary.program_id, boundary.node_id) + 1
    current_stage_key = stage_key(
        boundary.kind, boundary.program_id, boundary.node_id,
        boundary_iteration if boundary.kind == "repeat" else None,
    )
    wait_transition_key = (
        f"n10-repeat-wait:{boundary.program_id}:{boundary.node_id}:{boundary_iteration}"
        if boundary.kind == "repeat" else current_stage_key
    )
    if current_stage_key in instance.completed_stage_keys:
        raise Refused("N10 temporal stage would replay")
    # Re-evaluate every path condition before performing the resumed effect.
    # A changed branch/finished Repeat cancels the old cursor and continues
    # only the still-valid outer composition path.
    for index, frame in enumerate(frames):
        parent = compiled.get(frame.program_id)
        if parent is None or parent.fingerprint != frame.fingerprint:
            raise Refused("N10 continuation parent fingerprint is stale")
        parent_nodes = {node["id"]: node for node in parent.normalized()["nodes"]}
        parent_node = parent_nodes.get(frame.node_id)
        if parent_node is None or parent_node.get("kind") != frame.kind:
            raise Refused("N10 continuation frame no longer matches its AST")
        if frame.kind == "branch":
            decision = bind_eval(frame.program_id, frame.fingerprint, state).decide(
                frame.node_id, check_trigger=False,
            )
            selected = decision.selected_node_id if decision.status in {"ready", "selected"} else None
            if selected != frame.child_id:
                if selected is None:
                    changed, ids, trace = state, (), ()
                else:
                    try:
                        changed, ids, trace = engine.run(
                            frame.program_id, frame.fingerprint, state,
                            frame.node_id, root_program_id=instance.program_id,
                        )
                    except Deferred as pending:
                        new_boundary = replace(
                            pending.boundary,
                            continuation=tuple(frames[:index]) + tuple(pending.boundary.continuation),
                        )
                        return CompositionResult(
                            "waiting", state, boundary=new_boundary,
                            stage_keys=(wait_transition_key,),
                        )
                    except Refused:
                        return blocked()
                keys = [wait_transition_key]
                return unwind(changed, ids, trace, tuple(frames[:index]), keys)
        elif frame.kind == "repeat":
            stop = bind_eval(frame.program_id, frame.fingerprint, state).evaluate(
                parent_node["stop_when"],
            )
            if stop == conditions.U:
                return blocked()
            if stop == conditions.T:
                keys = [wait_transition_key]
                return unwind(state, (), (), tuple(frames[:index]), keys)
        elif frame.kind == "nested":
            nested = compiled.get(frame.child_id)
            if nested is None:
                return blocked()
            nested_root = nested.normalized()["root"]
            decision = bind_eval(frame.child_id, nested.fingerprint, state).decide(
                nested_root, check_trigger=True,
            )
            if decision.status in {"no_op", "stopped"}:
                keys = [wait_transition_key]
                return unwind(state, (), (), tuple(frames[:index]), keys)
            if decision.status not in {"ready", "selected"}:
                return blocked()
        elif frame.kind == "parallel":
            # Earlier Branch/Repeat/Nested ancestors have already been
            # re-evaluated above. Replay the whole required Parallel group
            # from one pre-stage snapshot; never commit a partial leg.
            if boundary.kind != "delay":
                return blocked()
            for parent_frame in frames[index + 1:]:
                if parent_frame.kind != "repeat":
                    continue
                parent_program = compiled.get(parent_frame.program_id)
                if parent_program is None:
                    return blocked()
                parent_nodes = {
                    node["id"]: node for node in parent_program.normalized()["nodes"]
                }
                repeat_node = parent_nodes.get(parent_frame.node_id)
                if repeat_node is None or repeat_node.get("maximum") != 1:
                    # A multi-iteration Repeat would require committing a
                    # partial Parallel group, which N08's atomic contract forbids.
                    return blocked()
            try:
                changed, ids, trace = engine.run(
                    frame.program_id, frame.fingerprint, state,
                    frame.node_id, root_program_id=instance.program_id,
                    resume_boundary=boundary.model_copy(update={"continuation": []}),
                )
            except (Deferred, Refused):
                return blocked()
            return unwind(changed, ids, trace, tuple(frames[:index]), [current_stage_key])

    if boundary.kind == "repeat":
        stop = bind_eval(boundary.program_id, boundary.fingerprint, state).evaluate(
            temporal["stop_when"],
        )
        if stop == conditions.T:
            return unwind(state, (), (), frames, [current_stage_key])
        if stop == conditions.U:
            return blocked()

    if _same_stage_receipt_for_subtree(
        world, state, compiled, boundary.program_id, boundary.child_id,
    ):
        # Every effect in this exact subtree already has an accepted owner
        # receipt. Consume the stale cursor as a no-op instead of retrying a
        # permanently unavailable capability or replaying an old occurrence.
        return unwind(state, (), (), frames, [current_stage_key])

    try:
        changed, ids, trace = engine.run(
            boundary.program_id, boundary.fingerprint,
            state.model_copy(deep=True), boundary.child_id,
            root_program_id=instance.program_id,
        )
    except Deferred as pending:
        temporal_frame = ContinuationFrame(
            program_id=boundary.program_id, fingerprint=boundary.fingerprint,
            node_id=boundary.node_id, kind=boundary.kind,
            child_id=boundary.child_id,
        )
        new_boundary = replace(
            pending.boundary,
            continuation=frames + (temporal_frame,) + tuple(pending.boundary.continuation),
        )
        return CompositionResult(
            "waiting", state, boundary=new_boundary,
            stage_keys=(wait_transition_key,),
        )
    except Refused:
        return blocked()

    if (len(ids) > root.max_effects or len(ids) != len(set(ids))
            or any(event.id in ids for event in state.events)
            or not set(ids).issubset({event.id for event in changed.events})
            or len(trace) > 1 or (not ids and changed != state)):
        return blocked()

    keys = [current_stage_key]
    next_boundary = None
    if boundary.kind == "repeat":
        stop_after = bind_eval(boundary.program_id, boundary.fingerprint, changed).evaluate(
            temporal["stop_when"],
        )
        if stop_after == conditions.U:
            return blocked()
        if stop_after == conditions.F and boundary_iteration < temporal["maximum"]:
            next_boundary = WaitBoundary(
                root_program_id=instance.program_id,
                program_id=boundary.program_id,
                fingerprint=boundary.fingerprint,
                node_id=boundary.node_id,
                child_id=boundary.child_id,
                kind="repeat",
                due_minute=op.clock(changed) + temporal["interval_minutes"],
                remaining_iterations=temporal["maximum"],
                trial_iterations=1,
                continuation=frames,
            )
    if next_boundary is not None:
        # The Repeat owns the continuation until its reviewed maximum or
        # stop predicate completes; do not execute the enclosing Sequence yet.
        return CompositionResult(
            "accepted" if ids else "waiting", changed, ids, trace,
            next_boundary, tuple(keys),
        )
    return unwind(changed, ids, trace, frames, keys)


def _unwind_continuation(
    world, engine, compiled, instance, original_state, current_state,
    receipt_ids, director_steps, frames, stage_keys, observer_id,
):
    """Resume the suffix/parents after one due child, preserving atomic rollback."""
    from dataclasses import replace

    current = current_state
    ids = tuple(receipt_ids)
    trace = tuple(director_steps)
    keys = list(stage_keys)

    for index in range(len(frames) - 1, -1, -1):
        frame = frames[index]
        program = compiled.get(frame.program_id)
        if program is None or program.fingerprint != frame.fingerprint:
            return CompositionResult("blocked", original_state)
        raw = program.normalized()
        nodes = {node["id"]: node for node in raw["nodes"]}
        node = nodes.get(frame.node_id)
        if node is None or node.get("kind") != frame.kind:
            return CompositionResult("blocked", original_state)

        if frame.kind == "sequence":
            children = node["children"]
            if frame.child_index < 0 or frame.child_index >= len(children):
                return CompositionResult("blocked", original_state)
            for child_index in range(frame.child_index + 1, len(children)):
                child_id = children[child_index]
                if _same_stage_receipt_for_subtree(
                    world, current, compiled, frame.program_id, child_id,
                ):
                    # The exact owning effect was already accepted earlier in
                    # this same turn; do not replay it or starve later siblings.
                    continue
                try:
                    changed, accepted, steps = engine.run(
                        frame.program_id, frame.fingerprint, current, child_id,
                        root_program_id=instance.program_id,
                    )
                except Deferred as pending:
                    resumed_frame = ContinuationFrame(
                        program_id=frame.program_id, fingerprint=frame.fingerprint,
                        node_id=frame.node_id, kind="sequence",
                        child_id=child_id, child_index=child_index,
                    )
                    new_boundary = replace(
                        pending.boundary,
                        continuation=tuple(frames[:index]) + (resumed_frame,)
                                     + tuple(pending.boundary.continuation),
                    )
                    return CompositionResult(
                        "accepted" if ids else "waiting", current, ids, trace,
                        new_boundary, tuple(keys),
                    )
                except Refused:
                    return CompositionResult("blocked", original_state)
                current = changed
                ids += tuple(accepted)
                trace += tuple(steps)
                if len(trace) > 1 or len(ids) != len(set(ids)):
                    return CompositionResult("blocked", original_state)
        elif frame.kind == "repeat":
            stop = conditions.Evaluation(
                world, current,
                compiler.bind_reviewed_program(world, current, frame.program_id, frame.fingerprint),
                observer_id,
            ).evaluate(node["stop_when"])
            if stop == conditions.U:
                return CompositionResult("blocked", original_state)
            prefix = f"n10-repeat:{frame.program_id}:{frame.node_id}:"
            iteration = sum(key.startswith(prefix) for key in instance.completed_stage_keys)
            if iteration >= node["maximum"]:
                raise Refused("N10 Repeat cursor exceeds its maximum")
            keys.append(f"n10-repeat:{frame.program_id}:{frame.node_id}:{iteration + 1}")
            if stop == conditions.F and iteration + 1 < node["maximum"]:
                next_boundary = WaitBoundary(
                    root_program_id=instance.program_id,
                    program_id=frame.program_id,
                    fingerprint=frame.fingerprint,
                    node_id=frame.node_id,
                    child_id=frame.child_id,
                    kind="repeat",
                    due_minute=op.clock(current) + node["interval_minutes"],
                    remaining_iterations=node["maximum"],
                    trial_iterations=1,
                    continuation=tuple(frames[:index]),
                )
                return CompositionResult(
                    "accepted" if ids else "waiting", current, ids, trace,
                    next_boundary, tuple(keys),
                )
        elif frame.kind in {"nested", "branch", "delay"}:
            continue
        elif frame.kind == "parallel":
            # Parallel waits are explicitly not resumed until the full
            # same-snapshot continuation replay is available.
            return CompositionResult("blocked", original_state)

    return CompositionResult(
        "accepted" if ids else "no_op", current, ids, trace,
        stage_keys=tuple(keys),
    )
