"""Synthetic U05 core and actual legacy reference, no real players/providers."""
from dataclasses import replace
from fractions import Fraction

import pytest

from app.services.ure_math import Quantity, ReplayIdentity
from app.services.ure_contest_channels import (
    CONTEST_NODE, RATE_SCALE, ChannelRate, PopulationSpan, ChannelState,
    ContestSide, ContestRequest, compute_contest_stage,
)
from app.services.objective_contest import (
    ContestSideSpec, ObjectiveContestSpec, ContestCounters, compute_contest,
)


def identity(actor="character:alpha", **changes):
    return replace(ReplayIdentity("fiction-world", "saved", "save-a", "turn-1-contest",
                                  actor, CONTEST_NODE, 2, "a"*64, "b"*64), **changes)


def channel(key="score", goal=100, progress=0, protection=0, coverage_cap=10000,
            received_bp=10000, immune=False, carry=0):
    return ChannelState(key, key, goal, progress, protection, coverage_cap, received_bp, immune, carry)


def population(key, count=1, first=0, named=False, rates=(("score", 1, 1),)):
    return PopulationSpan(key, first, count,
                          tuple(ChannelRate(k, Quantity(n, d, k)) for k,n,d in rates), named)


def side(key, count=1, points=1, cap=10000, credits=100, cost=1, channels=None,
         spans=None):
    return ContestSide(key, spans or (population(key, count, rates=(("score",points,1),)),),
                       channels or (channel(),), cap, credits, cost)


def run(a, b, minutes=1, admitted=True, disengage=False, replay=None):
    return compute_contest_stage(ContestRequest(a,b,minutes,admitted,disengage),
                                 replay or identity(a.key))


def test_actual_v1_reference_for_overlapping_integral_homogeneous_case():
    actor = side("character:alpha", count=7, points=3, cap=4, credits=20, cost=2)
    target = side("character:beta", count=2, points=2, credits=20, cost=1)
    spec = ObjectiveContestSpec(
        profile_version="reference", target_character_id="beta",
        score_attribute="score", credit_attribute="credits", objective_points=100,
        actor=ContestSideSpec(cohort_count=7, participation_cap=4, points_per_round=3,
                              compatibility_bp=10000, credit_cost=2),
        target=ContestSideSpec(cohort_count=2, participation_cap=10000, points_per_round=2,
                               compatibility_bp=10000, credit_cost=1),
        round_budget=3, parameter_source="reviewed_setting", source_note="synthetic",
        public_trace=True, preauthorized_fixture=True,
    )
    v1 = compute_contest(spec, ContestCounters(0,20), ContestCounters(0,20))
    v2 = run(actor,target,3)
    assert (v2.actor_after.channels[0].progress,v2.actor_after.credits,
            v2.target_after.channels[0].progress,v2.target_after.credits,v2.minutes,v2.outcome) == (
                v1.actor_after.score,v1.actor_after.credits,v1.target_after.score,
                v1.target_after.credits,v1.rounds,v1.outcome)


@pytest.mark.parametrize("gate,disengage,expected", [(False,False,"blocked"),
                                                    (None,False,"insufficient_data"),
                                                    (True,True,"disengaged")])
def test_no_attempt_gates_without_replay_identity(gate, disengage, expected):
    a,b=side("character:alpha"),side("character:beta")
    result=compute_contest_stage(ContestRequest(a,b,10,gate,disengage),None)
    assert result.outcome==expected and result.minutes==0 and not result.steps
    assert result.actor_after==a and result.target_after==b and result.identity_digest is None


def test_asymmetric_important_singleton_against_10000_aggregate_immunity():
    a=side("character:alpha",spans=(population("character:alpha",named=True),),
           channels=(channel(immune=True,goal=2),))
    b=side("faction:beta",count=10000,points=10,channels=(channel(goal=2),))
    r=run(a,b,5)
    assert r.outcome=="actor_objective" and r.minutes==2
    assert r.target_after.channels[0].progress==0 and r.target_after.credits==100
    assert all(s.target_effects[0].effective_members==0 for s in r.steps)


def test_immunity_alone_not_a_win_and_no_free_cost_or_time():
    a=side("character:alpha",points=0,channels=(channel(immune=True),))
    b=side("character:beta",count=10000,points=100)
    r=run(a,b,30)
    assert r.outcome=="stalemate" and r.minutes==0 and not r.steps
    assert r.actor_after==a and r.target_after==b


