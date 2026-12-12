"""First NPL3 real consumer: reviewed recurring resource authority."""
from dataclasses import replace
import json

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
    observed, response=call(state,"观察")
    assert observed==state and response["execution_status"]=="read_only"
    after, result = call(state,"等待15分钟")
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


def configuration(key, spec, action="create"):
    return "机制 配置 " + json.dumps({"action":action, "key":key, "spec":spec}, ensure_ascii=False)


def base_spec(**updates):
    spec = {"owner_id":"hero", "attribute_id":"money", "authority":"external_grant",
            "max_delta":100, "amount":const(5), "trigger":{"kind":"manual"}, "max_executions":10}
    spec.update(updates)
    return spec


@pytest.mark.parametrize("saved", [False, True])
def test_structured_runtime_config_actual_api_event_delta_and_copy(offline, saved, monkeypatch):
    world, state = case()
    world.world_bible.entities = []
    # Existing accepted rule actually debits money and raises skill.
    world.world_bible.mechanics["actions"]["train"]["costs"] = [
        {"role":"actor","attribute":"money","op":"add","value":-4}]
    async def story(*args, **kwargs):
        return OPENING, StateDelta(time_advance_minutes=15,
            rule_actions=[RuleActionProposal(action_id="train", summary="练习")]), "local-fallback", CacheMetrics()
    monkeypatch.setattr(main_module, "direct_story_turn", story)
    if saved:
        sid = create_session(world, OPENING)["session_id"]
        endpoint = f"/api/sessions/{sid}/turns"
        state = get_session(sid)["world_state"]
    else:
        endpoint = "/api/game/turn"
    def call(snapshot, action, *, expected=200, request_id=None):
        body = {"player_action":action,"director_preference":"no_intervention"}
        if saved and request_id is not None:
            body["request_id"] = request_id
        if not saved:
            body.update(world=world.model_dump(mode="json"),world_state=snapshot.model_dump(mode="json"))
        response = offline.post(endpoint,json=body)
        if expected != 200:
            assert response.status_code != 200, response.text
            return snapshot
        assert response.status_code == 200,response.text
        return WorldState.model_validate(response.json()["world_state"])
    spec = base_spec(amount={"op":"abs","args":[{"op":"event_delta","key":"money"}]},
        trigger={"kind":"event","event_type":"rule_action","event_rule_id":"train","event_outcome":"success"})
    cmd = configuration("refund",spec)
    assert len(cmd) > 180
    state = call(state, cmd, request_id="cfg-refund")
    assert balance(state) == 20
    if saved:
        call(state, cmd, expected=409, request_id="cfg-refund")
    state = call(state, "练习")
    assert balance(state) == 20  # accepted debit 4 and refund 4, not a fabricated balance
    assert state.entity_attributes["character:hero"]["skill"] == 1
    entity, _, _, fp = m.configs(world, state)["live-refund"]
    assert m.cursor_for(state,entity,fp).count == 1
    state = call(state, "机制 live-refund 复制 second")
    other, _, _, fp2 = m.configs(world,state)["live-second"]
    assert m.cursor_for(state,other,fp2).count == 0
    assert m.cursor_for(state,entity,fp).count == 1
    invalid = configuration("foreign",base_spec(owner_id="mira"))
    call(state,invalid,expected=409)
    call(state,"机制 配置 {broken",expected=409)
    if saved:
        assert get_session(sid)["world_state"] == state
    assert migrate_world_state(world,state.model_dump(mode="json"))[0] == state


def test_delayed_runtime_effect_once_and_expiry():
    world, before = case()
    world.world_bible.entities = []
    spec = base_spec(trigger={"kind":"delay","delay_minutes":15},lifetime_minutes=40)
    state, view = StateTransitionService.apply_npl3_command(world,before,configuration("delayed",spec),scope=SCOPE)
    assert view is not None and balance(state) == 20
    first = step(world,state,5)
    assert m.apply_due(world,state,first) == first
    end = step(world,first,10)
    after = m.apply_due(world,first,end)
    assert balance(after) == 25
    later = step(world,after,30)
    assert m.apply_due(world,after,later) == later
    view_state, view = StateTransitionService.apply_npl3_command(world,later,"机制 live-delayed 查看",scope=SCOPE)
    assert "已过期" in view and balance(view_state) == 25
    denied, view = StateTransitionService.apply_npl3_command(world,later,configuration("delayed",base_spec(),action="edit"),scope=SCOPE)
    assert denied == later and view is None


