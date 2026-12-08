"""N07: actual tri-state branches, authoritative owner reads and private evidence."""
from copy import deepcopy
from dataclasses import replace
from itertools import product

import pytest

from app.domain.entities import EntityRef
from app.schemas import NPCRelationshipRecord, WorldEventRecord, WorldTaskRecord
from app.services import npl_condition_evaluator as n07
from app.services import npl_dsl_compiler as compiler
from app.services import opportunity_rules as op
from app.services import npl_entity_capabilities as item
from app.services.state_transition import StateTransitionService
from test_npl2_n06_typed_dsl import install, simple, ref, effect
from test_npl2_n04_environment_task import rule_fixture, initial_stage, accepted_actor_event, contract as environment, settle as settle_environment
from test_npl2_n05_constraints_scheduling import start, advance, settle as settle_schedule
from test_npl2_n03_social_information import contract as social, interaction, settle as settle_social
from test_world_review_lifecycle import api
from test_local_npc_behavior import offline

T,F,U=n07.T,n07.F,n07.U


def branch_program(world, condition, *, observer="hero", other=True, extra=(), trigger=None, stop=None, effect_node=None):
    # Some fixtures already own a reviewed capability. Bind it explicitly
    # rather than introducing an unrelated N05 schedule that assumes "work".
    # Production N06 must still validate the exact family/operation/version.
    if effect_node is not None:
        raw={"schema_version":2,"program_id":"decision","root":"e",
             "nodes":[deepcopy(effect_node)],
             "budget":{"effects":1,"horizon_minutes":60},"provenance":"Reviewed N07"}
    else:
        raw=simple(world,"decision")
    yes=deepcopy(raw["nodes"][0])
    yes["id"]="yes"
    no=deepcopy(yes)
    no["id"]="no"
    root={"kind":"branch","id":"branch","condition":condition["id"],"then":"yes"}
    if other:
        root["otherwise"]="no"
    raw.update(root="branch",nodes=[root,yes]+([no] if other else []),
               conditions=[condition,*extra],audience=[ref("character",observer)])
    from app.compat.legacy_entities import build_legacy_entity_catalog
    raw["scope"]=[e.ref.model_dump(mode="json") for e in build_legacy_entity_catalog(world).definitions
                  if e.ref.kind!=compiler.KIND]
    if trigger is not None:
        raw["trigger"]=trigger
    if stop is not None:
        raw["stop_when"]=stop
    return install(world,raw)


def decision(world,state,observer="hero",node=None):
    binding=compiler.bind_reviewed_program(world,state,"decision")
    prior=(world.model_dump_json(),state.model_dump_json())
    result=n07.select_branch(world,state,binding,observer,node)
    assert prior==(world.model_dump_json(),state.model_dump_json())
    assert n07.verify_decision(world,state,binding,result,observer_id=observer,node_id=node)==result
    return result


def expect(world,state,value,observer="hero"):
    d=decision(world,state,observer)
    assert d.condition==value
    assert d.status==("unknown" if value==U else "selected")
    assert d.selected_node_id==({T:"yes",F:"no",U:None}[value])


@pytest.mark.parametrize("a,b",list(product((T,F,U),repeat=2)))
def test_three_valued_truth_tables(a,b):
    expected_and={(T,T):T,(T,F):F,(T,U):U,(F,T):F,(F,F):F,(F,U):F,
                  (U,T):U,(U,F):F,(U,U):U}
    expected_or={(T,T):T,(T,F):T,(T,U):T,(F,T):T,(F,F):F,(F,U):U,
                 (U,T):T,(U,F):U,(U,U):U}
    assert n07.all_of([a,b])==expected_and[a,b]
    assert n07.any_of([a,b])==expected_or[a,b]
    assert n07.negate(a)=={T:F,F:T,U:U}[a]


@pytest.mark.parametrize("comparison,expected",[("eq",T),("ne",F),("lt",F),("le",T),("gt",F),("ge",T)])
def test_numeric_real_account_and_missing_or_invalid_values(comparison,expected):
    world,state=rule_fixture()
    world.world_bible.mechanics["attributes"]["stock"]["unit"]="crate"
    branch_program(world,{"kind":"numeric","id":"c","owner":ref("character","hero"),
                          "attribute":"stock","unit":"crate","comparison":comparison,"value":0})
    expect(world,state,expected)
    missing=state.model_copy(deep=True)
    missing.entity_attributes["character:hero"].pop("stock")
    expect(world,missing,U)
    invalid=state.model_copy(deep=True)
    invalid.entity_attributes["character:hero"]["stock"]=21
    expect(world,invalid,U)


