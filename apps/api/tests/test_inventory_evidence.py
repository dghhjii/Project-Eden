"""F3-C regression: inventory effects are atomic source-owned story actions."""

import pytest

from app.schemas import (
    CharacterProfile, GameTurnRequest, InventoryItem, NPCScheduleEntry,
    StateDelta, StoryTurn, WorldDefinition, WorldEventRecord, WorldLocation, WorldState,
)
from app.services.state_engine import (
    apply_state_delta, build_fallback_state_delta, create_initial_world_state,
)
from app.services.state_transition import StateTransitionService


def world_fixture():
    return WorldDefinition(
        id="inventory-evidence", title="库存证据", tagline="测试", premise="交易",
        setting="港口", protagonist_name="主角", protagonist_role="玩家",
        opening_narration="开始", opening_line="你好",
        world_bible={
            "locations": [WorldLocation(id="harbor", name="港口", description="港口"),
                          WorldLocation(id="archive", name="档案馆", description="档案馆")],
            "characters": [
                CharacterProfile(id="hero", name="主角"),
                CharacterProfile(id="mira", name="米拉", daily_schedule=[
                    NPCScheduleEntry(id="day", start_minute=0, end_minute=1440,
                                     location_id="harbor", activity="在场")]),
                CharacterProfile(id="remote", name="远方人物", daily_schedule=[
                    NPCScheduleEntry(id="day", start_minute=0, end_minute=1440,
                                     location_id="archive", activity="在场")]),
            ],
        },
    )


def opening():
    return StoryTurn(chapter="开场", narration="开始", speaker_name="主角",
                     speaker_role="玩家", dialogue="你好")


def link(item_id, operation="add", quantity=1):
    return {"item_id": item_id, "operation": operation,
            **({"quantity": quantity} if operation == "add" else {})}


def event(alias="trade", effects=(), *, participants=("hero", "mira"), location="harbor",
          causes=("opening-scene",)):
    return {"id": alias, "summary": "玩家与米拉完成物品交接。",
            "location_id": location, "participant_character_ids": list(participants),
            "caused_by_event_ids": list(causes), "inventory_effects": list(effects)}


def addition(item_id="key", source="trade", quantity=1, name="钥匙", *, explicit=True):
    return {"item_id": item_id, "name": name, "quantity": quantity,
            **({"source_event_id": source} if explicit else {})}


def initial_state(world):
    initial = create_initial_world_state(world, opening())
    initial.inventory = [InventoryItem(item_id="coin", name="硬币", quantity=2)]
    return initial


def inventory(state):
    return {item.item_id: item.quantity for item in state.inventory}


@pytest.mark.parametrize("legacy", [True, False])
def test_inventory_atomic_group_positive_and_causal_record(legacy):
    world = world_fixture()
    initial = initial_state(world)
    before = initial.model_dump(mode="json")
    delta = StateDelta.model_validate({
        "time_advance_minutes": 0,
        "events": [event(effects=[link("key", quantity=2), link("coin", "remove")])],
        "inventory_additions": [addition(quantity=2, explicit=not legacy)],
        "inventory_removals": ["coin" if legacy else {"item_id": "coin", "source_event_id": "trade"}],
    })
    result = StateTransitionService.apply_with_outcome(world, initial, delta, 1)
    assert result.status == "accepted"
    assert result.warnings == ()
    assert initial.model_dump(mode="json") == before
    assert inventory(result.state) == {"key": 2}
    accepted = next(e for e in result.state.events if e.id == "turn-1-trade")
    assert accepted.caused_by_event_ids == ["opening-scene"]
    assert accepted.location_id == "harbor"
    assert accepted.participant_character_ids == ["hero", "mira"]
    by_item = {e.item_id: e for e in accepted.inventory_effects}
    assert (by_item["key"].before_quantity, by_item["key"].after_quantity) == (0, 2)
    assert (by_item["coin"].before_quantity, by_item["coin"].after_quantity) == (2, 0)
    assert all(e.owner_character_id == "hero" for e in by_item.values())
    assert {r.kind for r in result.receipts if r.event_id == accepted.id} == {
        "story_event", "inventory_addition", "inventory_removal",
    }
    assert WorldState.model_validate_json(result.state.model_dump_json()) == result.state


