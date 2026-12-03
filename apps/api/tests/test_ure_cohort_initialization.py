"""Real reviewed cohort lazy promotion through F2/F3/F8 and SQLite."""
from copy import deepcopy
import sqlite3

import pytest

from app.schemas import WorldDefinition, WorldState, StateDelta
from app.services.action_preconditions import build_action_validation_context
from app.services.ure_cohort_initialization import cohort_ledger, read_cohort_record
from app.services.state_transition import StateTransitionService
from app.repositories import sessions
from app import main as main_module
from test_world_review_lifecycle import api, confirm, counts, ok
from test_ure_initialization_review import review_fixture, SOURCE
from test_structured_actions import saved_options, ephemeral_options, choose, saved_turn, ephemeral_turn
from test_director_opportunities import configure_api
from test_objective_resolution import check_config


def review_cohort(api, monkeypatch, *, limit=2, size=10000, fault=None):
    draft, world, plan, mock = review_fixture(api, monkeypatch)
    world["world_bible"]["mechanics"]["actions"]["meet_member"] = {
        "label": "认识群体成员", "minutes": 1,
        "costs": [{"attribute": "energy", "op": "add", "value": -1}],
        "objective_check": check_config(formula_version=2, probability_exponent=1, difficulty=0),
    }
    cohort = {"version": 1, "cohort_id": "harbor-students", "attribute_id": "aptitude",
              "template_ref": "ordinary-student", "promotion_rule_id": "meet_member",
              "location_id": "harbor", "promotion_limit": limit,
              "bands": [{"tick": 40, "count": 1}, {"tick": 55, "count": size-1}]}
    if fault == "bounds":
        cohort["bands"][1]["tick"] = 1000000000
    if fault == "wrong_location":
        cohort["location_id"] = "missing"
    if fault == "stochastic":
        world["world_bible"]["mechanics"]["actions"]["meet_member"]["objective_check"]["difficulty"] = 10
    if fault == "forged_approval":
        cohort["approved_digest"] = "0"*64
    response = api.post("/api/worlds/review/" + draft["draft_id"] + "/edit", json={
        "expected_revision_id": draft["revision"]["revision_id"],
        "world": world, "calibration_plan": plan, "cohort_plan": cohort})
    return response, draft, mock


def start(api, monkeypatch, **kwargs):
    response, draft, mock = review_cohort(api, monkeypatch, **kwargs)
    pending = ok(response)
    assert pending["candidates"]["cohort"]["size"] == kwargs.get("size", 10000)
    assert counts() == (0, 0, 0, 0, 0)
    assert confirm(api, draft).status_code == 409
    saved = ok(confirm(api, pending))
    assert confirm(api, pending).status_code == 409
    world = WorldDefinition.model_validate(saved["world"])
    assert cohort_ledger(world, WorldState.model_validate(saved["world_state"])).members == []
    return saved, world


def test_actual_cohort_saved_ephemeral_promotion_replay_and_restore(api, monkeypatch):
    saved, world = start(api, monkeypatch)
    sid, snapshot = saved["session_id"], saved["world_state"]
    fake, calls = configure_api(monkeypatch, {"time_advance_minutes": 0})
    record = read_cohort_record(world)
    assert len(snapshot["entity_states"]) == 1
    assert sum(b.count for b in record.plan.bands) == 10000
    assert len(world.world_bible.characters) == 2
    before = sessions.get_session(sid)
    first = choose(saved_options(api, sid), "meet_member")
    ep = choose(ephemeral_options(api, world, snapshot), "meet_member")
    assert sessions.get_session(sid)["world_state"] == before["world_state"]
    a = ok(saved_turn(api, sid, first, "cohort-first"))
    b = ok(ephemeral_turn(api, world, snapshot, ep))
    state = WorldState.model_validate(a["world_state"])
    ledger = cohort_ledger(world, state)
    assert ledger == cohort_ledger(world, WorldState.model_validate(b["world_state"]))
    assert len(ledger.members) == 1 and ledger.members[0].ordinal == 0
    assert state.minute_of_day == snapshot["minute_of_day"] + 1
    assert state.entity_attributes["character:lyra"]["energy"] == snapshot["entity_attributes"]["character:lyra"]["energy"] - 1
    ctx = build_action_validation_context(world, state)
    key = "cohort_member:" + ledger.members[0].member_key.split(":", 1)[1]
    assert ctx.entities_by_key[key].components["ure_cohort_member_fact"].data["inferred"] is True
    assert ctx.entity_states_by_key[key].attributes["aptitude"] == ledger.members[0].tick
    assert saved_turn(api, sid, first, "cohort-first").status_code == 409
    assert sessions.get_session(sid)["world_state"] == state
    backup = api.get("/api/system/backup").content
    second = choose(saved_options(api, sid), "meet_member")
    done = ok(saved_turn(api, sid, second, "cohort-second"))
    final = WorldState.model_validate(done["world_state"])
    facts = cohort_ledger(world, final).members
    assert len(facts) == 2 and facts[0] == ledger.members[0] and facts[1].member_key != facts[0].member_key
    assert not any(o["selection"]["action_id"] == "meet_member" for o in saved_options(api, sid)["options"])
    assert ok(api.post("/api/system/restore", content=backup))["restored"]
    assert sessions.get_session(sid)["world_state"] == state
    assert saved_turn(api, sid, second, "cohort-second").status_code == 409
    retried = ok(saved_turn(api, sid, choose(saved_options(api, sid), "meet_member"), "cohort-second"))
    assert cohort_ledger(world, WorldState.model_validate(retried["world_state"])).members == facts
    assert not fake.calls


