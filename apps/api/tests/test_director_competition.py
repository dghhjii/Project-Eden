"""Capacity-one player/NPC competition, actual API and existing daily dispatch."""
from dataclasses import replace

import pytest
from fastapi.testclient import TestClient

from app import main as main_module
from app.database import get_connection
from app.services import jev_simulation
from app.services.jev_port import JevResult
from app.services.runtime_policy import SOCIAL_LIMITS
from app.domain.entities import EntityRef
from app.domain.psychology import PsychologyProfile
from app.repositories.sessions import get_session
from app.schemas import StateDelta, WorldState, WorldEventRecord
from app.services.action_executor import ActionExecutor
from app.services.action_preconditions import build_action_validation_context, validate_action_preconditions
from app.services.local_opportunity_behavior import select_local_opportunity_claims, claim_request
from app.services.opportunity_rules import CONFIG, STATE, claim_available, config_for, read_record
from app.services.state_transition import StateTransitionService, SocialSimulationProposal, social_proposal_base_digest, migrate_world_state
from test_director_obstruction import fake_api
from test_director_decline import response, choices, component
from test_director_opportunities import both, configure, LABEL, RULE
from test_local_npc_behavior import fixture, at_boundary, offline
from test_f6_exit_matrix import seed, ok

OPEN = "turn-5-opportunity-slot"
NPC = "turn-6-npc-opportunity-slot"

# EDEN-ADR-URE2-001: the only permitted dual-entry state difference is the
# U06 saved-only progress checkpoint. Every other gameplay field must stay
# strictly equal, so this projection is deliberately exact and singular.
SAVED_ONLY_PROGRESS_FIELD = "ure_progress_checkpoints_json"


def gameplay_state_projection(state):
    return {key: value for key, value in state.items() if key != SAVED_ONLY_PROGRESS_FIELD}


def both_gameplay(offline, world, snapshot, sid, action, request_id):
    """Dual-entry check where only the U06 saved-only checkpoint may differ.

    The shared ``both`` helper keeps requiring complete WorldState equality;
    this variant exists only for the reviewed U06 joint-consumer case.
    """
    ep = ok(offline.post("/api/game/turn", json={"world": world.model_dump(mode="json"),
                    "world_state": snapshot, "player_action": action}))
    saved = ok(offline.post(f"/api/sessions/{sid}/turns", json={
        "player_action": action, "request_id": request_id,
    }))
    assert gameplay_state_projection(ep["world_state"]) == gameplay_state_projection(saved["world_state"])
    assert ep["turn"] == saved["turn"]
    # The persisted snapshot is always the authoritative saved result.
    assert get_session(sid)["world_state"].model_dump(mode="json") == saved["world_state"]
    return saved



def setup(*, preference=90, version=3, credit=0, keep_plans=False):
    world, state = fixture()
    at_boundary(world, state)
    state.current_location_id = "port"
    state.explored_location_ids = ["port"]
    if not keep_plans:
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
    result = both(offline, world, initial.model_dump(mode="json"), sid, "我想与在场同伴谈谈近况", "open")
    state = result["world_state"]
    assert component(state)["schema_version"] == 1
    assert choices(result) == {"director-opportunity-slot": LABEL}
    # The reconciled expected snapshot must retain the exact F3 director receipt.
    now = (state["day_index"] - 1) * 1440 + state["minute_of_day"]
    assert state["director_last_intervention_turn"] == state["turn_index"]
    assert state["director_last_intervention_minute"] == now
    assert state["director_cooldown_until_minute"] == now + 60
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
    if case == "expired":
        assert component(state)["schema_version"] == 5
        assert component(state)["data"] == {**component(opened)["data"], "expired_turn": 6,
            "crossed_from_minute": 2870, "crossed_to_minute": 2990, "player_declined_turn": None}
        assert any(e["id"] == "turn-6-expire-opportunity-slot" for e in state["events"])
    else:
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
    actual = main_module.append_turn
    def checked_append(**kwargs):
        assert component(kwargs["world_state"].model_dump(mode="json"))["schema_version"] == 3
        return actual(**kwargs)
    monkeypatch.setattr(main_module, "append_turn", checked_append)
    with get_connection() as db:
        db.execute("CREATE TRIGGER fail_competition BEFORE INSERT ON session_turns "
                   "BEGIN SELECT RAISE(ABORT, 'synthetic rollback'); END")
    client = TestClient(main_module.app, raise_server_exceptions=False)
    assert client.post(f"/api/sessions/{sid}/turns", json={
        "player_action": "等待", "request_id": "failed-claim",
    }).status_code == 500
    with get_connection() as db:
        db.execute("DROP TRIGGER fail_competition")
    after = get_session(sid)
    for key in ("world_state", "runtime_metadata", "history", "turn_count"):
        assert after[key] == before[key]
    assert fake.calls == [4, 4, 5] and calls == [5, 5, 6]


