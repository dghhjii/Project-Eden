"""Actual E04-A/E08 local decision + minimal E05/E06 opportunity settlement.

Synthetic worlds, existing offline fake model fixtures, temporary SQLite only.
"""
from dataclasses import replace
import json

import pytest
from fastapi.testclient import TestClient

from app import main as main_module
from app.database import get_connection
from app.domain.entities import ComponentInstance, EntityDefinition, EntityRef
from app.repositories.sessions import get_session
from app.schemas import NPCGoalDefinition, NPCGoalRecord, StateDelta, WorldEventRecord, WorldState
from app.services import story_director
from app.services.completion_port import ModelResult
from app.services.actor_evidence import actor_known_events
from app.services.decision_router import ActionRoute
from app.services.director_opportunities import ranked_opportunity_candidates, select_opportunity
from app.services.narrative_consistency import newly_accepted_event_ids
from app.services.opportunity_rules import CONFIG, STATE, claim_available, rule_id
from app.services.state_transition import StateTransitionService, migrate_world_state
from app.services.story_patterns import detect_story_patterns
from app.services.story_graph import build_story_graph
from app.services.story_threads import summarize_goal_threads
from test_f6_exit_matrix import NEUTRAL, seed, ok
from test_local_npc_behavior import offline
from test_story_patterns import FakePrimary, prepare as prepare_exchange, settle
from test_goal_obstruction import prepare as prepare_obstruction

RULE = "opportunity_slot"
LABEL = "领取试行名额"
OPEN = "turn-5-opportunity-slot"


def prepare():
    # The F6 fixture intentionally has no resolved player location. Director
    # opportunities are genuinely location-scoped; give this synthetic player
    # an explicit starting location rather than weakening that production gate.
    world, state, payload = prepare_exchange()
    state.current_location_id = "port"
    state.explored_location_ids = ["port"]
    return world, state, payload


def configure(world, *, goal="g1", mode="optional", not_before=5, duration=120):
    world.world_bible.entities.append(EntityDefinition(
        ref=EntityRef(kind="opportunity", id="slot"), name="试行名额",
        components={CONFIG: ComponentInstance(type_id=CONFIG, data={
            "mode": mode, "location_id": "port", "goal_character_id": "mira",
            "goal_id": goal, "not_before_turn": not_before, "duration_minutes": duration,
        })},
    ))
    world.world_bible.mechanics = {
        "version": 1,
        "attributes": {"credit": {"label": "积分", "kind": "integer", "default": 0,
                                   "minimum": 0, "maximum": 10}},
        "actions": {RULE: {"label": LABEL, "success_percent": 100, "minutes": 0,
                          "success_effects": [{"role": "actor", "attribute": "credit",
                                               "op": "add", "value": 1}]}},
    }
    return world


def records(snapshot):
    return [e["components"][STATE]["data"] for e in snapshot["entity_states"]
            if e["ref"] == {"kind": "opportunity", "id": "slot"}]


def configure_api(monkeypatch, payload):
    fake = FakePrimary(payload)
    monkeypatch.setattr(story_director, "OpenAICompatibleClient", lambda: fake)
    async def route(request, *, runtime_metadata=None):
        return ActionRoute(mode="deepseek", reason="fake")
    monkeypatch.setattr(main_module, "route_player_action", route)
    social_calls = []
    actual = main_module.run_jev_social_simulation
    async def social(*args, **kwargs):
        social_calls.append(args[3])
        return await actual(*args, **kwargs)
    monkeypatch.setattr(main_module, "run_jev_social_simulation", social)
    return fake, social_calls


def both(offline, world, snapshot, sid, action, request_id, director_style="balanced"):
    ep = ok(offline.post("/api/game/turn", json={"world": world.model_dump(mode="json"),
                    "world_state": snapshot, "player_action": action,
                    "director_style": director_style}))
    saved = ok(offline.post(f"/api/sessions/{sid}/turns", json={
        "player_action": action, "request_id": request_id, "director_style": director_style,
    }))
    assert ep["world_state"] == saved["world_state"]
    assert ep["turn"] == saved["turn"]
    assert get_session(sid)["world_state"].model_dump(mode="json") == saved["world_state"]
    return saved


