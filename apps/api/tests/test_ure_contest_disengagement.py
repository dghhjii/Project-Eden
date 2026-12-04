"""Real saved F5 -> F8 -> F2/F3 -> SQL withdrawal; synthetic local only."""
import pytest

from app.database import get_connection
from app.repositories.contest_audits import read_contest_audit
from app.services.ure_contest_disengagement import OPTION_ID, LABEL, read_closure
from app.services.ure_contest_channels import RATE_SCALE
from app.schemas import WorldDefinition, WorldState
from test_local_npc_behavior import offline
from test_ure_contest_api_integration import (
    client, reviewed_session, options, accepted_stage, db_snapshot, saved_turn,
    ok, reject, private_absent, clock, REJECTED_TURN, review_draft, edit_plan, confirm,
)


def exit_option(client, sid):
    pool = ok(client.get(f"/api/sessions/{sid}/action-options"))
    found = [o for o in pool["options"] if o["selection"]["action_id"] == OPTION_ID]
    return found


@pytest.mark.parametrize("group", [False, True], ids=["individual", "faction"])
def test_actual_player_disengagement_is_not_a_win_or_another_interval(client, monkeypatch, group):
    sid, detail, config, mock = reviewed_session(client, monkeypatch, group=group, multi=group)
    world = WorldDefinition.model_validate(detail["world"])
    original = detail["world_state"]
    assert not exit_option(client, sid)
    first, first_proof = accepted_stage(client, sid, config, options(client, sid, group=group), "stage",
        original, minutes=2, outcome="ongoing", progress=(111,111),
        carry=(RATE_SCALE//10, RATE_SCALE//10))
    withdrawal, = exit_option(client, sid)
    assert withdrawal["label"] == LABEL and withdrawal["minutes"] == 0
    assert withdrawal["target"] == ({"kind":"faction","faction_id":"guild","name":"Guild"}
                                     if group else {"character_id":"rival","name":"Rival"})
    stale_stage = options(client, sid, group=group)
    before = db_snapshot()
    reject(client.post(f"/api/sessions/{sid}/turns", json={
        "player_action": LABEL, "request_id": "unauthorized-text"}), detail=REJECTED_TURN)
    assert db_snapshot() == before
    forged = dict(withdrawal["selection"], option_id="0"*64)
    reject(saved_turn(client, sid, forged, "forged"), code="invalid_action_option")
    assert db_snapshot() == before
    response = saved_turn(client, sid, withdrawal["selection"], "withdraw")
    result = ok(response)
    state = result["world_state"]
    assert result["turn_index"] == state["turn_index"] == 2
    assert clock(state) == clock(first)
    assert state["entity_attributes"] == first["entity_attributes"]
    assert state["model_usage_total_calls"] == first["model_usage_total_calls"]
    proof = read_contest_audit(sid, 2)
    assert proof is not None and proof.outcome == "disengaged" and proof.minutes == 0
    assert proof.actor_key == "character:lyra"
    assert proof.target_key == ("faction:guild" if group else "character:rival")
    assert proof.replay_inputs.disengage is True
    assert all(w.before == w.after for w in proof.writes)
    event, = [e for e in state["events"] if e["id"] == proof.action_id]
    assert "玩家已合法退出对抗，未判定胜负" in event["summary"]
    closure = read_closure(world, WorldState.model_validate(state))
    assert closure is not None
    assert read_contest_audit(sid, 1) == first_proof
    private_absent(response, proof)
    committed = db_snapshot()
    reject(saved_turn(client, sid, withdrawal["selection"], "withdraw"), code="request_already_committed")
    reject(saved_turn(client, sid, stale_stage, "stale-stage"), code="invalid_action_option")
    assert db_snapshot() == committed
    assert not exit_option(client, sid)
    pool = ok(client.get(f"/api/sessions/{sid}/action-options"))
    assert "contest" not in {o["selection"]["action_id"] for o in pool["options"]}
    # Unrelated gameplay remains legal after the fixed engagement is closed.
    # No reset of counters, no additional U05 receipt, no invented reentry.
    ordinary, = [o["selection"] for o in pool["options"] if o["selection"]["action_id"] == "stow"]
    continued = ok(saved_turn(client, sid, ordinary, "ordinary-after-withdrawal"))["world_state"]
    assert continued["turn_index"] == 3
    assert continued["entity_attributes"]["character:lyra"]["gear_slot"] == "none"
    assert read_closure(world, WorldState.model_validate(continued)) == closure
    assert read_contest_audit(sid, 3) is None
    assert read_contest_audit(sid, 2) == proof
    assert read_contest_audit(sid, 1) == first_proof
    for write in proof.writes:
        assert continued["entity_attributes"][write.entity_key][write.attribute] == write.after
    committed = db_snapshot()
    backup = client.get("/api/system/backup")
    assert backup.status_code == 200, backup.text
    assert client.delete(f"/api/sessions/{sid}").status_code == 200
    assert ok(client.post("/api/system/restore", content=backup.content,
        headers={"Content-Type":"application/vnd.sqlite3"}))["restored"]
    assert db_snapshot() == committed
    assert read_contest_audit(sid, 2) == proof
    assert read_contest_audit(sid, 1) == first_proof
    assert not exit_option(client, sid)
    assert len(mock.calls) == 1
    # Missing zero-time row must be detected by the persistent closure marker,
    # despite unchanged numerical counters.
    with get_connection() as conn:
        conn.execute("UPDATE session_turns SET contest_audit_json=NULL, "
                     "contest_audit_action_id=NULL, contest_audit_commitment=NULL "
                     "WHERE session_id=? AND turn_index=2", (sid,))
    with pytest.raises(ValueError):
        read_contest_audit(sid, 1)
    assert client.get("/api/system/backup").status_code == 409


def test_objective_terminal_contest_does_not_offer_disengagement(client, monkeypatch):
    sid, detail, config, _ = reviewed_session(client, monkeypatch, group=True, cohort=True)
    accepted_stage(client, sid, config, options(client, sid, group=True), "terminal",
        detail["world_state"], minutes=1, outcome="target_objective",
        progress=(55,150), carry=(55*RATE_SCALE//100,0))
    assert not exit_option(client, sid)
    assert read_contest_audit(sid, 1).outcome == "target_objective"

@pytest.mark.parametrize("collision", ["id", "label", "both"])
def test_actual_withdrawal_identity_is_disjoint_from_authored_rules(client, monkeypatch, collision):
    draft, proposed, config, mock = review_draft(client, monkeypatch)
    rules = proposed["world_bible"]["mechanics"]["actions"]
    ordinary_id = OPTION_ID if collision in ("id", "both") else "stow"
    ordinary = rules.pop("stow")
    if collision in ("label", "both"):
        ordinary["label"] = LABEL
    rules[ordinary_id] = ordinary
    pending = ok(edit_plan(client, draft, proposed,
        contest_plan={"version": 1, "config": config, "deployment": None}))
    sid = ok(confirm(client, pending))["session_id"]
    detail = ok(client.get(f"/api/sessions/{sid}"))
    first, first_proof = accepted_stage(client, sid, config, options(client, sid), "stage",
        detail["world_state"], minutes=2, outcome="ongoing", progress=(111,111),
        carry=(RATE_SCALE//10, RATE_SCALE//10))

    def distinct_options():
        pool = ok(client.get(f"/api/sessions/{sid}/action-options"))["options"]
        authored, = [o for o in pool if o["selection"]["action_id"] == ordinary_id]
        withdrawal, = [o for o in pool if o["selection"]["action_id"] not in rules]
        assert authored["label"] == ordinary["label"] and authored["minutes"] == 1
        assert withdrawal["minutes"] == 0
        assert withdrawal["target"] == {"character_id": "rival", "name": "Rival"}
        assert withdrawal["selection"]["action_id"] == (
            OPTION_ID + "-1" if collision in ("id", "both") else OPTION_ID)
        assert withdrawal["label"] == (
            LABEL + "（系统选项 1）" if collision in ("label", "both") else LABEL)
        assert authored["label"] != withdrawal["label"]
        return authored, withdrawal

    authored, stale_exit = distinct_options()
    before = db_snapshot()
    reject(client.post(f"/api/sessions/{sid}/turns", json={
        "player_action": stale_exit["label"], "request_id": "text-exit"}), detail=REJECTED_TURN)
    assert db_snapshot() == before

    ordinary_result = ok(saved_turn(client, sid, authored["selection"], "ordinary-collision"))
    after_ordinary = ordinary_result["world_state"]
    assert after_ordinary["turn_index"] == 2 and clock(after_ordinary) == clock(first) + 1
    assert after_ordinary["entity_attributes"]["character:lyra"]["gear_slot"] == "none"
    assert read_contest_audit(sid, 2) is None
    assert read_contest_audit(sid, 1) == first_proof
    for write in first_proof.writes:
        assert after_ordinary["entity_attributes"][write.entity_key][write.attribute] == write.after
    before = db_snapshot()
    reject(saved_turn(client, sid, stale_exit["selection"], "stale-exit"), code="invalid_action_option")
    assert db_snapshot() == before
    _, fresh_exit = distinct_options()
    response = saved_turn(client, sid, fresh_exit["selection"], "fresh-exit")
    final = ok(response)["world_state"]
    assert final["turn_index"] == 3 and clock(final) == clock(after_ordinary)
    assert final["entity_attributes"] == after_ordinary["entity_attributes"]
    proof = read_contest_audit(sid, 3)
    assert proof.outcome == "disengaged" and proof.minutes == 0
    assert read_contest_audit(sid, 1) == first_proof
    assert read_closure(WorldDefinition.model_validate(detail["world"]),
                        WorldState.model_validate(final)) is not None
    private_absent(response, proof)
    committed = db_snapshot()
    reject(saved_turn(client, sid, fresh_exit["selection"], "fresh-exit"), code="request_already_committed")
    assert db_snapshot() == committed
    assert len(mock.calls) == 1
