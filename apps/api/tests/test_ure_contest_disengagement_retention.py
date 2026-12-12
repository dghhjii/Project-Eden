"""Real saved U05 withdrawal survives ordinary bounded event retention.

Only the completion port is synthetic. Actual F5/F8/F2/F3, event acceptance,
SQLite transaction, private replay, backup and restore paths remain intact.
A separate damaged *copy* checks loss of one private withdrawal record, not
coordinated deletion of the closure marker and evidence.
"""
from copy import deepcopy
import json

from app.database import get_connection, get_database_generation
from app.repositories.contest_audits import read_contest_audit
from app.schemas import WorldDefinition, WorldState
from app.services import decision_router, jev_simulation, story_director
from app.services.completion_port import ModelResult
from app.services.ure_contest_channels import RATE_SCALE
from app.services.ure_contest_disengagement import LABEL, OPTION_ID, read_closure
from test_f6_exit_matrix import NEUTRAL
from test_local_npc_behavior import offline
from test_ure_check_audit_storage import edit_backup
from test_ure_contest_api_integration import (
    client, reviewed_session, options, accepted_stage, db_snapshot, saved_turn,
    ok, reject, private_absent, clock, RULE,
)
from test_ure_contest_disengagement import exit_option

AUDIT_COLUMNS = ("contest_audit_json", "contest_audit_action_id", "contest_audit_commitment")


class ObservationPort:
    configured = True
    model = "fake-u05-retention-observations"

    def __init__(self):
        self.calls = []

    async def complete(self, messages, **kwargs):
        dynamic = json.loads(messages[2]["content"].split("\n", 1)[1])
        revision = dynamic["turn_index"]
        self.calls.append(revision)
        # Eight distinct legal ordinary observations, not a fabricated event
        # ledger. The actual StateDelta and F3 accept and retain the events.
        events = [
            {"id": f"harbor-observation-{i}",
             "summary": f"主角记录第{revision + 1}轮港口观察事项{i}。",
             "location_id": "harbor", "participant_character_ids": ["lyra"],
             "known_by_character_ids": ["lyra"], "importance": 1}
            for i in range(8)
        ]
        return ModelResult(
            content=json.dumps({"turn": NEUTRAL.model_dump(mode="json"),
                                "state_delta": {"time_advance_minutes": 1,
                                                "events": events}}),
            model=self.model, usage={"prompt_tokens": 20, "completion_tokens": 10},
        )


def turn_rows(sid):
    with get_connection() as connection:
        return [dict(row) for row in connection.execute(
            "SELECT * FROM session_turns WHERE session_id=? ORDER BY turn_index", (sid,))]


def assert_closed_pool(client, sid, proof):
    response = client.get(f"/api/sessions/{sid}/action-options")
    private_absent(response, proof)
    pool = response.json()
    assert not {RULE, OPTION_ID}.intersection(
        option["selection"]["action_id"] for option in pool["options"])
    return pool


