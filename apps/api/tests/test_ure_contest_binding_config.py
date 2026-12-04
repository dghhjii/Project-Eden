"""Real U02/U03 schema and frozen U05 adapter compatibility; synthetic only."""
from copy import deepcopy
from dataclasses import asdict, replace

import pytest

from app.services.ure_contest_binding_config import (
    DeploymentEvidence, prepare_contest_config, bind_contest_config,
    deployment_snapshot_digest,
)
from app.services.rule_engine import RuleError
from app.services.ure_cohort_initialization import (
    CohortReviewPlan, BandInput, CohortLedger, prepare_cohort_record,
    install_cohort_record, _ledger_state, cohort_read_summary,
)
from test_ure_contest_adapter import setup, compute
from test_objective_resolution import check_config

SCOPE = ("saved", "synthetic-save")


def raw_config(binding):
    raw = asdict(binding)
    raw["version"] = 1
    for side in (raw["actor"], raw["target"]):
        del side["deployment_ref"]
        side["channels"] = list(side["channels"])
        side["named"] = list(side["named"])
        for member in side["named"]:
            member["rates"] = list(member["rates"])
        if side["cohort"] is not None:
            del side["cohort"]["deployment_ref"]
    return raw


def convert(world, state, config, digest, evidence=(), scope=SCOPE):
    return bind_contest_config(world,state,config,reviewed_digest=digest,
                               scope=scope,deployment_evidence=evidence)


def deployment(world, state, cfg, digest, *, cohort_ref=None):
    side = cfg.target
    c = side.cohort
    return DeploymentEvidence(world.id,side.entity_key,cfg.location_id,
        tuple(sorted(n.entity_key for n in side.named)),
        c.cohort_id if c else None,c.distribution_digest if c else None,
        SCOPE,digest,deployment_snapshot_digest(state),"reviewed-guild-deployment",cohort_ref)


def test_real_named_multichannel_config_matches_existing_adapter():
    world,state,binding,action,proposal=setup(multi=True)
    before=state.model_dump()
    config,digest=prepare_contest_config(world,raw_config(binding))
    assert prepare_contest_config(world,config.model_dump())[1]==digest
    actual=convert(world,state,config,digest)
    assert actual==binding
    assert compute((world,state,actual,action,proposal))==compute((world,state,binding,action,proposal))
    assert state.model_dump()==before


def test_ure05_fs09_historical_config_without_factors_stays_neutral():
    """ADR-URE2-005 FS09: a config that never mentions ``factors`` must parse
    and settle exactly as before. This is a different scenario from explicitly
    binding four neutral factors, which is exercised in the sensitivity suite.
    """
    world, state, binding, action, proposal = setup()
    raw = raw_config(binding)
    # Historical shape: the optional key is simply absent on both sides.
    for side in (raw["actor"], raw["target"]):
        side.pop("factors", None)
    assert "factors" not in raw["actor"] and "factors" not in raw["target"]
    config, digest = prepare_contest_config(world, raw)
    assert config.actor.factors is None
    assert config.target.factors is None
    rebound = convert(world, state, config, digest)
    assert rebound.actor.factors is None
    assert rebound.actor == replace(binding.actor, deployment_ref=None)


@pytest.mark.parametrize("fault",["missing_policy","unknown_policy","missing_cohort",
    "implicit_minutes","bool_version","string_rate","extra_approval","extra_deployment",
    "extra_joint_distribution","duplicate_channel","missing_rate","alias"])
def test_strict_explicit_config_rejects_fault(fault):
    world,state,binding,_,_=setup(multi=True)
    raw=raw_config(binding)
    if fault=="missing_policy":
        del raw["policy"]
    elif fault=="unknown_policy":
        raw["policy"]="invented-policy"
    elif fault=="missing_cohort":
        del raw["target"]["cohort"]
    elif fault=="implicit_minutes":
        del raw["minutes"]
    elif fault=="bool_version":
        raw["version"]=True
    elif fault=="string_rate":
        raw["actor"]["named"][0]["rates"][0]["ticks_per_minute_bp"]="5000"
    elif fault=="extra_approval":
        raw["approved"]=True
    elif fault=="extra_deployment":
        raw["target"]["deployment_ref"]="fabricated"
    elif fault=="extra_joint_distribution":
        raw["target"]["joint_distribution"]={}
    elif fault=="duplicate_channel":
        raw["actor"]["channels"][1]=deepcopy(raw["actor"]["channels"][0])
    elif fault=="missing_rate":
        raw["actor"]["named"][0]["rates"].pop()
    else:
        raw["actor"]["channels"][0]["protection"]=raw["actor"]["channels"][0]["progress"]
    with pytest.raises(ValueError):
        prepare_contest_config(world,raw)


