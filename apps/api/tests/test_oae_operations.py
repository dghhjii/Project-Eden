"""OAE-03 real clock, URE stock, scoped reports and disposable API saves."""
import pytest

from app import main as main_module
from app.schemas import CacheMetrics, NPCScheduleEntry, StateDelta, StoryTurn, WorldState
from app.repositories.sessions import create_session, append_turn, get_session
from app.services.oae_organization import CONFIG
from app.services.oae_operations import apply_due, proposals_for, pause_key
from app.services.oae_management import organization_view
from app.services.state_transition import StateTransitionService, migrate_world_state
from test_oae_organization import configured
from test_local_npc_behavior import offline  # noqa: F401

SCOPE = ("ephemeral", "ephemeral")
OPENING = StoryTurn(chapter="开始", narration="测试", speaker_name="主角", speaker_role="玩家", dialogue="继续")


def case(genre="企业", *, manager=True):
    world, state = configured()
    from app.schemas import WorldLocation
    world.world_bible.genre = genre
    world.world_bible.locations = [WorldLocation(id="port", name="工坊", description="工作地点")]
    world.world_bible.factions[0].resources = ["原料", "成果"]
    for c in world.world_bible.characters[1:]:
        c.daily_schedule = [NPCScheduleEntry(id="work", start_minute=0, end_minute=1440,
                            location_id="port", activity="工作")]
    org = world.world_bible.mechanics[CONFIG]["organizations"]["guild"]
    org["offices"]["manager"]["actions"] = ["other", "internal_reform"]
    org["operating_shift"] = {"location_id": "port", "start_minute": 540, "minutes": 15,
                              "inputs": {"原料": 2}, "outputs": {"成果": 3}, "minimum_members": 2}
    world.world_bible.characters[0].faction_ids = ["guild"]
    state.faction_states[0].member_character_ids.append("hero")
    if manager:
        org["assignments"]["hero"] = "manager"
    state.faction_states[0].resource_levels = {"原料": 50, "成果": 20}
    state.current_location_id = "port"
    state.events = []
    state.last_jev_evaluation_day = state.day_index
    state, _ = migrate_world_state(world, state)
    return world, state


def primary(world, state, minutes):
    outcome = StateTransitionService.apply_with_outcome(world, state,
        StateDelta(time_advance_minutes=minutes), state.turn_index + 1)
    assert outcome.status == "accepted", outcome.warnings
    return outcome.state


@pytest.mark.parametrize("genre", ["科技企业", "古代朝堂", "修仙宗门", "校园组织"])
def test_real_clock_stock_and_feedback_across_genres(genre):
    world, before = case(genre)
    intermediate = primary(world, before, 5)
    assert apply_due(world, before, intermediate, scope=SCOPE) == intermediate
    end = primary(world, intermediate, 10)
    after = apply_due(world, intermediate, end, scope=SCOPE)
    assert after.faction_states[0].resource_levels == {"原料": 48, "成果": 23}
    assert after.faction_states[0].cohesion == end.faction_states[0].cohesion + 1
    assert after.minute_of_day == 555 and after.turn_index == end.turn_index
    assert end.faction_states[0].resource_levels == {"原料": 50, "成果": 20}
    assert apply_due(world, intermediate, after, scope=SCOPE) == after
    event, = [e for e in after.events if e.id.startswith("oae-shift-")]
    assert event.known_by_character_ids == ["mira", "hero"]
    assert migrate_world_state(world, after.model_dump(mode="json"))[0] == after


@pytest.mark.parametrize("reason", ["stock", "capacity", "authority", "absence", "paused", "utility"])
def test_shift_blocks_without_minting_output(reason):
    world, state = case()
    org = world.world_bible.mechanics[CONFIG]["organizations"]["guild"]
    if reason == "stock": state.faction_states[0].resource_levels["原料"] = 1
    elif reason == "capacity": state.faction_states[0].resource_levels["成果"] = 99
    elif reason == "authority": org["offices"]["manager"]["actions"] = ["internal_reform"]
    elif reason == "absence": world.world_bible.characters[2].daily_schedule = []
    elif reason == "paused": state.flags[pause_key("guild")] = "paused"
    elif reason == "utility": org["operating_shift"]["benefit"] = -100
    end = primary(world, state, 15)
    assert apply_due(world, state, end, scope=SCOPE) == end


