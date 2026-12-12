"""F7 E04-A/E08 local admission and selection over actual legal opportunities.

The only output is a proposal that the coordinator must settle through F2/F3.
Optional injected decision port only; no default director provider, secret narration,
state mutation, or persistent pacing metrics.
"""
import json
from collections import Counter

from app.domain.runtime import SessionRuntimeMetadata
from app.services.budget_manager import check_runtime_budget
from app.services.jev_port import JevDecisionPort, JevResult, prepare_jev_batch, read_choice_answer
from app.services.routing_telemetry import record, record_port_error
from app.services.runtime_scheduler import background_jev_attempted
from app.services.usage_tracking import append_runtime_usage

from app.domain.actions import ActionProposal, OpportunityOpenPayload, ResourceGrantPayload, ExternalPairPayload
from app.services.external_pair import proposals_for as pair_proposals
from app.services.external_resource_grant import (
    definitions as grant_definitions, grant_proposals, config_for as grant_config, paired_keys,
    ResourceDebitConfig, ComposableResourceDebitConfig, is_composable,
)
from app.domain.entities import EntityRef
from app.services.opportunity_rules import (
    MAX_DEFINITIONS, clock, config_for, definitions, event_id, open_legal,
    protagonist, read_record, rule_id, snapshot_digest,
)
from app.services.narrative_consistency import AcceptedNarrativeContext, confirmed_rule_receipt
from app.services.shared_opportunity_evidence import shared_claim_evidence
from app.services.story_graph import build_story_graph
from app.services.story_threads import summarize_goal_threads
from app.services.actor_evidence import eligible_retained_events
from app.services.story_patterns import JointTaskProgress, GoalExecutionObstruction, detect_goal_execution_obstruction
from app.services.director_policy import (
    director_cooldown_active, order_director_candidates, local_director_choice_allowed,
    director_policy_context,
)


def _fresh_progress(world, previous, final, patterns, primary_event_ids):
    """Bind current detector output to the bounded, actual final graph.

    E02 already validates receipts, exact final records and actor knowledge.
    Revalidate graph membership, revision, direct causal edge and both owners'
    audience here. Invalid/missing evidence never establishes progress.
    """
    if final.turn_index != previous.turn_index + 1:
        return frozenset()
    graph = build_story_graph(world, final)
    nodes = {node.key: node for node in graph.nodes}
    if len(nodes) != len(graph.nodes):
        return frozenset()
    identities = Counter((p.kind, p.event_id, p.plan_id, p.task_id) for p in patterns)
    prior_events = {e.id: e for e in eligible_retained_events(previous)}
    prior_ids = {e.id for e in previous.events}
    roots = set()
    for p in patterns:
        if not isinstance(p, JointTaskProgress):
            continue
        if (identities[(p.kind, p.event_id, p.plan_id, p.task_id)] != 1
                or p.turn_index != final.turn_index or p.event_id in prior_ids
                or p.event_id not in primary_event_ids or p.evidence_event_id not in prior_events
                or p.goal_key[0] != p.actor_id or p.after_progress <= p.before_progress
                or p.actor_id == p.target_id
                or p.actor_id not in prior_events[p.evidence_event_id].known_by_character_ids):
            continue
        root = ("goal", *p.goal_key)
        plan = ("plan", p.plan_id)
        task = ("task", p.task_id)
        occurrence = ("event", p.event_id)
        anchor = ("event", p.evidence_event_id)
        if not all(key in nodes for key in (root, plan, task, occurrence, anchor)):
            continue
        if (nodes[root].status != "active" or nodes[plan].revision != final.turn_index
                or nodes[task].revision != final.turn_index
                or nodes[task].progress != p.after_progress
                or nodes[task].status not in {"in_progress", "completed"}
                or nodes[occurrence].revision != final.turn_index
                or not {p.actor_id, p.target_id}.issubset(nodes[occurrence].known_by or ())):
            continue
        plans = [r for r in final.npc_plans if r.id == p.plan_id]
        old_tasks = [r for r in previous.tasks if r.id == p.task_id]
        new_tasks = [r for r in final.tasks if r.id == p.task_id]
        if len(plans) != 1 or len(old_tasks) != 1 or len(new_tasks) != 1:
            continue
        plan_record = plans[0]
        steps = [r for r in plan_record.steps if r.id == p.step_id]
        old, new = old_tasks[0], new_tasks[0]
        if (len(steps) != 1 or (plan_record.character_id, plan_record.goal_id) != p.goal_key
                or plan_record.last_event_id != p.event_id
                or steps[0].action_type != "exchange" or steps[0].target_character_id != p.target_id
                or steps[0].status != "completed" or steps[0].progress != 100
                or steps[0].updated_turn != final.turn_index or steps[0].last_event_id != p.event_id
                or (old.goal_character_id, old.goal_id) != p.goal_key
                or (new.goal_character_id, new.goal_id) != p.goal_key
                or set(old.owner_character_ids) != {p.actor_id, p.target_id}
                or set(new.owner_character_ids) != {p.actor_id, p.target_id}
                or old.progress != p.before_progress or new.progress != p.after_progress):
            continue
        edges = {(e.kind, e.source, e.target) for e in graph.edges}
        if not all(x in edges for x in (
                ("belongs_to_goal", plan, root), ("belongs_to_goal", task, root),
                ("record_reference", occurrence, plan), ("record_reference", occurrence, task))):
            continue
        if not any(e.kind == "recorded_cause" and e.source == anchor and e.target == occurrence
                   and p.actor_id in (e.known_by or ()) for e in graph.edges):
            continue
        roots.add(p.goal_key)
    return frozenset(roots)