@pytest.mark.parametrize("case,opened", [
    ("fresh", False), ("different_goal", True), ("missing", True),
    ("stale", True), ("missing_anchor", True), ("no_intervention", False), ("not_due", False),
    ("wrong_location", False),
])
def test_actual_apis_fresh_bound_progress_changes_legal_decision(offline, monkeypatch, case, opened):
    world, initial, payload = prepare()
    if case == "stale":
        _, old = settle(world, initial, payload)
        initial = old.state
    configure(world, goal="g2" if case == "different_goal" else "g1",
              mode="no_intervention" if case == "no_intervention" else "optional",
              not_before=6 if case in {"stale", "not_due"} else 5)
    if case == "missing":
        payload["task_updates"] = []
    elif case == "missing_anchor":
        initial.events = [e for e in initial.events if e.id != "market-dispute"]
    elif case == "wrong_location":
        initial.current_location_id = None
    fake, calls = configure_api(monkeypatch, payload)
    sid = seed(world, initial)
    result = both(offline, world, initial.model_dump(mode="json"), sid, "我想与在场同伴谈谈近况", "director-1")
    snapshot = result["world_state"]
    rev = initial.turn_index + 1
    assert snapshot["turn_index"] == rev
    assert (snapshot["day_index"], snapshot["minute_of_day"]) == (initial.day_index, initial.minute_of_day)
    assert len(records(snapshot)) == int(opened)
    opens = [e for e in snapshot["events"] if e["actor_ref"] == {"kind": "system", "id": "runtime"}
             and e["source_action_id"] == f"turn-{rev}-opportunity-slot"]
    assert len(opens) == int(opened)
    choices = [c for c in result["turn"]["choices"] if c["id"] == "director-opportunity-slot"]
    assert len(choices) == int(opened)
    assert fake.calls == [initial.turn_index, initial.turn_index]
    assert calls == [rev, rev]
    if opened:
        occurrence = opens[0]
        assert occurrence["known_by_character_ids"] == ["hero"]
        assert occurrence["participant_character_ids"] == []
        assert occurrence["caused_by_event_ids"] == []
        assert occurrence["target_refs"] == [{"kind": "opportunity", "id": "slot"}]
        assert occurrence["summary"] == f"现在可以选择：{LABEL}。"
        assert occurrence["id"] not in {e.id for e in actor_known_events(WorldState.model_validate(snapshot), "mira")}
        assert records(snapshot)[0]["claimed_turn"] is None
        assert snapshot["entity_attributes"]["character:hero"]["credit"] == 0
    repeated = offline.post(f"/api/sessions/{sid}/turns", json={
        "player_action": "我想与在场同伴谈谈近况", "request_id": "director-1",
    })
    assert repeated.status_code == 409
    assert get_session(sid)["world_state"].model_dump(mode="json") == snapshot
    assert fake.calls == [initial.turn_index, initial.turn_index] and calls == [rev, rev]


def test_open_claim_and_retry_actual_apis(offline, monkeypatch):
    world, initial, payload = prepare()
    configure(world, goal="g2")
    fake, calls = configure_api(monkeypatch, payload)
    sid = seed(world, initial)
    opened = both(offline, world, initial.model_dump(mode="json"), sid, "我想与在场同伴谈谈近况", "open")
    before = opened["world_state"]
    assert records(before)[0]["claimed_turn"] is None
    claimed = both(offline, world, before, sid, LABEL, "claim")
    snapshot = claimed["world_state"]
    assert claimed["model"] == "local-rule-engine"
    assert records(snapshot)[0]["claimed_turn"] == 6
    assert snapshot["entity_attributes"]["character:hero"]["credit"] == 1
    assert len([e for e in snapshot["events"] if e["id"] == "turn-6-rule-opportunity_slot"]) == 1
    assert not any(c["id"] == "director-opportunity-slot" for c in claimed["turn"]["choices"])
    assert (snapshot["day_index"], snapshot["minute_of_day"]) == (initial.day_index, initial.minute_of_day)
    assert fake.calls == [4, 4] and calls == [5, 5, 6, 6]
    assert offline.post(f"/api/sessions/{sid}/turns", json={
        "player_action": LABEL, "request_id": "claim",
    }).status_code == 409
    assert get_session(sid)["world_state"].model_dump(mode="json") == snapshot
    assert fake.calls == [4, 4] and calls == [5, 5, 6, 6]
    denied = both(offline, world, snapshot, sid, LABEL, "new-claim")
    assert records(denied["world_state"])[0]["claimed_turn"] == 6
    assert denied["world_state"]["entity_attributes"]["character:hero"]["credit"] == 1
    assert not any(e["id"] == "turn-7-rule-opportunity_slot" for e in denied["world_state"]["events"])
    assert fake.calls == [4, 4] and calls == [5, 5, 6, 6, 7, 7]


def test_stale_candidate_and_wrong_target_cannot_settle():
    world, initial, payload = prepare()
    configure(world, goal="g2")
    delta, outcome = settle(world, initial, payload)
    final = outcome.state
    ids = newly_accepted_event_ids(initial, final)
    patterns = detect_story_patterns(world, initial, final, delta, outcome.receipts, ids)
    proposal = select_opportunity(world, initial, final, patterns, ids)
    assert proposal is not None
    before = final.model_dump_json()
    stale = final.model_copy(update={"minute_of_day": final.minute_of_day + 1}, deep=True)
    assert StateTransitionService.apply_director_opportunity(world, stale, proposal) == (stale, None)
    wrong = proposal.model_copy(update={"target_refs": []}, deep=True)
    assert StateTransitionService.apply_director_opportunity(world, final, wrong) == (final, None)
    accepted, event = StateTransitionService.apply_director_opportunity(world, final, proposal)
    assert event is not None and event.id == OPEN
    assert final.model_dump_json() == before
    assert StateTransitionService.apply_director_opportunity(world, accepted, proposal) == (accepted, None)
    restored, _ = migrate_world_state(world, accepted.model_dump(mode="json"))
    assert restored == accepted
    assert claim_available(world, restored, "slot")
    expired = restored.model_copy(update={"minute_of_day": restored.minute_of_day + 120}, deep=True)
    assert not claim_available(world, expired, "slot")