def test_shared_scope_cap_split_merge_and_canonical_order():
    a=side("character:alpha",count=10,points=3,cap=6)
    b=side("character:beta",points=0,channels=(channel(coverage_cap=4),))
    split=replace(a,population=(population("character:alpha",count=6,first=4,rates=(("score",3,1),)),
                                population("character:alpha",count=4,first=0,rates=(("score",3,1),))))
    r1,r2=run(a,b),run(split,b)
    assert r1.steps==r2.steps and r1.actor_after.channels==r2.actor_after.channels
    assert r1.actor_after.credits==r2.actor_after.credits==99
    assert r1.steps[0].actor_effects[0].effective_members==4
    assert r1.actor_after.channels[0].progress==12
    assert run(split,b).commitment()==run(replace(split,population=tuple(reversed(split.population))),b).commitment()


def test_simultaneous_protection_depletion_then_resume_no_forced_winner():
    a=side("character:alpha",points=5,channels=(channel(goal=4,protection=3),))
    b=side("character:beta",points=5,channels=(channel(goal=4,protection=3),))
    r=run(a,b,10)
    assert r.minutes==1 and r.outcome=="ongoing" and r.stop_reason=="material_boundary"
    assert r.actor_after.channels[0].progress==r.target_after.channels[0].progress==2
    assert r.actor_after.channels[0].protection==r.target_after.channels[0].protection==0
    r2=run(r.actor_after,r.target_after,9,replay=identity(attempt_id="turn-2-contest"))
    assert r2.outcome=="mutual_objective" and r2.minutes==1
    assert r2.actor_after.credits==r2.target_after.credits==98
    assert r2.steps[0].actor_effects[0].unused==3


def test_fractional_exact_carry_and_stage_partition():
    a=side("character:alpha",spans=(population("alpha",rates=(("score",3,10),)),))
    b=side("character:beta",points=0,channels=(channel(received_bp=5000),))
    whole=run(a,b,10)
    first=run(a,b,3)
    second=run(first.actor_after,first.target_after,7,replay=identity(attempt_id="resume"))
    assert whole.actor_after==second.actor_after
    assert whole.actor_after.channels[0].progress==1
    assert whole.actor_after.channels[0].carry==RATE_SCALE//2
    assert whole.actor_after.credits==90
    for step in whole.steps:
        e=step.actor_effects[0]
        assert Fraction(e.exact_rate.mantissa,e.exact_rate.scale)==Fraction(3,20)
        assert e.generated==e.protection_debit+e.progress_gain+e.unused


def test_resource_boundary_and_no_duplicate_debit_across_channels():
    cs=(channel("alpha",goal=2),channel("beta",goal=9))
    a=side("character:alpha",credits=2,cost=2,channels=cs,
           spans=(population("a",rates=(("alpha",2,1),("beta",3,1))),))
    b=side("character:beta",channels=cs,
           spans=(population("b",rates=(("alpha",0,1),("beta",0,1))),))
    r=run(a,b,10)
    assert r.minutes==1 and r.actor_after.credits==0 and r.outcome=="stalemate"
    assert r.steps[0].actor_credit_debit==2
    assert tuple(c.progress for c in r.actor_after.channels)==(2,3)


def test_partial_and_ongoing_are_not_victory():
    cs=(channel("alpha",goal=2),channel("beta",goal=9))
    a=side("character:alpha",channels=cs,
           spans=(population("a",rates=(("alpha",2,1),("beta",1,1))),))
    b=side("character:beta",channels=cs,
           spans=(population("b",rates=(("alpha",0,1),("beta",0,1))),))
    r=run(a,b,10)
    assert r.outcome=="partial" and r.minutes==1 and r.stop_reason=="material_boundary"
    r2=run(r.actor_after,r.target_after,2)
    assert r2.outcome=="partial" and r2.minutes==2 and r2.stop_reason=="interval_budget"


def test_replay_commitment_and_actor_binding():
    a,b=side("character:alpha"),side("character:beta")
    r=run(a,b)
    assert r==run(a,b) and r.commitment()==run(a,b).commitment()
    assert r.commitment()!=run(a,b,replay=identity(scope_id="save-b")).commitment()
    assert r.commitment()!=run(replace(a,credits=99),b).commitment()
    with pytest.raises(ValueError,match="domain or actor"):
        run(a,b,replay=identity("character:other"))
    with pytest.raises(ValueError,match="domain or actor"):
        run(a,b,replay=identity(node_id="check-graded"))


def test_already_terminal_no_attempt():
    a=side("character:alpha",channels=(channel(goal=1,progress=1),))
    b=side("character:beta")
    r=compute_contest_stage(ContestRequest(a,b,10,True),None)
    assert r.outcome=="already_terminal" and r.minutes==0