def test_numeric_private_npc_balance_is_never_read_by_player():
    world,state=rule_fixture()
    world.world_bible.mechanics["attributes"]["stock"]["unit"]="crate"
    branch_program(world,{"kind":"numeric","id":"c","owner":ref("character","mira"),
                          "attribute":"stock","unit":"crate","comparison":"eq","value":0})
    expect(world,state,U)
    state.entity_attributes["character:mira"]["stock"]=20
    expect(world,state,U)


def test_game_clock_actual_accepted_turn_crosses_branch_without_extra_time():
    world,state=rule_fixture()
    due=op.clock(state)+20
    branch_program(world,{"kind":"game_time","id":"c","comparison":"ge","minute":due})
    expect(world,state,F)
    later=advance(world,state,20)
    assert op.clock(later)==due
    expect(world,later,T)


@pytest.mark.parametrize("kind",["knowledge","causal"])
@pytest.mark.parametrize("fault",["private","missing","future_turn","future_clock","known"])
def test_event_visibility_missing_and_future_remain_unknown_under_not(kind,fault):
    world,state=rule_fixture()
    leaf={"kind":kind,"id":"leaf","event_id":"secret"}
    if kind=="knowledge":
        leaf["actor"]=ref("character","hero")
    branch_program(world,{"kind":"not","id":"c","child":"leaf"},extra=[leaf])
    if fault!="missing":
        e=WorldEventRecord(id="secret",summary="private fact",turn_index=state.turn_index,
                           day_index=state.day_index,minute_of_day=state.minute_of_day,
                           known_by_character_ids=["mira"] if fault=="private" else ["hero"])
        if fault=="future_turn":
            e.turn_index+=1
        if fault=="future_clock":
            e.day_index+=1
        state.events.append(e)
    expect(world,state,F if fault=="known" else U)


def test_real_n03_disclosure_changes_knowledge_but_not_original_causal_visibility():
    world,state=rule_fixture()
    social(world,"secret","introduce","introduce-source")
    from app.services import npl_social_information as n03
    secret=n03._receipt("npl_social_info:secret","introduce-source")
    social(world,"share","reveal","share-source",target="hero",subject=secret)
    branch_program(world,{"kind":"knowledge","id":"c","actor":ref("character","hero"),"event_id":secret})
    stage=initial_stage(world,state)
    stage.events.append(interaction(stage,"introduce-source"))
    introduced,_=settle_social(world,stage)
    expect(world,introduced,U)
    next_state=introduced.model_copy(deep=True)
    next_state.turn_index+=1
    next_state.events.append(interaction(next_state,"share-source",target="hero"))
    disclosed,receipt=settle_social(world,next_state)
    expect(world,disclosed,T)
    assert "hero" not in next(e for e in disclosed.events if e.id==secret).known_by_character_ids
    # A generic cause (without its accepted N03 definition/receipt) is not disclosure.
    missing=disclosed.model_copy(deep=True)
    missing.entity_states=[r for r in missing.entity_states if r.ref.id!="share"]
    expect(world,missing,U)
    entry=next(e for e in world.world_bible.entities if e.ref.kind==compiler.KIND)
    entry.components[compiler.CONFIG].data["conditions"]=[{"kind":"causal","id":"c","event_id":secret}]
    expect(world,disclosed,U)


def test_entity_reads_own_location_and_no_remote_presence_disclosure():
    world,state=rule_fixture()
    branch_program(world,{"kind":"entity","id":"c","entity":ref("character","hero"),
                          "predicate":"at_location","location":ref("location","port")})
    expect(world,state,T)
    entry=next(e for e in world.world_bible.entities if e.ref.kind==compiler.KIND)
    entry.components[compiler.CONFIG].data["conditions"][0]["entity"]=ref("character","mira")
    # Moving the observer away must not disclose where the NPC remains.
    from app.schemas import WorldLocation
    world.world_bible.locations.append(WorldLocation(id="remote",name="远处",description="测试"))
    remote=state.model_copy(update={"current_location_id":"remote"},deep=True)
    expect(world,remote,U)