@pytest.mark.parametrize("case", [
    "no_event", "unrelated", "missing_source", "historical", "future",
    "wrong_item", "wrong_quantity", "wrong_operation", "rejected_location",
    "wrong_location", "missing_player", "witness", "remote_counterparty",
    "locationless", "duplicate_alias", "duplicate_effect", "missing_removal",
    "conflicting_name", "over_quantity", "over_capacity", "bad_cause",
    "mixed_rule", "missing_declared_effect", "add_remove_same_item",
    "cross_kind_alias", "normalized_alias_collision", "canonical_collision",
    "future_item", "duplicate_stored_id", "ambiguous_historical_cause", "invalid_owner",
])
def test_inventory_invalid_group_cannot_leave_partial_changes(case):
    world = world_fixture()
    initial = initial_state(world)
    payload = {
        "time_advance_minutes": 0,
        "events": [event(effects=[link("key"), link("coin", "remove")])],
        "inventory_additions": [addition()],
        "inventory_removals": ["coin"],
    }
    if case == "no_event":
        payload["events"] = []
    elif case == "unrelated":
        payload["events"] = [event()]
    elif case in {"missing_source", "historical", "future"}:
        source = {"missing_source": "unknown", "historical": "opening-scene", "future": "future"}[case]
        payload["inventory_additions"] = [addition(source=source)]
        if case == "future":
            initial.events.append(WorldEventRecord(
                id="future", turn_index=1, summary="未来", location_id="harbor",
                participant_character_ids=["hero"], known_by_character_ids=["hero"],
            ))
    elif case == "wrong_item":
        payload["inventory_additions"] = [addition("other")]
    elif case == "wrong_quantity":
        payload["inventory_additions"] = [addition(quantity=2)]
    elif case == "wrong_operation":
        payload["events"][0]["inventory_effects"] = [link("key", "remove"), link("coin", "remove")]
    elif case in {"rejected_location", "wrong_location", "locationless"}:
        payload["events"][0]["location_id"] = {
            "rejected_location": "ghost", "wrong_location": "archive", "locationless": None,
        }[case]
    elif case in {"missing_player", "witness", "remote_counterparty"}:
        payload["events"][0]["participant_character_ids"] = {
            "missing_player": ["mira"], "witness": ["mira"], "remote_counterparty": ["hero", "remote"],
        }[case]
        if case == "witness":
            payload["events"][0]["known_by_character_ids"] = ["hero", "mira"]
    elif case == "duplicate_alias":
        payload["events"].append(event(effects=(), location="ghost"))
    elif case == "duplicate_effect":
        payload["inventory_additions"].append(addition(explicit=False))
    elif case == "missing_removal":
        payload["events"][0]["inventory_effects"][1] = link("ghost", "remove")
        payload["inventory_removals"] = ["ghost"]
    elif case == "conflicting_name":
        initial.inventory.append(InventoryItem(item_id="key", name="不匹配的物品", quantity=3))
    elif case == "over_quantity":
        initial.inventory.append(InventoryItem(item_id="key", name="钥匙", quantity=99))
    elif case == "over_capacity":
        initial.inventory = [InventoryItem(item_id=f"old-{i}", name="旧物品") for i in range(100)]
        payload["events"][0]["inventory_effects"] = [link("key")]
        payload["inventory_removals"] = []
    elif case == "bad_cause":
        payload["events"][0]["caused_by_event_ids"] = ["ghost"]
    elif case == "mixed_rule":
        payload["rule_actions"] = [{"action_id": "not-configured", "summary": "尝试规则行动"}]
    elif case == "missing_declared_effect":
        payload["inventory_removals"] = []
    elif case == "add_remove_same_item":
        payload["events"][0]["inventory_effects"] = [link("coin"), link("coin", "remove")]
        payload["inventory_additions"] = [addition("coin", name="硬币")]
    elif case == "cross_kind_alias":
        payload["npc_interactions"] = [{
            "id": "trade", "actor_character_id": "hero", "target_character_id": "mira",
            "location_id": "harbor", "summary": "另一项互动",
        }]
    elif case == "normalized_alias_collision":
        payload["events"].append(event("trade!", location="ghost"))
    elif case == "canonical_collision":
        initial.events.append(WorldEventRecord(
            id="turn-1-trade", turn_index=1, summary="预置未来事件",
            participant_character_ids=["hero"], known_by_character_ids=["hero"],
        ))
    elif case == "future_item":
        initial.inventory[0].acquired_turn = 1
    elif case == "duplicate_stored_id":
        initial.inventory.append(InventoryItem(item_id="coin", name="硬币"))
    elif case == "ambiguous_historical_cause":
        payload["events"].append(event("opening-scene"))
    elif case == "invalid_owner":
        owner = "x" * 65
        world.world_bible.characters[0].id = owner
        payload["events"][0]["participant_character_ids"] = [owner, "mira"]
        payload["events"][0]["caused_by_event_ids"] = []
    before = initial.model_dump(mode="json")
    result = StateTransitionService.apply_with_outcome(world, initial, StateDelta.model_validate(payload), 1)
    assert result.status == "accepted"
    assert result.state.inventory == initial.inventory
    assert result.warnings
    assert not any(r.kind.startswith("inventory_") for r in result.receipts)
    if case not in {"no_event", "unrelated", "canonical_collision"}:
        assert not any(e.id == "turn-1-trade" for e in result.state.events)
    if case == "canonical_collision":
        assert [e for e in result.state.events if e.id.startswith("turn-1-trade")] == [
            e for e in initial.events if e.id.startswith("turn-1-trade")
        ]
    assert initial.model_dump(mode="json") == before


