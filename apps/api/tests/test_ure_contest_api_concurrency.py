"""Real competing U05 saved HTTP requests at one admitted revision.

Only the scheduling barrier and the existing offline compiler fixture are
test doubles. Both detached candidates and both final transactions are real.
"""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from hashlib import sha256
import json
from threading import Barrier, Lock

import pytest
from fastapi.testclient import TestClient

from app import main as main_module
from app.database import get_connection
from app.domain.runtime import load_persisted_runtime_metadata
from app.repositories.contest_audits import read_contest_audit
from app.services.ure_contest_channels import RATE_SCALE
from test_local_npc_behavior import offline
from test_structured_actions import saved_turn
from test_ure_contest_api_integration import (
    client, reviewed_session, options, db_snapshot, clock, private_absent, LABEL, RULE,
)

STALE_COMMIT = "存档已在其他操作中更新，请重新载入后继续。"
DUPLICATE = {"code": "request_already_committed",
             "message": "此请求已提交，请重新载入当前存档。",
             "turn_index": 1, "reload_required": True}


def rows(sid):
    with get_connection() as conn:
        session = dict(conn.execute(
            "SELECT * FROM game_sessions WHERE id=?", (sid,)).fetchone())
        turns = [dict(row) for row in conn.execute(
            "SELECT * FROM session_turns WHERE session_id=? ORDER BY turn_index", (sid,))]
    return session, turns


