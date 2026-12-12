"""Real reviewed cohort lazy promotion through F2/F3/F8 and SQLite."""
from copy import deepcopy
import sqlite3

import pytest

from app.schemas import WorldDefinition, WorldState, StateDelta
from app.services.action_preconditions import build_action_validation_context
from app.services.ure_cohort_initialization import cohort_ledger, read_cohort_record, cohort_read_summary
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
    from app.services import rule_engine
    def forbidden(*args, **kwargs):
        pytest.fail("cohort preview must not sample")
    with monkeypatch.context() as patch:
        patch.setattr(rule_engine, "sample_replay", forbidden)
        first = choose(saved_options(api, sid), "meet_member")
        ep = choose(ephemeral_options(api, world, snapshot), "meet_member")
    assert sessions.get_session(sid)["world_state"] == before["world_state"]
    initial_summary = cohort_read_summary(world, before["world_state"])
    assert initial_summary.population == initial_summary.remaining == 10000 and not initial_summary.promoted
    a = ok(saved_turn(api, sid, first, "cohort-first"))
    b = ok(ephemeral_turn(api, world, snapshot, ep))
    state = WorldState.model_validate(a["world_state"])
    ledger = cohort_ledger(world, state)
    assert ledger == cohort_ledger(world, WorldState.model_validate(b["world_state"]))
    assert len(ledger.members) == 1 and ledger.members[0].ordinal == 0
    summary = cohort_read_summary(world, state)
    assert summary.population == 10000 and summary.remaining == 9999
    counts_before = {b.tick: b.count for b in initial_summary.remaining_bands}
    counts_after = {b.tick: b.count for b in summary.remaining_bands}
    for tick, count in counts_before.items():
        assert counts_after.get(tick, 0) == count - int(tick == ledger.members[0].tick)
    assert any("已识别第1名群体成员" in event.summary for event in state.events)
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
    assert cohort_read_summary(world, final).remaining == 9998
    after_options = saved_options(api, sid)
    assert not any(
        option["selection"]["action_id"] == "meet_member"
        for pool in (after_options["options"], after_options["cohort_promotions"])
        for option in pool
    )
    assert ok(api.post("/api/system/restore", content=backup))["restored"]
    assert sessions.get_session(sid)["world_state"] == state
    assert saved_turn(api, sid, second, "cohort-second").status_code == 409
    # A fresh option cannot bypass the durable fence of a discarded request.
    assert saved_turn(api, sid, choose(saved_options(api, sid), "meet_member"), "cohort-second").status_code == 409
    retried = ok(saved_turn(api, sid, choose(saved_options(api, sid), "meet_member"), "cohort-second-fresh-request"))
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
    damaged_options = ephemeral_options(api, world, damaged)
    assert damaged_options["options"] == [] and damaged_options["cohort_promotions"] == []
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


def test_trusted_same_turn_cohort_projection_not_future_snapshot(api, monkeypatch):
    saved, world = start(api, monkeypatch)
    sid = saved["session_id"]
    configure_api(monkeypatch, {"time_advance_minutes": 0})
    done = ok(saved_turn(api, sid, choose(saved_options(api, sid), "meet_member"), "first"))
    committed = WorldState.model_validate(done["world_state"])
    intermediate = committed.model_copy(update={"turn_index": 0}, deep=True)
    with pytest.raises(ValueError, match="future cohort"):
        build_action_validation_context(world, intermediate)
    event_id = "turn-1-rule-meet_member"
    ctx = build_action_validation_context(world, intermediate,
        accepted_same_turn_event_ids={event_id}, application_turn_index=1)
    assert len([key for key in ctx.entities_by_key if key.startswith("cohort_member:")]) == 1
    forged = intermediate.model_copy(deep=True)
    next(event for event in forged.events if event.id == event_id).source_action_id = "forged"
    with pytest.raises(ValueError, match="future cohort"):
        build_action_validation_context(world, forged,
            accepted_same_turn_event_ids={event_id}, application_turn_index=1)


