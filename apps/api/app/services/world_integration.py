"""WSI01: ordered, bounded market and institutional settlement.

No new clock, balances, event store or model calls. Keep AME the last writer
and preserve each subsystem's existing F3/CAS exact-replay boundary.
"""
from app.services import ame_market


def _rights(world,before,state):
    from app.services.state_transition import StateTransitionService as F3
    out,event=F3.apply_urs_capital(world,before,state)
    return (out,event) if event is not None else F3.apply_urs_rights(world,before,state)


def _canonical(state,market_parties):
    # AME's existing _store moves replaced pool rows to the end. Its _change
    # also stamps last_updated_turn on inventory writes. Reversing exact net
    # quantities cannot recover that non-economic presentation timestamp.
    # Neither URS nor AME uses this timestamp as authority. Normalize it only
    # for parties with an accepted market receipt, never their balances,
    # membership, resources, knowledge or other state.
    return state.model_copy(update={
        "entity_states":sorted(state.entity_states,key=lambda row:row.ref.storage_key),
        "faction_states":[row.model_copy(update={"last_updated_turn":0})
            if row.faction_id in market_parties else row for row in state.faction_states],
    })


def validate_economic_tail(world,before,after):
    from app.services.urs_transactions import validate_continuation as rights
    from app.services.urs_capital import validate_continuation as capital
    ame_market.validate_continuation(world,before,after)
    candidate=ame_market.before_market_for_rights(world,before,after)
    rights(world,before,candidate)
    capital(world,before,candidate)


def settle_economic_tail(world,before,state):
    from app.services.state_transition import StateTransitionService as F3
    from app.services.rule_engine import RuleError

    # Preserve the old exact result if no legal joint settlement exists.
    market=F3.apply_ame_market_periods(world,before,state)
    if market==state:
        return _rights(world,before,state)
    institutional,event=_rights(world,before,state)
    if event is None:
        return market,None
    try:
        combined=F3.apply_ame_market_periods(world,before,institutional)
        if combined==institutional:
            return market,None
        # All markets that settled on the original path must still settle.
        # Balances/quantities can differ because the earlier legal transfer
        # changed purchasing power, but no due market may be dropped.
        _,_,original_pools,original_keys=ame_market._reverse_settlement(world,before,market)
        _,_,combined_pools,combined_keys=ame_market._reverse_settlement(world,before,combined)
        if original_keys!=combined_keys or any(
            original_pools[k].last.period!=combined_pools[k].last.period for k in original_keys):
            return market,None
        reconstructed=ame_market.before_market_for_rights(world,before,combined)
        market_parties={fid for key in combined_keys
                        for fid in combined_pools[key].last.changes}
        if _canonical(reconstructed,market_parties)!=_canonical(institutional,market_parties):
            return market,None
        validate_economic_tail(world,before,combined)
        return combined,event
    except (ValueError,TypeError,KeyError,AttributeError,StopIteration,RuleError):
        return market,None



def reconcile_local_command(world,before,state):
    """Feed accepted zero-time facts to F7/N09, not the periodic scheduler."""
    from app.schemas import StateDelta
    from app.services.narrative_consistency import newly_accepted_event_ids
    from app.services.state_transition import StateTransitionService as F3
    events=newly_accepted_event_ids(before,state)
    if not events:
        return state, []
    updated,warnings=F3.apply_story_thread_reconciliation(
        world,before,state,StateDelta(time_advance_minutes=0),(),
        frozenset(),events,defer_npl_reconciliation=True)
    updated,process_warnings=F3.apply_npl_program_instance_reconciliation(
        world,before,updated,())
    return updated,list(warnings)+list(process_warnings)
