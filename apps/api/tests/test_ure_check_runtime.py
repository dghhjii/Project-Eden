"""Real world/RulePackage/U02/U03 conversion and detached U04 verification.

No fake shared schemas, provider calls, or actual gameplay authority claimed.
"""
from copy import deepcopy
from dataclasses import replace
from fractions import Fraction
from hashlib import sha256

import pytest

from app.domain.actions import ActionRequest, ActionProposal, RuleActionPayload
from app.domain.entities import EntityRef
from app.schemas import WorldDefinition, WorldState
from app.services import ure_check_grades
from app.services.state_engine import create_initial_world_state
from app.services.ure_math import Quantity, Probability
from app.services.ure_check_runtime import (
    BOTTLENECK_POLICY, ChannelBinding, ReviewedGradedBinding, ReachableBranch,
    prepare_graded_runtime, resolve_preflighted_graded_runtime, verify_graded_runtime,
)
from app.services.world_profile import resolve_world_profile
from app.services.rule_engine import resolve_layered_projection, resolve_objective_check
from test_mixed_attributes import layered_world, scale_definition
from test_ure_initialization_review import api, review_fixture, edit_plan, confirm, ok

SCOPE = ("saved", "synthetic-save")
ATTEMPT = "synthetic-turn-1-practice"
REVIEW = sha256(b"synthetic reviewed private grade mapping").hexdigest()


def context(world=None, state=None, *, mode="stochastic", channels=None):
    world = layered_world() if world is None else world
    state = create_initial_world_state(world) if state is None else state
    loc = EntityRef(kind="location", id=state.current_location_id)
    req = ActionRequest(action_id="action-1", intent="练习", actor_ref=EntityRef(kind="character", id="lyra"),
                        requested_by="player", expected_turn_index=state.turn_index,
                        location_ref=loc, rule_version=1)
    prop = ActionProposal(proposal_id="proposal-1", action_id=req.action_id,
                          action_kind="player.rule", location_ref=loc,
                          payload=RuleActionPayload(rule_id="practice"))
    binding = ReviewedGradedBinding(world.id, "practice", mode, BOTTLENECK_POLICY,
                      channels or (ChannelBinding("practice", 40),), REVIEW)
    return world, state, req, prop, binding


def prepare(args, **kwargs):
    return prepare_graded_runtime(*args, scope=kwargs.pop("scope", SCOPE),
                                  attempt_id=kwargs.pop("attempt_id", ATTEMPT), **kwargs)


def branch_evidence(prepared):
    # Synthetic correlation inputs only: tests do NOT claim real three-grade
    # effect/cost/time F2 preflight (controller-owned pending public recipe).
    return tuple(ReachableBranch(g, sha256(("fictional-preflight:"+g).encode()).hexdigest())
                 for g in prepared.probe.distribution.reachable()) if prepared.probe.distribution else ()


def resolve(args, branches=None, **kwargs):
    branches = branch_evidence(prepare(args, **kwargs)) if branches is None else branches
    return resolve_preflighted_graded_runtime(*args, scope=kwargs.pop("scope", SCOPE),
                 attempt_id=kwargs.pop("attempt_id", ATTEMPT), branches=branches, **kwargs)


def verify(receipt, args, branches=None, **kwargs):
    branches = branch_evidence(prepare(args, **kwargs)) if branches is None else branches
    return verify_graded_runtime(receipt, *args, scope=kwargs.pop("scope", SCOPE),
                    attempt_id=kwargs.pop("attempt_id", ATTEMPT), branches=branches, **kwargs)


def fraction(q):
    return Fraction(q.mantissa, q.scale)


def test_real_layered_post_cap_and_u01_factors_once_no_draw(monkeypatch):
    args = context()
    world, state, *_ = args
    policy = world.world_bible.mechanics["actions"]["practice"]["objective_check"]
    policy["layered_attributes"]["capability_cap"] = 75
    policy["compatibility_bp"] = 8000
    policy["efficiency_bp"] = 9000
    before = state.model_dump_json()
    def forbidden(*a, **k):
        pytest.fail("preview cannot sample")
    monkeypatch.setattr(ure_check_grades, "sample_replay", forbidden)
    actual = prepare(args)
    package = resolve_world_profile(world.world_bible).rule_package
    rule = package.actions["practice"]
    values = state.entity_attributes["character:lyra"]
    projection = resolve_layered_projection(package, rule.objective_check, values,
                                            location_id=state.current_location_id)
    assert projection.capability == 75
    assert actual.channels[0].post_cap == projection.effective
    channel = actual.check.channels[0]
    assert fraction(channel.effective) == Fraction(75, 10)*Fraction(9, 10)*Fraction(8, 10)
    assert fraction(channel.partial_difficulty) == 4
    assert fraction(channel.success_difficulty) == Fraction(72, 10)
    original = resolve_objective_check(package, rule, values, location_id=state.current_location_id)
    grade_chance = actual.probe.channels[0].at_least_success
    assert Fraction(grade_chance.numerator, grade_chance.denominator) == Fraction(
        original.probability.numerator, original.probability.denominator)
    assert state.model_dump_json() == before


