"""F8-INTENT: real API option discovery, exact admission and local settlement."""
import copy
from random import Random

import pytest
from fastapi.testclient import TestClient

from app import main as main_module
from app.database import create_database_backup, get_connection, restore_database_backup
from app.repositories.sessions import create_session, get_session
from app.schemas import StructuredActionSelection, WorldState
from app.services.structured_actions import action_options
from test_f6_exit_matrix import NEUTRAL, ok
from test_local_npc_behavior import fixture, offline
from test_director_opportunities import configure_api
from test_external_resource_grant import RULE


def world_fixture(resource="supply", label="补给", consumer="使用补给"):
    world, _ = fixture()
    world.world_bible.entities = []
    world.world_bible.mechanics = {
        "version": 1,
        "attributes": {resource: {"kind": "integer", "label": label, "default": 2,
                                  "minimum": 0, "maximum": 5}},
        "actions": {
            RULE: {"label": consumer, "minutes": 10,
                   "costs": [{"role": "actor", "attribute": resource, "op": "add", "value": -2}]},
            "inspect": {"label": "检查库存", "minutes": 1},
        },
    }
    return world


def saved_fixture(world):
    sid = create_session(world, NEUTRAL)["session_id"]
    return sid, get_session(sid)["world_state"].model_dump(mode="json")


def saved_options(client, sid):
    return ok(client.get(f"/api/sessions/{sid}/action-options"))


def ephemeral_options(client, world, snapshot):
    return ok(client.post("/api/game/action-options", json={
        "world": world.model_dump(mode="json"), "world_state": snapshot}))


def choose(options, key=RULE):
    pool = [*options["options"], *options.get("cohort_promotions", [])]
    return next(o["selection"] for o in pool if o["selection"]["action_id"] == key)



def natural_confirmation(client, world, snapshot, option, *, sid=None, request_id="wp1-discovery"):
    """Real read-only HTTP discovery, then a separate explicit click."""
    label=option["label"].removesuffix("（剧情组合）")
    text=f"执行「{label}」"
    if option.get("target"):
        text+=f"，对象「{option['target']['name']}」"
    body={"player_action":text}
    if sid is not None:
        before=get_session(sid)
        reply=ok(client.post(f"/api/sessions/{sid}/turns",
            json={**body,"request_id":request_id}))
        assert get_session(sid)["world_state"]==before["world_state"]
        assert get_session(sid)["history"]==before["history"]
    else:
        reply=ok(client.post("/api/game/turn",json={**body,
            "world":world.model_dump(mode="json"),"world_state":snapshot}))
    assert reply["execution_status"]=="read_only" and reply["disposition"]=="confirm"
    assert not reply["provider_attempted"]
    for field in ("turn_index","minute_of_day","entity_attributes","events"):
        assert reply["world_state"][field]==snapshot[field]
    issued=reply["confirmation_option"]
    assert issued["label"]==option["label"] and issued["minutes"]==option["minutes"]
    assert issued.get("target")==option.get("target")
    assert issued["selection"]["action_id"]==option["selection"]["action_id"]
    assert issued["selection"]["revision"]==option["selection"]["revision"]
    assert issued["selection"]["option_id"]!=option["selection"]["option_id"]
    return issued["selection"]


def _selection_for_entry(client,world,snapshot,pool,key,natural,*,sid=None):
    if not natural:
        return choose(pool,key)
    option=next(o for o in pool["options"] if o["selection"]["action_id"]==key)
    return natural_confirmation(client,world,snapshot,option,sid=sid)


def saved_turn(client, sid, selection, request_id="option", **extra):
    return client.post(f"/api/sessions/{sid}/turns", json={
        "structured_action": selection, "request_id": request_id, **extra})


def ephemeral_turn(client, world, snapshot, selection, **extra):
    return client.post("/api/game/turn", json={"world": world.model_dump(mode="json"),
        "world_state": snapshot, "structured_action": selection, **extra})


@pytest.mark.parametrize("genre,resource,label,consumer", [
    ("historical-fiction", "grain", "粮食", "领取口粮"),
    ("science-fiction", "charge", "电量", "启动终端"),
])
def test_actual_structured_saved_ephemeral_local_consumer(offline, monkeypatch, genre, resource, label, consumer):
    world = world_fixture(resource, label, consumer)
    world.world_bible.genre = genre
    sid, snapshot = saved_fixture(world)
    fake, calls = configure_api(monkeypatch, {"time_advance_minutes": 0})
    saved = saved_options(offline, sid)
    ephemeral = ephemeral_options(offline, world, snapshot)
    assert saved == saved_options(offline, sid) and ephemeral == ephemeral_options(offline, world, snapshot)
    assert saved["revision"] == ephemeral["revision"] == snapshot["turn_index"]
    assert [o["selection"]["action_id"] for o in saved["options"]] == ["inspect", RULE]
    assert choose(saved)["option_id"] != choose(ephemeral)["option_id"]
    assert get_session(sid)["world_state"].model_dump(mode="json") == snapshot
    assert not fake.calls and not calls
    a = ok(saved_turn(offline, sid, choose(saved)))
    b = ok(ephemeral_turn(offline, world, snapshot, choose(ephemeral)))
    for result in (a, b):
        state = result["world_state"]
        assert result["model"] == "local-rule-engine"
        assert state["turn_index"] == snapshot["turn_index"] + 1
        assert state["entity_attributes"]["character:hero"][resource] == 0
        assert state["minute_of_day"] == snapshot["minute_of_day"] + 10
        event, = [e for e in state["events"] if e["id"] == f"turn-{state['turn_index']}-rule-{RULE}"]
        assert event["summary"] in result["turn"]["narration"]
        assert state["model_usage_total_calls"] == 0
    assert a["world_state"] == b["world_state"] and a["turn"] == b["turn"]
    assert not fake.calls and calls == [1, 1]
    committed = get_session(sid)
    assert committed["history"][-1] == consumer
    assert committed["world_state"].model_dump(mode="json") == a["world_state"]
    assert [o["selection"]["action_id"] for o in saved_options(offline, sid)["options"]] == ["inspect"]
    dup = saved_turn(offline, sid, choose(saved))
    assert dup.status_code == 409 and dup.json()["detail"]["code"] == "request_already_committed"
    conflict = saved_turn(offline, sid, choose(saved, "inspect"))
    assert conflict.status_code == 409 and conflict.json()["detail"]["code"] == "idempotency_conflict"
    stale = saved_turn(offline, sid, choose(saved), "stale")
    assert stale.status_code == 409 and stale.json()["detail"]["code"] == "invalid_action_option"
    assert get_session(sid)["world_state"] == committed["world_state"]
    assert not fake.calls and calls == [1, 1]
    # Read-only text and a real subsequent reviewed action share the same
    # authoritative save; observation must not consume a round or a provider.
    legacy = ok(offline.post(f"/api/sessions/{sid}/turns", json={
        "player_action": "观察", "request_id": "legacy"}))
    assert legacy["execution_status"]=="read_only"
    assert legacy["world_state"]==committed["world_state"].model_dump(mode="json")
    assert not fake.calls
    advanced=ok(offline.post(f"/api/sessions/{sid}/turns",json={
        "player_action":"等待1分钟","request_id":"explicit-next"}))
    assert advanced["world_state"]["turn_index"]==2
    assert advanced["world_state"]["entity_attributes"]["character:hero"][resource]==0


@pytest.mark.parametrize("fault,status", [
    ("unknown", 409), ("forged", 409), ("revision", 409), ("cross_session", 409),
    ("ephemeral", 409), ("target", 422), ("effect", 422), ("bool_revision", 422),
    ("ambiguous_input", 422), ("missing_identity", 422), ("missing_selection", 422),
])
def test_reject_before_route_story_social_or_commit(offline, monkeypatch, fault, status):
    world = world_fixture()
    sid, snapshot = saved_fixture(world)
    fake, calls = configure_api(monkeypatch, {"time_advance_minutes": 0})
    option = choose(saved_options(offline, sid))
    body = {"structured_action": copy.deepcopy(option), "request_id": "bad"}
    selected = body["structured_action"]
    if fault == "unknown":
        selected["action_id"] = "unknown"
    elif fault == "forged":
        selected["option_id"] = "0" * 64
    elif fault == "revision":
        selected["revision"] += 1
    elif fault == "cross_session":
        other, _ = saved_fixture(world)
        body["structured_action"] = choose(saved_options(offline, other))
    elif fault == "ephemeral":
        body["structured_action"] = choose(ephemeral_options(offline, world, snapshot))
    elif fault == "target":
        selected["target_id"] = "mira"
    elif fault == "effect":
        selected["amount"] = 10
    elif fault == "bool_revision":
        selected["revision"] = False
    elif fault == "ambiguous_input":
        body["player_action"] = "另一项行动"
    elif fault == "missing_identity":
        del body["request_id"]
    else:
        del body["structured_action"]
    before = get_session(sid)
    result = offline.post(f"/api/sessions/{sid}/turns", json=body)
    assert result.status_code == status, result.text
    after = get_session(sid)
    for field in ("world_state", "history", "runtime_metadata", "turn_count"):
        assert after[field] == before[field]
    assert not fake.calls and not calls


@pytest.mark.parametrize("fault", ["world", "state", "location", "blocked", "cross_api"])
def test_ephemeral_exact_world_and_snapshot_binding(offline, monkeypatch, fault):
    world = world_fixture()
    sid, snapshot = saved_fixture(world)
    fake, calls = configure_api(monkeypatch, {"time_advance_minutes": 0})
    option = choose(ephemeral_options(offline, world, snapshot))
    if fault == "world":
        world.world_bible.mechanics["actions"][RULE]["minutes"] = 11
    elif fault == "state":
        snapshot["minute_of_day"] += 1
    elif fault == "location":
        snapshot["current_location_id"] = None
    elif fault == "blocked":
        snapshot["entity_attributes"]["character:hero"]["supply"] = 1
    else:
        option = choose(saved_options(offline, sid))
    response = ephemeral_turn(offline, world, snapshot, option)
    assert response.status_code == 409, response.text
    assert not fake.calls and not calls


@pytest.mark.parametrize("case", ["blocked", "missing", "invalid", "target", "invalid_probability_branch",
    "high_impact", "duplicate_label", "no_op", "overflow", "objective", "opportunity"])
def test_pool_excludes_unsupported_or_non_executable_actions(case):
    from app.services.state_engine import create_initial_world_state
    from test_objective_resolution import check_config
    from test_director_opportunities import configure
    world = world_fixture()
    state = create_initial_world_state(world)
    mechanics = world.world_bible.mechanics
    rule = mechanics["actions"][RULE]
    if case == "blocked":
        state.entity_attributes["character:hero"]["supply"] = 1
    elif case == "missing":
        state.entity_attributes["character:hero"].pop("supply")
    elif case == "invalid":
        state.entity_attributes["character:hero"]["supply"] = 99
    elif case == "target":
        rule["requires_target"] = True
    elif case == "invalid_probability_branch":
        rule["success_percent"] = 50
        rule["failure_effects"] = [{"role": "actor", "attribute": "supply", "op": "add", "value": -1}]
    elif case == "high_impact":
        rule["minutes"] = 120
    elif case == "duplicate_label":
        mechanics["actions"]["alias"] = copy.deepcopy(rule)
    elif case == "no_op":
        rule["minutes"] = 0
        rule["costs"][0]["value"] = 0
    elif case == "overflow":
        for i in range(19):
            mechanics["actions"][f"extra_{i}"] = {"label": f"检查区域{i}", "minutes": 1}
    elif case == "objective":
        mechanics["attributes"]["aptitude"] = {"kind": "integer", "label": "能力",
            "default": 80, "minimum": 0, "maximum": 100, "unit": "skill-point"}
        state.entity_attributes["character:hero"]["aptitude"] = 80
        rule["objective_check"] = check_config(unit="wrong-unit")
    else:
        configure(world)
        state = create_initial_world_state(world)
    prior = state.model_dump_json()
    options = action_options(world, state, ("ephemeral",))
    assert RULE not in {o.selection.action_id for o in options}
    if case in {"overflow", "invalid", "missing", "opportunity"}:
        assert not options
    assert state.model_dump_json() == prior


def test_structured_sqlite_rollback_retry_and_restore_epoch(offline, monkeypatch):
    world = world_fixture()
    sid, snapshot = saved_fixture(world)
    fake, calls = configure_api(monkeypatch, {"time_advance_minutes": 0})
    selection = choose(saved_options(offline, sid))
    before = get_session(sid)
    backup = create_database_backup()
    with get_connection() as db:
        db.execute("CREATE TRIGGER fail_structured BEFORE INSERT ON session_turns "
                   "BEGIN SELECT RAISE(ABORT, 'synthetic rollback'); END")
    client = TestClient(main_module.app, raise_server_exceptions=False)
    assert saved_turn(client, sid, selection).status_code == 500
    after = get_session(sid)
    for field in ("world_state", "history", "runtime_metadata", "turn_count"):
        assert after[field] == before[field]
    with get_connection() as db:
        db.execute("DROP TRIGGER fail_structured")
    accepted = ok(saved_turn(client, sid, selection))
    assert accepted["world_state"]["entity_attributes"]["character:hero"]["supply"] == 0
    assert restore_database_backup(backup) == 1
    assert get_session(sid)["world_state"].model_dump(mode="json") == snapshot
    assert saved_turn(client, sid, selection).status_code == 409
    fresh = choose(saved_options(client, sid))
    assert fresh["option_id"] != selection["option_id"]
    # W2 preserves committed request IDs across restores; a newly issued
    # option still requires a new request identity, not a replay of "option".
    assert saved_turn(client, sid, fresh).status_code == 409
    assert get_session(sid)["world_state"].model_dump(mode="json") == snapshot
    assert saved_turn(client, sid, selection, "after-restore-stale").status_code == 409
    assert ok(saved_turn(client, sid, fresh, "after-restore-fresh"))["world_state"]["entity_attributes"]["character:hero"]["supply"] == 0
    assert not fake.calls


def test_ephemeral_initial_options_and_mixed_turns_keep_authoritative_snapshot(offline, monkeypatch):
    world = world_fixture()
    fake, calls = configure_api(monkeypatch, {"time_advance_minutes": 0})
    body = {"world": world.model_dump(mode="json")}
    first = ok(offline.post("/api/game/action-options", json=body))
    assert first == ok(offline.post("/api/game/action-options", json=body))
    assert first["revision"] == 0
    result = ok(offline.post("/api/game/turn", json={
        **body, "structured_action": choose(first)}))
    state = result["world_state"]
    assert state["turn_index"] == 1
    assert state["entity_attributes"]["character:hero"]["supply"] == 0
    stale = ephemeral_turn(offline, world, state, choose(first))
    assert stale.status_code == 409
    text = ok(offline.post("/api/game/turn", json={
        **body, "world_state": state, "player_action": "观察"}))
    assert text["execution_status"]=="read_only" and text["world_state"]==state
    advanced=ok(offline.post("/api/game/turn",json={
        **body,"world_state":state,"player_action":"等待1分钟"}))
    after=advanced["world_state"]
    assert after["turn_index"]==2
    assert after["entity_attributes"]["character:hero"]["supply"]==0
    options = ephemeral_options(offline, world, after)
    assert options["revision"] == 2
    assert [o["selection"]["action_id"] for o in options["options"]] == ["inspect"]
    final = ok(ephemeral_turn(offline, world, after, choose(options, "inspect")))
    assert final["world_state"]["turn_index"] == 3
    assert final["world_state"]["entity_attributes"]["character:hero"]["supply"] == 0


def probability_world(percent=50):
    world = world_fixture()
    rule = world.world_bible.mechanics["actions"][RULE]
    rule["success_percent"] = percent
    rule["success_effects"] = [{"role": "actor", "attribute": "supply", "op": "add", "value": 3}]
    rule["failure_effects"] = [{"role": "actor", "attribute": "supply", "op": "add", "value": 1}]
    return world


