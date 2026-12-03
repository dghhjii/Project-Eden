"""R04: real saved two-named-member contest with a shared participation cap.

The only independent variable is the reviewed faction participation cap.
The same synthetic world fixture is instantiated as two isolated saved sessions
(cap=2 and cap=1); no save rows or runtime state are edited directly.
"""
from copy import deepcopy
from fractions import Fraction

from app.repositories.contest_audits import read_contest_audit
from app.repositories.sessions import get_session
from app.services.ure_contest_review_binding import DEPLOYMENT_POLICY
from test_local_npc_behavior import offline  # registers the imported client fixture
from test_ure_contest_api_integration import (
    accepted_stage,
    authored_contest,
    client,
    db_snapshot,
    edit_plan,
    options,
    ordinary_control,
    reject,
    saved_turn,
)
from test_world_review_lifecycle import compile_draft, install_mock, confirm, ok


def _reviewed_two_member_session(client, monkeypatch, *, cap):
    """Create a real F5-reviewed saved world with Rival and Scribe in Guild."""
    world, config = authored_contest(group=True, goal=1000)
    rival = next(c for c in world.world_bible.characters if c.id == "rival")
    world.world_bible.characters.append(
        rival.model_copy(deep=True, update={"id": "scribe", "name": "Scribe"})
    )
    world.world_bible.mechanics["attributes"]["contest_cap"]["default"] = cap

    # Same reviewed effective capability (110) but distinguishable rates:
    # Rival=55/minute; Scribe=27.5/minute; player actor=55/minute.
    config["actor"]["named"][0]["rates"][0]["ticks_per_minute_bp"] = 5000
    rival_binding = deepcopy(config["target"]["named"][0])
    rival_binding["rates"][0]["ticks_per_minute_bp"] = 5000
    scribe_binding = deepcopy(rival_binding)
    scribe_binding["entity_key"] = "character:scribe"
    scribe_binding["rates"][0]["ticks_per_minute_bp"] = 2500

    # Deliberately submit reverse order. The reviewed adapter must canonicalize
    # the actual named population by entity_key, not preserve request order.
    config["target"]["named"] = [scribe_binding, rival_binding]
    names = ["character:rival", "character:scribe"]

    raw = world.model_dump(mode="json")
    mock = install_mock(monkeypatch, raw)
    draft = ok(compile_draft(
        client, source="Synthetic harbor craft contest: Lyra versus Rival and Scribe of Guild."
    ))
    assert draft["status"] == "pending_review"
    assert len(mock.calls) == 1

    proposed = deepcopy(draft["world"])
    proposed["world_bible"]["mechanics"] = deepcopy(raw["world_bible"]["mechanics"])
    # The actual F5 manual edit explicitly confirms both fictional affiliations.
    for character_id in ("rival", "scribe"):
        member, = [
            c for c in proposed["world_bible"]["characters"]
            if c["id"] == character_id
        ]
        member["faction_ids"] = ["guild"]

    config["world_id"] = proposed["id"]
    plan = {
        "version": 1,
        "config": config,
        "deployment": {
            "policy": DEPLOYMENT_POLICY,
            "owner_key": "faction:guild",
            "location_id": "harbor",
            "named_keys": names,
            "cohort_id": None,
            "distribution_digest": None,
        },
    }
    pending = ok(edit_plan(client, draft, proposed, contest_plan=plan))
    assert pending["status"] == "pending_review"
    assert pending["revision"]["origin"] == "manual_edit"
    created = ok(confirm(client, pending))
    sid = created["session_id"]
    saved = get_session(sid)
    assert saved["world_review"].confirmed_revision_id == pending["revision"]["revision_id"]
    original = saved["world_state"].model_dump(mode="json")
    roster, = [
        f for f in original["faction_states"] if f["faction_id"] == "guild"
    ]
    assert sorted(roster["member_character_ids"]) == ["rival", "scribe"]
    assert original["entity_attributes"]["faction:guild"]["contest_cap"] == cap
    assert read_contest_audit(sid, 1) is None
    return sid, saved, config, mock


