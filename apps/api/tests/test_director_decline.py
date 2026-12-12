"""E05/E06 explicit player refusal; real F2/F3 and both API paths."""
import json

import pytest

from app import main as main_module
from app.repositories.sessions import get_session
from app.schemas import StateDelta, WorldState, WorldEventRecord
from app.services.completion_port import ModelResult
from app.services.opportunity_rules import (
    CONFIG, STATE, claim_available, decline_available, open_legal, config_for,
    read_record, is_decline_rule,
)
from app.services.state_transition import StateTransitionService, migrate_world_state
from app.services.actor_evidence import actor_known_events
from app.services.story_graph import build_story_graph
from app.services.story_threads import summarize_goal_threads
from test_director_obstruction import prepare, fake_api, BASE, MATCH, opened_ids
from test_director_opportunities import both, LABEL
from test_f6_exit_matrix import NEUTRAL, seed
from test_local_npc_behavior import offline

DECLINE = "decline_opportunity_slot"
REFUSE = "拒绝试行名额"
REFUSAL_CHOICE = "director-opportunity-decline-slot"


def configure_decline(world):
    world.world_bible.entities[-2].components[CONFIG].schema_version = 2
    world.world_bible.mechanics["actions"][DECLINE] = {
        "label": REFUSE, "success_percent": 100, "minutes": 0,
    }


def component(snapshot):
    return next(e["components"][STATE] for e in snapshot["entity_states"]
                if e["ref"] == {"kind": "opportunity", "id": BASE})


def choices(result):
    return {c["id"]: c["label"] for c in result["turn"]["choices"]
            if c["id"].startswith("director-opportunity-")}


def response(fake, monkeypatch, delta, *, fake_choice=False):
    async def complete(messages, **kwargs):
        rev = json.loads(messages[2]["content"].split("\n", 1)[1])["turn_index"]
        fake.calls.append(rev)
        turn = NEUTRAL.model_dump(mode="json")
        if fake_choice:
            turn["choices"].append({"id": REFUSAL_CHOICE, "label": REFUSE, "intent": "opportunity"})
        return ModelResult(content=json.dumps({"turn": turn, "state_delta": delta}),
                           model=fake.model, usage={"prompt_tokens": 20, "completion_tokens": 10})
    monkeypatch.setattr(fake, "complete", complete)


def open_slot(offline, monkeypatch, *, opt_in=True):
    world, initial, _ = prepare()
    if opt_in:
        configure_decline(world)
    fake, calls = fake_api(monkeypatch, {"time_advance_minutes": 0})
    sid = seed(world, initial)
    result = both(offline, world, initial.model_dump(mode="json"), sid,
                  "与米拉共同推进当前剧情任务", "open")
    snapshot = result["world_state"]
    assert opened_ids(snapshot) == [BASE]
    assert component(snapshot)["schema_version"] == 1
    assert component(snapshot)["data"]["claimed_turn"] is None
    assert choices(result) == ({"director-opportunity-slot": LABEL, REFUSAL_CHOICE: REFUSE}
                               if opt_in else {"director-opportunity-slot": LABEL})
    return world, initial, snapshot, sid, fake, calls