@pytest.mark.parametrize("percent,branch,allowed", [
    (50, "success", False), (50, "failure", False),
    (100, "failure", True), (0, "success", True),
    (50, None, True), (0, None, True), (100, None, True),
])
def test_probability_reachable_branches_and_no_random_discovery(offline, monkeypatch, percent, branch, allowed):
    from app.services import rule_engine
    world = probability_world(percent)
    if branch:
        world.world_bible.mechanics["actions"][RULE][branch + "_effects"][0]["value"] = -1
    sid, snapshot = saved_fixture(world)
    before = get_session(sid)
    def forbidden(*args, **kwargs):
        pytest.fail("option discovery must not instantiate an RNG")
    monkeypatch.setattr(rule_engine, "Random", forbidden)
    fake, calls = configure_api(monkeypatch, {"time_advance_minutes": 0})
    for discovery in (lambda: saved_options(offline, sid),
                      lambda: ephemeral_options(offline, world, snapshot)):
        first = discovery()
        assert discovery() == first
        options = [o for o in first["options"] if o["selection"]["action_id"] == RULE]
        assert bool(options) == allowed
        for option in options:
            assert set(option) == {"selection", "label", "minutes"}
            assert set(option["selection"]) == {"action_id", "revision", "option_id"}
    after = get_session(sid)
    for field in ("world_state", "history", "runtime_metadata", "turn_count"):
        assert after[field] == before[field]
    assert not fake.calls and not calls


@pytest.mark.parametrize("draw,expected_value", [(0, 3), (99, 1)])
def test_probability_actual_dual_api_settlement_and_saved_replay(offline, monkeypatch, draw, expected_value):
    from app.services import rule_engine
    world = probability_world()
    sid, snapshot = saved_fixture(world)
    fake, calls = configure_api(monkeypatch, {"time_advance_minutes": 0})
    draws = []

    class TracedRandom:
        def __init__(self, seed):
            self.seed = seed
        def randrange(self, stop):
            assert stop == 100
            draws.append(self.seed)
            return draw

    monkeypatch.setattr(rule_engine, "Random", TracedRandom)
    saved = choose(saved_options(offline, sid))
    temporary = choose(ephemeral_options(offline, world, snapshot))
    assert not draws and not calls and not fake.calls
    a = ok(saved_turn(offline, sid, saved))
    assert len(draws) == 1
    b = ok(ephemeral_turn(offline, world, snapshot, temporary))
    assert len(draws) == 2 and draws[0] == draws[1]
    for result in (a, b):
        state = result["world_state"]
        assert state["turn_index"] == snapshot["turn_index"] + 1
        assert state["minute_of_day"] == snapshot["minute_of_day"] + 10
        assert state["entity_attributes"]["character:hero"]["supply"] == expected_value
        assert result["model"] == "local-rule-engine"
        event, = [e for e in state["events"] if e["id"] == f"turn-{state['turn_index']}-rule-{RULE}"]
        if draw < 50:
            assert event["summary"] in result["turn"]["narration"]
            assert result["turn"]["chapter"].startswith("行动结算")
        else:
            assert "未达成预期" in event["summary"]
            # A retained failure receipt deliberately renders the generic
            # safe outcome, not the success-path event-summary narration.
            assert result["turn"]["chapter"] == "行动未达成预期"
            assert result["turn"]["narration"] == "行动已经结算，但未达成预期。已接受的世界变化仍然保留。"
    assert a["world_state"] == b["world_state"]
    assert a["turn"] == b["turn"]
    committed = get_session(sid)
    replay = saved_turn(offline, sid, saved)
    assert replay.status_code == 409
    assert replay.json()["detail"]["code"] == "request_already_committed"
    stale = saved_turn(offline, sid, saved, "another-id")
    assert stale.status_code == 409
    assert stale.json()["detail"]["code"] == "invalid_action_option"
    after = get_session(sid)
    for field in ("world_state", "history", "runtime_metadata", "turn_count"):
        assert after[field] == committed[field]
    assert len(draws) == 2 and calls == [1, 1] and not fake.calls


@pytest.mark.parametrize("percent", [0, 1, 50, 99, 100])
def test_probability_endpoint_optimization_preserves_seeded_f2_outcome(percent):
    from app.services.rule_engine import MechanicsState, EntityState, RuleActionRequest, execute_action
    from app.services.world_profile import resolve_world_profile
    world = probability_world(percent)
    package = resolve_world_profile(world.world_bible).rule_package
    actor = "character:hero"
    state = MechanicsState(entities={actor: EntityState(location_id="here", attributes={"supply": 2})})
    for seed in range(100):
        expected = Random(seed).randrange(100) < percent
        result = execute_action(package, state, RuleActionRequest(rule_id=RULE, actor_id=actor), seed=seed)
        assert result.status == ("success" if expected else "failure")
        assert result.minutes == 10
        assert result.state.entities[actor].attributes["supply"] == (3 if expected else 1)
        assert state.entities[actor].attributes["supply"] == 2


def contest_saved_fixture(world):
    from test_objective_contest import make_opening
    sid = create_session(world, make_opening())["session_id"]
    return sid, get_session(sid)["world_state"].model_dump(mode="json")


def assert_session_unchanged(sid, before):
    after = get_session(sid)
    for field in ("world_state", "history", "runtime_metadata", "turn_count"):
        assert after[field] == before[field]


@pytest.mark.parametrize("actor_wins", [True, False])
@pytest.mark.parametrize("natural",[False,True])
def test_fixed_contest_real_dual_api_and_replay(offline, monkeypatch, actor_wins, natural):
    from test_objective_contest import actual_world, side
    from app.services import rule_engine
    world = actual_world(**({} if actor_wins else {
        "actor": side(compatibility_bp=0), "target": side(points_per_round=2)}))
    sid, snapshot = contest_saved_fixture(world)
    before = get_session(sid)
    original_world = world.model_dump_json()
    fake, calls = configure_api(monkeypatch, {"time_advance_minutes": 0})
    def forbidden(*args, **kwargs):
        pytest.fail("deterministic contest must not instantiate RNG")
    monkeypatch.setattr(rule_engine, "Random", forbidden)
    saved = saved_options(offline, sid)
    temporary = ephemeral_options(offline, world, snapshot)
    assert saved == saved_options(offline, sid)
    assert temporary == ephemeral_options(offline, world, snapshot)
    assert choose(saved, "practice") != choose(temporary, "practice")
    target = next(c for c in world.world_bible.characters if c.id == "mira")
    for pool in (saved, temporary):
        option, = pool["options"]
        assert option["label"] == "练习" and option["minutes"] == 3
        assert option["target"] == {"character_id": "mira", "name": target.name}
        assert option["minutes_are_limit"] is True
        assert set(option["selection"]) == {"action_id", "revision", "option_id"}
    assert_session_unchanged(sid, before)
    assert world.model_dump_json() == original_world and not fake.calls and not calls
    selected_saved=_selection_for_entry(offline,world,snapshot,saved,"practice",natural,sid=sid)
    selected_ephemeral=_selection_for_entry(offline,world,snapshot,temporary,"practice",natural)
    a = ok(saved_turn(offline, sid, selected_saved))
    b = ok(ephemeral_turn(offline, world, snapshot, selected_ephemeral))
    for result in (a, b):
        state = result["world_state"]
        assert result["model"] == "local-rule-engine"
        assert state["turn_index"] == snapshot["turn_index"] + 1
        assert (state["day_index"] - snapshot["day_index"]) * 1440 + state["minute_of_day"] - snapshot["minute_of_day"] == 3
        assert state["entity_attributes"]["character:lyra"] == (
            {"match_score": 5, "match_credit": 1} if actor_wins else {"match_score": 0, "match_credit": 4})
        assert state["entity_attributes"]["character:mira"] == (
            {"match_score": 3, "match_credit": 1} if actor_wins else {"match_score": 5, "match_credit": 1})
        event, = [e for e in state["events"] if e["id"] == "turn-1-rule-practice"]
        assert "mira" in event["participant_character_ids"]
        assert ("actor_objective" if actor_wins else "target_objective") in event["summary"]
        assert event["summary"] in result["turn"]["narration"]
        assert state["model_usage_total_calls"] == snapshot["model_usage_total_calls"]
    assert a["world_state"] == b["world_state"] and a["turn"] == b["turn"]
    committed = get_session(sid)
    assert committed["world_state"].model_dump(mode="json") == a["world_state"]
    replay = saved_turn(offline, sid, selected_saved)
    assert replay.status_code == 409
    assert replay.json()["detail"]["code"] == "request_already_committed"
    assert saved_turn(offline, sid, choose(saved, "practice"), "stale").status_code == 409
    assert not saved_options(offline, sid)["options"]
    assert_session_unchanged(sid, committed)
    assert not fake.calls and calls == [1, 1]


@pytest.mark.parametrize("fault,status", [
    ("forged", 409), ("revision", 409), ("cross_session", 409),
    ("cross_api", 409), ("target_id", 422), ("round_budget", 422),
    ("points_per_round", 422),
])
def test_fixed_contest_rejects_untrusted_selection(offline, monkeypatch, fault, status):
    from test_objective_contest import actual_world
    world = actual_world()
    sid, snapshot = contest_saved_fixture(world)
    before = get_session(sid)
    fake, calls = configure_api(monkeypatch, {"time_advance_minutes": 0})
    saved = choose(saved_options(offline, sid), "practice")
    temporary = choose(ephemeral_options(offline, world, snapshot), "practice")
    if fault == "cross_session":
        other, _ = contest_saved_fixture(world)
        saved = choose(saved_options(offline, other), "practice")
    elif fault == "cross_api":
        saved, temporary = temporary, saved
    elif fault == "forged":
        saved["option_id"] = temporary["option_id"] = "0" * 64
    elif fault == "revision":
        saved["revision"] += 1
        temporary["revision"] += 1
    else:
        saved[fault] = temporary[fault] = "character:lyra" if fault == "target_id" else 99
    assert saved_turn(offline, sid, saved).status_code == status
    if fault != "cross_session":
        assert ephemeral_turn(offline, world, snapshot, temporary).status_code == status
    assert_session_unchanged(sid, before)
    assert not fake.calls and not calls


@pytest.mark.parametrize("fault", ["missing_target", "duplicate_target", "away", "self",
    "missing_value", "invalid_value", "terminal", "stalemate", "condition"])
def test_fixed_contest_withholds_unavailable_counterpart(fault):
    from test_objective_contest import actual_world, make_opening, side
    from app.schemas import NPCScheduleEntry
    from app.services.state_engine import create_initial_world_state
    world = actual_world(**({"actor": side(compatibility_bp=0),
                             "target": side(compatibility_bp=0)} if fault == "stalemate" else {}))
    state = create_initial_world_state(world, make_opening())
    rival = next(c for c in world.world_bible.characters if c.id == "mira")
    rule = world.world_bible.mechanics["actions"]["practice"]
    if fault == "missing_target":
        world.world_bible.characters = [c for c in world.world_bible.characters if c.id != "mira"]
    elif fault == "duplicate_target":
        world.world_bible.characters.append(rival.model_copy(deep=True))
    elif fault == "away":
        rival.daily_schedule = [NPCScheduleEntry(id="away", start_minute=0, end_minute=1439,
                                                location_id="archive", activity="阅读")]
    elif fault == "self":
        rule["objective_contest"]["target_character_id"] = "lyra"
    elif fault == "missing_value":
        del state.entity_attributes["character:mira"]["match_credit"]
    elif fault == "invalid_value":
        state.entity_attributes["character:mira"]["match_credit"] = 999
    elif fault == "terminal":
        state.entity_attributes["character:mira"]["match_score"] = 5
    elif fault == "condition":
        rule["conditions"] = [{"role": "target", "attribute": "match_credit", "op": "gte", "value": 5}]
    before = state.model_dump_json()
    assert not action_options(world, state, ("ephemeral",))
    assert state.model_dump_json() == before


def test_fixed_contest_digest_binds_snapshot_and_configured_parameters(offline, monkeypatch):
    from test_objective_contest import actual_world
    world = actual_world()
    sid, snapshot = contest_saved_fixture(world)
    fake, calls = configure_api(monkeypatch, {"time_advance_minutes": 0})
    original = choose(ephemeral_options(offline, world, snapshot), "practice")
    changed = copy.deepcopy(snapshot)
    changed["entity_attributes"]["character:mira"]["match_credit"] = 5
    fresh = choose(ephemeral_options(offline, world, changed), "practice")
    assert fresh["revision"] == original["revision"] and fresh != original
    assert ephemeral_turn(offline, world, changed, original).status_code == 409
    world.world_bible.mechanics["actions"]["practice"]["objective_contest"]["target"]["points_per_round"] = 2
    configured = choose(ephemeral_options(offline, world, snapshot), "practice")
    assert configured != original
    assert ephemeral_turn(offline, world, snapshot, original).status_code == 409
    assert not fake.calls and not calls


def checked_world(difficulty=72):
    from test_objective_resolution import fixture, mechanics
    world, _ = fixture()
    world.world_bible.mechanics = mechanics(difficulty=difficulty)
    return world


@pytest.mark.parametrize("difficulty,gain", [(72, 10), (73, 1)])
@pytest.mark.parametrize("natural",[False,True])
def test_objective_check_structured_dual_api_and_replay(offline, monkeypatch, difficulty, gain, natural):
    from app.services import rule_engine
    world = checked_world(difficulty)
    sid, snapshot = contest_saved_fixture(world)
    before = get_session(sid)
    original_world = world.model_dump_json()
    fake, calls = configure_api(monkeypatch, {"time_advance_minutes": 0})
    def forbidden(*args, **kwargs):
        pytest.fail("objective check must not instantiate RNG")
    monkeypatch.setattr(rule_engine, "Random", forbidden)
    saved = saved_options(offline, sid)
    temporary = ephemeral_options(offline, world, snapshot)
    assert saved == saved_options(offline, sid)
    assert temporary == ephemeral_options(offline, world, snapshot)
    assert choose(saved, "practice") != choose(temporary, "practice")
    assert_session_unchanged(sid, before)
    assert world.model_dump_json() == original_world
    assert not fake.calls and not calls
    selected_saved=_selection_for_entry(offline,world,snapshot,saved,"practice",natural,sid=sid)
    selected_ephemeral=_selection_for_entry(offline,world,snapshot,temporary,"practice",natural)
    a = ok(saved_turn(offline, sid, selected_saved))
    b = ok(ephemeral_turn(offline, world, snapshot, selected_ephemeral))
    for result in (a, b):
        state = result["world_state"]
        assert result["model"] == "local-rule-engine"
        assert state["turn_index"] == snapshot["turn_index"] + 1
        assert (state["day_index"] - snapshot["day_index"]) * 1440 + state["minute_of_day"] - snapshot["minute_of_day"] == 15
        assert state["entity_attributes"]["character:lyra"] == {
            "aptitude": 80, "energy": 35, "progress": gain}
        event, = [e for e in state["events"] if e["id"] == "turn-1-rule-practice"]
        assert "URE Check-v1/fixture-v1" in event["summary"]
        assert "有效值=72" in event["summary"]
        assert ("；通过】" if gain == 10 else "；未通过】") in event["summary"]
        if gain == 10:
            assert event["summary"] in result["turn"]["narration"]
        else:
            assert result["turn"]["chapter"] == "行动未达成预期"
            assert result["turn"]["narration"] == "行动已经结算，但未达成预期。已接受的世界变化仍然保留。"
        assert state["model_usage_total_calls"] == snapshot["model_usage_total_calls"]
    assert a["world_state"] == b["world_state"] and a["turn"] == b["turn"]
    committed = get_session(sid)
    assert committed["world_state"].model_dump(mode="json") == a["world_state"]
    replay = saved_turn(offline, sid, selected_saved)
    assert replay.status_code == 409
    assert replay.json()["detail"]["code"] == "request_already_committed"
    assert saved_turn(offline, sid, choose(saved, "practice"), "stale").status_code == 409
    assert_session_unchanged(sid, committed)
    assert not fake.calls and calls == [1, 1]


