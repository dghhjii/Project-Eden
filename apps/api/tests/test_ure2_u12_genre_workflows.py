"""U12 actual saved and ephemeral recipe consumers under distinct synthetic contracts.

Not a renamed fixed result: each fixture independently sets different input,
yield, batch count, time, development rate and bound. The real U11 admission,
F2/F3 and U10 math are exercised through HTTP. This is not a multi-input
production, market simulation or a real-world calibration claim.
"""
import pytest
from fastapi.testclient import TestClient

from app import main as main_module
from app.repositories.sessions import create_session, get_session
from app.repositories.composition_audits import read_composition_audit
from app.schemas import WorldDefinition, WorldState
from test_player_relationship_evidence import make_world, opening
from test_ure2_u10_composition_complete import _attr, _layer
from test_ure2_u11_recipe_consumers import FakeJev, wire, absolute
from test_world_review_lifecycle import api  # noqa: F401


# genre, input/output/skill, debit, yield, batches, minutes, evolution rate,
# evolution minutes, initial skill, maximum skill. Independent integer oracle.
CASES = [
    ("ancient", "seed", "grain", "farm_skill", 3, 7, 2, 4, 2, 5, 10, 100),
    ("wuxia", "herb", "medicine", "martial_skill", 2, 3, 1, 6, 4, 3, 10, 100),
    ("cultivation", "spirit_herb", "pill", "cultivation", 5, 2, 2, 3, 8, 4, 10, 35),
    ("modern", "parts", "product", "staff_skill", 4, 9, 3, 2, 3, 6, 10, 100),
    ("scifi", "cell", "energy_module", "engineering", 6, 5, 2, 5, 5, 2, 10, 100),
]


@pytest.mark.parametrize("saved_scope", [True, False])
@pytest.mark.parametrize(
    "genre,raw,product,skill,debit,yield_,batches,minutes,rate,training,initial,ceiling",
    CASES, ids=[c[0] for c in CASES],
)
def test_distinct_reviewed_workflow_effects(
    api, monkeypatch, saved_scope, genre, raw, product, skill,
    debit, yield_, batches, minutes, rate, training, initial, ceiling,
):
    monkeypatch.setenv("EDEN_BUDGET_ENABLED", "false")
    world = make_world()
    world.title = "Synthetic U12 " + genre
    template = _layer({})
    production = template["actions"]["smelt"]
    production["minutes"] = minutes * batches
    production["reviewed_production"].update(
        input_attribute=raw, input_unit=raw, input_per_batch=debit,
        output_attribute=product, output_unit=product,
        minutes_per_batch=minutes, requested_batches=batches,
        grades=[{"grade": "standard", "weight": 10000, "yield_per_batch": yield_}],
    )
    evolution = template["actions"]["train"]
    evolution["minutes"] = training
    evolution["reviewed_evolution"].update(
        owner_key="character:hero", attribute=skill, unit="point",
        upper_ticks=ceiling, rate_ticks_per_minute=rate,
    )
    world.world_bible.mechanics = {
        "version": 1,
        "attributes": {
            raw: _attr(raw, 100, 0, 10000, raw),
            product: _attr(product, 0, 0, 10000, product),
            skill: _attr(skill, initial, 0, ceiling, "point"),
        },
        "actions": {"make": production, "develop": evolution},
    }
    world = WorldDefinition.model_validate(world.model_dump(mode="json"))
    sid = create_session(world, opening())["session_id"]
    saved = get_session(sid)
    before = saved["world_state"]
    world = saved["world"]
    fake = FakeJev({
        "version": 2, "recipe_id": genre + "-workflow",
        "nodes": [{"node_id": "make", "capability_id": "make"},
                  {"node_id": "develop", "capability_id": "develop"}],
        "edges": [["make", "develop"]],
    })
    wire(monkeypatch, fake)
    client = TestClient(main_module.app)
    endpoint = f"/api/sessions/{sid}/turns" if saved_scope else "/api/game/turn"

    def call(snapshot, body, identity):
        body = dict(body)
        if saved_scope:
            body["request_id"] = identity
        else:
            body.update(world=world.model_dump(mode="json"),
                        world_state=snapshot.model_dump(mode="json"))
        return client.post(endpoint, json=body)

    preview = call(before, {"player_action": "设计一套生产工序"}, "u12-preview")
    assert preview.status_code == 200, preview.text
    offered = preview.json()["recipe_proposal"]
    assert offered and offered["recipe_id"] == genre + "-workflow"
    planned = WorldState.model_validate(preview.json()["world_state"])
    assert planned.turn_index == before.turn_index and absolute(planned) == absolute(before)
    assert planned.entity_attributes == before.entity_attributes
    assert get_session(sid)["world_state"] == before
    confirmed = call(planned, {"structured_action": offered["selection"]}, "u12-confirm")
    assert confirmed.status_code == 200, confirmed.text
    after = WorldState.model_validate(confirmed.json()["world_state"])
    old = before.entity_attributes["character:hero"]
    new = after.entity_attributes["character:hero"]
    assert new[raw] == old[raw] - debit * batches
    assert new[product] == old[product] + yield_ * batches
    assert new[skill] == min(ceiling, initial + rate * training)
    assert after.turn_index == before.turn_index + 1
    # Evolution can reach the ceiling mid-interval; use the accepted solver
    # contract for that case separately rather than assume elapsed time.
    if initial + rate * training <= ceiling:
        assert absolute(after) - absolute(before) == minutes * batches + training
    else:
        assert minutes * batches < absolute(after) - absolute(before) <= minutes * batches + training
    assert len(fake.calls) == 1
    if saved_scope:
        assert get_session(sid)["world_state"] == after
        audit = read_composition_audit(sid, after.turn_index)
        assert audit is not None and audit.body()["version"] == 3
        assert {r.operation for r in audit.receipts} == {"production", "evolution"}
    else:
        assert get_session(sid)["world_state"] == before


