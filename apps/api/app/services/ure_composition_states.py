"""URE 2.0 U10 composition over the real consumer adapters.

The graph and executor already dispatch to the U07/U08/U09 solvers. This module
adds the piece the U10 contract actually requires at the game level: the stages
must share one WorldState, so a later stage observes what an earlier stage
changed, and a shared resource cannot be double-spent.

Design (docs/URE_2_ARCHITECTURE.md U10):
- each stage settles against the *current* candidate, not the original snapshot,
  except that all members of one parallel group share the pre-group snapshot
- a stage that produces no write is not an error, but a stage that fails stops
  the composition and the caller keeps the last committed candidate
- the accumulated clock is checked once per stage instance

ADR-URE2-015 adds two things this module must get right:

1. Every reviewed solver is a composition node, including U05 contest and U06
   progress. Those bind to a reviewed ``WorldDefinition``, so ``compose_states``
   takes it explicitly and refuses to run such a recipe without it. Silently
   skipping the stage would report a success that never happened.
2. A failure policy distinguishes a lawful business refusal from a violated
   contract. ``CompositionContractError`` always aborts; a plain refusal may be
   kept as a partial result under ``completed_groups``. Forged writes, merge
   conflicts, overdraws and out-of-bounds writes are fatal under both policies.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from app.schemas import WorldState
from app.services.ure_composition import CompositionContractError, RecipeGraph
from app.services.ure_composition_runtime import CompositionResult


# A composition error is fatal - never a lawful partial outcome - when its text
# names a structural or conservation violation rather than a business refusal.
# The classification is explicit so a checkpoint conflict cannot be mistaken for
# a resource shortage, and so a new fatal check is added in one place only.
FATAL_MARKERS = (
    "undeclared keys", "write conflict", "cannot merge", "checkpoint conflict",
    "overdrew", "insufficient", "outside reviewed bounds", "exceeds available",
    "evolution interval", "evolution carry", "evolution rate", "shared interval",
)

FailurePolicy = Literal["atomic", "completed_groups"]
# A chunk may settle at most this many stage instances and this many audited
# (check/contest) instances; both are hard per-turn ceilings.
MAX_STAGE_INSTANCES = 32
MAX_AUDITED_NODES = 8
AUDITED_OPERATIONS = ("check", "contest")


@dataclass(frozen=True)
class ComposedState:
    """Final candidate plus the exact per-stage state lineage.

    ADR-URE2-015 section 4: a recipe still produces exactly one candidate for the
    single F3 commit. ``completed_groups`` means "keep the last lawfully finished
    group", never "write after every node". A refused or forged stage never
    yields a partial candidate under either policy.

    ADR-CODEX-05 adds:
    - ``receipts``: one typed ``NodeReceipt`` per executed instance, in canonical
      order; used for the audit bundle and never for authority.
    - ``family_observations``: per-node accepted fact mapping a branch can read
      (``minutes``/``writes``/``grade``/``outcome``).
    - ``cursor``/``status``/``pending_decision``: resumable chunk state. A paused
      chunk keeps only its own completed instances in the cursor; a completed
      graph reports ``completed`` so an accidental resume is refused.
    """

    candidate_state: WorldState
    result: CompositionResult
    lineage: tuple[tuple[str, str], ...]        # (node_id, write witness summary)
    failure_policy: FailurePolicy = "atomic"
    stopped: bool = False
    stop_reason: str = ""
    skipped: tuple[str, ...] = ()
    branch_decisions: tuple[tuple[str, bool], ...] = ()
    receipts: tuple = ()
    family_observations: tuple = ()
    cursor: tuple[str, ...] = ()
    status: str = "completed"
    pending_decision: str | None = None
    node_windows: tuple[tuple[str, int, int], ...] = ()

    @property
    def partial(self):
        """True only when some groups finished and the recipe then stopped."""
        return self.stopped and bool(self.lineage)

    @property
    def paused(self):
        return self.status == "paused"

    @property
    def completed(self):
        return self.status == "completed" and not self.stopped


@dataclass(frozen=True)
class ResumeState:
    """Per-activity resume cursor supplied by the protected checkpoint document.

    ``completed`` holds canonical ``"<node_id>#<instance>"`` keys that must not be
    replayed. ``decisions``/``skipped`` carry already accepted branch facts so a
    resumed chunk does not re-run a side that was already chosen. ``continuation``
    maps node id to how many instances of that node already settled, so a paused
    repeat resumes at the right iteration instead of from zero.
    """

    completed: frozenset[str] = frozenset()
    decisions: tuple[tuple[str, bool], ...] = ()
    skipped: tuple[str, ...] = ()
    continuation: tuple[tuple[str, int], ...] = ()
    executed_minutes: int = 0
    completed_instances: int = 0
    audited_instances: int = 0
    windows: tuple[tuple[str, int, int], ...] = ()
    turn_index: int | None = None


def _production_minutes(settled, plan):
    """The accepted interval of a production settlement, from its receipts."""
    total = 0
    for receipt in settled.batches:
        total += getattr(receipt, "minutes", None) or plan.minutes_per_batch
    return total if total else plan.minutes_per_batch


def _writable_view(state):
    """A candidate that owns only the surfaces a composition node may write.

    Every reviewed node settles into ``entity_attributes`` (and, for the U06/U09
    families, an immutable JSON checkpoint string). Deep-copying the *whole*
    world state per node would also copy the growing accepted-event/memory
    history, which no composition node can write, so a long save would pay for it
    32 times per turn.

    The returned view therefore shares every non-writable surface with ``state``
    and owns a fresh ``entity_attributes`` table. The guard below proves that the
    shared surfaces were not mutated in place, so the shared-fields shortcut can
    never hide a write that the previous full copy would have caught.
    """
    view = state.model_copy(deep=False)
    view.entity_attributes = {
        owner: dict(values) for owner, values in state.entity_attributes.items()
    }
    return view


class _SharedSurfaceGuard:
    """Detect an in-place mutation of any shared, non-writable state surface."""

    __slots__ = ("_baseline", "_fingerprint")

    WRITABLE = frozenset({"entity_attributes", "ure_progress_checkpoints_json",
                          "ure_evolution_checkpoints_json",
                          "ure_composition_checkpoints_json", "schema_version"})

    def __init__(self, state):
        self._baseline = state
        self._fingerprint = self._snapshot(state)

    def _snapshot(self, state):
        marks = {}
        for field in type(state).model_fields:
            if field in self.WRITABLE:
                continue
            value = getattr(state, field)
            if isinstance(value, list):
                marks[field] = (len(value), tuple(id(item) for item in value))
            elif isinstance(value, dict):
                marks[field] = (len(value), tuple(sorted(value)))
            else:
                marks[field] = (value,)
        return marks

    def verify(self, candidate):
        for field, mark in self._snapshot(candidate).items():
            if mark != self._fingerprint[field]:
                raise CompositionContractError(
                    f"composition candidate mutated shared non-writable field {field}")
        # The untouched fields must still be the very same objects the baseline
        # holds, so nothing can be silently aliased into the committed state.
        for field in self._fingerprint:
            if field in self.WRITABLE:
                continue
            if getattr(candidate, field) is not getattr(self._baseline, field):
                raise CompositionContractError(
                    f"composition candidate replaced shared field {field}")
        return candidate


def _stage_apply(state, node, request, *, world=None, interval_start_minute=None,
                 scope=None, review_receipt=None):
    """Apply one reviewed stage to the current candidate.

    Returns ``(new_state, write_summary, accepted_minutes, family_meta)`` or raises
    when the stage refuses. ``accepted_minutes`` is the interval the solver actually
    settled, which is the only thing a conditional branch may read.
    ``family_meta`` is a compact mapping with the family name and any typed family
    commitment/grade/outcome the solver produced; it is evidence, not authority.

    ``world`` is required only by the U05/U06 stages, which need the reviewed
    ``WorldDefinition``; production/allocation/evolution are pure over the state.

    ``interval_start_minute`` is the authoritative absolute game minute this node
    instance begins at. It is supplied by the F3 recomputation path only, so an
    evolution node continues the persisted U09 carry instead of integrating from
    zero; a detached solver test passes ``None`` and keeps the stateless shape.
    """
    if node.operation == "production":
        from app.services.ure_production_adapter import (
            ProductionPlan, settle_production, project_multi_production,
        )
        plan, identity, batches = request
        probe, settled = settle_production(plan, _inventory(state, plan, identity.actor_key),
                                           batches=batches, identity=identity)
        if probe.status != "ready" or settled is None or settled.outcome == "blocked":
            raise ValueError(f"production stage refused: {probe.status}")
        guard = _SharedSurfaceGuard(state)
        candidate = _writable_view(state)
        actor = identity.actor_key
        bucket = candidate.entity_attributes.setdefault(actor, {})
        if plan.multi is not None:
            project_multi_production(plan, bucket, settled)
        else:
            for receipt in settled.batches:
                for output in receipt.outputs:
                    if output.key.startswith(plan.output_key):
                        bucket[plan.output_key] = (bucket.get(plan.output_key, 0)
                                                   + output.amount.mantissa)
                for debit in receipt.inputs:
                    if debit.key == plan.input_key:
                        bucket[plan.input_key] = (bucket.get(plan.input_key, 0)
                                                  - debit.consumed.mantissa)
        return (guard.verify(candidate), f"production:{settled.outcome}", _production_minutes(
            settled, plan), {"family": "production", "outcome": settled.outcome})

    if node.operation == "allocation":
        from app.services.ure_allocation_consumer import settle_allocation
        request_value, holder = request
        settlement = settle_allocation(None, state, request_value,
                                       attribute=request_value.resource_key)
        granted = sum(s.granted_ticks for s in settlement.result.shares)
        if granted <= 0:
            raise ValueError("allocation stage produced no grant")
        guard = _SharedSurfaceGuard(state)
        candidate = _writable_view(state)
        # The reviewed settlement already computed every claimant's grant; adopt
        # its per-entity attributes (a bounded table) and share the rest.
        candidate.entity_attributes = {
            key: dict(values)
            for key, values in settlement.candidate_state.entity_attributes.items()
        }
        bucket = candidate.entity_attributes.setdefault(holder, {})
        bucket[request_value.resource_key] = (bucket.get(request_value.resource_key, 0)
                                              - granted)
        if bucket[request_value.resource_key] < 0:
            raise ValueError("allocation stage overdrew the holder")
        # A transfer of existing stock costs no time by contract.
        return (guard.verify(candidate), f"allocation:{granted}", 0,
                {"family": "allocation", "outcome": "granted"})

    if node.operation == "evolution":
        from app.services.ure_evolution_checkpoint import apply_chunk
        from app.services.ure_evolution_consumer import settle_evolution
        request_value, owner, attribute = request
        # Rebind the request to the live value so a repeated stage integrates
        # from what the previous iteration produced.
        live = state.entity_attributes.get(owner, {}).get(attribute)
        if type(live) is not int:
            raise ValueError("evolution stage owner has no live attribute")
        rebound = type(request_value)(
            request_value.activity_key,
            type(request_value.current)(live, request_value.current.scale,
                                        request_value.current.unit),
            request_value.lower, request_value.upper, request_value.rate_per_minute,
            request_value.direction, request_value.requested_minutes,
            request_value.carry, request_value.carry_scale,
            request_value.formula_version)
        if interval_start_minute is None:
            settlement = settle_evolution(None, state, rebound,
                                          owner=owner, attribute=attribute)
            return (settlement.candidate_state,
                    f"evolution:{settlement.writes and 'changed' or 'noop'}",
                    int(settlement.minutes),
                    {"family": "evolution",
                     "outcome": "changed" if settlement.writes else "noop"})
        # The authoritative interval path. A shared-interval node is settled at the
        # absolute minute it occupies inside its parent's window, so a second
        # evolution of the same owner|attribute over an already integrated minute
        # is refused by the single-interval identity rather than credited twice.
        candidate, interval = apply_chunk(
            state, owner, attribute, rebound, settle=settle_evolution,
            interval_start_minute=interval_start_minute)
        return (candidate,
                f"evolution:{interval.after != interval.before or 'noop'}",
                int(interval.minutes),
                {"family": "evolution",
                 "outcome": "changed" if interval.after != interval.before else "noop"})

    if node.operation in ("contest", "progress", "check"):
        if world is None:
            # A recipe that declares a U04/U05/U06 stage cannot be executed from a
            # bare WorldState: those solvers bind to reviewed definitions, and
            # silently skipping the stage would report a success that never ran.
            raise CompositionContractError(
                f"{node.operation} stage requires the reviewed world definition")
        from app.services.ure_composition_adapters import (
            settle_check_stage, settle_contest_stage, settle_progress_stage,
        )
        settle = {"contest": settle_contest_stage, "progress": settle_progress_stage,
                  "check": settle_check_stage}[node.operation]
        if node.operation == "contest":
            outcome = settle(world, state, request, scope=scope,
                             review_receipt=review_receipt)
        else:
            outcome = settle(world, state, request, scope=scope)
        if len(outcome) == 4:
            candidate, writes, minutes, family_meta = outcome
        else:
            candidate, writes, minutes = outcome
            family_meta = {"family": node.operation}
        return candidate, f"{node.operation}:{len(writes)}:{minutes}", int(minutes), family_meta

    raise ValueError(f"unsupported composition operation: {node.operation}")


def _inventory(state, plan, owner):
    """Inventory for the reviewed producer only.

    ADR-URE2-014 P1-02: scanning every entity for the first matching attribute
    could credit one actor's stock to another. The producer must be explicit.
    """
    if type(owner) is not str or not owner.strip():
        raise ValueError("production inventory owner required")
    if owner not in state.entity_attributes:
        raise ValueError("production inventory owner has no attributes")
    bucket = state.entity_attributes[owner]
    values = {}
    for key in plan.world_keys():
        if key not in bucket:
            raise ValueError(f"production inventory missing {key} on {owner}")
        values[key] = bucket[key]
    return values


def _instance_request(node, request, state, instance, activity_id):
    """Bind each repeated U04/U06/U07 settlement to its actual accepted instance.

    Only the private resumable v2 consumer supplies an activity identity.
    Legacy and detached callers retain their existing request contracts.
    """
    if activity_id is None or type(request) is not tuple or len(request) != 3:
        return request
    from hashlib import sha256
    import json
    from dataclasses import replace

    material = json.dumps(
        ["eden/ure2/u10-instance-v1", activity_id, node.node_id, instance],
        ensure_ascii=True, separators=(",", ":"))
    identity = "u10:" + sha256(material.encode("ascii")).hexdigest()
    if node.operation == "production":
        from app.services.ure_math import ReplayIdentity
        from app.services.ure_production_adapter import ProductionPlan
        plan, old_identity, batches = request
        if type(plan) is not ProductionPlan or type(old_identity) is not ReplayIdentity:
            return request
        inventory = _inventory(state, plan, old_identity.actor_key)
        snapshot = json.dumps(
            [old_identity.world_id, inventory], ensure_ascii=True,
            sort_keys=True, separators=(",", ":"))
        return (plan, replace(old_identity, attempt_id=identity,
                              snapshot_digest=sha256(snapshot.encode("ascii")).hexdigest()),
                batches)
    if node.operation in ("check", "progress"):
        from app.domain.actions import ActionRequest, ActionProposal
        action, proposal, context = request
        if type(action) is ActionRequest and type(proposal) is ActionProposal:
            if node.operation == "progress":
                # The project/checkpoint identity remains the reviewed rule ID.
                # Only the attempt changes: a fresh activity or a new instance
                # may advance the same project, but replay of one instance has
                # exactly the same attempt ID and must still be refused by U06.
                # Unlike a check tuple, the third progress element is the scope.
                return (action.model_copy(update={"action_id": identity}),
                        proposal.model_copy(update={"action_id": identity}),
                        context)
            return action, proposal, identity
    return request


def _resumable_parallel_independent(nodes, requests, branch_sources, shared_sources):
    """Prove a safe cross-turn barrier for independent pure solver peers.

    Production, allocation and evolution have explicit, bounded mechanical
    read/write footprints. Disjoint reviewed attributes permit a synchronized
    wave commit without making a sibling's previous effects part of a peer's
    inputs. Elapsed peers must declare the same interval length; the actual
    settled frontier is checked before accepting a pause. General check,
    contest and progress peers can read broader context and remain indivisible,
    as do branch sources and shared-window sources/children.
    """
    from app.services.ure_allocation import AllocationRequest
    from app.services.ure_evolution import EvolutionRequest
    from app.services.ure_math import ReplayIdentity
    from app.services.ure_production_adapter import ProductionPlan

    if len(nodes) < 2 or len({node.minutes for node in nodes
                              if node.time_mode == "elapsed"}) > 1:
        return False
    claimed = set()
    for node in nodes:
        if (node.time_mode == "shared_interval"
                or node.node_id in branch_sources or node.node_id in shared_sources):
            return False
        request = requests.get(node.node_id)
        if type(request) is not tuple:
            return False
        if node.operation == "evolution":
            if (len(request) != 3 or type(request[0]) is not EvolutionRequest
                    or type(request[1]) is not str or type(request[2]) is not str
                    or node.time_mode != "elapsed"
                    or request[0].requested_minutes != node.minutes):
                return False
            keys = {request[2]}
        elif node.operation == "production":
            if (len(request) != 3 or type(request[0]) is not ProductionPlan
                    or type(request[1]) is not ReplayIdentity
                    or type(request[2]) is not int or request[2] < 1
                    or node.time_mode != "elapsed"
                    or request[0].minutes_per_batch * request[2] != node.minutes):
                return False
            keys = set(request[0].world_keys())
        elif node.operation == "allocation":
            if (len(request) != 2 or type(request[0]) is not AllocationRequest
                    or type(request[1]) is not str or node.time_mode != "instant"):
                return False
            keys = {request[0].resource_key}
        else:
            return False
        if set(node.writes.keys) != keys or claimed & keys:
            return False
        claimed.update(keys)
    return True


def compose_states(graph, initial, requests, *, failure_policy="atomic",
                   world=None, branches=(), checkpoint_scope=None,
                   interval_start_minute=None, resume=None, budget_minutes=None,
                   allow_chunking=None, turn_index=None, activity_id=None, rule_ids=None,
                   review_receipt=None, composition_event_id=None):
    """Execute a recipe over one shared WorldState and return one candidate.

    Exception text and forged writes are always fatal. Under ``atomic`` any
    refused stage discards the whole recipe; under ``completed_groups`` the state
    reached at the end of the last fully completed group is kept, and the result
    reports that it is partial.

    ``branches`` adds conditional successors. A branch decides only from an
    already accepted stage outcome; a successor it does not select - and every
    node downstream of that one - does not run and consumes no time. Skipped
    nodes are reported rather than silently dropped.

    ``interval_start_minute`` is the authoritative absolute game minute at which
    the recipe starts. When supplied, every evolution node is bound to its own
    absolute game interval (parent offset plus its per-iteration offset) so the
    U09 carry continues across turns. When it is absent the caller is a detached
    solver test with no clock, and evolution keeps its stateless integration.

    ``resume`` is an optional :class:`ResumeState` describing instances that were
    already accepted in earlier chunks. A completed instance is not replayed; a
    paused repeat resumes at its recorded offset. ``budget_minutes`` is the
    authoritative per-turn game-minute budget. A chunk that cannot finish every
    remaining instance inside it stops early and reports ``status="paused"`` with
    the exact cursor, instead of computing more effect than it bills. An
    indivisible stage whose remaining duration would exceed the budget waits
    *before* any draw/debit, so nothing is settled and clipped.
    """
    if failure_policy not in ("atomic", "completed_groups"):
        raise ValueError("unsupported composition failure policy")
    if type(graph) is not RecipeGraph:
        raise ValueError("validated composition graph required")
    if type(initial) is not WorldState:
        raise ValueError("authoritative composition state required")
    if resume is None:
        resume = ResumeState()
    elif type(resume) is not ResumeState:
        raise ValueError("typed resume state required")
    if budget_minutes is not None and (type(budget_minutes) is not int or budget_minutes < 0):
        raise ValueError("invalid composition minute budget")
    if (interval_start_minute is not None
            and (type(interval_start_minute) is not int or interval_start_minute < 0)):
        raise ValueError("invalid authoritative composition clock")
    branches = tuple(branches)
    if branches:
        from app.services.ure_composition_branch import validate_branches
        validate_branches(graph, branches)
        # A branch-controlled node must not settle before its source does. Order
        # it explicitly after that source, without claiming the source already
        # gates it (validate_branches rejects that case as undecidable).
        extra = []
        for plan in branches:
            source = plan.condition.source_node_id
            for successor in plan.when_true + plan.when_false:
                if (source, successor) not in graph.edges:
                    extra.append((source, successor))
        if extra:
            graph = RecipeGraph(
                graph.version, graph.recipe_id, graph.nodes,
                graph.edges + tuple(extra), graph.max_total_minutes)
    if (any(n.time_mode == "shared_interval" for n in graph.nodes)
            and interval_start_minute is None):
        raise CompositionContractError(
            "shared interval composition requires an authoritative absolute clock")
    needs_world = any(n.operation in ("contest", "progress", "check") for n in graph.nodes)
    if needs_world and world is None:
        raise CompositionContractError(
            "this recipe has a contest/progress/check stage and requires the "
            "reviewed world definition")
    expected = {n.node_id for n in graph.nodes}
    if set(requests) != expected:
        raise ValueError("composition request mismatch")

    by_id = {n.node_id: n for n in graph.nodes}
    direct_deps = {n.node_id: set() for n in graph.nodes}
    downstream = {n.node_id: set() for n in graph.nodes}
    for source, target in graph.edges:
        direct_deps[target].add(source)
        downstream[source].add(target)
    group_index = {node_id: index for index, members in enumerate(graph.parallel_groups(branches))
                   for node_id in members}
    rule_ids = dict(rule_ids or {})
    current = initial
    lineage = []
    skipped = list(resume.skipped)
    decisions = list(resume.decisions)
    accepted = {}
    receipts = []
    observations = {}
    completed = set(resume.completed)
    continuation = dict(resume.continuation)
    # Cursor history is cumulative; clock and work ceilings are per chunk.
    # Never bill an earlier turn again or use its work count as this turn's.
    executed_minutes = 0
    completed_instances = 0
    audited_instances = 0
    if type(resume.executed_minutes) is not int or not 0 <= resume.executed_minutes <= graph.max_total_minutes:
        raise CompositionContractError("invalid cumulative composition elapsed")
    if (len(continuation) != len(resume.continuation)
            or any(nid not in by_id or type(count) is not int
                   or not 0 <= count <= by_id[nid].repeat
                   for nid, count in continuation.items())):
        raise CompositionContractError("invalid composition continuation")
    if completed != {f"{nid}#{index}" for nid, count in continuation.items()
                     for index in range(count)}:
        raise CompositionContractError("composition cursor does not match continuation")
    branch_by_id = {plan.branch_id: plan for plan in branches}
    decision_ids = [branch_id for branch_id, _choice in resume.decisions]
    if (len(decision_ids) != len(set(decision_ids))
            or any(branch_id not in branch_by_id or type(choice) is not bool
                   for branch_id, choice in resume.decisions)):
        raise CompositionContractError("invalid resumed composition branch decisions")
    skip_roots = set()
    for branch_id, choice in resume.decisions:
        plan = branch_by_id[branch_id]
        source_id = plan.condition.source_node_id
        if continuation.get(source_id, 0) != by_id[source_id].repeat:
            raise CompositionContractError(
                "resumed branch decision has an incomplete source cursor")
        skip_roots.update(plan.when_false if choice else plan.when_true)
    expected_skipped = set(skip_roots)
    changed = True
    while changed:
        changed = False
        for node_id in by_id:
            if node_id not in expected_skipped and any(
                    dep in expected_skipped for dep in direct_deps[node_id]):
                expected_skipped.add(node_id)
                changed = True
    resumed_skipped = set(resume.skipped)
    if (len(resumed_skipped) != len(resume.skipped)
            or not skip_roots.issubset(resumed_skipped)
            or not resumed_skipped.issubset(expected_skipped)
            or any(continuation.get(node_id, 0) for node_id in expected_skipped)):
        raise CompositionContractError(
            "resumed composition skipped set disagrees with its branch decisions")
    for node_id, count in continuation.items():
        if count and any(continuation.get(dep, 0) != by_id[dep].repeat
                         for dep in direct_deps[node_id]):
            raise CompositionContractError(
                "resumed composition cursor contains a node before its dependencies")
    for plan in branches:
        source_id = plan.condition.source_node_id
        if (continuation.get(source_id, 0) == by_id[source_id].repeat
                and plan.branch_id not in decision_ids
                and source_id not in expected_skipped):
            raise CompositionContractError(
                "resumed composition cursor lacks an accepted branch decision")
    branch_sources = {plan.condition.source_node_id for plan in branches}
    shared_nodes = {node.node_id for node in graph.nodes
                    if node.time_mode == "shared_interval"}
    shared_sources = {node.interval_source_node_id for node in graph.nodes
                      if node.time_mode == "shared_interval"}
    for node_id in branch_sources | shared_nodes | shared_sources:
        count = continuation.get(node_id, 0)
        if 0 < count < by_id[node_id].repeat:
            raise CompositionContractError(
                "resumed composition cursor splits an indivisible branch/interval node")
    unfinished_frontier = False
    partial_parallel_frontiers = []
    for group in graph.parallel_groups(branches):
        active = [node_id for node_id in group if node_id not in expected_skipped]
        if unfinished_frontier and any(continuation.get(nid, 0) for nid in active):
            raise CompositionContractError(
                "resumed composition cursor jumps past an unfinished group")
        if any(continuation.get(nid, 0) < by_id[nid].repeat for nid in active):
            unfinished_frontier = True
        if len(active) > 1:
            counts = [continuation.get(node_id, 0) for node_id in active]
            if any(counts) and not all(
                    count == by_id[node_id].repeat
                    for node_id, count in zip(active, counts)):
                if (interval_start_minute is None
                        or not _resumable_parallel_independent(
                            [by_id[nid] for nid in active], requests,
                            branch_sources, shared_sources)):
                    raise CompositionContractError(
                        "resumed composition cursor splits an indivisible parallel group")
                # A wave commits every still-active peer, never a subset.
                wave = max(counts)
                if any(count != min(wave, by_id[nid].repeat)
                       for nid, count in zip(active, counts)):
                    raise CompositionContractError(
                        "resumed parallel evolution cursor is not at a wave barrier")
                partial_parallel_frontiers.append(tuple(active))
    node_windows = {}
    for node_id, start_minute, end_minute in resume.windows:
        node = by_id.get(node_id)
        if (node is None or node.time_mode not in ("elapsed", "shared_interval")
                or type(start_minute) is not int or start_minute < 0
                or type(end_minute) is not int or end_minute < start_minute
                or end_minute - start_minute > node.minutes * node.repeat
                or (interval_start_minute is not None
                    and end_minute > interval_start_minute)
                or continuation.get(node_id, 0) == 0
                or node_id in node_windows):
            raise CompositionContractError("invalid resumed composition interval window")
        node_windows[node_id] = (start_minute, end_minute)
    for node in graph.nodes:
        if node.time_mode == "shared_interval" and node.node_id in node_windows:
            parent_window = node_windows.get(node.interval_source_node_id)
            child_window = node_windows[node.node_id]
            if (parent_window is None or child_window[0] < parent_window[0]
                    or child_window[1] > parent_window[1]):
                raise CompositionContractError(
                    "resumed shared interval window exceeds its source window")
    for group in partial_parallel_frontiers:
        elapsed_peers = [nid for nid in group if by_id[nid].time_mode == "elapsed"]
        if any(continuation.get(nid, 0) and nid not in node_windows
               for nid in elapsed_peers):
            raise CompositionContractError(
                "resumed parallel cursor lacks its accepted windows")
        frontier = max((node_windows[nid][1] for nid in elapsed_peers
                        if nid in node_windows), default=None)
        if any(node_windows[nid][1] != frontier for nid in elapsed_peers
               if continuation.get(nid, 0) < by_id[nid].repeat):
            raise CompositionContractError(
                "resumed parallel windows disagree at the wave barrier")
    resume_node_windows = dict(node_windows)
    for node in graph.nodes:
        if node.time_mode == "shared_interval":
            source_id = node.interval_source_node_id
            source = by_id[source_id]
            if (continuation.get(source_id, 0) >= source.repeat
                    and continuation.get(node.node_id, 0) < node.repeat
                    and node.node_id not in expected_skipped):
                if (resume.turn_index is not None
                        and resume.turn_index != initial.turn_index):
                    raise CompositionContractError(
                        "shared interval child must resume on the immediately following turn")
                source_window = node_windows.get(source_id)
                if source_window is None:
                    raise CompositionContractError(
                        "shared interval source window is missing from the resume checkpoint")
                if source_window[1] != interval_start_minute:
                    raise CompositionContractError(
                        "shared interval child can resume only at its source-window boundary")
    pending = [p for p in branches
               if p.branch_id not in decision_ids
               and p.condition.source_node_id not in expected_skipped]
    stopped = False
    paused = False
    reason = ""
    pending_decision = None
    remaining_total = graph.max_total_minutes - resume.executed_minutes
    budget = remaining_total if budget_minutes is None else min(
        budget_minutes, remaining_total)
    # Chunking is only lawful when the caller supplied an explicit per-turn
    # budget it can resume under *and* the recipe is resumable. A non-resumable
    # (legacy v1) recipe keeps its hard atomic contract: a chunk that would
    # exceed the authoritative budget is a refusal, never a silent partial
    # cursor the caller cannot resume.
    if allow_chunking is None:
        chunking = budget_minutes is not None
    else:
        if type(allow_chunking) is not bool:
            raise ValueError("invalid composition chunking policy")
        chunking = allow_chunking and budget_minutes is not None

    for group in graph.parallel_groups(branches):
        # Resolve every branch whose source has already been accepted, *before*
        # this group runs. A successor in the same group would otherwise have
        # settled before its condition was even evaluated.
        if pending:
            from app.services.ure_composition_branch import resolve_branch
            ready = tuple(p for p in pending if p.condition.source_node_id in accepted)
            if ready:
                run, skip, decided = resolve_branch(ready, accepted)
                skipped.extend(item for item in skip if item not in skipped)
                decisions.extend(decided)
                pending = [p for p in pending if p not in ready]

        # Close the skip set transitively: a node the branch did not select, or
        # whose dependency was skipped, cannot run.
        changed = True
        while changed:
            changed = False
            for node_id in by_id:
                if node_id in skipped:
                    continue
                if any(dep in skipped for dep in direct_deps[node_id]):
                    skipped.append(node_id)
                    changed = True

        pending = [p for p in pending if p.condition.source_node_id not in skipped]
        live = tuple(nid for nid in group if nid not in skipped
                     and continuation.get(nid, 0) < by_id[nid].repeat)
        if not live:
            continue
        active_group = tuple(nid for nid in group if nid not in skipped)
        resumable_parallel = (interval_start_minute is not None
                              and _resumable_parallel_independent(
                                  [by_id[nid] for nid in active_group], requests,
                                  branch_sources, shared_sources))
        group = live
        group_snapshot = current
        group_minutes = {}
        group_instances = {}
        group_meta = {}
        group_keys = {}
        executed_before = executed_minutes
        # Instances already settled for this node in earlier chunks (resume).
        already = {nid: continuation.get(nid, 0) for nid in group}

        def _instance_start(node, within_node_offset):
            """Absolute game minute of one node instance, or None without a clock.

            ``within_node_offset`` is the time already accepted by earlier
            repetitions of *this* node, never the recipe total.
            """
            if interval_start_minute is None:
                return None
            if node.time_mode == "instant":
                # An instant stage costs no time, so it books no interval
                # identity at all; there is nothing to charge or continue.
                return None
            if node.time_mode == "shared_interval":
                window = node_windows.get(node.interval_source_node_id)
                if window is None:
                    raise CompositionContractError(
                        "shared interval source has no accepted interval window")
                return window[0] + within_node_offset
            return interval_start_minute + executed_before + within_node_offset

        def _run_one(node_id, node, base, instance, offset):
            """Settle exactly one instance and return its detached result."""
            start = _instance_start(node, offset)
            effective_scope = checkpoint_scope
            if effective_scope is None and type(requests[node_id]) is tuple \
                    and len(requests[node_id]) == 3 and node.operation == "progress":
                # The U06 request embeds its own prepared save scope. A standalone
                # progress test that supplies only the request still has a real scope.
                effective_scope = requests[node_id][2]
            instance_request = _instance_request(
                node, requests[node_id], base, instance, activity_id)
            inner, witness, minutes, meta = _stage_apply(
                base, node, instance_request, world=world,
                interval_start_minute=start, scope=effective_scope,
                review_receipt=review_receipt)
            if type(minutes) is not int or minutes < 0:
                raise CompositionContractError(
                    f"composition node {node_id} reported an invalid interval")
            # The ceiling is the node's declared duration, or the reviewed
            # interval the family itself derived from its bound rule (U04/U05/U06
            # own their duration). A caller can never raise it: the adapter value
            # comes from the reviewed definition, not from this request.
            ceiling = max(node.minutes, int(meta.get("authorized_minutes") or 0))
            if minutes > ceiling:
                raise CompositionContractError(
                    f"composition node {node_id} used an interval outside "
                    f"its reviewed duration")
            if node.time_mode == "instant" and minutes:
                raise CompositionContractError(
                    f"composition instant node {node_id} attempted to consume time")
            receipt = _build_receipt(
                node_id=node_id, node=node, instance=instance, start=start,
                minutes=minutes, base=base, result=inner, meta=meta,
                group_index=group_index, rule_ids=rule_ids)
            return inner, witness, minutes, meta, receipt

        def _build_receipt(*, node_id, node, instance, start, minutes, base,
                           result, meta, group_index, rule_ids):
            from app.services.ure_composition_receipts import (
                NodeReceipt, composition_child_event_id,
            )
            writes = []
            for owner, key, value in _observed_writes(base, result):
                before = base.entity_attributes.get(owner, {}).get(key)
                writes.append((owner, key, before, value))
            writes.sort()
            audited = node.operation in AUDITED_OPERATIONS
            event_id = (composition_child_event_id(
                composition_event_id, node_id, instance)
                if audited and composition_event_id is not None else None)
            return NodeReceipt(
                node_id=node_id, operation=node.operation,
                rule_id=rule_ids.get(node_id, node_id), instance=instance,
                group=group_index.get(node_id, 0), start_minute=start,
                minutes=minutes, writes=tuple(writes),
                family=meta.get("family", node.operation),
                family_commitment=meta.get("commitment"),
                grade=meta.get("grade"), outcome=meta.get("outcome"),
                event_id=event_id,
                summary=(meta.get("summary") if audited else None),
                target_key=(meta.get("target_key")
                            if node.operation == "contest" else None))

        def _reserve(node_id, node, instance, start, minutes, receipt):
            """Register one accepted instance, refusing a duplicate key."""
            key = f"{node_id}#{instance}"
            keys = group_keys.setdefault(node_id, [])
            if key in completed or key in keys:
                raise CompositionContractError(
                    f"composition instance {key} was already settled")
            keys.append(key)
            group_instances.setdefault(node_id, []).append((start, minutes))
            group_minutes[node_id] = group_minutes.get(node_id, 0) + minutes
            group_meta.setdefault(node_id, []).append(receipt)
            receipts.append(receipt)

        group_lineage = []
        receipt_start = len(receipts)
        count_before = completed_instances
        audited_before = audited_instances
        # A branch must observe its entire source, not just its last resumed
        # fragment. A shared window must also be settled within this chunk.
        atomic_group = ((len(group) > 1 and not resumable_parallel) or any(
            p.condition.source_node_id in group for p in pending)
            or any(by_id[nid].time_mode == "shared_interval" for nid in group)
            or any(n.interval_source_node_id in group for n in graph.nodes))
        try:
            if len(group) == 1:
                only = group[0]
                node = by_id[only]
                inner = group_snapshot
                offset = 0
                for instance in range(already[only], node.repeat):
                    candidate = _run_one(only, node, inner, instance, offset)
                    # Budget: settle the instance only if billing its interval
                    # keeps the chunk inside the authoritative minute budget.
                    spent = executed_before + (group_minutes.get(only, 0)
                                                if node.time_mode == "elapsed" else 0)
                    if (node.time_mode == "elapsed"
                            and spent + candidate[2] > budget):
                        if spent + candidate[2] > remaining_total:
                            raise CompositionContractError(
                                "recipe actual elapsed exceeds its reviewed ceiling")
                        if not chunking:
                            raise CompositionContractError(
                                "recipe actual elapsed exceeds its reviewed ceiling")
                        paused = True
                        reason = "composition minute budget reached"
                        break
                    if completed_instances >= MAX_STAGE_INSTANCES:
                        if not chunking:
                            raise CompositionContractError(
                                "composition exceeds its stage-instance ceiling")
                        paused = True
                        reason = "composition stage-instance budget reached"
                        break
                    if (node.operation in AUDITED_OPERATIONS
                            and audited_instances >= MAX_AUDITED_NODES):
                        if not chunking:
                            raise CompositionContractError(
                                "composition exceeds its audited-instance ceiling")
                        paused = True
                        reason = "composition audited-instance budget reached"
                        break
                    inner, witness, minutes, meta, receipt = candidate
                    _reserve(only, node, instance, receipt.start_minute,
                             minutes, receipt)
                    group_lineage.append((only, witness))
                    if node.time_mode != "instant":
                        offset += minutes
                    if node.operation in AUDITED_OPERATIONS:
                        audited_instances += 1
                    completed_instances += 1
                # Even a partially completed singleton must pass the same
                # declared-write and clock/cursor finalization as a full group.
                group_result = inner
                declared = set(node.writes.keys)
                undeclared = {item[1] for item in _observed_writes(group_snapshot, inner)
                              if item[1] not in declared}
                if undeclared:
                    raise ValueError(
                        f"composition node {only} wrote undeclared keys: "
                        f"{sorted(undeclared)}")
            else:
                # All peers start at the same pre-group snapshot. Repetitions
                # of ONE peer see its own previous candidate, never the other
                # peer's writes. Merge each peer's final delta exactly once.
                peer_states = {nid: group_snapshot for nid in group}
                max_repeat = max(by_id[nid].repeat for nid in group)
                for wave in range(max_repeat):
                    wave_peers = [nid for nid in group
                                  if already[nid] + wave < by_id[nid].repeat]
                    if not wave_peers:
                        continue
                    if completed_instances + len(wave_peers) > MAX_STAGE_INSTANCES:
                        if not chunking:
                            raise CompositionContractError(
                                "composition exceeds its stage-instance ceiling")
                        paused, reason = True, "composition stage-instance budget reached"
                        break
                    new_audited = sum(by_id[nid].operation in AUDITED_OPERATIONS
                                      for nid in wave_peers)
                    if audited_instances + new_audited > MAX_AUDITED_NODES:
                        if not chunking:
                            raise CompositionContractError(
                                "composition exceeds its audited-instance ceiling")
                        paused, reason = True, "composition audited-instance budget reached"
                        break
                    wave_results = []
                    projected = dict(group_minutes)
                    for nid in wave_peers:
                        node = by_id[nid]
                        instance = already[nid] + wave
                        offset = group_minutes.get(nid, 0)
                        candidate = _run_one(nid, node, peer_states[nid], instance, offset)
                        wave_results.append((nid, node, instance, candidate))
                        projected[nid] = offset + candidate[2]
                    charge = max((minutes for nid, minutes in projected.items()
                                  if by_id[nid].time_mode == "elapsed"), default=0)
                    if executed_before + charge > remaining_total:
                        raise CompositionContractError(
                            "recipe actual elapsed exceeds its reviewed ceiling")
                    if executed_before + charge > budget:
                        if not chunking:
                            raise CompositionContractError(
                                "recipe actual elapsed exceeds its reviewed ceiling")
                        paused, reason = True, "composition minute budget reached"
                        break
                    for nid, node, instance, candidate in wave_results:
                        peer, witness, minutes, meta, receipt = candidate
                        _assert_parallel_mergeable(peer_states[nid], peer)
                        undeclared = {item[1] for item in
                                      _observed_writes(peer_states[nid], peer)
                                      if item[1] not in node.writes.keys}
                        if undeclared:
                            raise CompositionContractError(
                                f"composition node {nid} wrote undeclared keys: "
                                f"{sorted(undeclared)}")
                        peer_states[nid] = peer
                        _reserve(nid, node, instance, receipt.start_minute,
                                 minutes, receipt)
                        group_lineage.append((nid, witness))
                        audited_instances += int(node.operation in AUDITED_OPERATIONS)
                        completed_instances += 1
                merged = group_snapshot.model_copy(deep=True)
                claimed = set()
                peer_documents = {}
                for nid, peer in peer_states.items():
                    for owner, key, value in _observed_writes(group_snapshot, peer):
                        slot = (owner, key)
                        if slot in claimed:
                            raise CompositionContractError(
                                f"parallel composition write conflict on {key} ({owner})")
                        claimed.add(slot)
                        merged.entity_attributes.setdefault(owner, {})[key] = value
                    for field in ("ure_progress_checkpoints_json",
                                  "ure_evolution_checkpoints_json"):
                        if getattr(group_snapshot, field) != getattr(peer, field):
                            peer_documents.setdefault(field, []).append(getattr(peer, field))
                for field, documents in peer_documents.items():
                    setattr(merged, field, _merge_checkpoints(
                        field, world, checkpoint_scope,
                        getattr(group_snapshot, field), documents))
                group_result = merged
        except CompositionContractError:
            # A malformed recipe is never a lawful partial outcome.
            raise
        except ValueError as error:
            if any(marker in str(error) for marker in FATAL_MARKERS):
                # Forged writes, conflicts, interval/carry contract violations
                # and conservation violations are never a lawful partial result.
                raise
            stopped = True
            reason = str(error)
            # No receipt or cursor may survive a refused group.
            del receipts[receipt_start:]
            if failure_policy == "atomic":
                # Nothing was committed, so nothing may be charged either: a
                # rolled-back recipe never advances the world clock.
                current = initial
                lineage = []
                receipts = []
                observations = {}
                continuation = dict(resume.continuation)
                skipped = list(resume.skipped)
                decisions = list(resume.decisions)
                node_windows = dict(resume_node_windows)
                executed_minutes = 0
            break

        if paused and resumable_parallel:
            # An unfinished peer must have reached the billed wall-clock
            # frontier. If real family durations differ, do not claim that a
            # shorter peer also used that interval or resume from the wrong time.
            frontier = max((group_minutes.get(nid, 0) for nid in group
                            if by_id[nid].time_mode == "elapsed"), default=0)
            if any(group_minutes.get(nid, 0) != frontier
                   for nid in group if by_id[nid].time_mode == "elapsed"
                   and already[nid] + len(group_instances.get(nid, ()))
                   < by_id[nid].repeat):
                atomic_group = True
        if paused and atomic_group:
            # Splitting a general parallel group changes the shared snapshot, and
            # splitting a branch source loses its aggregate fact. Defer such
            # groups intact until their full continuation law is available.
            del receipts[receipt_start:]
            completed_instances = count_before
            audited_instances = audited_before
            if not lineage and executed_minutes == 0:
                raise CompositionContractError(
                    "composition indivisible group exceeds the per-turn budget")
            break

        # One authoritative clock: only elapsed instances advance it. Parallel
        # peers share one wall-clock window, so the group costs the longest peer,
        # never the sum. Instant and shared stages cost no global time at all.
        group_elapsed = 0
        for node_id in group:
            node = by_id[node_id]
            instances = group_instances.get(node_id, [])
            minutes = group_minutes.get(node_id, 0)
            if node.time_mode == "shared_interval":
                if not instances:
                    continue
                window = node_windows.get(node.interval_source_node_id)
                if window is None:
                    raise CompositionContractError(
                        "shared interval source has no accepted interval window")
                cursor = window[0]
                for start, used in instances:
                    if start < cursor:
                        raise CompositionContractError(
                            "shared interval instances overlap inside the parent "
                            "window")
                    if start + used > window[1]:
                        # The child must fit the window the parent *actually*
                        # settled, not the duration it declared.
                        raise CompositionContractError(
                            "shared interval exceeds its parent window")
                    if used == 0 and node.repeat > 1:
                        raise CompositionContractError(
                            "shared interval repeat did not use a distinct "
                            "sub-interval")
                    cursor = start + used
            if node.time_mode == "elapsed":
                first = instances[0][0] if instances else None
                if first is not None:
                    previous = node_windows.get(node_id)
                    if previous is not None and previous[1] == first:
                        node_windows[node_id] = (previous[0], first + minutes)
                    else:
                        # An intervening ordinary turn may advance the clock.
                        # Never represent that idle gap as a settled interval.
                        node_windows[node_id] = (first, first + minutes)
                group_elapsed = max(group_elapsed, minutes)
            elif node.time_mode == "shared_interval" and instances:
                first = instances[0][0]
                node_windows.setdefault(node_id, (first, first + minutes))
        if executed_minutes + group_elapsed > remaining_total:
            raise CompositionContractError(
                "recipe actual elapsed exceeds its reviewed ceiling")

        current = group_result
        lineage.extend(group_lineage)
        executed_minutes += group_elapsed
        # Record the accepted facts. A branch reads these and nothing else.
        for node_id in group:
            if node_id not in group_instances:
                continue
            observations[node_id] = _accepted_observations(
                group_instances[node_id], group_meta.get(node_id, []))
            continuation[node_id] = already.get(node_id, 0) + len(
                group_instances[node_id])
            if continuation[node_id] == by_id[node_id].repeat:
                accepted[node_id] = observations[node_id]
            for index in range(continuation[node_id]):
                completed.add(f"{node_id}#{index}")
        if paused:
            break

    if paused:
        # Persist all decisions whose source finished in this chunk, including
        # one directly before a pause. Never infer a fact on a later turn.
        from app.services.ure_composition_branch import resolve_branch
        ready = tuple(p for p in pending if p.condition.source_node_id in accepted)
        if ready:
            _, skip, decided = resolve_branch(ready, accepted)
            skipped.extend(item for item in skip if item not in skipped)
            decisions.extend(decided)
            pending = [p for p in pending if p not in ready]
        # Close newly selected branch skips before deciding whether an
        # unfinished shared-interval child can cross this chunk boundary.
        changed = True
        while changed:
            changed = False
            for node_id in by_id:
                if node_id not in skipped and any(
                        dep in skipped for dep in direct_deps[node_id]):
                    skipped.append(node_id)
                    changed = True
        chunk_end = (interval_start_minute + executed_minutes
                     if interval_start_minute is not None else None)
        for node in graph.nodes:
            if (node.time_mode != "shared_interval"
                    or node.node_id in skipped
                    or continuation.get(node.node_id, 0) >= node.repeat):
                continue
            source_window = node_windows.get(node.interval_source_node_id)
            if source_window is not None and source_window[1] != chunk_end:
                raise CompositionContractError(
                    "shared interval child must settle before its source interval expires")
    if pending and not stopped and not paused:
        raise CompositionContractError(
            "a branch source never produced an accepted outcome")
    if stopped and failure_policy == "atomic":
        # Roll back only this chunk. Prior-turn branch decisions and skips are
        # already committed in the protected cursor and must remain authoritative.
        skipped = list(resume.skipped)
        decisions = list(resume.decisions)

    cursor = tuple(f"{node_id}#{index}"
                   for node_id in graph.order()
                   for index in range(continuation.get(node_id, 0)))

    status = "paused" if paused else ("stopped" if stopped else "completed")
    result = CompositionResult(
        1, graph.recipe_id, graph.order(), graph.parallel_groups(branches),
        tuple(), executed_minutes, stopped, reason)
    return ComposedState(current, result, tuple(lineage),
                         failure_policy, stopped, reason,
                         tuple(skipped), tuple(decisions),
                         tuple(receipts), tuple(sorted(observations.items())),
                         cursor, status, pending_decision,
                         tuple((node_id, window[0], window[1])
                               for node_id, window in sorted(node_windows.items())))


def _accepted_observations(instances, receipts):
    """Accepted facts a branch may read for one fully settled node.

    ``minutes``/``writes`` are integer observations; ``grade``/``outcome`` are the
    last accepted family enum from the receipts. A node with no receipts before a
    branch reads them is a contract error rather than an invented default.
    """
    minutes = sum(used for _start, used in instances)
    writes = 0
    grade = None
    outcome = None
    for receipt in receipts:
        writes += len(receipt.writes)
        if receipt.grade is not None:
            grade = receipt.grade
        if receipt.outcome is not None and receipt.operation in (
                "contest", "production", "allocation", "evolution"):
            outcome = receipt.outcome
        elif receipt.operation == "contest" and receipt.outcome is not None:
            outcome = receipt.outcome
    facts = {"minutes": minutes, "writes": writes}
    if grade is not None:
        facts["grade"] = grade
    if outcome is not None:
        facts["outcome"] = outcome
    return facts


def _new_instances(group_instances):
    return sum(len(items) for items in group_instances.values())


def _new_audited(group_meta):
    return sum(len(items) for items in group_meta.values())


def _observed_writes(before, after):
    """Concrete changed attribute values between two detached states.

    Only per-entity attribute scalars are reported here. Other state surfaces
    (entity states, events, checkpoint documents) are checked separately by the
    caller, because a sequential stage may lawfully change them while a parallel
    peer cannot.
    """
    writes = []
    owners = set(before.entity_attributes) | set(after.entity_attributes)
    for owner in sorted(owners):
        left = before.entity_attributes.get(owner, {})
        right = after.entity_attributes.get(owner, {})
        for key in sorted(set(left) | set(right)):
            if left.get(key) != right.get(key):
                writes.append((owner, key, right.get(key)))
    return writes


# The only WorldState surfaces a parallel group can merge without loss. Every
# other field is refused when it changes, because the merge writes back
# entity_attributes and the checkpoint documents and nothing else - a peer's
# change to any other field would be silently discarded while still being
# reported as a completed stage.
MERGEABLE_STATE_FIELDS = frozenset({
    "entity_attributes",
    "ure_progress_checkpoints_json",
    "ure_evolution_checkpoints_json",
    "ure_composition_checkpoints_json",
})


def _assert_parallel_mergeable(before, after):
    """Refuse any parallel change this layer cannot merge without loss.

    A parallel group settles every member against one shared snapshot and then
    merges the observed deltas. Only per-entity attribute scalars and the
    identity-keyed checkpoint collections have a real merge law, so every other
    field must be unchanged by a peer.

    This used to check only entity_states, events and the checkpoint documents,
    which left npc_plans, npc_goals, inventory, relationships and the rest
    unchecked: a peer could change them and the change would vanish, because the
    merge only ever writes entity_attributes and the checkpoints. The rule is now
    a whitelist of mergeable surfaces rather than a hand-written blacklist, so a
    new WorldState field is refused by default instead of being silently dropped.
    """
    for field in type(before).model_fields:
        if field in MERGEABLE_STATE_FIELDS:
            continue
        if field == "schema_version":
            # A schema bump is a load-time property, never a stage effect.
            continue
        if getattr(before, field) != getattr(after, field):
            raise ValueError(
                f"parallel composition cannot merge field {field}")
    for field in ("ure_progress_checkpoints_json", "ure_evolution_checkpoints_json"):
        if getattr(before, field) == getattr(after, field):
            continue
        if not _checkpoint_merge_supported(field):
            raise ValueError(
                f"parallel composition cannot merge checkpoint field {field}")


def _checkpoint_merge_supported(field):
    """Whether this field's codec defines an identity-keyed merge law.

    Both do, and for the same reason:
    - U06 records carry a unique ProgressIdentity (world, scope, actor, project)
    - U09 carries are a table keyed by "owner|attribute"

    There was no principled reason for U06 to merge and U09 to be refused; it was
    simply the order in which they were implemented.
    """
    return field in ("ure_progress_checkpoints_json",
                     "ure_evolution_checkpoints_json")


def _merge_checkpoints(field, world, scope, base_payload, peer_payloads):
    """Union identity-keyed checkpoint documents, refusing real conflicts.

    A record present in one peer only is added. A record present in several must
    be identical, otherwise two peers disagree about the same checkpoint identity
    and the merge is refused rather than resolved by arbitrary order.

    ``scope`` is the save scope owned by the caller; it is not derivable from the
    world definition, so guessing it would fabricate the checkpoint's owner.
    """
    if world is None or scope is None:
        raise CompositionContractError(
            "checkpoint merge requires the reviewed world definition and scope")
    if field == "ure_evolution_checkpoints_json":
        return _merge_evolution_carries(base_payload, peer_payloads)
    from app.services.ure_progress_checkpoint import (
        decode_checkpoints, encode_checkpoints,
    )

    if field != "ure_progress_checkpoints_json":
        raise ValueError("no merge law for this checkpoint field")
    baseline = decode_checkpoints(base_payload, world_id=world.id, scope=scope)
    base = {record.identity: record for record in baseline}
    changed = {}
    for payload in peer_payloads:
        peer = {record.identity: record for record in
                decode_checkpoints(payload, world_id=world.id, scope=scope)}
        if set(base) - set(peer):
            raise CompositionContractError("parallel composition checkpoint deletion")
        for identity, record in peer.items():
            if base.get(identity) == record:
                continue
            if identity in changed and changed[identity] != record:
                raise CompositionContractError(
                    "parallel composition checkpoint conflict on one identity")
            changed[identity] = record
    merged = dict(base)
    merged.update(changed)
    return encode_checkpoints(tuple(merged.values()), world_id=world.id, scope=scope)


def _merge_evolution_carries(base_payload, peer_payloads):
    """Three-way delta merge of the U09 carry table.

    The base document is the authoritative pre-group state, so it is *not* a
    writer. Every peer is compared to that base first: a key it left byte-identical
    is not touched by it, and a key it changed is one delta. Deltas are then
    applied to the base:

    - one peer changed a key -> the base takes that replacement
    - several peers produced the exact same replacement -> compatible
    - several peers produced different replacements -> a real conflict, refused
      rather than resolved by order

    Deletions are deliberately *not* representable: the U09 document has no
    tombstone, so a key absent from a peer document means "this peer did not
    touch it" and the base value is preserved. Inventing a deletion law here
    would let one peer silently erase another's persisted remainder.

    Unrelated top-level document keys are preserved from the base; a peer that
    rewrites them is refused because this merge has no law for those fields.
    """
    from app.services.ure_evolution_checkpoint import CARRY_KEY, MAX_ENTRIES

    def document_of(payload):
        if payload in (None, ""):
            return {}, {}
        if type(payload) is not str:
            raise ValueError("invalid evolution checkpoint payload")
        import json
        document = json.loads(payload)
        if type(document) is not dict:
            raise ValueError("invalid evolution checkpoint document")
        entries = document.get(CARRY_KEY)
        if entries is None:
            entries = {}
        if type(entries) is not dict:
            raise ValueError("invalid evolution carry table")
        return document, entries

    def validate_entry(key, entry):
        if type(key) is not str or not key:
            raise ValueError("invalid evolution carry key")
        if type(entry) is not dict:
            raise ValueError("invalid evolution carry entry")
        carry = entry.get("carry")
        scale = entry.get("carry_scale")
        if type(carry) is not int or carry < 0:
            raise ValueError("invalid evolution carry")
        if type(scale) is not int or scale < 1:
            raise ValueError("invalid evolution carry scale")
        if entry.get("interval_version") is not None:
            start = entry.get("interval_start_minute")
            end = entry.get("interval_end_minute")
            if (entry.get("interval_version") != 2 or type(start) is not int
                    or type(end) is not int or start < 0 or end < start):
                raise ValueError("invalid evolution interval metadata")
        return entry

    base_document, base_entries = document_of(base_payload)
    for key, entry in base_entries.items():
        validate_entry(key, entry)

    merged = dict(base_entries)
    changed = {}
    for payload in peer_payloads:
        peer_document, peer_entries = document_of(payload)
        for key, entry in peer_entries.items():
            validate_entry(key, entry)
        # A peer may only restate the whole document shape this merge understands.
        for key in set(peer_document) | set(base_document):
            if key == CARRY_KEY:
                continue
            if peer_document.get(key) != base_document.get(key):
                raise ValueError(
                    "parallel composition cannot merge an unknown evolution "
                    "checkpoint field")
        for key, entry in peer_entries.items():
            if key in base_entries and base_entries[key] == entry:
                continue  # unchanged relative to base: this peer is not a writer
            prior = changed.get(key)
            if prior is not None and prior != entry:
                raise ValueError(
                    "parallel composition checkpoint conflict on one evolution carry")
            changed[key] = entry
        # The U09 document has no tombstone: an entry absent from a peer document
        # is "this peer did not touch it", never a deletion. Removing a carry is
        # therefore not representable in a parallel group, and the base value is
        # preserved rather than silently dropped.

    for key, entry in changed.items():
        merged[key] = entry
    if len(merged) > MAX_ENTRIES:
        raise ValueError("evolution carry table is full")

    document = dict(base_document)
    if merged:
        document[CARRY_KEY] = merged
    else:
        document.pop(CARRY_KEY, None)
    if not document:
        return None
    import json
    return json.dumps(document, sort_keys=True, separators=(",", ":"))