def test_actual_item_lifecycle_updates_entity_condition_not_catalog_identity():
    from test_npl2_entity_lifecycle import fixture, advance_with_evidence
    world,state=fixture()
    original_entities=[e.ref for e in world.world_bible.entities]
    branch_program(world,{"kind":"entity","id":"c","entity":ref("item","ordinary-letter"),
                          "predicate":"available"},
                   effect_node=effect("e","entity","state_change","item","ordinary-letter"))
    # The observation program must not mint another capability or modify
    # the N02 fixture's rule package to make an irrelevant schedule legal.
    assert [e.ref for e in world.world_bible.entities if e.ref.kind!=compiler.KIND]==original_entities
    compiled,=compiler.compile_world_programs(world)
    assert len(compiled.dependencies)==2
    assert {(r.family,r.operation,r.source_key) for r in compiled.dependencies}=={
        ("entity","state_change","item:ordinary-letter")}
    expect(world,state,F)
    stage=state.model_copy(update={"turn_index":state.turn_index+1},deep=True)
    p,=item.proposals_for(world,stage)
    assert p.payload.operation=="introduce"
    introduced,event=StateTransitionService.apply_director_entity_lifecycle(world,stage,p)
    assert event is not None
    assert item.available(world,introduced,"ordinary-letter")
    expect(world,introduced,T)
    later=advance_with_evidence(introduced,"reviewed-letter-opened")
    p,=item.proposals_for(world,later)
    assert p.payload.operation=="state_change"
    changed,event=StateTransitionService.apply_director_entity_lifecycle(world,later,p)
    assert event is not None
    assert item.available(world,changed,"ordinary-letter")
    expect(world,changed,T)
    last=advance_with_evidence(changed,"reviewed-letter-stored")
    p,=item.proposals_for(world,last)
    assert p.payload.operation=="depart"
    departed,event=StateTransitionService.apply_director_entity_lifecycle(world,last,p)
    assert event is not None
    assert not item.available(world,departed,"ordinary-letter")
    expect(world,departed,F)


def test_actual_n03_familiarity_only_for_initiating_actor():
    world,state=rule_fixture()
    social(world,"meeting-social","relationship_change","social-source")
    branch_program(world,{"kind":"social","id":"c","actor":ref("character","mira"),
                          "target":ref("character","worker"),"predicate":"familiarity_at_least","threshold":1},
                   observer="mira")
    stage=initial_stage(world,state)
    stage.events.append(interaction(stage,"social-source"))
    accepted,_=settle_social(world,stage)
    expect(world,accepted,T,"mira")
    stale=accepted.model_copy(deep=True)
    stale.events=[e for e in stale.events if e.id!="social-source"]
    expect(world,stale,U,"mira")
    with pytest.raises(ValueError,match="audience"):
        decision(world,accepted,"hero")


@pytest.mark.parametrize("predicate",["member","representative"])
def test_existing_group_member_contract_and_private_observer(predicate):
    world,state=rule_fixture()
    actor=next(c for c in world.world_bible.characters if c.id=="mira")
    assert "guild" in actor.faction_ids
    branch_program(world,{"kind":"social","id":"c","actor":ref("character","mira"),
                          "target":ref("faction","guild"),"predicate":predicate},observer="mira")
    state=initial_stage(world,state)
    expect(world,state,T,"mira")
    inconsistent=state.model_copy(deep=True)
    next(r for r in inconsistent.faction_states if r.faction_id=="guild").member_character_ids.remove("mira")
    expect(world,inconsistent,U,"mira")


def test_actual_n04_location_closure_and_clock_restore():
    world,state=rule_fixture()
    environment(world,"gate","location_state_change","gate-source",location_id="port",duration_minutes=30)
    branch_program(world,{"kind":"environment","id":"c","location":ref("location","port"),
                          "predicate":"entry_available"})
    stage=initial_stage(world,state)
    expect(world,stage,T)
    stage.events.append(accepted_actor_event(stage,"gate-source"))
    closed,_=settle_environment(world,stage)
    expect(world,closed,F)
    expect(world,advance(world,closed,30),T)