@pytest.mark.parametrize("difficulty,damage", [
    (72, "missing"), (72, "invalid"), (72, "energy"),
    (72, "overflow"), (73, "overflow"), (72, "wrong_unit"),
])
def test_objective_check_withholds_illegal_snapshot_or_settlement(difficulty, damage):
    from app.services.state_engine import create_initial_world_state
    from test_objective_resolution import make_opening
    world = checked_world(difficulty)
    state = create_initial_world_state(world, make_opening())
    actor = state.entity_attributes["character:lyra"]
    if damage == "missing":
        del actor["aptitude"]
    elif damage == "invalid":
        actor["aptitude"] = 999
    elif damage == "energy":
        actor["energy"] = 4
    elif damage == "overflow":
        actor["progress"] = 100
    else:
        world.world_bible.mechanics["actions"]["practice"]["objective_check"]["unit"] = "wrong-unit"
    prior = state.model_dump_json()
    authored = world.model_dump_json()
    assert not action_options(world, state, ("ephemeral",))
    assert state.model_dump_json() == prior and world.model_dump_json() == authored


@pytest.mark.parametrize("field,value", [("difficulty", 0), ("efficiency_bp", 20000), ("outcome", "success")])
def test_objective_check_rejects_client_parameters(offline, monkeypatch, field, value):
    world = checked_world(73)
    sid, snapshot = contest_saved_fixture(world)
    before = get_session(sid)
    fake, calls = configure_api(monkeypatch, {"time_advance_minutes": 0})
    saved = choose(saved_options(offline, sid), "practice")
    temporary = choose(ephemeral_options(offline, world, snapshot), "practice")
    saved[field] = temporary[field] = value
    assert saved_turn(offline, sid, saved).status_code == 422
    assert ephemeral_turn(offline, world, snapshot, temporary).status_code == 422
    assert_session_unchanged(sid, before)
    assert not fake.calls and not calls


def test_objective_check_parameter_and_snapshot_binding(offline, monkeypatch):
    world = checked_world(73)
    sid, snapshot = contest_saved_fixture(world)
    fake, calls = configure_api(monkeypatch, {"time_advance_minutes": 0})
    original = choose(ephemeral_options(offline, world, snapshot), "practice")
    changed = copy.deepcopy(snapshot)
    changed["entity_attributes"]["character:lyra"]["aptitude"] = 90
    assert choose(ephemeral_options(offline, world, changed), "practice") != original
    assert ephemeral_turn(offline, world, changed, original).status_code == 409
    world.world_bible.mechanics["actions"]["practice"]["objective_check"]["difficulty"] = 72
    assert choose(ephemeral_options(offline, world, snapshot), "practice") != original
    assert ephemeral_turn(offline, world, snapshot, original).status_code == 409
    assert not fake.calls and not calls


def test_objective_check_failed_sqlite_commit_is_atomic(offline, monkeypatch):
    world = checked_world(73)
    sid, snapshot = contest_saved_fixture(world)
    fake, calls = configure_api(monkeypatch, {"time_advance_minutes": 0})
    selection = choose(saved_options(offline, sid), "practice")
    before = get_session(sid)
    with get_connection() as db:
        db.execute("CREATE TRIGGER fail_check BEFORE INSERT ON session_turns "
                   "BEGIN SELECT RAISE(ABORT, 'synthetic rollback'); END")
    client = TestClient(main_module.app, raise_server_exceptions=False)
    assert saved_turn(client, sid, selection).status_code == 500
    assert_session_unchanged(sid, before)
    assert get_session(sid)["world_state"].model_dump(mode="json") == snapshot
    with get_connection() as db:
        db.execute("DROP TRIGGER fail_check")
    result = ok(saved_turn(client, sid, selection))
    assert result["world_state"]["entity_attributes"]["character:lyra"] == {
        "aptitude": 80, "energy": 35, "progress": 1}
    assert saved_turn(client, sid, selection).status_code == 409
    assert not fake.calls


def structured_work_world(kind="progress", gated=False):
    from test_objective_work import fixture, mechanics, gated_mechanics
    world, _ = fixture()
    world.world_bible.mechanics = gated_mechanics(kind) if gated else mechanics(kind)
    return world


@pytest.mark.parametrize("kind", ["progress", "production"])
@pytest.mark.parametrize("gated", [False, True])
@pytest.mark.parametrize("natural",[False,True])
def test_structured_work_dual_api_and_exact_replay(offline, monkeypatch, kind, gated, natural):
    from app.services import rule_engine
    world = structured_work_world(kind, gated)
    sid, snapshot = contest_saved_fixture(world)
    before = get_session(sid)
    authored = world.model_dump_json()
    fake, calls = configure_api(monkeypatch, {"time_advance_minutes": 0})
    def forbidden(*args, **kwargs):
        pytest.fail("objective work must not instantiate RNG")
    monkeypatch.setattr(rule_engine, "Random", forbidden)
    saved = saved_options(offline, sid)
    temporary = ephemeral_options(offline, world, snapshot)
    assert saved == saved_options(offline, sid)
    assert temporary == ephemeral_options(offline, world, snapshot)
    assert choose(saved, "practice") != choose(temporary, "practice")
    for pool in (saved, temporary):
        option, = pool["options"]
        assert option["minutes"] == (8 if kind == "progress" else 6)
        assert option["minutes_are_limit"] is True
        assert "target" not in option
    assert_session_unchanged(sid, before)
    assert world.model_dump_json() == authored and not fake.calls and not calls
    selected_saved=_selection_for_entry(offline,world,snapshot,saved,"practice",natural,sid=sid)
    selected_ephemeral=_selection_for_entry(offline,world,snapshot,temporary,"practice",natural)
    a = ok(saved_turn(offline, sid, selected_saved))
    b = ok(ephemeral_turn(offline, world, snapshot, selected_ephemeral))
    expected = {"energy": 0, "progress": 4} if kind == "progress" else {"energy": 1, "progress": 2}
    if gated:
        expected["skill"] = 6
    for result in (a, b):
        state = result["world_state"]
        assert result["model"] == "local-rule-engine"
        assert state["turn_index"] == snapshot["turn_index"] + 1
        elapsed = (state["day_index"] - snapshot["day_index"]) * 1440 + state["minute_of_day"] - snapshot["minute_of_day"]
        assert elapsed == (3 if kind == "progress" else 4)
        assert state["entity_attributes"]["character:lyra"] == expected
        event, = [e for e in state["events"] if e["id"] == "turn-1-rule-practice"]
        assert "URE Work-v1/work-fixture-v1" in event["summary"]
        assert "resource_limit" in event["summary"]
        assert event["summary"] in result["turn"]["narration"]
        assert "Synthetic constants." not in event["summary"]
        if gated:
            assert "URE Check-v1/gate-fixture-v1" in event["summary"]
            assert "Private reviewer note." not in event["summary"]
        assert state["model_usage_total_calls"] == snapshot["model_usage_total_calls"]
    assert a["world_state"] == b["world_state"] and a["turn"] == b["turn"]
    committed = get_session(sid)
    assert committed["world_state"].model_dump(mode="json") == a["world_state"]
    replay = saved_turn(offline, sid, selected_saved)
    assert replay.status_code == 409
    assert replay.json()["detail"]["code"] == "request_already_committed"
    assert saved_turn(offline, sid, choose(saved, "practice"), "stale").status_code == 409
    assert_session_unchanged(sid, committed)
    assert not fake.calls and calls == [1, 1]


@pytest.mark.parametrize("kind", ["progress", "production"])
@pytest.mark.parametrize("damage", ["empty", "full", "missing_input", "invalid_input", "gate_low", "gate_missing", "gate_invalid"])
def test_structured_work_withholds_blocked_recipe(kind, damage):
    from app.services.state_engine import create_initial_world_state
    from test_objective_work import make_opening
    world = structured_work_world(kind, gated=True)
    state = create_initial_world_state(world, make_opening())
    actor = state.entity_attributes["character:lyra"]
    if damage == "empty":
        actor["energy"] = 0
    elif damage == "full":
        actor["progress"] = 5
    elif damage == "missing_input":
        del actor["energy"]
    elif damage == "invalid_input":
        actor["energy"] = 101
    elif damage == "gate_low":
        actor["skill"] = 5
    elif damage == "gate_missing":
        del actor["skill"]
    else:
        actor["skill"] = 21
    before = state.model_dump_json()
    assert not action_options(world, state, ("ephemeral",))
    assert state.model_dump_json() == before


@pytest.mark.parametrize("field,value", [("requested_batches", 99), ("minutes", 1), ("difficulty", 0)])
def test_structured_work_rejects_client_parameters(offline, monkeypatch, field, value):
    world = structured_work_world("production", gated=True)
    sid, snapshot = contest_saved_fixture(world)
    before = get_session(sid)
    fake, calls = configure_api(monkeypatch, {"time_advance_minutes": 0})
    saved = choose(saved_options(offline, sid), "practice")
    temporary = choose(ephemeral_options(offline, world, snapshot), "practice")
    saved[field] = temporary[field] = value
    assert saved_turn(offline, sid, saved).status_code == 422
    assert ephemeral_turn(offline, world, snapshot, temporary).status_code == 422
    assert_session_unchanged(sid, before)
    assert not fake.calls and not calls


def test_structured_work_rejects_changed_recipe_or_gate_snapshot(offline, monkeypatch):
    world = structured_work_world("production", gated=True)
    sid, snapshot = contest_saved_fixture(world)
    fake, calls = configure_api(monkeypatch, {"time_advance_minutes": 0})
    original = choose(ephemeral_options(offline, world, snapshot), "practice")
    changed = copy.deepcopy(snapshot)
    changed["entity_attributes"]["character:lyra"]["skill"] = 5
    assert not ephemeral_options(offline, world, changed)["options"]
    assert ephemeral_turn(offline, world, changed, original).status_code == 409
    world.world_bible.mechanics["actions"]["practice"]["objective_work"]["requested_batches"] = 2
    assert choose(ephemeral_options(offline, world, snapshot), "practice") != original
    assert ephemeral_turn(offline, world, snapshot, original).status_code == 409
    assert not fake.calls and not calls


def open_structured_slot(offline, monkeypatch, *, gated=False):
    from test_director_opportunities import prepare, configure, configure_numeric_allocation, both, records
    from test_f6_exit_matrix import seed
    world, initial, payload = prepare()
    configure(world, goal="g2")
    if gated:
        configure_numeric_allocation(world, initial, qualified=1)
    fake, calls = configure_api(monkeypatch, payload)
    sid = seed(world, initial)
    assert not saved_options(offline, sid)["options"]
    observed=both(offline,world,initial.model_dump(mode="json"),sid,"观察","read-only-before-open")
    assert observed["execution_status"]=="read_only"
    assert not records(observed["world_state"]) and not fake.calls and not calls
    # The F7 fixture deliberately supplies a legal story delta and uses the
    # existing fake narrative adapter. It is not an observation or JEV grant.
    opened=both(offline,world,initial.model_dump(mode="json"),sid,"与米拉共同推进当前剧情任务","open")
    snapshot = opened["world_state"]
    assert records(snapshot)[0]["claimed_turn"] is None
    return world, initial, snapshot, sid, fake, calls


@pytest.mark.parametrize("kind", ["claim", "gated_claim", "decline"])
@pytest.mark.parametrize("natural",[False,True])
def test_structured_opportunity_actual_dual_api_lifecycle(offline, monkeypatch, kind, natural):
    from app.services import rule_engine
    from app.services.opportunity_rules import claim_available, decline_available
    from test_director_decline import open_slot, component, DECLINE, REFUSE
    from test_director_opportunities import RULE as CLAIM, LABEL, records
    if kind == "decline":
        world, initial, snapshot, sid, fake, calls = open_slot(offline, monkeypatch)
        key, label = DECLINE, REFUSE
    else:
        world, initial, snapshot, sid, fake, calls = open_structured_slot(
            offline, monkeypatch, gated=kind == "gated_claim")
        key, label = CLAIM, LABEL
    before = get_session(sid)
    authored = world.model_dump_json()
    start_calls = list(calls)
    start_fake = list(fake.calls)
    def no_rng(*args, **kwargs):
        pytest.fail("structured opportunity must not draw RNG")
    monkeypatch.setattr(rule_engine, "Random", no_rng)
    saved = saved_options(offline, sid)
    ephemeral = ephemeral_options(offline, world, snapshot)
    assert saved == saved_options(offline, sid)
    assert ephemeral == ephemeral_options(offline, world, snapshot)
    assert choose(saved, key) != choose(ephemeral, key)
    assert_session_unchanged(sid, before)
    assert world.model_dump_json() == authored
    assert fake.calls == start_fake and calls == start_calls
    selected_saved=_selection_for_entry(offline,world,snapshot,saved,key,natural,sid=sid)
    selected_ephemeral=_selection_for_entry(offline,world,snapshot,ephemeral,key,natural)
    a = ok(saved_turn(offline, sid, selected_saved))
    b = ok(ephemeral_turn(offline, world, snapshot, selected_ephemeral))
    assert a["world_state"] == b["world_state"] and a["turn"] == b["turn"]
    after = a["world_state"]
    rev = snapshot["turn_index"] + 1
    assert after["turn_index"] == rev
    assert (after["day_index"], after["minute_of_day"]) == (snapshot["day_index"], snapshot["minute_of_day"])
    assert a["model"] == b["model"] == "local-rule-engine"
    event, = [e for e in after["events"] if e["id"] == f"turn-{rev}-rule-{key}"]
    assert event["actor_ref"] == {"kind": "character", "id": "hero"}
    assert label in event["summary"] and label in a["turn"]["narration"]
    if kind == "decline":
        assert component(after)["schema_version"] == 2
        assert component(after)["data"] == {**component(snapshot)["data"], "declined_turn": rev}
        assert after["entity_attributes"] == snapshot["entity_attributes"]
    else:
        assert records(after)[0]["claimed_turn"] == rev
        assert after["entity_attributes"]["character:hero"]["credit"] == 1
        if kind == "gated_claim":
            assert after["entity_attributes"]["character:hero"]["qualification"] == 1
    state = WorldState.model_validate(after)
    assert not claim_available(world, state, "slot")
    assert not decline_available(world, state, "slot")
    assert not {CLAIM, DECLINE} & {o["selection"]["action_id"] for o in saved_options(offline, sid)["options"]}
    committed = get_session(sid)
    assert committed["history"][-1] == label
    assert committed["world_state"].model_dump(mode="json") == after
    assert saved_turn(offline, sid, selected_saved).json()["detail"]["code"] == "request_already_committed"
    assert saved_turn(offline, sid, choose(saved, key), "stale").status_code == 409
    assert ephemeral_turn(offline, world, after, choose(ephemeral, key)).status_code == 409
    assert_session_unchanged(sid, committed)
    assert fake.calls == start_fake and calls == start_calls + [rev, rev]


@pytest.mark.parametrize("fault", ["expired", "missing_event", "wrong_location", "duplicate_record",
                                   "duplicate_definition", "duplicate_label", "wrong_actor", "duplicate_actor",
                                   "reward_full", "gate_lost", "gate_missing", "gate_invalid"])
