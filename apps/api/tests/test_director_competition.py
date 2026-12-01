"""Capacity-one player/NPC competition, actual API and existing daily dispatch."""
from dataclasses import replace

import pytest

from app import main as main_module
from app.domain.entities import EntityRef
from app.domain.psychology import PsychologyProfile
from app.repositories.sessions import get_session
from app.schemas import StateDelta, WorldState
from app.services.action_executor import ActionExecutor
from app.services.action_preconditions import build_action_validation_context, validate_action_preconditions
from app.services.local_opportunity_behavior import select_local_opportunity_claims, claim_request
from app.services.opportunity_rules import CONFIG, STATE, claim_available, config_for, read_record
from app.services.state_transition import StateTransitionService, SocialSimulationProposal, social_proposal_base_digest, migrate_world_state
from test_director_obstruction import fake_api
from test_director_decline import response, choices, component
from test_director_opportunities import both, configure, LABEL, RULE
from test_local_npc_behavior import fixture, at_boundary, offline
from test_f6_exit_matrix import seed

OPEN = "turn-5-opportunity-slot"
NPC = "turn-6-npc-opportunity-slot"


def setup(*, preference=90, version=3, credit=0):
    world, state = fixture()
    at_boundary(world, state)
    state.current_location_id = "port"
    state.explored_location_ids = ["port"]
    state.npc_plans = []
    state.tasks = []
    actor = world.world_bible.characters[1]
    actor.psychology = PsychologyProfile(values={"achievement": preference})
    configure(world, goal="g1", not_before=5, duration=120)
    if version == 3:
        config = world.world_bible.entities[-1].components[CONFIG]
        config.schema_version = 3
        config.data.update(capacity=1, npc_reward_attribute="credit", npc_reward_amount=2)
    state.entity_attributes = {"character:hero": {"credit": 0}, "character:mira": {"credit": credit}}
    return world, state


def open_slot(offline, monkeypatch, **kwargs):
    world, initial = setup(**kwargs)
    fake, calls = fake_api(monkeypatch, {"time_advance_minutes": 0})
    sid = seed(world, initial)
    result = both(offline, world, initial.model_dump(mode="json"), sid, "观察", "open")
    state = result["world_state"]
    assert component(state)["schema_version"] == 1
    assert choices(result) == {"director-opportunity-slot": LABEL}
    event, = [e for e in state["events"] if e["id"] == OPEN]
    assert event["known_by_character_ids"] == (["hero", "mira"] if kwargs.get("version", 3) == 3 else ["hero"])
    assert event["participant_character_ids"] == []
    assert state["minute_of_day"] == 1430
    return world, state, sid, fake, calls


def credit(state, actor):
    return state["entity_attributes"]["character:" + actor]["credit"]


@pytest.mark.parametrize("winner", ["player", "npc"])
def test_actual_capacity_one_competition_both_apis(offline, monkeypatch, winner):
    world, opened, sid, fake, calls = open_slot(offline, monkeypatch)
    if winner == "player":
        result = both(offline, world, opened, sid, LABEL, "player-first")
        assert component(result["world_state"])["data"]["claimed_turn"] == 6
        assert credit(result["world_state"], "hero") == 1
        assert credit(result["world_state"], "mira") == 0
        assert not choices(result)
        assert fake.calls == [4, 4]
        before = result["world_state"]
    else:
        before = opened
    response(fake, monkeypatch, {"time_advance_minutes": 15})
    result = both(offline, world, before, sid, "等待", "daily")
    state = result["world_state"]
    rev = 7 if winner == "player" else 6
    assert state["turn_index"] == rev
    assert (state["day_index"], state["minute_of_day"]) == (3, 5)
    assert state["last_jev_evaluation_turn"] == rev
    assert state["last_jev_evaluation_day"] == 3
    assert calls == ([5, 5, 6, 6, 7, 7] if winner == "player" else [5, 5, 6, 6])
    assert fake.calls == ([4, 4, 6, 6] if winner == "player" else [4, 4, 5, 5])
    assert not choices(result)
    if winner == "npc":
        assert component(state)["schema_version"] == 3
        assert component(state)["data"] == {**component(opened)["data"], "npc_claimed_turn": 6,
                                               "npc_character_id": "mira"}
        event, = [e for e in state["events"] if e["id"] == NPC]
        assert event["event_type"] == "npc_action"
        assert event["actor_ref"] == {"kind": "character", "id": "mira"}
        assert event["source_action_id"] == NPC
        assert event["target_refs"] == [{"kind": "opportunity", "id": "slot"}]
        assert event["participant_character_ids"] == ["mira"]
        assert event["known_by_character_ids"] == ["hero", "mira"]
        assert event["caused_by_event_ids"] == [OPEN]
        assert credit(state, "hero") == 0 and credit(state, "mira") == 2
    else:
        assert component(state) == component(before)
        assert not any("-npc-opportunity-" in e["id"] for e in state["events"])
        assert credit(state, "hero") == 1 and credit(state, "mira") == 0
    restored, _ = migrate_world_state(world, state)
    assert restored.model_dump(mode="json") == state
    assert not claim_available(world, restored, "slot")
    calls_before = list(calls)
    fake_before = list(fake.calls)
    assert offline.post(f"/api/sessions/{sid}/turns", json={
        "player_action": "等待", "request_id": "daily",
    }).status_code == 409
    assert get_session(sid)["world_state"].model_dump(mode="json") == state
    assert calls == calls_before and fake.calls == fake_before
    denied = both(offline, world, state, sid, LABEL, "late-player")
    assert component(denied["world_state"]) == component(state)
    assert denied["world_state"]["entity_attributes"] == state["entity_attributes"]
    assert not any(e["id"] == f"turn-{rev+1}-rule-{RULE}" for e in denied["world_state"]["events"])