def test_model_cannot_claim_without_explicit_player_action():
    world, initial, payload = prepare()
    configure(world, goal="g2")
    delta, outcome = settle(world, initial, payload)
    final = outcome.state
    ids = newly_accepted_event_ids(initial, final)
    proposal = select_opportunity(world, initial, final, (), ids)
    opened, _ = StateTransitionService.apply_director_opportunity(world, final, proposal)
    attempt = StateDelta(time_advance_minutes=0, rule_actions=[{"action_id": RULE, "summary": LABEL}])
    denied = StateTransitionService.apply_with_outcome(
        world, opened, attempt, 6, player_action="继续观察")
    assert denied.state.entity_states == opened.entity_states
    assert denied.state.entity_attributes == opened.entity_attributes
    assert not any(r.kind == "rule_action" for r in denied.receipts)


def test_real_fresh_progress_suppresses_an_independently_legal_opening():
    world, initial, payload = prepare()
    configure(world)
    delta, outcome = settle(world, initial, payload)
    final = outcome.state
    ids = newly_accepted_event_ids(initial, final)
    patterns = detect_story_patterns(world, initial, final, delta, outcome.receipts, ids)
    assert len(patterns) == 1
    assert select_opportunity(world, initial, final, (), ids) is not None
    assert select_opportunity(world, initial, final, patterns, ids) is None
    wrong_goal = replace(patterns[0], goal_key=("mira", "g2"))
    wrong_task = replace(patterns[0], task_id="unrelated")
    wrong_step = replace(patterns[0], step_id="unrelated")
    wrong_actor = replace(patterns[0], target_id="hero")
    wrong_progress = replace(patterns[0], before_progress=9)
    stale = replace(patterns[0], turn_index=initial.turn_index)
    for wrong in (wrong_goal, wrong_task, wrong_step, wrong_actor, wrong_progress, stale):
        assert select_opportunity(world, initial, final, (wrong,), ids) is not None
    assert select_opportunity(world, initial, final, patterns * 2, ids) is not None
    assert select_opportunity(world, initial, final, patterns, frozenset()) is not None


def test_failed_saved_append_leaves_opening_and_usage_uncommitted(offline, monkeypatch):
    world, initial, payload = prepare()
    configure(world, goal="g2")
    fake, calls = configure_api(monkeypatch, payload)
    sid = seed(world, initial)
    before = get_session(sid)
    def reject_append(**kwargs):
        assert records(kwargs["world_state"].model_dump(mode="json"))
        return None
    monkeypatch.setattr(main_module, "append_turn", reject_append)
    result = offline.post(f"/api/sessions/{sid}/turns", json={
        "player_action": "我想与在场同伴谈谈近况", "request_id": "failed-opening",
    })
    assert result.status_code == 409
    after = get_session(sid)
    assert after["world_state"] == before["world_state"]
    assert after["runtime_metadata"] == before["runtime_metadata"]
    assert after["history"] == before["history"]
    assert after["turn_count"] == before["turn_count"]
    assert fake.calls == [4] and calls == [5]


def test_recent_missing_open_occurrence_is_not_claim_authority():
    world, initial, payload = prepare()
    configure(world, goal="g2")
    _, outcome = settle(world, initial, payload)
    final = outcome.state
    proposal = select_opportunity(world, initial, final, (), newly_accepted_event_ids(initial, final))
    opened, event = StateTransitionService.apply_director_opportunity(world, final, proposal)
    assert event is not None and claim_available(world, opened, "slot")
    missing = opened.model_copy(deep=True)
    missing.events = [e for e in missing.events if e.id != event.id]
    assert not claim_available(world, missing, "slot")
    denied = StateTransitionService.apply_with_outcome(
        world, missing, StateDelta(time_advance_minutes=0, rule_actions=[
            {"action_id": RULE, "summary": LABEL},
        ]), 6, player_action=LABEL,
    )
    assert denied.state.entity_states == missing.entity_states
    assert denied.state.entity_attributes == missing.entity_attributes
    # Legitimate retention is different: a full, strictly newer event window
    # cannot recover the original receipt, but retains the authoritative slot.
    pruned = opened.model_copy(deep=True)
    pruned.turn_index = 6
    pruned.events = [WorldEventRecord(id=f"new-{i}", turn_index=6, summary="test",
                    day_index=pruned.day_index, minute_of_day=pruned.minute_of_day)
                    for i in range(200)]
    assert claim_available(world, pruned, "slot")


