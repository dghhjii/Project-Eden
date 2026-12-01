"""P02 read-side regression: fake data only, no real model or save."""
import json

from app.schemas import GameTurnRequest, NPCMemoryRecord, WorldEventRecord
from app.services.actor_evidence import actor_evidence, actor_known_events, eligible_retained_events
from app.services.jev_simulation import build_social_decision_batch
from app.services.local_npc_behavior import select_local_plan_starts
from app.services.prompt_builder import build_story_messages
from test_local_npc_behavior import fixture


def event(key, known, turn=4, minute=530, summary=None):
    return WorldEventRecord(id=key, turn_index=turn, summary=summary or key,
                            known_by_character_ids=known, day_index=2, minute_of_day=minute,
                            importance=5)


def memory(key, actor, source, turn=4):
    return NPCMemoryRecord(id=key, character_id=actor, content="回忆 " + key,
                           source_event_id=source, turn_index=turn, importance=4)


def setup():
    world, state = fixture()
    state.events.extend([
        event("private-hero", ["hero"]),
        event("future-turn", ["mira"], turn=5),
        event("future-clock", ["mira"], minute=541),
        event("duplicate", ["mira"]), event("duplicate", ["worker"]),
        event("valid", ["mira"], summary="原事件只证明门关闭"),
    ])
    state.npc_memories = [
        memory("valid-memory", "mira", "valid"),
        memory("private-memory", "hero", "private-hero"),
        memory("other-memory", "mira", "private-hero"),
        memory("future-memory", "mira", "valid", 5),
        memory("premature-memory", "mira", "valid", 3),
        memory("pruned-memory", "mira", "missing"),
        memory("duplicate-memory", "mira", "valid"),
        memory("duplicate-memory", "hero", "private-hero"),
    ]
    return world, state


def test_actor_view_is_detached_and_recollection_not_fact():
    world, state = setup()
    before = state.model_dump_json()
    view = actor_evidence(state, "mira")
    assert {e.id for e in view.events} == {"market-dispute", "valid"}
    assert [m.id for m in view.recollections] == ["valid-memory"]
    assert [m.id for m in actor_evidence(state, "hero").recollections] == ["private-memory"]
    view.events[0].summary = "changed only detached"
    view.recollections[0].content = "changed only detached"
    assert state.model_dump_json() == before
    # Pruning invalidates the evidence view, not the underlying memory.
    state.events = [e for e in state.events if e.id != "valid"]
    assert actor_evidence(state, "mira").recollections == ()
    assert any(m.id == "valid-memory" for m in state.npc_memories)


def test_local_and_jev_cannot_use_future_duplicate_or_private_sources():
    world, state = setup()
    payload, questions, metadata = build_social_decision_batch(world, state)
    scope = payload["entities"]["npc:mira"]
    assert {e["id"] for e in scope["known_events"]} == {"market-dispute", "valid"}
    assert set(metadata["npc_mira"]["source_event_ids"]) == {"market-dispute", "valid"}
    assert "autonomous_plan_action" not in metadata["npc_mira"]
    assert "execute_current_step" not in questions["npc_mira"]["criteria"]
    assert select_local_plan_starts(world, state)[0].source_event_id == "market-dispute"
    # Legacy unprofiled actors still use the same evidence-filtered model path.
    actor = next(c for c in world.world_bible.characters if c.id == "mira")
    profile = actor.psychology
    actor.psychology = None
    _, _, legacy_metadata = build_social_decision_batch(world, state)
    assert legacy_metadata["npc_mira"]["autonomous_plan_action"]["source_event_id"] == "market-dispute"
    actor.psychology = profile
    # Remove all eligible known sources, leaving only malformed or private events.
    state.events = [e for e in state.events if e.id not in {"market-dispute", "valid"}]
    assert actor_known_events(state, "mira") == ()
    assert select_local_plan_starts(world, state) == ()
    payload, questions, metadata = build_social_decision_batch(world, state)
    assert payload["entities"]["npc:mira"]["known_events"] == []
    assert "execute_current_step" not in questions["npc_mira"]["criteria"]
    actor.psychology = None
    _, legacy_questions, legacy_metadata = build_social_decision_batch(world, state)
    assert "execute_current_step" not in legacy_questions["npc_mira"]["criteria"]
    assert "autonomous_plan_action" not in legacy_metadata["npc_mira"]


def test_actual_director_projection_marks_unverified_and_keeps_stable_prefix():
    world, state = setup()
    request = GameTurnRequest(world=world, world_state=state, player_action="继续")
    messages = build_story_messages(request)
    # Dynamic state is prefixed by a fixed role label followed by JSON.
    raw = messages[2]["content"]
    context = json.loads(raw[raw.index("{"):])
    assert {e["id"] for e in context["recent_events"]} == {"market-dispute", "private-hero", "valid"}
    memories = context["npc_memories_by_owner"]
    assert {m["content"] for m in memories} == {"回忆 valid-memory", "回忆 private-memory"}
    assert all(m["content_kind"] == "subjective_recollection" and m["semantic_support"] == "not_verified" for m in memories)
    second = build_story_messages(request.model_copy(update={"player_action": "看看"}))
    assert messages[:4] == second[:4]



def test_recollection_cap_filters_before_truncation():
    world, state = setup()
    state.npc_memories = [memory(f"valid-{i:02d}", "mira", "valid") for i in range(20)]
    state.npc_memories.extend(memory(f"invalid-{i:02d}", "mira", "private-hero") for i in range(20))
    assert len(actor_evidence(state, "mira").recollections) == 12
    request = GameTurnRequest(world=world, world_state=state, player_action="继续")
    raw = build_story_messages(request)[2]["content"]
    projected = json.loads(raw[raw.index("{"):])["npc_memories_by_owner"]
    assert len(projected) == 12
    assert all("valid-" in item["content"] and "invalid-" not in item["content"] for item in projected)