@pytest.mark.parametrize("bad", [
    lambda: population("a", count=10001),
    lambda: population("a", count=2,named=True),
    lambda: channel(received_bp=10001),
    lambda: channel(immune=1),
    lambda: channel(goal=1,progress=1,carry=1),
    lambda: ChannelRate("score",Quantity(1,10**9,"score")),
    lambda: side("a",cap=True),
    lambda: ContestRequest(side("a",spans=(population("dup",count=2),)),
                           side("b",spans=(population("dup",first=1),)),1,True),
    lambda: ContestRequest(side("a"),side("a"),1,True),
    lambda: ContestRequest(side("a"),side("b"),61,True),
    lambda: ContestRequest(side("a"),side("b"),1,1),
])
def test_invalid_bounds_and_identity(bad):
    with pytest.raises(ValueError):
        bad()


def test_dimension_mismatch_and_no_implicit_conversion():
    with pytest.raises(ValueError,match="incompatible contest rate unit"):
        side("a",spans=(PopulationSpan("a",0,1,(ChannelRate("score",Quantity(1,1,"other")),)),))
    with pytest.raises(ValueError,match="incompatible directed channels"):
        ContestRequest(side("a"),side("b",channels=(channel("other"),),
                      spans=(population("b",rates=(("other",1,1),)),)),1,True)


def test_shared_cap_across_named_and_aggregate_spans():
    a=side("character:alpha",cap=3,spans=(
        population("a-named",named=True,rates=(("score",5,1),)),
        population("b-group",count=100, rates=(("score",2,1),))))
    b=side("character:beta",points=0)
    r=run(a,b)
    assert r.steps[0].actor_effects[0].effective_members==3
    assert r.actor_after.channels[0].progress==9


def test_u12_fictional_aggregate_quality_not_just_population():
    """Detached abstract objective fixture: not a real-world battle prediction.

    Two anonymous fictional aggregate populations on the same reviewed unit
    scale. Independent integer oracle: 10,000 * 1 vs 1,000 * 20. No hardcoded
    outcome from group identity. Reverse only the smaller group's rate.
    """
    big = side("faction:alpha", count=10000, points=1,
               channels=(channel(goal=20000),))
    small = side("faction:beta", count=1000, points=20,
                 channels=(channel(goal=20000),))
    stronger = run(big, small)
    assert stronger.outcome == "target_objective" and stronger.minutes == 1
    assert stronger.actor_after.channels[0].progress == 10000
    assert stronger.target_after.channels[0].progress == 20000
    weaker = side("faction:beta", count=1000, points=2,
                  channels=(channel(goal=20000),))
    changed = run(big, weaker, 2)
    assert changed.outcome == "actor_objective" and changed.minutes == 2
    assert changed.actor_after.channels[0].progress == 20000
    assert changed.target_after.channels[0].progress == 4000
    assert stronger.actor_after.population == big.population
    assert stronger.target_after.population == small.population
    assert changed.target_after.population == weaker.population



def test_cached_stage_rates_preserve_ordered_heterogeneous_coverage_and_credit_boundary():
    # The first two admitted members have zero rate but still occupy coverage.
    # Only two of the next three fit. The expensive third span is excluded.
    a = side("character:alpha", cap=5, credits=4, cost=1, spans=(
        population("c-last", count=10, rates=(("score", 100, 1),)),
        population("b-middle", count=3, rates=(("score", 15, 10),)),
        population("a-first", count=2, rates=(("score", 0, 1),)),
    ))
    b = side("character:beta", points=0,
             channels=(channel(coverage_cap=4, received_bp=5000),))
    result = run(a, b, 10)
    assert (result.minutes, result.outcome, result.stop_reason) == (4, "stalemate", "no_available_effect")
    assert result.actor_after.credits == 0 and result.target_after.credits == b.credits
    assert result.actor_after.channels[0].progress == 6
    assert result.actor_after.channels[0].carry == 0
    for step, generated, carry in zip(result.steps, (1, 2, 1, 2), (RATE_SCALE // 2, 0, RATE_SCALE // 2, 0)):
        effect, = step.actor_effects
        assert effect.effective_members == 4
        assert effect.exact_rate == Quantity(3 * RATE_SCALE // 2, RATE_SCALE, "score")
        assert (effect.generated, effect.progress_gain, effect.carry_after) == (generated, generated, carry)
        assert (step.actor_credit_debit, step.target_credit_debit) == (1, 0)
    assert result.actor_after.population == tuple(sorted(a.population, key=lambda p: p.population_key))
    assert result.commitment() == run(replace(a, population=tuple(reversed(a.population))), b, 10).commitment()
