"""NPL3.1: bounded read/accepted-event adapters over existing owner services.

No authority is granted by a query or event. No independent ledger, clock,
mutable configuration or arbitrary event dispatch. Old definitions are unchanged.
"""
from app.domain.entities import EntityRef

EVENT_TYPES = ("organization_lifecycle", "governance_resolution",
               "rights_settlement", "market_trade")
RIGHTS = ("ownership", "revenue", "vote", "root_authority", "use")
RIGHT_METRICS = (*RIGHTS, "ownership_bp", "revenue_bp", "vote_bp")


def validate_right_metric(world, scope, key):
    if key not in RIGHT_METRICS or not any(f.id == scope for f in world.world_bible.factions):
        raise ValueError("unknown reviewed rights metric or organization")


def right_metric(world, state, owner, scope, key):
    from app.services import urs_rights as u
    from app.services.npl3_spawn import project_world
    world = project_world(world,state)
    validate_right_metric(world, scope, key)
    holder = EntityRef(kind="character", id=owner)
    target = EntityRef(kind="faction", id=scope)
    if key.endswith("_bp"):
        # Only the holder's own direct interest, not a private ownership graph.
        fraction = u.direct_fraction(world,state,holder,target,key[:-3])
        return fraction.numerator * 10000 // fraction.denominator
    return int(u.has_right(world,state,holder,target,key))


def catalogue(world, state, owner):
    from app.services import ame_market as ame, urs_rights as u
    holder = EntityRef(kind="character",id=owner)
    markets=[]
    # The same runtime authorization as the actual metric, not a new read grant.
    for key,(entity,_,_,_) in sorted(ame.configurations(world).items()):
        try:
            ame.metric(world,state,owner,key,"price")
        except (ValueError,KeyError,StopIteration):
            continue
        markets.append({"id":key,"name":entity.name,"metrics":sorted(ame.METRICS)})
    rights={}
    for _,spec in u.current_entries(world,state).values():
        if spec.target.kind != "faction" or not any(h.holder==holder for h in spec.holders):
            continue
        metrics=rights.setdefault(spec.target.id,set())
        metrics.update(spec.rights)
        if spec.mode!="eligibility":
            metrics.update(r+"_bp" for r in spec.rights if r in {"ownership","revenue","vote"})
    return {"markets":markets,
            "own_rights":[{"organization":key,"metrics":sorted(values)} for key,values in sorted(rights.items())],
            "event_types":list(EVENT_TYPES),
            "event_effects":["external_grant","external_debit"],
            "event_semantics":"once per accepted turn, known exact receipt, no event backlog"}


def _source_ids(world, state, owner, kind):
    # Use existing typed source records; a narrative event label/prefix is
    # insufficient. StateTransitionService owns the accepted snapshot.
    from app.services.npl3_spawn import project_world
    world=project_world(world,state)
    if kind=="organization_lifecycle":
        from app.services import oae2_lifecycle as lifecycle
        return {lifecycle._event_id(r) for r in lifecycle.records(state) if r.turn==state.turn_index}
    if kind=="governance_resolution":
        from app.services import oae2_governance as gov
        return {gov.identity(r) for r in gov.records(state)
                if r.turn==state.turn_index and r.kind=="resolution"}
    if kind=="rights_settlement":
        from app.services import urs_transactions as tx
        _,_,journals=tx._read(world,state)
        return {tx._event_id(key,r) for key,rows in journals.items() for r in rows
                if r.turn==state.turn_index and r.settled and r.reset is None}
    if kind=="market_trade":
        from app.services import ame_market as ame
        result=set()
        for entity,spec,_,fp in ame.configurations(world,state).values():
            last=ame._pool(state,entity,spec,fp).last
            if (last is not None and last.turn==state.turn_index
                    and any(owner in trade.audience for trade in last.trades.values())):
                result.add(ame._event_id(world,entity,last.period))
        return result
    raise ValueError("unsupported system event listener")


def accepted_source(world, previous, state, owner, kind, cursor):
    """At most one exact event per turn. Permit the preceding accepted turn
    for late AME/URS settlement, not a history scan or retroactive payout."""
    from app.services.oae_operations import clock
    gate=max(cursor.last_turn,cursor.acquired_turn or 0,cursor.transfer_turn or 0)
    retained={e.id:e for e in state.events}
    fresh=set()
    for snapshot in (state,previous):
        if snapshot.turn_index<=gate:
            continue
        for event in snapshot.events:
            if (event.turn_index!=snapshot.turn_index or event.id not in retained
                    or retained[event.id]!=event or event.source_action_id!=event.id
                    or owner not in event.known_by_character_ids):
                continue
            # For a late event, never reward a mechanism created in or after
            # its source minute; current-turn events are prospective.
            if snapshot is previous and clock(previous)<=cursor.created_minute:
                continue
            fresh.add(event.id)
    if not fresh:
        return None
    valid=set()
    for snapshot in (state,previous):
        if snapshot.turn_index>gate:
            valid.update(_source_ids(world,snapshot,owner,kind))
    return min(fresh & valid,default=None)
