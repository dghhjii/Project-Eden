"""Actual child growth, same-turn aggregation, no replay or feedback recursion."""
from app.services import npl3_mechanism as m
from app.services.state_engine import create_initial_world_state
from app.services.state_transition import migrate_world_state
from test_npl3_effects import world_case
from test_npl3_lineage import edge,authored
from test_npl3_mechanism import const,step
from test_local_npc_behavior import offline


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


def group_feedback(owner="hero",faction="guild"):
    return {"owner_id":owner,"authority":"external_grant","attribute_id":"skill",
        "max_delta":100,"member_reads":["skill"],
        "amount":{"op":"div","args":[{"op":"member_delta","key":"skill",
                    "selector":{"kind":"organization_members","id":faction}},const(2)]},
        "trigger":{"kind":"event","event_type":"member_growth"}}


def test_actual_organization_growth_uses_membership_and_excludes_other_faction():
    from test_npl3_orders import case
    world,_=case()
    world.world_bible.entities.extend([grant("hero",3),grant("worker",8),grant("mira",10),
        authored("org-feedback",group_feedback())])
    before=create_initial_world_state(world)
    after=m.apply_due(world,before,step(world,before))
    assert after.entity_attributes["character:worker"]["skill"]==8
    assert after.entity_attributes["character:mira"]["skill"]==10
    assert after.entity_attributes["character:hero"]["skill"]==7
    event=next(e for e in after.events if e.actor_ref and e.actor_ref.id=="org-feedback")
    assert event.known_by_character_ids==["hero"]
    assert len(event.caused_by_event_ids)==1
    source=next(e for e in after.events if e.id==event.caused_by_event_ids[0])
    assert source.actor_ref.id=="worker-grow"
    assert m.apply_due(world,before,after)==after
    assert migrate_world_state(world,after.model_dump(mode="json"))[0]==after


def test_group_growth_requires_reviewed_current_office_and_does_not_recurse():
    from test_npl3_orders import case
    from app.services.oae_organization import CONFIG
    world,_=case()
    world.world_bible.mechanics[CONFIG]["organizations"]["guild"]["offices"]["manager"]["actions"]=["trade"]
    world.world_bible.entities.extend([grant("worker",8),authored("org-feedback",group_feedback())])
    before=create_initial_world_state(world)
    after=m.apply_due(world,before,step(world,before))
    assert after.entity_attributes["character:worker"]["skill"]==8
    assert after.entity_attributes["character:hero"]["skill"]==0
    # Cross-family feedback shares the same one-pass receipt list: a member's
    # derived feedback is not itself a new eligible growth source.
    world,_=case()
    world.world_bible.entities.extend([edge("worker","mira",["skill"]),grant("mira",8),
        feedback("worker"),authored("org-feedback",group_feedback())])
    before=create_initial_world_state(world)
    after=m.apply_due(world,before,step(world,before))
    assert after.entity_attributes["character:worker"]["skill"]==4
    assert after.entity_attributes["character:hero"]["skill"]==0


def test_saved_natural_language_group_growth_and_real_order_catalogue(offline,monkeypatch):
    import json
    from types import SimpleNamespace
    from app import main as api
    from app.schemas import StateDelta,CacheMetrics
    from app.repositories.sessions import create_session,get_session
    from app.services import npl3_configuration as design
    from test_npl3_configuration import FakeJev
    from test_npl3_orders import case
    from test_npl3_mechanism import OPENING
    world,_=case()
    world.world_bible.entities.extend([grant("worker",8),grant("mira",10),
        authored("read-authority",{"owner_id":"hero","authority":"external_grant",
            "attribute_id":"skill","max_delta":1,"member_reads":["skill"],
            "amount":const(1),"trigger":{"kind":"manual"}})])
    class Planner(FakeJev):
        async def evaluate(self,context,questions):
            catalogue=context["catalogue"]
            contract=next(row for row in catalogue["reviewed_templates"] if row["id"]=="contract")
            assert contract["kind"]=="purchase_contract" and contract["max_quantity"]==4
            assert contract["seller_faction"]=="guild" and contract["buyer_authorized"]
            assert [o["id"] for o in catalogue["organizations"]]==["guild"]
            assert catalogue["organizations"][0]["member_growth_eligible"]
            assert catalogue["member_reads"]==["skill"]
            assert "secret" not in json.dumps(catalogue,ensure_ascii=False)
            return await super().evaluate(context,questions)
    planner=Planner({"status":"exact","spec_json":json.dumps(group_feedback()),
        "explanation":"成员真实增长的一半反馈给玩家。","differences":[]})
    monkeypatch.setattr(api,"JevClient",lambda:planner)
    monkeypatch.setattr(design,"check_runtime_budget",lambda *a,**k:SimpleNamespace(allowed=True,estimated_cost_usd=.01))
    async def story(*args,**kwargs):
        return OPENING,StateDelta(time_advance_minutes=15),"local-fallback",CacheMetrics()
    monkeypatch.setattr(api,"direct_story_turn",story)
    sid=create_session(world,OPENING)["session_id"]
    base=f"/api/sessions/{sid}"
    before=get_session(sid)["world_state"]
    reply=offline.post(base+"/mechanisms/design",json={"key":"sect-growth","text":"宗门成员真实技能增量的一半反馈给我"})
    assert reply.status_code==200,reply.text
    offer=reply.json()["offer"]
    assert offer and offer["configuration"]["trigger"]["event_type"]=="member_growth"
    assert get_session(sid)["world_state"]==before and planner.calls==1
    confirm=offline.post(base+"/turns",json={"player_action":offer["command"]})
    assert confirm.status_code==200,confirm.text
    reply=offline.post(base+"/turns",json={"player_action":f"界面行动 {confirm.json()['turn_index']} 等待 15","director_preference":"no_intervention"})
    assert reply.status_code==200,reply.text
    after=get_session(sid)["world_state"]
    assert after.entity_attributes["character:hero"]["skill"]==4
    assert after.entity_attributes["character:worker"]["skill"]==8
    assert after.entity_attributes["character:mira"]["skill"]==10
    panel=offline.get(base+"/mechanisms").json()
    assert next(x for x in panel["items"] if x["key"]=="live-sect-growth")["count"]==1
    assert migrate_world_state(world,after.model_dump(mode="json"))[0]==after