def test_real_reviewed_named_initialization_values_are_consumed_without_reset(api, monkeypatch):
    draft, world, plan, mock = review_fixture(api, monkeypatch)
    pending = ok(edit_plan(api, draft, world, plan))
    saved = ok(confirm(api, pending))
    actual_world = WorldDefinition.model_validate(saved["world"])
    state = WorldState.model_validate(saved["world_state"])
    args = context(actual_world, state)
    assert state.entity_attributes["character:lyra"]["aptitude"] == 60
    a = prepare(args, scope=("saved", saved["session_id"]))
    package = resolve_world_profile(actual_world.world_bible).rule_package
    projection = resolve_layered_projection(package, package.actions["practice"].objective_check,
                  state.entity_attributes["character:lyra"], location_id=state.current_location_id)
    assert a.channels[0].post_cap == projection.effective
    assert projection.base_ticks == 60
    changed = state.model_copy(deep=True)
    changed.entity_attributes["character:lyra"]["aptitude"] = 61
    b = prepare(context(actual_world, changed), scope=("saved", saved["session_id"]))
    assert a.identity.snapshot_digest != b.identity.snapshot_digest
    assert fraction(b.channels[0].post_cap) > fraction(a.channels[0].post_cap)
    assert state.entity_attributes["character:lyra"]["aptitude"] == 60
    assert len(mock.calls) == 1


def test_typed_multichannel_permutation_and_distinct_scale_binding():
    world = layered_world()
    raw = world.world_bible.mechanics
    second = deepcopy(raw["actions"]["practice"])
    second["objective_check"].pop("layered_attributes")
    second["objective_check"].update(capability_attribute="capacity", unit="volume",
                      difficulty=12, efficiency_bp=10000, compatibility_bp=10000)
    raw["actions"]["capacity-check"] = second
    args = context(world, channels=(ChannelBinding("practice", 40),
                                    ChannelBinding("capacity-check", 6)))
    actual = prepare(args)
    by_key = {c.key: c for c in actual.check.channels}
    assert fraction(by_key["capacity-check"].effective) == 20
    assert fraction(by_key["capacity-check"].success_difficulty) == 24
    reverse = (*args[:-1], replace(args[-1], channels=tuple(reversed(args[-1].channels))))
    assert prepare(reverse) == actual
    duplicate = deepcopy(raw["actions"]["practice"])
    raw["actions"]["duplicate-study"] = duplicate
    with pytest.raises(ValueError):
        prepare(context(world, channels=(ChannelBinding("practice", 40),
                                         ChannelBinding("duplicate-study", 40))))


@pytest.mark.parametrize("change", ["gate", "compatibility"])
def test_known_gate_blocks_without_sampling_or_branch_evidence(monkeypatch, change):
    args = context()
    if change == "gate":
        args[1].entity_attributes["character:lyra"]["permitted"] = False
    else:
        args[0].world_bible.mechanics["actions"]["practice"]["objective_check"]["compatibility_bp"] = 0
    def forbidden(*a, **k):
        pytest.fail("known blocked check cannot sample")
    monkeypatch.setattr(ure_check_grades, "sample_replay", forbidden)
    a = prepare(args)
    assert a.probe.status == "blocked" and a.probe.distribution is None
    result = resolve(args, ())
    assert result.receipt.grade is None and result.receipt.sample is None
    assert verify(result, args, ()) == result


@pytest.mark.parametrize("fault", ["missing", "unowned", "bad_condition", "unknown_location",
                                  "missing_actor", "wrong_actor", "stale_turn", "target",
                                  "participant", "foreign_world", "unknown_rule", "inverted",
                                  "invalid_scale", "untyped"])