def test_explicit_decline_closes_slot_without_reward_or_same_turn_replacement(offline, monkeypatch):
    world, initial, snapshot, sid, fake, calls = open_slot(offline, monkeypatch)
    # Move beyond the existing opening cooldown while keeping the slot active.
    # Without the explicit same-revision refusal fence a second slot could open.
    response(fake, monkeypatch, {"time_advance_minutes": 60})
    waited = both(offline, world, snapshot, sid, "等待", "wait")
    before = waited["world_state"]
    assert opened_ids(before) == [BASE]
    assert choices(waited)[REFUSAL_CHOICE] == REFUSE
    assert before["minute_of_day"] == snapshot["minute_of_day"] + 60
    assert decline_available(world, WorldState.model_validate(before), BASE)
    declined = both(offline, world, before, sid, REFUSE, "decline")
    after = declined["world_state"]
    rev = before["turn_index"] + 1
    assert declined["model"] == "local-rule-engine"
    assert component(after)["schema_version"] == 2
    assert component(after)["data"] == {**component(before)["data"], "declined_turn": rev}
    assert component(after)["data"]["claimed_turn"] is None
    assert after["entity_attributes"] == before["entity_attributes"]
    assert (after["day_index"], after["minute_of_day"]) == (before["day_index"], before["minute_of_day"])
    assert opened_ids(after) == [BASE] and choices(declined) == {}
    event, = [e for e in after["events"] if e["id"] == f"turn-{rev}-rule-{DECLINE}"]
    declined_thread = next(row for row in summarize_goal_threads(
        build_story_graph(world, WorldState.model_validate(after)))
        if (BASE, "declined") in row.opportunity_states)
    assert "opportunity_declined_by_player" in declined_thread.branch_predicates
    assert any(item.kind == "opportunity_declined_by_player"
               and item.evidence_ids == (event["id"],) for item in declined_thread.milestones)
    assert event["event_type"] == "rule_action"
    assert event["actor_ref"] == {"kind": "character", "id": "hero"}
    assert event["participant_character_ids"] == event["known_by_character_ids"] == ["hero"]
    assert event["target_refs"] == event["caused_by_event_ids"] == []
    assert REFUSE in event["summary"] and REFUSE in declined["turn"]["narration"]
    restored, _ = migrate_world_state(world, after)
    assert restored.model_dump(mode="json") == after
    assert event["id"] not in {e.id for e in actor_known_events(restored, "mira")}
    assert not claim_available(world, restored, BASE) and not decline_available(world, restored, BASE)
    assert not open_legal(world, restored, MATCH)
    later = restored.model_copy(update={"turn_index": rev + 1}, deep=True)
    assert open_legal(world, later, MATCH)  # independent legality control
    assert fake.calls == [5, 5, 6, 6] and calls == [6, 6, 7, 7, 8, 8]
    assert offline.post(f"/api/sessions/{sid}/turns", json={
        "player_action": REFUSE, "request_id": "decline",
    }).status_code == 409
    assert get_session(sid)["world_state"].model_dump(mode="json") == after
    assert fake.calls == [5, 5, 6, 6] and calls == [6, 6, 7, 7, 8, 8]
    response(fake, monkeypatch, {"time_advance_minutes": 0}, fake_choice=True)
    # A later turn may open an independently legal different opportunity;
    # the declined one never reopens, and the old refusal label is stripped.
    next_turn = both(offline, world, after, sid, "我想与在场同伴谈谈近况", "later")
    assert opened_ids(next_turn["world_state"]) == [BASE, MATCH]
    assert REFUSAL_CHOICE not in choices(next_turn)
    assert component(next_turn["world_state"]) == component(after)
    for action, rid in [(REFUSE, "repeat"), (LABEL, "late-claim")]:
        snap = next_turn["world_state"]
        next_turn = both(offline, world, snap, sid, action, rid)
        assert component(next_turn["world_state"]) == component(after)
        assert next_turn["world_state"]["entity_attributes"] == before["entity_attributes"]
        assert not any(e["id"] == f"turn-{next_turn['world_state']['turn_index']}-rule-{DECLINE}"
                       for e in next_turn["world_state"]["events"])


@pytest.mark.parametrize("action", ["我想与在场同伴谈谈近况", "我不想" + REFUSE, LABEL + "吗"])
def test_model_cannot_close_active_slot_without_exact_player_label(offline, monkeypatch, action):
    world, initial, snapshot, sid, fake, calls = open_slot(offline, monkeypatch)
    response(fake, monkeypatch, {"time_advance_minutes": 0, "rule_actions": [
        {"action_id": DECLINE, "summary": REFUSE},
    ]}, fake_choice=True)
    result = both(offline, world, snapshot, sid, action, "forged")
    after = result["world_state"]
    assert component(after) == component(snapshot)
    assert after["entity_attributes"] == snapshot["entity_attributes"]
    assert choices(result)[REFUSAL_CHOICE] == REFUSE
    assert not any(e["id"] == f"turn-{after['turn_index']}-rule-{DECLINE}" for e in after["events"])
    assert fake.calls == [5, 5, 6, 6] and calls == [6, 6, 7, 7]


def test_observation_does_not_ask_model_to_close_an_active_slot(offline, monkeypatch):
    world, _, snapshot, sid, fake, calls=open_slot(offline,monkeypatch)
    before=get_session(sid)
    prior_calls=list(fake.calls),list(calls)
    result=both(offline,world,snapshot,sid,"观察","read-with-active-slot")
    assert result["execution_status"]=="read_only"
    assert result["world_state"]==snapshot
    assert get_session(sid)["world_state"]==before["world_state"]
    assert get_session(sid)["history"]==before["history"]
    assert (fake.calls,calls)==prior_calls