@pytest.mark.parametrize("case", ["wait", "old", "reward_cap", "forged", "expired"])
def test_actual_nonclaim_or_forgery_controls(offline, monkeypatch, case):
    kwargs = {"preference": 10} if case in {"wait", "forged"} else {}
    if case == "old":
        kwargs["version"] = 1
    if case == "reward_cap":
        kwargs["credit"] = 9
    world, opened, sid, fake, calls = open_slot(offline, monkeypatch, **kwargs)
    delta = {"time_advance_minutes": 120 if case == "expired" else 15}
    if case == "forged":
        delta.update(
            rule_actions=[{"action_id": RULE, "summary": LABEL}],
            events=[{"id": "npc-opportunity-slot", "summary": "伪造领取",
                     "participant_character_ids": ["mira"], "importance": 4}],
            npc_opportunity_claims=[{"opportunity_id": "slot", "character_id": "mira"}],
        )
    response(fake, monkeypatch, delta)
    result = both(offline, world, opened, sid, "等待", "daily")
    state = result["world_state"]
    assert component(state) == component(opened)
    assert state["entity_attributes"] == opened["entity_attributes"]
    assert not any(e["id"] == NPC for e in state["events"])
    assert not any(e["id"] == f"turn-6-rule-{RULE}" for e in state["events"])
    assert state["last_jev_evaluation_turn"] == 6
    assert (state["day_index"], state["minute_of_day"]) == (3, 110 if case == "expired" else 5)
    assert bool(choices(result)) == (case != "expired")
    assert calls == [5, 5, 6, 6] and fake.calls == [4, 4, 5, 5]


def test_f2_f3_exact_actor_revision_and_social_receipt(offline, monkeypatch):
    world, opened, _, _, _ = open_slot(offline, monkeypatch)
    previous = WorldState.model_validate(opened)
    current = StateTransitionService.apply_with_outcome(
        world, previous, StateDelta(time_advance_minutes=15), 6, player_action="等待",
    ).state
    proposal, = select_local_opportunity_claims(world, current)
    request = claim_request(world, current, proposal)
    context = build_action_validation_context(world, current)
    checks = validate_action_preconditions(context, request, proposal)
    assert checks.is_valid, checks
    for invalid in (
        request.model_copy(update={"actor_ref": EntityRef(kind="character", id="hero")}),
        request.model_copy(update={"requested_by": "player"}),
        request.model_copy(update={"expected_turn_index": 5}),
        request.model_copy(update={"evidence_event_ids": []}),
    ):
        denied = validate_action_preconditions(context, invalid, proposal)
        assert not denied.is_valid
        assert ActionExecutor().execute(context, invalid, proposal, denied).status == "blocked"
    batch = SocialSimulationProposal(6, current.day_index, current.minute_of_day,
                                     social_proposal_base_digest(current), npc_opportunity_claims=(proposal,))
    wrong = proposal.model_copy(update={"target_refs": []})
    for bad in (replace(batch, npc_opportunity_claims=(wrong,)),
                replace(batch, npc_opportunity_claims=(proposal, proposal)),
                replace(batch, base_digest="0"*64)):
        result, _ = StateTransitionService.apply_social_proposal(world, current, bad, previous_state=previous)
        assert result.entity_states == current.entity_states and result.entity_attributes == current.entity_attributes
    no_dispatch, _ = StateTransitionService.apply_social_proposal(world, current, batch)
    assert no_dispatch.entity_states == current.entity_states
    result, _ = StateTransitionService.apply_social_proposal(world, current, batch, previous_state=previous)
    assert component(result.model_dump(mode="json"))["schema_version"] == 3
    assert current.entity_states == previous.entity_states
    replay, _ = StateTransitionService.apply_social_proposal(world, result, batch, previous_state=previous)
    assert replay == result
    for field, value in (("actor_ref", EntityRef(kind="character", id="hero")),
                         ("caused_by_event_ids", []), ("minute_of_day", 6),
                         ("known_by_character_ids", ["hero"])):
        corrupt = result.model_copy(deep=True)
        setattr(next(e for e in corrupt.events if e.id == NPC), field, value)
        with pytest.raises(ValueError, match="contradictory NPC claim"):
            read_record(world, corrupt, "slot", config_for(world, "slot")[1])
        assert not claim_available(world, corrupt, "slot")
    missing = result.model_copy(deep=True)
    missing.events = [e for e in missing.events if e.id != NPC]
    with pytest.raises(ValueError, match="missing NPC claim"):
        read_record(world, missing, "slot", config_for(world, "slot")[1])


def test_failed_saved_competitive_append_rolls_back(offline, monkeypatch):
    world, opened, sid, fake, calls = open_slot(offline, monkeypatch)
    response(fake, monkeypatch, {"time_advance_minutes": 15})
    before = get_session(sid)
    def reject(**kwargs):
        assert component(kwargs["world_state"].model_dump(mode="json"))["schema_version"] == 3
        return None
    monkeypatch.setattr(main_module, "append_turn", reject)
    assert offline.post(f"/api/sessions/{sid}/turns", json={
        "player_action": "等待", "request_id": "failed-claim",
    }).status_code == 409
    after = get_session(sid)
    for key in ("world_state", "runtime_metadata", "history", "turn_count"):
        assert after[key] == before[key]
    assert fake.calls == [4, 4, 5] and calls == [5, 5, 6]
