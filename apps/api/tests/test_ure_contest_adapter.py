"""Real typed runtime objects + U02/U03 + U05, no fake projection or state writer."""
from dataclasses import replace

import pytest

from app.domain.actions import ActionRequest, ActionProposal, RuleActionPayload
from app.domain.entities import EntityRef
from app.schemas import CharacterProfile, FactionStateRecord, NPCScheduleEntry, WorldFaction, WorldState
from app.services.rule_engine import RuleError
from app.services.ure_contest_adapter import (
    POLICY, ChannelBinding, RateBinding, NamedBinding, CohortBinding, SideBinding,
    ContestBinding, build_contest_candidate, verify_contest_candidate,
)
from app.services.ure_contest_channels import RATE_SCALE
from app.services.ure_math import Quantity
from app.services.world_profile import resolve_world_profile
from app.services.ure_cohort_initialization import (
    CohortReviewPlan, BandInput, CohortLedger, MemberFact,
    prepare_cohort_record, install_cohort_record, cohort_ledger, _ledger_state,
)
from test_mixed_attributes import layered_world, scale_definition
from test_objective_resolution import check_config


def attribute(key, default, maximum, unit, *, typed=False):
    data = dict(label=key, kind="integer", default=default, minimum=0, maximum=maximum, unit=unit)
    if typed:
        data["attribute_scale"] = scale_definition()
    return data


def setup(*, group=False, multi=False):
    world = layered_world()
    mechanics = world.world_bible.mechanics
    # Use actual reviewed U02 scale and layered policy from existing fixture.
    # The real action slot is exclusive but only this private test binding
    # associates it with U05. No API authorization/route is claimed.
    world.world_bible.characters = [
        CharacterProfile(id="lyra", name=world.protagonist_name),
        CharacterProfile(id="rival", name="Rival", daily_schedule=[
            NPCScheduleEntry(id="at-harbor", start_minute=0, end_minute=1440,
                             location_id="harbor", activity="present")]),
    ]
    world.world_bible.factions = [WorldFaction(id="guild", name="Guild", goal="Fictional contest")]
    mechanics["actions"]["contest"] = dict(label="Fictional contest", requires_target=True,
                                           same_location=not group, minutes=5)
    mechanics["attributes"].update({
        "contest_cap": attribute("cap", 10000,10000,"contest_member"),
        "contest_credits": attribute("credits", 10,100,"contest_credit"),
    })
    # Same reference space, different independent counter keys and channels.
    channel_ids = ("craft","focus") if multi else ("craft",)
    channels = []
    rate_bindings = []
    for key in channel_ids:
        p,s,c,v,a,i = [key+"_"+suffix for suffix in ("progress","shield","carry","coverage","received","immune")]
        mechanics["attributes"].update({
            p:attribute(p,0,10000,"skill-point",typed=True),
            s:attribute(s,0,10000,"skill-point",typed=True),
            c:attribute(c,0,RATE_SCALE-1,"contest_carry"),
            v:attribute(v,10000,10000,"contest_member"),
            a:attribute(a,10000,10000,"basis-point"),
            i:dict(label=i,kind="boolean",default=False),
        })
        channels.append(ChannelBinding(key,p,s,c,v,a,i,1000))
        rate_bindings.append(RateBinding(key,"practice",5000))
    package = resolve_world_profile(world.world_bible).rule_package
    assert package is not None
    values = {key: attr.default for key,attr in package.attributes.items()}
    state = WorldState(current_location_id="harbor", entity_attributes={
        "character:lyra":dict(values),"character:rival":dict(values),"faction:guild":dict(values)},
        faction_states=[FactionStateRecord(faction_id="guild",member_character_ids=["rival"])])
    actor=SideBinding("character:lyra",tuple(channels),(NamedBinding("character:lyra",tuple(rate_bindings)),),
                      "contest_cap","contest_credits",1)
    target=SideBinding("faction:guild" if group else "character:rival",tuple(channels),
                       (NamedBinding("character:rival",tuple(rate_bindings)),),"contest_cap","contest_credits",1,
                       deployment_ref="reviewed-guild-deployment" if group else None)
    binding=ContestBinding(world.id,"contest","harbor",POLICY,actor,target,2)
    ref=EntityRef(kind="faction",id="guild") if group else EntityRef(kind="character",id="rival")
    participants=[EntityRef(kind="character",id="rival")] if group else []
    action=ActionRequest(action_id="contest-1",intent="Fictional contest",
        actor_ref=EntityRef(kind="character",id="lyra"),target_refs=[ref],
        participant_refs=participants,location_ref=EntityRef(kind="location",id="harbor"),
        requested_by="player",expected_turn_index=0,rule_version=1)
    proposal=ActionProposal(proposal_id="candidate-1",action_id=action.action_id,
        action_kind="player.rule",target_refs=[ref],participant_refs=participants,
        location_ref=action.location_ref,payload=RuleActionPayload(rule_id="contest"))
    return world,state,binding,action,proposal