def test_expiry_real_api_clock_and_denied_claim(offline, monkeypatch):
    world, initial, payload = prepare()
    configure(world, goal="g2", duration=120)
    fake, calls = configure_api(monkeypatch, payload)
    sid = seed(world, initial)
    opened = both(offline, world, initial.model_dump(mode="json"), sid, "我想与在场同伴谈谈近况", "open")
    assert records(opened["world_state"])
    async def advance(messages, **kwargs):
        revision = json.loads(messages[2]["content"].split("\n", 1)[1])["turn_index"]
        fake.calls.append(revision)
        return ModelResult(content=json.dumps({
            "turn": NEUTRAL.model_dump(mode="json"), "state_delta": {"time_advance_minutes": 120},
        }), model=fake.model, usage={"prompt_tokens": 20, "completion_tokens": 10})
    monkeypatch.setattr(fake, "complete", advance)
    expired = both(offline, world, opened["world_state"], sid, "等待", "expire")
    snapshot = expired["world_state"]
    assert snapshot["minute_of_day"] == initial.minute_of_day + 120
    assert not any(c["id"] == "director-opportunity-slot" for c in expired["turn"]["choices"])
    denied = both(offline, world, snapshot, sid, LABEL, "late")
    assert records(denied["world_state"])[0]["claimed_turn"] is None
    assert denied["world_state"]["entity_attributes"]["character:hero"]["credit"] == 0
    assert denied["world_state"]["minute_of_day"] == snapshot["minute_of_day"]
    assert fake.calls == [4, 4, 5, 5] and calls == [5, 5, 6, 6, 7, 7]
    expired_state = WorldState.model_validate(snapshot)
    expired_thread = next(row for row in summarize_goal_threads(build_story_graph(world, expired_state))
                          if row.goal_key == ("mira", "g2"))
    # V1 has clock inactivity but no accepted terminal expiry record.
    assert ("slot", "inactive_unsettled") in expired_thread.opportunity_states
    assert "opportunity_expired" not in expired_thread.branch_predicates
    assert not any(item.kind == "opportunity_expired" for item in expired_thread.milestones)
    # Exact V5 expiry receipt removal/pruning is covered by
    # test_shared_opportunity_expiry; this legacy V1 fixture has no receipt.


def add_goal_opportunity(world, key, goal, label):
    world.world_bible.entities.append(EntityDefinition(
        ref=EntityRef(kind="opportunity", id=key), name=label,
        components={CONFIG: ComponentInstance(type_id=CONFIG, data={
            "mode": "optional", "location_id": "port", "goal_character_id": "mira",
            "goal_id": goal, "not_before_turn": 5, "duration_minutes": 120,
        })},
    ))
    world.world_bible.mechanics["actions"][rule_id(key)] = {
        "label": label, "success_percent": 100, "minutes": 0,
        "success_effects": [{"role": "actor", "attribute": "credit", "op": "add", "value": 1}],
    }


def terminal_goal_payload(status):
    return {
        "time_advance_minutes": 0,
        "npc_goal_updates": [{
            "character_id": "mira", "goal_id": "g1", "status": status,
            "progress": 100 if status == "completed" else 60,
            "source_event_id": "market-dispute",
        }],
    }


class LifecyclePrimary:
    configured = True
    model = "fake-f7-goal-opportunity-lifecycle"

    def __init__(self, payloads_by_revision):
        self.payloads_by_revision = payloads_by_revision
        self.calls = []

    async def complete(self, messages, **kwargs):
        revision = json.loads(messages[2]["content"].split("\n", 1)[1])["turn_index"]
        self.calls.append(revision)
        delta = self.payloads_by_revision.get(revision, {"time_advance_minutes": 0})
        return ModelResult(
            content=json.dumps({
                "turn": NEUTRAL.model_dump(mode="json"),
                "state_delta": delta,
            }),
            model=self.model,
            usage={"prompt_tokens": 20, "completion_tokens": 10},
        )


def configure_lifecycle_api(monkeypatch, payloads_by_revision):
    fake = LifecyclePrimary(payloads_by_revision)
    monkeypatch.setattr(story_director, "OpenAICompatibleClient", lambda: fake)

    async def route(request, *, runtime_metadata=None):
        return ActionRoute(mode="deepseek", reason="fake")

    monkeypatch.setattr(main_module, "route_player_action", route)
    social_calls = []
    actual = main_module.run_jev_social_simulation

    async def social(*args, **kwargs):
        social_calls.append(args[3])
        return await actual(*args, **kwargs)

    monkeypatch.setattr(main_module, "run_jev_social_simulation", social)
    return fake, social_calls


