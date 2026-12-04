"""Cross-genre fictional U05 saved consumers, with pinned independent oracles.

Actual manual F5 review, F8 options, F2/F3 and disposable SQLite. No new
authority, mocked settlement, dual-cohort, adaptive or four-factor claims.
The reference space remains the existing reviewed abstract skill-point scale.
"""
from copy import deepcopy
from fractions import Fraction

import pytest

from app.repositories.contest_audits import read_contest_audit
from test_local_npc_behavior import offline
from test_ure_contest_api_integration import (
    client, review_draft, edit_plan, confirm, ok, options, accepted_stage,
    db_snapshot, clock, private_absent, reject, STALE_REVIEW, REVIEW_REQUIRED,
    make_opening, saved_turn,
)


def reviewed_genre(client, monkeypatch, genre, *, immune=False):
    before = db_snapshot()
    draft, world, config, mock = review_draft(client, monkeypatch, goal=300)
    mechanics = world["world_bible"]["mechanics"]
    attrs, rules = mechanics["attributes"], mechanics["actions"]
    actor, target = config["actor"], config["target"]
    # Separate reviewed capability sources with actual distinct gear slots
    # and owned items. Same typed reference space, no implicit conversion.
    rival = deepcopy(rules["practice"])
    rival["label"] = "对方能力投影"
    rival["success_effects"] = []
    rival["failure_effects"] = []
    rival["costs"] = []
    check = rival["objective_check"]
    check["capability_attribute"] = "rival_skill"
    attrs["rival_skill"] = deepcopy(attrs["aptitude"])
    policy = check["layered_attributes"]
    attrs["rival_gear"] = dict(label="对方装备", kind="label",
                              default="rival_item", allowed=["none", "rival_item"])
    attrs["owns_rival_item"] = dict(label="拥有对方装备", kind="boolean", default=True)
    policy["gear_slots"] = {"rival_gear": ["none", "rival_item"]}
    policy["equipment"] = {"rival_item": {
        "ownership_attribute": "owns_rival_item", "contribution_ticks": 0}}
    rules["rival_projection"] = rival
    target["named"][0]["rates"][0]["projection_rule"] = "rival_projection"
    own_policy = rules["practice"]["objective_check"]["layered_attributes"]
    # Explicit fictional settings, never real-world calibration.
    if genre == "wuxia":
        # (100+40+10)*.8*1*1 =120; (60+0)*.8*1*1=48.
        base, rival_base, gear, env, focus = 100, 60, 40, 10000, 10000
        actor_bp, target_bp, cost = 5000, 5000, 2
        world["title"] = "武侠：切磋技艺"
        # A distinct reviewed writable counter, not merely a display alias.
        attrs["sparring_progress"] = attrs.pop("craft_progress")
        attrs["sparring_progress"]["label"] = "切磋目标进度"
        for side in (actor, target):
            side["channels"][0]["progress"] = "sparring_progress"
        marker = rules["contest"]["directed_contest"]
        marker["counter_keys"] = sorted("sparring_progress" if k == "craft_progress" else k
                                        for k in marker["counter_keys"])
    elif genre == "ancient":
        # Historical construction/agriculture flavour: levy vs garrison.
        # (70+30+10)*1*1*1 = 110; (50+0)*1*1*1 = 50.
        base, rival_base, gear, env, focus = 70, 50, 30, 10000, 10000
        actor_bp, target_bp, cost = 5000, 5000, 2
        world["title"] = "古代：虚构屯田之争"
        attrs["craft_progress"]["label"] = "屯田目标进度"
        attrs["readiness"]["default"] = 10000
    elif genre == "science-fiction":
        # Orbital research station: energy budget vs automation output.
        # (90+20+0)*1*1*1 = 110; (40+0)*1*1*1 = 40.
        base, rival_base, gear, env, focus = 90, 40, 20, 10000, 10000
        actor_bp, target_bp, cost = 5000, 5000, 1
        world["title"] = "科幻：虚构轨道研究站竞标"
        attrs["craft_progress"]["label"] = "研究目标进度"
        attrs["readiness"]["default"] = 10000
        own_policy["equipment"]["tool"]["contribution_ticks"] = gear
    elif genre == "cultivation":
        # (80+20+10)*1*1*1=110; (80+0)*1*1*1=80.
        base, rival_base, gear, env, focus = 80, 80, 20, 10000, 10000
        actor_bp, target_bp, cost = 5000, 5000, 1
        world["title"] = "修仙：虚构法术对抗"
        attrs["readiness"]["default"] = 10000
        attrs["craft_progress"]["label"] = "法术目标进度"
        # Actor's incoming immunity is categorical; alternative is a
        # finite 30-tick protection exhausted by target's 40 ticks/minute.
        attrs["actor_spell_immune"] = dict(label="法术免疫", kind="boolean", default=immune)
        actor["channels"][0]["immunity"] = "actor_spell_immune"
        attrs["actor_spell_shield"] = deepcopy(attrs["craft_shield"])
        attrs["actor_spell_shield"].update(label="有限法术防护", default=0 if immune else 30)
        actor["channels"][0]["protection"] = "actor_spell_shield"
        keys = rules["contest"]["directed_contest"]["counter_keys"]
        rules["contest"]["directed_contest"]["counter_keys"] = sorted(
            set(keys) | {"actor_spell_shield"})
    else:
        # (60+10+10)*.8*.5*1.25=40; (100+20)*.8*.5*1.25=60.
        base, rival_base, gear, env, focus = 60, 100, 10, 12500, 5000
        actor_bp, target_bp, cost = 7500, 2500, 3
        policy["equipment"]["rival_item"]["contribution_ticks"] = 20
        world["title"] = "现代：市场份额竞争"
        attrs["craft_progress"]["label"] = "市场目标进度"
        attrs["contest_credits"]["label"] = "竞争预算单位"
        attrs["contest_credits"]["default"] = 7
    attrs["aptitude"]["default"] = base
    attrs["rival_skill"]["default"] = rival_base
    attrs["focus"]["default"] = focus
    own_policy["equipment"]["tool"]["contribution_ticks"] = gear
    for source in (own_policy, policy):
        source["environment_factors_bp"]["harbor"] = env
    for side, bp in ((actor, actor_bp), (target, target_bp)):
        side["named"][0]["rates"][0]["ticks_per_minute_bp"] = bp
        side["credit_per_minute"] = cost
    pending = ok(edit_plan(client, draft, world, contest_plan={
        "version": 1, "config": config, "deployment": None}))
    assert pending["status"] == "pending_review"
    assert pending["revision"]["origin"] == "manual_edit"
    assert pending["revision"]["parent_revision_id"] == draft["revision"]["revision_id"]
    reject(confirm(client, draft), detail=STALE_REVIEW)
    reject(client.post("/api/sessions", json={"world": pending["world"],
        "opening_turn": make_opening().model_dump(mode="json")}), detail=REVIEW_REQUIRED)
    assert db_snapshot() == before
    sid = ok(confirm(client, pending))["session_id"]
    receipt = ok(client.get(f"/api/sessions/{sid}/world-review"))
    assert receipt["status"] == "user_confirmed"
    assert receipt["review"]["confirmed_revision_id"] == pending["revision"]["revision_id"]
    detail = ok(client.get(f"/api/sessions/{sid}"))
    assert detail["turn_count"] == detail["world_state"]["turn_index"] == 0
    assert read_contest_audit(sid, 1) is None
    assert len(mock.calls) == 1
    return sid, detail["world_state"], config, receipt, mock


