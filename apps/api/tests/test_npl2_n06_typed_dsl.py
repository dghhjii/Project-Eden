"""N06 compile-time contract tests; no speculative effect execution."""
from copy import deepcopy

import pytest

from app.domain import narrative_dsl as dsl
from app.domain.entities import ComponentInstance, EntityDefinition, EntityProvenance, EntityRef, EntityState
from app.domain.narrative_program import NarrativeProgram
from app.services import npl_dsl_compiler as compiler
from app.services import npl_constraints_scheduling as n05
from app.services import npl_environment_task as n04
from app.services import npl_social_information as n03
from app.services.state_transition import migrate_world_state
from test_npl2_n04_environment_task import rule_fixture, contract as environment
from test_npl2_n05_constraints_scheduling import start as schedule
from test_npl2_n03_social_information import contract as social
from test_local_npc_behavior import offline
from test_world_review_lifecycle import api


def ref(kind,key):
    return {"kind":kind,"id":key}


def effect(key,family,operation,kind,source,version=1,**extra):
    return {"kind":"effect","id":key,"capability":{
        "family":family,"operation":operation,"definition":ref(kind,source),
        "version":version,**extra}}


def install(world,raw):
    entity=EntityDefinition(ref=EntityRef(kind=compiler.KIND,id=raw["program_id"]),
        name="Reviewed program",provenance=EntityProvenance(
            source_kind="creative_addition",note="Manual N06 program"),
        components={compiler.CONFIG:ComponentInstance(
            type_id=compiler.CONFIG,schema_version=2,data=deepcopy(raw))})
    world.world_bible.entities.append(entity)
    return entity


def simple(world,key="child"):
    schedule(world,"meeting")
    return {"schema_version":2,"program_id":key,"root":"e",
            "nodes":[effect("e","scheduling","schedule",n05.KIND,"meeting")],
            "scope":[ref(n05.KIND,"meeting"),ref("character","hero"),
                     ref("character","mira"),ref("location","port")],
            "audience":[ref("character","hero")],
            "budget":{"effects":1,"horizon_minutes":60},
            "provenance":"Explicitly reviewed fixture"}


def complete():
    world,state=rule_fixture()
    world.world_bible.mechanics["attributes"]["stock"]["unit"]="crate"
    environment(world,"closure","location_state_change","closure-source",
                location_id="port",duration_minutes=20)
    social(world,"meeting-social","relationship_change","social-source")
    child=install(world,simple(world))
    pinned,=compiler.compile_world_programs(world)
    raw={
        "schema_version":2,"program_id":"parent","root":"seq",
        "nodes":[
            {"kind":"sequence","id":"seq","children":["parallel","delay"]},
            {"kind":"parallel","id":"parallel","required":["social","closure"]},
            effect("closure","environment","location_state_change",n04.KIND,"closure"),
            effect("social","social","relationship_change","npl_social_info","meeting-social"),
            {"kind":"delay","id":"delay","minutes":10,"child":"branch"},
            {"kind":"branch","id":"branch","condition":"any","then":"repeat"},
            {"kind":"repeat","id":"repeat","maximum":2,"interval_minutes":5,
             "stop_when":"stop","child":"nested"},
            {"kind":"nested","id":"nested","program_id":"child","version":2,
             "dependency_digest":pinned.fingerprint},
        ],
        "conditions":[
            {"kind":"numeric","id":"numeric","owner":ref("character","hero"),
             "attribute":"stock","unit":"crate","comparison":"ge","value":1},
            {"kind":"game_time","id":"clock","comparison":"ge","minute":0},
            {"kind":"entity","id":"entity","entity":ref("character","mira"),
             "predicate":"at_location","location":ref("location","port")},
            {"kind":"social","id":"social-condition","actor":ref("character","mira"),
             "target":ref("character","worker"),"predicate":"familiarity_at_least","threshold":1},
            {"kind":"knowledge","id":"known","actor":ref("character","mira"),"event_id":"market-dispute"},
            {"kind":"environment","id":"env","location":ref("location","port"),
             "predicate":"rule_available","rule_id":"work"},
            {"kind":"objective","id":"goal","owner":ref("character","mira"),"goal_id":"g2","status":"active"},
            {"kind":"causal","id":"cause","event_id":"market-dispute"},
            {"kind":"and","id":"all","children":["numeric","clock","entity","social-condition",
                                              "known","env","goal","cause"]},
            {"kind":"not","id":"stop","child":"goal"},
            {"kind":"or","id":"any","children":["all","clock"]},
        ],
        "trigger":"all","stop_when":"stop",
        "scope":child.components[compiler.CONFIG].data["scope"]+[
            ref(n04.KIND,"closure"),ref("npl_social_info","meeting-social"),ref("character","worker")],
        "audience":[ref("character","hero")],
        "budget":{"effects":4,"horizon_minutes":60},
        "provenance":"Reviewed cross-family graph",
    }
    parent=install(world,raw)
    return world,state,parent


