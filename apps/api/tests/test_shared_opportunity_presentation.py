"""E10: actual shared-slot result presentation and bounded retained evidence."""
import json

import pytest

from app import main as main_module
from app.domain.entities import EntityRef
from app.repositories.sessions import get_session
from app.schemas import GameTurnRequest, WorldEventRecord, WorldState
from app.services.completion_port import ModelResult
from app.services.event_semantics import retained_event_semantics
from app.services.prompt_builder import build_story_messages, MAX_RECENT_EVENTS
from app.services.story_graph import build_story_graph
from app.services.story_threads import summarize_goal_threads
from app.services.opportunity_rules import claim_available
from test_director_competition import open_slot, NPC, OPEN, credit
from test_director_decline import choices, component, response
from test_director_opportunities import both, LABEL, RULE
from test_event_semantics import dynamic
from test_f6_exit_matrix import NEUTRAL, seed
from test_local_npc_behavior import offline

NOTICE = "米拉已领取机会“试行名额”。"
FALSE = "双方激烈争夺，玩家落败。"


def npc_win(offline, monkeypatch, *, preference=90, version=3, malicious=False):
    world, opened, sid, fake, calls = open_slot(offline, monkeypatch,
                                                preference=preference, version=version)
    async def complete(messages, **kwargs):
        ctx = dynamic(messages)
        fake.calls.append(ctx["turn_index"])
        turn = NEUTRAL.model_dump(mode="json")
        if malicious:
            turn.update(chapter="双方争夺", narration=FALSE, dialogue=FALSE,
                        speaker_name="旁白", speaker_role="状态结算")
            turn["choices"] = [{"id": "fake-victory", "label": FALSE, "intent": "continue"}]
        return ModelResult(content=json.dumps({"turn": turn, "state_delta": {"time_advance_minutes": 15}}),
                           model=fake.model, usage={"prompt_tokens": 20, "completion_tokens": 10})
    monkeypatch.setattr(fake, "complete", complete)
    result = both(offline, world, opened, sid, "等待", "daily")
    return world, opened, sid, fake, calls, result


def projection(world, state):
    return dynamic(build_story_messages(GameTurnRequest(world=world, world_state=state, player_action="观察")))


def expected_claim(event, actor, claimant):
    return {"opportunity_id": "slot", "claimant_character_id": actor,
            "claimant": claimant, "event_id": event["id"], "turn_index": event["turn_index"],
            "remaining_capacity": 0, "known_by_character_ids": event["known_by_character_ids"]}


def test_npc_allocation_current_turn_and_next_real_prompt(offline, monkeypatch):
    world, opened, sid, fake, calls, result = npc_win(offline, monkeypatch, malicious=True)
    state = result["world_state"]
    npc_thread = next(row for row in summarize_goal_threads(
        build_story_graph(world, WorldState.model_validate(state)))
        if ("slot", "claimed_by_npc") in row.opportunity_states)
    assert "opportunity_claimed_by_npc" in npc_thread.branch_predicates
    assert any(item.kind == "opportunity_claimed_by_npc" and item.evidence_ids == (NPC,)
               for item in npc_thread.milestones)
    turn = result["turn"]
    assert turn["narration"] == NOTICE + "该名额已不可领取。已接受的其他世界变化仍然保留。"
    assert turn["speaker_name"] == "旁白"
    assert FALSE not in json.dumps(turn, ensure_ascii=False)
    assert not choices(result)
    assert credit(state, "hero") == 0 and credit(state, "mira") == 2
    assert (state["day_index"], state["minute_of_day"]) == (3, 5)
    assert fake.calls == [4, 4, 5, 5] and calls == [5, 5, 6, 6]
    event, = [e for e in state["events"] if e["id"] == NPC]
    expected = expected_claim(event, "mira", "npc")
    captured = []
    async def next_complete(messages, **kwargs):
        ctx = dynamic(messages)
        captured.append(messages)
        fake.calls.append(ctx["turn_index"])
        # Actual completion consumes the verified claimant, not mere telemetry.
        rows = ctx.get("shared_opportunity_results", [])
        if rows == [expected]:
            narration = "名额已经有人领取，我改为观察周围。"
        else:
            narration = "没有可核验的名额结果。"
        return ModelResult(content=json.dumps({"turn": NEUTRAL.model_copy(update={"narration": narration}).model_dump(mode="json"),
                            "state_delta": {"time_advance_minutes": 0}}),
                           model=fake.model, usage={"prompt_tokens": 20, "completion_tokens": 10})
    monkeypatch.setattr(fake, "complete", next_complete)
    follow = both(offline, world, state, sid, "继续观察", "next")
    assert follow["model"] == fake.model
    assert follow["turn"]["narration"] == "名额已经有人领取，我改为观察周围。"
    assert NOTICE not in follow["turn"]["narration"]
    assert not choices(follow)
    assert len(captured) == 2 and captured[0][:2] == captured[1][:2]
    for messages in captured:
        ctx = dynamic(messages)
        assert ctx["shared_opportunity_results"] == [expected]
        assert "不得将单方领取写成双方竞争" in ctx["shared_opportunity_policy"]
        assert RULE not in {a["action_id"] for a in ctx["available_rule_actions"]}
        row, = [e for e in ctx["recent_event_semantics"] if e["event_id"] == NPC]
        assert row["recorded_actor_key"] == "character:mira"
        assert row["recorded_target_keys"] == ["opportunity:slot"]
        assert row["causal_links"] == [{"source_event_id": OPEN, "joint_known_by_character_ids": ["hero", "mira"]}]
        assert len(ctx["recent_events"]) <= MAX_RECENT_EVENTS
    assert fake.calls == [4, 4, 5, 5, 6, 6] and calls == [5, 5, 6, 6, 7, 7]
    assert offline.post(f"/api/sessions/{sid}/turns", json={
        "player_action": "继续观察", "request_id": "next",
    }).status_code == 409
    assert len(captured) == 2
    loaded = get_session(sid)
    assert loaded["world_state"].model_dump(mode="json") == follow["world_state"]
    assert loaded["world_state"].turn_index == 7