def test_f3_rejects_forged_shift_and_repeated_boundary():
    from dataclasses import replace
    world, state = case()
    end = primary(world, state, 15)
    proposal, = proposals_for(world, state, end, scope=SCOPE)
    forged = replace(proposal, changes=(("成果", 99),))
    unchanged, event = StateTransitionService.apply_oae_operating_shift(world, state, end, forged, scope=SCOPE)
    assert event is None and unchanged == end
    accepted, event = StateTransitionService.apply_oae_operating_shift(world, state, end, proposal, scope=SCOPE)
    assert event is not None
    unchanged, event = StateTransitionService.apply_oae_operating_shift(world, state, accepted, proposal, scope=SCOPE)
    assert event is None and unchanged == accepted


@pytest.mark.parametrize("saved", [False, True])
@pytest.mark.parametrize("genre", ["科技企业", "古代朝堂", "修仙宗门", "校园组织"])
def test_actual_api_management_and_stock(offline, monkeypatch, saved, genre):
    world, state = case(genre)
    async def story(*args, **kwargs):
        return OPENING, StateDelta(time_advance_minutes=15), "local-fallback", CacheMetrics()
    monkeypatch.setattr(main_module, "direct_story_turn", story)
    if saved:
        sid = create_session(world, OPENING)["session_id"]
        for i in range(1, state.turn_index+1):
            prior = state if i == state.turn_index else get_session(sid)["world_state"].model_copy(update={"turn_index": i})
            assert append_turn(sid, "fixture", OPENING, ["fixture"]*i, prior, i-1) == i
        endpoint = f"/api/sessions/{sid}/turns"
        state = get_session(sid)["world_state"]
    else:
        endpoint = "/api/game/turn"

    def call(snapshot, action):
        body = {"player_action": action, "director_preference": "no_intervention"}
        if not saved:
            body.update(world=world.model_dump(mode="json"), world_state=snapshot.model_dump(mode="json"))
        response = offline.post(endpoint, json=body)
        assert response.status_code == 200, response.text
        return WorldState.model_validate(response.json()["world_state"]), response.json()

    paused, report = call(state, "组织 guild 暂停")
    assert paused.flags[pause_key("guild")] == "paused"
    assert paused.minute_of_day == state.minute_of_day
    resumed, report = call(paused, "组织 guild 恢复")
    assert pause_key("guild") not in resumed.flags
    after, result = call(resumed, f"界面行动 {resumed.turn_index} 等待 15")
    assert "经营班次完成" in result["turn"]["narration"]
    assert any(choice["label"] == "组织 guild 查看" for choice in result["turn"]["choices"])
    assert after.faction_states[0].resource_levels == {"原料": 48, "成果": 23}
    view, report = call(after, "组织 guild 查看")
    assert "成果 23" in report["turn"]["narration"]
    meeting, report = call(view, "组织 guild 会议")
    assert "召开经营会议" in report["turn"]["narration"]
    assert meeting.model_usage_total_calls == 0
    if saved:
        assert get_session(sid)["world_state"] == meeting


def test_ordinary_member_cannot_manage_or_observe_private_inventory():
    world, state = case(manager=False)
    view = organization_view(world, state, "guild")
    assert view["resources"] is None and not view["can_manage"]
    rejected, view = StateTransitionService.apply_oae_player_command(
        world, state, "组织 guild 暂停", scope=SCOPE)
    assert rejected == state and view is None


def test_saturated_history_does_not_stop_recurring_work():
    from app.schemas import WorldEventRecord
    world, state = case()
    state.events = [WorldEventRecord(id=f"past-{i}", turn_index=1, summary="历史记录",
                    day_index=1, minute_of_day=10) for i in range(200)]
    end = primary(world, state, 15)
    assert len(end.events) == 200
    after = apply_due(world, state, end, scope=SCOPE)
    assert len(after.events) == 200
    assert after.faction_states[0].resource_levels == {"原料": 48, "成果": 23}
    assert any(e.id.startswith("oae-shift-") for e in after.events)
    assert not any(e.id == "past-0" for e in after.events)


def test_multiple_game_days_real_clock_no_retroactive_output():
    world, state = case()
    for i in range(3):
        end = primary(world, state, 15)
        state = apply_due(world, state, end, scope=SCOPE)
        assert state.faction_states[0].resource_levels == {"原料": 48-2*i, "成果": 23+3*i}
        # Advance to next daily start via two valid bounded primary turns.
        for minutes in (720, 705):
            end = primary(world, state, minutes)
            state = apply_due(world, state, end, scope=SCOPE)
        assert state.minute_of_day == 540
    assert len([e for e in state.events if e.id.startswith("oae-shift-")]) == 3
    assert state.model_usage_total_calls == 0


