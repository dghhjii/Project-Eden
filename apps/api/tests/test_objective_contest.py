"""URE-03 fictional contest: bounded counters, real consumers, fake only."""
import json
from functools import partial

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app import main as main_module
from app.repositories.sessions import create_session, get_session
from app.schemas import StateDelta
from app.services import llm_client
from app.services.decision_router import route_player_action
from app.services.mock_deepseek_client import MockDeepSeekClient
from app.services.mock_jev_client import MockJevClient
from app.services.objective_contest import ContestCounters, ObjectiveContestSpec, compute_contest
from app.services.rule_engine import ActionRequest, MechanicsState, RulePackage, execute_action
from app.services.social_transition import run_jev_social_simulation
from app.services.state_engine import create_initial_world_state
from app.services.state_transition import StateTransitionService
from app.services.story_director import direct_story_turn
from test_completion_port import envelope, story_payload
from test_source_claim_integrity import fixture
from test_state_engine import make_opening


def side(**overrides):
    return {"cohort_count": 1, "participation_cap": 1, "points_per_round": 2,
            "compatibility_bp": 10000, "credit_cost": 1, **overrides}


def contest_config(**overrides):
    return {
        "profile_version": "contest-fixture-v1", "target_character_id": "mira",
        "score_attribute": "match_score", "credit_attribute": "match_credit",
        "objective_points": 5, "actor": side(), "target": side(points_per_round=1),
        "round_budget": 3, "parameter_source": "reviewed_setting",
        "source_note": "Synthetic contest assumptions.", "public_trace": True,
        "preauthorized_fixture": True, **overrides,
    }


def mechanics(**overrides):
    spec = contest_config(**overrides)
    config = {
        "version": 1,
        "attributes": {
            "match_score": {"label": "竞赛积分", "kind": "integer", "default": 0,
                            "minimum": 0, "maximum": spec["objective_points"], "unit": "contest_point"},
            "match_credit": {"label": "竞赛额度", "kind": "integer", "default": 4,
                             "minimum": 0, "maximum": 100, "unit": "contest_credit"},
        },
        "actions": {"practice": {"label": "练习", "minutes": spec["round_budget"],
                                  "requires_target": True, "distinct_target": True, "same_location": True,
                                  "objective_contest": spec}},
    }
    if spec.get("readiness_attribute"):
        config["attributes"][spec["readiness_attribute"]] = {
            "label": "竞赛准备度", "kind": "integer", "default": 10000,
            "minimum": 0, "maximum": 10000, "unit": "contest_readiness_bp"}
    return config


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    monkeypatch.setenv("EDEN_DATABASE_PATH", str(tmp_path / "ure-contest.db"))
    monkeypatch.setenv("EDEN_BUDGET_ENABLED", "false")
    def no_http(*args, **kwargs):
        pytest.fail("real HTTP forbidden")
    monkeypatch.setattr(llm_client.httpx, "AsyncClient", no_http)


@pytest.mark.parametrize("actor,target,budget,goal,expected,rounds,sa,sb", [
    (side(), side(points_per_round=1), 3, 5, "actor_objective", 3, 5, 3),
    (side(points_per_round=1), side(), 3, 5, "target_objective", 3, 3, 5),
    (side(), side(), 3, 5, "mutual_objective", 3, 5, 5),
    (side(), side(), 1, 5, "ongoing", 1, 2, 2),
    (side(compatibility_bp=0), side(compatibility_bp=0), 3, 5, "stalemate", 0, 0, 0),
    (side(compatibility_bp=0), side(points_per_round=3), 3, 5, "target_objective", 2, 0, 5),
    (side(cohort_count=10000, participation_cap=1, compatibility_bp=0), side(), 3, 5,
     "target_objective", 3, 0, 5),
])
def test_simultaneous_objective_outcomes(actor, target, budget, goal, expected, rounds, sa, sb):
    spec = ObjectiveContestSpec.model_validate(contest_config(
        actor=actor, target=target, round_budget=budget, objective_points=goal))
    start = ContestCounters(0, 4)
    result = compute_contest(spec, start, start)
    assert result == compute_contest(spec, start, start)
    assert (result.outcome, result.rounds, result.actor_after.score, result.target_after.score) == (
        expected, rounds, sa, sb)
    assert start == ContestCounters(0, 4)