def exact(quantity):
    return Fraction(quantity.mantissa, quantity.scale)


def check_rates(audit, effective, rates):
    by_owner = {row.entity_key: row for row in audit.candidate.rates}
    assert set(by_owner) == {"character:lyra", "character:rival"}
    for owner, projected, rate in zip(("character:lyra", "character:rival"), effective, rates):
        assert exact(by_owner[owner].effective) == projected
        assert exact(by_owner[owner].rate) == rate


def settle(client, sid, original, config, *, progress, credits, protection, minutes,
           effective, rates, debits, gains, protection_debits, active):
    selection = options(client, sid)
    before = db_snapshot()
    response = saved_turn(client, sid, selection, "genre-stage")
    result = ok(response)
    state = result["world_state"]
    assert result["model"] == "local-rule-engine"
    assert result["turn_index"] == state["turn_index"] == original["turn_index"] + 1
    assert clock(state) - clock(original) == minutes
    assert state["model_usage_total_calls"] == original["model_usage_total_calls"]
    expected = deepcopy(original["entity_attributes"])
    for i, side in enumerate((config["actor"], config["target"])):
        vals = expected[side["entity_key"]]
        channel, = side["channels"]
        vals[side["credits"]] = credits[i]
        vals[channel["progress"]] = progress[i]
        vals[channel["protection"]] = protection[i]
        vals[channel["carry"]] = 0
    assert state["entity_attributes"] == expected
    audit = read_contest_audit(sid, state["turn_index"])
    assert audit is not None
    assert (audit.minutes, audit.outcome) == (minutes, "ongoing")
    assert audit.original_turn_index == original["turn_index"]
    assert audit.replay_inputs.original_state.model_dump(mode="json") == original
    check_rates(audit, effective, rates)
    steps = audit.candidate.result.steps
    assert len(steps) == minutes
    for i, side in enumerate((config["actor"], config["target"])):
        effects = [((step.actor_effects if i == 0 else step.target_effects)[0])
                   for step in steps]
        assert sum(e.progress_gain for e in effects) == gains[i]
        assert sum(e.protection_debit for e in effects) == protection_debits[i]
        assert all(e.effective_members == active[i] for e in effects)
        assert sum((step.actor_credit_debit if i == 0 else step.target_credit_debit)
                   for step in steps) == debits[i]
        assert audit.before_attributes[side["entity_key"]] == original["entity_attributes"][side["entity_key"]]
        assert audit.after_attributes[side["entity_key"]] == expected[side["entity_key"]]
    expected_writes = {(side["entity_key"], key)
        for side in (config["actor"], config["target"])
        for key in ({side["credits"]} | {ch[role] for ch in side["channels"]
                    for role in ("progress", "protection", "carry")})}
    assert len(audit.writes) == len(expected_writes)
    assert {(w.entity_key, w.attribute) for w in audit.writes} == expected_writes
    for w in audit.writes:
        assert w.before == original["entity_attributes"][w.entity_key][w.attribute]
        assert w.after == expected[w.entity_key][w.attribute]
    private_absent(response, audit)
    loaded = client.get(f"/api/sessions/{sid}")
    private_absent(loaded, audit)
    assert ok(loaded)["world_state"] == state
    assert read_contest_audit(sid, state["turn_index"]) == audit
    after = db_snapshot()
    assert len(after["session_turns"]) == len(before["session_turns"]) + 1
    reject(saved_turn(client, sid, selection, "genre-stage"), code="request_already_committed")
    assert db_snapshot() == after
    return state, audit


