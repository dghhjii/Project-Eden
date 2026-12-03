"""R05: saved disengagement and positive settlement share one atomic revision.

These regressions use the actual F5-reviewed saved fixture and the real
F8 -> HTTP -> F2/F3 -> SQLite path. Synchronization is deliberately placed
before append_turn acquires the database lock; no transaction is mocked.
"""
from concurrent.futures import ThreadPoolExecutor
import json
import threading

from fastapi.testclient import TestClient
import pytest

from app import database as database_module
from app import main as main_module
from app.database import get_connection
from app.repositories.contest_audits import read_contest_audit
from app.schemas import WorldDefinition, WorldState
from app.services.ure_contest_channels import RATE_SCALE
from app.services.ure_contest_disengagement import OPTION_ID, read_closure
from test_local_npc_behavior import offline
from test_ure_contest_api_integration import (
    RULE,
    accepted_stage,
    client,
    clock,
    db_snapshot,
    ok,
    options,
    reviewed_session,
    saved_turn,
)
from test_ure_contest_disengagement import exit_option


def turn_rows(session_id):
    with get_connection() as connection:
        return [
            dict(row)
            for row in connection.execute(
                "SELECT * FROM session_turns WHERE session_id=? ORDER BY turn_index",
                (session_id,),
            )
        ]


