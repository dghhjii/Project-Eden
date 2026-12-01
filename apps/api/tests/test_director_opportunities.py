"""Actual E04-A/E08 local decision + minimal E05/E06 opportunity settlement.

Synthetic worlds, existing offline fake model fixtures, temporary SQLite only.
"""
import json

import pytest

from app import main as main_module
from app.domain.entities import ComponentInstance, EntityDefinition, EntityRef
from app.repositories.sessions import get_session
from app.schemas import StateDelta, WorldState
from app.services import story_director
from app.services.actor_evidence import actor_known_events
from app.services.decision_router import ActionRoute
from app.services.director_opportunities import select_opportunity
from app.services.narrative_consistency import newly_accepted_event_ids
from app.services.opportunity_rules import CONFIG, STATE, claim_available
from app.services.state_transition import StateTransitionService, migrate_world_state
from app.services.story_patterns import detect_story_patterns
from test_f6_exit_matrix import seed, ok
from test_local_npc_behavior import offline
from test_story_patterns import FakePrimary, prepare, settle

RULE = "opportunity_slot"
LABEL = "领取试行名额"
OPEN = "turn-5-opportunity-slot"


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
