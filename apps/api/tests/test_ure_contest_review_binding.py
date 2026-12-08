"""Actual manual F5 confirmation + trusted saved receipt -> existing U05 binding.

Synthetic worlds and temp SQLite only. Integrated fixture submits the actual
manual contest_plan through F5 rather than pre-installing a pending record.
"""
from copy import deepcopy

import pytest

from app.schemas import WorldDefinition
from app.repositories.sessions import get_session
from app.services.ure_contest_review_binding import (
    COMPONENT, ContestReviewRequired, DEPLOYMENT_POLICY,
    prepare_contest_review_record, install_contest_review_record,
    read_contest_review_record, has_contest_review_record, remove_contest_review_record,
    validate_contest_review_binding, bind_reviewed_contest,
)
from app.services.ure_contest_adapter import build_contest_candidate, verify_contest_candidate
from app.services.ure_cohort_initialization import read_cohort_record, cohort_read_summary
from test_ure_contest_adapter import setup
from test_ure_contest_binding_config import raw_config
from test_world_review_lifecycle import api, install_mock, compile_draft, edit, confirm, ok
from test_objective_resolution import check_config

SOURCE = "Synthetic reviewed harbor contest."


def pending_world(api, monkeypatch, *, group=False, cohort=False):
    authored, _, binding, action, proposal = setup(group=group)
    if group:
        next(c for c in authored.world_bible.characters if c.id == "rival").faction_ids = ["guild"]
    if cohort:
        authored.world_bible.mechanics["actions"]["meet_member"] = {
            "label": "Meet member", "minutes": 1,
            "objective_check": check_config(formula_version=2, probability_exponent=1, difficulty=0),
        }
    raw = authored.model_dump(mode="json")
    mock = install_mock(monkeypatch, raw)
    draft = ok(compile_draft(api, source=SOURCE))
    # Same explicit authored mechanics as existing U03 manual review fixture.
    proposed = deepcopy(draft["world"])
    proposed["world_bible"]["mechanics"] = raw["world_bible"]["mechanics"]
    if group:
        # Compiler intentionally strips model-inferred affiliation; author it explicitly.
        next(c for c in proposed["world_bible"]["characters"] if c["id"] == "rival")["faction_ids"] = ["guild"]
    if cohort:
        plan = {"version": 1, "cohort_id": "harbor-group", "attribute_id": "aptitude",
                "template_ref": "synthetic-student", "promotion_rule_id": "meet_member",
                "location_id": "harbor", "promotion_limit": 2,
                "bands": [{"tick": 40, "count": 1}, {"tick": 55, "count": 9998}]}
        draft = ok(api.post("/api/worlds/review/" + draft["draft_id"] + "/edit", json={
            "expected_revision_id": draft["revision"]["revision_id"], "world": proposed,
            "cohort_plan": plan}))
        proposed = draft["world"]
    world = WorldDefinition.model_validate(proposed)
    cfg = raw_config(binding)
    cfg["world_id"] = world.id
    if cohort:
        record = read_cohort_record(world)
        cfg["target"]["cohort"] = {
            "cohort_id": record.plan.cohort_id, "distribution_digest": record.distribution_digest,
            "channel": "craft", "ticks_per_minute_bp": 10000,
        }
    deployment = None
    if group:
        c = cfg["target"]["cohort"]
        deployment = {"policy": DEPLOYMENT_POLICY, "owner_key": "faction:guild",
                      "location_id": "harbor", "named_keys": ["character:rival"],
                      "cohort_id": c["cohort_id"] if c else None,
                      "distribution_digest": c["distribution_digest"] if c else None}
    keys = {side["credits"] for side in (cfg["actor"], cfg["target"])}
    for side in (cfg["actor"], cfg["target"]):
        for channel in side["channels"]:
            keys.update(channel[k] for k in ("progress", "protection", "carry"))
    rule = world.world_bible.mechanics["actions"][cfg["rule_id"]]
    rule["minutes"] = cfg["minutes"]
    rule["directed_contest"] = {"version": 1, "counter_keys": sorted(keys)}
    return draft, world, {"version": 1, "config": cfg, "deployment": deployment}, action, proposal


def reviewed(api, monkeypatch, *, group=False, cohort=False):
    draft, world, raw, action, proposal = pending_world(api, monkeypatch, group=group, cohort=cohort)
    record = prepare_contest_review_record(world, raw, SOURCE)
    assert not has_contest_review_record(world)
    pending = ok(api.post("/api/worlds/review/" + draft["draft_id"] + "/edit", json={
        "expected_revision_id": draft["revision"]["revision_id"],
        "world": world.model_dump(mode="json"), "contest_plan": raw}))
    edited_world = WorldDefinition.model_validate(pending["world"])
    assert read_contest_review_record(edited_world) == record
    with pytest.raises(ContestReviewRequired):
        validate_contest_review_binding(edited_world, None)
    assert pending["revision"]["origin"] == "manual_edit"
    confirmed = ok(confirm(api, pending))
    saved = get_session(confirmed["session_id"])
    assert saved["world_review"].confirmed_revision_id == pending["revision"]["revision_id"]
    assert validate_contest_review_binding(saved["world"], saved["world_review"]) == record
    return saved, action, proposal


def bind(saved, **overrides):
    args = {"receipt": saved["world_review"], "scope": ("saved", saved["session_id"]),
            "rule_id": "contest"}
    args.update(overrides)
    return bind_reviewed_contest(saved["world"], saved["world_state"], **args)


