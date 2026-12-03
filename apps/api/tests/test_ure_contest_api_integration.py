"""U05 real HTTP acceptance with synthetic worlds, offline ports, temporary SQLite.

F5 is the only review authority. No direct private-record installation,
solver mocks, manufactured accepted receipts, or simulated repository writes.
"""
from copy import deepcopy
import sqlite3

import pytest
from fastapi.testclient import TestClient

from app import main as main_module
from app.database import get_connection
from app.repositories.contest_audits import read_contest_audit
from app.schemas import WorldDefinition
from app.services import rule_engine, ure_math, world_review
from app.services.rule_engine import RulePackage, DirectedContestActionRule
from app.services.state_engine import create_initial_world_state
from app.services.ure_contest_channels import RATE_SCALE
from app.services.ure_contest_review_binding import DEPLOYMENT_POLICY
from app.services.ure_cohort_initialization import read_cohort_record, cohort_read_summary
from test_local_npc_behavior import offline
from test_objective_resolution import make_opening, check_config
from test_ure_contest_adapter import setup
from test_ure_contest_binding_config import raw_config
from test_world_review_lifecycle import compile_draft, install_mock, confirm, ok
from test_structured_actions import world_fixture, saved_options, saved_turn
from test_f6_exit_matrix import NEUTRAL

SOURCE = "Synthetic harbor skill contest with explicitly authored rules."
RULE = "contest"
LABEL = "比试"
REVIEW_REQUIRED = "竞赛配置必须经当前世界审核确认。"
SAVED_ONLY = "竞赛必须使用真实已审核存档。"
REJECTED_TURN = "当前状态无法通过回合校验，本回合未提交。"
STALE_REVIEW = "审核版本已过期、被修订或已确认。若刚提交确认，请先检查存档列表，再开始新的审核。"


@pytest.fixture
def client(offline, monkeypatch):
    monkeypatch.setattr(main_module, "review_workspace", world_review.ReviewWorkspace())
    return offline


def authored_contest(*, group=False, multi=False, goal=150, cohort=False):
    """Actual typed U02 inputs; exact bilateral write union, no approval refs."""
    world, _, design, _, _ = setup(group=group, multi=multi)
    if group:
        next(c for c in world.world_bible.characters if c.id == "rival").faction_ids = ["guild"]
    config = raw_config(design)
    config["minutes"] = 2
    counter_keys = set()
    for side in (config["actor"], config["target"]):
        counter_keys.add(side["credits"])
        for channel in side["channels"]:
            channel["goal"] = goal
            counter_keys.update(channel[key] for key in ("progress", "protection", "carry"))
        for member in side["named"]:
            for rate in member["rates"]:
                rate["ticks_per_minute_bp"] = 5050
    rules = world.world_bible.mechanics["actions"]
    rules[RULE].update(label=LABEL, minutes=2,
                       directed_contest={"version": 1, "counter_keys": sorted(counter_keys)})
    if cohort:
        rules["meet_member"] = {"label": "Meet member", "minutes": 1,
            "objective_check": check_config(formula_version=2, probability_exponent=1, difficulty=0)}
    package = RulePackage.model_validate(world.world_bible.mechanics)
    assert isinstance(package.actions[RULE], DirectedContestActionRule)
    assert set(package.actions[RULE].directed_contest.counter_keys) == counter_keys
    assert len(package.actions) <= 17
    return world, config


def db_snapshot():
    """All durable gameplay rows, including private audit fields and sequences.

    Read full rows by named tables instead of hardcoding a schema version or
    column count. Detect in-place writes as well as net additions/deletions.
    """
    with get_connection() as connection:
        return {
            table: sorted((tuple(row) for row in connection.execute("SELECT * FROM " + table)),
                          key=repr)
            for table in ("worlds", "world_reviews", "game_sessions", "session_turns",
                          "source_documents", "source_chunks", "sqlite_sequence")
        }


def reject(response, *, detail=None, code=None):
    assert response.status_code == 409, response.text
    if code is not None:
        assert response.json()["detail"]["code"] == code
    else:
        assert response.json()["detail"] == detail


