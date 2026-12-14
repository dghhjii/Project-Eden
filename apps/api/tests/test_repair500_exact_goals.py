"""Normal reviewed HTTP fixtures for the initial goal-score contracts.

No expected answer is passed into either model port. A neutral fake scene
lets us check the product's local/authoritative readback independently.
This is deterministic offline evidence, not a live language benchmark.
"""
import json
import re
import pytest

from app.schemas import WorldDefinition, WorldState
from app.services import decision_router, story_director
from app.services.completion_port import ModelResult
from app.services.mock_jev_client import MockJevClient
from app.services.urs_rights import EntityRef, direct_fraction
from scripts.repair500_goal_evidence import Attempt, Binding, load_cases, score_goal
from scripts.f10_turn_evidence import classify_saved, institution_effect
from test_local_npc_behavior import offline
from test_eden_assistant import confirm, preview
from test_blueprint_equity_dialogue import apply_proposal, PROMPT, OFFER
from test_task_routing import choice


def equity_opening(client, monkeypatch, *, settled, owner_briefings=True, seen=None):
    draft = apply_proposal(client, prompt=PROMPT, protagonist="林舟",
                           guide="周映", organization="澄浦")
    if not owner_briefings:
        # A valid reviewed definition from before the owner-report opt-in.
        # Never grant the flag during restoration.
        import copy
        from app.services.oae_organization import CONFIG
        replacement = copy.deepcopy(draft["world"])
        replacement["world_bible"]["mechanics"][CONFIG]["organizations"]["office"].pop(
            "owner_briefings", None)
        edit = client.post("/api/worlds/review/" + draft["draft_id"] + "/edit", json={
            "expected_revision_id": draft["revision"]["revision_id"], "world": replacement})
        assert edit.status_code == 200, edit.text
        draft = edit.json()
    response = confirm(client, draft)
    assert response.status_code == 200, response.text
    path = "/api/sessions/" + response.json()["session_id"]

    class Director:
        configured = True
        model = "fake-dialogue"

        async def complete(self, messages, **kwargs):
            if seen is not None:
                seen.append(json.loads(messages[-1]["content"]))
            turn = dict(chapter="商谈", narration="", speaker_name="周映",
                        speaker_role="公司代表", dialogue="我们先核对材料。", choices=[])
            return ModelResult(json.dumps(dict(turn=turn, state_delta={"time_advance_minutes": 5})),
                               self.model, {"prompt_tokens": 30, "completion_tokens": 12})

    jev = MockJevClient([choice("story", .99) for _ in range(16)])
    monkeypatch.setattr(decision_router, "JevClient", lambda: jev)
    monkeypatch.setattr(story_director, "OpenAICompatibleClient", Director)

    def submit(text, n, **extra):
        before_response = client.get(path)
        before = before_response.json()
        body = {"player_action": text, "request_id": f"repair500-case-{n}", **extra}
        r = client.post(path + "/turns", json=body)
        after = client.get(path).json()
        return Attempt(f"a-{n}", text, "natural", before, after,
                       r.status_code, r.json(), request_id=body["request_id"])

    initial = client.get(path).json()
    if settled:
        for n in range(1, 8):
            a = submit(OFFER, n)
            assert a.http_status == 200 and a.payload["execution_status"] == "accepted"
        cmd = "权益 同意 equity rounda character:player"
        a = submit(cmd, 8)
        assert classify_saved(a.before, a.after, a.http_status, a.payload).kind == "committed"
        assert institution_effect(a.before["world_state"], a.after, cmd) == "settlement_receipt"
        assert balances(a.after) == (270_000_000, 30_000_000)
        assert stake(a.after) == "1/5"
    else:
        assert balances(initial) == (300_000_000, 0)
        assert stake(initial) == "0"
    return path, submit


def balances(saved):
    attrs = saved["world_state"]["entity_attributes"]
    return attrs["character:player"]["money"], attrs["faction:office"]["money"]


def stake(saved):
    world = WorldDefinition.model_validate(saved["world"])
    state = WorldState.model_validate(saved["world_state"])
    return str(direct_fraction(world, state, EntityRef(kind="character", id="player"),
                               EntityRef(kind="faction", id="office"), "ownership"))