def compute(args, **overrides):
    return build_contest_candidate(*args, scope=overrides.pop("scope",("saved","synthetic-save")),
                                   attempt_id=overrides.pop("attempt_id","turn-1-contest"),**overrides)


def test_actual_u02_multichannel_projection_and_full_recompute():
    args=setup(multi=True)
    world,state,binding,action,proposal=args
    before=state.model_dump()
    candidate=compute(args)
    # Actual U02-B projected 110 ticks (80+20+10, readiness 80%,
    # environment 125%, focus 100%). Half tick/min mapping = 55.
    assert all(r.effective==Quantity(110,10,"skill-point") for r in candidate.rates)
    assert all(r.rate.floor()==55 for r in candidate.rates)
    assert candidate.result.minutes==2
    assert all(c.progress==110 for c in candidate.result.actor_after.channels)
    assert candidate.result.actor_after.credits==8
    assert len(candidate.writes)==14
    assert state.model_dump()==before
    assert verify_contest_candidate(candidate,*args,scope=("saved","synthetic-save"),
                                    attempt_id="turn-1-contest")==candidate
    assert compute(args).commitment()==candidate.commitment()
    assert compute(args,scope=("saved","other-save")).commitment()!=candidate.commitment()
    assert compute(args,attempt_id="other-attempt").commitment()!=candidate.commitment()


def test_actual_faction_membership_and_shared_cap():
    args=setup(group=True)
    world,state,binding,action,proposal=args
    state.entity_attributes["faction:guild"]["contest_cap"]=0
    result=compute(args)
    assert result.result.target_after.channels[0].progress==0
    assert result.result.target_after.credits==10
    assert result.result.actor_after.channels[0].progress==110
    state.faction_states[0].member_character_ids=[]
    with pytest.raises(RuleError,match="membership|authoritative faction"):
        compute(args)


@pytest.mark.parametrize("fault",["missing","corrupt","scale","target","turn","location","alias","policy","ownership"])
def test_actual_input_binding_rejects_invalid_snapshot(fault):
    world,state,binding,action,proposal=setup()
    if fault=="missing":
        del state.entity_attributes["character:lyra"]["craft_carry"]
    elif fault=="corrupt":
        state.entity_attributes["character:lyra"]["craft_received"]=10001
    elif fault=="scale":
        world.world_bible.mechanics["attributes"]["craft_shield"]["attribute_scale"]["scale_version"]=2
    elif fault=="target":
        binding=replace(binding,target=replace(binding.target,entity_key="faction:guild"))
    elif fault=="turn":
        action=action.model_copy(update={"expected_turn_index":1})
    elif fault=="location":
        world.world_bible.characters[1].daily_schedule=[]
    elif fault=="alias":
        c=binding.actor.channels[0]
        binding=replace(binding,actor=replace(binding.actor,channels=(replace(c,protection=c.progress),)))
    elif fault=="policy":
        binding=replace(binding,policy="unknown")
    else:
        state.entity_attributes["character:lyra"]["owned_tool"]=False
    with pytest.raises(ValueError):
        compute((world,state,binding,action,proposal))