def test_structured_opportunity_rejects_unavailable_or_invalid_snapshot(offline, monkeypatch, fault):
    from test_director_opportunities import RULE as CLAIM, OPEN
    world, initial, snapshot, sid, fake, calls = open_structured_slot(
        offline, monkeypatch, gated=fault.startswith("gate_"))
    before = get_session(sid)
    start_calls, start_fake = list(calls), list(fake.calls)
    original = choose(ephemeral_options(offline, world, snapshot), CLAIM)
    state = WorldState.model_validate(snapshot)
    if fault == "expired":
        state.minute_of_day += 120
    elif fault == "missing_event":
        state.events = [e for e in state.events if e.id != OPEN]
    elif fault == "wrong_location":
        state.current_location_id = None
    elif fault == "duplicate_record":
        state.entity_states.append(next(e for e in state.entity_states if e.ref.kind == "opportunity").model_copy(deep=True))
    elif fault == "duplicate_definition":
        world.world_bible.entities.append(next(e for e in world.world_bible.entities if e.ref.kind == "opportunity").model_copy(deep=True))
    elif fault == "duplicate_label":
        world.world_bible.mechanics["actions"]["duplicate"] = copy.deepcopy(world.world_bible.mechanics["actions"][CLAIM])
    elif fault == "wrong_actor":
        world.protagonist_name = next(c.name for c in world.world_bible.characters if c.id == "mira")
    elif fault == "duplicate_actor":
        world.world_bible.characters.append(next(c for c in world.world_bible.characters if c.id == "hero").model_copy(deep=True))
    elif fault == "reward_full":
        state.entity_attributes["character:hero"]["credit"] = 10
    elif fault == "gate_lost":
        state.entity_attributes["character:hero"]["qualification"] = 0
    elif fault == "gate_missing":
        del state.entity_attributes["character:hero"]["qualification"]
    else:
        state.entity_attributes["character:hero"]["qualification"] = 999
    prior = state.model_dump_json()
    authored = world.model_dump_json()
    assert CLAIM not in {o.selection.action_id for o in action_options(world, state, ("ephemeral",))}
    assert state.model_dump_json() == prior and world.model_dump_json() == authored
    # Invalid duplicate definitions/records can also be rejected by request
    # schema validation before structured eligibility is reached.
    result = ephemeral_turn(offline, world, state.model_dump(mode="json"), original)
    assert result.status_code in {409, 422}, result.text
    assert_session_unchanged(sid, before)
    assert fake.calls == start_fake and calls == start_calls


@pytest.mark.parametrize("fault,status", [
    ("forged", 409), ("cross_scope", 409), ("actor", 422),
    ("target", 422), ("amount", 422), ("mixed_intent", 422),
])
def test_structured_opportunity_rejects_untrusted_intent(offline, monkeypatch, fault, status):
    from test_director_opportunities import RULE as CLAIM
    world, initial, snapshot, sid, fake, calls = open_structured_slot(offline, monkeypatch)
    before = get_session(sid)
    start_calls, start_fake = list(calls), list(fake.calls)
    saved = choose(saved_options(offline, sid), CLAIM)
    temporary = choose(ephemeral_options(offline, world, snapshot), CLAIM)
    extra = {}
    if fault == "forged":
        saved["option_id"] = temporary["option_id"] = "0" * 64
    elif fault == "cross_scope":
        saved, temporary = temporary, saved
    elif fault == "mixed_intent":
        extra["player_action"] = "拒绝领取"
    else:
        field = {"actor": "actor_id", "target": "target_id", "amount": "amount"}[fault]
        saved[field] = temporary[field] = 99 if fault == "amount" else "mira"
    assert saved_turn(offline, sid, saved, **extra).status_code == status
    assert ephemeral_turn(offline, world, snapshot, temporary, **extra).status_code == status
    assert_session_unchanged(sid, before)
    assert fake.calls == start_fake and calls == start_calls


def test_structured_opportunity_claim_rollback_retry(offline, monkeypatch):
    from test_director_opportunities import RULE as CLAIM, records
    world, initial, snapshot, sid, fake, calls = open_structured_slot(offline, monkeypatch)
    before = get_session(sid)
    start_fake = list(fake.calls)
    selection = choose(saved_options(offline, sid), CLAIM)
    with get_connection() as db:
        db.execute("CREATE TRIGGER fail_slot BEFORE INSERT ON session_turns "
                   "BEGIN SELECT RAISE(ABORT, 'synthetic rollback'); END")
    client = TestClient(main_module.app, raise_server_exceptions=False)
    assert saved_turn(client, sid, selection).status_code == 500
    assert_session_unchanged(sid, before)
    with get_connection() as db:
        db.execute("DROP TRIGGER fail_slot")
    result = ok(saved_turn(client, sid, selection))
    assert records(result["world_state"])[0]["claimed_turn"] == snapshot["turn_index"] + 1
    assert result["world_state"]["entity_attributes"]["character:hero"]["credit"] == 1
    assert saved_turn(client, sid, selection).status_code == 409
    assert fake.calls == start_fake


def test_fixed_contest_disclosure_binds_actual_configured_counterpart(offline, monkeypatch):
    from test_objective_contest import actual_world
    world = actual_world()
    rival = next(c for c in world.world_bible.characters if c.id == "mira")
    alternate = rival.model_copy(deep=True, update={"id": "other", "name": "新对手"})
    for schedule in alternate.daily_schedule:
        schedule.id = "other-harbor"
    world.world_bible.characters.append(alternate)
    sid, snapshot = contest_saved_fixture(world)
    before = get_session(sid)
    fake, calls = configure_api(monkeypatch, {"time_advance_minutes": 0})
    old, = ephemeral_options(offline, world, snapshot)["options"]
    assert old["target"] == {"character_id": "mira", "name": rival.name}
    world.world_bible.mechanics["actions"]["practice"]["objective_contest"]["target_character_id"] = "other"
    fresh, = ephemeral_options(offline, world, snapshot)["options"]
    assert fresh["target"] == {"character_id": "other", "name": "新对手"}
    assert fresh["selection"]["revision"] == old["selection"]["revision"]
    assert fresh["selection"] != old["selection"]
    assert ephemeral_turn(offline, world, snapshot, old["selection"]).status_code == 409
    assert ephemeral_turn(offline, world, snapshot, {**fresh["selection"], "target": old["target"]}).status_code == 422
    assert_session_unchanged(sid, before)
    assert not fake.calls and not calls
    result = ok(ephemeral_turn(offline, world, snapshot, fresh["selection"]))
    values = result["world_state"]["entity_attributes"]
    assert values["character:other"] == {"match_score": 3, "match_credit": 1}
    assert values["character:mira"] == snapshot["entity_attributes"]["character:mira"]
    event, = [e for e in result["world_state"]["events"] if e["id"] == "turn-1-rule-practice"]
    assert "other" in event["participant_character_ids"]
    assert "mira" not in event["participant_character_ids"]
    assert not fake.calls and calls == [1]


def semantic_world():
    world = world_fixture()
    world.world_bible.mechanics["actions"] = {
        "inspect": {"label": "检查库存", "minutes": 1},
        "rest": {"label": "休息", "minutes": 10,
                 "success_effects": [{"attribute": "supply", "op": "add", "value": 1}]},
    }
    return world


@pytest.mark.parametrize("reply,local", [
    ({"type": "choice", "choice": "local_1", "confidence": .9}, True),
    ({"type": "choice", "choice": "none", "confidence": .99}, False),
    ({"type": "choice", "choice": "ambiguous", "confidence": .99}, False),
    ({"type": "choice", "choice": "deepseek", "confidence": .99}, False),
    ({"type": "choice", "choice": "local_2", "confidence": 1}, False),
    ({"type": "choice", "choice": "local_1", "confidence": .74}, False),
    ({"type": "choice", "choice": "local_1", "confidence": 2}, False),
    ({"type": "choice", "choice": "local_1", "confidence": True}, False),
    ({"type": "choice", "choice": "local_1", "confidence": .99, "target_id": "mira"}, False),
    ({"type": "choice", "choice": "local_1", "confidence": .99, "parameters": {"amount": 3}}, False),
    ({"type": "choice", "choice": "local_1", "confidence": .99, "probabilities": {"local_0": .9, "local_1": .9}}, False),
])
def test_semantic_saved_actual_multi_candidate_router(offline, monkeypatch, reply, local):
    import json
    from functools import partial
    from app.services.decision_router import route_player_action
    from app.services.mock_jev_client import MockJevClient

    world = semantic_world()
    sid, snapshot = saved_fixture(world)
    fake, calls = configure_api(monkeypatch, {"time_advance_minutes": 0})
    jev = MockJevClient([{"answers": {"route": reply},
                         "usage": {"input_tokens": 12, "output_tokens": 2}}])
    monkeypatch.setattr(main_module, "route_player_action", partial(route_player_action, jev_client=jev))
    body = {"player_action": "我想歇一会儿", "request_id": "semantic"}
    result = ok(offline.post(f"/api/sessions/{sid}/turns", json=body))
    state = result["world_state"]
    assert len(jev.calls) == 1
    criteria = jev.calls[0].questions["route"]["criteria"]
    assert set(criteria) == {"local_0", "local_1", "none", "ambiguous", "deepseek"}
    context = json.loads(jev.calls[0].state)
    assert [c["id"] for c in context["candidate_actions"]] == ["inspect", "rest"]
    assert context["scene"]["location"]
    assert context["player_action"] == body["player_action"]
    assert state["entity_attributes"]["character:hero"]["supply"] == (3 if local else 2)
    assert any(e["id"] == "turn-1-rule-rest" for e in state["events"]) is local
    assert state["turn_index"] == snapshot["turn_index"] + int(local)
    assert not fake.calls and calls == ([1] if local else [])
    committed = get_session(sid)
    assert committed["world_state"].model_dump(mode="json") == state
    if local:
        assert sum(e["task_type"] == "action_routing" for e in state["model_usage"]) == 1
        assert committed["history"][-1] == body["player_action"]
    else:
        assert state == snapshot
        assert result["execution_status"] == "read_only"
        assert result["recipe_usage"]["pending_calls"] == 1
        assert body["player_action"] not in committed["history"]
    assert offline.post(f"/api/sessions/{sid}/turns", json=body).status_code == 409
    assert len(jev.calls) == 1 and not fake.calls


@pytest.mark.parametrize("phrase", [
    "陌生行动", "休息", "我想休息", "我不想歇一会儿", "我想歇一会儿还是散步",
    "我想如果下雨就歇会儿", "我想先歇会儿然后走", "我想歇10分钟",
    "我想知道怎么歇会儿", "我想歇会儿？", "我想攻击村庄", "I want to rest and walk",
])
def test_semantic_conservative_admission_preserves_existing_paths(phrase):
    from app.schemas import GameTurnRequest
    from app.services.state_engine import create_initial_world_state
    from app.services.structured_actions import semantic_intent_options

    world = semantic_world()
    state = create_initial_world_state(world, NEUTRAL)
    request = GameTurnRequest(world=world, world_state=state, player_action=phrase)
    before = request.model_dump_json()
    assert not semantic_intent_options(request)
    assert request.model_dump_json() == before


@pytest.mark.parametrize("fault", ["valid", "blocked", "overflow", "actor", "location"])
def test_semantic_pool_reuses_exact_ordinary_eligibility(fault):
    from app.schemas import GameTurnRequest
    from app.services.state_engine import create_initial_world_state
    from app.services.structured_actions import semantic_intent_options

    world = semantic_world()
    state = create_initial_world_state(world, NEUTRAL)
    if fault == "blocked":
        state.entity_attributes["character:hero"]["supply"] = 5
    elif fault == "overflow":
        for i in range(18):
            world.world_bible.mechanics["actions"]["extra_" + str(i)] = {
                "label": "普通动作" + str(i), "minutes": 1}
    elif fault == "actor":
        world.protagonist_name = "缺失人物"
    elif fault == "location":
        state.current_location_id = None
    request = GameTurnRequest(world=world, world_state=state, player_action="我想歇一会儿")
    before = request.model_dump_json()
    options = semantic_intent_options(request)
    expected = {"valid": ["inspect", "rest"], "blocked": ["inspect"]}.get(fault, [])
    assert [o.selection.action_id for o in options] == expected
    assert request.model_dump_json() == before


@pytest.mark.parametrize("reply,local", [
    ({"type": "choice", "choice": "local_1", "confidence": .9}, True),
    ({"type": "choice", "choice": "none", "confidence": .99}, False),
    ({"type": "choice", "choice": "ambiguous", "confidence": .99}, False),
    ({"type": "choice", "choice": "deepseek", "confidence": .99}, False),
    ({"type": "choice", "choice": "local_2", "confidence": 1}, False),
    ({"type": "choice", "choice": "local_1", "confidence": .74}, False),
    ({"type": "choice", "choice": "local_1", "confidence": 2}, False),
    ({"type": "choice", "choice": "local_1", "confidence": True}, False),
    ({"type": "choice", "choice": "local_1", "confidence": .99, "target_id": "mira"}, False),
    ({"type": "choice", "choice": "local_1", "confidence": .99, "parameters": {"amount": 3}}, False),
    ({"type": "choice", "choice": "local_1", "confidence": .99, "probabilities": {"local_0": .9, "local_1": .9}}, False),
    (TimeoutError("synthetic timeout"), False),
])
def test_semantic_ephemeral_actual_router_and_ledger(offline, monkeypatch, reply, local):
    import json
    from functools import partial
    from app.services.decision_router import route_player_action
    from app.services.mock_jev_client import MockJevClient

    world = semantic_world()
    sid, snapshot = saved_fixture(world)
    before = get_session(sid)
    fake, calls = configure_api(monkeypatch, {"time_advance_minutes": 0})
    answer = reply if isinstance(reply, Exception) else {"answers": {"route": reply},
                         "usage": {"input_tokens": 12, "output_tokens": 2}}
    jev = MockJevClient([answer, answer])
    monkeypatch.setattr(main_module, "route_player_action", partial(route_player_action, jev_client=jev))
    body = {"world": world.model_dump(mode="json"), "world_state": snapshot,
            "player_action": "我想歇一会儿"}
    ephemeral = ok(offline.post("/api/game/turn", json=body))
    assert_session_unchanged(sid, before)
    state = ephemeral["world_state"]
    assert len(jev.calls) == 1
    assert set(jev.calls[0].questions["route"]["criteria"]) == {
        "local_0", "local_1", "none", "ambiguous", "deepseek"}
    assert [c["id"] for c in json.loads(jev.calls[0].state)["candidate_actions"]] == ["inspect", "rest"]
    assert state["entity_attributes"]["character:hero"]["supply"] == (3 if local else 2)
    assert any(e["id"] == "turn-1-rule-rest" for e in state["events"]) is local
    assert state["turn_index"] == snapshot["turn_index"] + int(local)
    assert not fake.calls and calls == ([1] if local else [])
    entries = [e for e in state["model_usage"] if e["task_type"] == "action_routing"]
    assert len(entries) == 1 and entries[0]["turn_index"] == 1
    assert state["model_usage_total_calls"] == 1
    # Read-only usage is projected in an ephemeral response but journaled
    # separately from the saved world until an actual accepted turn.
    saved = ok(offline.post(f"/api/sessions/{sid}/turns", json={
        "player_action": body["player_action"], "request_id": "semantic-ep-compare"}))
    if local:
        assert saved["world_state"] == state and saved["turn"] == ephemeral["turn"]
    else:
        assert saved["world_state"] == snapshot
        assert saved["execution_status"] == ephemeral["execution_status"] == "read_only"
        assert saved["recipe_usage"]["pending_calls"] == ephemeral["recipe_usage"]["pending_calls"] == 1
        for field in ("entity_attributes", "events", "minute_of_day", "turn_index"):
            assert state[field] == snapshot[field]
    assert len(jev.calls) == 2 and not fake.calls
    assert calls == ([1, 1] if local else [])


@pytest.mark.parametrize("phrase", [
    "休息", "我想休息", "我不想歇一会儿", "我想歇一会儿还是散步",
    "我想如果下雨就歇会儿", "我想先歇会儿然后走", "我想歇10分钟",
    "我想知道怎么歇会儿", "我想歇会儿？", "陌生行动",
])
def test_ephemeral_semantic_preserves_legacy_direct_story(offline, monkeypatch, phrase):
    world = semantic_world()
    sid, snapshot = saved_fixture(world)
    before = get_session(sid)
    fake, calls = configure_api(monkeypatch, {"time_advance_minutes": 0})
    async def forbidden(*args, **kwargs):
        pytest.fail("legacy ephemeral text must not invoke the semantic router")
    monkeypatch.setattr(main_module, "route_player_action", forbidden)
    data = ok(offline.post("/api/game/turn", json={
        "world": world.model_dump(mode="json"), "world_state": snapshot, "player_action": phrase}))
    assert data["world_state"]["entity_attributes"]["character:hero"]["supply"] == 2
    assert not any(e["task_type"] == "action_routing" for e in data["world_state"]["model_usage"])
    if phrase=="我想歇10分钟":
        assert data["execution_status"]=="read_only"
        assert data["world_state"]["turn_index"]==snapshot["turn_index"]
        assert not fake.calls and not calls
    else:
        assert len(fake.calls) == 1 and calls == [1]
    assert_session_unchanged(sid, before)