def test_failed_saved_decline_append_rolls_back(offline, monkeypatch):
    world, _, snapshot, sid, fake, calls = open_slot(offline, monkeypatch)
    before = get_session(sid)
    def reject(**kwargs):
        assert component(kwargs["world_state"].model_dump(mode="json"))["schema_version"] == 2
        return None
    monkeypatch.setattr(main_module, "append_turn", reject)
    assert offline.post(f"/api/sessions/{sid}/turns", json={
        "player_action": REFUSE, "request_id": "failed-decline",
    }).status_code == 409
    after = get_session(sid)
    for key in ("world_state", "runtime_metadata", "history", "turn_count"):
        assert after[key] == before[key]
    assert fake.calls == [5, 5] and calls == [6, 6, 7]


def test_v1_world_and_v1_open_record_are_unchanged(offline, monkeypatch):
    world, _, snapshot, sid, _, _ = open_slot(offline, monkeypatch, opt_in=False)
    # No new rule/choice or new component field in an old world.
    assert not is_decline_rule(world, DECLINE)
    assert not decline_available(world, WorldState.model_validate(snapshot), BASE)
    restored, _ = migrate_world_state(world, snapshot)
    assert restored.model_dump(mode="json") == snapshot
    claimed = both(offline, world, snapshot, sid, LABEL, "v1-claim")
    assert component(claimed["world_state"])["schema_version"] == 1
    assert component(claimed["world_state"])["data"]["claimed_turn"] == 7
    assert "declined_turn" not in component(claimed["world_state"])["data"]
    assert claimed["world_state"]["entity_attributes"]["character:hero"]["credit"] == 1


@pytest.mark.parametrize("case", ["expired", "wrong_location", "missing_open", "unopened", "bad_summary"])
def test_decline_hard_preconditions(offline, monkeypatch, case):
    world, _, snapshot, sid, fake, calls = open_slot(offline, monkeypatch)
    current = WorldState.model_validate(snapshot)
    if case == "expired":
        current.minute_of_day += 120
    elif case == "wrong_location":
        current.current_location_id = None
    elif case == "missing_open":
        current.events = [e for e in current.events if e.id != "turn-6-opportunity-slot"]
    elif case == "unopened":
        current.entity_states = []
    delta = StateDelta(time_advance_minutes=0, rule_actions=[
        {"action_id": DECLINE, "summary": "伪造叙事" if case == "bad_summary" else REFUSE},
    ])
    result = StateTransitionService.apply_with_outcome(
        world, current, delta, current.turn_index + 1, player_action=REFUSE,
    )
    assert result.state.entity_states == current.entity_states
    assert result.state.entity_attributes == current.entity_attributes
    assert not any(r.kind == "rule_action" for r in result.receipts)


def test_decline_available_without_claim_reward_and_retained_evidence(offline, monkeypatch):
    world, _, snapshot, sid, fake, calls = open_slot(offline, monkeypatch)
    current = WorldState.model_validate(snapshot)
    current.entity_attributes["character:hero"]["credit"] = 10
    assert not claim_available(world, current, BASE)
    assert decline_available(world, current, BASE)
    delta = StateDelta(time_advance_minutes=0, rule_actions=[{"action_id": DECLINE, "summary": REFUSE}])
    result = StateTransitionService.apply_with_outcome(world, current, delta, 7, player_action=REFUSE)
    closed = result.state
    assert component(closed.model_dump(mode="json"))["data"]["declined_turn"] == 7
    assert closed.entity_attributes == current.entity_attributes
    _, spec, _ = config_for(world, BASE)
    assert read_record(world, closed, BASE, spec).declined_turn == 7
    missing = closed.model_copy(deep=True)
    missing.events = [e for e in missing.events if e.id != f"turn-7-rule-{DECLINE}"]
    with pytest.raises(ValueError, match="missing decline"):
        read_record(world, missing, BASE, spec)
    for field, value in (
            ("minute_of_day", closed.minute_of_day + 1),
            ("known_by_character_ids", ["hero", "mira"]),
            ("source_action_id", None),
            ("event_type", "story_event")):
        forged = closed.model_copy(deep=True)
        event = next(e for e in forged.events if e.id == f"turn-7-rule-{DECLINE}")
        setattr(event, field, value)
        with pytest.raises(ValueError, match="contradictory decline"):
            read_record(world, forged, BASE, spec)
        assert not open_legal(world, forged, MATCH)
        assert not claim_available(world, forged, BASE)
    # Valid full retention preserves a terminal record without reconstructing
    # a receipt; missing recent evidence does not.
    pruned = closed.model_copy(deep=True)
    pruned.turn_index = 8
    pruned.events = [WorldEventRecord(id=f"new-{i}", turn_index=8, summary="test",
                    day_index=pruned.day_index, minute_of_day=pruned.minute_of_day)
                    for i in range(200)]
    assert read_record(world, pruned, BASE, spec).declined_turn == 7
    assert not decline_available(world, pruned, BASE) and not claim_available(world, pruned, BASE)
    altered = closed.model_copy(deep=True)
    altered.entity_states = current.entity_states
    with pytest.raises(ValueError, match="unbound decline"):
        read_record(world, altered, BASE, spec)


