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


def step(world, state, minutes=15, train=False, with_receipts=False):
    actions = [RuleActionProposal(action_id="train", summary="练习")] if train else []
    result = StateTransitionService.apply_with_outcome(world, state,
        StateDelta(time_advance_minutes=minutes, rule_actions=actions), state.turn_index+1,
        player_action="练习" if train else "观察")
    assert result.status == "accepted", result.warnings
    return (result.state, result.receipts) if with_receipts else result.state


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
    end, receipts = step(world, before, train=True, with_receipts=True)
    assert end.entity_attributes["character:hero"]["skill"] == 1
    if kind == "event":
        assert m.apply_due(world, before, end) == end
    after = m.apply_due(world, before, end, receipts=receipts)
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


@pytest.mark.parametrize("saved", [False, True])
def test_dynamic_create_edit_retire_and_restore(offline, saved):
    world, state = case()
    # No pre-authored mechanism: player creates actual live entity.
    world.world_bible.entities = []
    if saved:
        sid = create_session(world, OPENING)["session_id"]
        state = get_session(sid)["world_state"]
        endpoint = f"/api/sessions/{sid}/turns"
    else:
        endpoint = "/api/game/turn"
    def call(snapshot, action, status=200):
        body = {"player_action": action, "director_preference": "no_intervention"}
        if not saved:
            body.update(world=world.model_dump(mode="json"), world_state=snapshot.model_dump(mode="json"))
        response = offline.post(endpoint, json=body)
        if status != 200:
            assert response.status_code != 200, response.text
            return snapshot
        assert response.status_code == 200, response.text
        return WorldState.model_validate(response.json()["world_state"])
    state = call(state, "机制 创建 custom money +7 主动")
    assert balance(state) == 20
    assert m.runtime_definitions(world, state)[0].ref.id == "live-custom"
    state = call(state, "机制 live-custom 使用")
    assert balance(state) == 27
    state = call(state, "机制 修改 custom money +3 主动")
    state = call(state, "机制 live-custom 使用")
    assert balance(state) == 30
    entity, spec, _, fingerprint = m.configs(world, state)["live-custom"]
    assert m.cursor_for(state, entity, fingerprint).count == 2
    assert m.runtime_definitions(world, state)[0].tags == ["runtime-v2"]
    state = call(state, "机制 live-custom 删除")
    assert m.cursor_for(state, entity, fingerprint).retired
    call(state, "机制 live-custom 恢复", 400)
    call(state, "机制 创建 custom money +7 主动", 400)
    if saved:
        assert get_session(sid)["world_state"] == state
    assert migrate_world_state(world, state.model_dump(mode="json"))[0] == state


def test_fixed_period_batch_is_bounded_and_no_duplicate():
    world, before = case(period_minutes=2, phase_minute=0, catch_up=True, amount=const(3))
    world.world_bible.entities[0].components[m.CONFIG].data["max_executions"] = 20
    end = step(world, before, 20)
    after = m.apply_due(world, before, end)
    assert balance(after) == 44  # ten crossed boundaries, eight settled, two pending
    entity, _, _, fp = m.configs(world)["bonus"]
    assert m.cursor_for(after, entity, fp).count == 8
    assert m.apply_due(world, before, after) == after
    next_end = step(world, after, 2)
    after2 = m.apply_due(world, after, next_end)
    assert balance(after2) == 53  # two pending plus one new boundary
    assert m.cursor_for(after2, entity, fp).count == 11
    assert m.apply_due(world, after, after2) == after2


def test_event_filter_requires_exact_accepted_rule_receipt():
    world, before = case("event", event_rule_id="train", event_outcome="success")
    end, receipts = step(world, before, train=True, with_receipts=True)
    assert m.apply_due(world, before, end) == end
    forged = end.model_copy(deep=True)
    for event in forged.events:
        if event.event_type == "rule_action":
            event.summary += "伪造"
    assert m.apply_due(world, before, forged, receipts=receipts) == forged
    assert balance(m.apply_due(world, before, end, receipts=receipts)) == 25


def test_explicit_read_grants_and_current_office_required_for_aggregate():
    from test_oae_operations import case as organization_case
    world, before = organization_case()
    world.world_bible.mechanics.update({"version": 1, "attributes": {
        "money": {"label":"资金","kind":"integer","default":20,"minimum":0,"maximum":100000}}, "actions": {}})
    for person in world.world_bible.characters:
        before.entity_attributes["character:"+person.id] = {"money":20}
    for faction in world.world_bible.factions:
        before.entity_attributes["faction:"+faction.id] = {"money":20}
    template, _ = case(owner="mira")
    world.world_bible.entities = template.world_bible.entities
    raw = world.world_bible.entities[0].components[m.CONFIG].data
    raw["amount"] = {"op":"member_stat","scope":"guild","key":"money","aggregate":"sum"}
    raw["member_reads"] = ["money"]
    # The canonical organization snapshot in this fixture has three members.
    expr = m.configs(world)["bonus"][1].amount
    assert m.evaluate(expr, world, before, "mira") == 60
    with pytest.raises(ValueError):
        m.evaluate(expr, world, before, "worker")
    world.world_bible.entities[0].components[m.CONFIG].data["member_reads"] = []
    with pytest.raises(ValueError):
        m.configs(world)


def test_pause_discards_period_backlog_and_resume_is_prospective():
    world, before = case(period_minutes=2, phase_minute=0, catch_up=True, amount=const(3))
    end = step(world, before, 20)
    after = m.apply_due(world, before, end)
    paused, _ = StateTransitionService.apply_npl3_command(world, after, "机制 bonus 暂停", scope=SCOPE)
    assert paused is not after
    elapsed = step(world, paused, 20)
    assert m.apply_due(world, paused, elapsed) == elapsed
    resumed, _ = StateTransitionService.apply_npl3_command(world, elapsed, "机制 bonus 恢复", scope=SCOPE)
    next_end = step(world, resumed, 2)
    assert balance(m.apply_due(world, resumed, next_end)) == 47


def test_period_backlog_respects_total_execution_cap():
    world, before = case(period_minutes=2, phase_minute=0, catch_up=True, amount=const(3))
    after = m.apply_due(world, before, step(world, before, 20))
    after2 = m.apply_due(world, after, step(world, after, 2))
    assert balance(after2) == 50  # fixture cap: ten executions, not eleven
    entity, _, _, fp = m.configs(world)["bonus"]
    assert m.cursor_for(after2, entity, fp).count == 10
    end = step(world, after2, 20)
    assert m.apply_due(world, after2, end) == end