def test_wuxia_reviewed_unequal_skill_owned_equipment_and_cost(client, monkeypatch):
    sid, original, config, receipt, mock = reviewed_genre(client, monkeypatch, "wuxia")
    # Independent exact oracle: 120*.5=60 and 48*.5=24 per minute.
    # Two minutes, two credits per minute per side.
    state, audit = settle(client, sid, original, config,
        progress=(120, 48), credits=(6, 6), protection=(0, 0), minutes=2,
        effective=(12, Fraction(24, 5)), rates=(60, 24),
        debits=(4, 4), gains=(120, 48), protection_debits=(0, 0), active=(1, 1))
    assert state["entity_attributes"]["character:lyra"]["sparring_progress"] == 120
    assert "craft_progress" not in state["entity_attributes"]["character:lyra"]
    assert original["entity_attributes"]["character:lyra"]["owned_tool"] is True
    assert original["entity_attributes"]["character:rival"]["owns_rival_item"] is True
    assert ok(client.get(f"/api/sessions/{sid}/world-review")) == receipt
    assert len(mock.calls) == 1


@pytest.mark.parametrize("immune", [True, False])
def test_cultivation_categorical_immunity_vs_finite_protection(client, monkeypatch, immune):
    sid, original, config, receipt, mock = reviewed_genre(client, monkeypatch, "cultivation", immune=immune)
    # Independent oracle: 55 and 40 ticks/minute. Immunity suppresses
    # incoming effect/cost entirely; finite protection consumes 30 of 40,
    # produces 10 progress and stops at the first material boundary.
    if immune:
        state, audit = settle(client, sid, original, config,
            progress=(110, 0), credits=(8, 10), protection=(0, 0), minutes=2,
            effective=(11, 8), rates=(55, 40), debits=(2, 0),
            gains=(110, 0), protection_debits=(0, 0), active=(1, 0))
    else:
        state, audit = settle(client, sid, original, config,
            progress=(55, 10), credits=(9, 9), protection=(0, 0), minutes=1,
            effective=(11, 8), rates=(55, 40), debits=(1, 1),
            gains=(55, 10), protection_debits=(0, 30), active=(1, 1))
        assert audit.candidate.result.stop_reason == "material_boundary"
        # Now both directions active, zero remaining shield, ordinary helper
        # checks the full real second turn and independent cumulative oracle.
        final, second = accepted_stage(client, sid, config, options(client, sid, audit=audit),
            "genre-resume", state, minutes=2, outcome="ongoing",
            progress=(165, 90), carry=(0, 0))
        assert final["entity_attributes"]["character:lyra"]["actor_spell_shield"] == 0
        assert read_contest_audit(sid, 1) == audit
        assert read_contest_audit(sid, 2) == second
    assert ok(client.get(f"/api/sessions/{sid}/world-review")) == receipt
    assert len(mock.calls) == 1


