"""D10/D11 use real F3/F4 and saved HTTP, with reduced pressure thresholds.

Small capacities accelerate the exact production compaction branch, not a
mock compactor or synthetic receipt. No real model, provider or player save.
"""
import pytest
from app import main as api
from app.schemas import CacheMetrics, StateDelta, WorldState
from app.domain.entities import EntityDefinition, EntityRef, EntityProvenance, ComponentInstance
from app.repositories.sessions import create_session, append_turn, get_session
from app.services import oae2_opportunity as work, oae2_order_opportunity as orders
from app.services import oae2_lifecycle as life, oae2_membership as social
from app.services import oae2_governance as gov, oae2_authority as auth
from app.services.oae2_compaction import has_base, merit_bases, roster_bases, MERIT_KIND
from app.services.oae_organization import CONFIG, organization_roster, permitted
from app.services.state_transition import migrate_world_state
from test_oae2_opportunity import case as work_case, stocks
from test_oae2_order_opportunity import case as order_case
from test_oae2_membership import case as social_case
from test_oae2_governance import case as gov_case
from test_oae2_authority import case as auth_case
from test_oae2_lifecycle import primary, total
from test_npl3_orders import cash, stock
from test_oae_operations import OPENING
from test_local_npc_behavior import offline


def saved(offline, monkeypatch, world, initial):
    async def story(*args, **kwargs):
        return OPENING, StateDelta(time_advance_minutes=15), "local-fallback", CacheMetrics()
    monkeypatch.setattr(api, "direct_story_turn", story)
    sid = create_session(world, OPENING)["session_id"]
    initial.turn_index = 1
    assert append_turn(sid, "fixture", OPENING, ["fixture"], initial, 0) == 1
    endpoint = f"/api/sessions/{sid}/turns"
    def call(action="等待15分钟", expected=200, **extra):
        result = offline.post(endpoint, json={"player_action": action,
            "director_preference": "no_intervention", **extra})
        assert result.status_code == expected, result.text
        if expected != 200:
            return None
        state = WorldState.model_validate(result.json()["world_state"])
        assert get_session(sid)["world_state"] == state
        return state
    return sid, call


@pytest.mark.parametrize("report", [False, True])
def test_saved_production_rolls_exact_credit_and_restarts(offline, monkeypatch, report):
    monkeypatch.setattr(work, "MAX_RECEIPTS", 4)
    world, initial = work_case(report=report, second=False)
    p = world.world_bible.mechanics[CONFIG]["organizations"]["guild"]
    p["governance"]["autonomous"] = False
    p["opportunities"]["local"]["demand"]["成果"] = 40
    p["opportunities"]["local"]["cooldown"] = 15
    sid, call = saved(offline, monkeypatch, world, initial)
    for _ in range(20):
        state = call()
        if stocks(state)["成果"] == 40 and not work.records(state):
            break
    assert stocks(state) == {"原料":42, "成果":40}
    assert work.records(state) == []
    assert work.merit(state, "guild", "worker") == 92
    assert work.merit(state, "guild", "worker", viewer="mira") == (92 if report else 0)
    assert merit_bases(state)[("guild","worker")].points == 92
    assert migrate_world_state(world, state.model_dump(mode="json"))[0] == state
    # A valid-shaped replacement of earned totals is not a valid saved continuation.
    tampered = primary(world, state, 15)
    row = next(r for r in tampered.entity_states if r.ref.kind == MERIT_KIND)
    data = next(iter(row.components.values())).data
    data["points"] += 1
    data["known"]["worker"] += 1
    with pytest.raises(ValueError, match="compacted OAE base"):
        append_turn(sid,"tamper",OPENING,[],tampered,state.turn_index)
    assert get_session(sid)["world_state"] == state
    assert offline.post("/api/game/turn", json={"world":world.model_dump(mode="json"),
        "world_state":state.model_dump(mode="json"), "player_action":"观察"}).status_code == 409


