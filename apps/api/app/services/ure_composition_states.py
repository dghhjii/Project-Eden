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


FailurePolicy = Literal["atomic", "completed_groups"]


@dataclass(frozen=True)
class ComposedState:
    """Final candidate plus the exact per-stage state lineage.

    ADR-URE2-015 section 4: a recipe still produces exactly one candidate for the
    single F3 commit. ``completed_groups`` means "keep the last lawfully finished
    group", never "write after every node". A refused or forged stage never
    yields a partial candidate under either policy.
    """

    candidate_state: WorldState
    result: CompositionResult
    lineage: tuple[tuple[str, str], ...]        # (node_id, write witness summary)
    failure_policy: FailurePolicy = "atomic"
    stopped: bool = False
    stop_reason: str = ""
    skipped: tuple[str, ...] = ()
    branch_decisions: tuple[tuple[str, bool], ...] = ()

    @property
    def partial(self):
        """True only when some groups finished and the recipe then stopped."""
        return self.stopped and bool(self.lineage)


def _production_minutes(settled, plan):
    """The accepted interval of a production settlement, from its receipts."""
    total = 0
    for receipt in settled.batches:
        total += getattr(receipt, "minutes", None) or plan.minutes_per_batch
    return total if total else plan.minutes_per_batch


def _stage_apply(state, node, request, *, world=None):
    """Apply one reviewed stage to the current candidate.

    Returns ``(new_state, write_summary, accepted_minutes)`` or raises when the
    stage refuses. ``accepted_minutes`` is the interval the solver actually
    settled, which is the only thing a conditional branch may read.

    ``world`` is required only by the U05/U06 stages, which need the reviewed
    ``WorldDefinition``; production/allocation/evolution are pure over the state.
    """
    if node.operation == "production":
        from app.services.ure_production_adapter import (
            ProductionPlan, settle_production,
        )
        plan, identity, batches = request
        probe, settled = settle_production(plan, _inventory(state, plan, identity.actor_key),
                                           batches=batches, identity=identity)
        if probe.status != "ready" or settled is None or settled.outcome == "blocked":
            raise ValueError(f"production stage refused: {probe.status}")
        candidate = state.model_copy(deep=True)
        actor = identity.actor_key
        bucket = candidate.entity_attributes.setdefault(actor, {})
        for receipt in settled.batches:
            for output in receipt.outputs:
                if output.key.startswith(plan.output_key):
                    bucket[plan.output_key] = (bucket.get(plan.output_key, 0)
                                               + output.amount.mantissa)
            for debit in receipt.inputs:
                if debit.key == plan.input_key:
                    bucket[plan.input_key] = (bucket.get(plan.input_key, 0)
                                              - debit.consumed.mantissa)
        return candidate, f"production:{settled.outcome}", _production_minutes(
            settled, plan)

    if node.operation == "allocation":
        from app.services.ure_allocation_consumer import settle_allocation
        request_value, holder = request
        settlement = settle_allocation(None, state, request_value,
                                       attribute=request_value.resource_key)
        granted = sum(s.granted_ticks for s in settlement.result.shares)
        if granted <= 0:
            raise ValueError("allocation stage produced no grant")
        candidate = settlement.candidate_state
        bucket = candidate.entity_attributes.setdefault(holder, {})
        bucket[request_value.resource_key] = (bucket.get(request_value.resource_key, 0)
                                              - granted)
        if bucket[request_value.resource_key] < 0:
            raise ValueError("allocation stage overdrew the holder")
        # A transfer of existing stock costs no time by contract.
        return candidate, f"allocation:{granted}", 0

    if node.operation == "evolution":
        from app.services.ure_evolution_consumer import settle_evolution
        request_value, owner, attribute = request
        # Rebind the request to the live value so a repeated stage integrates
        # from what the previous iteration produced.
        live = state.entity_attributes.get(owner, {}).get(attribute)
        if type(live) is not int:
            raise ValueError("evolution stage owner has no live attribute")
        rebound = type(request_value)(
            request_value.activity_key,
            type(request_value.current)(live, 1, request_value.current.unit),
            request_value.lower, request_value.upper, request_value.rate_per_minute,
            request_value.direction, request_value.requested_minutes,
            request_value.carry, request_value.carry_scale,
            request_value.formula_version)
        settlement = settle_evolution(None, state, rebound,
                                      owner=owner, attribute=attribute)
        return (settlement.candidate_state,
                f"evolution:{settlement.writes and 'changed' or 'noop'}",
                int(settlement.minutes))

    if node.operation in ("contest", "progress"):
        if world is None:
            # A recipe that declares a U05/U06 stage cannot be executed from a
            # bare WorldState: those solvers bind to reviewed definitions, and
            # silently skipping the stage would report a success that never ran.
            raise CompositionContractError(
                f"{node.operation} stage requires the reviewed world definition")
        from app.services.ure_composition_adapters import (
            settle_contest_stage, settle_progress_stage,
        )
        settle = (settle_contest_stage if node.operation == "contest"
                  else settle_progress_stage)
        candidate, writes, minutes = settle(world, state, request)
        return candidate, f"{node.operation}:{len(writes)}:{minutes}", int(minutes)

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
    for key in (plan.input_key, plan.output_key):
        if key not in bucket:
            raise ValueError(f"production inventory missing {key} on {owner}")
        values[key] = bucket[key]
    return values


