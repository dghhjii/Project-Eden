"""Actual child growth, same-turn aggregation, no replay or feedback recursion."""
from app.services import npl3_mechanism as m
from app.services.state_engine import create_initial_world_state
from app.services.state_transition import migrate_world_state
from test_npl3_effects import world_case
from test_npl3_lineage import edge,authored
from test_npl3_mechanism import const,step


def grant(owner,n):
    return authored(owner+"-grow",{"owner_id":owner,"attribute_id":"skill","authority":"external_grant",
        "max_delta":n,"amount":const(n),
        "trigger":{"kind":"period","period_minutes":1440,"phase_minute":495}})


def feedback(owner,scope="children",attribute="skill"):
    return authored(owner+"-feedback",{"owner_id":owner,"attribute_id":attribute,"authority":"external_grant",
        "max_delta":100,"member_reads":[attribute],
        "amount":{"op":"div","args":[{"op":"descendant_delta","key":attribute,"selector":{"kind":scope}},const(2)]},
        "trigger":{"kind":"event","event_type":"descendant_growth"}})


def test_multiple_actual_sources_and_no_replay():
    world,_=world_case()
    world.world_bible.entities=[edge("hero","mira",["skill"]),edge("hero","worker",["skill"]),
                               grant("mira",3),grant("worker",5),feedback("hero")]
    before=create_initial_world_state(world)
    end=step(world,before)
    after=m.apply_due(world,before,end)
    assert after.entity_attributes["character:mira"]["skill"]==3
    assert after.entity_attributes["character:worker"]["skill"]==5
    assert after.entity_attributes["character:hero"]["skill"]==4
    event=next(e for e in after.events if e.actor_ref and e.actor_ref.id=="hero-feedback")
    assert len(event.caused_by_event_ids)==2 and event.known_by_character_ids==["hero"]
    assert m.apply_due(world,before,after)==after
    assert migrate_world_state(world,after.model_dump(mode="json"))[0]==after
    next_turn=step(world,after)
    assert m.apply_due(world,after,next_turn).entity_attributes["character:hero"]["skill"]==4


def test_descendant_feedback_does_not_recursively_feed_ancestor():
    world,_=world_case()
    world.world_bible.entities=[edge("hero","mira",["skill"]),
        edge("mira","worker",["skill"],True),grant("worker",8),
        feedback("hero","descendants"),feedback("mira")]
    before=create_initial_world_state(world)
    after=m.apply_due(world,before,step(world,before))
    assert after.entity_attributes["character:mira"]["skill"]==4
    assert after.entity_attributes["character:hero"]["skill"]==4


def test_unreviewed_child_growth_not_disclosed_or_rewarded():
    world,_=world_case()
    world.world_bible.entities=[edge("hero","mira"),grant("mira",8),feedback("hero")]
    before=create_initial_world_state(world)
    after=m.apply_due(world,before,step(world,before))
    assert after.entity_attributes["character:mira"]["skill"]==8
    assert after.entity_attributes["character:hero"]["skill"]==0