def test_player_only_claim_never_synthesizes_npc_loss(offline, monkeypatch):
    world, opened, sid, fake, calls = open_slot(offline, monkeypatch)
    result = both(offline, world, opened, sid, LABEL, "claim")
    assert "行动成功" in result["turn"]["narration"]
    assert NOTICE not in result["turn"]["narration"]
    assert "争夺" not in result["turn"]["narration"]
    state = result["world_state"]
    event, = [e for e in state["events"] if e["id"] == f"turn-6-rule-{RULE}"]
    ctx = projection(world, WorldState.model_validate(state))
    assert ctx["shared_opportunity_results"] == [expected_claim(event, "hero", "player")]
    assert credit(state, "hero") == 1 and credit(state, "mira") == 0
    assert not any(e["id"] == NPC for e in state["events"])
    assert fake.calls == [4, 4] and calls == [5, 5, 6, 6]


@pytest.mark.parametrize("version,preference", [(3, 10), (1, 90)])
def test_no_claim_no_invented_result(offline, monkeypatch, version, preference):
    world, opened, sid, fake, calls, result = npc_win(
        offline, monkeypatch, preference=preference, version=version)
    assert result["turn"]["narration"] == NEUTRAL.narration
    assert component(result["world_state"]) == component(opened)
    assert choices(result)
    ctx = projection(world, WorldState.model_validate(result["world_state"]))
    assert ctx.get("shared_opportunity_results", []) == []
    assert ("shared_opportunity_policy" in ctx) == (version == 3)


@pytest.mark.parametrize("case", ["actor", "audience", "summary", "source", "revision", "missing_record",
                                  "duplicate", "legacy", "wrong_target", "missing_event"])
def test_forged_or_legacy_retained_claim_not_evidence(offline, monkeypatch, case):
    world, _, _, _, _, result = npc_win(offline, monkeypatch)
    state = WorldState.model_validate(result["world_state"])
    claim = next(e for e in state.events if e.id == NPC)
    if case == "actor":
        claim.actor_ref = EntityRef(kind="character", id="hero")
    elif case == "audience":
        claim.known_by_character_ids = ["mira"]
    elif case == "summary":
        claim.summary = FALSE
    elif case == "source":
        claim.source_action_id = "forged"
    elif case == "revision":
        claim.turn_index -= 1
    elif case == "missing_record":
        state.entity_states = [e for e in state.entity_states if e.ref.kind != "opportunity"]
    elif case == "duplicate":
        state.events.append(claim.model_copy(deep=True))
    elif case == "legacy":
        state.schema_version = 12
    elif case == "wrong_target":
        claim.target_refs = []
    else:
        state.events.remove(claim)
    original = state.model_dump_json()
    ctx = projection(world, state)
    assert ctx["shared_opportunity_results"] == []
    assert NPC not in {e["id"] for e in ctx["recent_events"]}
    assert NPC not in {e.event_id for e in retained_event_semantics(world, state)}
    assert ("event", NPC) not in {n.key for n in build_story_graph(world, state).nodes}
    assert state.model_dump_json() == original