def test_inventory_independent_actions_and_rejected_cause():
    world = world_fixture()
    initial = initial_state(world)
    delta = StateDelta.model_validate({
        "time_advance_minutes": 0,
        "events": [
            event("bad", [link("key"), link("ghost", "remove")]),
            event("dependent", [link("dependent")], causes=("bad",)),
            event("good", [link("book")]),
            event("independent"),
        ],
        "inventory_additions": [
            addition(source="bad"), addition("dependent", source="dependent", name="后续物品"),
            addition("book", source="good", name="书"),
        ],
        "inventory_removals": ["ghost"],
    })
    result = StateTransitionService.apply_with_outcome(world, initial, delta, 1)
    assert inventory(result.state) == {"coin": 2, "book": 1}
    assert {e.id for e in result.state.events} == {"opening-scene", "turn-1-good", "turn-1-independent"}
    assert len([r for r in result.receipts if r.kind.startswith("inventory_")]) == 1


def test_inventory_full_capacity_exchange_preserves_all_other_items():
    world = world_fixture()
    initial = initial_state(world)
    initial.inventory.extend(
        InventoryItem(item_id=f"old-{i}", name="旧物品") for i in range(99)
    )
    delta = StateDelta.model_validate({
        "time_advance_minutes": 0,
        "events": [event(effects=[link("key"), link("coin", "remove")])],
        "inventory_additions": [addition(explicit=False)],
        "inventory_removals": ["coin"],
    })
    result = StateTransitionService.apply_with_outcome(world, initial, delta, 1)
    assert not result.warnings
    assert len(result.state.inventory) == 100
    assert inventory(result.state) == {**{f"old-{i}": 1 for i in range(99)}, "key": 1}
    assert inventory(initial)["coin"] == 2


def test_inventory_generated_legacy_id_and_sequential_stack_actions():
    world = world_fixture()
    initial = initial_state(world)
    delta = StateDelta.model_validate({
        "time_advance_minutes": 0,
        "events": [
            event("first", [link("item-1-1")]),
            event("second", [link("item-1-1", quantity=2)], causes=("first",)),
            event("third", [link("item-1-1", "remove")], causes=("second",)),
        ],
        "inventory_additions": [
            addition("", source="first"),
            addition("item-1-1", source="second", quantity=2),
        ],
        "inventory_removals": [{"item_id": "item-1-1", "source_event_id": "third"}],
    })
    result = StateTransitionService.apply_with_outcome(world, initial, delta, 1)
    assert not result.warnings
    assert result.state.inventory == initial.inventory
    effects = [e.inventory_effects[0] for e in result.state.events if e.inventory_effects]
    assert [(e.before_quantity, e.after_quantity) for e in effects] == [(0, 1), (1, 3), (3, 0)]
    assert len([r for r in result.receipts if r.kind.startswith("inventory_")]) == 3
    from app.services.narrative_consistency import AcceptedNarrativeContext, reconcile_story_turn
    draft = opening()
    assert reconcile_story_turn(draft, AcceptedNarrativeContext(
        world, initial, delta, result.state, proposal_receipts=result.receipts,
    )) == draft


