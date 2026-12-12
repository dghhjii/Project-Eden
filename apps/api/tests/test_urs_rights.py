"""URS R01 real initialization/restore, exact ownership and trust boundaries."""
from fractions import Fraction

import pytest

from app.domain.entities import ComponentInstance, EntityDefinition, EntityProvenance, EntityRef
from app.schemas import WorldFaction
from app.services import urs_rights as u
from app.services.state_engine import create_initial_world_state
from app.services.state_transition import migrate_world_state
from test_npl3_orders import case as order_case


def ref(kind, key):
    return EntityRef(kind=kind, id=key)


def pool(key, target, holdings, rights, mode="share", **kwargs):
    spec = dict(
        target=target.model_dump(mode="json"),
        mode=mode,
        rights=rights,
        issued_units=sum(n for _, n in holdings),
        holders=[dict(holder=h.model_dump(mode="json"), units=n) for h, n in holdings],
    )
    spec.update(kwargs)
    return EntityDefinition(
        ref=ref(u.KIND, key), name=key,
        provenance=EntityProvenance(note="Synthetic reviewed rights pool"),
        components={u.CONFIG: ComponentInstance(type_id=u.CONFIG, data=spec)},
    )


def world_case():
    world, _ = order_case()
    world.world_bible.entities = []
    world.world_bible.factions.append(WorldFaction(id="leaf", name="子公司", goal="经营"))
    return world


def test_nonemployee_owner_and_independent_vote_right():
    world = world_case()
    mira, hero, guild = ref("character", "mira"), ref("character", "hero"), ref("faction", "guild")
    world.world_bible.entities = [
        pool("equity", guild, [(mira, 60), (hero, 40)], ["ownership", "revenue"], transfer_rule="consent"),
        pool("votes", guild, [(mira, 10), (hero, 90)], ["vote"]),
    ]
    state = create_initial_world_state(world)
    assert "mira" not in next(r.member_character_ids for r in state.faction_states if r.faction_id == "guild")
    assert u.direct_fraction(world, state, mira, guild, "ownership") == Fraction(3, 5)
    assert u.direct_fraction(world, state, mira, guild, "vote") == Fraction(1, 10)
    assert u.has_right(world, state, mira, guild, "revenue")
    assert migrate_world_state(world, state.model_dump(mode="json"))[0] == state


def test_group_indirect_ownership_without_membership_or_office():
    world = world_case()
    hero, mira = ref("character", "hero"), ref("character", "mira")
    guild, buyer, leaf = [ref("faction", k) for k in ("guild", "buyer", "leaf")]
    world.world_bible.entities = [
        pool("a", guild, [(hero, 60), (mira, 40)], ["ownership", "vote"]),
        pool("b", buyer, [(guild, 60), (mira, 40)], ["ownership", "vote"]),
        pool("c", leaf, [(buyer, 60), (mira, 40)], ["ownership", "vote"]),
    ]
    state = create_initial_world_state(world)
    assert u.indirect_ownership(world, state, hero, leaf) == Fraction(27, 125)
    assert u.indirect_ownership(world, state, mira, leaf) == Fraction(98, 125)
    assert u.direct_fraction(world, state, hero, leaf, "vote") == 0
    assert u.indirect_ownership(world, state, guild, leaf) == Fraction(9, 25)
    assert migrate_world_state(world, state.model_dump(mode="json"))[0] == state


@pytest.mark.parametrize("genre", ["古代王朝", "修仙宗门", "现代校园", "都市共同财产"])
def test_exclusive_root_and_nonproperty_eligibility(genre):
    world = world_case()
    world.world_bible.genre = genre
    hero, mira, guild = ref("character", "hero"), ref("character", "mira"), ref("faction", "guild")
    world.world_bible.entities = [
        pool("mandate", guild, [(hero, 1)], ["root_authority"], "exclusive", succession_rule="approved"),
        pool("access", guild, [(hero, 1), (mira, 1)], ["use"], "eligibility"),
    ]
    state = create_initial_world_state(world)
    assert u.has_right(world, state, hero, guild, "root_authority")
    assert not u.has_right(world, state, hero, guild, "ownership")
    assert u.has_right(world, state, mira, guild, "use")
    with pytest.raises(ValueError, match="eligibility"):
        u.direct_fraction(world, state, mira, guild, "use")