def test_forged_write_and_stale_original_rejected():
    args=setup()
    candidate=compute(args)
    changed=replace(candidate,writes=(replace(candidate.writes[0],after=0),*candidate.writes[1:]))
    assert changed!=candidate
    with pytest.raises(RuleError,match="candidate mismatch"):
        verify_contest_candidate(changed,*args,scope=("saved","synthetic-save"),attempt_id="turn-1-contest")
    args[1].entity_attributes["character:lyra"]["contest_credits"]=9
    with pytest.raises(RuleError,match="candidate mismatch"):
        verify_contest_candidate(candidate,*args,scope=("saved","synthetic-save"),attempt_id="turn-1-contest")


def test_exact_fraction_carry_and_authorized_disengagement():
    args=setup()
    world,state,binding,action,proposal=args
    state.entity_attributes["character:rival"]["craft_received"]=1
    candidate=compute(args)
    assert candidate.result.actor_after.channels[0].carry==11*RATE_SCALE//1000
    stopped=compute(args,disengage=True)
    assert stopped.result.minutes==0 and stopped.result.outcome=="disengaged"
    assert all(w.before==w.after for w in stopped.writes)


def test_real_u03_histogram_remainder_excludes_promoted_member():
    world,state,binding,action,proposal=setup(group=True)
    # The actual F3 transition refreshes faction membership from the authored
    # character definitions. Explicitly declare the synthetic roster there.
    next(c for c in world.world_bible.characters if c.id=="rival").faction_ids=["guild"]
    # Use actual U03 preparation and lazy promotion, not a copied histogram
    # solver or simulated member ledger. Fixture creates detached reviewed
    # record/empty ledger; actual public review/receipt is controller-tested.
    world.world_bible.mechanics["actions"]["meet_member"]={
        "label":"Meet member","minutes":1,
        "objective_check":check_config(formula_version=2,probability_exponent=1,difficulty=0),
    }
    plan=CohortReviewPlan(version=1,cohort_id="harbor-group",attribute_id="aptitude",
        template_ref="synthetic-student",promotion_rule_id="meet_member",location_id="harbor",
        promotion_limit=2,bands=[BandInput(tick=40,count=1),BandInput(tick=55,count=9998)])
    record=prepare_cohort_record(world,plan,"synthetic source")
    install_cohort_record(world,record)
    state.entity_states=[_ledger_state(CohortLedger(version=1,distribution_digest=record.distribution_digest))]
    # U03 now requires an actual accepted occurrence, not a detached candidate
    # with a manually advanced turn. Use the production F2/F3 transition.
    from app.schemas import StateDelta
    from app.services.state_transition import StateTransitionService
    transition=StateTransitionService.apply_with_outcome(
        world,state,StateDelta(time_advance_minutes=0,rule_actions=[
            {"action_id":"meet_member","summary":"Meet member"}]),
        1,player_action="Meet member",replay_scope=("saved","synthetic-save"))
    assert transition.status=="accepted", transition.warnings
    state=transition.state
    assert state.turn_index==1
    assert any(e.id=="turn-1-rule-meet_member" for e in state.events)
    action=action.model_copy(update={"expected_turn_index":1})
    ledger=cohort_ledger(world,state)
    assert len(ledger.members)==1
    c=CohortBinding(plan.cohort_id,record.distribution_digest,"reviewed-cohort-deployment","craft",10000)
    target=replace(binding.target,cohort=c)
    binding=replace(binding,target=target)
    args=(world,state,binding,action,proposal)
    candidate=compute(args)
    spans=candidate.result.before.target.population
    assert sum(p.count for p in spans if not p.named)==9998
    assert sum(p.count for p in spans)==9999
    assert ledger==cohort_ledger(world,state)
    assert all(p.population_key!=ledger.members[0].member_key for p in spans)
    bad=replace(binding,target=replace(target,cohort=replace(c,distribution_digest="0"*64)))
    with pytest.raises(RuleError,match="cohort scope"):
        compute((world,state,bad,action,proposal))


