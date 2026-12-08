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


def test_scene_power_does_not_grant_office_or_leak_hidden_support():
    from app.services.oae_organization import power_profile, perceived_power
    from app.schemas import NPCRelationshipRecord
    world, state = configured()
    org = world.world_bible.mechanics[CONFIG]["organizations"]["guild"]
    org["offices"]["manager"]["rank"] = 80
    org["strength_attributes"] = {"internal_reform": "cultivation"}
    org["controlled_resources"] = {"internal_reform": "资金"}
    state.entity_attributes = {"character:worker": {"cultivation": 1000000}}
    state.npc_relationships = [NPCRelationshipRecord(
        source_character_id="mira", target_character_id="worker", trust=70, respect=90,
    )]
    p = power_profile(world, state, "guild", "worker", "internal_reform")
    assert p["strength"] == 1000000 and p["support"] == 160
    assert not p["authorized"] and p["controlled_resource"] is None
    manager = power_profile(world, state, "guild", "mira", "internal_reform")
    assert manager["office_rank"] == 80 and manager["controlled_resource"] == 48
    observed = perceived_power(world, state, "guild", "hero", "worker", "internal_reform")
    assert all(value is None for value in observed.values())