@pytest.mark.parametrize("status,progress,condition", [
    ("completed", 100, "goal_completed"),
    ("failed", 60, "goal_failed"),
    ("suspended", 60, "goal_suspended"),
])
def test_terminal_goal_blocks_only_its_own_new_opportunity_and_is_not_story_ending(
    offline, monkeypatch, status, progress, condition,
):
    world, initial, _ = prepare()
    configure(world, goal="g1")
    add_goal_opportunity(world, "slot2", "g2", "领取独立目标名额")
    payload = terminal_goal_payload(status)
    payload["npc_goal_updates"][0]["progress"] = progress

    # First exercise the exact F3 result and E04/E08 ranked consumer without
    # allowing the director to open anything; the other active goal remains legal.
    delta = StateDelta.model_validate(payload)
    outcome = StateTransitionService.apply_with_outcome(
        world, initial, delta, initial.turn_index + 1,
    )
    assert outcome.status == "accepted" and not outcome.warnings
    primary_ids = newly_accepted_event_ids(initial, outcome.state)
    candidates = ranked_opportunity_candidates(
        world, initial, outcome.state, (), primary_ids,
        delta=delta, receipts=outcome.receipts,
    )
    assert [p.payload.opportunity_id for p in candidates] == ["slot2"]

    fake, _ = configure_lifecycle_api(monkeypatch, {initial.turn_index: payload})
    sid = seed(world, initial)
    result = both(offline, world, initial.model_dump(mode="json"), sid,
                  "我想与在场同伴谈谈近况", "e03-terminal-" + status)
    snapshot = result["world_state"]
    goals = {(g["character_id"], g["goal_id"]): g for g in snapshot["npc_goals"]}
    assert goals[("mira", "g1")]["status"] == status
    assert goals[("mira", "g2")]["status"] == "active"
    assert snapshot["minute_of_day"] == initial.minute_of_day
    opened = [e["ref"]["id"] for e in snapshot["entity_states"]
              if e["ref"]["kind"] == "opportunity"]
    assert opened == ["slot2"]
    openings = [e for e in snapshot["events"]
                if e["actor_ref"] == {"kind": "system", "id": "runtime"}
                and e["source_action_id"] == f"turn-{initial.turn_index + 1}-opportunity-slot2"]
    assert len(openings) == 1
    assert openings[0]["target_refs"] == [{"kind": "opportunity", "id": "slot2"}]

    restored = get_session(sid)["world_state"]
    assert restored.model_dump(mode="json") == snapshot
    graph = build_story_graph(world, restored)
    goal_nodes = {node.key: node for node in graph.nodes if node.key[0] == "goal"}
    assert goal_nodes[("goal", "mira", "g1")].status == status
    assert goal_nodes[("goal", "mira", "g2")].status == "active"
    rows = {row.goal_key: row for row in summarize_goal_threads(graph)}
    assert rows[("mira", "g1")].condition == condition
    assert not hasattr(rows[("mira", "g1")], "closed")
    assert not hasattr(rows[("mira", "g1")], "ending")
    assert not any(node.key[0] in {"story_thread", "ending"} for node in graph.nodes)

    duplicate = offline.post(f"/api/sessions/{sid}/turns", json={
        "player_action": "我想与在场同伴谈谈近况", "request_id": "e03-terminal-" + status,
    })
    assert duplicate.status_code == 409
    assert get_session(sid)["world_state"].model_dump(mode="json") == snapshot
    assert fake.calls == [initial.turn_index, initial.turn_index]


