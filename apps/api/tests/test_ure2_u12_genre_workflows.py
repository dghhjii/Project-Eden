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