def _assert_canonical_two_member_effect(audit, *, cap, target_output):
    """Prove identity selection from canonical order plus distinct exact rates."""
    stage = audit.candidate.result
    names = ["character:rival", "character:scribe"]

    assert [
        (p.population_key, p.first, p.count, p.named)
        for p in stage.before.target.population
    ] == [
        ("character:rival", 0, 1, True),
        ("character:scribe", 0, 1, True),
    ]
    assert stage.before.target.participation_cap == cap
    assert stage.target_after.population == stage.before.target.population
    assert stage.actor_after.population == stage.before.actor.population

    # Both reviewed members remain in the saved evidence, even when cap=1.
    # The effect's exact aggregate rate proves which canonical member actually
    # contributed: Rival alone is 55; Rival+Scribe is 55+27.5=82.5.
    rates = {
        (r.entity_key, r.channel): Fraction(r.rate.mantissa, r.rate.scale)
        for r in audit.candidate.rates
    }
    assert len(audit.candidate.rates) == len(rates) == 3
    assert rates == {
        ("character:lyra", "craft"): Fraction(55),
        ("character:rival", "craft"): Fraction(55),
        ("character:scribe", "craft"): Fraction(55, 2),
    }

    assert [
        ref.storage_key for ref in audit.replay_inputs.request.participant_refs
    ] == names
    assert [
        ref.storage_key for ref in audit.replay_inputs.proposal.participant_refs
    ] == names

    assert len(stage.steps) == 2
    for step in stage.steps:
        actor_effect, = step.actor_effects
        target_effect, = step.target_effects
        assert (actor_effect.effective_members, target_effect.effective_members) == (1, cap)
        assert Fraction(actor_effect.exact_rate.mantissa, actor_effect.exact_rate.scale) == 55
        expected_target_rate = Fraction(165, 2) if cap == 2 else Fraction(55)
        assert Fraction(
            target_effect.exact_rate.mantissa, target_effect.exact_rate.scale
        ) == expected_target_rate
        if cap == 1:
            # Canonical key order puts Rival before Scribe. The observed exact
            # rate is Rival's 55, not Scribe's 27.5: Scribe contributed zero.
            assert target_effect.exact_rate == audit.candidate.rates[1].rate or (
                Fraction(target_effect.exact_rate.mantissa, target_effect.exact_rate.scale)
                == rates[("character:rival", "craft")]
            )
            assert Fraction(
                target_effect.exact_rate.mantissa, target_effect.exact_rate.scale
            ) != rates[("character:scribe", "craft")]
        assert (step.actor_credit_debit, step.target_credit_debit) == (1, 1)
        for effect in (actor_effect, target_effect):
            assert effect.generated == (
                effect.protection_debit + effect.progress_gain + effect.unused
            )

    assert sum(s.actor_effects[0].progress_gain for s in stage.steps) == 110
    assert sum(s.target_effects[0].progress_gain for s in stage.steps) == target_output


