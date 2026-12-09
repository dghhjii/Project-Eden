"""Explicit player invocation of existing institutional commands."""
from app.domain.entities import EntityRef
from app.schemas import WorldEventRecord


def _parser(family):
    from app.services import urs_transactions as rights, oae2_governance as gov
    from app.services import oae2_authority as auth, oae2_lifecycle as life
    return {"rights":rights.parse_command,"governance":gov.parse_command,
            "authority":auth.parse_command,"organization":life.parse_command}[family]


def validate_spec(world,spec):
    from app.services.npl3_mechanism import player
    action=spec.system_action
    if (action is None or spec.owner_id!=player(world) or spec.trigger.kind!="manual"
            or spec.attribute_id is not None or spec.bundle is not None or spec.modifiers is not None
            or spec.auto_rule_ids is not None or spec.transferable or spec.member_reads
            or spec.amount.op!="const" or spec.amount.value!=1 or action.command!=action.command.strip()
            or _parser(action.family)(action.command) is None):
        raise ValueError("institutional action requires explicit player invocation and existing typed command")


def catalogue(world,state,owner):
    from app.services.npl3_mechanism import player
    from app.services import urs_transactions as rights, oae2_governance as gov, oae2_authority as auth
    if owner!=player(world):
        return []
    result=[]
    for family,choices in (("rights",rights.player_choices),("governance",gov.player_choices),
                           ("authority",auth.player_choices)):
        for choice in choices(world,state):
            if _parser(family)(choice.label) is not None:
                result.append({"family":family,"command":choice.label})
    return result[:16]


def execute(world,before,baseline,key,*,scope):
    from app.services import npl3_mechanism as m
    from app.services.state_transition import StateTransitionService as F3
    from app.services.oae_operations import append_receipt
    from app.services.npl3_life import dead
    from app.services.npl3_presentation import render,append_disclosure
    entity,spec,_,fp=m.configs(world,before)[key]
    validate_spec(world,spec)
    cursor=m.cursor_for(before,entity,fp)
    owner=m.effective_owner(spec,cursor)
    if (owner!=m.player(world) or dead(world,before,owner) or not cursor.enabled or cursor.retired
            or m.expires(spec,cursor,baseline) or cursor.count>=spec.max_executions
            or spec.acquire_event_id is not None and cursor.acquired_turn is None
            or cursor.count and m.clock(baseline)-cursor.last_minute<spec.trigger.cooldown_minutes
            or baseline.turn_index!=before.turn_index+1 or m.clock(baseline)!=m.clock(before)):
        raise ValueError("institutional mechanism unavailable")
    command=spec.system_action.command
    family=spec.system_action.family
    if family=="rights":
        after,source=F3.apply_urs_rights(world,before,baseline,player_action=command)
    elif family=="governance":
        after,source=F3.apply_oae2_governance(world,before,baseline,scope=scope,player_action=command)
    elif family=="authority":
        after,source=F3.apply_oae2_authority(world,before,baseline,player_action=command)
    else:
        after,source=F3.apply_oae2_lifecycle(world,before,baseline,player_action=command)
    if (source is None or source.turn_index!=baseline.turn_index or owner not in source.known_by_character_ids
            or m.cursor_for(after,entity,fp)!=cursor):
        raise ValueError("owning system rejected action")
    ident="npl3-"+m.digest([world.id,key,fp,after.turn_index,-1,source.id,1])[:48]
    if any(e.id==ident for e in after.events):
        raise ValueError("duplicate institutional action")
    result=after.model_copy(deep=True)
    m._put_cursor(result,entity,cursor.model_copy(update={"count":cursor.count+1,"last_turn":after.turn_index,
        "last_minute":m.clock(after),"last_event_id":ident}))
    event=WorldEventRecord(id=ident,turn_index=result.turn_index,event_type="story_event",
        summary=render(entity,spec,source.summary),actor_ref=entity.ref,
        target_refs=[EntityRef(kind="character",id=owner)],source_action_id=ident,
        known_by_character_ids=[owner],caused_by_event_ids=[source.id],world_time=result.world_time,
        day_index=result.day_index,minute_of_day=result.minute_of_day)
    append_receipt(result,event)
    append_disclosure(world,result,entity,spec,owner,event)
    m.validate_snapshot(world,result)
    return result
