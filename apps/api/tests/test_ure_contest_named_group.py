"""Actual reviewed small named-group consumer; one bounded fictional craft stage."""
from copy import deepcopy
from fractions import Fraction

from app.repositories.contest_audits import read_contest_audit
from app.repositories.sessions import get_session
from app.services.ure_contest_review_binding import DEPLOYMENT_POLICY
from test_local_npc_behavior import offline  # fixture dependency for imported client
from test_ure_contest_api_integration import (
    client, authored_contest, clock, edit_plan, options, saved_turn,
)
from test_world_review_lifecycle import compile_draft, install_mock, confirm, ok


def test_two_named_members_contribute_once_to_reviewed_faction_contest(client, monkeypatch):
    # Real U02 layered capability is 110 ticks per person. Distinct reviewed
    # conversion rates make each NPC's independent contribution observable.
    world, config = authored_contest(group=True, goal=1000)
    rival = next(c for c in world.world_bible.characters if c.id == "rival")
    world.world_bible.characters.append(rival.model_copy(
        deep=True, update={"id": "scribe", "name": "Scribe"}))
    world.world_bible.mechanics["attributes"]["contest_cap"]["default"] = 2
    config["actor"]["named"][0]["rates"][0]["ticks_per_minute_bp"] = 5000
    config["target"]["named"][0]["rates"][0]["ticks_per_minute_bp"] = 5000
    second = deepcopy(config["target"]["named"][0])
    second["entity_key"] = "character:scribe"
    second["rates"][0]["ticks_per_minute_bp"] = 2500
    config["target"]["named"].append(second)
    names = ["character:rival", "character:scribe"]
    raw = world.model_dump(mode="json")
    mock = install_mock(monkeypatch, raw)
    draft = ok(compile_draft(client, source=(
        "Synthetic harbor craft contest: Lyra versus Rival and Scribe of Guild.")))
    assert draft["status"] == "pending_review"
    proposed = deepcopy(draft["world"])
    proposed["world_bible"]["mechanics"] = deepcopy(raw["world_bible"]["mechanics"])
    # Real manual F5 authoring supplies explicit faction affiliations.
    for key in ("rival", "scribe"):
        member, = [c for c in proposed["world_bible"]["characters"] if c["id"] == key]
        member["faction_ids"] = ["guild"]
    config["world_id"] = proposed["id"]
    plan = {"version": 1, "config": config, "deployment": {
        "policy": DEPLOYMENT_POLICY, "owner_key": "faction:guild",
        "location_id": "harbor", "named_keys": names,
        "cohort_id": None, "distribution_digest": None}}
    pending = ok(edit_plan(client, draft, proposed, contest_plan=plan))
    assert pending["revision"]["origin"] == "manual_edit"
    created = ok(confirm(client, pending))
    sid = created["session_id"]
    saved = get_session(sid)
    assert saved["world_review"].confirmed_revision_id == pending["revision"]["revision_id"]
    original = saved["world_state"].model_dump(mode="json")
    roster, = [f for f in original["faction_states"] if f["faction_id"] == "guild"]
    assert sorted(roster["member_character_ids"]) == ["rival", "scribe"]
    assert original["entity_attributes"]["faction:guild"]["contest_cap"] == 2
    assert read_contest_audit(sid, 1) is None

    selection = options(client, sid, group=True)
    result = ok(saved_turn(client, sid, selection, "named-group-stage"))
    state = result["world_state"]
    assert result["model"] == "local-rule-engine"
    assert result["turn_index"] == state["turn_index"] == original["turn_index"] + 1 == 1
    assert clock(state) - clock(original) == 2
    assert state["model_usage_total_calls"] == original["model_usage_total_calls"]
    audit = read_contest_audit(sid, 1)
    assert audit is not None
    assert (audit.actor_key, audit.target_key, audit.minutes, audit.outcome) == (
        "character:lyra", "faction:guild", 2, "ongoing")
    assert audit.review_revision_id == pending["revision"]["revision_id"]
    for action in (audit.replay_inputs.request, audit.replay_inputs.proposal):
        assert [r.storage_key for r in action.target_refs] == ["faction:guild"]
        assert sorted(r.storage_key for r in action.participant_refs) == names
    candidate = audit.candidate
    stage = candidate.result
    assert [(p.population_key, p.first, p.count, p.named) for p in stage.before.actor.population] == [
        ("character:lyra", 0, 1, True)]
    assert [(p.population_key, p.first, p.count, p.named) for p in stage.before.target.population] == [
        ("character:rival", 0, 1, True), ("character:scribe", 0, 1, True)]
    assert stage.before.target.participation_cap == 2
    assert stage.actor_after.population == stage.before.actor.population
    assert stage.target_after.population == stage.before.target.population

    rates = {(r.entity_key, r.channel): Fraction(r.rate.mantissa, r.rate.scale)
             for r in candidate.rates}
    assert len(candidate.rates) == len(rates) == 3
    assert rates == {("character:lyra", "craft"): Fraction(55),
                     ("character:rival", "craft"): Fraction(55),
                     ("character:scribe", "craft"): Fraction(55, 2)}
    assert len(stage.steps) == 2
    for step in stage.steps:
        ae, = step.actor_effects
        te, = step.target_effects
        assert (ae.effective_members, te.effective_members) == (1, 2)
        assert Fraction(ae.exact_rate.mantissa, ae.exact_rate.scale) == 55
        assert Fraction(te.exact_rate.mantissa, te.exact_rate.scale) == Fraction(165, 2)
        assert (step.actor_credit_debit, step.target_credit_debit) == (1, 1)
        for effect in (ae, te):
            assert effect.generated == effect.protection_debit + effect.progress_gain + effect.unused
    assert sum(s.actor_effects[0].progress_gain for s in stage.steps) == 110
    assert sum(s.target_effects[0].progress_gain for s in stage.steps) == 165

    # Faction owns shared counters, not duplicated per-member writes or time.
    expected = deepcopy(original["entity_attributes"])
    for owner, gain in (("character:lyra", 110), ("faction:guild", 165)):
        assert expected[owner]["contest_credits"] == 10
        expected[owner]["contest_credits"] -= 2
        expected[owner]["craft_progress"] += gain
        assert expected[owner]["craft_carry"] == 0
    assert state["entity_attributes"] == expected
    assert len(audit.writes) == 8
    assert {(w.entity_key, w.attribute) for w in audit.writes} == {
        (owner, key) for owner in ("character:lyra", "faction:guild")
        for key in ("contest_credits", "craft_progress", "craft_shield", "craft_carry")}
    assert state["faction_states"] == original["faction_states"]
    persisted = get_session(sid)
    assert persisted["turn_count"] == 1
    assert persisted["world_state"].model_dump(mode="json") == state
    assert persisted["world_review"] == saved["world_review"]
    assert read_contest_audit(sid, 1) == audit
    assert len(mock.calls) == 1