def _run_two_stages(client, monkeypatch, *, cap, target_per_stage):
    sid, saved, config, mock = _reviewed_two_member_session(
        client, monkeypatch, cap=cap
    )
    original = saved["world_state"].model_dump(mode="json")
    first_id = f"r04-cap-{cap}-first"
    first_selection = options(client, sid, group=True)
    first, first_audit = accepted_stage(
        client, sid, config, first_selection, first_id, original,
        minutes=2, outcome="ongoing", progress=(110, target_per_stage),
        carry=(0, 0),
    )
    _assert_canonical_two_member_effect(
        first_audit, cap=cap, target_output=target_per_stage
    )
    assert first["faction_states"] == original["faction_states"]
    assert first["entity_attributes"]["faction:guild"]["contest_credits"] == (
        original["entity_attributes"]["faction:guild"]["contest_credits"] - 2
    )

    # A committed duplicate and an old F8 option are both real HTTP rejects;
    # compare every durable table/sequence before and after each request.
    committed_first = db_snapshot()
    reject(
        saved_turn(client, sid, first_selection, first_id),
        code="request_already_committed",
    )
    assert db_snapshot() == committed_first
    reject(
        saved_turn(client, sid, first_selection, f"r04-cap-{cap}-stale-after-first"),
        code="invalid_action_option",
    )
    assert db_snapshot() == committed_first

    second_id = f"r04-cap-{cap}-second"
    second_selection = options(client, sid, group=True, audit=first_audit)
    second, second_audit = accepted_stage(
        client, sid, config, second_selection, second_id, first,
        minutes=2, outcome="ongoing",
        progress=(220, target_per_stage * 2), carry=(0, 0),
    )
    _assert_canonical_two_member_effect(
        second_audit, cap=cap, target_output=target_per_stage
    )
    assert second["faction_states"] == original["faction_states"]
    assert second["entity_attributes"]["faction:guild"]["contest_credits"] == (
        original["entity_attributes"]["faction:guild"]["contest_credits"] - 4
    )

    # read_contest_audit validates and independently replays the complete
    # persisted SQLite history, including the prior turn's counter continuity.
    assert read_contest_audit(sid, 1) == first_audit
    assert read_contest_audit(sid, 2) == second_audit
    persisted = get_session(sid)
    assert persisted["turn_count"] == 2
    assert persisted["world_state"].model_dump(mode="json") == second
    assert persisted["world_review"] == saved["world_review"]
    assert len(db_snapshot()["session_turns"]) >= 2

    committed_second = db_snapshot()
    reject(
        saved_turn(client, sid, second_selection, second_id),
        code="request_already_committed",
    )
    assert db_snapshot() == committed_second
    reject(
        saved_turn(client, sid, first_selection, f"r04-cap-{cap}-stale-after-second"),
        code="invalid_action_option",
    )
    assert db_snapshot() == committed_second
    assert len(mock.calls) == 1
    return {
        "actor_total": second["entity_attributes"]["character:lyra"]["craft_progress"]
        - original["entity_attributes"]["character:lyra"]["craft_progress"],
        "target_total": second["entity_attributes"]["faction:guild"]["craft_progress"]
        - original["entity_attributes"]["faction:guild"]["craft_progress"],
        "actor_credit_debit": original["entity_attributes"]["character:lyra"]["contest_credits"]
        - second["entity_attributes"]["character:lyra"]["contest_credits"],
        "target_credit_debit": original["entity_attributes"]["faction:guild"]["contest_credits"]
        - second["entity_attributes"]["faction:guild"]["contest_credits"],
    }


def test_real_saved_two_named_member_participation_cap_one_vs_two(client, monkeypatch):
    # Two isolated saved instances of the same synthetic world fixture; the
    # reviewed cap is the sole variable. No direct state/SQLite mutation.
    cap_two = _run_two_stages(
        client, monkeypatch, cap=2, target_per_stage=165
    )
    cap_one = _run_two_stages(
        client, monkeypatch, cap=1, target_per_stage=110
    )

    # The player actor is invariant; only the target's selected participation
    # changes. Group credit is charged once per active minute, not per member.
    assert cap_two["actor_total"] == cap_one["actor_total"] == 220
    assert cap_two["target_total"] == 330
    assert cap_one["target_total"] == 220
    assert cap_two["actor_credit_debit"] == cap_one["actor_credit_debit"] == 4
    assert cap_two["target_credit_debit"] == cap_one["target_credit_debit"] == 4

    # Real ordinary saved action remains a positive control outside U05.
    ordinary_sid = ordinary_control(client)
    assert read_contest_audit(ordinary_sid, 1) is None