@pytest.mark.parametrize("status", ["completed", "failed", "suspended"])
def test_previously_opened_opportunity_survives_goal_terminal_and_still_requires_f3_claim(
    offline, monkeypatch, status,
):
    world, initial, _ = prepare()
    configure(world, goal="g1")
    fake, _ = configure_lifecycle_api(monkeypatch, {initial.turn_index + 1: terminal_goal_payload(status)})
    sid = seed(world, initial)

    opened = both(offline, world, initial.model_dump(mode="json"), sid,
                  "我想与在场同伴谈谈近况", "e03-open-before-terminal")
    opened_state = opened["world_state"]
    assert opened_state["turn_index"] == initial.turn_index + 1
    assert records(opened_state)[0]["claimed_turn"] is None
    assert opened_state["minute_of_day"] == initial.minute_of_day
    opened_thread = next(row for row in summarize_goal_threads(
        build_story_graph(world, WorldState.model_validate(opened_state)))
        if row.goal_key == ("mira", "g1"))
    assert ("slot", "open") in opened_thread.opportunity_states
    assert "opportunity_open" in opened_thread.branch_predicates
    assert any(item.kind == "opportunity_opened" and item.record_id == "slot"
               for item in opened_thread.milestones)

    # Ephemeral calculation proves the terminal update does not revoke the
    # already accepted opening. The saved append below is deliberately failed.
    ephemeral = offline.post("/api/game/turn", json={
        "world": world.model_dump(mode="json"),
        "world_state": opened_state,
        "player_action": "继续观察",
    })
    assert ephemeral.status_code == 200, ephemeral.text
    ephemeral_result = ephemeral.json()
    terminal_snapshot = ephemeral_result["world_state"]
    terminal_state = WorldState.model_validate(terminal_snapshot)
    assert next(g for g in terminal_snapshot["npc_goals"]
                if g["character_id"] == "mira" and g["goal_id"] == "g1")["status"] == status
    assert records(terminal_snapshot)[0]["claimed_turn"] is None
    assert claim_available(world, terminal_state, "slot")
    assert terminal_snapshot["minute_of_day"] == opened_state["minute_of_day"]
    assert len([e for e in terminal_snapshot["events"]
                if e["source_action_id"] == "turn-5-opportunity-slot"]) == 1

    # A model cannot turn the opportunity into a claim without the exact player action.
    unauthorized = StateTransitionService.apply_with_outcome(
        world, terminal_state,
        StateDelta(time_advance_minutes=0, rule_actions=[{"action_id": RULE, "summary": LABEL}]),
        terminal_state.turn_index + 1, player_action="继续观察",
    )
    assert unauthorized.state.entity_states == terminal_state.entity_states
    assert unauthorized.state.entity_attributes == terminal_state.entity_attributes
    assert not any(receipt.kind == "rule_action" for receipt in unauthorized.receipts)

    before_failure = get_session(sid)
    with get_connection() as db:
        db.execute(
            "CREATE TRIGGER fail_e03_goal_lifecycle BEFORE INSERT ON session_turns "
            "BEGIN SELECT RAISE(ABORT, 'synthetic E03 rollback'); END"
        )
    try:
        failing_client = TestClient(main_module.app, raise_server_exceptions=False)
        failed = failing_client.post(f"/api/sessions/{sid}/turns", json={
            "player_action": "继续观察", "request_id": "e03-goal-terminal",
        })
        assert failed.status_code == 500
        after_failure = get_session(sid)
        assert after_failure["world_state"] == before_failure["world_state"]
        assert after_failure["runtime_metadata"] == before_failure["runtime_metadata"]
        assert after_failure["history"] == before_failure["history"]
        assert after_failure["turn_count"] == before_failure["turn_count"]
    finally:
        with get_connection() as db:
            db.execute("DROP TRIGGER IF EXISTS fail_e03_goal_lifecycle")

    retried = offline.post(f"/api/sessions/{sid}/turns", json={
        "player_action": "继续观察", "request_id": "e03-goal-terminal",
    })
    assert retried.status_code == 200, retried.text
    assert retried.json()["world_state"] == terminal_snapshot
    assert retried.json()["turn"] == ephemeral_result["turn"]
    assert get_session(sid)["world_state"].model_dump(mode="json") == terminal_snapshot
    assert claim_available(world, WorldState.model_validate(terminal_snapshot), "slot")

    before_duplicate = get_session(sid)["world_state"].model_dump(mode="json")
    duplicate = offline.post(f"/api/sessions/{sid}/turns", json={
        "player_action": "继续观察", "request_id": "e03-goal-terminal",
    })
    assert duplicate.status_code == 409
    assert get_session(sid)["world_state"].model_dump(mode="json") == before_duplicate
    assert fake.calls == [initial.turn_index, initial.turn_index,
                          initial.turn_index + 1, initial.turn_index + 1,
                          initial.turn_index + 1]

    # The actual player claim is still settled by the existing F3 rule path.
    claimed = both(offline, world, terminal_snapshot, sid, LABEL, "e03-claim-after-terminal")
    claimed_state = claimed["world_state"]
    assert claimed_state["turn_index"] == terminal_state.turn_index + 1
    assert claimed_state["minute_of_day"] == initial.minute_of_day
    assert next(g for g in claimed_state["npc_goals"]
                if g["character_id"] == "mira" and g["goal_id"] == "g1")["status"] == status
    assert records(claimed_state)[0]["claimed_turn"] == claimed_state["turn_index"]
    assert claimed_state["entity_attributes"]["character:hero"]["credit"] == 1
    assert not claim_available(world, WorldState.model_validate(claimed_state), "slot")
    claimed_thread = next(row for row in summarize_goal_threads(
        build_story_graph(world, WorldState.model_validate(claimed_state)))
        if row.goal_key == ("mira", "g1"))
    assert ("slot", "claimed_by_player") in claimed_thread.opportunity_states
    claim_event_id = f"turn-{claimed_state['turn_index']}-rule-{rule_id('slot')}"
    assert any(item.kind == "opportunity_claimed_by_player"
               and item.evidence_ids == (claim_event_id,) for item in claimed_thread.milestones)

    committed = get_session(sid)["world_state"].model_dump(mode="json")
    duplicate_claim = offline.post(f"/api/sessions/{sid}/turns", json={
        "player_action": LABEL, "request_id": "e03-claim-after-terminal",
    })
    assert duplicate_claim.status_code == 409
    assert get_session(sid)["world_state"].model_dump(mode="json") == committed
    assert fake.calls == [initial.turn_index, initial.turn_index,
                          initial.turn_index + 1, initial.turn_index + 1,
                          initial.turn_index + 1]



def test_durable_thread_closes_on_f3_claim_outside_bounded_goal_projection():
    world, initial, _ = prepare()
    configure(world, goal="g1")
    initial.npc_plans = []
    initial.tasks = []
    mira = next(c for c in world.world_bible.characters if c.id == "mira")
    other_keys = [f"a{i}" for i in range(4)]
    for key in other_keys:
        mira.goals.append(NPCGoalDefinition(id=key, title=key, description="独立目标"))
        initial.npc_goals.append(NPCGoalRecord(character_id="mira", goal_id=key))

    # Open the genuine slot through F2/F3, then terminally settle its goal.
    _, no_op = settle(world, initial, {"time_advance_minutes": 0})
    proposal = select_opportunity(world, initial, no_op.state, (),
                                  newly_accepted_event_ids(initial, no_op.state))
    opened, opening = StateTransitionService.apply_director_opportunity(world, no_op.state, proposal)
    assert opening is not None and claim_available(world, opened, "slot")
    delta, outcome = settle(world, opened, terminal_goal_payload("completed"))
    assert not outcome.warnings
    ids = newly_accepted_event_ids(opened, outcome.state)
    terminal, warnings = StateTransitionService.apply_story_thread_reconciliation(
        world, opened, outcome.state, delta, outcome.receipts, ids, ids,
    )
    assert not warnings
    root = next(row for row in terminal.story_threads
                if [(g.character_id, g.goal_id) for g in row.goal_keys] == [("mira", "g1")])
    assert root.state == "resolving"

    # Four other genuine accepted goal updates have the same new revision.
    # They sort ahead of g1 and consume all four display groups.
    claim = StateDelta(time_advance_minutes=0,
        rule_actions=[{"action_id": RULE, "summary": LABEL}],
        events=[{"id": "other-goal-progress", "summary": "独立目标进展",
                 "participant_character_ids": ["mira"]}],
        npc_goal_updates=[{"character_id": "mira", "goal_id": key, "status": "active",
                           "progress": 20, "source_event_id": "other-goal-progress"}
                          for key in other_keys],
    )
    outcome = StateTransitionService.apply_with_outcome(
        world, terminal, claim, terminal.turn_index + 1, player_action=LABEL,
    )
    assert outcome.status == "accepted" and not outcome.warnings
    assert records(outcome.state.model_dump(mode="json"))[0]["claimed_turn"] == outcome.state.turn_index
    graph = build_story_graph(world, outcome.state)
    assert {row.goal_key for row in summarize_goal_threads(graph)} == {
        ("mira", key) for key in other_keys
    }
    ids = newly_accepted_event_ids(terminal, outcome.state)
    final, warnings = StateTransitionService.apply_story_thread_reconciliation(
        world, terminal, outcome.state, claim, outcome.receipts, ids, ids,
    )
    assert not warnings
    closed = next(row for row in final.story_threads if row.id == root.id)
    assert closed.state == "resolved" and closed.terminal_outcome == "completed"
    assert closed.last_progress_event_id == f"turn-{final.turn_index}-rule-{RULE}"
    assert not claim_available(world, final, "slot")
    assert ("goal", "mira", "g1") not in {node.key for node in build_story_graph(world, final).nodes}