def test_all_six_structures_eight_conditions_compile_and_normalize_without_writes():
    world,state,parent=complete()
    from test_npl2_n04_environment_task import initial_stage
    state=initial_stage(world,state)
    before=state.model_dump_json()
    first=compiler.compile_world_programs(world)
    result=next(p for p in first if p.program_id=="parent")
    assert result.max_effects==4 and result.max_wait_minutes==15
    assert {r.family for r in result.dependencies}=={"environment","social"}
    assert result.nested_dependencies==(("child",first[0].fingerprint),)
    data=parent.components[compiler.CONFIG].data
    data["nodes"].reverse()
    data["conditions"].reverse()
    data["scope"].reverse()
    next(n for n in data["nodes"] if n["kind"]=="parallel")["required"].reverse()
    next(n for n in data["conditions"] if n["kind"]=="and")["children"].reverse()
    assert compiler.compile_world_programs(world)==first
    compiler.normalize_reviewed_definitions(world)
    assert parent.components[compiler.CONFIG].data==result.normalized()
    assert compiler.compile_world_programs(world)==first
    assert migrate_world_state(world,state)[0]==state
    assert state.model_dump_json()==before
    # A mechanically different ordered sequence must not be deduplicated.
    next(n for n in parent.components[compiler.CONFIG].data["nodes"] if n["kind"]=="sequence")["children"].reverse()
    assert next(p for p in compiler.compile_world_programs(world) if p.program_id=="parent").fingerprint!=result.fingerprint


@pytest.mark.parametrize("fault",[
    "version","bool_version","code","unknown_opcode","unknown_parameter","bool_delay",
    "unknown_node","cycle","alias","unreachable","unknown_condition","condition_cycle",
    "wrong_unit","unknown_owner","unknown_goal","bad_social","missing_location",
    "wrong_family","wrong_operation","wrong_cap_version","unknown_definition","foreign_scope",
    "audience_escalation","stale_nested","nested_cycle","budget","time_budget",
])
def test_reject_invalid_graph_even_in_nonselected_branches(fault):
    world,_,parent=complete()
    raw=parent.components[compiler.CONFIG].data
    def node(key): return next(n for n in raw["nodes"] if n["id"]==key)
    def cond(key): return next(n for n in raw["conditions"] if n["id"]==key)
    if fault=="version": raw["schema_version"]=3
    elif fault=="bool_version": raw["schema_version"]=True
    elif fault=="code": raw["code"]="import os"
    elif fault=="unknown_opcode": node("delay")["kind"]="eval"
    elif fault=="unknown_parameter": node("social")["capability"]["amount"]=9
    elif fault=="bool_delay": node("delay")["minutes"]=True
    elif fault=="unknown_node": node("branch")["otherwise"]="missing"
    elif fault=="cycle": node("delay")["child"]="seq"
    elif fault=="alias": node("seq")["children"].append("social")
    elif fault=="unreachable": raw["nodes"].append(effect("orphan","environment","location_state_change",n04.KIND,"closure"))
    elif fault=="unknown_condition": node("branch")["condition"]="missing"
    elif fault=="condition_cycle": cond("stop")["child"]="stop"
    elif fault=="wrong_unit": cond("numeric")["unit"]="gold"
    elif fault=="unknown_owner": cond("numeric")["owner"]=ref("character","missing")
    elif fault=="unknown_goal": cond("goal")["goal_id"]="missing"
    elif fault=="bad_social": cond("social-condition")["predicate"]="member"
    elif fault=="missing_location": cond("entity").pop("location")
    elif fault=="wrong_family": node("social")["capability"]["family"]="information"
    elif fault=="wrong_operation": node("social")["capability"]["operation"]="authority_change"
    elif fault=="wrong_cap_version": node("social")["capability"]["version"]=2
    elif fault=="unknown_definition": node("social")["capability"]["definition"]=ref("npl_social_info","missing")
    elif fault=="foreign_scope": raw["scope"].remove(ref("character","worker"))
    elif fault=="audience_escalation": raw["audience"]=[ref("character","worker")]
    elif fault=="stale_nested": node("nested")["dependency_digest"]="0"*64
    elif fault=="nested_cycle": node("nested")["program_id"]="parent"
    elif fault=="budget": raw["budget"]["effects"]=3
    elif fault=="time_budget": raw["budget"]["horizon_minutes"]=14
    with pytest.raises(ValueError):
        compiler.compile_world_programs(world)