def test_actual_n05_constraint_changes_environmental_branch():
    world,state=rule_fixture()
    start(world,"meeting","apply")
    branch_program(world,{"kind":"environment","id":"c","location":ref("location","port"),
                          "predicate":"rule_available","rule_id":"work"},
                   effect_node=effect("e","constraint","apply","npl_constraint_schedule","meeting"))
    compiled,=compiler.compile_world_programs(world)
    assert len(compiled.dependencies)==2
    assert {(r.family,r.operation,r.source_key) for r in compiled.dependencies}=={
        ("constraint","apply","npl_constraint_schedule:meeting")}
    # The previous incorrect reference must still be rejected by N06.
    invalid=world.model_copy(deep=True)
    definition=next(e for e in invalid.world_bible.entities if e.ref.kind==compiler.KIND)
    for node in definition.components[compiler.CONFIG].data["nodes"]:
        if node["kind"]=="effect":
            node["capability"].update(family="scheduling",operation="schedule")
    with pytest.raises(ValueError,match="N06 schedule operation mismatch"):
        compiler.compile_world_programs(invalid)
    from app.services import npl_constraints_scheduling as n05
    stage=initial_stage(world,state)
    expect(world,stage,T)
    assert n05.rule_available(world,stage,"work","port")
    stage.events.append(accepted_actor_event(stage,"start-source"))
    blocked=settle_schedule(world,stage,"meeting")
    assert n05.row_for(world,blocked,"meeting").status=="active"
    assert not n05.rule_available(world,blocked,"work","port")
    expect(world,blocked,F)
    expired=settle_schedule(world,advance(world,blocked,30),"meeting","expire")
    assert n05.row_for(world,expired,"meeting").status=="expired"
    assert n05.rule_available(world,expired,"work","port")
    expect(world,expired,T)


def test_actual_n04_goal_pause_and_task_owner_condition():
    world,state=rule_fixture()
    environment(world,"pause","objective_change","pause-source",goal_id="g2",goal_status="suspended")
    branch_program(world,{"kind":"objective","id":"c","owner":ref("character","mira"),
                          "goal_id":"g2","status":"suspended"},observer="mira")
    stage=initial_stage(world,state)
    stage.events.append(accepted_actor_event(stage,"pause-source"))
    paused,_=settle_environment(world,stage)
    expect(world,paused,T,"mira")
    entry=next(e for e in world.world_bible.entities if e.ref.kind==compiler.KIND)
    entry.components[compiler.CONFIG].data["conditions"]=[{"kind":"objective","id":"c",
         "owner":ref("character","mira"),"task_id":"future-task","status":"open"}]
    expect(world,paused,U,"mira")
    paused.tasks.append(WorldTaskRecord(id="future-task",title="核查",owner_character_ids=["mira"],
                                         status="open",related_event_ids=["pause-source"],
                                         created_turn=paused.turn_index,updated_turn=paused.turn_index))
    expect(world,paused,T,"mira")
    paused.tasks[-1].owner_character_ids=["worker"]
    expect(world,paused,U,"mira")


@pytest.mark.parametrize("operator,clock_value,expected",[
    ("and",True,U),("and",False,F),("or",True,T),("or",False,U),
])
def test_actual_boolean_branch_selection(operator,clock_value,expected):
    world,state=rule_fixture()
    branch_program(world,{"kind":operator,"id":"c","children":["clock","hidden"]},extra=[
        {"kind":"game_time","id":"clock","comparison":"ge","minute":0 if clock_value else op.clock(state)+1},
        {"kind":"knowledge","id":"hidden","actor":ref("character","hero"),"event_id":"missing"},
    ])
    expect(world,state,expected)


@pytest.mark.parametrize("gate,value,status",[
    ("trigger","true","selected"),("trigger","false","waiting"),("trigger","unknown","unknown"),
    ("stop","true","stopped"),("stop","false","selected"),("stop","unknown","unknown"),
])
def test_trigger_stop_gates_never_authorize_unknown(gate,value,status):
    world,state=rule_fixture()
    condition={"kind":"game_time","id":"c","comparison":"ge","minute":0}
    guard=({"kind":"causal","id":"guard","event_id":"missing"} if value=="unknown" else
           {"kind":"game_time","id":"guard","comparison":"ge","minute":0 if value=="true" else op.clock(state)+1})
    branch_program(world,condition,extra=[guard],
                   trigger="guard" if gate=="trigger" else None,stop="guard" if gate=="stop" else None)
    d=decision(world,state)
    assert d.status==status
    assert d.selected_node_id==("yes" if status=="selected" else None)


def test_false_without_else_is_no_op_and_unknown_is_not_no_op():
    world,state=rule_fixture()
    entry=branch_program(world,{"kind":"game_time","id":"c","comparison":"ge",
                               "minute":op.clock(state)+1},other=False)
    assert decision(world,state).status=="no_op"
    entry.components[compiler.CONFIG].data["conditions"]=[{"kind":"causal","id":"c","event_id":"missing"}]
    assert decision(world,state).status=="unknown"


