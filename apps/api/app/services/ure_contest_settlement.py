"""Private U05 settlement boundary; caller authenticates review and deployment.

No model/public payload grants permission. No clock, event, lifecycle, or DB
mutation. F2 builds a detached state; F3 independently recomputes it from the
original trusted state and consumes the returned duration exactly once.
"""
from __future__ import annotations

import json

from app.domain.actions import ActionProposal, ActionRequest, RuleActionPayload
from app.schemas import WorldDefinition, WorldState
from app.services.rule_engine import (
    DirectedContestActionRule, RuleError, validate_layered_values,
)
from app.services.ure_contest_adapter import (
    ContestBinding, ContestCandidate, CounterWrite, SideBinding,
    build_contest_candidate, verify_contest_candidate,
)
from app.services.ure_cohort_initialization import (
    is_cohort_promotion_rule, read_cohort_record,
)
from app.services.opportunity_rules import is_opportunity_rule
from app.services.world_profile import resolve_world_profile


def _require(ok, reason):
    if not ok:
        raise RuleError(reason)


def _exact_json(value):
    # Python equality alone treats True == 1 and 1 == 1.0. Preserve types.
    return json.dumps(value, ensure_ascii=True, sort_keys=True,
                      separators=(",", ":"), allow_nan=False)


def _roles(side):
    _require(type(side) is SideBinding, "typed directed contest side required")
    keys = [side.credits]
    for channel in side.channels:
        keys.extend((channel.progress, channel.protection, channel.carry))
    _require(len(keys) == len(set(keys)), "aliased directed contest write roles")
    return set(keys)


def _prepare(world, state, binding, request, proposal, scope, disengage):
    _require(isinstance(world, WorldDefinition) and isinstance(state, WorldState)
             and type(binding) is ContestBinding and type(request) is ActionRequest
             and type(proposal) is ActionProposal and type(disengage) is bool,
             "typed trusted directed contest inputs required")
    _require(type(scope) is tuple and len(scope) == 2
             and scope[0] in ("saved", "ephemeral")
             and type(scope[1]) is str and 1 <= len(scope[1]) <= 256
             and scope[1].isprintable() and bool(scope[1].strip())
             and (scope[0] != "ephemeral" or scope[1] == "ephemeral"),
             "directed contest requires a trusted save scope")
    package = resolve_world_profile(world.world_bible).rule_package
    _require(package is not None, "invalid directed contest package")
    rule = package.actions.get(binding.rule_id)
    _require(isinstance(rule, DirectedContestActionRule)
             and binding.world_id == world.id
             and not is_opportunity_rule(world, binding.rule_id)
             and not is_cohort_promotion_rule(world, binding.rule_id),
             "directed contest requires exclusive reserved rule")
    _require(isinstance(proposal.payload, RuleActionPayload)
             and proposal.payload.rule_id == binding.rule_id
             and request.requested_by == "player" and proposal.action_kind == "player.rule"
             and request.expected_turn_index == state.turn_index
             and request.intent == rule.label
             and request.action_id == proposal.action_id,
             "directed contest request mismatch")
    occurrence = f"turn-{state.turn_index + 1}-rule-{binding.rule_id.strip('-_')}"[:96]
    _require(request.action_id == occurrence, "directed contest attempt identity mismatch")
    params = proposal.payload.parameters
    _require(not params or (len(params) == 1 and params[0].key == "importance"
             and type(params[0].value) is int and 1 <= params[0].value <= 5),
             "directed contest parameters unsupported")
    # Same harmless metadata normalization as U04; neither parameters nor
    # model rationale can select deployment, time, counters or disengagement.
    proposal = proposal.model_copy(update={
        "payload": RuleActionPayload(rule_id=binding.rule_id)})
    owners = {binding.actor.entity_key: _roles(binding.actor),
              binding.target.entity_key: _roles(binding.target)}
    _require(len(owners) == 2
             and set.union(*owners.values()) == set(rule.directed_contest.counter_keys),
             "directed contest reservation must equal both side write roles")
    record = read_cohort_record(world)
    _require(record is None or record.plan.attribute_id not in rule.directed_contest.counter_keys,
             "directed contest counters cannot alias cohort source")
    # Validate all actual protected entities before any legacy default repair.
    entity_keys = {"character:" + c.id for c in world.world_bible.characters}
    entity_keys.update("faction:" + f.id for f in world.world_bible.factions)
    for key in entity_keys:
        validate_layered_values(package, state.entity_attributes.get(key, {}))
    members = set(owners)
    members.update(n.entity_key for side in (binding.actor, binding.target) for n in side.named)
    for key in members:
        values = state.entity_attributes.get(key, {})
        _require(key in entity_keys and set(values) == set(package.attributes),
                 "directed contest participant requires exact materialized attributes")
        for attr, value in values.items():
            package.attributes[attr].check(value)
    return package, proposal, owners