def test_inventory_stale_facade_and_historical_replay_are_rejected():
    world = world_fixture()
    initial = initial_state(world)
    valid = StateDelta.model_validate({
        "time_advance_minutes": 0, "events": [event(effects=[link("key")])],
        "inventory_additions": [addition()],
    })
    first = StateTransitionService.apply_with_outcome(world, initial, valid, 1)
    assert inventory(first.state) == {"coin": 2, "key": 1}
    replay = StateDelta.model_validate({
        "time_advance_minutes": 0, "inventory_additions": [addition(source="turn-1-trade")],
    })
    second = StateTransitionService.apply_with_outcome(world, first.state, replay, 2)
    assert second.state.inventory == first.state.inventory
    stale, warnings = apply_state_delta(world, first.state, valid, 1)
    assert stale.inventory == first.state.inventory
    assert warnings


def test_inventory_old_save_and_fallback_preserve_values():
    state = WorldState.model_validate({
        "schema_version": 13, "inventory": [{"item_id": "coin", "name": "硬币", "quantity": 2}],
        "events": [{"id": "old-event", "turn_index": 0, "summary": "旧事件"}],
    })
    assert inventory(state) == {"coin": 2}
    assert state.events[0].inventory_effects == []
    world = world_fixture()
    fallback = build_fallback_state_delta(GameTurnRequest(
        world=world, world_state=initial_state(world), history=[], player_action="拾取钥匙",
    ))
    assert not fallback.inventory_additions and not fallback.inventory_removals