def test_existing_physical_action_precedes_competitive_claim(offline, monkeypatch):
    world, opened, sid, fake, calls = open_slot(offline, monkeypatch, keep_plans=True)
    response(fake, monkeypatch, {"time_advance_minutes": 15})
    result = both(offline, world, opened, sid, "等待", "daily")
    state = result["world_state"]
    assert component(state) == component(opened)
    assert credit(state, "mira") == 0 and choices(result)
    actions = [e for e in state["events"] if e["turn_index"] == 6 and e["event_type"] == "npc_action"]
    assert len(actions) == 1 and actions[0]["actor_ref"]["id"] == "mira"
    assert actions[0]["id"] != NPC
    assert calls == [5, 5, 6, 6]


@pytest.mark.parametrize("preference", [10, 90])
def test_fake_jev_cannot_choose_competition_actor_or_add_call(offline, monkeypatch, preference):
    world, opened, sid, fake, calls = open_slot(offline, monkeypatch, preference=preference)
    class FakeSocial:
        configured = True
        model = "fake-social-competition"
        def __init__(self):
            self.calls = []
        async def evaluate(self, payload, questions):
            self.calls.append(payload["turn_index"])
            assert questions
            assert all("npc.opportunity_claim" not in q["criteria"] for q in questions.values())
            answers = {key: {"type": "choice", "choice": "npc.opportunity_claim",
                             "confidence": .99} for key in questions}
            answers["forged-opportunity"] = {"type": "choice", "choice": "hero", "confidence": .99}
            return JevResult(answers=answers, model=self.model, usage={"input_tokens": 10, "output_tokens": 2})
    social = FakeSocial()
    monkeypatch.setattr(jev_simulation, "JevClient", lambda: social)
    response(fake, monkeypatch, {"time_advance_minutes": 15})
    result = both(offline, world, opened, sid, "等待", "daily-fake-social")
    state = result["world_state"]
    assert social.calls == [6, 6]
    assert calls == [5, 5, 6, 6]
    assert (state["day_index"], state["minute_of_day"]) == (3, 5)
    assert component(state)["schema_version"] == (3 if preference >= 60 else 1)
    assert credit(state, "mira") == (2 if preference >= 60 else 0)
    assert credit(state, "hero") == 0
    assert sum(e["id"] == NPC for e in state["events"]) == int(preference >= 60)


@pytest.mark.parametrize("case", ["wrong_location", "private", "future", "occupied", "action_cap", "wrong_day"])
def test_local_claim_is_ineligible_without_scope_and_action_capacity(offline, monkeypatch, case):
    world, opened, _, _, _ = open_slot(offline, monkeypatch)
    previous = WorldState.model_validate(opened)
    current = StateTransitionService.apply_with_outcome(
        world, previous, StateDelta(time_advance_minutes=15), 6, player_action="等待",
    ).state
    assert len(select_local_opportunity_claims(world, current)) == 1
    if case == "wrong_location":
        current.current_location_id = None
    elif case in {"private", "future"}:
        source = next(e for e in current.events if e.id == OPEN)
        if case == "private":
            source.known_by_character_ids = ["hero"]
        else:
            source.minute_of_day += 1
    elif case in {"occupied", "action_cap"}:
        for i in range(1 if case == "occupied" else SOCIAL_LIMITS.npc_actions):
            current.events.append(WorldEventRecord(
                id=f"other-action-{i}", turn_index=6, event_type="npc_action",
                actor_ref=EntityRef(kind="character", id="mira" if case == "occupied" else "worker"),
                summary="另一个已接受的行动", day_index=3, minute_of_day=5,
            ))
    else:
        current.last_jev_evaluation_day = current.day_index
    assert not select_local_opportunity_claims(world, current)