def test_actual_initialization_transaction_rolls_back_and_retries_once(api, monkeypatch):
    response, draft, _ = review_cohort(api, monkeypatch)
    pending = ok(response)
    original = sessions.store_source_document
    def fail_after_insert(*args, **kwargs):
        original(*args, **kwargs)
        raise sqlite3.IntegrityError("fixture source insert failure")
    monkeypatch.setattr(sessions, "store_source_document", fail_after_insert)
    assert confirm(api, pending).status_code == 500
    assert counts() == (0, 0, 0, 0, 0)
    monkeypatch.setattr(sessions, "store_source_document", original)
    saved = ok(confirm(api, pending))
    world = WorldDefinition.model_validate(saved["world"])
    state = WorldState.model_validate(saved["world_state"])
    assert counts()[:4] == (1, 1, 1, 1)
    assert state.entity_attributes["character:lyra"]["aptitude"] == 60
    assert cohort_read_summary(world, state).remaining == 10000
    assert confirm(api, pending).status_code == 409
    from app.domain.world_review import WorldReviewReceipt
    from app.services.ure_cohort_initialization import apply_reviewed_cohort
    from app.services.ure_initialization import apply_reviewed_initialization
    receipt = WorldReviewReceipt.model_validate_json(__import__("json").dumps(saved["review"]))
    before = state.model_copy(deep=True)
    with pytest.raises(ValueError, match="reinitialize"):
        apply_reviewed_initialization(world, state, SOURCE, receipt)
    with pytest.raises(ValueError, match="already initialized"):
        apply_reviewed_cohort(world, state, SOURCE, receipt)
    assert state == before


@pytest.mark.parametrize("fault", ["missing_ledger", "prior_fact", "current_event"])
def test_corrupt_cohort_backup_rejected_before_replacing_database(api, monkeypatch, tmp_path, fault):
    import json
    from contextlib import closing
    saved, world = start(api, monkeypatch)
    sid = saved["session_id"]
    configure_api(monkeypatch, {"time_advance_minutes": 0})
    done = ok(saved_turn(api, sid, choose(saved_options(api, sid), "meet_member"), "first"))
    backup = api.get("/api/system/backup").content
    bad = tmp_path / "bad-cohort.db"
    bad.write_bytes(backup)
    with closing(sqlite3.connect(bad)) as connection:
        connection.execute("PRAGMA journal_mode=DELETE")
        raw = connection.execute("SELECT world_state_json FROM game_sessions").fetchone()[0]
        data = json.loads(raw)
        if fault == "missing_ledger":
            data["entity_states"] = []
        elif fault == "prior_fact":
            data["entity_states"][0]["components"]["eden_ure_cohort_ledger"]["data"]["members"][0]["tick"] += 1
        else:
            event = next(e for e in data["events"] if e["id"] == "turn-1-rule-meet_member")
            event["source_action_id"] = "forged"
        connection.execute("UPDATE game_sessions SET world_state_json=?", (json.dumps(data),))
        connection.commit()
    assert api.post("/api/system/restore", content=bad.read_bytes()).status_code == 422
    assert sessions.get_session(sid)["world_state"].model_dump(mode="json") == done["world_state"]


def test_legacy_custom_cohort_kind_without_opt_in_keeps_compatibility():
    from app.domain.entities import EntityDefinition, EntityRef, EntityState
    from app.services.state_engine import create_initial_world_state, migrate_world_state
    from test_structured_actions import checked_world
    world = checked_world()
    ref = EntityRef(kind="cohort_member", id="legacy-custom")
    world.world_bible.entities.append(EntityDefinition(ref=ref, name="旧版自定义实体"))
    state = create_initial_world_state(world)
    state.entity_states.append(EntityState(ref=ref))
    assert cohort_read_summary(world, state) is None
    loaded, _ = migrate_world_state(world, state)
    assert loaded.entity_states == state.entity_states
    assert build_action_validation_context(world, loaded).entities_by_key[ref.storage_key].name == "旧版自定义实体"


def test_model_cannot_issue_reviewed_cohort_record(api, monkeypatch):
    from test_world_review_lifecycle import install_mock, compile_draft
    saved, world = start(api, monkeypatch)
    install_mock(monkeypatch, saved["world"])
    pending = ok(compile_draft(api, source=SOURCE))
    proposed = WorldDefinition.model_validate(pending["world"])
    assert read_cohort_record(proposed) is None
    assert "meet_member" not in proposed.world_bible.mechanics["actions"]