def test_saved_funded_order_book_compacts_after_actual_delivery(offline, monkeypatch):
    monkeypatch.setattr(orders, "MAX_RECEIPTS", 4)
    world, initial = order_case()
    world.world_bible.mechanics[CONFIG]["organizations"]["guild"]["governance"]["autonomous"] = False
    _, call = saved(offline, monkeypatch, world, initial)
    state = call()
    assert orders.reserved_orders(state)
    assert work.merit(state,"guild","worker") == 0
    for _ in range(12):
        state = call()
        if has_base(state) and not orders.records(state):
            break
    from app.services.npl3_orders import contracts, _book
    entity, _, fp = contracts(world)["contract"]
    assert orders.records(state) == []
    assert _book(state,entity,fp).records == []
    assert (cash(state,"guild"),cash(state,"buyer")) == (40,0)
    assert (stock(state,"guild"),stock(state,"buyer")) == (46,54)
    assert work.merit(state,"guild","worker",viewer="director") == 16
    assert work.merit(state,"guild","worker",viewer="mira") == 0


def test_saved_dynamic_identity_and_membership_survive_rebase(offline, monkeypatch):
    monkeypatch.setattr(life, "MAX_RECEIPTS", 4)
    monkeypatch.setattr(social, "MAX_RECEIPTS", 4)
    world, initial = social_case("现代企业")
    before = total(initial)
    _, call = saved(offline, monkeypatch, world, initial)
    state = call("组织演化 创建 guild organization 第一公司")
    fid = life.records(state)[-1].target
    state = call("组织关系 邀请 "+fid+" worker")
    assert social.records(state)[-1].operation == "invite"
    state = call()
    assert fid in roster_bases(state)
    assert not life.records(state)
    assert not social.records(state)
    assert organization_roster(world,state,fid)[0] == {"hero","worker"}
    assert permitted(world,state,fid,"hero","internal_reform")
    assert not permitted(world,state,fid,"worker","internal_reform")
    assert total(state) == before
    state = call("组织演化 创建 guild organization 第二公司")
    assert organization_roster(world,state,fid)[0] == {"hero","worker"}
    assert any(r.target != fid for r in life.records(state))
    assert migrate_world_state(world,state.model_dump(mode="json"))[0] == state


def test_saved_governance_rebase_keeps_actual_office(offline, monkeypatch):
    monkeypatch.setattr(gov, "MAX_RECEIPTS", 12)
    world, initial = gov_case("现代企业")
    _, call = saved(offline, monkeypatch, world, initial)
    state = call("组织治理 交接 guild mira worker")
    key = gov.identity(gov.records(state)[-1])
    state = call("组织治理 表决 "+key+" 赞成")
    for _ in range(12):
        state = call()
        if roster_bases(state) and not gov.records(state):
            break
    assert roster_bases(state)
    assert gov.records(state) == []
    assert permitted(world,state,"guild","worker","internal_reform")
    assert not permitted(world,state,"guild","mira","internal_reform")
    call("组织治理 表决 "+key+" 赞成",409)


def test_saved_revoked_grant_never_resurrects_after_compaction(offline, monkeypatch):
    monkeypatch.setattr(auth, "MAX_RECORDS", 4)
    world, initial = auth_case()
    _, call = saved(offline, monkeypatch, world, initial)
    state = call("组织权限 委托 guild worker other")
    grant = auth.identity(auth.records(state)[-1])
    assert permitted(world,state,"guild","worker","other")
    state = call("组织权限 撤销 "+grant)
    state = call()
    assert auth.records(state) == []
    assert auth.active_grants(world,state) == {}
    assert permitted(world,state,"guild","hero","other")
    assert not permitted(world,state,"guild","worker","other")
    call("组织权限 撤销 "+grant,409)


