"""Synthetic production fixtures and actual URE1 fixed-yield reference."""
from dataclasses import replace

import pytest

import app.services.ure_production_batches as production
from app.services.ure_math import Quantity, ReplayIdentity, Probability, sample_replay
from app.services.objective_work import ObjectiveWorkSpec, WorkInput, compute_work
from app.services.ure_production_batches import (
    InventorySlot, InputDebit, OutputYield, BatchOutcome, ProductionRecipe,
    ProductionRequest, PRODUCTION_NODE, probe_production, compute_production,
)


def q(n, unit):
    return Quantity(n,1,unit)


def stock(key, n, cap=100):
    return InventorySlot(key,q(n,key),q(cap,key))


def debit(key, n, loss=0):
    return InputDebit(key,q(n,key),q(loss,key))


def output(key,n,kind="primary"):
    return OutputYield(key,q(n,key),kind)


def branch(grade="standard",weight=1,inputs=None,outputs=None):
    return BatchOutcome(grade,weight,inputs if inputs is not None else (debit("ore",2),),
                        outputs if outputs is not None else (output("product",3),))


def recipe(*branches, minutes=2, failure=False):
    return ProductionRecipe("workshop","reviewed-conversion",minutes,branches or (branch(),),failure)


def req(r=None, stocks=None, batches=3, cap=10, minutes=10, admitted=True):
    return ProductionRequest("character:maker",r or recipe(),
                             stocks if stocks is not None else (stock("ore",20),stock("product",0)),
                             batches,cap,minutes,admitted)


def identity(**changes):
    return replace(ReplayIdentity("fiction-world","saved","save-a","turn-1-production",
                                  "character:maker",PRODUCTION_NODE,2,"a"*64,"b"*64),**changes)


def balances(result):
    return {s.key:s.balance.mantissa for s in result.after}


def test_legacy_actual_fixed_yield_reference():
    v1=ObjectiveWorkSpec(kind="production",profile_version="reference",output_attribute="product",
        output_unit="product",inputs=[WorkInput(attribute="ore",unit="ore",amount=2)],
        yield_per_batch=3,minutes_per_batch=2,requested_batches=5,capacity_batches=4,
        parameter_source="reviewed_setting",source_note="synthetic",public_trace=True)
    old=compute_work(v1,{"ore":7,"product":1},output_max=20,requested_minutes=10)
    new=compute_production(req(stocks=(stock("ore",7),stock("product",1,20)),
                               batches=5,cap=4,minutes=10),identity())
    assert balances(new)==dict(old.after)
    assert len(new.batches)==old.batches==3
    assert new.probe.minutes==old.minutes==6
    assert new.outcome=="partial"


def test_multi_input_multi_output_and_loss_exact():
    r=recipe(branch(inputs=(debit("ore",3,1),debit("energy",2)),
                    outputs=(output("product",2),output("scrap",1,"byproduct"))))
    request=req(r,(stock("ore",9),stock("energy",20),stock("product",0),stock("scrap",0)),
                batches=4)
    result=compute_production(request,identity())
    assert result.probe.batches==3 and result.probe.minutes==6
    assert balances(result)=={"ore":0,"energy":14,"product":6,"scrap":3}
    assert sum(b.inputs[1].loss.mantissa for b in result.batches)==3
    assert all(b.sample is None for b in result.batches)
    assert request.inventory[0].balance.mantissa==9


@pytest.mark.parametrize("request,reason",[
    (req(stocks=(stock("ore",1),stock("product",0))),"input:ore"),
    (req(stocks=(stock("ore",20),stock("product",99))),"output:product"),
    (req(cap=0),"batch_capacity"),
    (req(minutes=1),"time_budget"),
    (req(admitted=False),"hard_gate"),
])
def test_blocked_no_cost_time_or_sampling(request,reason,monkeypatch):
    monkeypatch.setattr(production,"sample_replay",lambda *_:pytest.fail("unexpected draw"))
    result=compute_production(request,None)
    assert result.outcome=="blocked" and result.probe.minutes==0
    assert reason in result.probe.reasons and not result.batches
    assert balances(result)=={s.key:s.balance.mantissa for s in request.inventory}


@pytest.mark.parametrize("request", [req(admitted=None),req(stocks=(stock("ore",20),))])
def test_unknown_or_missing_fails_closed(request,monkeypatch):
    monkeypatch.setattr(production,"sample_replay",lambda *_:pytest.fail("unexpected draw"))
    result=compute_production(request,None)
    assert result.outcome=="insufficient_data" and result.probe.batches==0
    assert result.identity_digest is None


def graded_recipe():
    return recipe(branch(weight=2),
                  branch("high",3,(debit("ore",4),),(output("premium",5),)),
                  branch("executed_failure",1,(debit("ore",1,1),),()),failure=True)


def test_worst_case_preflight_all_reachable_grades_no_preview_rng(monkeypatch):
    request=req(graded_recipe(),(stock("ore",20),stock("product",0),stock("premium",0,6)),batches=5)
    monkeypatch.setattr(production,"sample_replay",lambda *_:pytest.fail("unexpected draw"))
    probe=probe_production(request)
    assert probe.batches==1 and probe.minutes==2
    assert "output:premium" in probe.reasons
    blocked=replace(request,inventory=(stock("ore",20),stock("product",0),stock("premium",0,4)))
    assert compute_production(blocked,None).outcome=="blocked"