def ordinary_control(client):
    """A real ordinary saved turn; a denial cannot pass by breaking every route."""
    world = world_fixture()
    sid = ok(client.post("/api/sessions", json={
        "world": world.model_dump(mode="json"), "opening_turn": NEUTRAL.model_dump(mode="json"),
    }))["session_id"]
    pool = saved_options(client, sid)
    selection = next(o["selection"] for o in pool["options"]
                     if o["selection"]["action_id"] == "inspect")
    result = ok(saved_turn(client, sid, selection, "ordinary-control"))
    assert result["turn_index"] == 1
    assert read_contest_audit(sid, 1) is None
    return sid


def review_draft(client, monkeypatch, *, group=False, multi=False, goal=150, cohort=False):
    world, config = authored_contest(group=group, multi=multi, goal=goal, cohort=cohort)
    raw = world.model_dump(mode="json")
    mock = install_mock(monkeypatch, raw)
    draft = ok(compile_draft(client, source=SOURCE))
    assert draft["status"] == "pending_review"
    assert len(mock.calls) == 1
    proposed = deepcopy(draft["world"])
    proposed["world_bible"]["mechanics"] = deepcopy(raw["world_bible"]["mechanics"])
    if group:
        # Compiler intentionally detaches model-inferred affiliations. Restore
        # this explicit fictional affiliation only in the actual manual edit.
        assert any(f["id"] == "guild" for f in proposed["world_bible"]["factions"])
        rival = next(c for c in proposed["world_bible"]["characters"] if c["id"] == "rival")
        assert "guild" not in rival["faction_ids"]
        rival["faction_ids"] = ["guild"]
    config["world_id"] = proposed["id"]
    assert draft["revision"]["revision_id"]
    assert isinstance(RulePackage.model_validate(proposed["world_bible"]["mechanics"])
                      .actions[RULE], DirectedContestActionRule)
    return draft, proposed, config, mock


def edit_plan(client, draft, proposed, **extra):
    return client.post("/api/worlds/review/" + draft["draft_id"] + "/edit", json={
        "expected_revision_id": draft["revision"]["revision_id"], "world": proposed, **extra})


def reviewed_session(client, monkeypatch, *, group=False, multi=False, cohort=False):
    before = db_snapshot()
    draft, proposed, config, mock = review_draft(
        client, monkeypatch, group=group, multi=multi, cohort=cohort)
    assert db_snapshot() == before
    if cohort:
        # U03 first: a real reviewed histogram, before reserving U05.
        # 9999 anonymous individuals plus the one named rival = 10000.
        marker = proposed["world_bible"]["mechanics"]["actions"][RULE].pop("directed_contest")
        cohort_plan = {"version": 1, "cohort_id": "harbor-group", "attribute_id": "aptitude",
            "template_ref": "synthetic-student", "promotion_rule_id": "meet_member",
            "location_id": "harbor", "promotion_limit": 2,
            "bands": [{"tick": 40, "count": 1}, {"tick": 55, "count": 9998}]}
        draft = ok(edit_plan(client, draft, proposed, cohort_plan=cohort_plan))
        proposed = deepcopy(draft["world"])
        record = read_cohort_record(WorldDefinition.model_validate(proposed))
        assert record is not None
        config["target"]["cohort"] = {"cohort_id": record.plan.cohort_id,
            "distribution_digest": record.distribution_digest, "channel": "craft",
            "ticks_per_minute_bp": 10000}
        proposed["world_bible"]["mechanics"]["actions"][RULE]["directed_contest"] = marker
    deployment = None
    if group:
        c = config["target"]["cohort"]
        deployment = {"policy": DEPLOYMENT_POLICY, "owner_key": "faction:guild",
            "location_id": "harbor", "named_keys": ["character:rival"],
            "cohort_id": c["cohort_id"] if c else None,
            "distribution_digest": c["distribution_digest"] if c else None}
    plan = {"version": 1, "config": config, "deployment": deployment}
    pending = ok(edit_plan(client, draft, proposed, contest_plan=plan))
    assert pending["status"] == "pending_review"
    assert pending["revision"]["origin"] == "manual_edit"
    assert pending["revision"]["parent_revision_id"] == draft["revision"]["revision_id"]
    assert db_snapshot() == before
    # The prior genuine revision is stale, and pending reviewed configuration
    # still cannot be submitted through the direct save endpoint.
    reject(confirm(client, draft), detail=STALE_REVIEW)
    reject(client.post("/api/sessions", json={"world": pending["world"],
        "opening_turn": make_opening().model_dump(mode="json")}), detail=REVIEW_REQUIRED)
    assert db_snapshot() == before
    created = ok(confirm(client, pending))
    sid = created["session_id"]
    receipt = ok(client.get(f"/api/sessions/{sid}/world-review"))
    assert receipt["status"] == "user_confirmed"
    assert receipt["review"]["confirmed_revision_id"] == pending["revision"]["revision_id"]
    detail = ok(client.get(f"/api/sessions/{sid}"))
    assert detail["turn_count"] == detail["world_state"]["turn_index"] == 0
    assert detail["world_state"]["current_location_id"] == "harbor"
    assert read_contest_audit(sid, 1) is None
    assert len(mock.calls) == 1
    if group:
        roster = next(f for f in detail["world_state"]["faction_states"] if f["faction_id"] == "guild")
        assert roster["member_character_ids"] == ["rival"]
    return sid, detail, config, mock


