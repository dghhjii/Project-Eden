"""First NPL3 real consumer: reviewed recurring resource authority."""
from dataclasses import replace

import pytest

from app import main as main_module
from app.domain.entities import EntityDefinition, EntityRef, ComponentInstance, EntityProvenance
from app.schemas import CacheMetrics, RuleActionProposal, StateDelta, StoryTurn, WorldLocation, WorldState
from app.repositories.sessions import create_session, get_session
from app.services.state_engine import create_initial_world_state
from app.services.state_transition import StateTransitionService, migrate_world_state
from app.services import npl3_mechanism as m
from test_jev_simulation import make_world
from test_local_npc_behavior import offline  # noqa: F401

SCOPE = ("ephemeral", "ephemeral")
OPENING = StoryTurn(chapter="开始", narration="测试", speaker_name="主角", speaker_role="玩家", dialogue="继续")


def const(n):
    return {"op": "const", "value": n}


def case(kind="period", *, owner="hero", amount=None, authority="external_grant", **trigger):
    world = make_world()
    world.world_bible.locations = [WorldLocation(id="port", name="港口", description="测试地点")]
    world.world_bible.mechanics = {"version": 1, "attributes": {
        "money": {"label": "资金", "kind": "integer", "default": 20, "minimum": 0, "maximum": 100000},
        "skill": {"label": "技能", "kind": "integer", "default": 0, "minimum": 0, "maximum": 100}},
        "actions": {"train": {"label": "练习", "minutes": 15, "success_percent": 100,
                   "costs": [], "success_effects": [{"role": "actor", "attribute": "skill", "op": "add", "value": 1}]}}}
    if kind == "period":
        trigger = {"period_minutes": 1440, "phase_minute": 495, **trigger}
    elif kind == "event":
        trigger = {"event_type": "rule_action", **trigger}
    elif kind == "condition":
        trigger = {"condition": {"op": "gte", "args": [{"op": "attribute", "key": "skill"}, const(1)]}, **trigger}
    world.world_bible.entities = [EntityDefinition(ref=EntityRef(kind=m.KIND,id="bonus"),
        name="审核测试机制", provenance=EntityProvenance(note="合成审核测试"),
        components={m.CONFIG: ComponentInstance(type_id=m.CONFIG, data={
            "owner_id": owner, "attribute_id": "money", "authority": authority,
            "max_delta": 1000, "amount": amount or const(5),
            "trigger": {"kind": kind, **trigger}, "max_executions": 10})})]
    return world, create_initial_world_state(world)


def step(world, state, minutes=15, train=False):
    actions = [RuleActionProposal(action_id="train", summary="练习")] if train else []
    result = StateTransitionService.apply_with_outcome(world, state,
        StateDelta(time_advance_minutes=minutes, rule_actions=actions), state.turn_index+1,
        player_action="练习" if train else "观察")
    assert result.status == "accepted", result.warnings
    return result.state


def balance(state, owner="hero"):
    return state.entity_attributes["character:"+owner]["money"]


def test_recurring_period_real_balance_and_replay():
    world, before = case()
    end = step(world, before)
    proposal, = m.proposals_for(world, before, end)
    forged = replace(proposal, delta=100)
    unchanged, event = StateTransitionService.apply_npl3_occurrence(world, before, end, forged)
    assert unchanged == end and event is None
    after = m.apply_due(world, before, end)
    assert balance(after) == 25 and balance(end) == 20
    assert after.turn_index == end.turn_index and after.minute_of_day == end.minute_of_day
    assert m.apply_due(world, before, after) == after
    assert migrate_world_state(world, after.model_dump(mode="json"))[0] == after
    for minutes in (720, 720):
        end = step(world, after, minutes)
        after = m.apply_due(world, after, end)
    assert balance(after) == 30


@pytest.mark.parametrize("kind", ["event", "condition"])
def test_real_rule_receipt_or_edge_triggers(kind):
    world, before = case(kind)
    end = step(world, before, train=True)
    assert end.entity_attributes["character:hero"]["skill"] == 1
    after = m.apply_due(world, before, end)
    assert balance(after) == 25
    receipt = next(e for e in after.events if e.id.startswith("npl3-"))
    assert receipt.known_by_character_ids == ["hero"]
    if kind == "event":
        assert receipt.caused_by_event_ids
        assert next(e for e in after.events if e.id == receipt.caused_by_event_ids[0]).event_type == "rule_action"
    later = step(world, after)
    assert m.apply_due(world, after, later) == later


@pytest.mark.parametrize("amount", [
    {"op":"div","args":[const(1),const(0)]},
    {"op":"mul","args":[const(10**12),const(2)]},
    const(1001),
    const(-1),
])
def test_invalid_calculation_cannot_write(amount):
    world, before = case(amount=amount)
    end = step(world, before)
    assert m.apply_due(world, before, end) == end


def test_dynamic_member_query_is_authorized_and_reads_current_members():
    expr = {"op":"mul","args":[{"op":"member_count","key":"guild"},const(10)]}
    world, before = case(owner="mira", amount=expr)
    end = step(world, before)
    after = m.apply_due(world, before, end)
    assert balance(after, "mira") == 30
    # Unrelated player has no access to the organization's member count.
    world, before = case(owner="hero", amount=expr)
    end = step(world, before)
    assert m.apply_due(world, before, end) == end


def test_manual_pause_resume_and_debit():
    world, before = case("manual", authority="external_debit")
    paused, view = StateTransitionService.apply_npl3_command(world, before,"机制 bonus 暂停",scope=SCOPE)
    assert "暂停" in view and balance(paused) == 20
    denied, view = StateTransitionService.apply_npl3_command(world, paused,"机制 bonus 使用",scope=SCOPE)
    assert denied == paused and view is None
    resumed, view = StateTransitionService.apply_npl3_command(world, paused,"机制 bonus 恢复",scope=SCOPE)
    after, view = StateTransitionService.apply_npl3_command(world, resumed,"机制 bonus 使用",scope=SCOPE)
    assert balance(after) == 15 and "已结算 1 次" in view
    assert after.minute_of_day == before.minute_of_day
    assert migrate_world_state(world,after.model_dump(mode="json"))[0] == after


@pytest.mark.parametrize("saved", [False, True])
def test_actual_http_local_command_and_period(offline, monkeypatch, saved):
    world, state = case()
    async def story(*args, **kwargs):
        return OPENING, StateDelta(time_advance_minutes=15), "local-fallback", CacheMetrics()
    monkeypatch.setattr(main_module,"direct_story_turn",story)
    if saved:
        sid = create_session(world, OPENING)["session_id"]
        state = get_session(sid)["world_state"]
        endpoint = f"/api/sessions/{sid}/turns"
    else:
        endpoint = "/api/game/turn"
    def call(snapshot, action):
        body = {"player_action": action, "director_preference":"no_intervention"}
        if not saved:
            body.update(world=world.model_dump(mode="json"), world_state=snapshot.model_dump(mode="json"))
        response = offline.post(endpoint,json=body)
        assert response.status_code == 200,response.text
        return WorldState.model_validate(response.json()["world_state"]), response.json()
    after, result = call(state,"观察")
    assert balance(after) == 25
    assert "资金+5" in result["turn"]["narration"]
    view, result = call(after,"机制 bonus 查看")
    assert "已结算 1 次" in result["turn"]["narration"]
    assert balance(view) == 25 and view.model_usage_total_calls == 0
    if saved:
        assert get_session(sid)["world_state"] == view