def test_ephemeral_semantic_carries_usage_and_eligibility_across_turns(offline, monkeypatch):
    from functools import partial
    from app.services.decision_router import route_player_action
    from app.services.mock_jev_client import MockJevClient
    world = semantic_world()
    sid, snapshot = saved_fixture(world)
    before = get_session(sid)
    fake, calls = configure_api(monkeypatch, {"time_advance_minutes": 0})
    reply = {"answers": {"route": {"type": "choice", "choice": "local_1", "confidence": .9}},
             "usage": {"input_tokens": 12, "output_tokens": 2}}
    jev = MockJevClient([reply, reply, reply])
    monkeypatch.setattr(main_module, "route_player_action", partial(route_player_action, jev_client=jev))
    state = snapshot
    for revision in range(1, 4):
        data = ok(offline.post("/api/game/turn", json={
            "world": world.model_dump(mode="json"), "world_state": state, "player_action": "我想歇一会儿"}))
        state = data["world_state"]
        assert state["turn_index"] == revision
        assert state["entity_attributes"]["character:hero"]["supply"] == 2 + revision
        assert state["model_usage_total_calls"] == revision
        assert [e["turn_index"] for e in state["model_usage"] if e["task_type"] == "action_routing"] == list(range(1, revision+1))
    assert len(jev.calls) == 3 and not fake.calls and calls == [1, 2, 3]
    pool = ephemeral_options(offline, world, state)
    assert [o["selection"]["action_id"] for o in pool["options"]] == ["inspect"]
    assert_session_unchanged(sid, before)


def test_ephemeral_semantic_budget_gate_never_attempts_unpriced_jev(offline, monkeypatch):
    from functools import partial
    from app.services.decision_router import route_player_action
    from app.services.mock_jev_client import MockJevClient
    world = semantic_world()
    sid, snapshot = saved_fixture(world)
    before = get_session(sid)
    fake, _ = configure_api(monkeypatch, {"time_advance_minutes": 0})
    monkeypatch.setenv("EDEN_BUDGET_ENABLED", "true")
    monkeypatch.setenv("EDEN_SESSION_BUDGET_USD", "1")
    monkeypatch.setenv("EDEN_JEV_INPUT_USD_PER_MILLION", "")
    monkeypatch.setenv("EDEN_JEV_OUTPUT_USD_PER_MILLION", "")
    monkeypatch.setenv("EDEN_PRIMARY_INPUT_USD_PER_MILLION", "")
    monkeypatch.setenv("EDEN_PRIMARY_OUTPUT_USD_PER_MILLION", "")
    jev = MockJevClient([])
    monkeypatch.setattr(main_module, "route_player_action", partial(route_player_action, jev_client=jev))
    data = ok(offline.post("/api/game/turn", json={
        "world": world.model_dump(mode="json"), "world_state": snapshot, "player_action": "我想歇一会儿"}))
    state = data["world_state"]
    assert not jev.calls and not fake.calls
    assert state["model_usage_total_calls"] == 0
    assert state["entity_attributes"]["character:hero"]["supply"] == 2
    assert any("预算" in warning for warning in data["state_warnings"])
    assert_session_unchanged(sid, before)


@pytest.mark.parametrize("entry", ["saved", "ephemeral"])
@pytest.mark.parametrize("fault", ["resource", "revision", "rule", "actor", "location"])
def test_semantic_revalidation_rejects_stale_decision_at_actual_api(offline, monkeypatch, entry, fault):
    """Fault inject a changed detached eligibility read after the port returns.

    Do not mutate the real request or simulate a trusted provider writing world
    state. The actual router must recompute the pool, and the actual API must
    settle only its ordinary fallback, not the obsolete local choice.
    """
    from functools import partial
    from app.services import structured_actions
    from app.services.decision_router import route_player_action
    from app.services.mock_jev_client import MockJevClient

    world = semantic_world()
    sid, snapshot = saved_fixture(world)
    before = get_session(sid)
    fake, calls = configure_api(monkeypatch, {"time_advance_minutes": 0})
    reply = {"answers": {"route": {"type": "choice", "choice": "local_1", "confidence": .95}},
             "usage": {"input_tokens": 12, "output_tokens": 2}}
    jev = MockJevClient([reply])
    original = structured_actions.semantic_intent_options
    reads = []

    def changed_read(request, **kwargs):
        if not jev.calls:
            pool = original(request, **kwargs)
            reads.append(("before", [o.selection.action_id for o in pool]))
            return pool
        detached = request.model_copy(deep=True)
        if fault == "resource":
            detached.world_state.entity_attributes["character:hero"]["supply"] = 5
        elif fault == "revision":
            detached.world_state.turn_index += 1
        elif fault == "rule":
            detached.world.world_bible.mechanics["actions"]["rest"]["minutes"] = 11
        elif fault == "actor":
            detached.world.protagonist_name = "缺失人物"
        else:
            detached.world_state.current_location_id = None
        pool = original(detached, **kwargs)
        reads.append(("after", [o.selection.action_id for o in pool]))
        return pool

    monkeypatch.setattr(structured_actions, "semantic_intent_options", changed_read)
    monkeypatch.setattr(main_module, "route_player_action", partial(route_player_action, jev_client=jev))
    if entry == "saved":
        result = ok(offline.post(f"/api/sessions/{sid}/turns", json={
            "player_action": "我想歇一会儿", "request_id": "changed-semantic-pool"}))
    else:
        result = ok(offline.post("/api/game/turn", json={
            "world": world.model_dump(mode="json"), "world_state": snapshot,
            "player_action": "我想歇一会儿"}))
        assert_session_unchanged(sid, before)
    assert reads[0] == ("before", ["inspect", "rest"])
    assert reads[-1][0] == "after"
    state = result["world_state"]
    assert state["entity_attributes"]["character:hero"]["supply"] == 2
    assert not any(e["id"] == "turn-1-rule-rest" for e in state["events"])
    assert result["execution_status"]=="read_only"
    assert result["reason_code"]=="binding_snapshot_changed"
    assert state["turn_index"]==snapshot["turn_index"]
    assert len(jev.calls)==1 and not fake.calls and not calls
    assert result["recipe_usage"]["pending_calls"]==1
    if entry=="saved":
        assert_session_unchanged(sid,before)
    else:
        assert sum(e["task_type"]=="action_routing" for e in state["model_usage"])==1


@pytest.mark.parametrize("entry", ["saved", "ephemeral"])
def test_semantic_attempt_usage_precedes_primary_budget_check(offline, monkeypatch, entry):
    from functools import partial
    from app.services.decision_router import route_player_action
    from app.services.mock_jev_client import MockJevClient
    from app.services.mock_deepseek_client import MockDeepSeekClient
    from app.services.semantic_repair import route_with_semantic_repair

    world = semantic_world()
    sid, snapshot = saved_fixture(world)
    before = get_session(sid)
    fake, calls = configure_api(monkeypatch, {"time_advance_minutes": 0})
    monkeypatch.setenv("EDEN_BUDGET_ENABLED", "true")
    monkeypatch.setenv("EDEN_SESSION_BUDGET_USD", "1")
    monkeypatch.setenv("EDEN_PRIMARY_MAX_OUTPUT_TOKENS", "1800")
    for field, value in {
        "EDEN_JEV_INPUT_USD_PER_MILLION": "1",
        "EDEN_JEV_OUTPUT_USD_PER_MILLION": "1",
        "EDEN_PRIMARY_INPUT_USD_PER_MILLION": "100",
        "EDEN_PRIMARY_OUTPUT_USD_PER_MILLION": "100",
    }.items():
        monkeypatch.setenv(field, value)
    # Synthetic provider usage deliberately exceeds its small preflight
    # estimate. The remaining 0.05 cannot cover even primary output (0.18).
    jev = MockJevClient([{"answers": {"route": {
        "type": "choice", "choice": "deepseek", "confidence": .95}},
        "usage": {"input_tokens": 950000, "output_tokens": 0}}])
    primary=MockDeepSeekClient([])
    async def route(request,*,runtime_metadata=None):
        return await route_with_semantic_repair(request,runtime_metadata=runtime_metadata,
            jev_client=jev,completion_client=primary)
    monkeypatch.setattr(main_module,"_route_runtime_player",route)
    if entry == "saved":
        result = ok(offline.post(f"/api/sessions/{sid}/turns", json={
            "player_action": "我想歇一会儿", "request_id": "semantic-budget"}))
    else:
        result = ok(offline.post("/api/game/turn", json={
            "world": world.model_dump(mode="json"), "world_state": snapshot,
            "player_action": "我想歇一会儿"}))
        assert_session_unchanged(sid, before)
    state = result["world_state"]
    assert result["model"] == "budget-fallback"
    assert result["reason_code"]=="budget_skipped_semantic_repair"
    assert result["execution_status"]=="read_only" and result["cache"]["budget_blocked"]
    assert len(jev.calls)==1 and not primary.calls and not fake.calls and not calls
    assert state["turn_index"]==snapshot["turn_index"]
    assert result["recipe_usage"]["pending_calls"]==1
    assert result["recipe_usage"]["budget_spent_usd"]==pytest.approx(.95)
    assert state["entity_attributes"]["character:hero"]["supply"]==2
    if entry=="saved":
        assert_session_unchanged(sid,before)
    else:
        assert state["model_usage_total_calls"]==1
        assert state["budget_spent_usd"]==pytest.approx(.95)
        assert state["model_usage"][0]["task_type"]=="action_routing"


@pytest.mark.parametrize("kind", ["target", "same_location", "invalid_same_location", "high_impact", "duplicate_label", "ure", "overflow"])
def test_semantic_withholds_unsupported_or_excessive_candidates(kind):
    from app.schemas import GameTurnRequest
    from app.services.state_engine import create_initial_world_state
    from app.services.structured_actions import semantic_intent_options

    world = semantic_world()
    actions = world.world_bible.mechanics["actions"]
    if kind == "target":
        actions["rest"]["requires_target"] = True
    elif kind in {"same_location", "invalid_same_location"}:
        actions["rest"]["same_location"] = True
        if kind == "same_location":
            actions["rest"]["requires_target"] = True
    elif kind == "high_impact":
        actions["rest"]["minutes"] = 61
    elif kind == "duplicate_label":
        actions["duplicate"] = copy.deepcopy(actions["rest"])
    elif kind == "ure":
        world = checked_world(72)
    else:
        # 18 is valid for button discovery, but leaves only two nonlocal
        # criteria in a JEV batch. Never truncate the semantic pool.
        for i in range(16):
            actions["extra_" + str(i)] = {"label": "普通动作" + str(i), "minutes": 1}
    state = create_initial_world_state(world, NEUTRAL)
    request = GameTurnRequest(world=world, world_state=state, player_action="我想歇一会儿")
    before = request.model_dump_json()
    options = semantic_intent_options(request)
    assert [o.selection.action_id for o in options] == (
        [] if kind in {"ure", "overflow", "invalid_same_location"} else ["inspect"])
    assert request.model_dump_json() == before


@pytest.mark.parametrize("draw,gain", [(0, 3), (99, 1)])
def test_semantic_probability_settles_through_same_f2_seed_as_button(offline, monkeypatch, draw, gain):
    from functools import partial
    from hashlib import sha256
    from app.services import rule_engine
    from app.services.decision_router import route_player_action
    from app.services.mock_jev_client import MockJevClient

    world = semantic_world()
    rule = world.world_bible.mechanics["actions"]["rest"]
    rule.update(success_percent=50,
                success_effects=[{"attribute": "supply", "op": "add", "value": 3}],
                failure_effects=[{"attribute": "supply", "op": "add", "value": 1}])
    sid, snapshot = saved_fixture(world)
    before = get_session(sid)
    fake, calls = configure_api(monkeypatch, {"time_advance_minutes": 0})
    reply = {"answers": {"route": {"type": "choice", "choice": "local_1", "confidence": .95}},
             "usage": {"input_tokens": 12, "output_tokens": 2}}
    jev = MockJevClient([reply, reply])
    draws = []

    class TracedRandom:
        def __init__(self, seed):
            self.seed = seed
        def randrange(self, stop):
            assert stop == 100
            draws.append(self.seed)
            return draw

    monkeypatch.setattr(rule_engine, "Random", TracedRandom)
    monkeypatch.setattr(main_module, "route_player_action", partial(route_player_action, jev_client=jev))
    option = choose(ephemeral_options(offline, world, snapshot), "rest")
    assert choose(saved_options(offline, sid), "rest") != option
    assert not draws and not jev.calls and not fake.calls and not calls
    body = {"world": world.model_dump(mode="json"), "world_state": snapshot,
            "player_action": "我想歇一会儿"}
    ephemeral = ok(offline.post("/api/game/turn", json=body))
    assert_session_unchanged(sid, before)
    saved_body = {"player_action": body["player_action"], "request_id": "semantic-probability"}
    saved = ok(offline.post(f"/api/sessions/{sid}/turns", json=saved_body))
    button = ok(ephemeral_turn(offline, world, snapshot, option))
    expected_seed = int.from_bytes(sha256(f"{world.id}:1:rest".encode()).digest()[:8], "big")
    assert draws == [expected_seed] * 3
    assert ephemeral["world_state"] == saved["world_state"]
    for result in (ephemeral, saved, button):
        state = result["world_state"]
        assert state["turn_index"] == 1
        assert state["minute_of_day"] == snapshot["minute_of_day"] + 10
        assert state["entity_attributes"]["character:hero"]["supply"] == 2 + gain
        event, = [e for e in state["events"] if e["id"] == "turn-1-rule-rest"]
        if draw == 0:
            assert result["turn"]["chapter"].startswith("行动结算")
            assert event["summary"] in result["turn"]["narration"]
        else:
            assert result["turn"]["chapter"] == "行动未达成预期"
            assert "未达成预期" in event["summary"]
    assert saved["turn"] == ephemeral["turn"] == button["turn"]
    assert saved["world_state"]["model_usage_total_calls"] == 1
    assert button["world_state"]["model_usage_total_calls"] == 0
    committed = get_session(sid)
    replay = offline.post(f"/api/sessions/{sid}/turns", json=saved_body)
    assert replay.status_code == 409
    assert replay.json()["detail"]["code"] == "request_already_committed"
    assert_session_unchanged(sid, committed)
    assert len(draws) == 3 and len(jev.calls) == 2 and not fake.calls and calls == [1, 1, 1]