def test_compacted_save_backup_and_rewind(offline, monkeypatch):
    monkeypatch.setattr(work, "MAX_RECEIPTS", 4)
    from app.repositories.npl3_checkpoints import KIND, CONFIG as REWIND, execute
    from app.database import create_database_backup, restore_database_backup
    world, initial = work_case(report=False,second=False)
    world.world_bible.mechanics[CONFIG]["organizations"]["guild"]["governance"]["autonomous"] = False
    world.world_bible.entities.append(EntityDefinition(ref=EntityRef(kind=KIND,id="rewind"),
        name="回溯", provenance=EntityProvenance(note="Synthetic reviewed rewind policy"),
        components={REWIND:ComponentInstance(type_id=REWIND,data={"owner_id":"hero","max_turn_distance":8})}))
    sid, call = saved(offline, monkeypatch, world, initial)
    for _ in range(12):
        state = call()
        if has_base(state):
            break
    assert has_base(state)
    assert work.merit(state,"guild","worker")==23
    anchor = get_session(sid)
    execute(sid,"rewind","锚定",request_id="compact-anchor")
    call(request_id="compact-later")
    assert restore_database_backup(create_database_backup()) == 1
    restored = execute(sid,"rewind","回溯",request_id="compact-rewind")
    assert restored["world_state"] == anchor["world_state"]
    assert work.merit(restored["world_state"],"guild","worker",viewer="mira") == 0


def test_original_production_capacity_does_not_end_autonomy():
    from test_oae2_opportunity import work as step
    from app.services.oae2_compaction import compact_saved_state
    world,state = work_case(report=False, second=False)
    p = world.world_bible.mechanics[CONFIG]["organizations"]["guild"]
    p["governance"]["autonomous"] = False
    p["decision"] = {"action_cost":1, "organization_weight":10, "personal_weight":0}
    p["opportunities"]["local"].update(inputs={"原料":1}, outputs={"成果":1},
        demand={"成果":100}, cooldown=15)
    state.faction_states[0].resource_levels = {"原料":100, "成果":0}
    for _ in range(300):
        state,_ = step(world,state,30)
        state = compact_saved_state(world,state)
        if stocks(state)["成果"] >= 66:
            break
    assert stocks(state)["成果"] >= 66
    assert len(work.records(state)) < work.MAX_RECEIPTS
    assert work.merit(state,"guild","worker") == 4*stocks(state)["成果"]
    assert work.merit(state,"guild","worker",viewer="mira") == 0
    assert merit_bases(state)[("guild","worker")].points > 0


def test_live_grant_survives_structural_compaction(offline, monkeypatch):
    monkeypatch.setattr(life,"MAX_RECEIPTS",4)
    world,initial = auth_case(term=120)
    _,call = saved(offline,monkeypatch,world,initial)
    state = call("组织权限 委托 guild worker other")
    grant = auth.identity(auth.records(state)[-1])
    assert permitted(world,state,"guild","worker","other")
    state = call("组织演化 创建 guild organization 第一公司")
    first = life.records(state)[-1].target
    state = call("组织演化 创建 guild organization 第二公司")
    assert first in roster_bases(state)
    assert not life.records(state)
    assert grant in auth.active_grants(world,state)
    assert permitted(world,state,"guild","worker","other")
    state = call("组织权限 撤销 "+grant)
    assert grant not in auth.active_grants(world,state)


def test_terminal_campaign_can_be_compacted_with_its_start_event_retained(offline,monkeypatch):
    from app.services import oae2_campaign as campaign
    from test_oae2_campaign import case as campaign_case
    monkeypatch.setattr(campaign,"MAX_CAMPAIGNS",2)
    world,initial = campaign_case("现代企业")
    _,call = saved(offline,monkeypatch,world,initial)
    key = None
    for _ in range(32):
        state = call()
        runs = campaign.histories(state)
        if runs and key is None:
            key = next(iter(runs))
        if key and not runs and permitted(world,state,"guild","worker","trade"):
            break
    assert key and key not in campaign.histories(state)
    assert not any(p.id == key for p in state.npc_plans)
    assert any(e.id == key for e in state.events)
    assert permitted(world,state,"guild","worker","trade")
