"""One saved court with independent election, faction and rivalry policies."""

from test_oae2_campaign import (
    case,
    OPENING,
    offline,
    create_session,
    append_turn,
    WorldState,
    CONFIG,
    permitted,
    create_initial_world_state,
)
from app.services import (
    oae2_governance as g,
    oae2_membership as m,
    oae2_campaign as c,
    oae2_lifecycle as l,
    oae2_politics as p,
)
from app.schemas import CharacterProfile, WorldFaction, NPCRelationshipRecord
from app.services.state_transition import migrate_world_state


def court(*, interval_a=90, interval_b=90):
    w, old = case()
    b = w.world_bible
    root = b.mechanics[l.CONFIG]["roots"]["guild"]
    root.update(
        autonomous=True,
        interval_minutes=60,
        membership=dict(interval_minutes=30, alliance_minutes=120, invite_minutes=60),
    )
    orgs = b.mechanics[CONFIG]["organizations"]
    rule = dict(
        interval_minutes=interval_a,
        rivalry_threshold=20,
        opponent_prior=1,
        weights={"influence": 10},
        personal_reward=100,
        organization_reward=100,
        failure_loss=0,
        stake=2,
    )
    orgs["guild"]["politics"] = rule
    b.factions.append(
        WorldFaction(id="rival", name="外廷", goal="扩大影响", resources=["资金"])
    )
    b.characters.append(
        CharacterProfile(
            id="peer",
            name="外廷主事",
            simulation_tier="core",
            faction_ids=["rival"],
            daily_schedule=b.characters[-1].daily_schedule,
        )
    )
    orgs["rival"] = dict(
        offices={"head": dict(title="主事", rank=60, actions=["diplomacy"])},
        assignments={"peer": "head"},
        politics=dict(rule, interval_minutes=interval_b),
    )
    s = create_initial_world_state(w, OPENING)
    s.npc_relationships = old.npc_relationships
    for a in ("worker", "mira", "advisor"):
        for src, dst in ((a, "peer"), ("peer", a)):
            s.npc_relationships.append(
                NPCRelationshipRecord(
                    source_character_id=src,
                    target_character_id=dst,
                    trust=-45,
                    respect=0,
                )
            )
    for f in s.faction_states:
        f.influence = 50
    sid = create_session(w, OPENING)["session_id"]
    s.turn_index = 1
    assert append_turn(sid, "fixture", OPENING, ["fixture"], s, 0) == 1
    url = f"/api/sessions/{sid}/turns"
    return w, s, url


def test_spectator_court(offline):
    w, s, url = court()
    events = []
    for n in range(1, 32):
        r = offline.post(
            url,
            json=dict(
                player_action=f"界面行动 {s.turn_index} 等待 15",
                director_preference="no_intervention",
            ),
        )
        assert r.status_code == 200
        s = WorldState.model_validate(r.json()["world_state"])
        events.extend(
            e
            for e in s.events
            if e.turn_index == s.turn_index and e.id.startswith(p.PREFIX)
        )
        if n == 7:
            assert permitted(w, s, "guild", "worker", "trade")
            assert not permitted(w, s, "guild", "mira", "trade")
    assert any(r.stage == "won" for r in c.records(s))
    assert any(r.operation == "create" for r in l.records(s))
    assert any(r.operation == "accept" and r.actor == "worker" for r in m.records(s))
    assert sum(r.recipient == "hero" for r in m.records(s)) <= 1
    assert events and sum(f.influence for f in s.faction_states) == 100
    assert [r.actor for r in g.records(s) if r.kind == "motion"] == ["worker", "mira"]
    assert [r.status for r in g.records(s) if r.kind == "resolution"] == [
        "passed",
        "rejected",
    ]
    assert all(r.actor != "hero" for r in g.records(s))
    assert migrate_world_state(w, s.model_dump(mode="json"))[0] == s