@pytest.mark.parametrize("group,cohort", [(False, False), (True, False), (True, True)])
def test_actual_confirmed_world_receipt_drives_existing_candidate(api, monkeypatch, group, cohort):
    saved, action, proposal = reviewed(api, monkeypatch, group=group, cohort=cohort)
    world, state = saved["world"], saved["world_state"]
    original = state.model_dump(mode="json")
    binding = bind(saved)
    scope = ("saved", saved["session_id"])
    candidate = build_contest_candidate(world, state, binding, action, proposal,
                                        scope=scope, attempt_id=action.action_id)
    assert verify_contest_candidate(candidate, world, state, binding, action, proposal,
                                    scope=scope, attempt_id=action.action_id) == candidate
    assert candidate.result.minutes > 0
    assert state.model_dump(mode="json") == original
    assert get_session(saved["session_id"])["world_state"] == state
    if group:
        assert binding.target.deployment_ref
    if cohort:
        summary = cohort_read_summary(world, state)
        assert sum(p.count for p in candidate.result.before.target.population if not p.named) == summary.remaining
        assert binding.target.cohort.deployment_ref
        assert summary.remaining == 9999


def test_record_requires_exact_saved_manual_revision(api, monkeypatch):
    saved, _, _ = reviewed(api, monkeypatch)
    # A saved scope without a receipt (or with a wrong rule) is refused. An
    # ephemeral scope is now a lawful stateless path, so it is not in this list;
    # it is covered by the composition/stateless suite.
    for kwargs in ({"receipt": None}, {"rule_id": "practice"}):
        with pytest.raises(ContestReviewRequired):
            bind(saved, **kwargs)
    changed = saved["world"].model_copy(deep=True)
    changed.title += " changed"
    with pytest.raises(ContestReviewRequired, match="exact confirmed"):
        validate_contest_review_binding(changed, saved["world_review"])
    changed = saved["world"].model_copy(deep=True)
    component = next(e for e in changed.world_bible.entities if COMPONENT in e.components).components[COMPONENT]
    component.data["plan"]["config"]["minutes"] = 1
    with pytest.raises(ContestReviewRequired, match="exact confirmed"):
        validate_contest_review_binding(changed, saved["world_review"])
    changed = saved["world"].model_copy(deep=True)
    remove_contest_review_record(changed)
    assert validate_contest_review_binding(changed, saved["world_review"]) is None
    with pytest.raises(ContestReviewRequired):
        bind_reviewed_contest(changed, saved["world_state"], receipt=saved["world_review"],
                             scope=("saved", saved["session_id"]), rule_id="contest")


@pytest.mark.parametrize("fault", ["missing_deployment", "owner", "location", "roster",
                                   "extra_approval", "extra_joint", "implicit_cohort",
                                   "authored_affiliation", "wrong_cohort_digest"])
def test_manual_plan_cannot_infer_or_fabricate_group_binding(fault):
    world, _, binding, _, _ = setup(group=True)
    next(c for c in world.world_bible.characters if c.id == "rival").faction_ids = ["guild"]
    plan = {"version": 1, "config": raw_config(binding), "deployment": {
        "policy": DEPLOYMENT_POLICY, "owner_key": "faction:guild", "location_id": "harbor",
        "named_keys": ["character:rival"], "cohort_id": None, "distribution_digest": None}}
    if fault == "missing_deployment":
        plan["deployment"] = None
    elif fault == "owner":
        plan["deployment"]["owner_key"] = "faction:other"
    elif fault == "location":
        plan["deployment"]["location_id"] = "archive"
    elif fault == "roster":
        plan["deployment"]["named_keys"] = []
    elif fault == "extra_approval":
        plan["approved"] = True
    elif fault == "extra_joint":
        plan["deployment"]["joint_distribution"] = {}
    elif fault == "implicit_cohort":
        del plan["deployment"]["cohort_id"]
    elif fault == "authored_affiliation":
        next(c for c in world.world_bible.characters if c.id == "rival").faction_ids = []
    else:
        plan["deployment"]["distribution_digest"] = "0"*64
    with pytest.raises(ValueError):
        prepare_contest_review_record(world, plan, SOURCE)


def test_actual_current_roster_and_presence_are_not_review_defaults(api, monkeypatch):
    saved, _, _ = reviewed(api, monkeypatch, group=True)
    assert bind(saved).target.deployment_ref
    missing = saved["world_state"].model_copy(deep=True)
    missing.faction_states[0].member_character_ids = []
    with pytest.raises(ValueError, match="membership"):
        bind({**saved, "world_state": missing})
    away = saved["world_state"].model_copy(deep=True)
    away.current_location_id = "archive"
    with pytest.raises(ValueError, match="location"):
        bind({**saved, "world_state": away})


def test_invalid_reserved_record_and_duplicate_rejected():
    world, _, binding, _, _ = setup()
    record = prepare_contest_review_record(world, {"version": 1,
        "config": raw_config(binding), "deployment": None}, SOURCE)
    install_contest_review_record(world, record)
    with pytest.raises(ContestReviewRequired, match="duplicate"):
        install_contest_review_record(world, record)
    entity = next(e for e in world.world_bible.entities if COMPONENT in e.components)
    entity.components[COMPONENT].schema_version = 2
    with pytest.raises(ContestReviewRequired, match="schema"):
        read_contest_review_record(world)