def test_stale_snapshot_same_revision_changed_mechanics_and_forged_selection():
    world,state=rule_fixture()
    branch_program(world,{"kind":"game_time","id":"c","comparison":"ge","minute":0})
    binding=compiler.bind_reviewed_program(world,state,"decision")
    d=n07.select_branch(world,state,binding,"hero")
    changed=state.model_copy(deep=True)
    changed.minute_of_day+=1
    with pytest.raises(ValueError,match="stale snapshot"):
        n07.verify_decision(world,changed,binding,d,observer_id="hero")
    modified=world.model_copy(deep=True)
    modified.world_bible.mechanics["actions"]["work"]["minutes"]+=1
    with pytest.raises(ValueError,match="stale program"):
        n07.verify_decision(modified,state,binding,d,observer_id="hero")
    # N06 does not hash decorative/daily schedule detail, but N07 must
    # invalidate a proof when its wider observation world changes.
    schedule_changed=world.model_copy(deep=True)
    next(c for c in schedule_changed.world_bible.characters if c.id=="mira").daily_schedule[0].activity="新的日程"
    assert compiler.bind_reviewed_program(schedule_changed,state,"decision")==binding
    with pytest.raises(ValueError,match="forged"):
        n07.verify_decision(schedule_changed,state,binding,d,observer_id="hero")
    with pytest.raises(ValueError,match="forged"):
        n07.verify_decision(world,state,binding,replace(d,selected_node_id="no"),observer_id="hero")
    with pytest.raises(ValueError,match="forged"):
        n07.verify_decision(world,state,binding,replace(d,observer_id="mira"),observer_id="hero")
    with pytest.raises(ValueError,match="audience"):
        n07.verify_decision(world,state,binding,d,observer_id="mira")


def test_real_review_saved_ephemeral_previews_are_read_only_and_player_scoped(api,monkeypatch):
    from app.repositories.sessions import get_session
    from app import main as main_module
    from test_world_review_lifecycle import install_mock,compile_draft,edit,confirm,ok,counts
    world,_=rule_fixture()
    entry=branch_program(world,{"kind":"game_time","id":"c","comparison":"ge","minute":0})
    # A second program is visible only to an NPC; its existence cannot be
    # distinguished from an absent ID by the player-facing preview endpoint.
    npc=deepcopy(entry.components[compiler.CONFIG].data)
    npc["program_id"]="private"
    npc["audience"]=[ref("character","mira")]
    install(world,npc)
    hidden=deepcopy(entry.components[compiler.CONFIG].data)
    hidden["program_id"]="hidden-check"
    hidden["conditions"]=[{"kind":"not","id":"c","child":"hidden"},
                          {"kind":"causal","id":"hidden","event_id":"unseen-future"}]
    install(world,hidden)
    raw=world.model_dump(mode="json")
    install_mock(monkeypatch,deepcopy(raw))
    first=ok(compile_draft(api))
    revised=ok(edit(api,first,raw))
    created=ok(confirm(api,revised))
    sid=created["session_id"]
    before=get_session(sid,read_only=True)
    before_counts=counts()
    async def no_provider(*args,**kwargs):
        pytest.fail("N07 preview must not call any provider")
    monkeypatch.setattr(main_module,"route_player_action",no_provider)
    monkeypatch.setattr(main_module,"direct_story_turn",no_provider)
    payload={"world":before["world"].model_dump(mode="json"),
             "world_state":before["world_state"].model_dump(mode="json")}
    ep="/api/game/narrative-programs/"
    saved=f"/api/sessions/{sid}/narrative-programs/"
    expected={"program_id":"decision","revision":before["turn_count"],
              "status":"selected","selected_node_id":"yes"}
    assert ok(api.post(ep+"decision/preview",json=payload))==expected
    assert ok(api.get(saved+"decision/preview"))==expected
    hidden_result={"program_id":"hidden-check","revision":before["turn_count"],
                   "status":"unknown","selected_node_id":None}
    assert ok(api.post(ep+"hidden-check/preview",json=payload))==hidden_result
    assert ok(api.get(saved+"hidden-check/preview"))==hidden_result
    for key in ("private","missing"):
        a=api.post(ep+key+"/preview",json={**payload,"observer_id":"mira"})
        b=api.get(saved+key+"/preview",params={"observer_id":"mira"})
        assert a.status_code==b.status_code==409
        assert a.json()==b.json()=={"detail":"剧情程序当前不可预览。"}
    after=get_session(sid,read_only=True)
    for key in ("world","world_state","history","turn_count","runtime_metadata"):
        assert after[key]==before[key]
    assert counts()==before_counts