@pytest.mark.parametrize("group,multi", [(False, False), (True, True)])
def test_unreviewed_real_compile_cannot_create_saved_contest(client, monkeypatch, group, multi):
    ordinary = ordinary_control(client)
    initial = db_snapshot()
    detail = ok(client.get(f"/api/sessions/{ordinary}"))
    draft, proposed, config, mock = review_draft(client, monkeypatch, group=group, multi=multi)
    assert db_snapshot() == initial
    assert config["world_id"] == proposed["id"] == draft["world"]["id"]
    response = client.post("/api/sessions", json={
        "world": proposed, "opening_turn": make_opening().model_dump(mode="json")})
    reject(response, detail=REVIEW_REQUIRED)
    assert ok(client.get(f"/api/sessions/{ordinary}")) == detail
    assert db_snapshot() == initial
    assert len(mock.calls) == 1


@pytest.mark.parametrize("group,multi", [(False, False), (True, True)])
def test_ephemeral_client_cannot_activate_unreviewed_contest(client, group, multi):
    ordinary = ordinary_control(client)
    world, config = authored_contest(group=group, multi=multi)
    snapshot = create_initial_world_state(world, make_opening()).model_dump(mode="json")
    for owner in ("character:lyra", config["target"]["entity_key"]):
        assert snapshot["entity_attributes"][owner]["contest_credits"] == 10
    body = {"world": world.model_dump(mode="json"), "world_state": snapshot}
    before = db_snapshot()
    detail = ok(client.get(f"/api/sessions/{ordinary}"))
    for _ in range(2):
        reject(client.post("/api/game/action-options", json=body), detail=SAVED_ONLY)
    # Retain first batch's existing invalid-selection regression, now assert
    # the earlier saved-only guard's exact reason, not just any 409.
    invalid = {"action_id": RULE, "revision": snapshot["turn_index"], "option_id": "0" * 64}
    reject(client.post("/api/game/turn", json={**body, "structured_action": invalid}),
           detail=SAVED_ONLY)
    assert ok(client.get(f"/api/sessions/{ordinary}")) == detail
    assert db_snapshot() == before


def private_absent(response, audit=None):
    assert response.status_code == 200, response.text
    for key in ("contest_audit_json", "contest_audit_action_id", "contest_audit_commitment",
                "contest_audits", "replay_inputs", "original_state", "before_attributes",
                "after_attributes", "identity_digest"):
        assert '"' + key + '"' not in response.text
    if audit is not None:
        assert audit.commitment not in response.text
        assert audit.digest not in response.text


def options(client, sid, *, group=False, audit=None):
    before = db_snapshot()
    url = f"/api/sessions/{sid}/action-options"
    first = client.get(url)
    private_absent(first, audit)
    pool = first.json()
    assert ok(client.get(url)) == pool
    choice, = [o for o in pool["options"] if o["selection"]["action_id"] == RULE]
    assert set(choice) == {"selection", "label", "minutes", "target", "minutes_are_limit"}
    assert choice["label"] == LABEL and choice["minutes"] == 2 and choice["minutes_are_limit"] is True
    assert choice["target"] == ({"kind": "faction", "faction_id": "guild", "name": "Guild"}
                                if group else {"character_id": "rival", "name": "Rival"})
    assert choice["selection"]["revision"] == pool["revision"]
    assert db_snapshot() == before
    return choice["selection"]