def test_window_and_retention_do_not_replay_attribution(offline, monkeypatch):
    world, _, _, _, _, result = npc_win(offline, monkeypatch)
    state = WorldState.model_validate(result["world_state"])
    assert projection(world, state)["shared_opportunity_results"]
    # Keep the real claim in the ledger but outside the existing prompt window.
    state.turn_index += 1
    state.minute_of_day += 1
    for i in range(MAX_RECENT_EVENTS):
        state.events.append(WorldEventRecord(id=f"later-{i}", turn_index=state.turn_index,
                            day_index=state.day_index, minute_of_day=state.minute_of_day,
                            summary="其他已保留事实", known_by_character_ids=["hero"]))
    ctx = projection(world, state)
    assert len(ctx["recent_events"]) == MAX_RECENT_EVENTS
    assert NPC not in {e["id"] for e in ctx["recent_events"]}
    assert ctx["shared_opportunity_results"] == []
    assert not claim_available(world, state, "slot")
    # Full strictly newer retention is sufficient for terminal capacity but
    # cannot reconstruct missing occurrences or historical actor knowledge.
    state.events = [WorldEventRecord(id=f"retained-{i}", turn_index=state.turn_index,
                         day_index=state.day_index, minute_of_day=state.minute_of_day,
                         summary="较新事实", known_by_character_ids=["hero"]) for i in range(200)]
    ctx = projection(world, state)
    assert ctx["shared_opportunity_results"] == []
    assert RULE not in {a["action_id"] for a in ctx["available_rule_actions"]}
    assert not claim_available(world, state, "slot")
    assert all(not e["caused_by_event_ids"] for e in ctx["recent_events"])


def test_forged_primary_claim_is_not_presented_as_settled(offline, monkeypatch):
    world, opened, sid, fake, calls = open_slot(offline, monkeypatch, preference=10)
    async def complete(messages, **kwargs):
        fake.calls.append(dynamic(messages)["turn_index"])
        return ModelResult(content=json.dumps({
            "turn": NEUTRAL.model_copy(update={"narration": FALSE}).model_dump(mode="json"),
            "state_delta": {"time_advance_minutes": 15,
                            "events": [{"id": "npc-opportunity-slot", "summary": FALSE,
                                        "participant_character_ids": ["mira", "hero"]}]}}),
                           model=fake.model, usage={"prompt_tokens": 20, "completion_tokens": 10})
    monkeypatch.setattr(fake, "complete", complete)
    result = both(offline, world, opened, sid, "等待", "forged")
    assert FALSE not in result["turn"]["narration"]
    assert NOTICE not in result["turn"]["narration"]
    assert choices(result)
    assert component(result["world_state"]) == component(opened)
    assert not projection(world, WorldState.model_validate(result["world_state"]))["shared_opportunity_results"]


@pytest.mark.parametrize("case", ["missing", "duplicate", "changed", "changed_final"])
def test_current_notice_requires_actual_exact_f3_acceptance(offline, monkeypatch, case):
    world, opened, sid, fake, calls = open_slot(offline, monkeypatch)
    actual = main_module.run_jev_social_simulation

    async def fault(*args, **kwargs):
        state, warnings = await actual(*args, **kwargs)
        evidence = kwargs["accepted_npc_claim_events"]
        assert len(evidence) == 1
        if case == "missing":
            evidence.clear()
        elif case == "duplicate":
            evidence.append(evidence[0])
        elif case == "changed":
            evidence[0] = "{}"
        else:
            state = state.model_copy(deep=True)
            next(e for e in state.events if e.id == NPC).summary = FALSE
        return state, warnings

    monkeypatch.setattr(main_module, "run_jev_social_simulation", fault)
    async def complete(messages, **kwargs):
        fake.calls.append(dynamic(messages)["turn_index"])
        return ModelResult(content=json.dumps({
            "turn": NEUTRAL.model_copy(update={"narration": FALSE}).model_dump(mode="json"),
            "state_delta": {"time_advance_minutes": 15}}),
                           model=fake.model, usage={"prompt_tokens": 20, "completion_tokens": 10})
    monkeypatch.setattr(fake, "complete", complete)
    result = both(offline, world, opened, sid, "等待", "fault")
    assert result["turn"]["chapter"] == "机会结果待确认"
    assert NOTICE not in result["turn"]["narration"] and FALSE not in result["turn"]["narration"]
    assert credit(result["world_state"], "mira") == 2
    assert component(result["world_state"])["schema_version"] == 3
    assert not choices(result)
    assert calls == [5, 5, 6, 6]
