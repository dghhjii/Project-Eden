"""A-owned compatibility and real reviewed V3 factor projection regressions.

All fixtures are synthetic; no new authority or live provider.
"""
from fractions import Fraction

import pytest

from app.services.mixed_attributes import LayeredCapabilitySpec, LayeredCapabilityV3Spec
from app.services.rule_engine import RulePackage, protected_layered_keys
from app.repositories.contest_audits import read_contest_audit
from test_ure_contest_adapter import compute, setup
from test_local_npc_behavior import offline
from test_ure_contest_api_integration import (
    client, review_draft, edit_plan, confirm, ok, options, accepted_stage,
)

ROLES = ("organization", "command", "morale", "supply")


def opt_in(mechanics):
    policy = mechanics["actions"]["practice"]["objective_check"]["layered_attributes"]
    assert policy.pop("version") == 2
    policy.pop("condition_attributes")
    policy.update(version=3, modifier_bindings=[
        dict(attribute=role, role=role, operator="multiply_bp", scope="member",
             source_note="Explicit synthetic reviewed member rate modifier.")
        for role in ROLES
    ])
    policy["environment_factors_bp"]["harbor"] = 10000
    for role in ROLES:
        mechanics["attributes"][role] = dict(
            label=role, kind="integer", default=10000, minimum=0, maximum=20000,
            unit="basis-point",
        )
    return policy


def detached():
    args = setup()
    opt_in(args[0].world_bible.mechanics)
    for values in args[1].entity_attributes.values():
        values.update({role: 10000 for role in ROLES})
    return args


@pytest.mark.parametrize("role", ROLES)
def test_independent_explicit_modifier_changes_actual_projection(role):
    args = detached()
    baseline = compute(args)
    assert baseline.result.actor_after.channels[0].progress == 110
    assert baseline.result.target_after.channels[0].progress == 110
    args[1].entity_attributes["character:lyra"][role] = 8000
    candidate = compute(args)
    assert candidate.result.minutes == 2
    assert candidate.result.actor_after.channels[0].progress == 88
    assert candidate.result.target_after == baseline.result.target_after
    rate = next(r for r in candidate.rates if r.entity_key == "character:lyra")
    assert Fraction(rate.rate.mantissa, rate.rate.scale) == 44
    assert candidate.commitment() != baseline.commitment()


def test_v2_opt_out_and_v3_roundtrip():
    args = setup()
    raw = args[0].world_bible.mechanics
    package = RulePackage.model_validate(raw)
    old = package.actions["practice"].objective_check.layered_attributes
    assert type(old) is LayeredCapabilitySpec
    assert old.model_dump(mode="json") == raw["actions"]["practice"]["objective_check"]["layered_attributes"]
    assert "modifier_bindings" not in old.model_dump()
    candidate = compute(args)
    assert candidate.result.actor_after.channels[0].progress == 110
    assert candidate.commitment() == compute(args).commitment()
    args = detached()
    package = RulePackage.model_validate(args[0].world_bible.mechanics)
    policy = package.actions["practice"].objective_check.layered_attributes
    assert type(policy) is LayeredCapabilityV3Spec
    assert "condition_attributes" not in policy.model_dump()
    assert set(ROLES) <= protected_layered_keys(package)
    assert RulePackage.model_validate(package.model_dump(mode="json")) == package


@pytest.mark.parametrize("fault", ["alias", "unit", "version", "scope", "operator",
                                   "duplicate_role", "missing", "bool", "bounds"])
def test_v3_invalid_mapping_or_snapshot_rejects(fault):
    args = detached()
    raw = args[0].world_bible.mechanics
    policy = raw["actions"]["practice"]["objective_check"]["layered_attributes"]
    if fault == "alias":
        policy["modifier_bindings"][1]["attribute"] = "organization"
    elif fault == "unit":
        raw["attributes"]["organization"]["unit"] = "skill-point"
    elif fault == "version":
        policy["version"] = True
    elif fault == "scope":
        policy["modifier_bindings"][0]["scope"] = "faction"
    elif fault == "operator":
        policy["modifier_bindings"][0]["operator"] = "add"
    elif fault == "duplicate_role":
        policy["modifier_bindings"][1]["role"] = "organization"
    elif fault == "missing":
        del args[1].entity_attributes["character:lyra"]["organization"]
    elif fault == "bool":
        args[1].entity_attributes["character:lyra"]["organization"] = True
    else:
        args[1].entity_attributes["character:lyra"]["organization"] = 20001
    with pytest.raises(ValueError):
        compute(args)


def test_real_reviewed_v3_saved_consumer_and_history(client, monkeypatch):
    draft, proposed, config, fake = review_draft(client, monkeypatch, goal=500)
    mechanics = proposed["world_bible"]["mechanics"]
    opt_in(mechanics)
    mechanics["attributes"]["morale"]["default"] = 8000
    for side in (config["actor"], config["target"]):
        for member in side["named"]:
            for rate in member["rates"]:
                rate["ticks_per_minute_bp"] = 5000
    pending = ok(edit_plan(client, draft, proposed,
                           contest_plan={"version": 1, "config": config, "deployment": None}))
    created = ok(confirm(client, pending))
    sid = created["session_id"]
    original = ok(client.get(f"/api/sessions/{sid}"))["world_state"]
    assert original["entity_attributes"]["character:lyra"]["morale"] == 8000
    assert original["entity_attributes"]["character:rival"]["morale"] == 8000
    selection = options(client, sid)
    accepted_stage(client, sid, config, selection, "v3-factors-first", original,
                   minutes=2, outcome="ongoing", progress=(88, 88), carry=(0, 0))
    audit = read_contest_audit(sid, 1)
    assert audit is not None and audit.minutes == 2
    assert read_contest_audit(sid, 1).commitment == audit.commitment
    assert len(fake.calls) == 1