def _fresh_obstruction(world, previous, final, patterns, primary_event_ids, delta, receipts):
    """Only exact receipt-backed current observations can prioritize a legal slot.

    Re-derive from the accepted invocation, not from the supplied observation
    alone or historical snapshot status. The graph is a separate bounded
    condition: retained membership and direct evidence must still be visible.
    """
    observed = tuple(p for p in patterns if isinstance(p, GoalExecutionObstruction))
    if not observed or delta is None or receipts is None:
        return frozenset()
    if final.turn_index != previous.turn_index + 1:
        return frozenset()
    exact = detect_goal_execution_obstruction(
        world, previous, final, delta, receipts, primary_event_ids,
    )
    counts = Counter((p.event_id, p.plan_id, p.task_id) for p in observed)
    exact_counts = Counter((p.event_id, p.plan_id, p.task_id) for p in exact)
    graph = build_story_graph(world, final)
    nodes = {n.key: n for n in graph.nodes}
    if len(nodes) != len(graph.nodes):
        return frozenset()
    edges = {(e.kind, e.source, e.target) for e in graph.edges}
    roots = set()
    for p in observed:
        identity = (p.event_id, p.plan_id, p.task_id)
        if counts[identity] != 1 or exact_counts[identity] != 1 or p not in exact:
            continue
        root = ("goal", *p.goal_key)
        plan = ("plan", p.plan_id)
        task = ("task", p.task_id)
        source = ("event", p.event_id)
        anchor = ("event", p.anchor_event_id)
        if not all(key in nodes for key in (root, plan, task, source, anchor)):
            continue
        if (nodes[root].status != "active" or nodes[plan].status != "paused"
                or nodes[task].status != "blocked"
                or nodes[task].progress != p.unchanged_progress
                or nodes[plan].revision != final.turn_index
                or nodes[task].revision != final.turn_index
                or nodes[source].revision != final.turn_index
                or nodes[anchor].revision > previous.turn_index
                or p.actor_id not in (nodes[source].known_by or ())
                or p.actor_id not in (nodes[anchor].known_by or ())):
            continue
        if not all(e in edges for e in (
                ("belongs_to_goal", plan, root),
                ("belongs_to_goal", task, root),
                ("record_reference", source, plan),
                ("record_reference", source, task),
                ("record_reference", anchor, task))):
            continue
        if not any(e.kind == "recorded_cause" and e.source == anchor
                   and e.target == source and p.actor_id in (e.known_by or ())
                   for e in graph.edges):
            continue
        roots.add(p.goal_key)
    return frozenset(roots)


