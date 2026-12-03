"""U05 actual HTTP consumer regression; only synthetic worlds and temporary SQLite.

This first batch can run before the controller's reviewed saved-only runtime
is connected. Authored plans are configuration candidates, NOT review receipts.
Do not install private review records or fake F2/F3/transaction authority.
"""
from copy import deepcopy

import pytest

from app.database import get_connection
from app.services.rule_engine import RulePackage, DirectedContestActionRule
from app.services.state_engine import create_initial_world_state
from test_local_npc_behavior import offline
from test_objective_resolution import make_opening
from test_ure_contest_adapter import setup
from test_ure_contest_binding_config import raw_config
from test_world_review_lifecycle import api, compile_draft, install_mock, ok

SOURCE = "Synthetic harbor skill contest with explicitly authored rules."
RULE = "contest"


def authored_contest(*, group=False, multi=False, goal=150):
    """Reuse actual typed U02 inputs; reserve both sides' exact write union.

    setup supplies an authored design, not an authority object. Only its world
    and declarative config are used; discard the private detached test state,
    binding approval/deployment refs, and hand-built requests.
    """
    world, _, design, _, _ = setup(group=group, multi=multi)
    if group:
        next(c for c in world.world_bible.characters if c.id == "rival").faction_ids = ["guild"]
    config = raw_config(design)
    config["minutes"] = 2
    counter_keys = set()
    for side in (config["actor"], config["target"]):
        counter_keys.add(side["credits"])
        for channel in side["channels"]:
            channel["goal"] = goal
            counter_keys.update(channel[key] for key in ("progress", "protection", "carry"))
    rule = world.world_bible.mechanics["actions"][RULE]
    rule.update(label="比试", minutes=2,
                directed_contest={"version": 1, "counter_keys": sorted(counter_keys)})
    # Fail at fixture construction rather than attribute an invalid package
    # or a F8 high-impact text rejection to the reviewed consumer.
    package = RulePackage.model_validate(world.world_bible.mechanics)
    assert isinstance(package.actions[RULE], DirectedContestActionRule)
    assert set(package.actions[RULE].directed_contest.counter_keys) == counter_keys
    assert len(package.actions) <= 17
    return world, config


def db_counts():
    """No fixed DB version or column shape; inspect durable row effects."""
    with get_connection() as connection:
        return {
            table: connection.execute("SELECT COUNT(*) FROM " + table).fetchone()[0]
            for table in ("worlds", "world_reviews", "game_sessions", "session_turns",
                          "source_documents", "source_chunks")
        }


def review_draft(client, monkeypatch, *, group=False, multi=False, goal=150):
    """Real compile endpoint using a fake completion only, then manual proposal.

    The draft may strip mechanics or normalize IDs. Reapply the explicitly
    authored package for the manual edit, bind to the actual returned world ID.
    This function does not create a receipt, approve a plan or save a game.
    """
    world, config = authored_contest(group=group, multi=multi, goal=goal)
    raw = world.model_dump(mode="json")
    mock = install_mock(monkeypatch, raw)
    draft = ok(compile_draft(client, source=SOURCE))
    proposed = deepcopy(draft["world"])
    proposed["world_bible"]["mechanics"] = deepcopy(raw["world_bible"]["mechanics"])
    config["world_id"] = proposed["id"]
    assert draft["revision"]["revision_id"]
    assert isinstance(RulePackage.model_validate(proposed["world_bible"]["mechanics"])
                      .actions[RULE], DirectedContestActionRule)
    return draft, proposed, config, mock


@pytest.mark.parametrize("group,multi", [(False, False), (True, True)])
def test_unreviewed_real_compile_cannot_create_saved_contest(api, monkeypatch, group, multi):
    """An actual compiler draft plus a well-formed reserved rule is not F5 consent."""
    initial = db_counts()
    draft, proposed, config, _ = review_draft(api, monkeypatch, group=group, multi=multi)
    assert db_counts() == initial
    assert config["world_id"] == proposed["id"]
    assert proposed["id"] == draft["world"]["id"]
    response = api.post("/api/sessions", json={
        "world": proposed,
        "opening_turn": make_opening().model_dump(mode="json"),
    })
    assert response.status_code == 409, response.text
    assert db_counts() == initial
    assert ok(api.get("/api/sessions"))["sessions"] == []


@pytest.mark.parametrize("group,multi", [(False, False), (True, True)])
def test_ephemeral_client_cannot_activate_unreviewed_contest(offline, group, multi):
    """Public option discovery cannot convert client JSON into saved authority."""
    world, config = authored_contest(group=group, multi=multi)
    # Use the actual initialization path, not the adapter test's detached state.
    initial = create_initial_world_state(world, make_opening())
    snapshot = initial.model_dump(mode="json")
    for owner in ("character:lyra", config["target"]["entity_key"]):
        assert snapshot["entity_attributes"][owner]["contest_credits"] == 10
    body = {"world": world.model_dump(mode="json"), "world_state": snapshot}
    before = deepcopy(body)
    rows = db_counts()
    first = offline.post("/api/game/action-options", json=body)
    second = offline.post("/api/game/action-options", json=body)
    # The saved-only authority may refuse the whole ephemeral request (409)
    # or leave unrelated legal options available (200). Never expose contest.
    assert first.status_code == second.status_code
    assert first.status_code in (200, 409), first.text
    if first.status_code == 200:
        options = first.json()
        assert options == second.json()
        assert options["revision"] == snapshot["turn_index"]
        assert RULE not in {o["selection"]["action_id"] for o in options["options"]}
    else:
        assert first.json() == second.json()
    forged = {"action_id": RULE, "revision": snapshot["turn_index"], "option_id": "0" * 64}
    response = offline.post("/api/game/turn", json={**body, "structured_action": forged})
    assert response.status_code == 409, response.text
    assert body == before
    assert db_counts() == rows
    assert ok(offline.get("/api/sessions"))["sessions"] == []