def test_story_acquisition_requires_known_actual_accepted_event():
    from app.schemas import WorldEventProposal
    world, before = case("manual")
    raw = world.world_bible.entities[0].components[m.CONFIG].data
    raw["acquire_event_id"] = "turn-1-unlock"
    denied, view = StateTransitionService.apply_npl3_command(world,before,"机制 bonus 领取",scope=SCOPE)
    assert denied == before and view is None
    # F3 accepts the event from the ordinary turn, not a mechanism flag.
    result = StateTransitionService.apply_with_outcome(world,before,
        StateDelta(time_advance_minutes=15,events=[WorldEventProposal(
            id="unlock",summary="玩家取得机制奖励",location_id="port",known_by_character_ids=["hero"])]),
        1,player_action="观察")
    assert result.status == "accepted"
    assert any(e.id == "turn-1-unlock" and "hero" in e.known_by_character_ids for e in result.state.events)
    after, view = StateTransitionService.apply_npl3_command(world,result.state,"机制 bonus 领取",scope=SCOPE)
    assert view is not None
    assert any(e.id.startswith("npl3-acquire-") for e in after.events)
    denied, view = StateTransitionService.apply_npl3_command(world,after,"机制 bonus 领取",scope=SCOPE)
    assert denied == after and view is None
    final, view = StateTransitionService.apply_npl3_command(world,after,"机制 bonus 使用",scope=SCOPE)
    assert balance(final) == 25 and migrate_world_state(world,final.model_dump(mode="json"))[0] == final


@pytest.mark.parametrize("refuse", [False,True])
def test_transfer_only_by_independent_recipient_and_real_future_account(refuse):
    from app.schemas import NPCScheduleEntry, NPCRelationshipRecord
    world, before = case()
    world.world_bible.entities[0].components[m.CONFIG].data["transferable"] = True
    world.world_bible.characters[1].daily_schedule = [NPCScheduleEntry(id="duty",start_minute=0,end_minute=1440,
        location_id="port",activity="工作")]
    before = create_initial_world_state(world)
    if refuse:
        before.npc_relationships = [NPCRelationshipRecord(source_character_id="mira",
            target_character_id="hero",trust=-100,tension=100)]
    transferred, view = StateTransitionService.apply_npl3_command(world,before,"机制 bonus 赠予 mira",scope=SCOPE)
    if refuse:
        assert transferred == before and view is None
        return
    assert view is not None and balance(transferred)==balance(transferred,"mira")==20
    end = step(world,transferred)
    after = m.apply_due(world,transferred,end)
    assert balance(after)==20 and balance(after,"mira")==25
    assert not m.notices(world,after)
    denied, view = StateTransitionService.apply_npl3_command(world,after,"机制 bonus 暂停",scope=SCOPE)
    assert denied==after and view is None
    assert migrate_world_state(world,after.model_dump(mode="json"))[0]==after


def test_first_blocked_period_is_observed_and_recovered_without_double_payment():
    world, before = case(period_minutes=2,phase_minute=0,catch_up=True,amount=const(3),authority="external_debit")
    world.world_bible.mechanics["actions"]["train"]["minutes"] = 2
    world.world_bible.mechanics["actions"]["train"]["success_effects"] = [
        {"role":"actor","attribute":"money","op":"add","value":30}]
    before = create_initial_world_state(world)
    before.entity_attributes["character:hero"]["money"] = 0
    end = step(world,before,10)
    blocked = m.apply_due(world,before,end)
    assert balance(blocked)==0
    entity,_,_,fp=m.configs(world)["bonus"]
    assert m.cursor_for(blocked,entity,fp).period_observed
    # An actual accepted F3 rule provides the balance in the next turn.
    funded = step(world,blocked,2,train=True)
    assert balance(funded) == 30
    after=m.apply_due(world,blocked,funded)
    assert balance(after)==12 and m.cursor_for(after,entity,fp).count==6


def test_unit_mismatch_and_private_filter_fail_closed():
    world, state = case()
    world.world_bible.mechanics["attributes"]["money"]["unit"]="coin"
    world.world_bible.mechanics["attributes"]["skill"]["unit"]="xp"
    raw=world.world_bible.entities[0].components[m.CONFIG].data
    raw["amount"]={"op":"add","args":[{"op":"attribute","key":"money"},{"op":"attribute","key":"skill"}]}
    with pytest.raises(ValueError):
        m.configs(world)
    raw["amount"]={"op":"member_stat","scope":"guild","key":"money","aggregate":"sum","filter_key":"skill","filter_minimum":1}
    raw["member_reads"]=["money"]
    with pytest.raises(ValueError):
        m.configs(world)