def clock(state):
    return (state["day_index"] - 1) * 1440 + state["minute_of_day"]


def accepted_stage(client, sid, config, selection, request_id, original, *,
                   minutes, outcome, progress, carry):
    response = saved_turn(client, sid, selection, request_id)
    result = ok(response)
    state = result["world_state"]
    index = original["turn_index"] + 1
    assert result["turn_index"] == state["turn_index"] == index
    assert result["model"] == "local-rule-engine"
    assert clock(state) - clock(original) == minutes
    expected = deepcopy(original["entity_attributes"])
    owners = tuple(side["entity_key"] for side in (config["actor"], config["target"]))
    for i, side in enumerate((config["actor"], config["target"])):
        values = expected[owners[i]]
        values[side["credits"]] -= minutes
        for channel in side["channels"]:
            values[channel["progress"]] = progress[i]
            values[channel["carry"]] = carry[i]
    assert state["entity_attributes"] == expected
    assert state["model_usage_total_calls"] == original["model_usage_total_calls"]
    audit = read_contest_audit(sid, index)
    assert audit is not None
    assert (audit.minutes, audit.outcome, audit.actor_key, audit.target_key) == (minutes, outcome, *owners)
    assert audit.original_turn_index == original["turn_index"]
    assert audit.before_attributes == {key: original["entity_attributes"][key] for key in owners}
    assert audit.after_attributes == {key: expected[key] for key in owners}
    expected_writes = {(side["entity_key"], key)
                       for side in (config["actor"], config["target"])
                       for key in ({side["credits"]} | {ch[role] for ch in side["channels"]
                                  for role in ("progress", "protection", "carry")})}
    assert {(w.entity_key, w.attribute) for w in audit.writes} == expected_writes
    assert len(audit.writes) == len(expected_writes)
    for write in audit.writes:
        assert write.before == original["entity_attributes"][write.entity_key][write.attribute]
        assert write.after == expected[write.entity_key][write.attribute]
    action_id = f"turn-{index}-rule-{RULE}"
    event, = [e for e in state["events"] if e["id"] == action_id]
    assert audit.action_id == event["source_action_id"] == action_id
    assert event["turn_index"] == index and event["event_type"] == "rule_action"
    label = {"ongoing": "对抗仍在进行", "mutual_objective": "双方均达成目标",
             "target_objective": "对方达成目标"}[outcome]
    assert event["summary"].endswith(f"【URE Contest-v2；{label}；minutes={minutes}】")
    private_absent(response, audit)
    loaded = client.get(f"/api/sessions/{sid}")
    private_absent(loaded, audit)
    assert loaded.json()["world_state"] == state
    assert loaded.json()["turn_count"] == index
    return state, audit