def test_capacity_credit_and_resume():
    spec = ObjectiveContestSpec.model_validate(contest_config(
        actor=side(cohort_count=10000, participation_cap=3, points_per_round=1),
        target=side(points_per_round=1), round_budget=1, objective_points=20))
    first = compute_contest(spec, ContestCounters(0, 2), ContestCounters(0, 1))
    assert first.actor_after == ContestCounters(3, 1)
    assert first.target_after == ContestCounters(1, 0)
    second = compute_contest(spec, first.actor_after, first.target_after)
    assert second.actor_after == ContestCounters(6, 0)
    assert second.target_after == ContestCounters(1, 0)
    assert second.outcome == "stalemate"
    third = compute_contest(spec, second.actor_after, second.target_after)
    assert not third.executed and third.outcome == "stalemate"
    assert third.actor_after == second.actor_after


def test_terminal_cannot_be_replayed():
    spec = ObjectiveContestSpec.model_validate(contest_config())
    result = compute_contest(spec, ContestCounters(5, 3), ContestCounters(3, 3))
    assert result.outcome == "already_terminal" and not result.executed
    assert result.actor_before == result.actor_after


@pytest.mark.parametrize("overrides", [
    {"public_trace": False}, {"preauthorized_fixture": False},
    {"score_attribute": "match_credit"}, {"round_budget": 61},
    {"actor": side(cohort_count=10001)}, {"actor": side(compatibility_bp=-1)},
    {"actor": side(points_per_round=True)},
])
def test_invalid_specs(overrides):
    with pytest.raises(ValidationError):
        ObjectiveContestSpec.model_validate(contest_config(**overrides))


@pytest.mark.parametrize("field,value", [
    ("requires_target", False), ("same_location", False),
    ("distinct_target", False), ("minutes", 2), ("success_percent", 99),
    ("costs", [{"attribute": "match_credit", "op": "add", "value": -1}]),
])
def test_exclusive_settlement(field, value):
    config = mechanics()
    config["actions"]["practice"][field] = value
    with pytest.raises(ValidationError):
        RulePackage.model_validate(config)


def test_wrong_unit_and_corrupt_counters():
    config = mechanics()
    config["attributes"]["match_score"]["unit"] = "other"
    with pytest.raises(ValidationError):
        RulePackage.model_validate(config)
    spec = ObjectiveContestSpec.model_validate(contest_config())
    for bad in (ContestCounters(-1, 4), ContestCounters(6, 4), ContestCounters(0, True)):
        with pytest.raises(ValueError):
            compute_contest(spec, bad, ContestCounters(0, 4))


def test_rule_execution_fixed_identity_and_atomicity():
    package = RulePackage.model_validate(mechanics())
    initial = MechanicsState.model_validate({"entities": {
        "character:lyra": {"location_id": "harbor", "attributes": {"match_score": 0, "match_credit": 4}},
        "character:mira": {"location_id": "harbor", "attributes": {"match_score": 0, "match_credit": 4}},
        "character:other": {"location_id": "harbor", "attributes": {"match_score": 0, "match_credit": 4}},
    }})
    request = ActionRequest(rule_id="practice", actor_id="character:lyra", target_id="character:mira")
    result = execute_action(package, initial, request, seed=0)
    assert result.status == "success" and result.minutes == 3
    assert result.state.entities["character:lyra"].attributes == {"match_score": 5, "match_credit": 1}
    assert result.state.entities["character:mira"].attributes == {"match_score": 3, "match_credit": 1}
    assert result.state.entities["character:other"] == initial.entities["character:other"]
    wrong = execute_action(package, initial, request.model_copy(update={"target_id": "character:other"}), seed=0)
    assert wrong.status == "blocked" and wrong.minutes == 0 and wrong.state == initial
    repeat = execute_action(package, result.state, request, seed=3)
    assert repeat.status == "blocked" and repeat.state == result.state


def actual_world(**overrides):
    world, _ = fixture()
    world.world_bible.mechanics = mechanics(**overrides)
    return world


def delta(target="character:mira", **overrides):
    return StateDelta(time_advance_minutes=99,
                      rule_actions=[{"action_id": "practice", "summary": "练习",
                                     "target_entity_id": target, **overrides}])


@pytest.mark.parametrize("reason", ["wrong_target", "wrong_intent", "missing_counter", "corrupt_counter"])
def test_f3_identity_and_snapshot_guards(reason):
    world = actual_world()
    initial = create_initial_world_state(world, make_opening())
    proposal = delta("character:lyra" if reason == "wrong_target" else "character:mira")
    if reason == "missing_counter":
        del initial.entity_attributes["character:mira"]["match_credit"]
    if reason == "corrupt_counter":
        initial.entity_attributes["character:mira"]["match_credit"] = 999
    result = StateTransitionService.apply_with_outcome(
        world, initial, proposal, initial.turn_index + 1,
        player_action="观察" if reason == "wrong_intent" else "练习")
    assert not any(e.id == "turn-1-rule-practice" for e in result.state.events)
    assert result.state.entity_attributes["character:lyra"]["match_score"] == 0


