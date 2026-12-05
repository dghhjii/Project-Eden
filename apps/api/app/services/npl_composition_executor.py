"""N08 detached same-stage composition over existing F2/F3 owners.

Internal engine, not a public execution endpoint or an independent state writer.
No clock advancement or persistent process cursor (N09/N10).
"""
from dataclasses import dataclass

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
from app.services.state_transition import StateTransitionService as F3


class Refused(ValueError):
    """No authorized complete stage; discard the detached invocation."""


@dataclass(frozen=True)
class WaitBoundary:
    """Planning-only game-time boundary; never a persistent cursor or token."""
    program_id: str
    fingerprint: str
    node_id: str
    child_id: str
    kind: str
    due_minute: int
    remaining_iterations: int = 0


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


@dataclass(frozen=True)
class DirectorContext:
    """Internal, post-primary accepted context; no model or client input."""
    previous: object
    patterns: object
    primary_event_ids: frozenset[str]
    delta: object = None
    receipts: object = None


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
    def __init__(self, world, observer_id, director):
        self.world = world
        self.observer_id = observer_id
        self.director = director
        # Bound evaluation work as well as the final effect budget. Parallel
        # rechecks may visit a node more than once; no unbounded expansion.
        self.remaining_visits = dsl.MAX_EXPANSION * 8

    def _ranked(self, state):
        if self.director is None:
            raise Refused("N08 requires accepted director context")
        c = self.director
        return ranked_opportunity_candidates(
            self.world, c.previous, state, c.patterns, c.primary_event_ids,
            delta=c.delta, receipts=c.receipts,
        )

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
            # Do not confuse due/expiry with an authored effect admission.
            p = _match(scheduling.proposals_for(world, state), ref, accept_only=True)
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

    def run(self, program_id, fingerprint, state, node_id=None):
        self.remaining_visits -= 1
        if self.remaining_visits < 0:
            raise ValueError("N08 invocation work budget exceeded")
        binding = compiler.bind_reviewed_program(self.world, state, program_id, fingerprint)
        evaluation = conditions.Evaluation(self.world, state, binding, self.observer_id)
        program = evaluation.program
        key = node_id or program.root
        decision = evaluation.decide(key)
        if decision.status in {"no_op", "stopped"}:
            return state, (), ()
        if decision.status not in {"ready", "selected"}:
            raise Refused("N08 trigger/stop/unknown condition blocked")
        node = evaluation.nodes[key]
        refs = {ref.node_id: ref for ref in binding.compiled.dependencies}

        def child(snapshot, child_id):
            # No caller-chosen branch entry point: all edges come from the
            # freshly bound reviewed graph, starting at the root.
            return self.run(program_id, fingerprint, snapshot, child_id)

        if isinstance(node, dsl.Effect):
            return self._effect(state, node, refs[key])
        if isinstance(node, dsl.Branch):
            return child(state, decision.selected_node_id)
        if isinstance(node, dsl.Nested):
            return self.run(node.program_id, node.dependency_digest, state)
        if isinstance(node, dsl.Sequence):
            current, ids, trace = state, (), ()
            for child_id in node.children:
                current, accepted, steps = child(current, child_id)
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
                # Reexecute through F3 on the growing detached stage; only
                # a matching real accepted result can leave this function.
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
            for child_id in node.required:
                candidate, ids, steps = child(state, child_id)
                selected.append((child_id, candidate, ids, len(steps)))
            accepted = confirm(selected)
            # Optional legs can be omitted if unavailable or conflicting;
            # they never weaken a required leg or the mandatory V5 pair.
            for child_id in node.optional:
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
            changed, ids, trace = child(state, node.child)
            if node.maximum == 1:
                return changed, ids, trace
            rebound = compiler.bind_reviewed_program(self.world, changed, program_id, fingerprint)
            after = conditions.Evaluation(self.world, changed, rebound, self.observer_id)
            stop = after.evaluate(node.stop_when)
            if stop == conditions.T:
                return changed, ids, trace
            if stop == conditions.U:
                raise Refused("N08 unknown repeat stop after effect")
            # The attempted iteration is detached. N09/N10 must supply an
            # accepted process checkpoint before a prefix can be persisted.
            raise Deferred(WaitBoundary(program_id, fingerprint, key, node.child,
                "repeat", op.clock(state) + node.interval_minutes, node.maximum - 1))
        if isinstance(node, dsl.Delay):
            raise Deferred(WaitBoundary(program_id, fingerprint, key, node.child,
                "delay", op.clock(state) + node.minutes))
        raise Refused("N08 unknown structure")


def _same_stage_receipt(world, state, root):
    """Use existing canonical owner occurrences, not a new process ledger.

    Even a freshly rebound root cannot choose a second branch in the same
    revision after any of its reachable reviewed effects has been accepted.
    Long-lived process identity and cross-turn cursors remain N09's owner.
    """
    compiled = {p.program_id: p for p in compiler.compile_world_programs(world)}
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


def execute_reviewed_stage(world, state, binding, observer_id, *, director=None):
    """Execute a reviewed root on detached copies, all or nothing.

    Returns no candidate effects on a refusal, including a late sequence
    failure. The caller may not persist a result without the owning turn
    transaction. A stale binding cannot be silently replaced at root entry.
    """
    try:
        compiler.revalidate_binding(world, state, binding)
        if _same_stage_receipt(world, state, binding.compiled):
            raise Refused("N08 root already has a current-stage owner receipt")
        if director is not None and state.turn_index != director.previous.turn_index + 1:
            raise Refused("N08 director revision mismatch")
        engine = _Invocation(world.model_copy(deep=True), observer_id, director)
        changed, ids, trace = engine.run(binding.compiled.program_id,
                                  binding.compiled.fingerprint,
                                  state.model_copy(deep=True))
        if (len(ids) > binding.compiled.max_effects
                or len(ids) != len(set(ids))
                or any(event.id in ids for event in state.events)
                or not set(ids).issubset({event.id for event in changed.events})
                or len(trace) > 1 or (not ids and changed != state)):
            raise Refused("N08 expanded effect budget or replay")
        return CompositionResult("accepted" if ids else "no_op", changed, ids, trace)
    except Deferred as pending:
        return CompositionResult("waiting", state, boundary=pending.boundary)
    except (ValueError, TypeError, KeyError, AttributeError):
        return CompositionResult("blocked", state)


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
    if plan not in compiler.activation_plans(world):
        return CompositionResult("blocked", state)
    player = op.protagonist(world)
    if player is None:
        return CompositionResult("blocked", state)
    binding = compiler.bind_reviewed_program(world, state, plan.program.program_id,
                                             plan.program.fingerprint)
    return execute_reviewed_stage(world, state, binding, player.id, director=director)