def _side_values(binding, side):
    _require(binding.entity_key == side.key, "directed contest side result mismatch")
    result = {binding.credits: side.credits}
    channels = {c.key: c for c in side.channels}
    _require(len(channels) == len(side.channels)
             and set(channels) == {c.key for c in binding.channels},
             "directed contest result channel mismatch")
    for channel in binding.channels:
        values = channels[channel.key]
        result.update({channel.progress: values.progress,
                       channel.protection: values.protection,
                       channel.carry: values.carry})
    return result


def _materialize(package, state, binding, owners, candidate):
    result = candidate.result
    _require(type(result.minutes) is int and 1 <= result.minutes <= binding.minutes
             and result.minutes == len(result.steps)
             and result.outcome in ("ongoing", "partial", "actor_objective",
                                    "target_objective", "mutual_objective", "stalemate"),
             "directed contest has no executed interval")
    expected = []
    for side, before, after in (
        (binding.actor, result.before.actor, result.actor_after),
        (binding.target, result.before.target, result.target_after),
    ):
        old, new = _side_values(side, before), _side_values(side, after)
        _require(set(old) == set(new) == owners[side.entity_key],
                 "directed contest incomplete write roles")
        for key in sorted(old):
            raw = state.entity_attributes[side.entity_key][key]
            _require(type(raw) is type(old[key]) is type(new[key]) is int
                     and raw == old[key], "directed contest original counter mismatch")
            package.attributes[key].check(new[key])
            expected.append(CounterWrite(side.entity_key, key, raw, new[key]))
    expected = tuple(sorted(expected, key=lambda w: (w.entity_key, w.attribute)))
    _require(type(candidate.writes) is tuple and len(candidate.writes) == len(expected)
             and all(type(w) is CounterWrite and type(w.before) is int
                     and type(w.after) is int for w in candidate.writes)
             and candidate.writes == expected,
             "directed contest write-set mismatch")
    _require(any(w.before != w.after for w in expected),
             "directed contest cannot accept unchanged settlement")
    detached = state.model_copy(deep=True)
    for write in expected:
        detached.entity_attributes[write.entity_key][write.attribute] = write.after
    for key in owners:
        validate_layered_values(package, detached.entity_attributes[key])
    # All non-counter facts, including original time, are retained exactly.
    # This is a candidate, not a persistent checkpoint or accepted occurrence.
    return detached, candidate


def settle_reviewed_contest(world, state, binding, request, proposal, *, scope, disengage=False):
    """Build detached bilateral counters only from trusted reviewed binding.

    Caller authenticates F5 review, current deployment and scope; this helper
    never derives approval from fingerprints or grants lifecycle authority.
    Zero-time disengagement/terminal/stalemate are not executed settlements.
    """
    package, normalized, owners = _prepare(
        world, state, binding, request, proposal, scope, disengage)
    candidate = build_contest_candidate(world, state, binding, request, normalized,
        scope=scope, attempt_id=request.action_id, disengage=disengage)
    return _materialize(package, state, binding, owners, candidate)


def verify_reviewed_contest(candidate, candidate_state, world, state, binding,
                            request, proposal, *, scope, disengage=False):
    """F3: independently replay original inputs, compare entire detached state."""
    package, normalized, owners = _prepare(
        world, state, binding, request, proposal, scope, disengage)
    expected = verify_contest_candidate(candidate, world, state, binding, request, normalized,
        scope=scope, attempt_id=request.action_id, disengage=disengage)
    detached, verified = _materialize(package, state, binding, owners, expected)
    _require(type(candidate_state) is WorldState
             and _exact_json(candidate_state.model_dump(mode="json"))
             == _exact_json(detached.model_dump(mode="json")),
             "directed contest detached state mismatch")
    return detached, verified