def compose_states(graph, initial, requests, *, failure_policy="atomic",
                   world=None, branches=(), checkpoint_scope=None):
    """Execute a recipe over one shared WorldState and return one candidate.

    Exception text and forged writes are always fatal. Under ``atomic`` any
    refused stage discards the whole recipe; under ``completed_groups`` the state
    reached at the end of the last fully completed group is kept, and the result
    reports that it is partial.

    ``branches`` adds conditional successors. A branch decides only from an
    already accepted stage outcome; a successor it does not select - and every
    node downstream of that one - does not run and consumes no time. Skipped
    nodes are reported rather than silently dropped.
    """
    if failure_policy not in ("atomic", "completed_groups"):
        raise ValueError("unsupported composition failure policy")
    if type(graph) is not RecipeGraph:
        raise ValueError("validated composition graph required")
    if type(initial) is not WorldState:
        raise ValueError("authoritative composition state required")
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
    needs_world = any(n.operation in ("contest", "progress") for n in graph.nodes)
    if needs_world and world is None:
        raise CompositionContractError(
            "this recipe has a contest/progress stage and requires the reviewed "
            "world definition")
    expected = {n.node_id for n in graph.nodes}
    if set(requests) != expected:
        raise ValueError("composition request mismatch")

    by_id = {n.node_id: n for n in graph.nodes}
    direct_deps = {n.node_id: set() for n in graph.nodes}
    downstream = {n.node_id: set() for n in graph.nodes}
    for source, target in graph.edges:
        direct_deps[target].add(source)
        downstream[source].add(target)
    current = initial
    lineage = []
    skipped = []
    decisions = []
    accepted = {}
    executed_minutes = 0
    pending = list(branches)
    stopped = False
    reason = ""

    for group in graph.parallel_groups():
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

        live = tuple(nid for nid in group if nid not in skipped)
        if not live:
            continue
        group = live
        group_snapshot = current
        group_minutes = {}
        try:
            if len(group) == 1:
                only = group[0]
                node = by_id[only]
                inner = group_snapshot
                group_lineage = []
                for _ in range(node.repeat):
                    inner, witness, minutes = _stage_apply(
                        inner, node, requests[only], world=world)
                    group_lineage.append((only, witness))
                    group_minutes[only] = group_minutes.get(only, 0) + minutes
                # The declared write set is a contract for every node, not only
                # for parallel peers. A sequential stage that silently writes
                # outside its declaration would hide a real effect from review.
                declared = set(node.writes.keys)
                undeclared = {item[1] for item in _observed_writes(group_snapshot, inner)
                              if item[1] not in declared}
                if undeclared:
                    raise ValueError(
                        f"composition node {only} wrote undeclared keys: "
                        f"{sorted(undeclared)}")
                group_result = inner
            else:
                merged = group_snapshot.model_copy(deep=True)
                claimed = {}
                group_lineage = []
                peer_documents = {}
                for node_id in group:
                    node = by_id[node_id]
                    peer = group_snapshot
                    for _ in range(node.repeat):
                        peer, witness, minutes = _stage_apply(
                            peer, node, requests[node_id], world=world)
                        group_minutes[node_id] = group_minutes.get(node_id, 0) + minutes
                    delta = _observed_writes(group_snapshot, peer)
                    _assert_parallel_mergeable(group_snapshot, peer)
                    for field in ("ure_progress_checkpoints_json",
                                  "ure_evolution_checkpoints_json"):
                        if getattr(group_snapshot, field) != getattr(peer, field):
                            peer_documents.setdefault(field, []).append(
                                getattr(peer, field))
                    declared = set(node.writes.keys)
                    undeclared = {item[1] for item in delta if item[1] not in declared}
                    if undeclared:
                        raise ValueError(
                            f"composition node {node_id} wrote undeclared keys: "
                            f"{sorted(undeclared)}")
                    for owner, key, value in delta:
                        slot = (owner, key)
                        if slot in claimed:
                            raise ValueError(
                                f"parallel composition write conflict on {key} ({owner})")
                        claimed[slot] = node_id
                        merged.entity_attributes.setdefault(owner, {})[key] = value
                    group_lineage.append((node_id, witness))
                for field, documents in peer_documents.items():
                    setattr(merged, field, _merge_checkpoints(
                        field, world, checkpoint_scope,
                        getattr(group_snapshot, field), documents))
                group_result = merged
        except CompositionContractError:
            # A malformed recipe is never a lawful partial outcome.
            raise
        except ValueError as error:
            fatal = ("undeclared keys", "write conflict", "cannot merge",
                     "overdrew", "insufficient", "outside reviewed bounds",
                     "exceeds available")
            if any(marker in str(error) for marker in fatal):
                # Forged writes, conflicts and conservation violations are never
                # a lawful partial result.
                raise
            stopped = True
            reason = str(error)
            if failure_policy == "atomic":
                current = initial
                lineage = []
            break

        current = group_result
        lineage.extend(group_lineage)
        executed_minutes += sum(group_minutes.values())
        # Record the accepted interval. A branch reads this and nothing else.
        for node_id, _witness in group_lineage:
            accepted.setdefault(node_id, group_minutes.get(node_id, 0))

    if pending and not stopped:
        raise CompositionContractError(
            "a branch source never produced an accepted outcome")
    if stopped and failure_policy == "atomic":
        # Nothing was committed, so nothing can be reported as skipped either.
        skipped = []
        decisions = []

    result = CompositionResult(
        1, graph.recipe_id, graph.order(), graph.parallel_groups(),
        tuple(), executed_minutes, stopped, reason)
    return ComposedState(current, result, tuple(lineage),
                         failure_policy, stopped, reason,
                         tuple(skipped), tuple(decisions))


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
    merged = list(decode_checkpoints(base_payload, world_id=world.id, scope=scope))
    by_identity = {record.identity: record for record in merged}
    for payload in peer_payloads:
        for record in decode_checkpoints(payload, world_id=world.id, scope=scope):
            existing = by_identity.get(record.identity)
            if existing is None:
                by_identity[record.identity] = record
                merged.append(record)
            elif existing != record:
                raise ValueError(
                    "parallel composition checkpoint conflict on one identity")
    return encode_checkpoints(tuple(merged), world_id=world.id, scope=scope)