def test_generic_selector_is_live_and_never_equates_presence_with_private_reads():
    from app.schemas import NPCScheduleEntry, WorldEventRecord
    world, before=case()
    world.world_bible.characters[1].daily_schedule=[NPCScheduleEntry(id="duty",start_minute=0,end_minute=1440,
        location_id="port",activity="工作")]
    before=create_initial_world_state(world)
    sel=m.ScopeSelector(kind="co_present",id="port")
    assert {r.id for r in m.select_refs(world,before,"hero",sel)}=={"hero","mira"}
    expr=m.Expression(op="select",selector=sel,aggregate="count")
    assert m.evaluate(expr,world,before,"hero")==2
    before.events.append(WorldEventRecord(id="private",turn_index=0,summary="私密",participant_character_ids=["mira"],
        known_by_character_ids=["mira"],day_index=1,minute_of_day=480))
    with pytest.raises(StopIteration):
        m.select_refs(world,before,"hero",m.ScopeSelector(kind="known_event_participants",id="private"))
    assert m.select_refs(world,before,"mira",m.ScopeSelector(kind="known_event_participants",id="private"))[0].id=="mira"
    raw=world.world_bible.entities[0].components[m.CONFIG].data
    raw["amount"]={"op":"select","selector":{"kind":"co_present","id":"port"},"key":"money","aggregate":"sum"}
    with pytest.raises(ValueError):
        m.configs(world)
    raw["amount"]={"op":"select","selector":{"kind":"co_present","id":"port"},"aggregate":"count"}
    after=m.apply_due(world,before,step(world,before))
    assert balance(after)==22


def test_generic_selector_member_filter_and_existing_authority():
    from test_oae_operations import case as organization_case
    world, before=organization_case()
    world.world_bible.mechanics.update({"version":1,"attributes":{
        "money":{"label":"资金","kind":"integer","default":20,"minimum":0,"maximum":100000}},"actions":{}})
    for person in world.world_bible.characters:
        before.entity_attributes["character:"+person.id]={"money":20}
    before.entity_attributes["character:worker"]["money"]=1
    for faction in world.world_bible.factions:
        before.entity_attributes["faction:"+faction.id]={"money":20}
    template,_=case(owner="mira")
    world.world_bible.entities=template.world_bible.entities
    raw=world.world_bible.entities[0].components[m.CONFIG].data
    raw["member_reads"]=["money"]
    raw["amount"]={"op":"select","selector":{"kind":"organization_members","id":"guild"},
        "key":"money","aggregate":"sum","filter_key":"money","filter_minimum":10}
    expr=m.configs(world)["bonus"][1].amount
    assert m.evaluate(expr,world,before,"mira")==40
    with pytest.raises(ValueError):
        m.evaluate(expr,world,before,"worker")


def test_stale_legacy_snapshot_cannot_mint_runtime_mechanism():
    world,before=case()
    world.world_bible.entities=[]
    live,view=StateTransitionService.apply_npl3_command(world,before,"机制 创建 daily money +3 每天",scope=SCOPE)
    assert view is not None
    raw=live.model_dump(mode="json")
    raw["schema_version"]=19
    with pytest.raises(ValueError):
        migrate_world_state(world,raw)


def test_multiple_mechanisms_rebind_same_account_and_do_not_cascade():
    world,before=case()
    world.world_bible.entities=[]
    a=base_spec(amount=const(5),trigger={"kind":"period","period_minutes":1440,"phase_minute":495})
    b=base_spec(amount={"op":"attribute","key":"money"},trigger={"kind":"period","period_minutes":1440,"phase_minute":495})
    c=base_spec(amount=const(99),trigger={"kind":"condition","condition":{"op":"gte","args":[{"op":"attribute","key":"money"},const(25)]}})
    for key,spec in (("a",a),("b",b),("c",c)):
        before,view=StateTransitionService.apply_npl3_command(world,before,configuration(key,spec),scope=SCOPE)
        assert view is not None
    after=m.apply_due(world,before,step(world,before))
    assert balance(after)==50
    assert len([e for e in after.events if e.actor_ref is not None and e.actor_ref.kind==m.KIND])==2


@pytest.mark.parametrize("saved",[False,True])
def test_wp1_named_mechanism_actual_native_use_and_read_only_view(offline,monkeypatch,saved):
    from app.services.npl3_configuration import panel
    world,state=case("manual")
    if saved:
        sid=create_session(world,OPENING)["session_id"]
        state=get_session(sid)["world_state"]
        endpoint=f"/api/sessions/{sid}/turns"
    else:
        endpoint="/api/game/turn"
    item,=panel(world,state)["items"]
    assert "使用" in item["commands"]
    def call(snapshot,action,request_id):
        body={"player_action":action}
        if saved:
            body["request_id"]=request_id
        else:
            body.update(world=world.model_dump(mode="json"),
                world_state=snapshot.model_dump(mode="json"))
        response=offline.post(endpoint,json=body)
        assert response.status_code==200,response.text
        return response.json()
    before=state.model_dump(mode="json")
    viewed=call(state,"查看「"+item["name"]+"」机制","wp1-view")
    assert viewed["execution_status"]=="read_only"
    assert viewed["world_state"]["turn_index"]==before["turn_index"]
    assert viewed["world_state"]["entity_attributes"]==before["entity_attributes"]
    after=call(state,"使用「"+item["name"]+"」机制","wp1-use")
    settled=WorldState.model_validate(after["world_state"])
    assert settled.turn_index==state.turn_index+1
    assert balance(settled)==balance(state)+5
    assert any(event.turn_index==settled.turn_index and event.id.startswith("npl3-")
               for event in settled.events)
    if saved:
        assert get_session(sid)["world_state"]==settled