def test_nested_dependency_revoked_by_real_mechanics_change():
    world,_,_=complete()
    world.world_bible.mechanics["actions"]["work"]["minutes"]+=1
    with pytest.raises(ValueError,match="stale nested"):
        compiler.compile_world_programs(world)


def test_static_program_cannot_create_runtime_instance_or_execute_effect():
    world,state=rule_fixture()
    entry=install(world,simple(world))
    assert compiler.compile_world_programs(world)
    corrupt=state.model_copy(deep=True)
    corrupt.entity_states.append(EntityState(ref=entry.ref))
    with pytest.raises(ValueError,match="program definitions"):
        migrate_world_state(world,corrupt)
    assert not state.entity_states


def test_v5_legacy_identity_and_required_pair_preserved():
    from test_npl_narrative_program import prepare,make_program,KEY
    world,_,_=prepare()
    raw=make_program()
    legacy=NarrativeProgram.model_validate(raw)
    assert dsl.parse_program(raw).identity()==legacy.identity()
    assert dsl.parse_program(raw).normalized()==legacy.normalized()
    program={"schema_version":2,"program_id":"pair","root":"both",
             "nodes":[{"kind":"parallel","id":"both","required":["debit","open"]},
                effect("debit","resource","debit","external_effect",KEY,5,paired_opening_id="slot"),
                effect("open","opportunity_task","opportunity_open","opportunity","slot")],
             "scope":[ref("external_effect",KEY),ref("opportunity","slot"),
                      ref("character","hero"),ref("character","mira"),ref("location","port")],
             "audience":[ref("character","hero")],
             "budget":{"effects":2,"horizon_minutes":1},"provenance":"Reviewed legacy pair"}
    # Resolve exact version from the existing slot, not a guessed version.
    from app.services import opportunity_rules as op
    slot,_,_=op.config_for(world,"slot")
    program["nodes"][2]["capability"]["version"]=slot.components[op.CONFIG].schema_version
    entry=install(world,program)
    assert len(compiler.compile_world_programs(world)[0].dependencies)==2
    entry.components[compiler.CONFIG].data["nodes"][0]={"kind":"sequence","id":"both",
                                                       "children":["debit","open"]}
    with pytest.raises(ValueError,match="atomic"):
        compiler.compile_world_programs(world)