@pytest.mark.parametrize("saved_scope", [True, False])
def test_scifi_multi_input_energy_manufacturing_capacity(api, monkeypatch, saved_scope):
    """Distinct fictional engineering constraints: coolant and energy capacity."""
    from test_ure2_u12_multi_production import post, options, ACTOR
    from test_ure_production_saved_turn import _wire
    monkeypatch.setenv("EDEN_BUDGET_ENABLED", "false")
    world = make_world()
    world.title = "Synthetic orbital energy module assembly"
    world.world_bible.mechanics = {
        "version": 1,
        "attributes": {
            "cell": _attr("cell", 30, 0, 100, "piece"),
            "energy": _attr("energy", 20, 0, 100, "kwh"),
            "coolant": _attr("coolant", 8, 0, 100, "litre"),
            "module": _attr("module", 0, 0, 100, "piece"),
            "spent_coolant": _attr("spent_coolant", 0, 0, 8, "litre"),
        },
        "actions": {"assemble_module": {
            "label": "Assemble module", "minutes": 20,
            "reviewed_production": {
                "version": 2, "conversion_ref": "orbital-module",
                "minutes_per_batch": 5, "requested_batches": 4,
                "outcomes": [{"grade": "standard", "weight": 10000,
                    "inputs": [
                        {"attribute": "cell", "unit": "piece", "amount": 3},
                        {"attribute": "energy", "unit": "kwh", "amount": 6},
                        {"attribute": "coolant", "unit": "litre", "amount": 2, "loss": 1},
                    ],
                    "outputs": [
                        {"attribute": "module", "unit": "piece", "amount": 1, "kind": "primary"},
                        {"attribute": "spent_coolant", "unit": "litre", "amount": 2, "kind": "byproduct"},
                    ],
                }],
            },
        }},
    }
    world = WorldDefinition.model_validate(world.model_dump(mode="json"))
    sid = create_session(world, opening())["session_id"]
    session = get_session(sid)
    before, world = session["world_state"], session["world"]
    _wire(monkeypatch)
    client = TestClient(main_module.app)
    selection = next(o["selection"] for o in options(client, sid, world, before, saved_scope)
                     if o["selection"]["action_id"] == "assemble_module")
    response = post(client, sid, world, before, saved_scope,
                    {"structured_action": selection}, "scifi-module")
    assert response.status_code == 200, response.text
    after = WorldState.model_validate(response.json()["world_state"])
    # Energy allows 3 of 4 batches; independent exact oracle for all resources.
    assert after.entity_attributes[ACTOR] == {
        **before.entity_attributes[ACTOR], "cell": 21, "energy": 2,
        "coolant": 2, "module": 3, "spent_coolant": 6,
    }
    assert absolute(after) - absolute(before) == 15
    assert get_session(sid)["world_state"] == (after if saved_scope else before)
    assert not any(o["selection"]["action_id"] == "assemble_module"
                   for o in options(client, sid, world, after, saved_scope))