def test_circular_holding_rejected():
    world = world_case()
    guild, buyer = ref("faction", "guild"), ref("faction", "buyer")
    world.world_bible.entities = [
        pool("a", guild, [(buyer, 100)], ["ownership"]),
        pool("b", buyer, [(guild, 100)], ["ownership"]),
    ]
    with pytest.raises(ValueError, match="cyclic"):
        create_initial_world_state(world)


@pytest.mark.parametrize("bad", ["overlap", "unknown", "units", "self", "tradable_root", "person_target"])
def test_invalid_reviewed_definitions(bad):
    world = world_case()
    hero, guild = ref("character", "hero"), ref("faction", "guild")
    p = pool("a", guild, [(hero, 100)], ["ownership"])
    world.world_bible.entities = [p]
    if bad == "overlap":
        world.world_bible.entities.append(pool("b", guild, [(hero, 100)], ["ownership"]))
    elif bad == "unknown":
        p.components[u.CONFIG].data["holders"][0]["holder"]["id"] = "missing"
    elif bad == "units":
        p.components[u.CONFIG].data["issued_units"] += 1
    elif bad == "self":
        p.components[u.CONFIG].data["holders"][0]["holder"] = guild.model_dump()
    elif bad == "tradable_root":
        world.world_bible.entities = [pool("a", guild, [(hero, 1)], ["root_authority"], "exclusive", transfer_rule="consent")]
    else:
        p.components[u.CONFIG].data["target"] = ref("character", "mira").model_dump()
    with pytest.raises(ValueError):
        create_initial_world_state(world)


@pytest.mark.parametrize("tamper", ["change", "delete", "duplicate", "boolean"])
def test_forged_snapshot_rejected(tamper):
    world = world_case()
    world.world_bible.entities = [pool("a", ref("faction", "guild"), [(ref("character", "hero"), 1)], ["ownership"])]
    state = create_initial_world_state(world)
    row = next(r for r in state.entity_states if r.ref.kind == u.KIND)
    if tamper == "delete":
        state.entity_states.remove(row)
    elif tamper == "duplicate":
        state.entity_states.append(row.model_copy(deep=True))
    else:
        row.components[u.STATE].data["issued_units"] = True if tamper == "boolean" else 2
    with pytest.raises(ValueError):
        migrate_world_state(world, state.model_dump(mode="json"))


def test_old_world_unchanged():
    world, state = order_case()
    assert u.configurations(world) == {}
    assert not any(r.ref.kind == u.KIND for r in state.entity_states)
    assert migrate_world_state(world, state.model_dump(mode="json"))[0] == state


from app.repositories.sessions import create_session, get_session
from app.schemas import WorldState
from test_local_npc_behavior import offline
from test_npl3_orders import OPENING


@pytest.mark.parametrize("saved", [False, True])
def test_accepted_http_turn_preserves_rights(offline, saved):
    world = world_case()
    mira, guild = ref("character", "mira"), ref("faction", "guild")
    world.world_bible.entities = [pool("equity", guild, [(mira, 100)], ["ownership", "vote"])]
    state = create_initial_world_state(world, OPENING)
    if saved:
        sid = create_session(world, OPENING)["session_id"]
        state = get_session(sid)["world_state"]
        endpoint = f"/api/sessions/{sid}/turns"
    else:
        endpoint = "/api/game/turn"
    body = {"player_action": f"界面行动 {state.turn_index} 等待 15", "director_preference": "no_intervention"}
    if not saved:
        body.update(world=world.model_dump(mode="json"), world_state=state.model_dump(mode="json"))
    response = offline.post(endpoint, json=body)
    assert response.status_code == 200, response.text
    after = WorldState.model_validate(response.json()["world_state"])
    assert after.turn_index > state.turn_index
    assert u.direct_fraction(world, after, mira, guild, "ownership") == 1
    assert u.has_right(world, after, mira, guild, "vote")
    if saved:
        restored = get_session(sid)["world_state"]
        assert u.direct_fraction(world, restored, mira, guild, "ownership") == 1
