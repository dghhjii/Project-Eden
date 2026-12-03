"""Pure homogeneous anonymous population through the real reviewed saved consumer."""
from copy import deepcopy
from fractions import Fraction

from app.database import get_connection
from app.repositories.contest_audits import read_contest_audit
from app.repositories.sessions import get_session
from app.schemas import WorldDefinition
from app.services.ure_cohort_initialization import read_cohort_record, cohort_read_summary
from app.services.ure_contest_channels import RATE_SCALE
from app.services.ure_contest_review_binding import DEPLOYMENT_POLICY
from test_local_npc_behavior import offline
from test_ure_contest_api_integration import (
    client, review_draft, edit_plan, options, accepted_stage, RULE,
)
from test_world_review_lifecycle import confirm, ok


def test_pure_homogeneous_cohort_conserves_population_and_shared_settlement(client, monkeypatch):
    # D's separate homogeneous fixture: ten anonymous individuals, a single
    # reviewed band of 40 ticks, no named target, no promotion or mixed bands.
    draft, proposed, config, mock = review_draft(
        client, monkeypatch, group=True, cohort=True, goal=1000)
    marker = proposed["world_bible"]["mechanics"]["actions"][RULE].pop("directed_contest")
    for character in proposed["world_bible"]["characters"]:
        character["faction_ids"] = [f for f in character["faction_ids"] if f != "guild"]
    proposed["world_bible"]["mechanics"]["attributes"]["contest_cap"]["default"] = 10
    cohort_plan = {
        "version": 1, "cohort_id": "harbor-group", "attribute_id": "aptitude",
        "template_ref": "synthetic-student", "promotion_rule_id": "meet_member",
        "location_id": "harbor", "promotion_limit": 2,
        "bands": [{"tick": 40, "count": 10}],
    }
    cohort_revision = ok(edit_plan(client, draft, proposed, cohort_plan=cohort_plan))
    assert cohort_revision["revision"]["origin"] == "manual_edit"
    proposed = deepcopy(cohort_revision["world"])
    record = read_cohort_record(WorldDefinition.model_validate(proposed))
    assert record is not None
    config["target"]["named"] = []
    config["target"]["cohort"] = {
        "cohort_id": record.plan.cohort_id,
        "distribution_digest": record.distribution_digest,
        "channel": "craft", "ticks_per_minute_bp": 10000,
    }
    proposed["world_bible"]["mechanics"]["actions"][RULE]["directed_contest"] = marker
    plan = {"version": 1, "config": config, "deployment": {
        "policy": DEPLOYMENT_POLICY, "owner_key": "faction:guild",
        "location_id": "harbor", "named_keys": [],
        "cohort_id": record.plan.cohort_id,
        "distribution_digest": record.distribution_digest,
    }}
    pending = ok(edit_plan(client, cohort_revision, proposed, contest_plan=plan))
    assert pending["revision"]["origin"] == "manual_edit"
    assert pending["revision"]["parent_revision_id"] == cohort_revision["revision"]["revision_id"]
    sid = ok(confirm(client, pending))["session_id"]
    saved = get_session(sid)
    world, initial = saved["world"], saved["world_state"]
    assert saved["world_review"].confirmed_revision_id == pending["revision"]["revision_id"]
    original = initial.model_dump(mode="json")
    roster, = [f for f in original["faction_states"] if f["faction_id"] == "guild"]
    assert roster["member_character_ids"] == []
    assert original["entity_attributes"]["faction:guild"]["contest_cap"] == 10
    assert original["entity_attributes"]["character:lyra"]["contest_credits"] == 10
    assert original["entity_attributes"]["faction:guild"]["contest_credits"] == 10
    summary = cohort_read_summary(world, initial)
    assert summary.population == summary.remaining == 10
    assert [(b.tick, b.count) for b in summary.remaining_bands] == [(40, 10)]
    assert summary.promoted == ()
    assert not any(k.startswith("character:ure-cohort-") for k in original["entity_attributes"])
    assert read_contest_audit(sid, 1) is None

    # The existing actual HTTP helper asserts exact resource/carry/write/event
    # arithmetic, elapsed time, persisted state, and privacy, not a mock result.
    selection = options(client, sid, group=True)
    state, audit = accepted_stage(
        client, sid, config, selection, "pure-homogeneous-stage", original,
        minutes=2, outcome="ongoing", progress=(111, 800),
        carry=(RATE_SCALE // 10, 0))
    stage = audit.candidate.result
    assert audit.review_revision_id == pending["revision"]["revision_id"]
    assert audit.original_turn_index == 0 and audit.turn_index == 1
    assert audit.replay_inputs.binding.target.named == ()
    for action in (audit.replay_inputs.request, audit.replay_inputs.proposal):
        assert [r.storage_key for r in action.target_refs] == ["faction:guild"]
        assert not action.participant_refs
    actor, = stage.before.actor.population
    aggregate, = stage.before.target.population
    assert (actor.population_key, actor.first, actor.count, actor.named) == (
        "character:lyra", 0, 1, True)
    assert (aggregate.population_key, aggregate.first, aggregate.count, aggregate.named) == (
        f"cohort:{record.distribution_digest[:48]}:00", 0, 10, False)
    assert stage.before.target.participation_cap == 10
    assert stage.actor_after.population == stage.before.actor.population
    assert stage.target_after.population == stage.before.target.population
    rates = {(r.entity_key, r.channel): Fraction(r.rate.mantissa, r.rate.scale)
             for r in audit.candidate.rates}
    assert len(audit.candidate.rates) == len(rates) == 2
    assert rates == {("character:lyra", "craft"): Fraction(1111, 20),
                     (aggregate.population_key, "craft"): Fraction(40)}
    assert len(stage.steps) == 2
    for step in stage.steps:
        ae, = step.actor_effects
        te, = step.target_effects
        assert (ae.effective_members, te.effective_members) == (1, 10)
        assert Fraction(te.exact_rate.mantissa, te.exact_rate.scale) == 400
        assert (step.actor_credit_debit, step.target_credit_debit) == (1, 1)
        for effect in (ae, te):
            assert effect.generated == effect.protection_debit + effect.progress_gain + effect.unused
    assert sum(s.target_effects[0].progress_gain for s in stage.steps) == 800
    assert state["entity_attributes"]["character:lyra"]["contest_credits"] == 8
    assert state["entity_attributes"]["faction:guild"]["contest_credits"] == 8
    assert state["faction_states"] == original["faction_states"]
    assert state["entity_states"] == original["entity_states"]
    assert set(state["entity_attributes"]) == set(original["entity_attributes"])

    persisted = get_session(sid)
    assert persisted["turn_count"] == 1
    assert persisted["world_state"].model_dump(mode="json") == state
    assert persisted["world_review"] == saved["world_review"]
    assert cohort_read_summary(persisted["world"], persisted["world_state"]) == summary
    with get_connection() as db:
        rows = db.execute(
            "SELECT turn_index, contest_audit_json, contest_audit_action_id, "
            "contest_audit_commitment FROM session_turns WHERE session_id=? ORDER BY turn_index",
            (sid,)).fetchall()
    row, = rows
    assert row[0] == 1 and row[1]
    assert row[2] == audit.action_id and row[3] == audit.commitment
    assert read_contest_audit(sid, 1) == audit
    assert read_contest_audit(sid, 2) is None
    assert len(mock.calls) == 1