@pytest.mark.parametrize("fault", ["bounds", "wrong_location", "stochastic", "forged_approval"])
def test_cohort_review_rejects_invalid_configuration(api, monkeypatch, fault):
    response, draft, _ = review_cohort(api, monkeypatch, fault=fault)
    assert response.status_code == (422 if fault == "forged_approval" else 409), response.text
    assert counts() == (0, 0, 0, 0, 0)


def test_cohort_unreviewed_direct_save_and_blank_ephemeral_blocked(api, monkeypatch):
    saved, world = start(api, monkeypatch)
    assert api.post("/api/sessions", json={"world": saved["world"],
        "opening_turn": saved["opening_turn"], "source_text": SOURCE, "source_name": "原文.txt"}).status_code == 409
    assert api.post("/api/game/action-options", json={"world": saved["world"]}).status_code == 409


def test_cohort_promotion_rollback_retry_preserves_ordinal_and_prior_facts(api, monkeypatch):
    saved, world = start(api, monkeypatch)
    sid = saved["session_id"]
    configure_api(monkeypatch, {"time_advance_minutes": 0})
    first = choose(saved_options(api, sid), "meet_member")
    before = sessions.get_session(sid)
    original = main_module.append_turn
    # Real SQLite trigger aborts after candidate computation, inside the
    # existing UPDATE + INSERT transaction. No mocked successful commit.
    from app.database import get_connection
    with get_connection() as connection:
        connection.execute("CREATE TRIGGER fixture_abort BEFORE INSERT ON session_turns BEGIN SELECT RAISE(ABORT,'fixture'); END")
    result = saved_turn(api, sid, first, "rollback")
    assert result.status_code == 500
    assert sessions.get_session(sid)["world_state"] == before["world_state"]
    with get_connection() as connection:
        connection.execute("DROP TRIGGER fixture_abort")
    done = ok(saved_turn(api, sid, first, "rollback"))
    assert cohort_ledger(world, WorldState.model_validate(done["world_state"])).members[0].ordinal == 0


@pytest.mark.parametrize("fault", ["missing", "tick", "identity", "ordinal"])
def test_cohort_corrupt_ephemeral_snapshot_fails_closed(api, monkeypatch, fault):
    saved, world = start(api, monkeypatch)
    sid = saved["session_id"]
    configure_api(monkeypatch, {"time_advance_minutes": 0})
    done = ok(saved_turn(api, sid, choose(saved_options(api, sid), "meet_member"), "first"))
    damaged = deepcopy(done["world_state"])
    if fault == "missing":
        damaged["entity_states"] = []
    else:
        ledger = damaged["entity_states"][0]["components"]["eden_ure_cohort_ledger"]["data"]
        member = ledger["members"][0]
        if fault == "tick":
            member["tick"] += 1
        elif fault == "identity":
            member["member_key"] = "character:ure-cohort-" + "0"*36
        else:
            member["ordinal"] = 1
    assert ephemeral_options(api, world, damaged)["options"] == []
    assert api.post("/api/game/turn", json={"world": saved["world"], "world_state": damaged,
                                          "player_action": "认识群体成员"}).status_code == 409
    assert sessions.get_session(sid)["world_state"].model_dump(mode="json") == done["world_state"]


def test_cohort_f3_rejects_forged_handler_member(api, monkeypatch):
    saved, world = start(api, monkeypatch)
    state = WorldState.model_validate(saved["world_state"])
    from app.services.action_executor import ActionExecutor
    actual = ActionExecutor.execute
    def forged(self, *args, **kwargs):
        result = actual(self, *args, **kwargs)
        if result.status == "accepted":
            result.candidate_state.entity_states[0].components["eden_ure_cohort_ledger"].data["members"][0]["tick"] += 1
        return result
    monkeypatch.setattr(ActionExecutor, "execute", forged)
    out = StateTransitionService.apply_with_outcome(world, state,
        StateDelta(time_advance_minutes=0, rule_actions=[{"action_id": "meet_member", "summary": "认识群体成员"}]),
        1, player_action="认识群体成员", replay_scope=("ephemeral", "ephemeral"))
    assert out.state.entity_states == state.entity_states
    assert out.state.entity_attributes == state.entity_attributes
    assert out.state.minute_of_day == state.minute_of_day
    assert not any(e.id == "turn-1-rule-meet_member" for e in out.state.events)