def test_opt_in_v2_slot_still_allows_original_v1_claim(offline, monkeypatch):
    world, _, snapshot, sid, fake, calls = open_slot(offline, monkeypatch)
    result = both(offline, world, snapshot, sid, LABEL, "claim-v2")
    assert component(result["world_state"])["schema_version"] == 1
    assert component(result["world_state"])["data"]["claimed_turn"] == 7
    assert result["world_state"]["entity_attributes"]["character:hero"]["credit"] == 1
    assert REFUSAL_CHOICE not in choices(result)
    denied = both(offline, world, result["world_state"], sid, REFUSE, "decline-claimed")
    assert component(denied["world_state"]) == component(result["world_state"])
    assert denied["world_state"]["entity_attributes"] == result["world_state"]["entity_attributes"]


def test_v1_same_named_rule_is_not_repurposed(offline, monkeypatch):
    world, initial, _ = prepare()
    # Existing ordinary rules may have this ID in a V1 world. They must
    # retain their original rule semantics, not become a refusal.
    world.world_bible.mechanics["actions"][DECLINE] = {
        "label": REFUSE, "success_percent": 100, "minutes": 0,
        "success_effects": [{"role": "actor", "attribute": "credit", "op": "add", "value": 1}],
    }
    assert not is_decline_rule(world, DECLINE)
    fake, calls = fake_api(monkeypatch, {"time_advance_minutes": 0})
    sid = seed(world, initial)
    opened = both(offline, world, initial.model_dump(mode="json"), sid, "我想与在场同伴谈谈近况", "open-v1")
    response(fake, monkeypatch, {"time_advance_minutes": 0, "rule_actions": [
        {"action_id": DECLINE, "summary": REFUSE},
    ]})
    result = both(offline, world, opened["world_state"], sid, REFUSE, "ordinary-rule")
    assert component(result["world_state"]) == component(opened["world_state"])
    assert result["world_state"]["entity_attributes"]["character:hero"]["credit"] == 1


@pytest.mark.parametrize("effect", ["reward", "time", "missing"])
def test_invalid_opt_in_decline_rule_fails_closed(offline, monkeypatch, effect):
    world, _, snapshot, _, _, _ = open_slot(offline, monkeypatch)
    if effect == "reward":
        world.world_bible.mechanics["actions"][DECLINE]["success_effects"] = [
            {"role": "actor", "attribute": "credit", "op": "add", "value": 1},
        ]
    elif effect == "time":
        world.world_bible.mechanics["actions"][DECLINE]["minutes"] = 5
    else:
        del world.world_bible.mechanics["actions"][DECLINE]
    current = WorldState.model_validate(snapshot)
    assert not decline_available(world, current, BASE)
    assert not open_legal(world, current, MATCH)
    delta = StateDelta(time_advance_minutes=0, rule_actions=[{"action_id": DECLINE, "summary": REFUSE}])
    result = StateTransitionService.apply_with_outcome(world, current, delta, 7, player_action=REFUSE)
    assert result.state.entity_states == current.entity_states
    assert result.state.entity_attributes == current.entity_attributes
    assert result.state.minute_of_day == current.minute_of_day
    assert not any(r.kind == "rule_action" for r in result.receipts)
