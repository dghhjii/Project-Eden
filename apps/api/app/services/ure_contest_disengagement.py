"""Trusted, bounded U05 player disengagement. No positive-time solver change.

Only an already-started, non-objective-terminal reviewed fixed engagement may
be withdrawn from. F8/F2/F3 and SQL independently bind the decision. The
existing reviewed system entity holds a versioned durable closure marker.
No automatic reentry, surrender, winner, movement or new encounter policy.
"""
from dataclasses import asdict
from app.domain.entities import ComponentInstance, EntityState
from app.services.ure_contest_review_binding import RECORD_REF, read_contest_review_record
from app.services.ure_contest_settlement import _prepare
from app.services.ure_contest_adapter import build_contest_candidate
from app.services.world_profile import resolve_world_profile

OPTION_ID = "ure2-contest-disengage"
LABEL = "退出当前对抗"
COMPONENT = "eden_ure_contest_disengagement"


def withdrawal_identity(package):
    """A deterministic synthetic choice disjoint from all authored IDs and labels.

    Preserve the original pair unless occupied. The immutable reviewed package
    determines the same pair at issue, resolution and SQL re-admission. The
    option ID/revision/target still provide the actual selection authority.
    """
    used_labels = {rule.label.strip().casefold() for rule in package.actions.values()}
    # Each of the two finite sets can occupy at most len(actions) candidates.
    option_id = next(candidate for i in range(len(package.actions) + 1)
                     if (candidate := OPTION_ID if i == 0 else f"{OPTION_ID}-{i}")
                     not in package.actions)
    label = next(candidate for i in range(len(package.actions) + 1)
                 if (candidate := LABEL if i == 0 else f"{LABEL}（系统选项 {i}）")
                 .strip().casefold() not in used_labels)
    return option_id, label


def _require(ok, message):
    if not ok:
        raise ValueError(message)


def closure_state(rule_id, actor_key, target_key, turn_index):
    return EntityState(ref=RECORD_REF, components={COMPONENT: ComponentInstance(
        type_id=COMPONENT, schema_version=1, data={
            "version": 1, "rule_id": rule_id, "actor_key": actor_key,
            "target_key": target_key, "turn_index": turn_index,
            "decision": "player_disengaged",
        })})


def read_closure(world, state):
    rows = [item for item in state.entity_states if COMPONENT in item.components]
    if not rows:
        return None
    record = read_contest_review_record(world)
    _require(len(rows) == 1 and record is not None, "unexpected contest closure")
    data = rows[0].components[COMPONENT].data
    index = data.get("turn_index")
    _require(type(index) is int and 1 <= index <= state.turn_index,
             "invalid contest closure revision")
    config = record.plan.config
    expected = closure_state(config.rule_id, config.actor.entity_key, config.target.entity_key, index)
    # Compare canonical typed record, including component version and all keys.
    import json
    _require(json.dumps(rows[0].model_dump(mode="json"), sort_keys=True) ==
             json.dumps(expected.model_dump(mode="json"), sort_keys=True),
             "invalid contest closure")
    return expected


def settle_disengagement(world, state, binding, request, proposal, *, scope):
    """Recompute the existing zero-time core decision, then its one legal marker.

    The caller supplies the trusted selection; this helper grants no permission.
    Protected counter history is additionally checked under the actual SQL lock.
    """
    package, normalized, owners = _prepare(world, state, binding, request, proposal, scope, True)
    _require(read_closure(world, state) is None
             and not any(item.ref == RECORD_REF for item in state.entity_states),
             "reviewed engagement already closed or closure slot occupied")
    _require(any(state.entity_attributes[owner][key] != package.attributes[key].default
                 for owner, keys in owners.items() for key in keys),
             "no previously executed contest stage")
    candidate = build_contest_candidate(world, state, binding, request, normalized,
        scope=scope, attempt_id=request.action_id, disengage=True)
    result = candidate.result
    _require(not any(all(ch.progress >= ch.goal for ch in side.channels)
                     for side in (result.before.actor, result.before.target)),
             "objective-terminal contest cannot be withdrawn")
    _require(result.outcome == "disengaged" and result.stop_reason == "authorized_decision"
             and result.minutes == 0 and not result.steps and result.identity_digest is None
             and result.actor_after == result.before.actor and result.target_after == result.before.target
             and {(w.entity_key, w.attribute) for w in candidate.writes}
                 == {(owner, key) for owner, keys in owners.items() for key in keys}
             and all(w.before == w.after for w in candidate.writes),
             "disengagement is not a numerical settlement")
    detached = state.model_copy(deep=True)
    detached.entity_states.append(closure_state(binding.rule_id, binding.actor.entity_key,
                                                binding.target.entity_key, state.turn_index + 1))
    return detached, candidate


def verify_disengagement(candidate, candidate_state, world, state, binding, request, proposal, *, scope):
    detached, actual = settle_disengagement(world, state, binding, request, proposal, scope=scope)
    import json
    def exact(a, b):
        return json.dumps(a, sort_keys=True, allow_nan=False) == json.dumps(b, sort_keys=True, allow_nan=False)
    _require(type(candidate) is type(actual) and exact(asdict(candidate), asdict(actual))
             and exact(detached.model_dump(mode="json"), candidate_state.model_dump(mode="json")),
             "disengagement candidate mismatch")
    return detached, actual
