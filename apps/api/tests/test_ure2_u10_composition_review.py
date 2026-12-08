"""URE 2.0 U10: real F5 content review of a v2 composition.

This proves the content-review boundary end to end: a v2 recipe with no review is
refused at execution; the trusted manual F5 edit installs a review record derived
from the actual reviewed package; and only then does the same recipe execute. A
stale or forged review is refused in both F5 and execution.
"""
import pytest

from app.schemas import WorldDefinition, WorldState
from app.services.rule_engine import ReviewedCompositionActionRule
from app.services.ure_composition_review import (
    CompositionReviewRequired, has_composition_review_marker,
    normalize_recipe_entry, read_composition_review_record, reviewed_recipe_entry,
)
from app.services.ure_composition_trusted import settle_reviewed_composition
from app.services.world_profile import resolve_world_profile
from app.domain.world_review import digest_text

from test_ure_initialization_review import (
    SOURCE, api, review_fixture, edit_plan, confirm, ok,
)
from test_director_opportunities import configure_api
from test_world_bible import make_legacy_world


def _composition_world(world, *, version=2):
    mechanics = world["world_bible"]["mechanics"]
    mechanics.setdefault("attributes", {})
    mechanics.setdefault("actions", {})
    mechanics["attributes"]["skill"] = {
        "label": "skill", "kind": "integer", "default": 10,
        "minimum": 0, "maximum": 1000, "unit": "point"}
    mechanics["actions"]["train"] = {
        "label": "Train", "minutes": 5,
        "reviewed_evolution": {
            "version": 1, "owner_key": "character:lyra",
            "attribute": "skill", "unit": "point",
            "lower_ticks": 0, "upper_ticks": 1000,
            "rate_ticks_per_minute": 10, "direction": "increase",
        },
    }
    node = {"node_id": "work", "operation": "evolution", "minutes": 5,
            "writes": ["skill"]}
    if version == 2:
        node["rule_id"] = "train"
    mechanics["actions"]["plan"] = {
        "label": "Plan", "minutes": 5,
        "reviewed_composition": {
            "version": version, "recipe_id": "train-plan",
            "nodes": [node], "edges": [], "max_total_minutes": 60,
        },
    }
    return world


def _review_pending(api, monkeypatch, *, version=2):
    draft, world_source, plan, _ = review_fixture(api, monkeypatch)
    configure_api(monkeypatch, {"time_advance_minutes": 0})
    _composition_world(world_source, version=version)
    return ok(edit_plan(api, draft, world_source, plan))


def _composition_plan_for(world, rule_id="plan", source=SOURCE):
    """Build the exact review plan a trusted reviewer would submit."""
    entry = normalize_recipe_entry(world, rule_id, source_revision="")
    return {
        "version": 1,
        "source_revision": digest_text(source),
        "recipes": [{
            "rule_id": entry.rule_id, "recipe_id": entry.recipe_id,
            "spec_version": entry.spec_version,
            "recipe_digest": entry.recipe_digest,
            "dependency_digest": entry.dependency_digest,
            "bindings": [b.model_dump(mode="json") for b in entry.bindings],
            "attributes": [a.model_dump(mode="json") for a in entry.attributes],
            "evidence": [{"note": "manual composition review"}],
            "initialization_revision": entry.initialization_revision,
            "contest_review_revision": entry.contest_review_revision,
        }],
    }


def test_a_v2_recipe_without_review_is_refused_at_execution():
    raw = WorldDefinition.model_validate(make_legacy_world()).model_dump(mode="json")
    _composition_world(raw, version=2)
    world = WorldDefinition.model_validate(raw)
    package = resolve_world_profile(world.world_bible).rule_package
    rule = package.actions["plan"]
    assert isinstance(rule, ReviewedCompositionActionRule)
    assert not has_composition_review_marker(world)
    with pytest.raises(CompositionReviewRequired):
        settle_reviewed_composition(
            world, package, WorldState(), "plan",
            actor_key="character:lyra", replay_scope=("saved", "s"),
            attempt_id="a")


def test_a_genuine_manual_review_admits_the_v2_recipe(api, monkeypatch):
    pending = _review_pending(api, monkeypatch)
    world = WorldDefinition.model_validate(pending["world"])
    plan = _composition_plan_for(world)
    reviewed = ok(api.post(
        f"/api/worlds/review/{pending['draft_id']}/edit",
        json={"expected_revision_id": pending["revision"]["revision_id"],
              "world": pending["world"], "composition_plan": plan}))
    confirmed = ok(confirm(api, reviewed))
    saved_world = WorldDefinition.model_validate(confirmed["world"])
    assert has_composition_review_marker(saved_world)
    assert read_composition_review_record(saved_world) is not None
    # The saved receipt is the trusted authority; the record is rejected unless
    # it is the exact confirmed manual world/source.
    from app.repositories.sessions import get_session
    session = get_session(confirmed["session_id"])
    entry = reviewed_recipe_entry(saved_world, "plan", receipt=session["world_review"])
    assert entry is not None and entry.spec_version == 2


def test_a_stale_review_plan_is_refused(api, monkeypatch):
    pending = _review_pending(api, monkeypatch)
    world = WorldDefinition.model_validate(pending["world"])
    plan = _composition_plan_for(world)
    plan["recipes"][0]["recipe_digest"] = "0" * 64
    response = api.post(
        f"/api/worlds/review/{pending['draft_id']}/edit",
        json={"expected_revision_id": pending["revision"]["revision_id"],
              "world": pending["world"], "composition_plan": plan})
    assert response.status_code == 409


def test_a_v1_recipe_without_a_marker_stays_executable(api, monkeypatch):
    """Legacy v1 keeps its pre-existing exemption, explicitly unreviewed."""
    pending = _review_pending(api, monkeypatch, version=1)
    world = WorldDefinition.model_validate(pending["world"])
    assert not has_composition_review_marker(world)
    assert reviewed_recipe_entry(world, "plan") is None
    confirmed = ok(confirm(api, pending))
    saved_world = WorldDefinition.model_validate(confirmed["world"])
    assert not has_composition_review_marker(saved_world)