def test_invalid_inputs_fail_before_draw(monkeypatch, fault):
    world, state, req, prop, binding = context()
    values = state.entity_attributes["character:lyra"]
    if fault == "missing":
        del values["aptitude"]
    elif fault == "unowned":
        values["owned_tool"] = False
    elif fault == "bad_condition":
        values["readiness"] = 20001
    elif fault == "unknown_location":
        state.current_location_id = "absent"
    elif fault == "missing_actor":
        del state.entity_attributes["character:lyra"]
    elif fault == "wrong_actor":
        req = req.model_copy(update={"actor_ref": EntityRef(kind="character", id="mira")})
    elif fault == "stale_turn":
        state.turn_index += 1
    elif fault == "target":
        target = EntityRef(kind="character", id="mira")
        req = req.model_copy(update={"target_refs": [target]})
        prop = prop.model_copy(update={"target_refs": [target]})
    elif fault == "participant":
        req = req.model_copy(update={"participant_refs": [EntityRef(kind="character", id="mira")]})
    elif fault == "foreign_world":
        binding = replace(binding, world_id="foreign")
    elif fault == "unknown_rule":
        binding = replace(binding, channels=(ChannelBinding("practice", 40), ChannelBinding("unknown", 0)))
    elif fault == "inverted":
        binding = replace(binding, channels=(ChannelBinding("practice", 100),))
    elif fault == "invalid_scale":
        world.world_bible.mechanics["attributes"]["aptitude"]["attribute_scale"]["scale_version"] = 2
    else:
        world.world_bible.mechanics["actions"]["practice"]["objective_check"].pop("layered_attributes")
        world.world_bible.mechanics["attributes"]["aptitude"].pop("attribute_scale")
    def forbidden(*a, **k):
        pytest.fail("invalid input cannot sample")
    monkeypatch.setattr(ure_check_grades, "sample_replay", forbidden)
    with pytest.raises(ValueError):
        prepare((world, state, req, prop, binding))


def test_reachable_preflight_exact_set_and_deterministic_no_draw(monkeypatch):
    args = context(mode="deterministic")
    p = prepare(args)
    branches = branch_evidence(p)
    assert len(branches) == 1
    def forbidden(*a, **k):
        pytest.fail("singleton must not sample")
    monkeypatch.setattr(ure_check_grades, "sample_replay", forbidden)
    with pytest.raises(ValueError):
        resolve(args, ())
    with pytest.raises(ValueError):
        resolve(args, branches+branches)
    receipt = resolve(args, branches)
    assert receipt.receipt.grade == branches[0].grade and receipt.receipt.sample is None
    assert verify(receipt, args, branches) == receipt


def test_stochastic_receipt_recomputed_and_forgery_rejected():
    args = context()
    prepared = prepare(args)
    branches = branch_evidence(prepared)
    assert len(branches) == 3
    receipt = resolve(args, branches)
    assert receipt.receipt.sample is not None
    assert receipt == resolve(args, tuple(reversed(branches)))
    assert verify(receipt, args, branches) == receipt
    for altered in (replace(receipt, commitment="0"*64),
                    replace(receipt, receipt=replace(receipt.receipt, grade="partial"
                        if receipt.receipt.grade != "partial" else "success"))):
        with pytest.raises(ValueError):
            verify(altered, args, branches)
    for kwargs in ({"scope": ("saved", "other")}, {"scope": ("ephemeral", "ephemeral")},
                   {"attempt_id": "new-attempt"}):
        with pytest.raises(ValueError):
            verify(receipt, args, branches, **kwargs)
    changed = (replace(branches[0], settlement_digest="0"*64), *branches[1:])
    with pytest.raises(ValueError):
        verify(receipt, args, changed)
    with pytest.raises(ValueError):
        resolve(args, branches[:-1])


def test_raw_changes_configuration_changes_and_clock_change_rebind():
    args = context()
    original = resolve(args)
    world, state, req, prop, binding = args
    for change in ("raw", "cost", "clock", "scale", "review"):
        w, s = world.model_copy(deep=True), state.model_copy(deep=True)
        b = binding
        if change == "raw":
            s.entity_attributes["character:lyra"]["energy"] -= 1
        elif change == "cost":
            w.world_bible.mechanics["actions"]["practice"]["costs"][0]["value"] = -4
        elif change == "clock":
            s.minute_of_day += 1
        elif change == "scale":
            w.world_bible.mechanics["attributes"]["aptitude"]["attribute_scale"]["reference_ticks"] += 1
        else:
            b = replace(binding, review_digest="0"*64)
        new = (w, s, req, prop, b)
        p = prepare(new)
        assert p.identity != original.prepared.identity
        with pytest.raises(ValueError):
            verify(original, new)


def test_policy_explicit_and_ephemeral_scope_replay():
    args = context()
    with pytest.raises(ValueError):
        replace(args[-1], probability_policy="universal-min")
    a = resolve(args, scope=("ephemeral", "ephemeral"))
    assert a.identity.scope_kind == "ephemeral"
    assert verify(a, args, scope=("ephemeral", "ephemeral")) == a
    with pytest.raises(ValueError):
        prepare(args, scope=("ephemeral", "invented-save"))