def _merge_evolution_carries(base_payload, peer_payloads):
    """Union the U09 carry table, refusing a conflict on the same owner|attribute.

    The document is a dict of independent entries keyed by "owner|attribute", so
    two peers advancing different attributes can be united. A peer that changed an
    entry another peer also changed is a real conflict and is refused rather than
    resolved by order.
    """
    from app.services.ure_evolution_checkpoint import CARRY_KEY

    def entries_of(payload):
        if payload in (None, ""):
            return {}
        if type(payload) is not str:
            raise ValueError("invalid evolution checkpoint payload")
        import json
        document = json.loads(payload)
        if type(document) is not dict:
            raise ValueError("invalid evolution checkpoint document")
        entries = document.get(CARRY_KEY)
        if entries is None:
            return {}
        if type(entries) is not dict:
            raise ValueError("invalid evolution carry table")
        return entries

    merged = dict(entries_of(base_payload))
    for payload in peer_payloads:
        for key, entry in entries_of(payload).items():
            existing = merged.get(key)
            if existing is None:
                merged[key] = entry
            elif existing != entry:
                raise ValueError(
                    "parallel composition checkpoint conflict on one evolution carry")
    if not merged:
        return None
    import json
    return json.dumps({CARRY_KEY: merged}, sort_keys=True, separators=(",", ":"))

