"""Real frozen U06 runtime recomputation, detached only (not saved HTTP)."""
from dataclasses import replace

import pytest

from app.services.ure_progress_checkpoint import MAX_RECORDS, encode_checkpoints, decode_checkpoints
from app.services.ure_progress_commit import prepare_progress_commit, verify_progress_commit
from app.services.ure_progress_runtime import AdmittedProgressLimits
from test_ure_progress_runtime import context, begin, compute, SCOPE, LIMITS


def prepare(candidate, args, records, *, new=False, limits=LIMITS, scope=SCOPE, revision=None):
    return prepare_progress_commit(candidate, *args, scope=scope, limits=limits,
        checkpoints=records, new_authorized=new,
        expected_revision=args[1].turn_index if revision is None else revision)


def test_new_requires_authority_and_proven_absence():
    args = context()
    cp = begin(args)
    candidate = compute(args, cp)
    before = args[1].model_dump_json()
    with pytest.raises(ValueError, match="missing authoritative"):
        prepare(candidate, args, ())
    with pytest.raises(ValueError, match="reinitialize"):
        prepare(candidate, args, (cp,), new=True)
    actual = prepare(candidate, args, (), new=True)
    assert actual.checkpoints_before == ()
    assert actual.checkpoints_after == (candidate.result.checkpoint_after,)
    assert actual.writes == candidate.writes and actual.elapsed_minutes == 3
    assert actual.snapshot_digest == candidate.prepared.snapshot_digest
    assert verify_progress_commit(actual, candidate, *args, scope=SCOPE, limits=LIMITS,
        checkpoints=(), expected_revision=0, new_authorized=True) == actual
    with pytest.raises(ValueError):
        verify_progress_commit(replace(actual, elapsed_minutes=4), candidate, *args,
            scope=SCOPE, limits=LIMITS, checkpoints=(), expected_revision=0, new_authorized=True)
    assert args[1].model_dump_json() == before


def test_restore_resume_and_idle_gap_no_free_work():
    args = context()
    first = prepare(compute(args, begin(args)), args, (), new=True)
    world, state, *_ = args
    payload = encode_checkpoints(first.checkpoints_after, world_id=world.id, scope=SCOPE)
    restored = decode_checkpoints(payload, world_id=world.id, scope=SCOPE)
    # Simulate the controller's accepted state; not a claim of actual persistence.
    advanced = state.model_copy(deep=True)
    for owner, key, old, new in first.writes:
        assert advanced.entity_attributes[owner][key] == old
        advanced.entity_attributes[owner][key] = new
    advanced.turn_index = 1
    advanced.minute_of_day = 600
    advanced.entity_attributes["character:lyra"]["aptitude"] = 70
    next_args = context(world, advanced, attempt="project-resume")
    limits = AdmittedProgressLimits(2, 8, 8, 8)
    candidate = compute(next_args, restored[0], limits)
    second = prepare(candidate, next_args, restored, limits=limits)
    assert candidate.result.start_minute == 600
    assert second.elapsed_minutes == 2
    assert second.checkpoints_after[0].progress_witness == 6
    assert second.checkpoints_after[0].carry == 625
    assert second.checkpoints_after[0].last_end_minute == 602
    assert dict(candidate.result.after)["material"] == 90
    assert prepare(candidate, next_args, restored, limits=limits) == second
    with pytest.raises(ValueError):
        prepare(candidate, next_args, (), limits=limits)
    assert advanced.minute_of_day == 600 and advanced.turn_index == 1


@pytest.mark.parametrize("new", [False, True])
def test_paused_zero_time_no_checkpoint_creation_or_write(new):
    args = context()
    limits = AdmittedProgressLimits(3, 8, 8, 0)
    cp = begin(args, limits)
    records = () if new else (cp,)
    candidate = compute(args, cp, limits)
    actual = prepare(candidate, args, records, new=new, limits=limits)
    assert candidate.result.status == "blocked"
    assert actual.checkpoints_before == actual.checkpoints_after == records
    assert actual.elapsed_minutes == 0 and actual.writes == ()
    assert args[1].minute_of_day == 480


