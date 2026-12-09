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



def apply_organization_tail(world,before,state,*,scope):
    """One shared, ordered OAE2 scheduling pass for accepted game intervals."""
    from app.services.state_transition import StateTransitionService as F3
    from app.services.oae2_batch import apply_due as economic_batch
    from app.services.oae2_politics import apply_due as politics
    state,_=F3.apply_oae2_authority(world,before,state)
    state=economic_batch(world,before,state,scope=scope)
    state,_=F3.apply_oae2_governance(world,before,state,scope=scope)
    state,_=F3.apply_oae2_campaign(world,before,state,scope=scope)
    state,_=F3.apply_oae2_lifecycle(world,before,state)
    state,_=F3.apply_oae2_membership(world,before,state)
    return politics(world,before,state,scope=scope)


def settle_recipe_wait(world,before,state,*,scope,receipts,event_id):
    """Shared deterministic F3 and saved-composition replay for the NPC wait.

    The trusted recipe already advanced the only game clock and wrote its
    accepted result. Apply ordinary bounded consequences, then F7/N09/N10
    projections. Never infer goal progress or request another provider.
    """
    from app.schemas import StateDelta
    from app.services.state_transition import StateTransitionService as F3
    from app.services.narrative_consistency import newly_accepted_event_ids
    from app.services.opportunity_rules import clock
    from app.services import npl_dsl_compiler as compiler, npl_composition_executor as composition
    from app.services.npl3_mechanism import apply_due as mechanisms
    from app.services.oae_operations import apply_due as shifts
    from app.services.npl_social_information import proposals_for as social
    from app.services.npl_environment_task import proposals_for as environment
    from app.services.npl_constraints_scheduling import proposals_for as schedules,MAX_DEFINITIONS
    from app.services.npl_program_scheduler import resume_due_processes
    from app.services.turn_coordinator import _npl_waiting_schedule_fire_sources

    elapsed=clock(state)-clock(before)
    delta=StateDelta(time_advance_minutes=elapsed)
    primary=frozenset({event_id})
    reserved=frozenset(pair for plan in compiler.activation_plans(world) for pair in plan.reserved)
    warnings=[]
    state=mechanisms(world,before,state,scope=scope,receipts=receipts,phase="reviewed")
    for proposals,accept in ((social,F3.apply_reviewed_social_information),
                             (environment,F3.apply_reviewed_environment_task)):
        for _ in range(8):
            legal=[p for p in proposals(world,state) if not composition.proposal_reserved(p,reserved)]
            if not legal:
                break
            updated,occurrence=accept(world,state,legal[0])
            if occurrence is None:
                break
            state=updated
    patches=()
    receipt_ids=()
    if any(row.status=="active" and row.execution_status=="active"
           and row.wait_boundary is not None and row.wait_boundary.due_minute<=clock(state)
           for row in state.npl_program_instances):
        state,thread_warnings=F3.apply_story_thread_reconciliation(
            world,before,state,delta,(),primary,newly_accepted_event_ids(before,state),
            defer_npl_reconciliation=True)
        if thread_warnings:
            raise ValueError("NPC recipe pre-thread reconciliation failed")
        n10=resume_due_processes(world,state)
        state,patches,receipt_ids=n10.state,n10.patches,n10.receipt_ids
        warnings.extend(n10.warnings)
    completed=frozenset(p.instance_id for p in patches if p.next_boundary is None)
    waiting=_npl_waiting_schedule_fire_sources(world,state,completed)
    for _ in range(2*MAX_DEFINITIONS):
        legal=[p for p in schedules(world,state)
               if not composition.proposal_reserved(p,reserved)
               and not (getattr(p.payload,"stage",None)=="fire"
                        and any(ref.storage_key in waiting for ref in p.target_refs))]
        if not legal:
            break
        for p in legal:
            updated,occurrence=F3.apply_reviewed_constraint_schedule(world,state,p)
            if occurrence is not None:
                state=updated
                break
        else:
            warnings.append("已审核的游戏时间计划暂未结算。")
            break
    state=shifts(world,before,state,scope=scope)
    state=mechanisms(world,before,state,scope=scope,receipts=receipts,phase="regular")
    state=apply_organization_tail(world,before,state,scope=scope)
    state,_=settle_economic_tail(world,before,state)
    state,thread_warnings=F3.apply_story_thread_reconciliation(
        world,before,state,delta,(),primary,newly_accepted_event_ids(before,state),
        defer_npl_reconciliation=True)
    state,process_warnings=F3.apply_npl_program_instance_reconciliation(world,before,state,())
    if receipt_ids and (thread_warnings or process_warnings):
        raise ValueError("NPC recipe N10 thread reconciliation failed")
    warnings.extend(thread_warnings)
    warnings.extend(process_warnings)
    state=F3.apply_npl_program_execution_patches(world,before,state,patches)
    if not set(receipt_ids)<={e.id for e in state.events} or clock(state)-clock(before)!=elapsed:
        raise ValueError("NPC recipe continuation lost accepted evidence or clock")
    return state,warnings
