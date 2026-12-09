"""Reviewed passive NPL3 slots consumed by existing AME/OAE local decisions.
They modify willingness/perceived gain, never objective receipts, permissions,
actual consent, market cash/stock, political votes or the F6 goal itself.
"""
SLOTS={
    "system.market.quantity_bp":10000,
    "system.market.gain_bp":20000,
    "system.organization.opportunity_gain_bp":20000,
    "system.organization.order_gain_bp":20000,
    "system.organization.campaign_gain_bp":20000,
}


def _order_consumer(world,scope):
    from app.services.oae2_order_opportunity import _configurations
    return any(scope in {spec.seller_faction,spec.buyer_faction}
               for _,spec,_,_,_,_ in _configurations(world).values())


def validate_modifier(world,spec,modifier):
    from app.services import ame_market as ame
    from app.services.oae_organization import policies
    if (modifier.slot not in SLOTS or modifier.amount.op!="const"
            or modifier.amount.unit is not None or type(modifier.amount.value) is not int
            or abs(modifier.amount.value)>100000):
        raise ValueError("system incentive requires bounded literal and registered consumer")
    if modifier.slot.startswith("system.market."):
        if modifier.rule_id not in ame.configurations(world):
            raise ValueError("unknown reviewed market modifier target")
    else:
        policy=policies(world).get(modifier.rule_id)
        if policy is None:
            raise ValueError("unknown reviewed organization modifier target")
        if modifier.slot.endswith("opportunity_gain_bp") and not policy.opportunities:
            raise ValueError("no reviewed opportunity consumer")
        if modifier.slot.endswith("order_gain_bp") and not _order_consumer(world,modifier.rule_id):
            raise ValueError("no reviewed standing order consumer")
        if modifier.slot.endswith("campaign_gain_bp") and not policy.campaign:
            raise ValueError("no reviewed F6 campaign consumer")


def scaled(world,state,owner,scope,slot,base):
    if type(base) is not int or base<=0:
        return base
    from app.services import npl3_mechanism as m
    from app.services.npl3_modifiers import stack
    # No extra work on the old path except one bounded definition scan.
    raw=m.definitions(world,state)
    if not any(
        isinstance(x,dict) and x.get("slot")==slot and x.get("rule_id")==scope
        for item in raw if m.CONFIG in item.components
        for x in (item.components[m.CONFIG].data.get("modifiers") or [])
    ):
        return base
    entries=[]
    for key,(entity,spec,_,fp) in sorted(m.configs(world,state).items()):
        if spec.authority!="modifier":
            continue
        cursor=m.cursor_for(state,entity,fp)
        if m.effective_owner(spec,cursor)!=owner or not cursor.enabled or cursor.retired or m.expires(spec,cursor,state):
            continue
        for index,modifier in enumerate(spec.modifiers):
            if modifier.slot==slot and modifier.rule_id==scope:
                entries.append((key,index,modifier,modifier.amount.value))
    if not entries:
        return base
    try:
        factor=stack(10000,0,SLOTS[slot],entries)
    except ValueError:
        # Conflicting caps do not grant an advantageous modifier or halt time.
        return base
    return base*factor//10000


def catalogue(world,state,owner):
    from app.services import ame_market as ame
    from app.services.oae_organization import policies,organization_roster
    output=[]
    for key,(entity,spec,_,_) in sorted(ame.configurations(world,state).items()):
        if any(t.actor==owner and t.unit_value is not None for t in spec.traders):
            output.extend({"rule_id":key,"slot":slot,"base_bp":10000,"max_bp":cap}
                for slot,cap in SLOTS.items() if slot.startswith("system.market."))
    for key,policy in sorted(policies(world).items()):
        if owner not in organization_roster(world,state,key)[0]:
            continue
        for slot,cap in SLOTS.items():
            if not slot.startswith("system.organization."):
                continue
            if slot.endswith("opportunity_gain_bp") and not policy.opportunities:
                continue
            if slot.endswith("order_gain_bp") and not _order_consumer(world,key):
                continue
            if slot.endswith("campaign_gain_bp") and not policy.campaign:
                continue
            output.append({"rule_id":key,"slot":slot,"base_bp":10000,"max_bp":cap})
    return output[:64]