def test_evidence_backed_stalled_goal_prioritizes_only_otherwise_legal_opportunities():
    world, previous, payload = prepare_obstruction()
    previous.current_location_id = "port"
    previous.explored_location_ids = ["port"]
    configure(world, goal="g1")
    slot = next(entity for entity in world.world_bible.entities
                if entity.ref == EntityRef(kind="opportunity", id="slot"))
    world.world_bible.entities = [
        entity.model_copy(update={"ref": EntityRef(kind="opportunity", id="z-stalled")})
        if entity.ref == slot.ref else entity
        for entity in world.world_bible.entities
    ]
    actions = world.world_bible.mechanics["actions"]
    actions[rule_id("z-stalled")] = actions.pop(rule_id("slot"))
    add_goal_opportunity(world, "a-developing", "g2", "普通目标名额")
    payload["npc_goal_updates"] = [{
        "character_id": "mira", "goal_id": "g1", "status": "active",
        "progress": 80, "source_event_id": "market-dispute",
    }]

    delta = StateDelta.model_validate(payload)
    outcome = StateTransitionService.apply_with_outcome(
        world, previous, delta, previous.turn_index + 1,
    )
    assert outcome.status == "accepted" and not outcome.warnings
    row = next(row for row in summarize_goal_threads(build_story_graph(world, outcome.state))
               if row.goal_key == ("mira", "g1"))
    assert row.lifecycle_state == "stalled"

    # No fresh E02 pattern is supplied: current accepted blocked/paused
    # records alone make the stalled thread the first otherwise-legal choice.
    candidates = ranked_opportunity_candidates(
        world, previous, outcome.state, (), frozenset(), delta=None, receipts=None,
    )
    assert [item.payload.opportunity_id for item in candidates] == [
        "z-stalled", "a-developing",
    ]

    # If the exact blocked-work occurrence is unavailable, the branch is
    # unknown and stable ID ordering resumes; no stale text or guess is used.
    missing = outcome.state.model_copy(deep=True)
    for plan in missing.npc_plans:
        if (plan.character_id, plan.goal_id) == ("mira", "g1"):
            plan.last_event_id = "missing-work-evidence"
    for task in missing.tasks:
        if (task.goal_character_id, task.goal_id) == ("mira", "g1"):
            task.related_event_ids = ["missing-work-evidence"]
    candidates_without_evidence = ranked_opportunity_candidates(
        world, previous, missing, (), frozenset(), delta=None, receipts=None,
    )
    assert [item.payload.opportunity_id for item in candidates_without_evidence] == [
        "a-developing", "z-stalled",
    ]


def configure_numeric_allocation(world, state, *, qualified=0):
    from test_objective_resolution import check_config
    mechanics = world.world_bible.mechanics
    mechanics["attributes"]["qualification"] = {
        "label": "资格积分", "kind": "integer", "default": 0,
        "minimum": 0, "maximum": 10, "unit": "qualification"}
    mechanics["attributes"]["aptitude"] = {
        "label": "能力", "kind": "integer", "default": 80,
        "minimum": 0, "maximum": 100, "unit": "skill-point"}
    mechanics["actions"][RULE]["objective_allocation_gate"] = check_config(
        profile_version="allocation-fixture-v1", capability_attribute="qualification",
        unit="qualification", difficulty=1, efficiency_bp=10000)
    mechanics["actions"]["qualify"] = {
        "label": "资格审核", "minutes": 0,
        "objective_check": check_config(),
        "success_effects": [{"attribute": "qualification", "op": "set", "value": 1}]}
    values = state.entity_attributes.setdefault("character:hero", {})
    values.update(credit=0, qualification=qualified, aptitude=80)
    return world