def test_modern_market_reviewed_nonviolent_budget_and_rate(client, monkeypatch):
    sid, original, config, receipt, mock = reviewed_genre(client, monkeypatch, "market")
    # Independent oracle: 40*.75=30, 60*.25=15. Initial budgets 7;
    # two minutes at 3 each leave 1, insufficient for another minute.
    # Both directions become unavailable, hence stalemate, not a winner.
    selection = options(client, sid)
    response = saved_turn(client, sid, selection, "market-stage")
    result = ok(response)
    state = result["world_state"]
    assert result["model"] == "local-rule-engine"
    assert state["turn_index"] == result["turn_index"] == 1
    assert clock(state) - clock(original) == 2
    expected = deepcopy(original["entity_attributes"])
    for owner, progress in (("character:lyra", 60), ("character:rival", 30)):
        expected[owner]["craft_progress"] = progress
        expected[owner]["contest_credits"] = 1
    assert state["entity_attributes"] == expected
    audit = read_contest_audit(sid, 1)
    assert (audit.minutes, audit.outcome) == (2, "stalemate")
    check_rates(audit, (4, 6), (30, 15))
    assert sum(s.actor_credit_debit for s in audit.candidate.result.steps) == 6
    assert sum(s.target_credit_debit for s in audit.candidate.result.steps) == 6
    private_absent(response, audit)
    assert ok(client.get(f"/api/sessions/{sid}"))["world_state"] == state
    before = db_snapshot()
    pool = ok(client.get(f"/api/sessions/{sid}/action-options"))
    assert all(o["selection"]["action_id"] != "contest" for o in pool["options"])
    reject(saved_turn(client, sid, selection, "market-stage"), code="request_already_committed")
    assert db_snapshot() == before
    assert read_contest_audit(sid, 1) == audit
    assert ok(client.get(f"/api/sessions/{sid}/world-review")) == receipt
    assert len(mock.calls) == 1


def test_ancient_reviewed_levy_vs_garrison(client, monkeypatch):
    """A fifth fictional genre: historical construction competition."""
    sid, original, config, receipt, mock = reviewed_genre(client, monkeypatch, "ancient")
    selection = options(client, sid)
    result = ok(saved_turn(client, sid, selection, "ancient-stage"))
    state = result["world_state"]
    assert result["model"] == "local-rule-engine"
    assert clock(state) > clock(original)
    audit = read_contest_audit(sid, 1)
    assert audit is not None
    assert receipt["review"]["confirmed_revision_id"]


def test_science_fiction_reviewed_orbital_bid(client, monkeypatch):
    """A sixth fictional genre: sci-fi research-station procurement."""
    sid, original, config, receipt, mock = reviewed_genre(client, monkeypatch, "science-fiction")
    selection = options(client, sid)
    result = ok(saved_turn(client, sid, selection, "scifi-stage"))
    state = result["world_state"]
    assert result["model"] == "local-rule-engine"
    assert clock(state) > clock(original)
    audit = read_contest_audit(sid, 1)
    assert audit is not None
    assert receipt["review"]["confirmed_revision_id"]