def test_numeric_player_eligibility_does_not_compel_npc_choice(offline, monkeypatch):
    from test_director_opportunities import configure_numeric_allocation
    world, initial = setup(preference=90)
    configure_numeric_allocation(world, initial, qualified=1)
    fake, calls = fake_api(monkeypatch, {"time_advance_minutes": 0})
    sid = seed(world, initial)
    opened = both(offline, world, initial.model_dump(mode="json"), sid, "我想与在场同伴谈谈近况", "numeric-open")
    assert choices(opened) == {"director-opportunity-slot": LABEL}
    response(fake, monkeypatch, {"time_advance_minutes": 15})
    result = both(offline, world, opened["world_state"], sid, "等待", "numeric-npc")
    state = result["world_state"]
    assert component(state)["schema_version"] == 3
    assert component(state)["data"]["npc_character_id"] == "mira"
    assert credit(state, "hero") == 0 and credit(state, "mira") == 2
    assert not claim_available(world, WorldState.model_validate(state), "slot")
    assert fake.calls == [4, 4, 5, 5]
    assert calls == [5, 5, 6, 6]


@pytest.mark.parametrize("preference", [10, 90])
def test_ure04_work_transition_allocation_joint_consumers(offline, monkeypatch, preference):
    from app.services.shared_opportunity_evidence import shared_claim_evidence
    from app.services.actor_evidence import actor_known_events
    from test_director_opportunities import configure_numeric_allocation
    from test_objective_resolution import check_config
    from test_objective_work import work_config

    world, initial = setup(preference=preference)
    configure_numeric_allocation(world, initial, qualified=0)
    config = world.world_bible.mechanics
    config["attributes"]["energy"] = {"label": "精力", "kind": "integer", "default": 1,
        "minimum": 0, "maximum": 10, "unit": "energy"}
    initial.entity_attributes["character:hero"]["energy"] = 1
    config["actions"]["practice"] = {
        "label": "资格练习", "minutes": 3,
        "objective_work": work_config(output_attribute="qualification", output_unit="qualification"),
        "objective_work_gate": check_config()}
    config["actions"]["withdraw"] = {
        "label": "撤销资格", "minutes": 15, "objective_check": check_config(),
        "success_effects": [{"attribute": "qualification", "op": "set", "value": 0}]}
    # The reused obstruction fake emits its constructor payload at input
    # revision 5, while this fixture starts at revision 4. Bind the actual
    # first invocation explicitly instead of silently sending an empty delta.
    fake, calls = fake_api(monkeypatch, {"time_advance_minutes": 0})
    response(fake, monkeypatch, {"time_advance_minutes": 99, "rule_actions": [
        {"action_id": "practice", "summary": "资格练习"}]})
    sid = seed(world, initial)
    worked = both_gameplay(offline, world, initial.model_dump(mode="json"), sid, "资格练习", "joint-work")
    opened = worked["world_state"]
    assert opened["minute_of_day"] == initial.minute_of_day + 1
    assert opened["entity_attributes"]["character:hero"]["energy"] == 0
    assert opened["entity_attributes"]["character:hero"]["qualification"] == 1
    work = next(e for e in opened["events"] if e["id"] == "turn-5-rule-practice")
    assert "URE Check-v1" in work["summary"] and "URE Work-v1" in work["summary"]
    assert choices(worked) == {"director-opportunity-slot": LABEL}
    assert component(opened)["data"]["claimed_turn"] is None
    response(fake, monkeypatch, {"time_advance_minutes": 15, "rule_actions": [
        {"action_id": "withdraw", "summary": "撤销资格"}]})
    withdrawn = both_gameplay(offline, world, opened, sid, "撤销资格", "joint-withdraw")
    state = withdrawn["world_state"]
    assert (state["day_index"], state["minute_of_day"]) == (3, 6)
    assert state["entity_attributes"]["character:hero"]["qualification"] == 0
    restored = WorldState.model_validate(state)
    assert not claim_available(world, restored, "slot")
    assert credit(state, "hero") == 0
    assert credit(state, "mira") == (2 if preference == 90 else 0)
    assert component(state)["schema_version"] == (3 if preference == 90 else 1)
    verified, claims = shared_claim_evidence(world, restored)
    assert OPEN in verified
    assert (NPC in verified) is (preference == 90)
    assert len(claims) == int(preference == 90)
    assert OPEN in {e.id for e in actor_known_events(restored, "mira")}
    assert not choices(withdrawn)
    assert fake.calls == [4, 4, 5, 5] and calls == [5, 5, 6, 6]
    assert offline.post(f"/api/sessions/{sid}/turns", json={
        "player_action": "撤销资格", "request_id": "joint-withdraw"}).status_code == 409
    assert get_session(sid)["world_state"].model_dump(mode="json") == state