def test_actual_manual_review_rejects_invalid_program_and_preserves_normalized_save(api,monkeypatch):
    from test_world_review_lifecycle import install_mock,compile_draft,edit,confirm,ok,counts
    from app.repositories.sessions import get_session
    world,_=rule_fixture()
    raw=simple(world)
    raw["scope"].reverse()
    install(world,raw)
    # Generate the draft from the SAME synthetic world. The production
    # compiler strips N05/N06 authorization, and manual edit restores it.
    # Do not bypass the immutable-world-ID guard with a different fixture.
    valid=world.model_dump(mode="json")
    install_mock(monkeypatch,deepcopy(valid))
    first=ok(compile_draft(api))
    assert first["world"]["id"]==valid["id"]
    assert not any(compiler.CONFIG in e["components"] or n05.CONFIG in e["components"]
                   for e in first["world"]["world_bible"]["entities"])
    invalid=deepcopy(valid)
    entry=next(e for e in invalid["world_bible"]["entities"] if e["ref"]["kind"]==compiler.KIND)
    entry["components"][compiler.CONFIG]["data"]["nodes"][0]["capability"]["version"]=2
    before=counts()
    rejected=edit(api,first,invalid)
    assert rejected.status_code==409,rejected.text
    assert "N06" in rejected.text and counts()==before
    revised=ok(edit(api,first,valid))
    # Reusing the original revision proves rejection did not consume it or
    # add a hidden revision. No persistent rows are written before confirm.
    assert revised["revision"]["number"]==first["revision"]["number"]+1
    assert revised["revision"]["parent_revision_id"]==first["revision"]["revision_id"]
    assert revised["history"][:-1]==first["history"]
    assert counts()==before
    reviewed=next(e for e in revised["world"]["world_bible"]["entities"] if e["ref"]["kind"]==compiler.KIND)
    scope=reviewed["components"][compiler.CONFIG]["data"]["scope"]
    assert scope==sorted(scope,key=lambda r:(r["kind"],r["id"]))
    created=ok(confirm(api,revised))
    assert created["review"]["confirmed_revision_id"]==revised["revision"]["revision_id"]
    assert counts()[0:3]==tuple(n+1 for n in before[0:3])
    stored=get_session(created["session_id"])
    compiled,=compiler.compile_world_programs(stored["world"])
    assert compiled.normalized()==reviewed["components"][compiler.CONFIG]["data"]
    assert migrate_world_state(stored["world"],stored["world_state"])[0]==stored["world_state"]


def test_actual_compiler_strips_unreviewed_program_identity_and_component(monkeypatch):
    from test_compiler_source_evidence import make_legacy_world,compile_api
    world=make_legacy_world()
    world["world_bible"]={"entities":[
        {"ref":ref("artifact","ordinary"),"name":"普通背景物"},
        {"ref":ref(compiler.KIND,"fake"),"name":"未审核程序"},
        {"ref":ref("artifact","disguised"),"name":"伪装程序",
         "components":{compiler.CONFIG:{"type_id":compiler.CONFIG,"schema_version":2,
                                        "data":{"schema_version":2}}}},
    ]}
    result=compile_api(monkeypatch,"普通背景物。",world)
    assert [e.ref.storage_key for e in result.world.world_bible.entities]==["artifact:ordinary"]


def test_binding_is_snapshot_and_dependency_pinned_without_state_write():
    world,state=rule_fixture()
    install(world,simple(world))
    before=state.model_dump_json()
    binding=compiler.bind_reviewed_program(world,state,"child")
    assert compiler.revalidate_binding(world,state,binding)==binding
    changed=state.model_copy(update={"turn_index":state.turn_index+1},deep=True)
    with pytest.raises(ValueError,match="stale snapshot"):
        compiler.revalidate_binding(world,changed,binding)
    changed_world=world.model_copy(deep=True)
    changed_world.world_bible.mechanics["actions"]["work"]["minutes"]+=1
    with pytest.raises(ValueError,match="stale program dependency"):
        compiler.revalidate_binding(changed_world,state,binding)
    assert state.model_dump_json()==before