def test_f8_reviewed_world_to_play_and_restore_actual_api(offline, monkeypatch):
    """One real HTTP product-flow chain, not an injected pre-existing save."""
    from functools import partial
    from app.schemas import WorldDefinition
    from app.services import world_review
    from app.services.decision_router import route_player_action
    from app.services.mock_jev_client import MockJevClient
    from test_world_review_lifecycle import install_mock, compile_draft, edit, confirm, counts, receipt

    monkeypatch.setattr(main_module, "review_workspace", world_review.ReviewWorkspace())
    source = semantic_world()
    authored_rules = copy.deepcopy(source.world_bible.mechanics)
    compiler = install_mock(monkeypatch, source.model_dump(mode="json"))
    first = ok(compile_draft(offline, source="港口开放。商会保存库存记录。", prompt="测试港口冒险"))
    assert first["status"] == "pending_review"
    assert counts() == (0, 0, 0, 0, 0)
    edited = copy.deepcopy(first["world"])
    edited["title"] = "经审核的港口冒险"
    hero = next(c for c in edited["world_bible"]["characters"] if c["name"] == edited["protagonist_name"])
    hero["name"] = "港口旅人"
    edited["protagonist_name"] = hero["name"]
    edited["protagonist_role"] = "库存记录员"
    edited["world_bible"]["mechanics"] = authored_rules
    reviewed = ok(edit(offline, first, edited))
    assert reviewed["revision"]["origin"] == "manual_edit"
    assert confirm(offline, first).status_code == 409
    assert counts() == (0, 0, 0, 0, 0)
    entered = ok(confirm(offline, reviewed))
    sid = entered["session_id"]
    world = WorldDefinition.model_validate(entered["world"])
    actor = next(c for c in world.world_bible.characters if c.name == world.protagonist_name)
    actor_key = "character:" + actor.id
    state = entered["world_state"]
    assert world.title == "经审核的港口冒险" and world.protagonist_name == "港口旅人"
    assert entered["opening_turn"]["speaker_name"] == actor.name
    assert entered["opening_turn"]["speaker_role"] == "库存记录员"
    assert entered["source_index"]["source_name"] == "原文.txt"
    assert state["turn_index"] == 0
    assert state["entity_attributes"][actor_key]["supply"] == 2
    assert state["current_location_id"] == world.world_bible.locations[0].id
    assert receipt(offline, sid)["review"] == entered["review"]
    assert len(compiler.calls) == 1

    fake, calls = configure_api(monkeypatch, {"time_advance_minutes": 0})
    jev=MockJevClient([{"answers":{"route":{"type":"choice","choice":"local_1","confidence":.95}},
                        "usage":{"input_tokens":12,"output_tokens":2}},
                       {"answers":{"route":{"type":"choice","choice":"story","confidence":.95}},
                        "usage":{"input_tokens":12,"output_tokens":2}}])
    async def route(request,*,runtime_metadata=None):
        return await route_player_action(request,runtime_metadata=runtime_metadata,
            jev_client=jev,extended_semantics=request.player_action=="与在场人物交流")
    monkeypatch.setattr(main_module,"route_player_action",route)
    initial_options = saved_options(offline, sid)
    assert [o["selection"]["action_id"] for o in initial_options["options"]] == ["inspect", "rest"]
    first_turn = ok(saved_turn(offline, sid, choose(initial_options, "inspect"), "flow-button"))
    assert first_turn["world_state"]["turn_index"] == 1
    assert first_turn["world_state"]["minute_of_day"] == state["minute_of_day"] + 1
    assert first_turn["world_state"]["entity_attributes"][actor_key]["supply"] == 2
    assert saved_turn(offline, sid, choose(initial_options, "rest"), "flow-stale").status_code == 409
    second = ok(offline.post(f"/api/sessions/{sid}/turns", json={
        "player_action": "我想歇一会儿", "request_id": "flow-semantic"}))
    assert second["world_state"]["turn_index"] == 2
    assert second["world_state"]["entity_attributes"][actor_key]["supply"] == 3
    # Observation is a read-only choice; a separate conversation advances.
    observe=next(c["label"] for c in second["turn"]["choices"] if c["id"]=="observe-change")
    viewed=ok(offline.post(f"/api/sessions/{sid}/turns",json={
        "player_action":observe,"request_id":"flow-observe"}))
    assert viewed["execution_status"]=="read_only" and viewed["world_state"]==second["world_state"]
    choice=next(c["label"] for c in second["turn"]["choices"] if c["id"]=="interact-scene")
    third = ok(offline.post(f"/api/sessions/{sid}/turns", json={
        "player_action": choice, "request_id": "flow-story"}))
    state = third["world_state"]
    assert state["turn_index"] == 3
    assert state["entity_attributes"][actor_key]["supply"] == 3
    assert len(jev.calls)==2 and len(fake.calls)==1 and calls==[1,2,3]
    assert state["model_usage_total_calls"]==3
    assert {e["id"] for e in state["events"]} >= {"opening-scene", "turn-1-rule-inspect", "turn-2-rule-rest"}

    with TestClient(main_module.app) as reloaded:
        detail = ok(reloaded.get("/api/sessions/" + sid))
        assert detail["world_state"] == state and detail["turn_count"] == 3
        assert detail["current_turn"] == third["turn"]
        assert detail["history"][-3:] == ["检查库存", "我想歇一会儿", choice]
        assert detail["world"] == entered["world"]
        assert receipt(reloaded, sid)["review"] == entered["review"]
        assert ok(reloaded.get("/api/sessions"))["sessions"][0]["session_id"] == sid
        old = choose(saved_options(reloaded, sid), "rest")
        backup_response = reloaded.get("/api/system/backup")
        assert backup_response.status_code == 200
        backup = backup_response.content
        assert ok(reloaded.delete("/api/sessions/" + sid))["deleted"]
        assert reloaded.get("/api/sessions/" + sid).status_code == 404
        assert saved_turn(reloaded, sid, old, "flow-deleted").status_code == 404
        assert ok(reloaded.post("/api/system/restore", content=backup))["session_count"] == 1
        restored = ok(reloaded.get("/api/sessions/" + sid))
        assert restored["world_state"] == state and restored["current_turn"] == third["turn"]
        assert restored["history"] == detail["history"] and restored["world"] == detail["world"]
        assert receipt(reloaded, sid)["review"] == entered["review"]
        assert saved_turn(reloaded, sid, old, "flow-pre-restore").status_code == 409
        fresh = choose(saved_options(reloaded, sid), "rest")
        assert fresh["revision"] == old["revision"] == 3 and fresh["option_id"] != old["option_id"]
        fourth = ok(saved_turn(reloaded, sid, fresh, "flow-restored"))
        assert fourth["world_state"]["turn_index"] == 4
        assert fourth["world_state"]["entity_attributes"][actor_key]["supply"] == 4
        assert fourth["world_state"]["model_usage_total_calls"]==3
        assert ok(reloaded.get("/api/sessions/" + sid))["world_state"] == fourth["world_state"]
    assert len(compiler.calls)==len(fake.calls)==1 and len(jev.calls)==2 and calls==[1,2,3,4]


def test_reviewed_boolean_gate_transitions_are_public_but_arbitrary_boolean_writes_are_not():
    from test_ure_contest_api_integration import authored_contest
    from app.services.state_engine import create_initial_world_state
    from app.services.structured_actions import resolve_selection

    world, _config = authored_contest()
    mechanics = world.world_bible.mechanics
    mechanics["attributes"]["admission_permit"] = {
        "label": "Admission permit", "kind": "boolean", "default": False,
    }
    mechanics["attributes"]["unrelated_flag"] = {
        "label": "Unrelated flag", "kind": "boolean", "default": False,
    }
    mechanics["actions"]["contest"]["conditions"] = [
        {"role": "actor", "attribute": "admission_permit", "op": "eq", "value": True},
    ]
    for action_id, label, value in (
        ("open_gate", "领取许可", True),
        ("close_gate", "交还许可", False),
    ):
        rule = copy.deepcopy(mechanics["actions"]["stow"])
        rule["label"] = label
        rule["success_effects"] = [{
            "role": "actor", "attribute": "admission_permit", "op": "set", "value": value,
        }]
        mechanics["actions"][action_id] = rule

    unrelated = copy.deepcopy(mechanics["actions"]["stow"])
    unrelated["label"] = "切换无关标记"
    unrelated["success_effects"] = [{
        "role": "actor", "attribute": "unrelated_flag", "op": "set", "value": True,
    }]
    mechanics["actions"]["unrelated_toggle"] = unrelated

    unsafe = copy.deepcopy(mechanics["actions"]["stow"])
    unsafe["label"] = "带额外成本的许可切换"
    unsafe["costs"] = [{
        "role": "actor", "attribute": "readiness", "op": "add", "value": -1,
    }]
    unsafe["success_effects"] = [{
        "role": "actor", "attribute": "admission_permit", "op": "set", "value": True,
    }]
    mechanics["actions"]["unsafe_gate"] = unsafe

    state = create_initial_world_state(world)
    before_world = world.model_dump(mode="json")
    before_state = state.model_dump(mode="json")
    options = action_options(world, state, ("ephemeral",))
    ids = {option.selection.action_id for option in options}

    assert {"open_gate", "close_gate"}.issubset(ids)
    assert "unrelated_toggle" not in ids
    assert "unsafe_gate" not in ids
    for action_id in ("open_gate", "close_gate"):
        selection = next(o.selection for o in options if o.selection.action_id == action_id)
        route = resolve_selection(world, state, selection, ("ephemeral",))
        assert route is not None and route.action_id == action_id
    assert world.model_dump(mode="json") == before_world
    assert state.model_dump(mode="json") == before_state