# A gameplay heuristic under F7 §5, not a player preference or a second
# hard-legality cooldown. Measure from the accepted result, not opening.
CLAIM_RECOVERY_MINUTES = 60


def _recovering_goals(world, previous, final, primary_event_ids, delta, receipts):
    """Withhold same-goal intervention briefly after a visible player claim.

    Only configured, retained accepted claims with matching slot records count.
    Current claims require the exact primary successful receipt; older claims
    require an unchanged retained occurrence and record. Missing evidence is
    unknown, not an inferred milestone. No history replay or persistent timer.
    """
    player = protagonist(world)
    if player is None or final.turn_index != previous.turn_index + 1:
        return frozenset()
    entities = definitions(world)
    if not 1 <= len(entities) <= MAX_DEFINITIONS:
        return frozenset()
    verified, _ = shared_claim_evidence(world, final)
    if not verified:
        return frozenset()
    events = {e.id: e for e in eligible_retained_events(final)}
    prior = {e.id: e for e in eligible_retained_events(previous)}
    previous_verified = None
    context = (AcceptedNarrativeContext(world, previous, delta, final, primary_event_ids, receipts)
               if delta is not None and receipts is not None else None)
    roots = set()
    for entity in entities:
        key = entity.ref.id
        try:
            _, spec, _ = config_for(world, key)
            current = read_record(world, final, key, spec)
            if current is None or current.claimed_turn is None or spec.mode != "optional":
                continue
            revision = current.claimed_turn
            occurrence_id = f"turn-{revision}-rule-{rule_id(key)}"
            occurrence = events.get(occurrence_id)
            if (occurrence_id not in verified or occurrence is None
                    or player.id not in occurrence.known_by_character_ids):
                continue
            stamp = (occurrence.day_index - 1) * 1440 + occurrence.minute_of_day
            if not 0 <= clock(final) - stamp < CLAIM_RECOVERY_MINUTES:
                continue
            old = read_record(world, previous, key, spec)
            if old is None:
                continue
            if revision == final.turn_index:
                if (context is None or old.claimed_turn is not None
                        or type(old) is not type(current)
                        or old.model_copy(update={"claimed_turn": revision}) != current):
                    continue
                # A duplicate or missing matching receipt must not supply the
                # signal, even if another proposal happens to share its rule ID.
                accepted = [r for i, action in enumerate(delta.rule_actions)
                            if action.action_id == rule_id(key)
                            for r in [confirmed_rule_receipt(context, i)]
                            if r is not None and r.outcome == "success"
                            and r.event_id == occurrence_id]
                if len(accepted) != 1:
                    continue
            else:
                # The time is a retained fact, not a reconstructed old receipt.
                if previous_verified is None:
                    previous_verified, _ = shared_claim_evidence(world, previous)
                if (old != current or occurrence_id not in previous_verified
                        or prior.get(occurrence_id) != occurrence):
                    continue
            roots.add((spec.goal_character_id, spec.goal_id))
        except (ValueError, TypeError, KeyError):
            continue
    return frozenset(roots)