def test_reviewed_failure_consumes_input_without_output():
    world, state = case()
    shift = world.world_bible.mechanics[CONFIG]["organizations"]["guild"]["operating_shift"]
    shift.update(standard_weight=1, failure_weight=100)
    end = primary(world, state, 15)
    # Deterministic replay scopes; find a fixture that exercises the reviewed
    # failure branch, then check repeatability and actual loss.
    for i in range(20):
        scope = ("saved", f"synthetic-{i}")
        proposed = proposals_for(world, state, end, scope=scope)
        if proposed and proposed[0].outcome == "executed_failure":
            break
    else:
        pytest.fail("failure branch not exercised")
    after = apply_due(world, state, end, scope=scope)
    assert after.faction_states[0].resource_levels == {"原料": 48, "成果": 20}
    assert after.faction_states[0].cohesion == end.faction_states[0].cohesion - 1
    assert apply_due(world, state, end, scope=scope) == after


def test_actual_player_approval_requires_independent_consent_and_exact_command():
    from app.services.oae_management import approval_proposal, command_choices
    from app.services.oae_organization import organization_roster
    from app.services.oae_local_decision import select_local_governance_consents
    from app.services.social_transition import run_jev_social_simulation
    from test_npl2_n03_social_information import contract
    import asyncio
    world, state = case()
    # Worker is a member; the player must personally approve their voluntary exit.
    org = world.world_bible.mechanics[CONFIG]["organizations"]["guild"]
    org["governance_intents"] = {"leave": {"evidence_event_id": "shared", "target_benefit": 60}}
    worker = world.world_bible.characters[2]
    worker.simulation_tier = "supporting"
    from app.schemas import WorldEventRecord
    state.events = [WorldEventRecord(id="shared", turn_index=3, summary="员工希望离任",
        location_id="port", known_by_character_ids=["hero", "worker"], day_index=state.day_index,
        minute_of_day=500)]
    definition = contract(world, "leave", "membership_change", "turn-5-faction-action-leave",
                          actor="hero", target="worker", faction="guild",
                          consent="turn-4-npc-interaction-consent-leave")
    from app.services import npl_social_information as n03
    definition.components[n03.CONFIG].data["membership_mode"] = "leave"
    command = ("guild", "审批 leave")
    assert approval_proposal(world, state, command) is None
    consent, = select_local_governance_consents(world, state)
    assert consent.actor_character_id == "worker" and consent.target_character_id == "hero"
    previous = state.model_copy(deep=True, update={"turn_index": 3})
    class Disabled:
        configured = False
    accepted, warnings = asyncio.run(run_jev_social_simulation(world, previous, state, 4, jev_client=Disabled()))
    assert any(e.id == "turn-4-npc-interaction-consent-leave" for e in accepted.events), warnings
    assert "worker" in organization_roster(world, accepted, "guild")[0]
    approval = approval_proposal(world, accepted, command)
    assert approval is not None
    assert any(c.label == "组织 guild 审批 leave" for c in command_choices(world, accepted))
    forged = StateTransitionService.apply_with_outcome(world, accepted,
        StateDelta(time_advance_minutes=0, faction_actions=[approval]), 5, player_action="看看")
    assert not any(e.id == "turn-5-faction-action-leave" for e in forged.state.events)
    result, view = StateTransitionService.apply_oae_player_command(
        world, accepted, "组织 guild 审批 leave", scope=SCOPE)
    assert view is not None
    assert "worker" not in organization_roster(world, result, "guild")[0]
    assert n03.proposals_for(world, result) == ()
    assert migrate_world_state(world, result.model_dump(mode="json"))[0] == result


def test_f10_meeting_menu_uses_same_officer_gate_as_settlement():
    from app.services.oae_management import command_choices,meeting_officers,settle_command
    from app.services.ui_actions import catalogue
    world,state=case()
    # Manager retains internal reform, but no officer may report.
    policy=world.world_bible.mechanics[CONFIG]["organizations"]["guild"]
    for office in policy["offices"].values():
        office["actions"]=[a for a in office["actions"] if a!="other"]
    assert not meeting_officers(world,state,"guild","hero")
    assert "组织 guild 会议" not in [c.label for c in command_choices(world,state,faction_id="guild")]
    assert "组织 guild 会议" not in [c["command"] for c in catalogue(world,state,institutions=True)["actions"]]
    with pytest.raises(ValueError):
        settle_command(world,state,("guild","会议"))
