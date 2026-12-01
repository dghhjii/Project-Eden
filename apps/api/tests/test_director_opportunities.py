"""Actual E04-A/E08 local decision + minimal E05/E06 opportunity settlement.

Synthetic worlds, existing offline fake model fixtures, temporary SQLite only.
"""
from dataclasses import replace
import json

import pytest

from app import main as main_module
from app.domain.entities import ComponentInstance, EntityDefinition, EntityRef
from app.repositories.sessions import get_session
from app.schemas import StateDelta, WorldEventRecord, WorldState
from app.services import story_director
from app.services.completion_port import ModelResult
from app.services.actor_evidence import actor_known_events
from app.services.decision_router import ActionRoute
from app.services.director_opportunities import select_opportunity
from app.services.narrative_consistency import newly_accepted_event_ids
from app.services.opportunity_rules import CONFIG, STATE, claim_available
from app.services.state_transition import StateTransitionService, migrate_world_state
from app.services.story_patterns import detect_story_patterns
from test_f6_exit_matrix import NEUTRAL, seed, ok
from test_local_npc_behavior import offline
from test_story_patterns import FakePrimary, prepare as prepare_exchange, settle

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


def both(offline, world, snapshot, sid, action, request_id):
    ep = ok(offline.post("/api/game/turn", json={"world": world.model_dump(mode="json"),
                    "world_state": snapshot, "player_action": action}))
    saved = ok(offline.post(f"/api/sessions/{sid}/turns", json={
        "player_action": action, "request_id": request_id,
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
    result = both(offline, world, initial.model_dump(mode="json"), sid, "观察", "director-1")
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
        "player_action": "观察", "request_id": "director-1",
    })
    assert repeated.status_code == 409
    assert get_session(sid)["world_state"].model_dump(mode="json") == snapshot
    assert fake.calls == [initial.turn_index, initial.turn_index] and calls == [rev, rev]


def test_open_claim_and_retry_actual_apis(offline, monkeypatch):
    world, initial, payload = prepare()
    configure(world, goal="g2")
    fake, calls = configure_api(monkeypatch, payload)
    sid = seed(world, initial)
    opened = both(offline, world, initial.model_dump(mode="json"), sid, "观察", "open")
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
        "player_action": "观察", "request_id": "failed-opening",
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
    opened = both(offline, world, initial.model_dump(mode="json"), sid, "观察", "open")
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
