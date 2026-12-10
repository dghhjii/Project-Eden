"""Player-visible accepted opportunity lifecycle, never a speculative offer."""
from app.services import opportunity_rules as op
from app.services.npl3_life import dead
from app.services.world_profile import resolve_world_profile


def project(world,state,actor,all_information=False):
    if not actor:
        return []
    known={e.id for e in state.events if all_information or actor in e.known_by_character_ids}
    locations={l.id:l.name for l in world.world_bible.locations}
    names={c.id:c.name for c in world.world_bible.characters}
    package=resolve_world_profile(world.world_bible).rule_package
    result=[]
    for definition in op.definitions(world):
        key=definition.ref.id
        entity,spec,rule=op.config_for(world,key)
        record=op.read_record(world,state,key,spec)
        # Opening audience is a validated contract, including after retention.
        if record is None or not all_information and actor not in op.opening_audience(world,spec):
            continue
        available=not dead(world,state,actor) and op.claim_available(world,state,key)
        decline=not dead(world,state,actor) and op.decline_available(world,state,key)
        npc=op.npc_claimed_turn(record)
        refusal=op.declined_turn(record) or op.player_declined_turn(record)
        closed=op.closed_turn(record)
        if record.claimed_turn is not None:
            status="本人已领取"
        elif npc is not None:
            status="已被他人领取"
        elif refusal is not None:
            status="本人已拒绝"
        elif closed is not None:
            status="发行方已关闭" if all_information or record.close_receipt_id in known else "当前不可领取"
        elif op.expired_turn(record) is not None or op.clock(state)>=record.deadline_minute:
            status="已到期"
        elif available:
            status="可领取"
        elif op.is_active(record,state):
            status="当前条件未满足"
        else:
            status="当前不可领取"
        rewards=[]
        if package is not None:
            for effect in rule.success_effects:
                attr=package.attributes.get(effect.attribute)
                rewards.append(f"{attr.label if attr else effect.attribute} {effect.value:+d}" if type(effect.value) is int else f"{attr.label if attr else effect.attribute} {effect.value}")
        result.append({"id":key,"title":rule.label,"name":entity.name,
            "location":locations.get(spec.location_id,spec.location_id),"status":status,
            "deadline_minute":record.deadline_minute,"remaining_minutes":max(0,record.deadline_minute-op.clock(state)),
            "reward":"、".join(rewards) or "无单独数值奖励",
            "condition":"必须处于指定地点并满足当前审核资格；逾期或名额被占用后不可领取。",
            "claim":{"id":op.rule_id(key),"label":rule.label} if available else None,
            "decline":{"id":op.decline_rule_id(key),"label":op.decline_rule_for(world,key).label} if decline else None,
            "claimant":names.get(record.npc_character_id) if npc is not None and (all_information or op.npc_claim_event_id(key,npc) in known) else None})
    return result
