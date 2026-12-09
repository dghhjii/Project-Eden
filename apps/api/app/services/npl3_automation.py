"""NPL3 E19: explicit, bounded automatic choice of an ordinary real action.

No new solver or free progress. F8 eligibility is recomputed on the current
snapshot; the ordinary turn pipeline then owns time, costs, RNG and effects.
"""
from app.domain.entities import EntityRef
from app.schemas import GameTurnRequest,WorldEventRecord
from app.services import npl3_mechanism as m
from app.services.rule_engine import ActionRule
from app.services.world_profile import resolve_world_profile


def supported_rule(world,package,rule_id):
    from app.services.opportunity_rules import is_opportunity_rule
    from app.services.ure_cohort_initialization import is_cohort_promotion_rule
    from app.services.npl_dsl_compiler import activation_plans
    from app.services.task_routing import classify_player_task
    rule=package.actions.get(rule_id)
    if (type(rule) is not ActionRule or not 1<=rule.minutes<=720
            or rule.requires_target or rule.same_location or rule.objective_contest is not None
            or rule.objective_allocation_gate is not None or is_opportunity_rule(world,rule_id)
            or is_cohort_promotion_rule(world,rule_id)
            or any(p.player_rule==rule_id for p in activation_plans(world))):
        return False
    # Reuse the exact existing ordinary-action admission fence. This excludes
    # high-impact actions, ambiguous labels and dedicated authority.
    policy=classify_player_task(GameTurnRequest(world=world,player_action=rule.label))
    return bool(policy.route in {"local","jev"} and policy.candidate is not None
                and policy.candidate.action_id==rule_id)


def validate_spec(world,package,spec):
    if (spec.owner_id!=m.player(world) or spec.trigger.kind!="manual"
            or spec.trigger.cooldown_minutes or spec.attribute_id is not None
            or spec.bundle is not None or spec.modifiers is not None or spec.transferable
            or spec.member_reads or spec.amount.op!="const" or spec.amount.value!=1
            or not spec.auto_rule_ids or len(set(spec.auto_rule_ids))!=len(spec.auto_rule_ids)
            or any(not supported_rule(world,package,key) for key in spec.auto_rule_ids)):
        raise ValueError("automation requires bounded ordinary player rule candidates")


def select(world,state,key,scope):
    """Return one server-derived route, or reject without changing the world."""
    from app.services.npl3_life import dead
    from app.services.npl3_effects import ability_rule_available
    from app.services.structured_actions import action_options,resolve_selection
    entity,spec,_,fp=m.configs(world,state)[key]
    cursor=m.cursor_for(state,entity,fp)
    owner=m.effective_owner(spec,cursor)
    if (spec.authority!="automation" or owner!=m.player(world) or dead(world,state,owner)
            or not cursor.enabled or cursor.retired or m.expires(spec,cursor,state)
            or cursor.count>=spec.max_executions
            or (spec.acquire_event_id is not None and cursor.acquired_turn is None)):
        raise ValueError("automation not active")
    package=resolve_world_profile(world.world_bible).rule_package
    options={o.selection.action_id:o for o in action_options(world,state,scope) if o.target is None}
    for rule_id in spec.auto_rule_ids:
        if rule_id not in options or not supported_rule(world,package,rule_id):
            continue
        if not ability_rule_available(world,state,owner,rule_id):
            continue
        route=resolve_selection(world,state,options[rule_id].selection,scope)
        if (route is not None and route.mode=="local" and route.action_id==rule_id
                and not route.npl_player_program and not route.contest_disengage
                and route.contest_target_key is None and route.npl_player_target is None):
            return route
    raise ValueError("no currently legal automated candidate")


def settle(world,before,after,key,receipts,scope):
    """Independently rebind the original legal choice to an actual F3 receipt."""
    from app.services.state_transition import RuleActionAcceptance
    from app.services.oae_operations import append_receipt
    route=select(world,before,key,scope)
    entity,spec,_,fp=m.configs(world,before)[key]
    cursor=m.cursor_for(before,entity,fp)
    owner=spec.owner_id
    matches=[r for r in receipts if isinstance(r,RuleActionAcceptance)
             and r.rule_id==route.action_id and r.actor_key=="character:"+owner
             and not r.target_keys]
    if len(matches)!=1 or after.turn_index!=before.turn_index+1 or not 0<m.clock(after)-m.clock(before)<=720:
        raise ValueError("automation requires real accepted timed rule receipt")
    receipt=matches[0]
    old={e.id for e in before.events}
    events=[e for e in after.events if e.id==receipt.event_id and e.id not in old]
    if (len(events)!=1 or events[0].model_dump_json()!=receipt.event_json
            or events[0].turn_index!=after.turn_index or events[0].event_type!="rule_action"
            or events[0].actor_ref!=EntityRef(kind="character",id=owner)
            or events[0].source_action_id!=receipt.action_id):
        raise ValueError("automation receipt binding mismatch")
    if m.cursor_for(after,entity,fp)!=cursor:
        raise ValueError("automation cursor changed before settlement")
    ident="npl3-"+m.digest([world.id,key,fp,after.turn_index,-1,receipt.event_id,1])[:48]
    if any(e.id==ident for e in after.events):
        raise ValueError("duplicate automatic action")
    result=after.model_copy(deep=True)
    m._put_cursor(result,entity,cursor.model_copy(update={"count":cursor.count+1,
        "last_turn":after.turn_index,"last_minute":m.clock(after),"last_event_id":ident}))
    outcome={"success":"成功","partial":"部分成功","failure":"未成功"}[receipt.outcome]
    from app.services.npl3_presentation import render,append_disclosure
    event=WorldEventRecord(id=ident,turn_index=result.turn_index,event_type="story_event",
        summary=render(entity,spec,f"自动选择并结算「{route.action_label}」（{outcome}）。"),
        actor_ref=entity.ref,target_refs=[EntityRef(kind="character",id=owner)],
        source_action_id=ident,known_by_character_ids=[owner],caused_by_event_ids=[receipt.event_id],
        day_index=result.day_index,minute_of_day=result.minute_of_day,world_time=result.world_time,
        importance=2)
    append_receipt(result,event)
    append_disclosure(world,result,entity,spec,owner,event)
    m.validate_snapshot(world,result)
    return result