@pytest.mark.parametrize("same_id", [False, True], ids=["revision-cas", "idempotent-race"])
def test_concurrent_reviewed_contest_commits_one_real_http_candidate(client, monkeypatch, same_id):
    sid, detail, config, compiler = reviewed_session(client, monkeypatch)
    original = detail["world_state"]
    selection = options(client, sid)
    assert selection["revision"] == original["turn_index"] == detail["turn_count"] == 0
    receipt = client.get(f"/api/sessions/{sid}/world-review").json()
    before = db_snapshot()
    session_before, turns_before = rows(sid)
    assert turns_before == []
    prior = load_persisted_runtime_metadata(session_before["runtime_metadata_json"])

    # Independent clients run on separate ASGI threads. Hold both requests
    # AFTER genuine admission and F2/F3 candidate construction, before any
    # final database transaction. No sleep, no fake winner, no repository
    # monkeypatch and no barrier inside a database lock.
    barrier = Barrier(2, timeout=30)
    observed = []
    observation_lock = Lock()
    coordinate = main_module.coordinate_turn

    async def synchronize_candidate(request, **kwargs):
        original_revision = request.world_state.turn_index
        original_runtime = kwargs["runtime_metadata"].model_copy(deep=True)
        candidate = await coordinate(request, **kwargs)
        with observation_lock:
            observed.append((original_revision, original_runtime, candidate))
        barrier.wait()
        return candidate

    monkeypatch.setattr(main_module, "coordinate_turn", synchronize_candidate)
    ids = ("race-a", "race-a" if same_id else "race-b")

    def submit(request_id):
        with TestClient(main_module.app) as transport:
            return saved_turn(transport, sid, deepcopy(selection), request_id)

    with ThreadPoolExecutor(max_workers=2) as executor:
        futures = [executor.submit(submit, request_id) for request_id in ids]
        responses = [future.result(timeout=60) for future in futures]

    assert len(observed) == 2
    assert all(revision == 0 and runtime == prior
               for revision, runtime, _ in observed)
    assert sorted(response.status_code for response in responses) == [200, 409], [
        response.text for response in responses]
    winner_index = next(i for i, response in enumerate(responses) if response.status_code == 200)
    winner = responses[winner_index]
    loser = responses[1 - winner_index]
    assert loser.json()["detail"] == (DUPLICATE if same_id else STALE_COMMIT)

    result = winner.json()
    final = result["world_state"]
    assert result["session_id"] == sid and result["model"] == "local-rule-engine"
    assert result["turn_index"] == final["turn_index"] == 1
    assert clock(final) - clock(original) == 2
    expected = deepcopy(original["entity_attributes"])
    owners = [side["entity_key"] for side in (config["actor"], config["target"])]
    for side in (config["actor"], config["target"]):
        values = expected[side["entity_key"]]
        assert values[side["credits"]] == 10
        values[side["credits"]] = 8
        for ch in side["channels"]:
            values[ch["progress"]] = 111
            values[ch["carry"]] = RATE_SCALE // 10
    assert final["entity_attributes"] == expected
    for revision, runtime, candidate in observed:
        assert candidate.world_state.turn_index == 1
        assert candidate.world_state.entity_attributes == expected
        assert clock(candidate.world_state.model_dump(mode="json")) - clock(original) == 2
        assert len(candidate.contest_audits) == 1
        assert candidate.graded_audits == ()
        assert candidate.runtime_metadata == prior

    audit = read_contest_audit(sid, 1)
    assert audit is not None and read_contest_audit(sid, 2) is None
    assert audit.original_turn_index == 0
    assert (audit.minutes, audit.outcome, audit.actor_key, audit.target_key) == (2, "ongoing", *owners)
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
    action_id = f"turn-1-rule-{RULE}"
    event, = [event for event in final["events"] if event["id"] == action_id]
    assert event["source_action_id"] == audit.action_id == action_id
    assert event["turn_index"] == 1 and event["event_type"] == "rule_action"
    assert event["summary"].endswith("【URE Contest-v2；对抗仍在进行；minutes=2】")

    session_after, history = rows(sid)
    row, = history
    assert session_after["turn_count"] == row["turn_index"] == 1
    assert row["request_id"] == ids[winner_index]
    semantic = json.dumps({"structured_action": selection}, ensure_ascii=False,
                          sort_keys=True, separators=(",", ":"))
    assert row["request_hash"] == sha256(semantic.encode("utf-8")).hexdigest()
    assert json.loads(session_after["history_json"]) == [*detail["history"], LABEL]
    assert row["player_action"] == LABEL
    assert json.loads(session_after["current_turn_json"]) == json.loads(row["turn_json"]) == result["turn"]
    assert json.loads(session_after["world_state_json"]) == final
    assert row["contest_audit_json"] is not None
    assert row["contest_audit_action_id"] == audit.action_id
    assert row["contest_audit_commitment"] == audit.commitment
    assert all(row[key] is None for key in
               ("graded_audit_json", "graded_audit_action_id", "graded_audit_commitment"))
    # This deterministic contest has zero model-call cost. Verify the entire
    # authoritative persisted ledger and budget, not just a display counter.
    # The game credits above are the actual nonzero cost charged once.
    assert load_persisted_runtime_metadata(session_after["runtime_metadata_json"]) == prior
    assert final["model_usage_total_calls"] == original["model_usage_total_calls"]
    assert final["total_estimated_cost_usd"] == original["total_estimated_cost_usd"]
    loaded = client.get(f"/api/sessions/{sid}")
    private_absent(winner, audit)
    private_absent(loaded, audit)
    assert loaded.json()["world_state"] == final and loaded.json()["turn_count"] == 1
    assert client.get(f"/api/sessions/{sid}/world-review").json() == receipt
    committed = db_snapshot()
    for table in ("worlds", "world_reviews", "source_documents", "source_chunks"):
        assert committed[table] == before[table]
    assert len(committed["game_sessions"]) == len(before["game_sessions"]) == 1
    assert len(committed["session_turns"]) == 1

    # Retry must be rejected at preflight/admission, never enter the barrier.
    duplicate = saved_turn(client, sid, selection, ids[winner_index])
    assert duplicate.status_code == 409 and duplicate.json()["detail"] == DUPLICATE
    if not same_id:
        stale = saved_turn(client, sid, selection, ids[1 - winner_index])
        assert stale.status_code == 409 and stale.json()["detail"]["code"] == "invalid_action_option"
    assert len(observed) == 2
    assert db_snapshot() == committed
    assert read_contest_audit(sid, 1) == audit
    assert len(compiler.calls) == 1