def test_f3_zero_rounds_no_time_or_cost():
    world = actual_world(actor=side(compatibility_bp=0), target=side(compatibility_bp=0))
    initial = create_initial_world_state(world, make_opening())
    result = StateTransitionService.apply_with_outcome(world, initial, delta(), initial.turn_index + 1,
                                                        player_action="练习")
    assert result.state.entity_attributes == initial.entity_attributes
    assert (result.state.day_index, result.state.minute_of_day) == (initial.day_index, initial.minute_of_day)
    assert not any(e.id == "turn-1-rule-practice" for e in result.state.events)


def contest_option(client,sid):
    response=client.get(f"/api/sessions/{sid}/action-options")
    assert response.status_code==200,response.text
    return next((row for row in response.json()["options"]
                 if row["selection"]["action_id"]=="practice"),None)


@pytest.mark.parametrize("genre,overrides,expected,reason", [
    pytest.param(genre, {}, (5, 1, 3, 1, 3, "actor_objective"), "约束=正常/正常", id=genre)
    for genre in ["校园", "奇幻", "科幻", "现代", "历史架空"]
] + [
    pytest.param("历史架空", {"actor": side(cohort_count=10000, participation_cap=3, points_per_round=1)},
                 (5, 2, 2, 2, 2, "actor_objective"), "约束=名额上限/正常", id="festival-score-group"),
    pytest.param("奇幻", {"actor": side(compatibility_bp=0), "target": side(points_per_round=2)},
                 (0, 4, 5, 1, 3, "target_objective"), "约束=方向不兼容/正常", id="fantasy-puzzle-channel"),
])
def test_actual_saved_and_ephemeral_contest(monkeypatch, genre, overrides, expected, reason):
    # Synthetic festival / puzzle scoring, not a physical or military model.
    world = actual_world(**overrides)
    actor_score, actor_credit, target_score, target_credit, minutes, outcome = expected
    world.world_bible.genre = genre
    sid = create_session(world, make_opening())["session_id"]
    initial = get_session(sid)
    fake_payload = json.loads(story_payload())
    fake_payload["state_delta"]["time_advance_minutes"] = 99
    fake_payload["state_delta"]["rule_actions"][0]["target_entity_id"] = "character:mira"
    fake_payload["turn"]["narration"] = "UNTRUSTED_WINNER"
    primary = MockDeepSeekClient([envelope(json.dumps(fake_payload, ensure_ascii=False))])
    jev = MockJevClient(configured=False)
    monkeypatch.setattr(main_module, "route_player_action", partial(route_player_action, jev_client=jev))
    monkeypatch.setattr(main_module, "direct_story_turn", partial(direct_story_turn, completion_client=primary))
    monkeypatch.setattr(main_module, "run_jev_social_simulation", partial(run_jev_social_simulation, jev_client=jev))
    client = TestClient(main_module.app)
    path=f"/api/sessions/{sid}/turns"
    preview=client.post(path,json={"player_action":"练习","request_id":"contest-no-implicit-target"})
    assert preview.status_code==200 and preview.json()["execution_status"]=="read_only"
    assert get_session(sid)["world_state"]==initial["world_state"]
    option=contest_option(client,sid)
    assert option is not None and option["target"]["character_id"]=="mira"
    command={"structured_action":option["selection"],"request_id":"contest"}
    saved = client.post(path,json=command)
    assert saved.status_code == 200, saved.text
    assert saved.json()["model"] == "local-rule-engine" and not primary.calls and not jev.calls
    ephemeral = client.post("/api/game/turn", json={
        "world": initial["world"].model_dump(mode="json"),
        "world_state": initial["world_state"].model_dump(mode="json"), "player_action": "练习"})
    assert ephemeral.status_code == 200, ephemeral.text
    assert len(primary.calls) == 1 and not jev.calls
    before = initial["world_state"]
    for response in (saved, ephemeral):
        state = response.json()["world_state"]
        assert state["entity_attributes"]["character:lyra"] == {"match_score": actor_score, "match_credit": actor_credit}
        assert state["entity_attributes"]["character:mira"] == {"match_score": target_score, "match_credit": target_credit}
        elapsed = (state["day_index"] - before.day_index) * 1440 + state["minute_of_day"] - before.minute_of_day
        assert elapsed == minutes
        event = next(e for e in state["events"] if e["id"] == "turn-1-rule-practice")
        assert "URE Contest-v1/contest-fixture-v1" in event["summary"]
        assert outcome in event["summary"] and "Synthetic contest assumptions." not in event["summary"]
        assert reason in event["summary"]
        assert len(event["summary"]) <= 500 and event["summary"].endswith("】")
        assert reason in response.json()["turn"]["narration"]
        assert "UNTRUSTED_WINNER" not in response.text
    assert get_session(sid)["world_state"].model_dump(mode="json") == saved.json()["world_state"]
    duplicate=client.post(path,json=command)
    assert duplicate.status_code == 409
    assert get_session(sid)["world_state"].model_dump(mode="json") == saved.json()["world_state"]