def test_decorative_entity_name_does_not_change_compiled_identity():
    world,_=rule_fixture()
    install(world,simple(world))
    old=compiler.compile_world_programs(world)
    source=next(e for e in world.world_bible.entities if e.ref.id=="meeting")
    source.name="Renamed display label"
    source.description="Presentation only"
    assert compiler.compile_world_programs(world)==old


CAPABILITY_CASES=[
    ("resource","grant"),("resource","debit"),("resource","transfer"),
    ("entity","introduce"),("entity","state_change"),("entity","depart"),
    ("social","relationship_change"),("social","membership_change"),("social","authority_change"),
    ("information","introduce"),("information","reveal"),("information","transmit"),
    ("environment","location_state_change"),("environment","modifier_apply"),("environment","modifier_remove"),
    ("opportunity_task","opportunity_open"),("opportunity_task","opportunity_close"),
    ("opportunity_task","task_introduce"),("opportunity_task","objective_change"),
    ("constraint","apply"),("constraint","remove"),("scheduling","schedule"),
    ("scheduling","cancel"),("scheduling","reschedule"),("scheduling","condition_watch"),
]


@pytest.mark.parametrize("family,operation",CAPABILITY_CASES)
def test_every_registered_capability_has_real_static_authority_binding(family,operation):
    from app.compat.legacy_entities import build_legacy_entity_catalog
    from app.services import external_resource_grant as grant,opportunity_rules as op
    from app.services.npl_capability_registry import CAPABILITIES
    from test_director_opportunities import configure
    from test_npl2_entity_lifecycle import fixture as item_world
    from test_npl2_resource_capabilities import transfer_fixture
    from test_external_resource_grant import prepare as grant_world
    from test_npl_resource_debit import debit_world
    assert set(CAPABILITY_CASES)==set(CAPABILITIES)
    if family=="resource":
        if operation=="transfer":
            world,_,request,_=transfer_fixture()
            node={"kind":"effect","id":"e","capability":{
                "family":family,"operation":operation,"version":1,
                "rule_id":"transfer","target":request.target_refs[0].model_dump(mode="json")}}
        else:
            world,_=grant_world() if operation=="grant" else debit_world()
            entity,=grant.definitions(world)
            node=effect("e",family,operation,entity.ref.kind,entity.ref.id,
                        entity.components[grant.CONFIG].schema_version)
    elif family=="entity":
        world,_=item_world()
        node=effect("e",family,operation,"item","ordinary-letter")
    elif family in {"social","information"}:
        world,_=rule_fixture()
        extra={}
        if operation in {"membership_change","authority_change"}:
            extra={"faction":"guild","consent":"consent-event"}
        elif operation in {"reveal","transmit"}:
            extra={"subject":"subject-event"}
        social(world,"effect",operation,"source-event",**extra)
        node=effect("e",family,operation,"npl_social_info","effect")
    elif family in {"environment","opportunity_task"}:
        world,_=rule_fixture()
        if operation in {"opportunity_open","opportunity_close"}:
            configure(world,goal="g2")
        if operation=="opportunity_open":
            node=effect("e",family,operation,"opportunity","slot")
        else:
            if operation=="location_state_change":
                params={"location_id":"port","duration_minutes":30}
            elif operation=="modifier_apply":
                params={"location_id":"port","rule_id":"work","duration_minutes":30}
            elif operation=="modifier_remove":
                environment(world,"old","modifier_apply","old-source",location_id="port",
                            rule_id="work",duration_minutes=30)
                params={"modifier_id":"old"}
            elif operation=="opportunity_close":
                params={"opportunity_id":"slot"}
            elif operation=="task_introduce":
                params={"location_id":"port","goal_id":"g2","task_title":"核查"}
            else:
                params={"goal_id":"g2","goal_status":"suspended"}
            environment(world,"effect",operation,"source-event",**params)
            node=effect("e",family,operation,n04.KIND,"effect")
    else:
        from test_npl2_n05_constraints_scheduling import contract as control
        world,_=rule_fixture()
        if operation=="apply":
            schedule(world,"effect","apply")
        elif operation=="schedule":
            schedule(world,"effect")
        elif operation=="condition_watch":
            schedule(world,"effect","condition_watch",goal_id="g2",goal_status="active")
        else:
            schedule(world,"old","apply" if operation=="remove" else "schedule")
            control(world,"effect",operation,"control-source",target_id="old",
                    **({"delay_minutes":40} if operation=="reschedule" else {}))
        node=effect("e",family,operation,n05.KIND,"effect")
    from app.services.opportunity_rules import protagonist
    raw={"schema_version":2,"program_id":"p","root":"e","nodes":[node],
         "scope":[e.ref.model_dump(mode="json") for e in build_legacy_entity_catalog(world).definitions],
         "audience":[ref("character",protagonist(world).id)],
         "budget":{"effects":1,"horizon_minutes":60},"provenance":"Reviewed operation test"}
    install(world,raw)
    compiled,=compiler.compile_world_programs(world)
    bound,=compiled.dependencies
    assert (bound.family,bound.operation)==(family,operation)
    assert bound.version==node["capability"]["version"]
    assert bound.authority==CAPABILITIES[(family,operation)].authority
    assert bound.scope_keys and len(bound.source_digest)==64


