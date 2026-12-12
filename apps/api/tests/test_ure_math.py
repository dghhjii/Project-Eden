"""U01-A exact math contract and backward compatibility, synthetic only."""
from dataclasses import replace
from fractions import Fraction
from itertools import product

import pytest

from app.services.ure_math import (
    BASIS_POINTS, MAX_MANTISSA, MAX_SCALE, MAX_PROBABILITY_DENOMINATOR,
    MAX_REPLAY_BLOCKS, REPLAY_BLOCK_BYTES, REPLAY_ALGORITHM, Probability, Quantity,
    ReplayIdentity, integrate_rate, sample_replay,
)
from app.services.objective_resolution import ObjectiveCheckSpec, compute_check
from app.services.objective_work import ObjectiveWorkSpec, compute_work
from app.services.objective_contest import ContestSideSpec
from test_objective_resolution import check_config
from test_objective_work import work_config
from test_objective_contest import side


def test_scaling_and_exact_comparison_against_rational_reference():
    for base, left, right in product(
        (0, 1, 7, 10 ** 9), (0, 1, 9999, 10000, 20000),
        (0, 1, 5001, 10000, 20000),
    ):
        result = Quantity(base, 1, "tick").scaled(left, right)
        exact = Fraction(base * left * right, BASIS_POINTS ** 2)
        assert Fraction(result.mantissa, result.scale) == exact
        assert result.floor() == exact.numerator // exact.denominator
        for threshold in (0, 1, 10 ** 9):
            assert result.at_least(Quantity(threshold, 1, "tick")) is (exact >= threshold)


@pytest.mark.parametrize("value", [-1, True, 1.0, float("nan"), float("inf"), MAX_MANTISSA + 1])
def test_reject_invalid_mantissa(value):
    with pytest.raises(ValueError):
        Quantity(value, 1, "tick")


@pytest.mark.parametrize("scale", [0, 2, True, 1.0, MAX_SCALE * 10])
def test_reject_invalid_scale(scale):
    with pytest.raises(ValueError):
        Quantity(1, scale, "tick")


@pytest.mark.parametrize("unit", ["", "two units", "字", "x" * 25, None])
def test_reject_invalid_unit(unit):
    with pytest.raises(ValueError):
        Quantity(1, 1, unit)


@pytest.mark.parametrize("factor", [-1, True, 1.0, 20001, float("nan")])
def test_reject_invalid_factor_even_if_base_is_zero(factor):
    with pytest.raises(ValueError):
        Quantity(0, 1, "tick").scaled(factor)


def test_no_implicit_cross_unit_and_precision_or_overflow():
    with pytest.raises(ValueError):
        Quantity(100, 10, "kg").at_least(Quantity(10, 1, "litre"))
    with pytest.raises(ValueError):
        Quantity(1, MAX_SCALE, "tick").scaled(1)
    with pytest.raises(ValueError):
        Quantity(MAX_MANTISSA, 1, "tick").scaled(10000)
    with pytest.raises(ValueError):
        Quantity(1, 1, "tick").scaled()
    with pytest.raises(ValueError):
        Quantity(1, 1, "tick").scaled(1, 1, 1, 1, 1)
    assert Quantity(100, 10, "kg").at_least(Quantity(10, 1, "kg"))
    assert not Quantity(99, 10, "kg").at_least(Quantity(10, 1, "kg"))


@pytest.mark.parametrize("mantissa,scale", [(0, 1), (1, 10), (7, 100), (31, 10), (10 ** 9, 1)])
def test_partitioned_interval_is_exact(mantissa, scale):
    rate = Quantity(mantissa, scale, "tick")
    whole = integrate_rate(rate, 720)
    output = remainder = 0
    for duration in (0, 1, 17, 99, 1, 602):
        step = integrate_rate(rate, duration, remainder=remainder)
        output += step.whole
        remainder = step.remainder
        assert step.unit == "tick" and step.scale == scale
    assert (output, remainder) == (whole.whole, whole.remainder)
    assert output * scale + remainder == mantissa * 720


@pytest.mark.parametrize("minutes,remainder", [(-1, 0), (721, 0), (True, 0), (1.0, 0),
                                               (1, -1), (1, 10), (1, True)])
def test_reject_invalid_interval(minutes, remainder):
    with pytest.raises(ValueError):
        integrate_rate(Quantity(3, 10, "tick"), minutes, remainder=remainder)


def test_integration_overflow_fails_closed():
    with pytest.raises(ValueError):
        integrate_rate(Quantity(MAX_MANTISSA, 1, "tick"), 2)