def _npl3_contest_case(*, bound=False, group=False):
    """Real private adapter fixture with the explicit reviewed action subtype."""
    from app.services.ure_contest_adapter import ContestFactorBindings, ReviewedContestFactor

    world, state, binding, action, proposal = setup(group=group)
    mechanics = world.world_bible.mechanics
    mechanics["actions"]["contest"]["directed_contest"] = {
        "version": 1, "counter_keys": ["contest_credits", "craft_progress", "craft_shield", "craft_carry"]}
    if bound:
        mechanics["attributes"]["morale_bp"] = attribute("morale", 8000, 20000, "basis-point")
        for values in state.entity_attributes.values():
            values["morale_bp"] = 8000
        factors = ContestFactorBindings(morale=ReviewedContestFactor("morale_bp", "character:lyra"))
        binding = replace(binding, actor=replace(binding.actor, factors=factors))
    return world, state, binding, action, proposal


def _add_npl3_contest_modifier(world, *, owner="lyra", side="actor", amount=20000):
    from app.domain.entities import EntityDefinition, ComponentInstance, EntityProvenance
    from app.services.npl3_mechanism import KIND, CONFIG

    world.world_bible.entities.append(EntityDefinition(
        ref=EntityRef(kind=KIND, id="contest-mod-" + owner + "-" + side),
        name="Reviewed contest modifier",
        provenance=EntityProvenance(note="Synthetic reviewed modifier"),
        components={CONFIG: ComponentInstance(type_id=CONFIG, data={
            "owner_id": owner, "authority": "modifier", "trigger": {"kind": "manual"},
            "modifiers": [{"rule_id": "contest", "slot": "contest." + side + ".morale",
                           "mode": "override", "amount": {"op": "const", "value": amount}}]})}))


@pytest.mark.parametrize("bound", [False, True])
def test_npl3_contest_modifier_actual_rate_and_replay(bound):
    args = _npl3_contest_case(bound=bound)
    world, state, binding, action, proposal = args
    baseline = compute(args)
    before = state.model_dump(mode="json")
    _add_npl3_contest_modifier(world)
    boosted = compute(args)
    assert next(r.rate.floor() for r in baseline.rates if r.entity_key == "character:lyra") == (44 if bound else 55)
    assert next(r.rate.floor() for r in boosted.rates if r.entity_key == "character:lyra") == 110
    assert next(r.rate.floor() for r in boosted.rates if r.entity_key == "character:rival") == 55
    assert boosted.identity != baseline.identity
    assert state.model_dump(mode="json") == before
    assert verify_contest_candidate(boosted, *args, scope=("saved", "synthetic-save"),
                                    attempt_id="turn-1-contest") == boosted
    with pytest.raises(RuleError, match="candidate mismatch"):
        verify_contest_candidate(baseline, *args, scope=("saved", "synthetic-save"),
                                 attempt_id="turn-1-contest")


def test_npl3_contest_undeployed_player_does_not_boost_opposing_faction():
    args = _npl3_contest_case(group=True)
    world, state, binding, action, proposal = args
    # Membership can include the protagonist, but only the rival is deployed.
    # Use the private factor projection directly: the full adapter correctly
    # rejects this opposing-roster overlap before calculating the battle.
    from app.services.ure_contest_adapter import _side_factor_bp
    _add_npl3_contest_modifier(world, side="target")
    package = resolve_world_profile(world.world_bible).rule_package
    assert package is not None
    relevant = {}
    assert _side_factor_bp(package, state, binding.target, relevant, world=world,
                           rule_id="contest", side="target", player_ids=()) == ()
    assert relevant == {}


def test_npl3_legacy_contest_reviewed_factor_keeps_existing_rate():
    from app.services.ure_contest_adapter import ContestFactorBindings, ReviewedContestFactor

    world, state, binding, action, proposal = setup()
    world.world_bible.mechanics["attributes"]["morale_bp"] = attribute("morale", 8000, 20000, "basis-point")
    for values in state.entity_attributes.values():
        values["morale_bp"] = 8000
    binding = replace(binding, actor=replace(binding.actor, factors=ContestFactorBindings(
        morale=ReviewedContestFactor("morale_bp", "character:lyra"))))
    candidate = compute((world, state, binding, action, proposal))
    assert next(r.rate.floor() for r in candidate.rates if r.entity_key == "character:lyra") == 44