def test_directed_game_readiness_is_simultaneous_and_bounded():
    spec = ObjectiveContestSpec.model_validate(contest_config(
        readiness_attribute="match_ready", objective_points=20, round_budget=10,
        actor=side(points_per_round=4, readiness_debit_bp=5000),
        target=side(points_per_round=4, readiness_debit_bp=5000)))
    start = ContestCounters(0, 4, 10000)
    result = compute_contest(spec, start, start)
    assert result.actor_after == result.target_after == ContestCounters(6, 2, 0)
    assert result.rounds == 2 and result.outcome == "stalemate"
    assert start == ContestCounters(0, 4, 10000)
    assert "准备度=10000→0/10000→0bp" in result.public_summary()


def test_readiness_and_direction_do_not_bypass_zero_compatibility():
    spec = ObjectiveContestSpec.model_validate(contest_config(
        readiness_attribute="match_ready", objective_points=20, round_budget=1,
        actor=side(cohort_count=10000, participation_cap=3, points_per_round=4,
                   compatibility_bp=0, readiness_debit_bp=10000),
        target=side(points_per_round=4, compatibility_bp=7500, readiness_debit_bp=2500)))
    result = compute_contest(spec, ContestCounters(0, 4, 10000), ContestCounters(0, 4, 5000))
    assert result.actor_after == ContestCounters(0, 4, 7500)
    assert result.target_after == ContestCounters(1, 3, 5000)
    assert result.outcome == "ongoing"


def test_distinct_contests_cannot_share_counters():
    config = mechanics()
    config["actions"]["other"] = {**config["actions"]["practice"], "label": "第二竞赛"}
    with pytest.raises(ValidationError):
        RulePackage.model_validate(config)


def test_readiness_requires_explicit_unit_and_scope():
    with pytest.raises(ValidationError):
        ObjectiveContestSpec.model_validate(contest_config(actor=side(readiness_debit_bp=1)))
    config = mechanics(readiness_attribute="match_ready")
    config["attributes"]["match_ready"]["unit"] = "other"
    with pytest.raises(ValidationError):
        RulePackage.model_validate(config)


def test_actual_contest_resumes_from_persisted_dynamic_counters(monkeypatch):
    world = actual_world(readiness_attribute="match_ready", objective_points=6, round_budget=1,
                         actor=side(points_per_round=4, readiness_debit_bp=2500),
                         target=side(points_per_round=2, readiness_debit_bp=5000))
    sid = create_session(world, make_opening())["session_id"]
    primary = MockDeepSeekClient([envelope(story_payload())])
    jev = MockJevClient(configured=False)
    monkeypatch.setattr(main_module, "route_player_action", partial(route_player_action, jev_client=jev))
    monkeypatch.setattr(main_module, "direct_story_turn", partial(direct_story_turn, completion_client=primary))
    monkeypatch.setattr(main_module, "run_jev_social_simulation", partial(run_jev_social_simulation, jev_client=jev))
    client = TestClient(main_module.app)
    initial = get_session(sid)["world_state"]
    path = f"/api/sessions/{sid}/turns"
    initial_option=contest_option(client,sid)
    assert initial_option is not None and initial_option["target"]["character_id"]=="mira"
    first_request={"structured_action":initial_option["selection"],"request_id":"match-1"}
    first=client.post(path,json=first_request)
    assert first.status_code == 200, first.text
    first_state = get_session(sid)["world_state"]
    assert first_state.entity_attributes["character:lyra"] == {
        "match_score": 4, "match_credit": 3, "match_ready": 5000}
    assert first_state.entity_attributes["character:mira"] == {
        "match_score": 2, "match_credit": 3, "match_ready": 7500}
    assert "ongoing" in first.text
    assert client.post(path,json=first_request).status_code == 409
    assert get_session(sid)["world_state"] == first_state
    following=contest_option(client,sid)
    assert following is not None and following["target"]["character_id"]=="mira"
    second=client.post(path,json={"structured_action":following["selection"],"request_id":"match-2"})
    assert second.status_code == 200, second.text
    second_state = get_session(sid)["world_state"]
    assert second_state.entity_attributes["character:lyra"] == {
        "match_score": 6, "match_credit": 2, "match_ready": 0}
    assert second_state.entity_attributes["character:mira"] == {
        "match_score": 3, "match_credit": 2, "match_ready": 5000}
    assert second_state.minute_of_day == initial.minute_of_day + 2
    assert "actor_objective" in second.text
    assert contest_option(client,sid) is None
    third=client.post(path,json={"structured_action":following["selection"],"request_id":"match-3"})
    assert third.status_code==409,third.text
    terminal = get_session(sid)["world_state"]
    assert terminal == second_state
    assert terminal.entity_attributes == second_state.entity_attributes
    assert terminal.minute_of_day == second_state.minute_of_day
    assert not any(e.id == "turn-3-rule-practice" for e in terminal.events)
    assert not primary.calls and not jev.calls