def ranked_opportunity_candidates(world, previous, final, patterns, primary_event_ids, *,
                                  delta=None, receipts=None, director_style="balanced") -> tuple[ActionProposal, ...]:
    """Bounded invocation-local proposals for the actual director selection.

    Absence of evidence is not a trigger. No candidate is an accepted fact;
    F3 must revalidate whichever proposal is selected.

    Explicit opt-in, configured time/location/goal/rule and independent hard
    legality establish the candidate set. Fresh progress suppresses an
    otherwise legal intervention. Fresh verified obstruction prioritizes an
    already legal, non-suppressed matching goal; it never grants eligibility.
    Recent verified player claims also withhold same-goal candidates for a
    bounded recovery period; other goals remain eligible. Stable ID breaks
    ties. No-intervention remains valid.
    """
    if final.turn_index != previous.turn_index + 1 or director_cooldown_active(final):
        return ()
    entities = definitions(world)
    if not 1 <= len(entities) + len(grant_definitions(world)) <= MAX_DEFINITIONS:
        return ()
    grants = grant_proposals(world, final)
    paired = paired_keys(world)
    pairs = {p.payload.opportunity_id: p for p in pair_proposals(world, final)}
    legal = []
    for entity in entities:
        key = entity.ref.id
        if not open_legal(world, final, key):
            continue
        _, spec, _ = config_for(world, key)
        legal.append((key, entity, spec))
    if not legal:
        return order_director_candidates(director_style, grants, world)
    progress = _fresh_progress(world, previous, final, patterns, primary_event_ids)
    recovery = _recovering_goals(world, previous, final, primary_event_ids, delta, receipts)
    obstruction = _fresh_obstruction(world, previous, final, patterns, primary_event_ids,
                                     delta, receipts)
    # Both progress and recovery suppression take precedence over ranking,
    # even when another plan on the same goal is obstructed. Fresh verified
    # obstruction ranks first; otherwise a retained blocked/paused goal thread
    # ranks ahead of ordinary legal candidates. This changes ordering only.
    thread_rows = summarize_goal_threads(build_story_graph(world, final))
    stalled_goals = {row.goal_key for row in thread_rows
                     if row.lifecycle_state == "stalled"}
    withheld = progress | recovery
    def priority(item):
        key, _, spec = item
        goal_key = (spec.goal_character_id, spec.goal_id)
        return (goal_key not in obstruction, goal_key not in stalled_goals, key)

    proposals = []
    digest = snapshot_digest(final)
    for key, entity, spec in sorted(legal, key=priority):
        if (spec.goal_character_id, spec.goal_id) in withheld:
            continue
        if key in paired:
            pair = pairs.get(key)
            if pair is not None:
                proposals.append(pair)
            continue
        action_id = event_id(key, final.turn_index)
        proposals.append(ActionProposal(
            action_id=action_id, proposal_id=action_id, action_kind="system.opportunity_open",
            target_refs=[entity.ref], location_ref=EntityRef(kind="location", id=spec.location_id),
            payload=OpportunityOpenPayload(opportunity_id=key, base_digest=digest),
        ))
    # Existing eligible story opportunities take deterministic precedence;
    # the same bounded fake director may choose either kind or no intervention.
    return order_director_candidates(director_style, tuple(proposals) + grants, world)


def select_opportunity(world, previous, final, patterns, primary_event_ids, *,
                       delta=None, receipts=None, director_style="balanced"):
    """Choose at most one proposal from the ranked legal pool; F3 settles it."""
    candidates = ranked_opportunity_candidates(
        world, previous, final, patterns, primary_event_ids,
        delta=delta, receipts=receipts, director_style=director_style,
    )
    if not local_director_choice_allowed(director_style, patterns, candidates, world):
        return None
    return candidates[0] if candidates else None


DIRECTOR_QUESTION = "director_opportunity"
NO_INTERVENTION = "no_intervention"