def test_numeric_transition_allocation_actual_both_apis(offline, monkeypatch):
    from app.services.shared_opportunity_evidence import shared_claim_evidence
    from test_director_decline import response
    world, initial, payload = prepare()
    configure(world, goal="g2")
    configure_numeric_allocation(world, initial)
    fake, calls = configure_api(monkeypatch, payload)
    sid = seed(world, initial)
    denied = both(offline, world, initial.model_dump(mode="json"), sid, "我想与在场同伴谈谈近况", "numeric-open-denied")
    assert not records(denied["world_state"])
    assert not any(c["id"] == "director-opportunity-slot" for c in denied["turn"]["choices"])
    response(fake, monkeypatch, {"time_advance_minutes": 0, "rule_actions": [
        {"action_id": "qualify", "summary": "资格审核"}]})
    qualified = both(offline, world, denied["world_state"], sid, "资格审核", "numeric-qualify")
    before = qualified["world_state"]
    assert before["entity_attributes"]["character:hero"]["qualification"] == 1
    trace = next(e for e in before["events"] if e["id"] == "turn-6-rule-qualify")
    assert "URE Check-v1" in trace["summary"] and "；通过】" in trace["summary"]
    assert records(before)[0]["claimed_turn"] is None
    assert any(c["id"] == "director-opportunity-slot" for c in qualified["turn"]["choices"])
    restored = WorldState.model_validate(before)
    assert claim_available(world, restored, "slot")
    restored.entity_attributes["character:hero"]["qualification"] = 0
    assert not claim_available(world, restored, "slot")
    # Historical opening is still evidence; a later loss of qualification
    # does not delete it, reserve another slot or authorize an NPC.
    verified, _ = shared_claim_evidence(world, restored)
    assert "turn-6-opportunity-slot" in verified
    claimed = both(offline, world, before, sid, LABEL, "numeric-claim")
    snapshot = claimed["world_state"]
    assert records(snapshot)[0]["claimed_turn"] == 7
    assert snapshot["entity_attributes"]["character:hero"]["credit"] == 1
    verified, _ = shared_claim_evidence(world, WorldState.model_validate(snapshot))
    assert "turn-7-rule-opportunity_slot" in verified
    assert not claim_available(world, WorldState.model_validate(snapshot), "slot")
    assert offline.post(f"/api/sessions/{sid}/turns", json={
        "player_action": LABEL, "request_id": "numeric-claim"}).status_code == 409
    assert get_session(sid)["world_state"].model_dump(mode="json") == snapshot


def test_numeric_gate_invalid_snapshot_cannot_become_default_on_retry():
    world, initial, _ = prepare()
    configure(world, goal="g2")
    configure_numeric_allocation(world, initial)
    initial.entity_attributes["character:hero"]["qualification"] = 999
    for label in (LABEL, "观察"):
        result = StateTransitionService.apply_with_outcome(
            world, initial, StateDelta(time_advance_minutes=0),
            initial.turn_index + 1, player_action=label)
        assert result.state == initial


@pytest.mark.parametrize("bad_key", ["aptitude", "credit"])
def test_numeric_transition_corruption_cannot_reset_into_qualification(bad_key):
    world, initial, _ = prepare()
    configure(world, goal="g2")
    configure_numeric_allocation(world, initial)
    rule = world.world_bible.mechanics["actions"]["qualify"]
    rule.update(minutes=3, costs=[{"attribute": "credit", "op": "add", "value": -1}])
    initial.entity_attributes["character:hero"]["credit"] = 1
    initial.entity_attributes["character:hero"][bad_key] = 999
    for label in ("观察", "资格审核"):
        delta = StateDelta(time_advance_minutes=99, rule_actions=(
            [{"action_id": "qualify", "summary": label}] if label == "资格审核" else []))
        result = StateTransitionService.apply_with_outcome(
            world, initial, delta, initial.turn_index + 1, player_action=label)
        assert result.status == "rejected"
        assert result.state == initial
        assert not result.receipts
        initial = result.state


@pytest.mark.parametrize("difficulty,credit,elapsed,qualified,remaining", [
    (72, 1, 3, 1, 0),
    (73, 1, 3, 0, 0),
    (72, 0, 0, 0, 0),
])
def test_numeric_transition_owns_interval_and_lawful_failure_cost(
        difficulty, credit, elapsed, qualified, remaining):
    world, initial, _ = prepare()
    configure(world, goal="g2")
    configure_numeric_allocation(world, initial)
    rule = world.world_bible.mechanics["actions"]["qualify"]
    rule["objective_check"]["difficulty"] = difficulty
    rule.update(minutes=3, costs=[{"attribute": "credit", "op": "add", "value": -1}])
    initial.entity_attributes["character:hero"]["credit"] = credit
    delta = StateDelta(time_advance_minutes=99, rule_actions=[
        {"action_id": "qualify", "summary": "资格审核"}])
    result = StateTransitionService.apply_with_outcome(
        world, initial, delta, initial.turn_index + 1, player_action="资格审核")
    state = result.state
    assert result.status == "accepted"
    assert (state.day_index - initial.day_index) * 1440 + state.minute_of_day - initial.minute_of_day == elapsed
    assert state.entity_attributes["character:hero"]["qualification"] == qualified
    assert state.entity_attributes["character:hero"]["credit"] == remaining
    assert any(e.id == f"turn-{initial.turn_index + 1}-rule-qualify" for e in state.events) == bool(elapsed)