def test_control_cannot_hide_affected_location_outside_scope():
    from test_npl2_n05_constraints_scheduling import contract as control
    world,_=rule_fixture()
    raw=simple(world)
    control(world,"cancel","cancel","cancel-source",target_id="meeting")
    raw["nodes"]=[effect("e","scheduling","cancel",n05.KIND,"cancel")]
    raw["scope"].append(ref(n05.KIND,"cancel"))
    raw["scope"].remove(ref("location","port"))
    install(world,raw)
    with pytest.raises(ValueError,match="out-of-scope"):
        compiler.compile_world_programs(world)


def test_task_condition_is_typed_and_never_assumes_future_task_exists():
    world,state=rule_fixture()
    raw=simple(world)
    raw["conditions"]=[{"kind":"objective","id":"task","owner":ref("character","mira"),
                         "task_id":"future-task","status":"open"}]
    raw["trigger"]="task"
    entry=install(world,raw)
    assert compiler.compile_world_programs(world)
    assert not any(t.id=="future-task" for t in state.tasks)
    entry.components[compiler.CONFIG].data["conditions"][0]["status"]="active"
    with pytest.raises(ValueError,match="task status"):
        compiler.compile_world_programs(world)


def test_actual_unreviewed_saved_creation_and_ephemeral_invalid_ast_refused(offline,monkeypatch):
    from test_f6_exit_matrix import NEUTRAL
    from test_world_review_lifecycle import counts
    world,state=rule_fixture()
    entry=install(world,simple(world))
    before=counts()
    rejected=offline.post("/api/sessions",json={
        "world":world.model_dump(mode="json"),"opening_turn":NEUTRAL.model_dump(mode="json")})
    assert rejected.status_code==409 and "N06" in rejected.text
    assert counts()==before
    payload={"world":world.model_dump(mode="json"),"world_state":state.model_dump(mode="json")}
    options=offline.post("/api/game/action-options",json=payload)
    assert options.status_code==200,options.text
    assert "work" in {o["selection"]["action_id"] for o in options.json()["options"]}
    corrupt=state.model_copy(deep=True)
    corrupt.entity_states.append(EntityState(ref=entry.ref))
    bad={**payload,"world_state":corrupt.model_dump(mode="json")}
    assert offline.post("/api/game/action-options",json=bad).status_code==409
    assert offline.post("/api/game/turn",json={**bad,"player_action":"观察"}).status_code==409
    entry.components[compiler.CONFIG].data["nodes"][0]["capability"]["version"]=2
    bad={**payload,"world":world.model_dump(mode="json")}
    assert offline.post("/api/game/action-options",json=bad).status_code==409
    assert offline.post("/api/game/turn",json={**bad,"player_action":"观察"}).status_code==409
    assert counts()==before