async def select_jev_opportunity(world, final, candidates: tuple[ActionProposal, ...],
                                 runtime: SessionRuntimeMetadata, port: JevDecisionPort, *,
                                 creative_pair: ActionProposal | None = None,
                                 style: str = "balanced", patterns=()):
    """One separate director choice over legal proposals, never an executor.

    The actual coordinator awaits social first and invokes this seam once.
    No production director provider is constructed or injected by default.
    """
    if (not 1 <= len(candidates) <= MAX_DEFINITIONS
            or director_cooldown_active(final)
            or not local_director_choice_allowed(style, patterns, candidates, world)):
        return None
    digest = snapshot_digest(final)
    options = {}
    rows = []
    criteria = {NO_INTERVENTION: ("Do not introduce an external effect this turn."
                                 if any(isinstance(p.payload, (ResourceGrantPayload, ExternalPairPayload)) for p in candidates)
                                 else "Do not introduce an opportunity this turn.")}
    for rank, proposal in enumerate(candidates, 1):
        if isinstance(proposal.payload, OpportunityOpenPayload):
            key = proposal.payload.opportunity_id
            choice = "open:" + key
            if key in paired_keys(world) or not open_legal(world, final, key):
                return None
            _, spec, rule = config_for(world, key)
            label = rule.label
            row = {"duration_minutes": spec.duration_minutes}
        elif isinstance(proposal.payload, ExternalPairPayload):
            if proposal not in pair_proposals(world, final):
                return None
            _, spec, _, _, attr, consumer, _ = grant_config(
                world, proposal.payload.grant_id, proposal.payload.opportunity_id)
            choice = "pair:" + proposal.payload.grant_id
            if is_composable(spec):
                choice += ":" + proposal.payload.opportunity_id
                # The shared choice parser bounds probability keys to 64
                # characters. Keep short IDs readable; long references use
                # the already snapshot-bound proposal's compact digest alias.
                # options below rejects any duplicate alias rather than guessing.
                if len(choice) > 64:
                    choice = "pair:" + proposal.proposal_id[-59:]
            _, opening, claim = config_for(world, proposal.payload.opportunity_id)
            if isinstance(spec, ComposableResourceDebitConfig):
                choice = "debit-" + choice
                if len(choice) > 64:
                    choice = "debit-pair:" + proposal.proposal_id[-53:]
                label = f"{claim.label}; {attr.label} -{spec.amount}; blocks {consumer.label}"[:240]
                row = {"effect": "resource_debit_pair", "amount": spec.amount,
                       "duration_minutes": opening.duration_minutes}
            else:
                label = f"{claim.label}; {attr.label} +{spec.amount}; enables {consumer.label}"[:240]
                row = {"effect": "external_pair", "amount": spec.amount,
                       "duration_minutes": opening.duration_minutes}
        elif isinstance(proposal.payload, ResourceGrantPayload):
            key = proposal.payload.grant_id
            choice = "grant:" + key
            if grant_proposals(world, final) != (proposal,):
                return None
            entity, spec, _, _, attr, rule, _ = grant_config(world, key)
            if isinstance(spec, ResourceDebitConfig):
                choice = "debit:" + key
                label = f"{entity.name}: {attr.label} -{spec.amount}; blocks {rule.label}"[:240]
                row = {"effect": "resource_debit", "amount": spec.amount}
            else:
                label = f"{entity.name}: {attr.label} +{spec.amount}; enables {rule.label}"[:240]
                row = {"effect": "resource_grant", "amount": spec.amount}
        else:
            return None
        if choice in options or proposal.payload.base_digest != digest:
            return None
        options[choice] = proposal
        # No social batch, private memory, raw events, player prose or credentials.
        rows.append({"choice_id": choice, "local_rank": rank, "label": label, **row})
        criteria[choice] = label
    if background_jev_attempted(runtime, final.turn_index):
        record("director_port", "duplicate_attempt")
        if any(entry.turn_index == final.turn_index and entry.task_type == "director_selection"
               for entry in runtime.usage_ledger):
            return None
        return candidates[0]  # social has priority, deterministic local fallback
    if not port.configured:
        record("director_port", "disabled")
        return candidates[0]
    state = {"turn_index": final.turn_index, "candidates": rows, "director_style": style,
             "director_policy": director_policy_context(final, patterns, candidates, style, world=world)}
    # Only an exact, already validated candidate may be suggested. It adds no
    # choice, authority, private context, or additional attempt; local ranking
    # remains unchanged if this evaluation is not admitted.
    if creative_pair is not None and isinstance(creative_pair.payload, ExternalPairPayload):
        matched = [choice for choice, candidate in options.items() if candidate == creative_pair]
        if len(matched) == 1:
            state["creative_pair_suggestion"] = matched[0]
    questions = {DIRECTOR_QUESTION: {
        "type": "choice",
        "instructions": (f"Player pacing style: {style}. Treat it only as a ranking preference; never force hardship or character outcomes. "
                         + ("Choose one eligible optional external intervention or no intervention. "
                            if any(isinstance(p.payload, (ResourceGrantPayload, ExternalPairPayload)) for p in candidates)
                            else "Choose one eligible optional opportunity or no intervention. ")) +
                        "Use only supplied IDs. Do not decide character actions or outcomes.",
        "criteria": criteria,
    }}
    if "creative_pair_suggestion" in state:
        questions[DIRECTOR_QUESTION]["instructions"] += (
            " The creative_pair_suggestion is an optional candidate preference, not a fact or command; "
            "you may select another eligible ID or no_intervention."
        )
    try:
        prepare_jev_batch(state, questions)
    except ValueError:
        record("director_port", "invalid_request")
        return None
    budget = check_runtime_budget(
        runtime.budget, "jev",
        json.dumps({"state": state, "questions": questions}, ensure_ascii=False, separators=(",", ":")),
        96, reserve_story_budget=True, purpose="director_selection",
    )
    if not budget.allowed:
        record("director_port", "budget_denied")
        return None
    # One sequential invocation, with no retry or recursive dispatch.
    record("director_port", "attempted", 1)
    turn_index = final.turn_index
    try:
        result = await port.evaluate(state, questions)
        if not isinstance(result, JevResult):
            raise ValueError("invalid director response")
    except Exception as error:
        from app.services.model_attempts import AttemptAdmissionError
        if isinstance(error, AttemptAdmissionError):
            record("director_port", "budget_denied")
            return None
        record_port_error("director_port", error)
        append_runtime_usage(runtime, turn_index=turn_index, provider="jev",
                             task_type="director_selection", model=port.model, usage=getattr(error, "eden_attempt_usage", None),
                             estimated_cost_usd=budget.estimated_cost_usd)
        return None
    record("director_port", "received")
    append_runtime_usage(runtime, turn_index=turn_index, provider="jev",
                         task_type="director_selection", model=result.model, usage=result.usage,
                         estimated_cost_usd=budget.estimated_cost_usd)
    if final.turn_index != turn_index or snapshot_digest(final) != digest:
        record("director_port", "not_due_or_stale")
        return None
    answer = result.answers.get(DIRECTOR_QUESTION) if isinstance(result.answers, dict) else None
    selected, confidence, _ = read_choice_answer(answer)
    if selected == NO_INTERVENTION:
        return None
    # The shared legacy parser clamps numeric confidence. For this new
    # director contract, malformed or out-of-range confidence must not select
    # a world-changing proposal, even if a fallback probability is present.
    raw_confidence = answer.get("confidence") if isinstance(answer, dict) else None
    if isinstance(answer, dict) and "confidence" not in answer:
        probabilities = answer.get("probabilities")
        raw_confidence = probabilities.get(selected) if isinstance(probabilities, dict) else None
    if (selected not in options or type(raw_confidence) not in (int, float)
            or not 0 <= raw_confidence <= 1 or confidence < 0.75):
        record("director_port", "invalid_response")
        return None
    proposal = options[selected]
    if isinstance(proposal.payload, ExternalPairPayload):
        return proposal if proposal in pair_proposals(world, final) else None
    if isinstance(proposal.payload, ResourceGrantPayload):
        return proposal if grant_proposals(world, final) == (proposal,) else None
    return proposal if (proposal.payload.opportunity_id not in paired_keys(world)
                        and open_legal(world, final, proposal.payload.opportunity_id)) else None