@pytest.mark.parametrize("config,counters,reason", [
    (side(compatibility_bp=0), ContestCounters(0, 4, 10000), "方向不兼容"),
    (side(points_per_round=0), ContestCounters(0, 4, 10000), "基础积分为零"),
    (side(participation_cap=0), ContestCounters(0, 4, 10000), "名额为零"),
    (side(), ContestCounters(0, 4, 0), "准备度为零"),
    (side(), ContestCounters(0, 0, 10000), "额度不足"),
    (side(points_per_round=1, compatibility_bp=1), ContestCounters(0, 4, 1), "整数舍入为零"),
])
def test_public_report_names_primary_zero_score_constraint(config, counters, reason):
    spec = ObjectiveContestSpec.model_validate(contest_config(
        actor=config, target=side(compatibility_bp=0), readiness_attribute="match_ready"))
    result = compute_contest(spec, counters, ContestCounters(0, 4, 10000))
    assert result.outcome == "stalemate" and result.rounds == 0
    assert result.actor_after == counters
    report = result.public_summary()
    assert f"约束={reason}/方向不兼容" in report
    assert f"末态零分原因={reason}/方向不兼容" in report
    assert "Synthetic contest assumptions." not in report


def test_report_bounded_at_maximum_authored_game_inputs():
    # Largest allowed values exercise the existing 500-character event limit.
    maximum = side(cohort_count=10000, participation_cap=10000, points_per_round=1000,
                   compatibility_bp=10000, credit_cost=1000, readiness_debit_bp=10000)
    spec = ObjectiveContestSpec.model_validate(contest_config(
        profile_version="v" * 32, objective_points=10**9, round_budget=60,
        actor=maximum, target=maximum, readiness_attribute="match_ready"))
    start = ContestCounters(10**9 - 100000000, 10**9, 10000)
    result = compute_contest(spec, start, start)
    report = result.public_summary()
    assert len(report) <= 450
    assert "末态零分原因=准备度为零/准备度为零" in report
    assert report.endswith("stalemate】")


def test_whole_round_partition_preserves_game_counters_and_cost():
    spec = ObjectiveContestSpec.model_validate(contest_config(
        objective_points=100, round_budget=3, readiness_attribute="match_ready",
        actor=side(cohort_count=6, participation_cap=3, readiness_debit_bp=500),
        target=side(cohort_count=2, participation_cap=1, readiness_debit_bp=1000)))
    initial = ContestCounters(0, 4, 10000)
    complete = compute_contest(spec, initial, initial)
    single = spec.model_copy(update={"round_budget": 1})
    actor = target = initial
    rounds = 0
    for _ in range(3):
        step = compute_contest(single, actor, target)
        actor, target = step.actor_after, step.target_after
        rounds += step.rounds
    assert (actor, target, rounds) == (complete.actor_after, complete.target_after, complete.rounds)
    assert complete.outcome == "ongoing"


def test_single_aggregate_rejects_duplicate_subgroup_or_named_members():
    # The finite contract accepts one aggregate per side, not a partition list.
    for extra in ({"cohorts": [side(), side()]}, {"member_ids": ["same", "same"]}):
        with pytest.raises(ValidationError):
            ObjectiveContestSpec.model_validate(contest_config(actor=side(**extra)))