@pytest.mark.parametrize("winner", ["withdrawal", "positive_stage"])
def test_actual_withdrawal_and_positive_stage_compete_on_one_cas_revision(
    client, monkeypatch, winner
):
    """Both actions prepare from revision 1; exactly the designated first commit wins."""
    sid, detail, config, _ = reviewed_session(client, monkeypatch)
    world = WorldDefinition.model_validate(detail["world"])
    first, first_proof = accepted_stage(
        client,
        sid,
        config,
        options(client, sid),
        "r05-race-primer",
        detail["world_state"],
        minutes=2,
        outcome="ongoing",
        progress=(111, 111),
        carry=(RATE_SCALE // 10, RATE_SCALE // 10),
    )

    positive_stage = options(client, sid, audit=first_proof)
    withdrawal, = exit_option(client, sid)
    withdrawal = withdrawal["selection"]
    assert positive_stage["revision"] == withdrawal["revision"] == first["turn_index"] == 1
    assert positive_stage["action_id"] == RULE
    assert withdrawal["action_id"] == OPTION_ID

    action_ids = {
        "positive_stage": positive_stage["action_id"],
        "withdrawal": withdrawal["action_id"],
    }
    request_ids = {
        "positive_stage": "r05-race-positive-stage",
        "withdrawal": "r05-race-withdrawal",
    }
    winning_action_id = action_ids[winner]
    before = db_snapshot()

    # Both handlers must finish loading/validating the same admitted snapshot
    # and reach the commit boundary before either is allowed into append_turn.
    # The losing handler waits outside every SQLite/database lock.
    ready_to_commit = threading.Barrier(2)
    winner_committed = threading.Event()
    arrivals = []
    real_append_turn = main_module.append_turn

    def synchronized_append_turn(*args, **kwargs):
        selection = kwargs["structured_action"]
        action_id = selection.action_id
        arrivals.append((action_id, kwargs["expected_turn_count"]))
        ready_to_commit.wait(timeout=15)
        if action_id == winning_action_id:
            try:
                return real_append_turn(*args, **kwargs)
            finally:
                # append_turn returns only after the real SQLite transaction
                # has committed or rolled back.
                winner_committed.set()
        if not winner_committed.wait(timeout=15):
            raise AssertionError("designated first commit did not finish")
        return real_append_turn(*args, **kwargs)

    monkeypatch.setattr(main_module, "append_turn", synchronized_append_turn)

    with TestClient(main_module.app) as withdrawal_client, TestClient(
        main_module.app
    ) as stage_client:
        with ThreadPoolExecutor(max_workers=2) as executor:
            withdrawal_future = executor.submit(
                saved_turn,
                withdrawal_client,
                sid,
                withdrawal,
                request_ids["withdrawal"],
            )
            stage_future = executor.submit(
                saved_turn,
                stage_client,
                sid,
                positive_stage,
                request_ids["positive_stage"],
            )
            responses = {
                "withdrawal": withdrawal_future.result(timeout=30),
                "positive_stage": stage_future.result(timeout=30),
            }

    assert len(arrivals) == 2
    assert {item[0] for item in arrivals} == set(action_ids.values())
    assert {item[1] for item in arrivals} == {1}

    accepted = responses[winner]
    loser = "positive_stage" if winner == "withdrawal" else "withdrawal"
    rejected = responses[loser]
    assert accepted.status_code == 200, accepted.text
    assert rejected.status_code == 409
    assert rejected.json()["detail"] == "存档已在其他操作中更新，请重新载入后继续。"

    result = accepted.json()
    state = result["world_state"]
    assert result["turn_index"] == state["turn_index"] == 2
    loaded = ok(client.get(f"/api/sessions/{sid}"))
    assert loaded["turn_count"] == 2
    assert loaded["world_state"] == state

    # Exactly one additional saved turn/request identity/audit row exists.
    rows = turn_rows(sid)
    assert [row["turn_index"] for row in rows] == [1, 2]
    assert rows[-1]["request_id"] == request_ids[winner]
    assert request_ids[loser] not in {row["request_id"] for row in rows}
    assert rows[-1]["contest_audit_json"] is not None
    assert json.loads(rows[-1]["contest_audit_json"])["body"]["version"] == (
        2 if winner == "withdrawal" else 1
    )

    after = db_snapshot()
    changed_tables = {name for name in before if before[name] != after[name]}
    assert changed_tables == {"game_sessions", "session_turns", "sqlite_sequence"}
    assert len(after["session_turns"]) == len(before["session_turns"]) + 1

    # read_contest_audit independently replays the saved v1/v2 evidence.
    assert read_contest_audit(sid, 1) == first_proof
    proof = read_contest_audit(sid, 2)
    assert proof is not None
    assert rows[-1]["contest_audit_action_id"] == proof.action_id
    assert rows[-1]["contest_audit_commitment"] == proof.commitment

    if winner == "withdrawal":
        assert proof.outcome == "disengaged"
        assert proof.minutes == 0
        assert proof.replay_inputs.disengage is True
        assert clock(state) == clock(first)
        assert state["entity_attributes"] == first["entity_attributes"]
        assert read_closure(world, WorldState.model_validate(state)) is not None
        event = next(event for event in state["events"] if event["id"] == proof.action_id)
        assert "玩家已合法退出对抗，未判定胜负" in event["summary"]
    else:
        # The accepted fixture's bilateral goal is 150. The primer reaches
        # 111 on each side; the next two-minute option is a ceiling, not a
        # promise to run two minutes. The deterministic solver stops at the
        # first objective boundary: after one minute both sides reach 150,
        # so this is a positive-time mutual objective, not an ongoing stage.
        assert proof.outcome == "mutual_objective"
        assert proof.minutes == 1
        assert proof.replay_inputs.disengage is False
        assert clock(state) == clock(first) + 1
        assert state["entity_attributes"] != first["entity_attributes"]
        for side in (config["actor"], config["target"]):
            for channel in side["channels"]:
                values = state["entity_attributes"][side["entity_key"]]
                assert values[channel["progress"]] == channel["goal"] == 150
                assert values[channel["carry"]] == 0
        assert read_closure(world, WorldState.model_validate(state)) is None
        event = next(event for event in state["events"] if event["id"] == proof.action_id)
        assert event["summary"].endswith(
            "【URE Contest-v2；双方均达成目标；minutes=1】"
        )


def test_actual_capacity_guard_rolls_back_and_allows_same_exit_request_retry(
    client, monkeypatch
):
    """The real transaction guard rejects, then the same request ID commits once."""
    sid, detail, config, _ = reviewed_session(client, monkeypatch)
    world = WorldDefinition.model_validate(detail["world"])
    first, first_proof = accepted_stage(
        client,
        sid,
        config,
        options(client, sid),
        "r05-capacity-primer",
        detail["world_state"],
        minutes=2,
        outcome="ongoing",
        progress=(111, 111),
        carry=(RATE_SCALE // 10, RATE_SCALE // 10),
    )
    withdrawal, = exit_option(client, sid)
    selection = withdrawal["selection"]
    request_id = "r05-capacity-retry"

    before = db_snapshot()
    with get_connection() as connection:
        existing_bytes = (
            connection.execute("PRAGMA page_count").fetchone()[0]
            * connection.execute("PRAGMA page_size").fetchone()[0]
        )
    original_capacity = database_module.MAX_DATABASE_BACKUP_BYTES
    assert existing_bytes > 0
    # Simulate a quota just below this real temporary database's current size.
    # The production page-count check, audit-row lookup, transaction and
    # rollback all remain real; no large or synthetic database is created.
    monkeypatch.setattr(
        database_module, "MAX_DATABASE_BACKUP_BYTES", existing_bytes - 1
    )

    refused = saved_turn(client, sid, selection, request_id)
    assert refused.status_code == 409
    assert refused.json()["detail"]["code"] == "audit_backup_capacity"
    assert db_snapshot() == before
    unchanged = ok(client.get(f"/api/sessions/{sid}"))
    assert unchanged["turn_count"] == 1
    assert unchanged["world_state"] == first
    assert len(turn_rows(sid)) == 1
    assert read_contest_audit(sid, 1) == first_proof
    assert read_contest_audit(sid, 2) is None
    assert read_closure(world, WorldState.model_validate(unchanged["world_state"])) is None

    # Capacity is restored; the exact same structured selection and request ID
    # must remain retryable because the failed transaction wrote nothing.
    monkeypatch.setattr(
        database_module, "MAX_DATABASE_BACKUP_BYTES", original_capacity
    )
    accepted = saved_turn(client, sid, selection, request_id)
    assert accepted.status_code == 200, accepted.text
    result = accepted.json()
    state = result["world_state"]
    assert result["turn_index"] == state["turn_index"] == 2
    assert clock(state) == clock(first)
    assert state["entity_attributes"] == first["entity_attributes"]
    assert state["model_usage_total_calls"] == first["model_usage_total_calls"]

    proof = read_contest_audit(sid, 2)
    assert proof is not None
    assert proof.outcome == "disengaged" and proof.minutes == 0
    assert proof.replay_inputs.disengage is True
    assert read_contest_audit(sid, 1) == first_proof
    assert read_closure(world, WorldState.model_validate(state)) is not None

    rows = turn_rows(sid)
    assert [row["turn_index"] for row in rows] == [1, 2]
    assert rows[1]["request_id"] == request_id
    assert json.loads(rows[1]["contest_audit_json"])["body"]["version"] == 2
    committed = db_snapshot()

    duplicate = saved_turn(client, sid, selection, request_id)
    assert duplicate.status_code == 409
    assert duplicate.json()["detail"]["code"] == "request_already_committed"
    assert db_snapshot() == committed
    assert read_contest_audit(sid, 2) == proof
