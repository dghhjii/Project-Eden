"""OAE-01 policy checks using real WorldDefinition and WorldState fixtures."""
import pytest

from app.schemas import WorldFaction, FactionStateRecord
from app.services.oae_organization import CONFIG, policies, permitted
from test_jev_simulation import make_world, make_state


def configured():
    world, state = make_world(), make_state()
    world.world_bible.characters[2].faction_ids = ["guild"]
    state.faction_states[0].member_character_ids.append("worker")
    world.world_bible.mechanics[CONFIG] = {
        "version": 1,
        "organizations": {"guild": {
            "offices": {"manager": {"title": "管理者", "actions": ["internal_reform"]}},
            "assignments": {"mira": "manager"},
        }},
    }
    return world, state


def test_explicit_office_and_actual_membership_required():
    world, state = configured()
    assert permitted(world, state, "guild", "mira", "internal_reform")
    assert not permitted(world, state, "guild", "mira", "trade")
    assert not permitted(world, state, "guild", "worker", "internal_reform")
    state.faction_states[0].member_character_ids.remove("mira")
    assert not permitted(world, state, "guild", "mira", "internal_reform")


def test_hierarchy_is_not_authority_and_cycles_rejected():
    world, state = configured()
    world.world_bible.factions.append(WorldFaction(id="department", name="部门", goal="经营"))
    state.faction_states.append(FactionStateRecord(faction_id="department", member_character_ids=["mira"]))
    organizations = world.world_bible.mechanics[CONFIG]["organizations"]
    organizations["department"] = {"kind": "department", "parent_id": "guild"}
    assert policies(world)["department"].parent_id == "guild"
    assert not permitted(world, state, "department", "mira", "internal_reform")
    organizations["guild"]["parent_id"] = "department"
    with pytest.raises(ValueError):
        policies(world)
    assert not permitted(world, state, "guild", "mira", "internal_reform")


def test_legacy_and_invalid_policy():
    world, state = make_world(), make_state()
    assert permitted(world, state, "guild", "mira", "trade")
    world, state = configured()
    world.world_bible.mechanics[CONFIG]["organizations"]["guild"]["assignments"]["hero"] = "manager"
    with pytest.raises(ValueError):
        policies(world)
    assert not permitted(world, state, "guild", "mira", "internal_reform")