def test_stale_and_forged_inputs_fail_closed():
    args = context()
    cp = begin(args)
    candidate = compute(args, cp)
    before = args[1].model_dump_json()
    for bad in (replace(cp, progress_witness=1),
                replace(cp, configuration_digest="0"*64),
                replace(cp, last_end_minute=481),
                replace(cp, carry=1000),
                replace(cp, last_attempt_id=args[2].action_id)):
        with pytest.raises(ValueError):
            prepare(candidate, args, (bad,))
    with pytest.raises(ValueError):
        prepare(candidate, args, (cp,), revision=1)
    with pytest.raises(ValueError):
        prepare(candidate, args, (cp,), scope=("saved", "foreign"))
    with pytest.raises(ValueError):
        prepare(replace(candidate, writes=()), args, (cp,))
    changed = args[1].model_copy(deep=True)
    changed.entity_attributes["character:lyra"]["aptitude"] -= 1
    with pytest.raises(ValueError):
        prepare(candidate, context(args[0], changed), (cp,))
    assert args[1].model_dump_json() == before


def test_capacity_before_new_candidate_and_no_mutation():
    args = context()
    cp = begin(args)
    records = tuple(replace(cp, identity=replace(cp.identity, project_id=f"other-{i}"))
                    for i in range(MAX_RECORDS))
    before = args[1].model_dump_json()
    with pytest.raises(ValueError, match="capacity"):
        prepare(compute(args, cp), args, records, new=True)
    assert args[1].model_dump_json() == before
    assert len(records) == MAX_RECORDS



@pytest.mark.parametrize(
    ("next_minute", "attempt", "message"),
    [
        (482, "project-overlap", "overlapping or repeated"),
        (483, "project-first", "overlapping or repeated"),
    ],
)
def test_resume_rejects_overlapping_interval_and_replayed_attempt(next_minute, attempt, message):
    args = context()
    first = prepare(compute(args, begin(args)), args, (), new=True)
    world, original, *_ = args
    advanced = original.model_copy(deep=True)
    for owner, key, old, new_value in first.writes:
        assert advanced.entity_attributes[owner][key] == old
        advanced.entity_attributes[owner][key] = new_value
    advanced.turn_index = 1
    advanced.minute_of_day = next_minute
    resumed = context(world, advanced, attempt=attempt)

    with pytest.raises(ValueError, match=message):
        compute(resumed, first.checkpoints_after[0])


def test_commit_rejects_revision_boolean_and_request_revision_drift():
    args = context()
    cp = begin(args)
    candidate = compute(args, cp)
    with pytest.raises(ValueError, match="stale progress revision"):
        prepare_progress_commit(candidate, *args, scope=SCOPE, limits=LIMITS,
            checkpoints=(cp,), expected_revision=True)
    stale_request = list(args)
    stale_request[2] = args[2].model_copy(update={"expected_turn_index": 1})
    with pytest.raises(ValueError, match="stale progress revision"):
        prepare_progress_commit(candidate, *stale_request, scope=SCOPE, limits=LIMITS,
            checkpoints=(cp,), expected_revision=0)



def test_blocked_new_attempt_at_full_capacity_stays_a_noop():
    args = context()
    cp = begin(args, AdmittedProgressLimits(3, 8, 8, 0))
    records = tuple(
        replace(cp, identity=replace(cp.identity, project_id=f"other-{index}"))
        for index in range(MAX_RECORDS)
    )
    limits = AdmittedProgressLimits(3, 8, 8, 0)
    candidate = compute(args, cp, limits)
    before = args[1].model_dump_json()

    actual = prepare(candidate, args, records, new=True, limits=limits)

    assert candidate.result.status == "blocked"
    assert actual.checkpoints_before == actual.checkpoints_after == records
    assert actual.writes == () and actual.elapsed_minutes == 0
    assert args[1].model_dump_json() == before
