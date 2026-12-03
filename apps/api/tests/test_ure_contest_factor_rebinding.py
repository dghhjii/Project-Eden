"""Real reviewed U05 consumer rebinds U02 gear after an ordinary F8 action.

The first contest must remain replayable from its archived pre-action equipment,
while the next contest must project the current equipment through the same
reviewed U02 rule. All turns use the actual saved HTTP/F8/F2/F3/SQLite path;
the compiler/provider port is synthetic and offline.
"""
from copy import deepcopy
from fractions import Fraction

from app.repositories.contest_audits import read_contest_audit
from app.schemas import WorldDefinition
from app.services.rule_engine import directed_contest_keys
from app.services.ure_contest_channels import RATE_SCALE
from app.services.world_profile import resolve_world_profile
from test_local_npc_behavior import offline
from test_structured_actions import saved_turn
from test_ure_contest_api_integration import (
    accepted_stage,
    client,
    clock,
    db_snapshot,
    ok,
    options,
    private_absent,
    reject,
    reviewed_session,
)


def _rate_evidence(audit):
    rows = {item.entity_key: item for item in audit.candidate.rates}
    assert set(rows) == {"character:lyra", "character:rival"}
    return rows


def _quantity(value):
    return Fraction(value.mantissa, value.scale)


def _stow_option(client, sid, audit):
    response = client.get(f"/api/sessions/{sid}/action-options")
    private_absent(response, audit)
    pool = ok(response)
    matches = [
        item for item in pool["options"]
        if item["selection"]["action_id"] == "stow"
    ]
    assert len(matches) == 1
    option, = matches
    assert option["label"] == "收起工具"
    assert option["minutes"] == 1
    assert option["selection"]["revision"] == pool["revision"]
    return option


def test_reviewed_http_contest_rebinds_after_ordinary_gear_change_and_replays_original(client, monkeypatch):
    # A 300-point objective keeps both real contest stages nonterminal.
    # The reviewed U02 fixture starts with Lyra's tool and lens equipped:
    # (80 base + 20 tool + 10 lens) * .8 readiness * 1.25 harbor = 110.
    sid, detail, config, mock = reviewed_session(client, monkeypatch, goal=300)
    world = WorldDefinition.model_validate(detail["world"])
    original = detail["world_state"]
    assert original["entity_attributes"]["character:lyra"]["gear_slot"] == "tool"

    counter_keys = directed_contest_keys(
        resolve_world_profile(world.world_bible).rule_package
    )
    assert counter_keys

    first_selection = options(client, sid)
    first_state, first_audit = accepted_stage(
        client, sid, config, first_selection, "factor-rebinding-first", original,
        minutes=2, outcome="ongoing", progress=(111, 111),
        carry=(RATE_SCALE // 10, RATE_SCALE // 10),
    )
    assert first_state["turn_index"] == 1
    assert first_audit.replay_inputs.original_state.turn_index == 0
    assert first_audit.replay_inputs.original_state.entity_attributes[
        "character:lyra"
    ]["gear_slot"] == "tool"
    assert first_audit.before_attributes["character:lyra"]["gear_slot"] == "tool"
    assert first_audit.after_attributes["character:lyra"]["gear_slot"] == "tool"

    first_rates = _rate_evidence(first_audit)
    for owner in ("character:lyra", "character:rival"):
        assert _quantity(first_rates[owner].effective) == 11
        assert _quantity(first_rates[owner].rate) == Fraction(1111, 20)

    # This is an ordinary, currently offered F8 action, not a direct state edit.
    stow = _stow_option(client, sid, first_audit)
    before_stow = db_snapshot()
    stow_response = saved_turn(
        client, sid, stow["selection"], "factor-rebinding-stow"
    )
    stow_result = ok(stow_response)
    private_absent(stow_response, first_audit)
    stowed = stow_result["world_state"]
    assert stow_result["turn_index"] == stowed["turn_index"] == 2
    assert clock(stowed) - clock(first_state) == 1
    assert stowed["entity_attributes"]["character:lyra"]["gear_slot"] == "none"
    assert stowed["entity_attributes"]["character:rival"]["gear_slot"] == "tool"

    # F8's one ordinary equipment write must not touch any U05 counter.
    expected_attributes = deepcopy(first_state["entity_attributes"])
    expected_attributes["character:lyra"]["gear_slot"] = "none"
    assert stowed["entity_attributes"] == expected_attributes
    for owner in (config["actor"]["entity_key"], config["target"]["entity_key"]):
        for key in counter_keys:
            assert stowed["entity_attributes"][owner][key] == (
                first_state["entity_attributes"][owner][key]
            )
    assert read_contest_audit(sid, 2) is None

    # The repository re-reads and replays turn 1 from its own archived snapshot.
    historical_first = read_contest_audit(sid, 1)
    assert historical_first == first_audit
    assert historical_first.replay_inputs.original_state.entity_attributes[
        "character:lyra"
    ]["gear_slot"] == "tool"
    assert _quantity(_rate_evidence(historical_first)["character:lyra"].rate) == (
        Fraction(1111, 20)
    )

    # A selection issued before either intervening turn is stale and cannot write.
    before_stale = db_snapshot()
    reject(
        saved_turn(client, sid, first_selection, "factor-rebinding-stale-first-option"),
        code="invalid_action_option",
    )
    assert db_snapshot() == before_stale
    assert db_snapshot() != before_stow

    # A newly issued option is rebound against gear_slot="none" on the saved state.
    second_selection = options(client, sid, audit=historical_first)
    assert second_selection["revision"] == stowed["turn_index"] == 2
    assert second_selection["option_id"] != first_selection["option_id"]
    final_state, second_audit = accepted_stage(
        client, sid, config, second_selection, "factor-rebinding-second",
        stowed, minutes=2, outcome="ongoing", progress=(202, 222),
        carry=(0, RATE_SCALE // 5),
    )

    second_rates = _rate_evidence(second_audit)
    # Removing only the tool changes Lyra from 110 to 90 effective ticks;
    # Rival retains 110. The 5050bp reviewed conversion is applied once.
    assert _quantity(second_rates["character:lyra"].effective) == 9
    assert _quantity(second_rates["character:lyra"].rate) == Fraction(909, 20)
    assert _quantity(second_rates["character:rival"].effective) == 11
    assert _quantity(second_rates["character:rival"].rate) == Fraction(1111, 20)

    # The second receipt binds the post-stow snapshot; the first remains byte-
    # equivalent as a parsed proof and independently replays with the old gear.
    second_original = second_audit.replay_inputs.original_state
    assert second_original.turn_index == stowed["turn_index"] == 2
    assert second_original.entity_attributes["character:lyra"]["gear_slot"] == "none"
    assert second_audit.before_attributes["character:lyra"]["gear_slot"] == "none"
    assert read_contest_audit(sid, 1) == first_audit
    assert read_contest_audit(sid, 2) is None
    assert read_contest_audit(sid, 3) == second_audit

    assert final_state["turn_index"] == 3
    assert clock(final_state) - clock(original) == 5
    assert final_state["entity_attributes"]["character:lyra"]["craft_progress"] == 202
    assert final_state["entity_attributes"]["character:rival"]["craft_progress"] == 222
    assert final_state["entity_attributes"]["character:lyra"]["contest_credits"] == 6
    assert final_state["entity_attributes"]["character:rival"]["contest_credits"] == 6
    assert len(mock.calls) == 1
