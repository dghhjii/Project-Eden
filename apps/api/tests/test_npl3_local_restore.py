"""Bounded local attribute checkpoint/restore over the existing F3 state store."""
import pytest
from app.domain.entities import EntityDefinition, EntityRef, ComponentInstance, EntityProvenance
from app.services.npl3_effects import CHECKPOINT, AttributeCheckpoint, _restorable_attribute
from app.services.npl3_mechanism import validate_snapshot
from app.services.state_transition import migrate_world_state
from app.services.world_profile import resolve_world_profile
from test_npl3_effects import world_case, bundle, configure, use
from test_npl3_mechanism import step as advance


def test_actual_skill_checkpoint_restore_is_one_shot_and_migrates():
    world,state=world_case()
    capture=bundle(effects=[{"kind":"snapshot_attribute","attribute":"skill","checkpoint_id":"before-training"}])
    restore=bundle(effects=[{"kind":"restore_attribute","attribute":"skill","checkpoint_id":"before-training",
        "checkpoint_source_id":"live-capture"}])
    state=configure(world,state,"capture",capture)
    state=configure(world,state,"restore",restore)
    before=state.entity_attributes["character:hero"]["skill"]
    captured,view=use(world,state,"capture")
    assert view and captured.entity_attributes["character:hero"]["skill"]==before
    row=next(r for r in captured.entity_states if CHECKPOINT in r.components)
    record=AttributeCheckpoint.model_validate(row.components[CHECKPOINT].data)
    assert record.value==before and record.source_mechanism_id=="live-capture"
    trained=advance(world,captured,minutes=15,train=True)
    assert trained.entity_attributes["character:hero"]["skill"]==before+1
    restored,view=use(world,trained,"restore")
    assert view and restored.entity_attributes["character:hero"]["skill"]==before
    row=next(r for r in restored.entity_states if r.ref==row.ref)
    used=AttributeCheckpoint.model_validate(row.components[CHECKPOINT].data)
    assert used.consumed_turn==restored.turn_index and used.consumer_mechanism_id=="live-restore"
    assert row.ref in next(e for e in restored.events if e.id==used.consume_receipt).target_refs
    assert migrate_world_state(world,restored.model_dump(mode="json"))[0]==restored
    unchanged,view=use(world,restored,"restore")
    assert view is None and unchanged==restored


def test_checkpoint_cannot_restore_money_costs_or_life_account():
    world,_=world_case()
    world.world_bible.mechanics["actions"]["buy"]={
        "label":"购买","minutes":1,"success_percent":100,
        "costs":[{"role":"actor","attribute":"money","op":"add","value":-5}]}
    package=resolve_world_profile(world.world_bible).rule_package
    with pytest.raises(ValueError):
        _restorable_attribute(world,package,"money")
    world.world_bible.entities.append(EntityDefinition(
        ref=EntityRef(kind="life_policy",id="hero-life"),name="生命",
        provenance=EntityProvenance(note="Synthetic life"),
        components={"eden_npl3_life_policy":ComponentInstance(type_id="eden_npl3_life_policy",
            data={"owner_id":"hero","health_attribute":"skill","initial_age_years":20,"lifespan_years":80})}))
    with pytest.raises(ValueError):
        _restorable_attribute(world,package,"skill")


def test_checkpoint_tampering_is_rejected():
    world,state=world_case()
    state=configure(world,state,"capture",bundle(effects=[{
        "kind":"snapshot_attribute","attribute":"skill","checkpoint_id":"tamper"}]))
    captured,view=use(world,state,"capture")
    assert view
    row=next(r for r in captured.entity_states if CHECKPOINT in r.components)
    row.components[CHECKPOINT].data["value"]+=1
    with pytest.raises(ValueError):
        validate_snapshot(world,captured)


def test_checkpoint_direct_candidate_surfaces_rejection():
    from app.schemas import StateDelta
    from app.services.state_transition import StateTransitionService
    from app.services.npl3_mechanism import configs, _proposal, candidate_state
    from app.compat.legacy_entities import validate_extension_entity_states
    from test_npl3_mechanism import SCOPE
    world,state=world_case()
    state=configure(world,state,"capture",bundle(effects=[{
        "kind":"snapshot_attribute","attribute":"skill","checkpoint_id":"direct"}]))
    baseline=StateTransitionService.apply_with_outcome(world,state,StateDelta(time_advance_minutes=0),
        state.turn_index+1,player_action="机制 live-capture 使用",replay_scope=SCOPE)
    assert baseline.status=="accepted",baseline.warnings
    config=configs(world,baseline.state)["live-capture"]
    proposal=_proposal(world,state,baseline.state,"live-capture",config,manual="live-capture",scope=SCOPE)
    assert proposal is not None
    expected,event=candidate_state(world,state,baseline.state,proposal,manual="live-capture",scope=SCOPE)
    assert event is not None
    validate_extension_entity_states(world,expected)