def test_actual_legacy_check_solver_preserves_exact_trace_and_zero_semantics():
    for capability, difficulty, efficiency, compatibility in product(
        (0, 1, 81, 10 ** 9), (0, 1, 73, 10 ** 9),
        (0, 9876, 20000), (0, 12345, 20000),
    ):
        spec = ObjectiveCheckSpec.model_validate(check_config(
            difficulty=difficulty, efficiency_bp=efficiency, compatibility_bp=compatibility))
        result = compute_check(spec, capability, unit=spec.unit, value_source="snapshot")
        numerator = capability * efficiency * compatibility
        assert result.effective_numerator == numerator
        assert result.success is (numerator >= difficulty * 100_000_000)
        assert "URE Check-v1/" in result.public_summary()
        assert spec.source_note not in result.public_summary()


def test_actual_legacy_work_solver_preserves_integer_rate_capacity_and_inputs():
    spec = ObjectiveWorkSpec.model_validate(work_config(base_rate=80, efficiency_bp=7500,
                                                        compatibility_bp=12500))
    for energy, progress, minutes in product((0, 1, 100), (0, 73, 100), (1, 17, 720)):
        before = {"progress": progress, "energy": energy}
        result = compute_work(spec, before, output_max=100, requested_minutes=minutes)
        expected_minutes = min(minutes, energy, (100 - progress + 74) // 75)
        assert result.minutes == expected_minutes
        assert dict(result.after) == {"progress": min(100, progress + 75 * expected_minutes),
                                      "energy": energy - expected_minutes}
        assert before == {"progress": progress, "energy": energy}


def test_actual_legacy_contest_scaling_preserves_single_cap_and_rounding():
    for count, cap, readiness, compatibility in product(
        (1, 10000), (0, 1, 10000), (0, 1, 7777, 10000), (0, 1, 10000),
    ):
        spec = ContestSideSpec.model_validate(side(
            cohort_count=count, participation_cap=cap, points_per_round=1000,
            compatibility_bp=compatibility))
        expected = min(count * readiness, cap * 10000) * 1000 * compatibility // 100_000_000
        assert spec.points_at_readiness(readiness) == expected


def test_scaling_factor_order_cannot_change_acceptance_or_zero():
    assert Quantity(MAX_MANTISSA, 1, "tick").scaled(20000, 0) == (
        Quantity(MAX_MANTISSA, 1, "tick").scaled(0, 20000))
    for left, right in ((1, 20000), (9999, 10000), (0, 10000)):
        value = Quantity(7, 1, "tick")
        assert value.scaled(left, right) == value.scaled(right, left)
    with pytest.raises(ValueError):
        Quantity(0, 1, "tick").scaled(0, 20001)


def test_legacy_probability_comparator_exact_for_all_draws():
    for percent, draw in product(range(101), range(100)):
        assert Probability(percent, 100).accepts(draw) is (draw < percent)


@pytest.mark.parametrize("a,d,exponent", [
    (0, 0, 1), (0, 1, 4), (1, 0, 4), (1, 1, 1), (1, 1, 4),
    (1, 10000, 4), (10000, 1, 4), (10 ** 9, 1, 4),
    (MAX_MANTISSA, 1, 4), (1, MAX_MANTISSA, 4),
])
def test_nonlinear_probability_exact_reference(a, d, exponent):
    capability = Quantity(a, 1, "skill")
    difficulty = Quantity(d, MAX_SCALE, "skill")
    chance = Probability.capability_ratio(capability, difficulty, exponent=exponent)
    scaled_a = a * MAX_SCALE
    expected = (Fraction(scaled_a ** exponent, scaled_a ** exponent + d ** exponent)
                if a or d else Fraction(0))
    assert Fraction(chance.numerator, chance.denominator) == expected
    assert chance.accepts(0) is (expected > 0)
    assert chance.accepts(chance.denominator - 1) is (expected == 1)


@pytest.mark.parametrize("exponent", [1, 2, 3, 4])
def test_ratio_monotonic_and_unit_scale_invariant(exponent):
    d = Quantity(2, 1, "skill")
    chances = [Probability.capability_ratio(Quantity(a, 10, "skill"), d, exponent=exponent)
               for a in range(21)]
    exact = [Fraction(x.numerator, x.denominator) for x in chances]
    assert exact == sorted(exact)
    assert exact[-1] == Fraction(1, 2)
    assert Probability.capability_ratio(Quantity(10, 10, "skill"), d, exponent=exponent) == (
        Probability.capability_ratio(Quantity(1, 1, "skill"), Quantity(20, 10, "skill"),
                                     exponent=exponent))


@pytest.mark.parametrize("numerator,denominator", [(-1, 1), (2, 1), (0, 0),
                                                 (True, 1), (0, 1.0), (0, 10 ** 200)])
def test_invalid_probability(numerator, denominator):
    with pytest.raises(ValueError):
        Probability(numerator, denominator)


@pytest.mark.parametrize("draw", [-1, 100, True, 1.0])
def test_invalid_probability_draw(draw):
    with pytest.raises(ValueError):
        Probability(50, 100).accepts(draw)


@pytest.mark.parametrize("exponent", [0, 5, True, 1.0])
def test_invalid_ratio_exponent(exponent):
    with pytest.raises(ValueError):
        Probability.capability_ratio(Quantity(1, 1, "skill"), Quantity(1, 1, "skill"),
                                     exponent=exponent)


def test_ratio_does_not_mix_channels():
    with pytest.raises(ValueError):
        Probability.capability_ratio(Quantity(1, 1, "skill"), Quantity(1, 1, "kg"))


def replay_identity():
    return ReplayIdentity("world-1", "saved", "save-1", "turn-7-rule-study",
                          "character:hero", "check", 2, "a" * 64, "b" * 64)


def test_replay_known_answer_and_equivalent_probability():
    # Independently pinned SHA-256 identity / SHAKE256 768-bit vector.
    identity = replay_identity()
    receipt = sample_replay(Probability(5, 13), identity)
    assert receipt.algorithm == REPLAY_ALGORITHM
    assert receipt.identity_digest == "fa357d3cec39be9d700a192f5baf8742aa9b8604388685be574b61f057368c2e"
    assert (receipt.numerator, receipt.denominator, receipt.draw,
            receipt.block_index, receipt.accepted) == (5, 13, 5, 0, False)
    assert receipt == sample_replay(Probability(10, 26), identity)
    assert receipt == sample_replay(Probability(5, 13), identity)


def test_replay_identity_binds_every_domain_and_has_no_separator_collision():
    identity = replay_identity()
    probability = Probability(7, 13)
    variants = [
        replace(identity, world_id="world-2"),
        replace(identity, scope_id="save-2"),
        replace(identity, scope_kind="ephemeral", scope_id="ephemeral"),
        replace(identity, attempt_id="turn-8-rule-study"),
        replace(identity, actor_key="character:other"),
        replace(identity, node_id="next"),
        replace(identity, formula_version=3),
        replace(identity, snapshot_digest="c" * 64),
        replace(identity, configuration_digest="d" * 64),
        replace(identity, world_id="a:b", scope_id="c"),
        replace(identity, world_id="a", scope_id="b:c"),
    ]
    receipts = [sample_replay(probability, item) for item in [identity, *variants]]
    assert len({item.identity_digest for item in receipts}) == len(receipts)
    for item, receipt in reversed(list(zip([identity, *variants], receipts))):
        assert sample_replay(probability, item) == receipt
        assert 0 <= receipt.draw < receipt.denominator


@pytest.mark.parametrize("field,value", [
    ("world_id", ""), ("scope_kind", "other"), ("scope_id", " " * 4),
    ("attempt_id", "a" * 257), ("actor_key", True), ("node_id", "x\n"),
    ("formula_version", 1), ("formula_version", True),
    ("snapshot_digest", "A" * 64), ("configuration_digest", "b" * 63),
])
def test_replay_rejects_invalid_identity(field, value):
    with pytest.raises(ValueError):
        replace(replay_identity(), **{field: value})


def test_ephemeral_identity_cannot_claim_saved_scope():
    with pytest.raises(ValueError):
        replace(replay_identity(), scope_kind="ephemeral")


def test_replay_endpoints_do_not_sample(monkeypatch):
    import app.services.ure_math as math_core

    def unexpected(*args):
        pytest.fail("deterministic endpoint must not sample a hash block")

    monkeypatch.setattr(math_core, "shake_256", unexpected)
    for chance, expected in ((Probability(0, 17), False), (Probability(17, 17), True)):
        sample = sample_replay(chance, replay_identity())
        assert sample.draw is None and sample.block_index is None
        assert sample.accepted is expected and sample.denominator == 1


def test_replay_exact_extreme_probability_domain():
    identity = replay_identity()
    for chance in (
        Probability(1, MAX_PROBABILITY_DENOMINATOR),
        Probability(MAX_PROBABILITY_DENOMINATOR - 1, MAX_PROBABILITY_DENOMINATOR),
        Probability.capability_ratio(Quantity(MAX_MANTISSA, 1, "skill"),
                                     Quantity(1, MAX_SCALE, "skill"), exponent=4),
    ):
        result = sample_replay(chance, identity)
        assert Fraction(result.numerator, result.denominator) == Fraction(
            chance.numerator, chance.denominator)
        assert 0 <= result.draw < result.denominator
        assert result.accepted is (result.draw < result.numerator)
        assert result == sample_replay(chance, identity)


def test_replay_rejects_incomplete_modulo_interval_and_bounds_attempts(monkeypatch):
    import app.services.ure_math as math_core

    class Block:
        def __init__(self, value):
            self.value = value

        def digest(self, size):
            assert size == REPLAY_BLOCK_BYTES
            return self.value.to_bytes(size, "big")

    top = (1 << (REPLAY_BLOCK_BYTES * 8)) - 1
    calls = []
    def reject_then_accept(material):
        calls.append(material[-1])
        return Block(top if len(calls) == 1 else 7)

    monkeypatch.setattr(math_core, "shake_256", reject_then_accept)
    result = sample_replay(Probability(1, 7), replay_identity())
    assert calls == [0, 1] and result.block_index == 1 and result.draw == 0
    assert result.accepted
    calls.clear()

    def reject_all(material):
        calls.append(material[-1])
        return Block(top)

    monkeypatch.setattr(math_core, "shake_256", reject_all)
    with pytest.raises(ValueError, match="sampling exhausted"):
        sample_replay(Probability(1, 7), replay_identity())
    assert calls == list(range(MAX_REPLAY_BLOCKS))


def test_replay_rejects_untyped_inputs():
    with pytest.raises(ValueError):
        sample_replay(Probability(1, 2), {})
    with pytest.raises(ValueError):
        sample_replay((1, 2), replay_identity())


# U01-C: actual versioned nonlinear Check consumer, not a v1 rewrite.
from test_local_npc_behavior import offline
from test_structured_actions import (
    checked_world, contest_saved_fixture, saved_options, ephemeral_options,
    choose, saved_turn, ephemeral_turn, assert_session_unchanged,
)
from test_director_opportunities import configure_api
from app.services.objective_resolution import (
    ObjectiveCheckV2Spec, compute_check_v2, replay_public_check,
)
from app.services.rule_engine import (
    RulePackage, MechanicsState, RuleActionRequest, execute_action,
    check_replay_identity, probe_v2_check,
)
from app.services.state_engine import create_initial_world_state
from app.services.state_transition import StateTransitionService
from app.schemas import StateDelta
from app.repositories.sessions import get_session
from app.database import get_connection
from app import main as main_module
from fastapi.testclient import TestClient
from pydantic import ValidationError
from test_objective_resolution import make_opening


def v2_world(*, difficulty=72, exponent=3, **kwargs):
    world = checked_world(difficulty)
    world.world_bible.mechanics["actions"]["practice"]["objective_check"].update(
        formula_version=2, probability_exponent=exponent, **kwargs)
    return world


def v2_package(**kwargs):
    return RulePackage.model_validate(v2_world(**kwargs).world_bible.mechanics)


def v2_mechanics(*, aptitude=80, energy=40, progress=0):
    return MechanicsState.model_validate({"entities": {"character:lyra": {
        "location_id": "library",
        "attributes": {"aptitude": aptitude, "energy": energy, "progress": progress}}}})


def v2_request():
    return RuleActionRequest(rule_id="practice", actor_id="character:lyra")


def v2_identity(package, mechanics):
    return check_replay_identity(package, "practice",
                                 mechanics.entities["character:lyra"].attributes, "library",
                                 world_id="world-1", scope=("saved", "save-1"),
                                 attempt_id="turn-1-rule-practice", actor_key="character:lyra")


@pytest.mark.parametrize("exponent", [1, 2, 3, 4])
def test_v2_check_explicit_probability_and_v1_opt_out(exponent):
    package = v2_package(exponent=exponent)
    spec = package.actions["practice"].objective_check
    assert isinstance(spec, ObjectiveCheckV2Spec)
    result = compute_check_v2(spec, 80, unit=spec.unit)
    assert result.probability == Probability(1, 2)
    legacy = RulePackage.model_validate(checked_world().world_bible.mechanics)
    assert type(legacy.actions["practice"].objective_check) is ObjectiveCheckSpec
    assert legacy.actions["practice"].objective_check.model_dump() == check_config(formula_version=1)


@pytest.mark.parametrize("change", ["no_version", "no_exponent", "v1_exponent", "float_version", "string_version",
                                     "work_gate", "allocation_gate"])
def test_v2_explicit_version_and_legacy_gate_fence(change):
    config = v2_world().world_bible.mechanics
    check = config["actions"]["practice"]["objective_check"]
    if change == "no_version":
        del check["formula_version"]
    elif change == "no_exponent":
        del check["probability_exponent"]
    elif change == "v1_exponent":
        check["formula_version"] = 1
    elif change == "float_version":
        check["formula_version"] = 2.0
    elif change == "string_version":
        check["formula_version"] = "2"
    elif change == "work_gate":
        config["actions"]["practice"]["objective_work_gate"] = check.copy()
    else:
        config["actions"]["practice"]["objective_allocation_gate"] = check.copy()
    with pytest.raises(ValidationError):
        RulePackage.model_validate(config)


@pytest.mark.parametrize("damage", ["gate", "cost", "success_overflow", "failure_overflow",
                                    "missing", "corrupt", "compatibility", "no_identity", "wrong_digest"])
def test_v2_blocked_attempt_and_preview_never_sample(monkeypatch, damage):
    from app.services import rule_engine
    package = v2_package(compatibility_bp=0) if damage == "compatibility" else v2_package()
    state = v2_mechanics()
    if damage == "gate":
        state = v2_mechanics(energy=4)
    elif damage == "cost":
        config = v2_world().world_bible.mechanics
        config["actions"]["practice"]["conditions"] = []
        package = RulePackage.model_validate(config)
        state = v2_mechanics(energy=4)
    elif damage == "success_overflow":
        state = v2_mechanics(progress=95)
    elif damage == "failure_overflow":
        state = v2_mechanics(progress=100)
    identity = v2_identity(package, state)
    if damage == "missing":
        del state.entities["character:lyra"].attributes["aptitude"]
    elif damage == "corrupt":
        state.entities["character:lyra"].attributes["energy"] = -1
    elif damage == "no_identity":
        identity = None
    elif damage == "wrong_digest":
        identity = replace(identity, snapshot_digest="c" * 64)
    original = state.model_copy(deep=True)
    def forbidden(*args, **kwargs):
        pytest.fail("blocked or preview check must never sample")
    monkeypatch.setattr(rule_engine, "sample_replay", forbidden)
    monkeypatch.setattr(rule_engine, "Random", forbidden)
    result = execute_action(package, state, v2_request(), seed=0, replay_identity=identity)
    assert result.status == "blocked" and result.minutes == 0 and result.replay is None
    assert state == original == result.state
    assert probe_v2_check(package, state, v2_request()) is (damage in ("no_identity", "wrong_digest"))


@pytest.mark.parametrize("difficulty,aptitude,expected", [(0, 80, True), (72, 0, False), (0, 0, False)])
def test_v2_exact_endpoints_and_reachable_branch_only(monkeypatch, difficulty, aptitude, expected):
    from app.services import ure_math
    package = v2_package(difficulty=difficulty)
    state = v2_mechanics(aptitude=aptitude)
    def forbidden(*args, **kwargs):
        pytest.fail("endpoint must not draw")
    monkeypatch.setattr(ure_math, "shake_256", forbidden)
    identity = v2_identity(package, state)
    result = execute_action(package, state, v2_request(), seed=0, replay_identity=identity)
    assert result.status == ("success" if expected else "failure")
    assert result.replay.draw is None and result.replay.block_index is None
    assert result.state.entities["character:lyra"].attributes["energy"] == 35
    assert result.minutes == 15
    assert probe_v2_check(package, state, v2_request())


def test_v2_persisted_trace_has_exact_extreme_ratio_and_bound():
    spec = ObjectiveCheckV2Spec.model_validate(check_config(
        formula_version=2, probability_exponent=4, difficulty=999999937,
        efficiency_bp=19999, compatibility_bp=19997, profile_version="x" * 32,
        unit="u" * 24))
    check = compute_check_v2(spec, 999999929, unit=spec.unit)
    identity = replay_identity()
    sample = sample_replay(check.probability, identity)
    trace = check.public_summary(identity, sample)
    assert len(trace) <= 500 and spec.source_note not in trace
    assert replay_public_check(trace, world_id=identity.world_id,
                               scope=(identity.scope_kind, identity.scope_id),
                               attempt_id=identity.attempt_id, actor_key=identity.actor_key) == sample
    with pytest.raises(ValueError):
        replay_public_check(trace.replace("；k=4", "；k=3"), world_id=identity.world_id,
                            scope=(identity.scope_kind, identity.scope_id),
                            attempt_id=identity.attempt_id, actor_key=identity.actor_key)


def accepted_v2_event(payload):
    event, = [event for event in payload["events"] if event["id"] == "turn-1-rule-practice"]
    assert event["event_type"] == "rule_action"
    assert event["source_action_id"] == event["id"]
    assert event["actor_ref"]["id"] == "lyra"
    return event


def verify_v2_event(event, world_id, scope):
    return replay_public_check(event["summary"], world_id=world_id, scope=scope,
                              attempt_id=event["source_action_id"], actor_key="character:lyra")


def test_v2_actual_saved_ephemeral_replay_and_no_preview_sample(offline, monkeypatch):
    from app.services import rule_engine
    world = v2_world()
    sid, snapshot = contest_saved_fixture(world)
    before = get_session(sid)
    fake, calls = configure_api(monkeypatch, {"time_advance_minutes": 0})
    actual = rule_engine.sample_replay
    samples = []
    def observe(chance, identity):
        sample = actual(chance, identity)
        samples.append((identity, sample))
        return sample
    monkeypatch.setattr(rule_engine, "sample_replay", observe)
    saved = choose(saved_options(offline, sid), "practice")
    temporary = choose(ephemeral_options(offline, world, snapshot), "practice")
    assert saved == choose(saved_options(offline, sid), "practice")
    assert temporary == choose(ephemeral_options(offline, world, snapshot), "practice")
    assert samples == []
    assert_session_unchanged(sid, before)
    a = saved_turn(offline, sid, saved)
    assert a.status_code == 200, a.text
    b = ephemeral_turn(offline, world, snapshot, temporary)
    assert b.status_code == 200, b.text
    assert len(samples) == 4
    assert samples[0] == samples[1] and samples[2] == samples[3]
    assert samples[0][0].scope_kind == "saved" and samples[0][0].scope_id == sid
    assert samples[2][0].scope_kind == "ephemeral"
    assert samples[0][1].identity_digest != samples[2][1].identity_digest
    for response, pair, scope in ((a, samples[0], ("saved", sid)),
                                  (b, samples[2], ("ephemeral", "ephemeral"))):
        payload = response.json()
        state = payload["world_state"]
        event = accepted_v2_event(state)
        receipt = verify_v2_event(event, world.id, scope)
        assert receipt == pair[1]
        assert state["entity_attributes"]["character:lyra"] == {
            "aptitude": 80, "energy": 35, "progress": 10 if receipt.accepted else 1}
        assert state["minute_of_day"] - snapshot["minute_of_day"] == 15
        assert state["turn_index"] == 1 and state["schema_version"] == snapshot["schema_version"]
        assert payload["model"] == "local-rule-engine"
    committed = get_session(sid)
    assert committed["world_state"].model_dump(mode="json") == a.json()["world_state"]
    persisted = accepted_v2_event(committed["world_state"].model_dump(mode="json"))
    assert verify_v2_event(persisted, world.id, ("saved", sid)) == samples[0][1]
    assert saved_turn(offline, sid, saved).status_code == 409
    assert saved_turn(offline, sid, saved, "stale").status_code == 409
    assert len(samples) == 4 and not fake.calls
    assert_session_unchanged(sid, committed)
    retry = ephemeral_turn(offline, world, snapshot, temporary)
    assert retry.status_code == 200 and retry.json()["world_state"] == b.json()["world_state"]
    assert samples[4] == samples[5] == samples[2]


def test_v2_saved_rollback_retry_same_replay(offline, monkeypatch):
    from app.services import rule_engine
    world = v2_world()
    sid, snapshot = contest_saved_fixture(world)
    before = get_session(sid)
    fake, calls = configure_api(monkeypatch, {"time_advance_minutes": 0})
    actual = rule_engine.sample_replay
    samples = []
    def observe(chance, identity):
        receipt = actual(chance, identity)
        samples.append(receipt)
        return receipt
    monkeypatch.setattr(rule_engine, "sample_replay", observe)
    selection = choose(saved_options(offline, sid), "practice")
    with get_connection() as db:
        db.execute("CREATE TRIGGER fail_v2 BEFORE INSERT ON session_turns "
                   "BEGIN SELECT RAISE(ABORT, 'synthetic rollback'); END")
    client = TestClient(main_module.app, raise_server_exceptions=False)
    assert saved_turn(client, sid, selection).status_code == 500
    assert_session_unchanged(sid, before)
    with get_connection() as db:
        db.execute("DROP TRIGGER fail_v2")
    result = saved_turn(client, sid, selection)
    assert result.status_code == 200, result.text
    assert len(samples) == 4 and all(item == samples[0] for item in samples)
    assert verify_v2_event(accepted_v2_event(result.json()["world_state"]),
                           world.id, ("saved", sid)) == samples[0]
    assert saved_turn(client, sid, selection).status_code == 409 and len(samples) == 4
    assert not fake.calls


@pytest.mark.parametrize("fault", ["unauthorized", "missing_scope", "forged_effect", "forged_replay", "missing_replay", "corrupt", "missing"])
def test_v2_f3_rejects_untrusted_or_invalid_candidate(monkeypatch, fault):
    from app.services.action_executor import ActionExecutor
    from app.services import rule_engine
    world = v2_world()
    initial = create_initial_world_state(world, make_opening())
    if fault == "corrupt":
        initial.entity_attributes["character:lyra"]["energy"] = -1
    elif fault == "missing":
        del initial.entity_attributes["character:lyra"]["progress"]
    before = initial.model_copy(deep=True)
    if fault in ("forged_effect", "forged_replay", "missing_replay"):
        actual = ActionExecutor.execute
        def forged(self, *args, **kwargs):
            result = actual(self, *args, **kwargs)
            if result.status == "accepted":
                if fault == "forged_effect":
                    result.candidate_state.entity_attributes["character:lyra"]["progress"] = 99
                else:
                    assert result.objective_replay_commitment
                    result = result.model_copy(update={"objective_replay_commitment": (
                        "a" * 64 if fault == "forged_replay" else None)})
            return result
        monkeypatch.setattr(ActionExecutor, "execute", forged)
    else:
        def forbidden(*args, **kwargs):
            pytest.fail("untrusted/invalid v2 attempt must not draw")
        monkeypatch.setattr(rule_engine, "sample_replay", forbidden)
    delta = StateDelta(time_advance_minutes=0, rule_actions=[{"action_id": "practice", "summary": "练习"}])
    result = StateTransitionService.apply_with_outcome(
        world, initial, delta, 1, player_action="观察" if fault == "unauthorized" else "练习",
        replay_scope=None if fault == "missing_scope" else ("ephemeral", "ephemeral"))
    assert result.state.entity_attributes == before.entity_attributes
    assert result.state.minute_of_day == before.minute_of_day and initial == before
    assert not any(event.id == "turn-1-rule-practice" for event in result.state.events)


@pytest.mark.parametrize("difficulty", [0, 72])
def test_retained_v2_identity_rejects_other_scope_even_at_probability_endpoint(difficulty):
    package = v2_package(difficulty=difficulty)
    state = v2_mechanics()
    identity = v2_identity(package, state)
    check = compute_check_v2(package.actions["practice"].objective_check, 80, unit="skill-point")
    receipt = sample_replay(check.probability, identity)
    trace = check.public_summary(identity, receipt)
    kwargs = dict(world_id=identity.world_id, scope=(identity.scope_kind, identity.scope_id),
                  attempt_id=identity.attempt_id, actor_key=identity.actor_key)
    assert replay_public_check(trace, **kwargs) == receipt
    for changed in ({"scope": ("saved", "save-2")}, {"scope": ("ephemeral", "ephemeral")},
                    {"world_id": "world-2"}, {"attempt_id": "turn-2-rule-practice"},
                    {"actor_key": "character:other"}):
        with pytest.raises(ValueError, match="identity mismatch"):
            replay_public_check(trace, **{**kwargs, **changed})
    with pytest.raises(ValueError):
        replay_public_check(trace.replace("rng=1", "rng=2"), **kwargs)
    with pytest.raises(ValueError):
        check.public_summary(replace(identity, scope_id="save-2"), receipt)


def test_v2_config_and_snapshot_digests_and_strict_package_round_trip():
    package = v2_package(exponent=3)
    raw = package.model_dump(mode="json")
    assert raw["actions"]["practice"]["objective_check"]["probability_exponent"] == 3
    assert RulePackage.model_validate(raw) == package
    state = v2_mechanics()
    identity = v2_identity(package, state)
    for other in (v2_package(exponent=4), v2_package(difficulty=73)):
        changed = v2_identity(other, state)
        assert changed.snapshot_digest == identity.snapshot_digest
        assert changed.configuration_digest != identity.configuration_digest
    changed = v2_identity(package, v2_mechanics(energy=39))
    assert changed.snapshot_digest != identity.snapshot_digest
    assert changed.configuration_digest == identity.configuration_digest
    config = v2_world().world_bible.mechanics
    config["actions"]["practice"]["costs"][0]["value"] = -6
    assert v2_identity(RulePackage.model_validate(config), state).configuration_digest != identity.configuration_digest
    config = v2_world().world_bible.mechanics
    config["attributes"]["progress"]["maximum"] = 99
    assert v2_identity(RulePackage.model_validate(config), state).configuration_digest != identity.configuration_digest


def test_v2_resolver_directly_rejects_out_of_attribute_bounds():
    from app.services.rule_engine import resolve_objective_check
    package = v2_package()
    with pytest.raises(ValueError):
        resolve_objective_check(package, package.actions["practice"], {"aptitude": 101})


def test_v2_backup_restore_preserves_retained_proof_and_logical_attempt(offline, monkeypatch):
    from app.database import create_database_backup, restore_database_backup
    from app.services import rule_engine
    world = v2_world()
    sid, snapshot = contest_saved_fixture(world)
    fake, calls = configure_api(monkeypatch, {"time_advance_minutes": 0})
    before_backup = create_database_backup()
    original = choose(saved_options(offline, sid), "practice")
    a = saved_turn(offline, sid, original, "v2-restore")
    assert a.status_code == 200, a.text
    first = accepted_v2_event(a.json()["world_state"])
    first_receipt = verify_v2_event(first, world.id, ("saved", sid))
    after_backup = create_database_backup()
    assert restore_database_backup(before_backup) == 1
    assert get_session(sid)["world_state"].model_dump(mode="json") == snapshot
    assert saved_turn(offline, sid, original, "v2-restore").status_code == 409
    fresh = choose(saved_options(offline, sid), "practice")
    assert fresh["option_id"] != original["option_id"]
    # A fresh option cannot bypass the durable fence of a discarded request.
    assert saved_turn(offline, sid, fresh, "v2-restore").status_code == 409
    b = saved_turn(offline, sid, fresh, "v2-restore-fresh-request")
    assert b.status_code == 200, b.text
    second = accepted_v2_event(b.json()["world_state"])
    assert second == first
    assert verify_v2_event(second, world.id, ("saved", sid)) == first_receipt
    assert restore_database_backup(after_backup) == 1
    reloaded = get_session(sid)["world_state"].model_dump(mode="json")
    assert accepted_v2_event(reloaded) == first
    assert verify_v2_event(accepted_v2_event(reloaded), world.id, ("saved", sid)) == first_receipt
    assert not fake.calls


def test_v2_retention_under_schedule_burst_and_same_turn_acceptance(offline, monkeypatch):
    from app.schemas import CharacterProfile, NPCScheduleEntry
    from app.services.state_transition import MAX_WORLD_EVENTS

    world = v2_world()
    initial = create_initial_world_state(world, make_opening())
    start = initial.minute_of_day
    location = initial.current_location_id
    assert location is not None and start + 16 < 1440
    # Real clock-derived events, not an injected oversized historical state.
    for i in range(15):
        world.world_bible.characters.append(CharacterProfile(
            id=f"schedule-{i}", name=f"日程角色{i}", simulation_tier="background",
            daily_schedule=[
                NPCScheduleEntry(id=f"slot-{n}", start_minute=start+n,
                                 end_minute=start+n+1, location_id=location,
                                 activity=f"活动{n}")
                for n in range(1, 16)
            ],
        ))
    sid, snapshot = contest_saved_fixture(world)
    fake, calls = configure_api(monkeypatch, {"time_advance_minutes": 0})
    selection = choose(saved_options(offline, sid), "practice")
    response = saved_turn(offline, sid, selection)
    assert response.status_code == 200, response.text
    payload = response.json()["world_state"]
    proof = accepted_v2_event(payload)
    receipt = verify_v2_event(proof, world.id, ("saved", sid))
    assert len(payload["events"]) == MAX_WORLD_EVENTS
    assert sum(e["event_type"] == "npc_schedule" for e in payload["events"]) == MAX_WORLD_EVENTS - 1
    assert payload["entity_attributes"]["character:lyra"] == {
        "aptitude": 80, "energy": 35, "progress": 10 if receipt.accepted else 1}
    assert payload["minute_of_day"] == snapshot["minute_of_day"] + 15
    stored = get_session(sid)["world_state"]
    assert accepted_v2_event(stored.model_dump(mode="json")) == proof
    # Exercise the same-turn F3 facade used by background/social acceptance.
    delta = StateDelta(time_advance_minutes=0, events=[{
        "id": "overflow-extra", "summary": "同回合新增事件。",
        "location_id": location, "participant_character_ids": ["lyra"],
        "known_by_character_ids": ["lyra"],
    }])
    final, _ = StateTransitionService.apply_legacy_delta(
        world, stored, delta, 1, allow_npc_relationship_changes=True)
    assert len(final.events) == MAX_WORLD_EVENTS
    assert any("同回合新增事件" in event.summary for event in final.events)
    retained = accepted_v2_event(final.model_dump(mode="json"))
    assert retained == proof and verify_v2_event(retained, world.id, ("saved", sid)) == receipt
    assert final.entity_attributes == stored.entity_attributes
    assert final.minute_of_day == stored.minute_of_day
    assert not fake.calls