def test_f5_cohort_promotion_uses_dedicated_public_route_and_keeps_ledger_authority(offline, monkeypatch):
    from copy import deepcopy
    from app.schemas import GameTurnRequest, StateDelta, WorldDefinition, WorldState
    from app.services.state_transition import StateTransitionService
    from app.services.world_profile import resolve_world_profile
    from app.services.ure_cohort_initialization import (
        cohort_ledger, is_cohort_promotion_rule, promotion_candidate,
    )
    import app.services.structured_actions as structured_actions
    from app.services.structured_actions import _reviewed_boolean_gate_transition
    from app.main import _saved_option_scope
    from app.repositories.sessions import get_session
    from test_world_review_lifecycle import install_mock, compile_draft, confirm, ok
    from test_objective_resolution import check_config

    # Use the same real typed DirectedContestActionRule/configuration as the
    # existing U05 review-binding integration fixture. The boolean condition
    # is an independent reviewed consumer of the F5 promotion effect.
    from test_ure_contest_api_integration import authored_contest
    authored_world, contest_config = authored_contest()
    authored = authored_world.model_dump(mode="json")
    mechanics = authored["world_bible"]["mechanics"]
    mechanics["attributes"]["promotion_gate"] = {
        "label": "Promotion gate", "kind": "boolean", "default": False,
    }
    mechanics["actions"]["promote_member"] = {
        "label": "不再留级",
        "minutes": 1,
        "objective_check": check_config(
            formula_version=2, probability_exponent=1, difficulty=0,
        ),
        "costs": [{
            "role": "actor", "attribute": "aptitude", "op": "add", "value": -1,
        }],
        "success_effects": [{
            "role": "actor", "attribute": "promotion_gate", "op": "set", "value": True,
        }],
    }
    # Reuse the existing reviewed U02 rule ID for the ordinary-label collision;
    # its F8 source binding remains keyed by "practice", not by this display label.
    mechanics["actions"]["practice"]["label"] = "我想不再留级"
    mechanics["attributes"]["supply"] = {
        "label": "补给", "kind": "integer", "default": 2, "minimum": 0, "maximum": 5,
    }
    mechanics["actions"]["use_supply"] = {
        "label": "使用补给", "minutes": 10,
        "costs": [{"role": "actor", "attribute": "supply", "op": "add", "value": -2}],
    }
    mechanics["actions"]["contest"]["conditions"] = [{
        "role": "actor", "attribute": "promotion_gate", "op": "eq", "value": True,
    }]
    contest_config["world_id"] = authored_world.id
    contest_plan = {"version": 1, "config": contest_config, "deployment": None}

    install_mock(monkeypatch, authored)
    source = "Lyra practiced in the harbor. Rival studied independently."
    draft = ok(compile_draft(offline, source=source))
    raw_world = deepcopy(draft["world"])
    raw_world["world_bible"]["mechanics"] = deepcopy(mechanics)
    calibration_plan = {
        "version": 1, "attribute_id": "aptitude",
        "variables": [
            {"key": "character:lyra", "lower": 20, "upper": 100, "critical": True},
            {"key": "character:rival", "lower": 20, "upper": 100,
             "template": {"reference": "ordinary-study", "lower": 45, "upper": 45}},
        ],
        "constraints": [{
            "reference": "source-fact", "kind": "fact", "confidence_bp": 10000,
            "left": "character:lyra", "lower": 60, "upper": 60, "hard": True,
            "span": {"char_start": 0, "char_end": 28},
        }],
    }
    cohort_plan = {
        "version": 1,
        "cohort_id": "promotion-gate-test",
        "attribute_id": "aptitude",
        "template_ref": "ordinary-student",
        "promotion_rule_id": "promote_member",
        "location_id": "harbor",
        "promotion_limit": 2,
        "bands": [{"tick": 40, "count": 1}, {"tick": 55, "count": 9999}],
    }
    pending = ok(offline.post(
        "/api/worlds/review/" + draft["draft_id"] + "/edit",
        json={
            "expected_revision_id": draft["revision"]["revision_id"],
            "world": raw_world,
            "calibration_plan": calibration_plan,
            "cohort_plan": cohort_plan,
            "contest_plan": contest_plan,
        },
    ))
    saved = ok(confirm(offline, pending))
    world = WorldDefinition.model_validate(saved["world"])
    state = WorldState.model_validate(saved["world_state"])
    package = resolve_world_profile(world.world_bible).rule_package
    assert package is not None

    # This is a genuine F5 promotion authority, not a lookalike action.
    assert is_cohort_promotion_rule(world, "promote_member")
    promotion_rule = package.actions["promote_member"]
    initial_aptitude = state.entity_attributes["character:lyra"]["aptitude"]
    assert type(initial_aptitude) is int and initial_aptitude >= 1
    assert promotion_rule.costs[0].attribute == "aptitude"
    assert promotion_rule.costs[0].value == -1
    assert promotion_rule.success_effects[0].attribute == "promotion_gate"
    assert not _reviewed_boolean_gate_transition(
        world, package, "promote_member", promotion_rule,
    )

    # Use the confirmed saved review receipt for the real DirectedContestActionRule.
    # The ephemeral API must reject this world rather than invent a review receipt.
    saved_session = get_session(saved["session_id"])
    saved_scope = _saved_option_scope(saved["session_id"], saved_session)
    saved_review = saved_session["world_review"]

    # The ordinary F8 options array must never contain a Cohort Promotion.
    # The dedicated F5 candidate is returned in its own response group.
    original_classify = structured_actions.classify_player_task
    def reject_generic_classification(request):
        if request.player_action == promotion_rule.label:
            pytest.fail("cohort promotion reached generic F8 classification")
        return original_classify(request)
    monkeypatch.setattr(structured_actions, "classify_player_task", reject_generic_classification)

    ordinary = structured_actions.action_options(
        world, state, saved_scope, contest_review=saved_review,
    )
    assert "promote_member" not in {option.selection.action_id for option in ordinary}
    grouped_ordinary, promotions = structured_actions.action_option_groups(
        world, state, saved_scope, contest_review=saved_review,
    )
    assert "promote_member" not in {option.selection.action_id for option in grouped_ordinary}
    assert "promote_member" in {option.selection.action_id for option in promotions}
    promotion_option = next(
        option for option in promotions if option.selection.action_id == "promote_member"
    )
    assert structured_actions.resolve_selection(
        world, state, promotion_option.selection, saved_scope,
        contest_review=saved_review,
    ) is not None

    # The saved public endpoint separates the dedicated F5 group from ordinary F8.
    saved_pool = saved_options(offline, saved["session_id"])
    assert "promote_member" not in {
        option["selection"]["action_id"] for option in saved_pool["options"]
    }
    assert "promote_member" in {
        option["selection"]["action_id"] for option in saved_pool["cohort_promotions"]
    }

    # Exact and prefixed ordinary text are F5-only, never F8 candidates.
    import asyncio
    import app.services.decision_router as decision_router
    import app.services.turn_coordinator as turn_coordinator
    from app.services.decision_router import route_player_action as route_player_action_impl

    def sqlite_session_snapshot():
        with get_connection() as connection:
            session_row = connection.execute(
                "SELECT * FROM game_sessions WHERE id=?", (saved["session_id"],)
            ).fetchone()
            turn_rows = connection.execute(
                "SELECT * FROM session_turns WHERE session_id=? ORDER BY turn_index",
                (saved["session_id"],),
            ).fetchall()
        return (
            dict(session_row) if session_row is not None else None,
            tuple(dict(row) for row in turn_rows),
        )

    ordinary_texts = (
        promotion_rule.label,
        promotion_rule.label + "。",
        "我要" + promotion_rule.label + "。",
        "我选择" + promotion_rule.label + "。",
        "I want to " + promotion_rule.label + ".",
        "I choose to " + promotion_rule.label + ".",
        "请执行 " + promotion_rule.label + "。",
        "请执行一下" + promotion_rule.label,
        "请执行：" + promotion_rule.label,
        "请执行一下：" + promotion_rule.label,
        "请帮我完成 " + promotion_rule.label,
        "我决定执行 " + promotion_rule.label,
        "我想执行 " + promotion_rule.label + "。",
    )
    # This ordinary F8 label collides with the F5 "我想" intent prefix.
    # It must stay classified as ambiguous, but fail closed before StoryDirector.
    ambiguous_texts = (
        "我想" + promotion_rule.label,
        "我想" + promotion_rule.label + "。",
    )
    ambiguous_action_queries = (
        "使用补给？", "使用补给?", "使用补给；", "使用补给;",
    )
    saved_rejection_texts = ordinary_texts + ambiguous_texts + ambiguous_action_queries
    # Mention, negation and unrelated ordinary actions must not be mistaken
    # for a direct command to exercise the dedicated F5 authority.
    non_commands = (
        ("不要执行 " + promotion_rule.label, "negated_intent"),
        ("我不想执行 " + promotion_rule.label, "negated_intent"),
        ("关于“" + promotion_rule.label + "”的讨论仍在继续。", "narrative_required"),
    )
    for player_text, expected_reason in non_commands:
        eligibility = original_classify(GameTurnRequest(
            world=world, world_state=state, player_action=player_text,
        ))
        assert eligibility.reason == expected_reason
        assert eligibility.category != "dedicated_authority"
    # A normal F8 action remains routable; the exact ordinary-label
    # collision with the F5 "我想" prefix is conservatively ambiguous.
    ordinary_eligibility = original_classify(GameTurnRequest(
        world=world, world_state=state, player_action="收起工具",
    ))
    assert ordinary_eligibility.category == "deterministic_rule"
    assert ordinary_eligibility.reason == "exact_rule"
    assert ordinary_eligibility.candidate is not None
    assert ordinary_eligibility.candidate.action_id == "stow"
    ordinary_route = asyncio.run(route_player_action_impl(GameTurnRequest(
        world=world, world_state=state, player_action="收起工具",
    )))
    assert ordinary_route.mode == "local"
    assert ordinary_route.action_id == "stow"

    for collision_text in ambiguous_texts:
        collision_eligibility = original_classify(GameTurnRequest(
            world=world, world_state=state, player_action=collision_text,
        ))
        assert collision_eligibility.category == "ambiguous"
        assert collision_eligibility.reason == "dedicated_authority_required"
        assert collision_eligibility.candidate is None

    supply_value = state.entity_attributes["character:lyra"]["supply"]
    assert supply_value == 2
    exact_supply = original_classify(GameTurnRequest(
        world=world, world_state=state, player_action="使用补给",
    ))
    assert exact_supply.category == "deterministic_rule"
    assert exact_supply.candidate is not None and exact_supply.candidate.action_id == "use_supply"
    for query_text in ambiguous_action_queries:
        query_eligibility = original_classify(GameTurnRequest(
            world=world, world_state=state, player_action=query_text,
        ))
        assert query_eligibility.category == "ambiguous"
        assert query_eligibility.reason == "dedicated_authority_required"
        assert query_eligibility.candidate is None

    for player_text in ordinary_texts:
        eligibility = original_classify(GameTurnRequest(
            world=world, world_state=state, player_action=player_text,
        ))
        assert eligibility.category == "dedicated_authority"
        assert eligibility.reason == "dedicated_authority_required"
        assert eligibility.candidate is None

        class ForbiddenJev:
            def __init__(self, *args, **kwargs):
                pytest.fail("F5-only intent must not instantiate the ordinary JEV router")

        with monkeypatch.context() as patch:
            patch.setattr(decision_router, "JevClient", ForbiddenJev)
            route = asyncio.run(route_player_action_impl(GameTurnRequest(
                world=world, world_state=state, player_action=player_text,
            )))
        assert route.mode == "deepseek"
        assert route.action_id == ""
        assert route.eligibility_reason == "dedicated_authority_required"

    for player_text in ambiguous_texts:
        eligibility = original_classify(GameTurnRequest(
            world=world, world_state=state, player_action=player_text,
        ))
        assert eligibility.category == "ambiguous"
        assert eligibility.reason == "dedicated_authority_required"
        assert eligibility.candidate is None

    # Real Saved Turn API: reject before route_player_action, StoryDirector,
    # F3 settlement, or append_turn. Compare complete SQLite session/turn rows.
    import app.services.action_executor as action_executor
    route_calls, story_calls, f2_calls, f3_calls, append_calls, usage_calls = (
        [], [], [], [], [], [],
    )

    def forbidden_route(request, **kwargs):
        route_calls.append(request.player_action)
        pytest.fail("F5-only text reached ordinary F8 route_player_action")

    async def forbidden_story(*args, **kwargs):
        story_calls.append(True)
        pytest.fail("F5-only text reached StoryDirector")

    def forbidden_f2(*args, **kwargs):
        f2_calls.append(True)
        pytest.fail("route-level F5 rejection reached F2 ActionExecutor")

    def forbidden_f3(*args, **kwargs):
        f3_calls.append(True)
        pytest.fail("route-level F5 rejection reached F3 settlement")

    def forbidden_usage(*args, **kwargs):
        usage_calls.append(True)
        pytest.fail("route-level F5 rejection recorded provider usage or cost")

    def forbidden_append(*args, **kwargs):
        append_calls.append(True)
        pytest.fail("route-level F5 rejection reached append_turn")

    with monkeypatch.context() as patch:
        patch.setattr(main_module, "route_player_action", forbidden_route)
        patch.setattr(main_module, "direct_story_turn", forbidden_story)
        patch.setattr(main_module, "append_turn", forbidden_append)
        patch.setattr(action_executor, "execute_action", forbidden_f2)
        patch.setattr(turn_coordinator.StateTransitionService, "apply_with_outcome", forbidden_f3)
        patch.setattr(turn_coordinator, "append_runtime_usage", forbidden_usage)
        patch.setattr(turn_coordinator, "append_model_usage", forbidden_usage)
        for index, player_text in enumerate(saved_rejection_texts):
            before_sqlite = sqlite_session_snapshot()
            assert before_sqlite[0] is not None
            assert before_sqlite[0]["turn_count"] == 0
            assert before_sqlite[1] == ()
            rejected = offline.post(
                f"/api/sessions/{saved['session_id']}/turns",
                json={"player_action": player_text, "request_id": f"f5-ordinary-text-{index}"},
            )
            assert rejected.status_code == 409, rejected.text
            after_sqlite = sqlite_session_snapshot()
            assert after_sqlite == before_sqlite
            persisted_state = WorldState.model_validate_json(after_sqlite[0]["world_state_json"])
            assert persisted_state.entity_attributes["character:lyra"]["aptitude"] == initial_aptitude
            assert persisted_state.entity_attributes["character:lyra"]["supply"] == supply_value
            assert persisted_state.turn_index == state.turn_index
            assert persisted_state.minute_of_day == state.minute_of_day
            assert after_sqlite[0]["runtime_metadata_json"] == before_sqlite[0]["runtime_metadata_json"]

    assert route_calls == story_calls == f2_calls == f3_calls == append_calls == usage_calls == []

    # A narrative mention may reach StoryDirector, but its detached prompt
    # world must not contain the F5 action; even a forged model rule_action is
    # rejected before F3, usage accounting or append_turn.
    import json
    from app.schemas import CacheMetrics
    from app.services.prompt_builder import build_story_messages
    story_candidate_ids = []

    async def attempted_story(request, **kwargs):
        assert "promote_member" not in request.world.world_bible.mechanics["actions"]
        assert "promote_member" in world.world_bible.mechanics["actions"]
        messages = build_story_messages(request)
        projected = json.loads(messages[2]["content"].split("\n", 1)[1])
        candidate_ids = [item["action_id"] for item in projected["available_rule_actions"]]
        story_candidate_ids.append(candidate_ids)
        assert "promote_member" not in candidate_ids
        assert "stow" in candidate_ids
        return (
            NEUTRAL,
            StateDelta(time_advance_minutes=0, rule_actions=[{
                "action_id": "promote_member", "summary": promotion_rule.label,
            }]),
            "fake-story",
            CacheMetrics(),
        )

    before_story_sqlite = sqlite_session_snapshot()
    with monkeypatch.context() as patch:
        patch.setattr(main_module, "direct_story_turn", attempted_story)
        # Explicitly inject the legacy story lane to test the defense-in-depth
        # F5 prompt and settlement fence, rather than require an unresolved
        # natural-language request to fall through to the story provider.
        from app.services.decision_router import ActionRoute
        async def legacy_story_route(*args,**kwargs):
            return ActionRoute(mode="deepseek",reason="test")
        patch.setattr(main_module,"route_player_action",legacy_story_route)
        patch.setattr(turn_coordinator.StateTransitionService, "apply_with_outcome", forbidden_f3)
        patch.setattr(main_module, "append_turn", forbidden_append)
        patch.setattr(turn_coordinator, "append_runtime_usage", forbidden_usage)
        patch.setattr(turn_coordinator, "append_model_usage", forbidden_usage)
        narrative_rejection = offline.post(
            f"/api/sessions/{saved['session_id']}/turns",
            json={
                "player_action": "关于“" + promotion_rule.label + "”的讨论仍在继续。",
                "request_id": "f5-story-director-candidate-fence",
            },
        )
        assert narrative_rejection.status_code == 409, narrative_rejection.text
    assert len(story_candidate_ids) == 1
    assert sqlite_session_snapshot() == before_story_sqlite

    ephemeral_response = offline.post("/api/game/action-options", json={

        "world": world.model_dump(mode="json"),
        "world_state": state.model_dump(mode="json"),
    })
    # A stateless contest is a real v2 path now, but this world has no reviewed
    # contest record, so no contest/promotion option may be offered. The blanket
    # "saved only" 409 is gone; the option pool itself stays closed.
    assert ephemeral_response.status_code == 200, ephemeral_response.text
    offered_ids = {o["selection"]["action_id"]
                   for o in ephemeral_response.json()["options"]}
    assert "promote_member" not in offered_ids
    assert "contest" not in offered_ids

    # If the F5-specific candidate validator rejects, the dedicated F5 group
    # loses the option; there is no generic fallback or ordinary-list leakage.
    real_candidate = structured_actions.promotion_candidate
    def reject_promotion_candidate(*args, **kwargs):
        raise ValueError("fixture: reviewed promotion unavailable")
    monkeypatch.setattr(structured_actions, "promotion_candidate", reject_promotion_candidate)
    rejected_ordinary, rejected_promotions = structured_actions.action_option_groups(
        world, state, saved_scope, contest_review=saved_review,
    )
    assert "promote_member" not in {
        option.selection.action_id for option in rejected_ordinary
    }
    assert "promote_member" not in {
        option.selection.action_id for option in rejected_promotions
    }
    rejected_pool = saved_options(offline, saved["session_id"])
    assert "promote_member" not in {
        option["selection"]["action_id"] for option in rejected_pool["cohort_promotions"]
    }
    monkeypatch.setattr(structured_actions, "promotion_candidate", real_candidate)

    # The legitimate reviewed F5 option still traverses the real Saved Turn API.
    before_f5_commit = sqlite_session_snapshot()
    accepted_f5 = saved_turn(
        offline, saved["session_id"], promotion_option.selection.model_dump(mode="json"),
        "f5-dedicated-saved-turn",
    )
    assert accepted_f5.status_code == 200, accepted_f5.text
    accepted_payload = accepted_f5.json()
    accepted_state = WorldState.model_validate(accepted_payload["world_state"])
    accepted_ledger = cohort_ledger(world, accepted_state)
    assert accepted_state.turn_index == 1
    assert accepted_state.model_usage_total_calls == 0
    assert get_session(saved["session_id"])["runtime_metadata"].total_calls == 0
    assert accepted_state.entity_attributes["character:lyra"]["aptitude"] == initial_aptitude - 1
    assert accepted_ledger is not None and len(accepted_ledger.members) == 1
    assert accepted_ledger.members[0].ordinal == 0
    assert sum(
        event.id == "turn-1-rule-promote_member"
        and event.source_action_id == "turn-1-rule-promote_member"
        for event in accepted_state.events
    ) == 1
    after_f5_commit = sqlite_session_snapshot()
    assert after_f5_commit[0]["turn_count"] == 1
    assert len(after_f5_commit[1]) == len(before_f5_commit[1]) + 1
    assert after_f5_commit[1][-1]["turn_index"] == 1
    assert after_f5_commit[1][-1]["player_action"] == promotion_rule.label

    # The independent F5 candidate validator remains live and accepts the
    # reviewed next promotion; normal F2/F3 settlement writes its canonical
    # member fact and source-linked event atomically with the boolean effect.
    assert promotion_candidate(world, state, "promote_member", state.turn_index + 1) is not None
    outcome = StateTransitionService.apply_with_outcome(
        world,
        state,
        StateDelta(time_advance_minutes=0, rule_actions=[{
            "action_id": "promote_member", "summary": promotion_rule.label,
        }]),
        1,
        player_action=promotion_rule.label,
        replay_scope=("ephemeral", "ephemeral"),
    )
    assert outcome.state.entity_attributes["character:lyra"]["promotion_gate"] is True
    assert outcome.state.entity_attributes["character:lyra"]["aptitude"] == initial_aptitude - 1
    ledger = cohort_ledger(world, outcome.state)
    assert ledger is not None and len(ledger.members) == 1
    assert ledger.members[0].ordinal == 0
    assert any(
        event.id == "turn-1-rule-promote_member"
        and event.source_action_id == "turn-1-rule-promote_member"
        for event in outcome.state.events
    )



def test_action_binding_is_gameplay_snapshot_bound_not_usage_ledger_bound():
    from app.services.structured_actions import resolve_selection

    original_world = world_fixture()
    sid, _ = saved_fixture(original_world)
    session = get_session(sid)
    world, state = session["world"], session["world_state"]
    scope = ("ephemeral", "action-binding")
    option = next(o for o in action_options(world, state, scope)
                  if o.selection.action_id == RULE)
    route = resolve_selection(world, state, option.selection, scope)
    assert route is not None and route.binding is not None
    binding = route.binding
    assert binding.capability_id == RULE
    assert binding.consumer_id == "f2.rule_package_action_handler"
    assert binding.actor_entity_id == "hero"
    assert binding.target_entity_id is None
    assert dict(binding.normalized_parameters)["minutes"] == 10
    assert binding.source_entry == "structured_ui"
    from app.services.decision_router import rule_package_revision
    assert binding.rule_revision == rule_package_revision(world, state)
    assert len(binding.rule_revision) == 64
    assert binding.candidate_fingerprint == option.selection.option_id
    assert binding.permission_preflight == "allowed"
    assert binding.missing_fields == ()
    assert binding.selection == option.selection
    assert binding.scope == scope

    # Usage and budget telemetry are not game facts and must not invalidate
    # a button generated before a read-only model call was billed.
    usage_only = state.model_copy(deep=True)
    usage_only.model_usage_total_calls = 1
    usage_only.total_estimated_cost_usd = 0.01
    same = resolve_selection(world, usage_only, option.selection, scope)
    assert same is not None and same.binding == binding

    # A real gameplay snapshot change invalidates the same old selection.
    changed = state.model_copy(deep=True)
    changed.entity_attributes["character:hero"]["supply"] = 3
    assert resolve_selection(world, changed, option.selection, scope) is None
    changed_world = world.model_copy(deep=True)
    changed_world.world_bible.mechanics["actions"][RULE]["label"] = "重新审核的补给行动"
    assert resolve_selection(changed_world, state, option.selection, scope) is None


