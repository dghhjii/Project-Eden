"""Real NPL3 lineage aggregates; authored relationships never infer kin from prose."""
import pytest
from app.domain.entities import EntityDefinition, EntityRef, EntityProvenance, ComponentInstance
from app.services.state_engine import create_initial_world_state
from app.services.state_transition import StateTransitionService, migrate_world_state
from app.services import npl3_mechanism as m, npl3_lineage as k
from test_npl3_effects import world_case, bundle, configure, use, mods
from test_npl3_mechanism import case, step, configuration, const, SCOPE, balance


def edge(parent, child, reads=(), visible=False):
    return EntityDefinition(ref=EntityRef(kind=k.KIND,id=parent+"-"+child),name="审核亲属",
        provenance=EntityProvenance(note="Synthetic reviewed parentage"),
        components={k.CONFIG:ComponentInstance(type_id=k.CONFIG,data={
            "parent_id":parent,"child_id":child,"ancestor_read_attributes":list(reads),
            "visible_to_ancestors":visible})})


def authored(key, spec):
    return EntityDefinition(ref=EntityRef(kind=m.KIND,id=key),name=key,
        provenance=EntityProvenance(note="Synthetic reviewed mechanism"),
        components={m.CONFIG:ComponentInstance(type_id=m.CONFIG,data=spec)})


def selector(kind, attr=None):
    return {"op":"select","selector":{"kind":kind},"aggregate":"sum" if attr else "count",
            **({"key":attr} if attr else {})}


def test_lineage_dedup_visibility_and_cycle():
    world,_=world_case()
    world.world_bible.entities=[edge("hero","mira",["skill"]),
                               edge("mira","worker",["skill"],True),
                               edge("hero","worker",["skill"])]
    state=create_initial_world_state(world)
    assert [r.id for r in m.select_refs(world,state,"hero",m.ScopeSelector(kind="children"))]==["mira","worker"]
    assert m.evaluate(m.Expression.model_validate(selector("descendants")),world,state,"hero")==2
    world.world_bible.entities.pop()
    assert m.evaluate(m.Expression.model_validate(selector("children")),world,state,"hero")==1
    assert m.evaluate(m.Expression.model_validate(selector("descendants")),world,state,"hero")==2
    world.world_bible.entities[1]=edge("mira","worker",["skill"],False)
    assert m.evaluate(m.Expression.model_validate(selector("descendants")),world,state,"hero")==1
    world.world_bible.entities.append(edge("worker","hero"))
    with pytest.raises(ValueError, match="cyclic"):
        create_initial_world_state(world)


def test_real_child_growth_drives_authorized_parent_effect_and_modifier():
    world,_=world_case()
    inherited={"op":"mul","args":[selector("descendants","skill"),const(2)]}
    spec=bundle(effects=[{"kind":"credit","attribute":"money","amount":inherited}])
    spec["member_reads"]=["skill"]
    mod=mods({"rule_id":"train","slot":"success_effects.0.value","mode":"add",
              "amount":selector("children","skill")})
    mod["member_reads"]=["skill"]
    child={"owner_id":"mira","attribute_id":"skill","authority":"external_grant","max_delta":3,
           "amount":const(3),"trigger":{"kind":"period","period_minutes":1440,"phase_minute":495}}
    world.world_bible.entities=[edge("hero","mira",["skill"]),authored("child-growth",child),
                               authored("inherit",spec),authored("inherit-modifier",mod)]
    state=create_initial_world_state(world)
    end=step(world,state)
    grown=m.apply_due(world,state,end)
    assert grown.entity_attributes["character:mira"]["skill"]==3
    after, view=StateTransitionService.apply_npl3_command(world,grown,"机制 inherit 使用",scope=SCOPE)
    assert view and balance(after)==26
    assert after.entity_attributes["character:mira"]["skill"]==3
    trained=step(world,after,train=True)
    assert trained.entity_attributes["character:hero"]["skill"]==4
    assert migrate_world_state(world,trained.model_dump(mode="json"))[0]==trained


def test_kinship_does_not_grant_private_read_by_itself():
    world,_=world_case()
    world.world_bible.entities=[edge("hero","mira")]
    state=create_initial_world_state(world)
    spec=bundle(effects=[{"kind":"credit","attribute":"skill","amount":selector("children","skill")}])
    spec["member_reads"]=["skill"]
    denied,view=StateTransitionService.apply_npl3_command(world,state,configuration("private",spec),scope=SCOPE)
    assert denied==state and view is None
    world.world_bible.entities.append(authored("reviewed",spec))
    state=create_initial_world_state(world)
    denied,view=StateTransitionService.apply_npl3_command(world,state,"机制 reviewed 使用",scope=SCOPE)
    assert denied==state and view is None


def test_runtime_reviewed_parentage_activates_real_selectors_and_feedback():
    from app.schemas import WorldEventRecord
    from test_npl3_growth import grant,feedback
    world,_=world_case()
    pending=edge("hero","mira",["skill"])
    pending.components[k.CONFIG].data["recognition_event_id"]="parentage-proof"
    world.world_bible.entities=[pending,grant("mira",8),feedback("hero")]
    state=create_initial_world_state(world)
    assert m.evaluate(m.Expression.model_validate(selector("children")),world,state,"hero")==0
    spec=bundle(effects=[{"kind":"lineage_recognize","template_id":pending.ref.id}])
    state=configure(world,state,"recognize",spec)
    assert use(world,state,"recognize")== (state,None)
    state.events.append(WorldEventRecord(id="parentage-proof",turn_index=0,summary="审核的亲属证明",known_by_character_ids=["worker"]))
    assert use(world,state,"recognize")== (state,None)
    state.events[-1].known_by_character_ids=["hero"]
    recognized,view=use(world,state,"recognize")
    assert view and m.evaluate(m.Expression.model_validate(selector("children")),world,recognized,"hero")==1
    assert use(world,recognized,"recognize")== (recognized,None)
    assert migrate_world_state(world,recognized.model_dump(mode="json"))[0]==recognized
    after=m.apply_due(world,recognized,step(world,recognized))
    assert after.entity_attributes["character:mira"]["skill"]==8
    assert after.entity_attributes["character:hero"]["skill"]==4
    assert migrate_world_state(world,after.model_dump(mode="json"))[0]==after