@pytest.mark.parametrize("case", [
    "accepted", "legacy", "no_evidence", "rejected_source", "atomic_failure",
    "partial_groups", "duplicate", "replaced", "removed", "altered_inventory", "exchange",
])
def test_inventory_real_api_fake_model_and_saved_reload(tmp_path, monkeypatch, case):
    from fastapi.testclient import TestClient
    from app import main as main_module
    from app.repositories.sessions import create_session
    from app.schemas import StoryDirectorOutput
    from app.services import story_director, jev_simulation
    from app.services.decision_router import ActionRoute
    from app.services.llm_client import ModelResult

    monkeypatch.setenv("EDEN_DATABASE_PATH", str(tmp_path / "inventory.db"))
    world = world_fixture()
    created = create_session(world, opening())
    sid, initial = created["session_id"], created["world_state"]
    draft = StoryTurn(chapter="物品已经交接", narration="你拿到了钥匙。",
                      speaker_name="米拉", speaker_role="伙伴", dialogue="物品已经交给你。")
    payload = {"time_advance_minutes": 0, "events": [event(effects=[link("key")])],
               "inventory_additions": [addition()]}
    if case == "legacy":
        payload["inventory_additions"] = [addition(explicit=False)]
    elif case == "no_evidence":
        payload["events"] = [event()]
    elif case == "rejected_source":
        payload["events"][0]["location_id"] = "ghost"
    elif case in {"atomic_failure", "partial_groups"}:
        payload["events"][0]["inventory_effects"].append(link("ghost", "remove"))
        payload["inventory_removals"] = ["ghost"]
        if case == "partial_groups":
            payload["events"].append(event("other", [link("book")]))
            payload["inventory_additions"].append(addition("book", "other", name="书"))
    elif case == "duplicate":
        payload["inventory_additions"].append(addition(explicit=False))
    elif case == "exchange":
        payload["events"][0]["inventory_effects"].append(link("coin", "remove"))
        payload["events"][0]["caused_by_event_ids"] = ["turn-1-acquire"]
        payload["inventory_removals"] = [{"item_id": "coin", "source_event_id": "trade"}]
    output = StoryDirectorOutput.model_validate({"turn": draft.model_dump(), "state_delta": payload})
    seed = StoryDirectorOutput.model_validate({
        "turn": opening().model_dump(),
        "state_delta": {
            "time_advance_minutes": 0,
            "events": [event("acquire", [link("coin", quantity=2)])],
            "inventory_additions": [addition("coin", "acquire", quantity=2, name="硬币")],
        },
    })
    calls = []

    class FakeClient:
        configured = True
        async def complete(self, messages, **kwargs):
            calls.append(messages)
            selected = seed if case == "exchange" and len(calls) == 1 else output
            return ModelResult(content=selected.model_dump_json(), model="mock-story",
                               usage={"prompt_tokens": 20, "completion_tokens": 10})

    class DisabledJev:
        configured = False
        async def evaluate(self, *args, **kwargs):
            raise AssertionError("No real JEV allowed")

    async def route(_request, *, runtime_metadata=None):
        return ActionRoute(mode="deepseek", reason="test")

    monkeypatch.setattr(story_director, "OpenAICompatibleClient", FakeClient)
    monkeypatch.setattr(jev_simulation, "JevClient", DisabledJev)
    monkeypatch.setattr(main_module, "route_player_action", route)
    if case in {"replaced", "removed", "altered_inventory"}:
        async def altered_social(_world, _prior, state, _turn, *, runtime_metadata=None, dispatcher=None):
            state = state.model_copy(deep=True)
            if case == "replaced":
                next(e for e in state.events if e.id == "turn-1-trade").summary = "另一件事"
            elif case == "removed":
                state.events = [e for e in state.events if e.id != "turn-1-trade"]
            else:
                state.inventory[0].quantity = 2
            return state, []
        monkeypatch.setattr(main_module, "run_jev_social_simulation", altered_social)

    client = TestClient(main_module.app)
    if case == "exchange":
        seeded = client.post(f"/api/sessions/{sid}/turns", json={
            "player_action": "取得硬币", "request_id": "inventory-seed",
        })
        assert seeded.status_code == 200, seeded.text
        initial = WorldState.model_validate(seeded.json()["world_state"])
        assert inventory(initial) == {"coin": 2}
    expected_calls = 3 if case == "exchange" else 2
    expected_turn = 2 if case == "exchange" else 1
    ephemeral = client.post("/api/game/turn", json={
        "world": world.model_dump(mode="json"), "world_state": initial.model_dump(mode="json"),
        "history": [], "player_action": "取得钥匙",
    })
    saved = client.post(f"/api/sessions/{sid}/turns", json={
        "player_action": "取得钥匙", "request_id": "inventory-effect",
    })
    assert len(calls) == expected_calls
    for response in (ephemeral, saved):
        assert response.status_code == 200, response.text
        data = response.json()
        records = {r["item_id"]: r["quantity"] for r in data["world_state"]["inventory"]}
        expected = (
            {"book": 1} if case == "partial_groups" else
            {} if case in {"no_evidence", "rejected_source", "atomic_failure", "duplicate"} else
            {"key": 2 if case == "altered_inventory" else 1}
        )
        assert records == expected
        if case in {"accepted", "legacy", "exchange"}:
            assert data["turn"]["chapter"] == draft.chapter
            accepted = next(e for e in data["world_state"]["events"] if e["id"] == f"turn-{expected_turn}-trade")
            assert accepted["inventory_effects"][0]["after_quantity"] == 1
            if case == "exchange":
                assert accepted["caused_by_event_ids"] == ["turn-1-acquire"]
                assert accepted["inventory_effects"][1]["before_quantity"] == 2
                assert accepted["inventory_effects"][1]["after_quantity"] == 0
        else:
            assert data["turn"]["speaker_name"] == "旁白"
            assert "拿到了钥匙" not in data["turn"]["narration"]
    replay = client.post(f"/api/sessions/{sid}/turns", json={
        "player_action": "取得钥匙", "request_id": "inventory-effect",
    })
    assert replay.status_code == 409
    assert replay.json()["detail"]["code"] == "request_already_committed"
    assert len(calls) == expected_calls
    loaded = client.get(f"/api/sessions/{sid}").json()
    assert loaded["turn_count"] == expected_turn
    assert loaded["world_state"] == saved.json()["world_state"]
    assert loaded["current_turn"] == saved.json()["turn"]