def test_coordinator_revalidates_action_binding_before_f3():
    import asyncio
    from app.schemas import GameTurnRequest
    from app.services.structured_actions import resolve_selection
    from app.services.turn_coordinator import TurnRejected, coordinate_turn

    original_world = world_fixture()
    sid, _ = saved_fixture(original_world)
    session = get_session(sid)
    world, state = session["world"], session["world_state"]
    scope = ("ephemeral", "action-binding")
    option = next(o for o in action_options(world, state, scope)
                  if o.selection.action_id == RULE)
    route = resolve_selection(world, state, option.selection, scope)
    assert route is not None and route.binding is not None

    changed = state.model_copy(deep=True)
    changed.entity_attributes["character:hero"]["supply"] = 3
    request = GameTurnRequest(world=world, world_state=changed, player_action=option.label)
    request._action_scope = scope

    async def forbidden(*args, **kwargs):
        pytest.fail("stale action binding must be rejected before story or social execution")

    with pytest.raises(TurnRejected):
        asyncio.run(coordinate_turn(
            request, direct_story=forbidden, run_social=forbidden,
            structured_route=route, replay_scope=scope,
        ))



def test_action_capability_registry_exposes_only_wired_consumers():
    from types import SimpleNamespace
    from app.services.rule_engine import (
        ActionRule, DirectedContestActionRule, GradedActionRule,
        ReviewedAllocationActionRule, ReviewedCompositionActionRule,
        ReviewedEvolutionActionRule, ReviewedProductionActionRule,
    )
    from app.services.structured_actions import registered_consumer_for_rule

    assert registered_consumer_for_rule(ActionRule.model_construct()) == "f2.rule_package_action_handler"
    assert registered_consumer_for_rule(GradedActionRule.model_construct()) == "f2.rule_package_action_handler.graded_check"
    assert registered_consumer_for_rule(DirectedContestActionRule.model_construct()) == "f2.rule_package_action_handler.directed_contest"
    assert registered_consumer_for_rule(ReviewedEvolutionActionRule.model_construct()) == "ure_composition_trusted.settle_reviewed_evolution"
    assert registered_consumer_for_rule(
        ReviewedProductionActionRule.model_construct(reviewed_production=SimpleNamespace(version=2))
    ) == "ure_production_adapter.settle_production"
    assert registered_consumer_for_rule(
        ReviewedProductionActionRule.model_construct(reviewed_production=SimpleNamespace(version=1))
    ) == "ure_production_adapter.settle_production"
    assert registered_consumer_for_rule(ReviewedAllocationActionRule.model_construct()) == "ure_allocation_consumer.settle_allocation"
    composition = ReviewedCompositionActionRule.model_construct()
    assert registered_consumer_for_rule(composition, player_entry_present=False) == "ure_composition_trusted.settle_reviewed_composition"
    assert registered_consumer_for_rule(composition, player_entry_present=True) == "npl_composition_executor+ure_composition_trusted.settle_reviewed_composition"


def test_semantic_candidate_ranker_scales_to_64_and_refuses_tied_cutoffs():
    from app.services.rule_engine import ActionRule
    from app.services.structured_actions import _rank_semantic_rule_keys
    from app.services.world_profile import resolve_world_profile

    world = world_fixture()
    base = resolve_world_profile(world.world_bible).rule_package
    for count in (16, 17, 18, 32, 64):
        actions = {
            f"exact_{i}": ActionRule(label=f"训练力量{i}", minutes=10)
            for i in range(min(count, 16))
        }
        if count > 16:
            actions["weak"] = ActionRule(label="力量", minutes=10)
        for i in range(count - len(actions)):
            actions[f"other_{i}"] = ActionRule(label=f"其他动作{i}", minutes=10)
        package = base.model_copy(update={"actions": actions})
        ranked = _rank_semantic_rule_keys(package, set(actions), "训练力量")
        assert ranked is not None
        assert len(ranked) == min(count, 16)
        if count > 16:
            assert "weak" not in ranked

    tied = {
        f"tie_{i}": ActionRule(label=f"训练力量{i}", minutes=10)
        for i in range(17)
    }
    assert _rank_semantic_rule_keys(base.model_copy(update={"actions": tied}),
                                    set(tied), "训练力量") is None
    irrelevant = {
        f"other_{i}": ActionRule(label=f"其他动作{i}", minutes=10)
        for i in range(20)
    }
    assert _rank_semantic_rule_keys(base.model_copy(update={"actions": irrelevant}),
                                    set(irrelevant), "训练力量") is None


def test_large_semantic_pool_retains_sparse_exact_match():
    from app.services.rule_engine import ActionRule
    from app.services.structured_actions import _rank_semantic_rule_keys
    from app.services.world_profile import resolve_world_profile

    world = world_fixture()
    base = resolve_world_profile(world.world_bible).rule_package
    actions = {f"other_{i}": ActionRule(label=f"其他动作{i}", minutes=10)
               for i in range(63)}
    actions["practice"] = ActionRule(label="训练力量", minutes=10)
    package = base.model_copy(update={"actions": actions})
    assert _rank_semantic_rule_keys(package, set(actions), "训练力量") == ("practice",)


def test_exact_reviewed_native_alias_is_not_hidden_by_catalogue_substring_page(offline, monkeypatch):
    from app.services.native_intent import resolve_reviewed_ordinary_intent

    world = world_fixture()
    actions = world.world_bible.mechanics["actions"]
    actions["zz_target"] = actions.pop(RULE)
    for index in range(17):
        actions[f"aa_{index:02d}_zz_target"] = {"label": f"备用动作{index}", "minutes": 1}
    sid, snapshot = saved_fixture(world)
    session = get_session(sid)
    fake, calls = configure_api(monkeypatch, {"time_advance_minutes": 0})
    phrase = "请执行使用补给"
    assert resolve_reviewed_ordinary_intent(session["world"], session["world_state"], phrase) == "使用补给"
    response = ok(offline.post(f"/api/sessions/{sid}/turns", json={
        "player_action": phrase, "request_id": "exact-native-alias-page",
    }))
    state = response["world_state"]
    assert response["model"] == "local-rule-engine"
    assert state["entity_attributes"]["character:hero"]["supply"] == 0
    assert state["turn_index"] == snapshot["turn_index"] + 1
    assert state["minute_of_day"] == snapshot["minute_of_day"] + 10
    assert any(event["id"] == f"turn-{state['turn_index']}-rule-zz_target" for event in state["events"])
    assert not fake.calls


@pytest.mark.parametrize("confidence", [.65, .95])
def test_wp1_discovery_keeps_blocked_intent_without_substitution(confidence):
    import asyncio
    import json
    from app.schemas import GameTurnRequest
    from app.services.decision_router import route_player_action
    from app.services.state_engine import create_initial_world_state
    from app.services.structured_actions import semantic_intent_discovery, semantic_intent_options
    from app.services.mock_jev_client import MockJevClient

    world = semantic_world()
    state = create_initial_world_state(world, NEUTRAL)
    state.entity_attributes["character:hero"]["supply"] = 5
    request = GameTurnRequest(world=world, world_state=state, player_action="我想歇一会儿")
    before = request.model_dump_json()
    assert [row[0] for row in semantic_intent_discovery(request)] == ["inspect", "rest"]
    assert [row.selection.action_id for row in semantic_intent_options(request, extended=True)] == ["inspect"]
    jev = MockJevClient([{"answers": {"route": {"type": "choice", "choice": "local_1",
        "confidence": confidence}}, "usage": {"input_tokens": 12, "output_tokens": 2}}])
    route = asyncio.run(route_player_action(request, jev_client=jev, extended_semantics=True))
    assert len(jev.calls) == 1
    assert [row["id"] for row in json.loads(jev.calls[0].state)["candidate_actions"]] == ["inspect", "rest"]
    assert route.reason == "binding_preflight_failed"
    assert route.disposition == ("reject" if confidence >= .75 else "unresolved")
    assert route.semantic_unresolved and not route.semantic_confirmation_required
    assert route.binding is None and not route.action_id
    assert request.model_dump_json() == before


@pytest.mark.parametrize("phrase,confidence,requires_confirmation", [
    ("我想让自己缓一缓", .71, True),
    ("我想暂且歇一会儿", .74, True),
    ("我希望继续打磨自己的技艺", .99, False),
    ("我不想歇一会儿", .99, False),
])
def test_w1_product_saved_route_uses_read_only_confirmation(
    offline, monkeypatch, phrase, confidence, requires_confirmation,
):
    from app.services import decision_router, semantic_repair
    from app.services.mock_jev_client import MockJevClient
    from types import SimpleNamespace

    world = semantic_world()
    sid, snapshot = saved_fixture(world)
    before = get_session(sid)
    fake, calls = configure_api(monkeypatch, {"time_advance_minutes": 0})
    monkeypatch.setattr(main_module, "route_player_action", decision_router.route_player_action)
    jev = MockJevClient([{"answers": {"route": {"type": "choice",
                                               "choice": "local_1",
                                               "confidence": confidence}},
                         "usage": {"input_tokens": 12, "output_tokens": 2}}])
    monkeypatch.setattr(decision_router, "JevClient", lambda: jev)
    monkeypatch.setattr(semantic_repair, "OpenAICompatibleClient",
                        lambda: SimpleNamespace(configured=False))
    response = ok(offline.post(f"/api/sessions/{sid}/turns", json={
        "player_action": phrase, "request_id": "live-phrase-probe",
    }))

    assert response["execution_status"] == "read_only"
    assert response["world_state"] == snapshot
    preview_session = get_session(sid)
    assert preview_session["world_state"] == before["world_state"]
    assert preview_session["history"] == before["history"]
    assert not calls and not fake.calls
    assert (response["confirmation_option"] is not None) is requires_confirmation
    if not requires_confirmation:
        return

    assert len(jev.calls) == 1
    assert response["recipe_usage"]["pending_calls"] == 1
    selection = response["confirmation_option"]["selection"]
    assert selection["action_id"] == "rest"
    confirmed = ok(saved_turn(offline, sid, selection, request_id="live-phrase-confirm"))
    state = confirmed["world_state"]
    assert state["entity_attributes"]["character:hero"]["supply"] == 3
    assert state["turn_index"] == snapshot["turn_index"] + 1
    assert sum(e["id"] == "turn-1-rule-rest" for e in state["events"]) == 1
    assert calls == [1] and not fake.calls and len(jev.calls) == 1
    assert sum(e["task_type"] == "action_routing" for e in state["model_usage"]) == 1
    committed = get_session(sid)
    assert committed["world_state"].model_dump(mode="json") == state
    for request_id in ("live-phrase-confirm", "live-phrase-token-replay"):
        assert saved_turn(offline, sid, selection, request_id=request_id).status_code == 409
        assert_session_unchanged(sid, committed)
    assert len(jev.calls) == 1


def test_w1_product_objective_check_never_commits_without_selection(offline, monkeypatch):
    from types import SimpleNamespace
    from app.services import decision_router, semantic_repair
    from app.services.mock_jev_client import MockJevClient
    from test_objective_resolution import mechanics

    world = semantic_world()
    world.world_bible.mechanics = mechanics()
    practice = world.world_bible.mechanics["actions"]["practice"]
    practice.update(label="研发能力检定",
                    success_effects=[{"attribute": "progress", "op": "add", "value": 2}])
    sid, snapshot = saved_fixture(world)
    before = get_session(sid)
    fake, calls = configure_api(monkeypatch, {"time_advance_minutes": 0})
    monkeypatch.setattr(main_module, "route_player_action", decision_router.route_player_action)
    jev = MockJevClient([{"answers": {"route": {"type": "choice",
                                               "choice": "local_0",
                                               "confidence": .99}},
                         "usage": {"input_tokens": 12, "output_tokens": 2}}])
    monkeypatch.setattr(decision_router, "JevClient", lambda: jev)
    monkeypatch.setattr(semantic_repair, "OpenAICompatibleClient",
                        lambda: SimpleNamespace(configured=False))
    response = ok(offline.post(f"/api/sessions/{sid}/turns", json={
        "player_action": "我想研发能力检定", "request_id": "objective-preview",
    }))
    assert response["execution_status"] == "read_only"
    assert response["disposition"] == "confirm"
    assert response["reason_code"] == "binding_confirmation_required"
    assert response["world_state"] == snapshot
    assert get_session(sid)["world_state"] == before["world_state"]
    assert get_session(sid)["history"] == before["history"]
    assert not calls and not fake.calls and len(jev.calls) == 1

    selection = response["confirmation_option"]["selection"]
    assert selection["action_id"] == "practice"
    confirmed = ok(saved_turn(offline, sid, selection, request_id="objective-approval"))
    final = confirmed["world_state"]
    assert final["turn_index"] == snapshot["turn_index"] + 1
    assert final["minute_of_day"] == snapshot["minute_of_day"] + 15
    assert final["entity_attributes"]["character:hero"]["energy"] == (
        snapshot["entity_attributes"]["character:hero"]["energy"] - 5)
    assert not any("客观检定需要玩家明确选择" in w for w in confirmed["state_warnings"])
    assert final["entity_attributes"]["character:hero"]["progress"] == (
        snapshot["entity_attributes"]["character:hero"]["progress"] + 2)
    assert sum(e["id"] == f"turn-{final['turn_index']}-rule-practice" for e in final["events"]) == 1
    persisted = get_session(sid)
    assert persisted["world_state"].model_dump(mode="json") == final
    assert saved_turn(offline, sid, selection, request_id="objective-replay").status_code == 409
    assert_session_unchanged(sid, persisted)
    assert not fake.calls and len(jev.calls) == 1


def test_addressed_order_terms_survive_reload_without_trade(offline, monkeypatch):
    from app.services import decision_router, semantic_repair, story_director
    from app.services.completion_port import ModelResult
    from app.services.mock_jev_client import MockJevClient
    from test_task_routing import choice
    import json

    world = world_fixture()
    sid, snapshot = saved_fixture(world)
    actor = next(c.id for c in world.world_bible.characters if c.name == world.protagonist_name)
    guest = next(c.id for c in world.world_bible.characters if c.id != actor)
    jev = MockJevClient([choice("story", .95), choice("story", .95)])
    prompts = []

    class Story:
        configured = True
        model = "fake-dialogue"

        async def complete(self, messages, **kwargs):
            prompts.append(str(messages))
            delta = {"time_advance_minutes": 5,
                     "rule_actions": [{"action_id": RULE, "summary": "使用补给"}],
                     "events": [{"id": f"conversation-{len(prompts)}",
                                 "summary": "双方商谈首笔订单，拟预付三成，尚未签约。",
                                 "location_id": snapshot["current_location_id"],
                                 "participant_character_ids": [actor, guest],
                                 "known_by_character_ids": [actor, guest]}]}
            return ModelResult(json.dumps({"turn": NEUTRAL.model_dump(mode="json"), "state_delta": delta}),
                               self.model, {"prompt_tokens": 20, "completion_tokens": 10})

    monkeypatch.setenv("EDEN_BUDGET_ENABLED", "false")
    monkeypatch.setattr(decision_router, "JevClient", lambda: jev)
    monkeypatch.setattr(story_director, "OpenAICompatibleClient", Story)
    monkeypatch.setattr(semantic_repair, "OpenAICompatibleClient", Story)
    endpoint = f"/api/sessions/{sid}"
    for i, phrase in enumerate(("我向同事提出首单预付三成，问她是否认可。", "我跟同事讨论上次的条件，不签约。"), 1):
        body = {"player_action": phrase, "request_id": f"talk-{i}", "director_preference": "no_intervention"}
        ok(offline.post(endpoint+"/turns", json=body))
        saved = ok(offline.get(endpoint))
        assert saved["turn_count"] == i
        assert saved["world_state"]["entity_attributes"] == snapshot["entity_attributes"]
        assert any("拟预付三成" in e["summary"] for e in saved["world_state"]["events"])
        assert offline.post(endpoint+"/turns", json=body).status_code == 409
    assert len(prompts) == len(jev.calls) == 2
    assert "拟预付三成" in prompts[1]
    assert all("对话导演" in prompt and "recent_accepted_scene_history" in prompt for prompt in prompts)
    assert all("PROJECT EDEN STORY DIRECTOR — PROMPT VERSION" not in prompt for prompt in prompts)