@pytest.mark.parametrize("fault",["unit","scale","unknown_entity","other_solver","goal"])
def test_real_world_definitions_reject_invalid_binding(fault):
    world,state,binding,_,_=setup()
    raw=raw_config(binding)
    if fault=="unit":
        world.world_bible.mechanics["attributes"]["contest_credits"]["unit"]="other"
    elif fault=="scale":
        world.world_bible.mechanics["attributes"]["craft_shield"]["attribute_scale"]["scale_version"]=2
    elif fault=="unknown_entity":
        raw["target"]["entity_key"]="character:absent"
    elif fault=="other_solver":
        world.world_bible.mechanics["actions"]["contest"]["success_percent"]=90
    else:
        raw["target"]["channels"][0]["goal"]=10001
    with pytest.raises(ValueError):
        prepare_contest_config(world,raw)


def test_stale_review_and_nested_config_change_rejected():
    world,state,binding,_,_=setup()
    config,digest=prepare_contest_config(world,raw_config(binding))
    with pytest.raises(RuleError,match="review digest"):
        convert(world,state,config,"0"*64)
    changed=world.model_copy(deep=True)
    changed.title="Changed reviewed world"
    with pytest.raises(RuleError,match="review digest"):
        convert(changed,state,config,digest)
    config.actor.named[0].rates[0]=config.actor.named[0].rates[0].model_copy(
        update={"ticks_per_minute_bp":2500})
    with pytest.raises(RuleError,match="review digest"):
        convert(world,state,config,digest)


def test_group_requires_external_scoped_evidence_and_actual_membership():
    world,state,binding,action,proposal=setup(group=True)
    config,digest=prepare_contest_config(world,raw_config(binding))
    with pytest.raises(RuleError,match="deployment evidence"):
        convert(world,state,config,digest)
    evidence=deployment(world,state,config,digest)
    assert convert(world,state,config,digest,(evidence,))==binding
    actual=convert(world,state,config,digest,(evidence,))
    assert compute((world,state,actual,action,proposal))==compute((world,state,binding,action,proposal))
    for wrong in (replace(evidence,owner_key="faction:other"),replace(evidence,named_keys=()),
                  replace(evidence,configuration_digest="0"*64),
                  replace(evidence,snapshot_digest="0"*64),replace(evidence,scope=("saved","other"))):
        with pytest.raises(RuleError):
            convert(world,state,config,digest,(wrong,))
    with pytest.raises(RuleError,match="deployment evidence"):
        convert(world,state,config,digest,(evidence,),scope=("saved","other"))
    state.faction_states[0].member_character_ids=[]
    with pytest.raises(RuleError,match="membership mismatch"):
        convert(world,state,config,digest,(deployment(world,state,config,digest),))


def test_actual_u03_cohort_config_remainder_and_no_inferred_deployment():
    world,state,binding,action,proposal=setup(group=True)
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
    raw=raw_config(binding)
    raw["target"]["cohort"]={"cohort_id":plan.cohort_id,"distribution_digest":record.distribution_digest,
                              "channel":"craft","ticks_per_minute_bp":10000}
    config,digest=prepare_contest_config(world,raw)
    with pytest.raises(ValueError):
        convert(world,state,config,digest,(deployment(world,state,config,digest),))
    evidence=deployment(world,state,config,digest,cohort_ref="reviewed-cohort-deployment")
    actual=convert(world,state,config,digest,(evidence,))
    candidate=compute((world,state,actual,action,proposal))
    assert sum(p.count for p in candidate.result.before.target.population if not p.named)==cohort_read_summary(world,state).remaining
    raw["target"]["cohort"]["distribution_digest"]="0"*64
    with pytest.raises(RuleError,match="stale reviewed cohort"):
        prepare_contest_config(world,raw)
    state.entity_states=[]
    with pytest.raises(ValueError):
        convert(world,state,config,digest,(deployment(world,state,config,digest,cohort_ref="reviewed-cohort-deployment"),))