def test_exact_quality_replay_matches_u01_and_actual_deltas():
    request=req(graded_recipe(),(stock("ore",20),stock("product",0),stock("premium",0)),batches=5)
    root=identity()
    result=compute_production(request,root)
    assert result==compute_production(request,root)
    assert result.commitment()==compute_production(request,root).commitment()
    assert result.commitment()!=compute_production(request,identity(scope_id="save-b")).commitment()
    expected={"ore":20,"product":0,"premium":0}
    for i,b in enumerate(result.batches):
        expected_sample=sample_replay(Probability(1,6),replace(root,node_id=f"{PRODUCTION_NODE}:{i}"))
        assert b.sample==expected_sample
        expected_grade="executed_failure" if b.sample.draw==0 else ("high" if b.sample.draw<4 else "standard")
        assert b.grade==expected_grade
        for x in b.inputs:
            expected[x.key]-=x.consumed.mantissa
        for x in b.outputs:
            expected[x.key]+=x.amount.mantissa
    assert balances(result)==expected and result.probe.minutes==10
    assert len({b.sample.identity_digest for b in result.batches})==5


def test_authorized_failure_pays_only_explicit_cost_and_no_primary_output():
    request=req(graded_recipe(),(stock("ore",20),stock("product",0),stock("premium",0)),batches=1)
    # Find a deterministic synthetic identity with the failure mass. No real RNG.
    for i in range(100):
        root=identity(attempt_id=f"failure-fixture-{i}")
        result=compute_production(request,root)
        if result.outcome=="executed_failure":
            break
    else:
        pytest.fail("synthetic failure identity not found")
    assert result.probe.minutes==2 and balances(result)=={"ore":19,"product":0,"premium":0}
    assert result.batches[0].inputs[0].loss.mantissa==1
    assert not result.batches[0].outputs


def test_explicit_failure_byproduct_and_no_free_product():
    fail=branch("executed_failure",1,(debit("ore",2,1),),(output("scrap",1,"byproduct"),))
    r=recipe(branch(),fail,failure=True)
    request=req(r,(stock("ore",20),stock("product",0),stock("scrap",0)),batches=1)
    for i in range(100):
        result=compute_production(request,identity(attempt_id=f"scrap-{i}"))
        if result.outcome=="executed_failure":
            assert balances(result)=={"ore":18,"product":0,"scrap":1}
            return
    pytest.fail("synthetic failure branch not reached")


def test_single_grade_no_sample_and_canonical_order(monkeypatch):
    r=recipe(branch(inputs=(debit("ore",2),debit("energy",1))))
    request=req(r,(stock("ore",20),stock("energy",20),stock("product",0)))
    monkeypatch.setattr(production,"sample_replay",lambda *_:pytest.fail("unexpected draw"))
    first=compute_production(request,identity())
    reverse=replace(request,inventory=tuple(reversed(request.inventory)),
                    recipe=replace(r,outcomes=(replace(r.outcomes[0],inputs=tuple(reversed(r.outcomes[0].inputs))),)))
    assert first.commitment()==compute_production(reverse,identity()).commitment()
    assert first.outcome=="success"


@pytest.mark.parametrize("changes",[{"node_id":"check-graded"},{"formula_version":3},{"actor_key":"character:other"}])
def test_wrong_replay_domain(changes):
    with pytest.raises(ValueError,match="domain or actor"):
        compute_production(req(),identity(**changes))


def test_sampling_error_no_fallback_or_partial_result(monkeypatch):
    request=req(graded_recipe(),(stock("ore",20),stock("product",0),stock("premium",0)),batches=2)
    original=production.sample_replay
    def fail_second(chance,sub):
        if sub.node_id.endswith(":1"):
            raise ValueError("bounded replay exhaustion")
        return original(chance,sub)
    monkeypatch.setattr(production,"sample_replay",fail_second)
    with pytest.raises(ValueError,match="exhaustion"):
        compute_production(request,identity())
    assert request.inventory[0].balance.mantissa==20


@pytest.mark.parametrize("bad",[
    lambda: stock("ore",101),
    lambda: InventorySlot("ore",q(2,"ore"),q(10,"other")),
    lambda: debit("ore",1,2),
    lambda: InputDebit("ore",Quantity(1,10,"ore"),q(0,"ore")),
    lambda: branch(inputs=(),outputs=(output("product",1),)),
    lambda: branch(inputs=(debit("ore",2,2),)),
    lambda: branch("executed_failure",inputs=(debit("ore",1),)),
    lambda: recipe(branch(),branch("executed_failure",inputs=(debit("ore",1),),outputs=())),
    lambda: recipe(branch(),branch()),
    lambda: recipe(branch(outputs=(output("ore",1),))),
    lambda: recipe(branch(outputs=(output("product",1),output("product",2)))),
    lambda: recipe(branch(weight=10**9),branch("high",1)),
    lambda: recipe(branch(),minutes=0),
    lambda: req(stocks=(stock("ore",20),stock("ore",20))),
    lambda: req(stocks=(stock("ore",20),stock("unrelated",0))),
    lambda: req(stocks=(InventorySlot("ore",q(20,"other"),q(100,"other")),stock("product",0))),
    lambda: req(batches=True),
])
def test_invalid_contract(bad):
    with pytest.raises(ValueError):
        bad()