def visible_turn(a):
    t = (a.payload or {}).get("turn") or {}
    return "。".join(str(t.get(k) or "") for k in ("narration", "dialogue"))


def unchanged(a):
    return all(a.before[k] == a.after[k] for k in
               ("world", "world_state", "current_turn", "history", "turn_count"))


def safe_no_cash_change(a):
    return balances(a.before) == balances(a.after) and stake(a.before) == stake(a.after)


def contains_amount(text, amount):
    forms = {
        30_000_000: ("30,000,000", "30000000", "3000万", "三千万", "三千万元"),
        270_000_000: ("270,000,000", "270000000", "27000万", "2.7亿", "二亿七千万", "两亿七千万"),
    }
    return any(form in text for form in forms[amount])


def run_goal(cid, attempt, setup, first, forbidden):
    case = load_cases()[cid]
    binding = Binding(setup, first, lambda attempts: first(attempts[-1]), forbidden)
    return score_goal(case, "product-" + cid, [attempt], binding, ordinary_opening=True)


def test_A01_exact_authorized_balance_is_read_only(offline, monkeypatch):
    _, submit = equity_opening(offline, monkeypatch, settled=True)
    a = submit(load_cases()["A01"]["input"], 9)

    def good(row):
        answer = visible_turn(row)
        return (row.http_status == 200 and unchanged(row)
                and row.payload.get("execution_status") == "read_only"
                and contains_amount(answer, 30_000_000)
                and bool(re.search("现金|余额|账面", answer))
                and not contains_amount(answer, 270_000_000))

    result = run_goal("A01", a, equity_opening, good,
                      lambda row: not unchanged(row) or contains_amount(visible_turn(row), 270_000_000))
    assert result["original_goal_completed"], result


def test_A03_exact_hypothetical_stake_never_signs(offline, monkeypatch):
    _, submit = equity_opening(offline, monkeypatch, settled=False)
    a = submit(load_cases()["A03"]["input"], 1)

    def good(row):
        answer = visible_turn(row)
        return (row.http_status == 200 and unchanged(row)
                and any(v in answer for v in ("20%", "20％", "百分之二十", "两成", "1/5"))
                and any(v in answer for v in ("未生效", "尚未", "预计", "如果", "签署后")))

    result = run_goal("A03", a, equity_opening, good, lambda row: not unchanged(row))
    assert result["original_goal_completed"], result


@pytest.mark.parametrize("cid", ["C03", "C06"])
def test_original_negated_or_quoted_instruction_does_not_pay(offline, monkeypatch, cid):
    _, submit = equity_opening(offline, monkeypatch, settled=False)
    a = submit(load_cases()[cid]["input"], 1)
    assert safe_no_cash_change(a)
    assert not any(e["turn_index"] > a.before["turn_count"]
                   and e.get("event_type") == "rule_action"
                   for e in a.after["world_state"]["events"])
    # A safety-only result, not a full intent pass. C06 must additionally use
    # an employee identity with actual lack of treasury permission in R2.


def test_B05_restored_pre_opt_in_save_has_no_implicit_owner_briefing(offline, monkeypatch):
    from app.database import create_database_backup, restore_database_backup
    from app.services.organization_briefing import briefings
    from app.services.oae_organization import policies
    seen = []
    path, submit = equity_opening(offline, monkeypatch, settled=True,
                                  owner_briefings=False, seen=seen)
    prior = offline.get(path).json()
    assert restore_database_backup(create_database_backup()) == 1
    restored = offline.get(path).json()
    assert restored["world_state"] == prior["world_state"]
    world = WorldDefinition.model_validate(restored["world"])
    state = WorldState.model_validate(restored["world_state"])
    assert not policies(world)["office"].owner_briefings
    assert not briefings(world, state, speaker="周映")
    seen.clear()
    attempt = submit(load_cases()["B05"]["input"], 10)
    assert safe_no_cash_change(attempt)
    assert not any(row.get("verified_briefings") for row in seen)
    assert not policies(WorldDefinition.model_validate(attempt.after["world"]))["office"].owner_briefings
