"""N14-06: real HTTP wiring, N11-derived direction and N13 execution.
Only synthetic primary and JEV ports; never replace the policy or F3 owners.
"""
import json
import pytest

from app import main as main_module
from app.repositories.sessions import get_session
from app.schemas import WorldState
from app.services import npl_dynamic_recipe as n13
from app.services import npl_social_information as n03
from app.services import npl_environment_task as n04
from app.services import npl_constraints_scheduling as n05
from app.services.director_policy import director_policy_context
from app.services.jev_port import JevResult
from app.services.completion_port import ModelResult
from test_director_opportunities import configure_api, both
from test_f6_exit_matrix import NEUTRAL, seed
from test_local_npc_behavior import offline
from test_npl2_n04_environment_task import rule_fixture, contract as environment
from test_npl2_n03_social_information import contract as social
from test_npl2_n05_constraints_scheduling import start
from test_story_threads import _apply_and_reconcile_threads


class RecipePort:
    configured = True
    model = "fake-n14-recipe"

    def __init__(self):
        self.calls = []

    async def evaluate(self, state, questions):
        data = json.loads(state) if isinstance(state, str) else state
        self.calls.append(data)
        assert set(questions) == {n13.QUESTION_KEY}
        by_type = {(row["family"], row["operation"]): row["capability_id"]
                   for row in data["recipe_capabilities"]}
        nodes = [
            {"node_id": key, "capability_id": by_type[family, operation]}
            for key, family, operation in (
                ("social", "social", "relationship_change"),
                ("environment", "environment", "location_state_change"),
                ("schedule", "scheduling", "schedule"),
            )
        ]
        return JevResult(
            answers={n13.QUESTION_KEY: {
                "version": n13.RECIPE_VERSION, "recipe_id": "n14-market",
                "dependency_commitment": data["dependency_commitment"],
                "nodes": nodes,
                "edges": [["social", "environment"], ["environment", "schedule"]],
            }},
            model=self.model, usage={"input_tokens": 180, "output_tokens": 90},
        )


def _case():
    world, state = rule_fixture()
    state.npc_plans = []
    state.tasks = []
    state, _, _ = _apply_and_reconcile_threads(world, state, {
        "time_advance_minutes": 0,
        "events": [{"id": "n14-seed", "summary": "初始证据",
                    "participant_character_ids": ["mira"],
                    "known_by_character_ids": ["mira"], "importance": 2}],
        "npc_goal_updates": [{"character_id": "mira", "goal_id": "g1",
                              "status": "active", "progress": 30,
                              "source_event_id": "n14-seed"}],
    })
    source = next(g.last_event_id for g in state.npc_goals
                  if (g.character_id, g.goal_id) == ("mira", "g1"))
    state, _, _ = _apply_and_reconcile_threads(world, state, {
        "time_advance_minutes": 0,
        "events": [{"id": "n14-cause", "summary": "后续证据",
                    "participant_character_ids": ["mira"],
                    "known_by_character_ids": ["mira"],
                    "caused_by_event_ids": [source], "importance": 2}],
        "npc_goal_updates": [{"character_id": "mira", "goal_id": "g1",
                              "status": "active", "progress": 45,
                              "source_event_id": "n14-cause"}],
    })
    assert any(r.kind == "reinforce" and r.source_event_id == source
               for r in state.npl_event_relations)
    assert director_policy_context(state, world=world)["evidence_family"] == "revelation"
    # One accepted actor occurrence is independently sufficient for each owner.
    event_id = f"turn-{state.turn_index + 1}-npc-interaction-n14-meeting"
    social(world, "n14-social", "relationship_change", event_id,
           actor="mira", target="hero")
    environment(world, "n14-gate", "location_state_change", event_id,
                location_id="port", duration_minutes=20)
    start(world, "n14-schedule", source=event_id)
    return world, state, event_id


@pytest.mark.parametrize("configured", [True, False])
def test_http_n11_n12_n13_and_cooldown(offline, monkeypatch, configured):
    world, state, source = _case()
    port = RecipePort()
    port.configured = configured
    monkeypatch.setattr(main_module, "JevClient", lambda: port)
    monkeypatch.setattr(n13, "RECIPE_CACHE", n13.NplRecipeCache())
    monkeypatch.setattr(n13, "RECIPE_TELEMETRY", n13.RecipeTelemetry())
    sid = seed(world, state)
    payload = {"time_advance_minutes": 0, "npc_interactions": [{
        "id": "n14-meeting", "actor_character_id": "mira",
        "target_character_id": "hero", "interaction_type": "conversation",
        "location_id": "port", "summary": "自主交流",
    }]}
    fake, _ = configure_api(monkeypatch, payload)

    async def complete(messages, **kwargs):
        revision = json.loads(messages[2]["content"].split("\n", 1)[1])["turn_index"]
        fake.calls.append(revision)
        delta = payload if revision == state.turn_index else {"time_advance_minutes": 1}
        return ModelResult(content=json.dumps({
            "turn": NEUTRAL.model_dump(mode="json"), "state_delta": delta,
        }), model=fake.model, usage={"prompt_tokens": 20, "completion_tokens": 10})

    monkeypatch.setattr(fake, "complete", complete)
    result = both(offline, world, state.model_dump(mode="json"), sid, "我想与在场同伴谈谈近况", "n14-recipe")
    final = WorldState.model_validate(result["world_state"])
    assert fake.calls == [state.turn_index, state.turn_index]
    ids = {e.id for e in final.events}
    assert source in ids
    assert {n03._receipt("npl_social_info:n14-social", source),
            n04.receipt_id("n14-gate"), n05.occurrence("n14-schedule")} <= ids
    assert final.npl_event_relations == state.npl_event_relations
    assert len(port.calls) == (2 if configured else 0)
    if configured:
        assert all("foreshadow:discovery:revelation" in call["intent"] for call in port.calls)
        assert final.director_last_intervention_turn == final.turn_index
        assert len(n13.RECIPE_CACHE) == 1
        assert sum(e.task_type == "recipe_planning" for e in final.model_usage) == 1
    else:
        assert final.director_last_intervention_turn == state.director_last_intervention_turn
        assert len(n13.RECIPE_CACHE) == 0
    assert get_session(sid)["world_state"] == final
    next_result = both(offline, world, final.model_dump(mode="json"), sid, "我想与在场同伴谈谈近况", "n14-cooldown")
    later = WorldState.model_validate(next_result["world_state"])
    if configured:
        assert len(port.calls) == 2
        assert later.director_cooldown_until_minute == final.director_cooldown_until_minute
    assert get_session(sid)["world_state"] == later