def test_actual_withdrawal_survives_aged_events_restore_and_ordinary_play(client, monkeypatch, tmp_path):
    sid, detail, config, compiler = reviewed_session(client, monkeypatch)
    world = WorldDefinition.model_validate(detail["world"])
    original = detail["world_state"]
    first, stage_proof = accepted_stage(
        client, sid, config, options(client, sid), "retention-stage", original,
        minutes=2, outcome="ongoing", progress=(111, 111),
        carry=(RATE_SCALE // 10, RATE_SCALE // 10))
    withdrawal, = exit_option(client, sid)
    assert withdrawal["label"] == LABEL and withdrawal["minutes"] == 0
    assert withdrawal["target"] == {"character_id": "rival", "name": "Rival"}
    response = saved_turn(client, sid, withdrawal["selection"], "retention-withdrawal")
    exited = ok(response)["world_state"]
    proof = read_contest_audit(sid, 2)
    assert proof is not None and proof.outcome == "disengaged" and proof.minutes == 0
    assert proof.replay_inputs.disengage is True
    assert proof.replay_inputs.original_state.turn_index == 1
    assert all(write.before == write.after for write in proof.writes)
    assert exited["turn_index"] == 2 and clock(exited) == clock(first)
    assert exited["entity_attributes"] == first["entity_attributes"]
    assert exited["model_usage_total_calls"] == first["model_usage_total_calls"]
    closure = read_closure(world, WorldState.model_validate(exited))
    assert closure is not None
    exit_event, = [event for event in exited["events"] if event["id"] == proof.action_id]
    assert "玩家已合法退出对抗，未判定胜负" in exit_event["summary"]
    private_absent(response, proof)
    assert_closed_pool(client, sid, proof)
    initial_rows = turn_rows(sid)
    assert len(initial_rows) == 2
    assert [row["contest_audit_commitment"] for row in initial_rows] == [
        stage_proof.commitment, proof.commitment]
    assert json.loads(initial_rows[0]["contest_audit_json"])["body"]["version"] == 1
    assert json.loads(initial_rows[1]["contest_audit_json"])["body"]["version"] == 2

    provider = ObservationPort()
    monkeypatch.setattr(story_director, "OpenAICompatibleClient", lambda: provider)
    from f10_fixture_routes import admit_fixture_story
    inputs={f"记录港口第{batch+1}批观察事项" for batch in range(26)}
    admit_fixture_story(monkeypatch,inputs.__contains__)
    # The inherited offline fixture disables social and fails any network
    # attempt. Explicitly disable the separately imported routing port too.
    monkeypatch.setattr(decision_router, "JevClient", jev_simulation.JevClient)
    seen = set()
    state = exited
    evicted = False
    url = f"/api/sessions/{sid}/turns"
    # 26 real HTTP commits * 8 accepted events = 208 newer occurrences.
    # Do not shorten the production window or edit the current event array.
    for batch in range(26):
        revision = state["turn_index"]
        before_ids = {event["id"] for event in state["events"]}
        response = client.post(url, json={
            "player_action": f"记录港口第{batch + 1}批观察事项",
            "request_id": f"retention-observe-{batch + 1}",
            "director_preference": "no_intervention",
        })
        private_absent(response, proof)
        result = response.json()
        after = result["world_state"]
        assert result["model"] == provider.model
        assert after["turn_index"] == result["turn_index"] == revision + 1
        assert clock(after) == clock(state) + 1
        assert after["current_location_id"] == exited["current_location_id"]
        assert after["entity_attributes"] == exited["entity_attributes"]
        assert after["model_usage_total_calls"] == exited["model_usage_total_calls"] + batch + 1
        assert read_closure(world, WorldState.model_validate(after)) == closure
        current = {event["id"]: event for event in after["events"]}
        assert len(current) == len(after["events"]) <= 200
        expected = {f"turn-{revision + 1}-harbor-observation-{i}" for i in range(8)}
        assert expected <= current.keys() and not expected.intersection(seen)
        for key in expected:
            event = current[key]
            assert event["event_type"] == "story_event" and event["turn_index"] == revision + 1
            assert event["location_id"] == "harbor" and "lyra" in event["known_by_character_ids"]
        seen.update(expected)
        if proof.action_id in before_ids and proof.action_id not in current:
            assert len(current) == 200 and len(before_ids) + len(expected) > 200
            evicted = True
        state = after

    assert provider.calls == list(range(2, 28))
    assert len(seen) == 208 and evicted
    assert state["turn_index"] == 28 and len(state["events"]) == 200
    assert {stage_proof.action_id, proof.action_id}.isdisjoint(
        event["id"] for event in state["events"])
    assert clock(state) - clock(exited) == 26
    loaded = client.get(f"/api/sessions/{sid}")
    private_absent(loaded, proof)
    assert loaded.json()["world_state"] == state and loaded.json()["turn_count"] == 28
    assert_closed_pool(client, sid, proof)
    assert read_contest_audit(sid, 1) == stage_proof
    assert read_contest_audit(sid, 2) == proof
    aged_rows = turn_rows(sid)
    assert len(aged_rows) == 28 and aged_rows[:2] == initial_rows
    assert [row["turn_index"] for row in aged_rows] == list(range(1, 29))
    assert all(row[key] is None for row in aged_rows[2:] for key in AUDIT_COLUMNS)
    assert read_contest_audit(sid, 28) is None

    committed = db_snapshot()
    backup = client.get("/api/system/backup")
    assert backup.status_code == 200, backup.text
    assert db_snapshot() == committed

    # Supported storage-loss boundary: in a disposable copy of the actual
    # aged backup, omit only the withdrawal audit columns. Keep the marker,
    # all events, all counters, and even the ordinary turn row intact.
    generation = get_database_generation()
    damaged = tmp_path / "aged-withdrawal-missing-audit.sqlite3"
    damaged.write_bytes(backup.content)
    with edit_backup(damaged) as connection:
        updated = connection.execute(
            "UPDATE session_turns SET contest_audit_json=NULL, "
            "contest_audit_action_id=NULL, contest_audit_commitment=NULL "
            "WHERE session_id=? AND turn_index=2", (sid,))
        assert updated.rowcount == 1
    headers = {"Content-Type": "application/vnd.sqlite3"}
    rejected = client.post("/api/system/restore", content=damaged.read_bytes(), headers=headers)
    assert rejected.status_code == 422
    assert rejected.json()["detail"] == "备份私有检定证据无效或超出容量限制，已拒绝恢复。"
    assert proof.digest not in rejected.text and proof.commitment not in rejected.text
    assert get_database_generation() == generation and db_snapshot() == committed
    assert read_contest_audit(sid, 2) == proof

    # Restore only the valid original backup. The old event must remain
    # absent; restoring must not rebuild the current state from the archive.
    assert client.delete(f"/api/sessions/{sid}").status_code == 200
    assert read_contest_audit(sid, 2) is None
    restored = ok(client.post("/api/system/restore", content=backup.content, headers=headers))
    assert restored["restored"] and restored["session_count"] == 1
    assert db_snapshot() == committed and turn_rows(sid) == aged_rows
    assert get_database_generation() == generation + 1
    loaded = client.get(f"/api/sessions/{sid}")
    private_absent(loaded, proof)
    assert loaded.json()["world_state"] == state and loaded.json()["turn_count"] == 28
    assert read_closure(world, WorldState.model_validate(loaded.json()["world_state"])) == closure
    assert read_contest_audit(sid, 1) == stage_proof
    assert read_contest_audit(sid, 2) == proof
    pool = assert_closed_pool(client, sid, proof)

    # Ordinary gear change is a real F8/F2/F3 consumer, and changes a
    # calculation input without changing the archived before/after proof.
    # The historical solver must still use the original inputs.
    stale = db_snapshot()
    reject(saved_turn(client, sid, withdrawal["selection"], "retention-old-exit"),
           code="invalid_action_option")
    assert db_snapshot() == stale
    stow, = [option["selection"] for option in pool["options"]
             if option["selection"]["action_id"] == "stow"]
    continued = saved_turn(client, sid, stow, "retention-after-restore")
    private_absent(continued, proof)
    result = continued.json()
    final = result["world_state"]
    assert result["model"] == "local-rule-engine"
    assert result["turn_index"] == final["turn_index"] == 29
    assert clock(final) == clock(state) + 1
    expected_attributes = deepcopy(state["entity_attributes"])
    assert expected_attributes["character:lyra"]["gear_slot"] == "tool"
    expected_attributes["character:lyra"]["gear_slot"] = "none"
    assert final["entity_attributes"] == expected_attributes
    assert final["model_usage_total_calls"] == state["model_usage_total_calls"]
    assert read_closure(world, WorldState.model_validate(final)) == closure
    assert proof.action_id not in {event["id"] for event in final["events"]}
    assert read_contest_audit(sid, 1) == stage_proof
    assert read_contest_audit(sid, 2) == proof
    assert read_contest_audit(sid, 29) is None
    final_rows = turn_rows(sid)
    assert len(final_rows) == 29 and final_rows[:28] == aged_rows
    assert all(final_rows[28][key] is None for key in AUDIT_COLUMNS)
    assert_closed_pool(client, sid, proof)
    assert ok(client.get(f"/api/sessions/{sid}"))["world_state"] == final
    assert provider.calls == list(range(2, 28)) and len(compiler.calls) == 1