@pytest.mark.parametrize("group,multi,cohort", [(False, False, False), (True, True, False), (True, False, True)])
def test_reviewed_real_http_settlement_and_continuation(client, monkeypatch, group, multi, cohort):
    sid, detail, config, mock = reviewed_session(
        client, monkeypatch, group=group, multi=multi, cohort=cohort)
    original = detail["world_state"]

    def no_draw(*args, **kwargs):
        pytest.fail("deterministic contest preview/settlement must not sample")
    monkeypatch.setattr(rule_engine, "sample_replay", no_draw)
    monkeypatch.setattr(ure_math, "sample_replay", no_draw)

    selection = options(client, sid, group=group)
    before = db_snapshot()
    reject(client.post(f"/api/sessions/{sid}/turns",
                       json={"player_action": LABEL, "request_id": "text"}), detail=REJECTED_TURN)
    assert db_snapshot() == before
    assert read_contest_audit(sid, 1) is None
    # Named effective capability = (80+20+10)*0.8*1*1.25 = 110;
    # 5050 bp -> 55.55 per minute, exact integer progress + fractional carry.
    if cohort:
        first, audit = accepted_stage(client, sid, config, selection, "first", original,
            minutes=1, outcome="target_objective", progress=(55, 150),
            carry=(55 * RATE_SCALE // 100, 0))
        from app.schemas import WorldState
        summary = cohort_read_summary(WorldDefinition.model_validate(detail["world"]),
                                      WorldState.model_validate(first))
        assert summary.remaining == 9999
        population = audit.candidate.result.before.target.population
        assert sum(p.count for p in population) == 10000
        assert sum(p.count for p in population if not p.named) == 9999
        assert first["entity_states"] == original["entity_states"]
    else:
        first, audit = accepted_stage(client, sid, config, selection, "first", original,
            minutes=2, outcome="ongoing", progress=(111, 111),
            carry=(RATE_SCALE // 10, RATE_SCALE // 10))
    committed = db_snapshot()
    reject(saved_turn(client, sid, selection, "first"), code="request_already_committed")
    reject(saved_turn(client, sid, selection, "stale"), code="invalid_action_option")
    assert db_snapshot() == committed
    if not cohort:
        second_selection = options(client, sid, group=group, audit=audit)
        reject(saved_turn(client, sid, second_selection, "first"), code="idempotency_conflict")
        assert db_snapshot() == committed
        # Actual post-turn HTTP backup/reopen; restore changes option scope.
        # The private historical consumer must independently replay both sides.
        if not group:
            backup = client.get("/api/system/backup")
            assert backup.status_code == 200
            assert client.delete(f"/api/sessions/{sid}").status_code == 200
            assert client.get(f"/api/sessions/{sid}").status_code == 404
            assert ok(client.post("/api/system/restore", content=backup.content,
                headers={"Content-Type": "application/vnd.sqlite3"})) == {"restored": True, "session_count": 1}
            assert ok(client.get(f"/api/sessions/{sid}"))["world_state"] == first
            assert read_contest_audit(sid, 1) == audit
            restored = db_snapshot()
            reject(saved_turn(client, sid, second_selection, "pre-restore"), code="invalid_action_option")
            assert db_snapshot() == restored
            second_selection = options(client, sid, group=group, audit=audit)
        final, terminal = accepted_stage(client, sid, config, second_selection, "second", first,
            minutes=1, outcome="mutual_objective", progress=(150, 150), carry=(0, 0))
        assert read_contest_audit(sid, 1) == audit
        assert terminal.original_turn_index == 1 and final["turn_index"] == 2
    else:
        terminal = audit
    committed = db_snapshot()
    pool = client.get(f"/api/sessions/{sid}/action-options")
    private_absent(pool, terminal)
    assert RULE not in {o["selection"]["action_id"] for o in pool.json()["options"]}
    assert db_snapshot() == committed
    assert len(mock.calls) == 1


def test_actual_http_contest_insert_rollback_then_retry(client, monkeypatch):
    sid, detail, config, mock = reviewed_session(client, monkeypatch)
    selection = options(client, sid)
    original = detail["world_state"]
    before = db_snapshot()
    # Fault injection only at the real SQL insert; application, solver, F3,
    # and transaction remain real. Use HTTP 500 rather than catching a mocked error.
    with get_connection() as conn:
        conn.execute("CREATE TRIGGER reject_contest_insert BEFORE INSERT ON session_turns "
                     "WHEN NEW.contest_audit_json IS NOT NULL BEGIN "
                     "SELECT RAISE(ABORT, 'synthetic contest audit insert failure'); END")
    transport = TestClient(main_module.app, raise_server_exceptions=False)
    failed = saved_turn(transport, sid, selection, "retry")
    assert failed.status_code == 500, failed.text
    assert "synthetic contest audit insert failure" not in failed.text
    assert db_snapshot() == before
    assert ok(client.get(f"/api/sessions/{sid}"))["world_state"] == original
    assert read_contest_audit(sid, 1) is None
    with get_connection() as conn:
        conn.execute("DROP TRIGGER reject_contest_insert")
    accepted_stage(client, sid, config, selection, "retry", original,
                   minutes=2, outcome="ongoing", progress=(111, 111),
                   carry=(RATE_SCALE // 10, RATE_SCALE // 10))
    committed = db_snapshot()
    reject(saved_turn(client, sid, selection, "retry"), code="request_already_committed")
    assert db_snapshot() == committed
    assert len(mock.calls) == 1