def test_real_ordinary_rule_f3_updates_numeric_branch():
    from app.schemas import StateDelta
    world,state=rule_fixture()
    world.world_bible.mechanics["attributes"]["stock"]["unit"]="crate"
    branch_program(world,{"kind":"numeric","id":"c","owner":ref("character","hero"),
                          "attribute":"stock","unit":"crate","comparison":"ge","value":1})
    expect(world,state,F)
    outcome=StateTransitionService.apply_with_outcome(
        world,state,StateDelta(time_advance_minutes=0,rule_actions=[
            {"action_id":"work","summary":"整理物资"},
        ]),state.turn_index+1,player_action="整理物资")
    assert outcome.status=="accepted",outcome.warnings
    assert outcome.state.entity_attributes["character:hero"]["stock"]==1
    expect(world,outcome.state,T)


def test_real_n04_task_introduction_produces_owner_known_open_task():
    from app.services import npl_environment_task as n04
    world,state=rule_fixture()
    environment(world,"task","task_introduce","task-source",
                location_id="port",goal_id="g2",task_title="核查")
    branch_program(world,{"kind":"objective","id":"c","owner":ref("character","mira"),
                          "task_id":n04.receipt_id("task"),"status":"open"},observer="mira")
    stage=initial_stage(world,state)
    expect(world,stage,U,"mira")
    stage.events.append(accepted_actor_event(stage,"task-source"))
    accepted,receipt=settle_environment(world,stage)
    expect(world,accepted,T,"mira")
    corrupted=accepted.model_copy(deep=True)
    row=next(t for t in corrupted.tasks if t.id==n04.receipt_id("task"))
    row.updated_turn+=1
    corrupted.turn_index+=1
    # A future update cannot borrow old retained evidence.
    expect(world,corrupted,U,"mira")


def test_actual_consented_dynamic_membership_and_delegation_read():
    from app.services import npl_social_information as n03
    world,state=rule_fixture()
    social(world,"membership","membership_change","faction-accepts-member",
           target="worker",faction="guild",consent="worker-accepts-guild")
    social(world,"authority","authority_change","faction-appoints-member",
           target="worker",faction="guild",consent="worker-accepts-office")
    entry=branch_program(world,{"kind":"social","id":"c","actor":ref("character","worker"),
                                "target":ref("faction","guild"),"predicate":"member"},
                         observer="worker")
    stage=initial_stage(world,state)
    expect(world,stage,F,"worker")
    def consent(key,turn):
        return WorldEventRecord(id=key,turn_index=turn,event_type="npc_action",summary="同意",
            actor_ref=EntityRef(kind="character",id="worker"),
            target_refs=[EntityRef(kind="faction",id="guild")],known_by_character_ids=["worker"],
            location_id="port",day_index=stage.day_index,minute_of_day=stage.minute_of_day)
    def approval(key,turn):
        return WorldEventRecord(id=key,turn_index=turn,event_type="faction_action",summary="批准",
            actor_ref=EntityRef(kind="faction",id="guild"),target_refs=[EntityRef(kind="character",id="worker")],
            participant_character_ids=["mira"],known_by_character_ids=["mira","worker"],
            location_id="port",day_index=stage.day_index,minute_of_day=stage.minute_of_day)
    stage.events.extend([consent("worker-accepts-guild",stage.turn_index-1),
                         approval("faction-accepts-member",stage.turn_index)])
    member,_=settle_social(world,stage)
    expect(world,member,T,"worker")
    entry.components[compiler.CONFIG].data["conditions"][0]["predicate"]="representative"
    expect(world,member,U,"worker")
    later=member.model_copy(deep=True)
    later.turn_index+=1
    later.events.extend([consent("worker-accepts-office",later.turn_index-1),
                         approval("faction-appoints-member",later.turn_index)])
    delegated,receipt=settle_social(world,later)
    assert n03.dynamic_member(world,delegated,"guild","worker")
    expect(world,delegated,T,"worker")
    hidden=delegated.model_copy(deep=True)
    e=next(e for e in hidden.events if e.id==receipt.id)
    e.known_by_character_ids=["mira"]
    e.sync_legacy_event_refs()
    expect(world,hidden,U,"worker")
    pruned=delegated.model_copy(deep=True)
    pruned.events=[e for e in pruned.events if e.id!=receipt.id]
    expect(world,pruned,U,"worker")
