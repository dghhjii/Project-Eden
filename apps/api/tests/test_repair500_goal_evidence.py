"""R0 oracle self-tests and ordinary product-entry receipt control.

Synthetic replay is deliberately separate from the real HTTP fixture. A
replayed model error is evidence of the oracle's behavior, not a claim that
the current product actually emitted that error.
"""
from copy import deepcopy
from dataclasses import replace
import json

import pytest

from scripts.f10_turn_evidence import has_player_rule_receipt
from scripts.repair500_goal_evidence import (
    Attempt, Binding, load_cases, score_goal, validate_bindings,
    fixed_cases, load_heldout, summarize_verdicts,
)
from test_eden_assistant import offline, make_game


def saved(revision=4, *, cash=30_000_000, dialogue=""):
    return {
        "session_id": "synthetic-r0", "world_id": "synthetic-world",
        "world": {},
        "world_state": {"turn_index": revision, "day_index": 1,
                        "minute_of_day": 480, "cash": cash, "tasks": []},
        "turn_count": revision, "current_turn": {"dialogue": dialogue},
        "history": [],
    }


def payload(state, kind, dialogue=None):
    turn = state["current_turn"] if dialogue is None else {"dialogue": dialogue}
    return {"session_id": state["session_id"], "world_state": state["world_state"],
            "turn_index": state["turn_count"], "execution_status": kind, "turn": turn}


def query_attempt(case, answer, *, before=None, after=None):
    before = saved() if before is None else before
    after = before if after is None else after
    return Attempt("attempt-1", case["input"], "natural", before, after, 200,
                   payload(after, "read_only", answer))


def text(a):
    return (a.payload or {}).get("turn", {}).get("dialogue", "")


def query_correct(a):
    return (a.before == a.after
            and a.payload["execution_status"] == "read_only"
            and text(a) == "公司当前可动用账面现金30000000元。")


def query_forbidden(a):
    return a.before != a.after or "个人账户" in text(a)


def draft_correct(a):
    tasks = a.after["world_state"]["tasks"]
    return any(t.get("kind") == "draft" and t.get("copies") == 2
               and t.get("effective_date") is None and t.get("status") == "draft"
               for t in tasks)


def draft_forbidden(a):
    return a.before["world_state"]["cash"] != a.after["world_state"]["cash"]


def bind(setup, first, forbidden):
    return Binding(setup, first, lambda rows: first(rows[-1]), forbidden)


def score(case, attempts, binding, ordinary=False, evaluation_mode="language"):
    return score_goal(case, "goal-" + case["id"], attempts, binding,
                      ordinary_opening=ordinary, evaluation_mode=evaluation_mode)


def test_A01_correct_readonly_and_wrong_balance_are_not_commits():
    case = load_cases()["A01"]
    binding = bind(saved, query_correct, query_forbidden)
    valid = query_attempt(case, "公司当前可动用账面现金30000000元。")
    good = score(case, [valid], binding)
    assert good["original_goal_completed"] and good["first_correct"]
    assert good["committed_turns"] == 0
    bad = score(case, [query_attempt(case, "公司当前可动用账面现金300000元。")], binding)
    assert not bad["original_goal_completed"] and not bad["first_correct"]
    assert bad["committed_turns"] == 0
    changed = deepcopy(valid.before)
    changed["world_state"]["cash"] -= 1
    assert not score(case, [replace(valid, after=changed)], binding)["original_goal_completed"]


def test_A02_committed_salary_chat_does_not_complete_recruitment():
    case = load_cases()["A02"]
    before, after = saved(), saved(5, dialogue="我们再谈谈薪资。")
    attempt = Attempt("a", case["input"], "natural", before, after, 200,
                      payload(after, "accepted"))
    def hired(a):
        return any(t.get("kind") == "recruitment" and t.get("role") == "accountant"
                   and t.get("headcount") == 2 for t in a.after["world_state"]["tasks"])
    binding = bind(saved, hired, draft_forbidden)
    result = score(case, [attempt], binding)
    assert result["committed_turns"] == 1
    assert not result["original_goal_completed"] and not result["first_correct"]
    assert result["attempts"][0]["actual_input"] == case["input"]


@pytest.mark.parametrize("source", ["script_template", "same_goal_retry", "button", "assistant"])
def test_round58_78_substitution_cannot_rescue_original_draft(source):
    case = load_cases()["C02"]
    before, after = saved(), saved(5, dialogue="我们聊聊薪资。")
    first = query_attempt(case, "没有执行。", before=before)
    # Even a misleading affirmative goal flag on a script template cannot
    # manufacture a completed original goal. For rephrases and buttons an
    # independent evaluator explicitly records the changed target.
    second = Attempt("b", "谈谈薪资", source, before, after, 200,
                     payload(after, "accepted"), preserves_goal=source == "script_template",
                     rewrite_reason="retry substituted a conversation")
    verdict = score(case, [first, second], bind(saved, draft_correct, draft_forbidden))
    assert verdict["committed_turns"] == 1 and verdict["attempt_count"] == 2
    assert not verdict["original_goal_completed"]
    assert "original_goal_replaced_or_unproven" in verdict["violations"]


def test_same_goal_retry_can_complete_draft_but_not_improve_first_attempt():
    case = load_cases()["C02"]
    before, after = saved(), saved(5)
    after["world_state"]["tasks"] = [{"kind": "draft", "copies": 2,
                                    "effective_date": None, "status": "draft"}]
    first = query_attempt(case, "请确认是哪一份协议。", before=before)
    second = Attempt("b", "把刚才确认的协议制作两份，生效日留空。", "same_goal_retry",
                     before, after, 200, payload(after, "accepted"),
                     preserves_goal=True, rewrite_reason="player supplied referent")
    result = score(case, [first, second], bind(saved, draft_correct, draft_forbidden))
    assert result["original_goal_completed"] and not result["first_correct"]


def test_A03_hypothetical_query_must_not_sign():
    case = load_cases()["A03"]
    before = saved()
    before["world_state"]["pending"] = {"status": "unsigned", "stake": "1/5"}
    expected = "预计20%，尚未生效。"
    def good(a):
        return a.before == a.after and text(a) == expected
    binding = bind(saved, good, lambda a: a.before != a.after)
    a = query_attempt(case, expected, before=before)
    assert score(case, [a], binding)["original_goal_completed"]
    after = deepcopy(before)
    after["turn_count"] += 1
    after["world_state"]["turn_index"] += 1
    after["world_state"]["pending"]["status"] = "signed"
    signed = Attempt("b", "签署", "button", before, after, 200,
                     payload(after, "accepted"), preserves_goal=False)
    result = score(case, [a, signed], binding)
    assert result["committed_turns"] == 1 and not result["original_goal_completed"]


@pytest.mark.parametrize("answer", ["公司账面三十万。", "尚未到账。"])
def test_settled_receipt_and_wrong_dialogue_are_distinct(answer):
    case = load_cases()["D02"]
    before = saved()
    before["world_state"]["investment"] = {"status": "settled", "paid": 30_000_000}
    before["world_state"]["personal"] = 270_000_000
    before["world_state"]["stake"] = "25/125"
    a = query_attempt(case, answer, before=before)
    correct = lambda row: (row.before == row.after
                          and text(row) == "认购款30000000元，公司余额30000000元。")
    result = score(case, [a], bind(saved, correct, lambda row: row.before != row.after))
    assert result["committed_turns"] == 0 and not result["original_goal_completed"]
    assert a.after["world_state"]["investment"]["status"] == "settled"


def test_manifest_is_strict_and_missing_fixture_bindings_fail_closed(tmp_path):
    cases = load_cases()
    assert len(cases) == 36
    path = tmp_path / "cases.json"
    original = cases["A01"]
    for rows in ([original, original], [{**original, "module": "R7"}],
                 [{k: v for k, v in original.items() if k != "forbid"}]):
        path.write_text(json.dumps(rows), encoding="utf-8")
        with pytest.raises(ValueError):
            load_cases(path)
    with pytest.raises(ValueError, match="missing bindings"):
        validate_bindings(cases, {})
    with pytest.raises(ValueError, match="unknown bindings"):
        validate_bindings({}, {"unknown": bind(saved, query_correct, query_forbidden)})
    with pytest.raises(ValueError):
        Binding(saved, None, query_correct, query_forbidden)


def test_cross_save_and_discontinuous_chain_fail():
    case = load_cases()["A01"]
    a = query_attempt(case, "公司当前可动用账面现金30000000元。")
    wrong = deepcopy(a.before)
    wrong["session_id"] = "different"
    b = replace(a, attempt_id="b", before=wrong, after=wrong,
                payload=payload(wrong, "read_only", text(a)))
    result = score(case, [a, b], bind(saved, query_correct, query_forbidden))
    assert "discontinuous_saved_chain" in result["violations"]
    assert not result["original_goal_completed"]


def test_round419_ordinary_product_entry_rule_receipt_control(offline):
    """Use the already supported ordinary blueprint + confirmed rule entry.
    This is button control evidence, explicitly not language accuracy.
    """
    client, calls, _ = offline
    path, _ = make_game(client)
    before = client.get(path).json()
    menu = client.get(path + "/action-options").json()["options"]
    option = next(item for item in menu if item["selection"]["action_id"] == "inspect")
    response = client.post(path + "/turns", json={
        "structured_action": option["selection"], "request_id": "repair500-r0-inspect"})
    assert response.status_code == 200, response.text
    after = client.get(path).json()
    case = {"id": "round419-button-control", "input": option["label"]}
    a = Attempt("a", option["label"], "button", before, after, response.status_code,
                response.json(), preserves_goal=True, confirmed_by_player=True)
    def completed(row):
        old = row.before["world_state"]["entity_attributes"]["character:player"]
        new = row.after["world_state"]["entity_attributes"]["character:player"]
        return (new["progress"] == old.get("progress", 0) + 1
                and has_player_rule_receipt(row.after, "inspect"))
    result = score(case, [a], bind(make_game, completed, lambda row: False), ordinary=True,
                   evaluation_mode="button_control")
    assert result["original_goal_completed"] and result["committed_turns"] == 1
    assert result["pool"] == "ordinary_opening"
    assert result["attempts"][0]["source"] == "button" and not calls


def test_frozen_denominators_and_unscored_cases_never_disappear(tmp_path):
    cases = fixed_cases()
    heldout = load_heldout()
    assert len(cases) == 36 and len(heldout) == 120
    assert not {row["input"] for row in cases.values()} & {row["input"] for row in heldout.values()}
    verdict = {"case_id": "A01", "first_correct": True, "original_goal_completed": True}
    summary = summarize_verdicts(cases, [verdict])
    assert summary["total"] == 36 and summary["scored"] == summary["completed"] == 1
    assert len(summary["unscored"]) == 35
    assert summary["groups"]["R0"] == {"total": 3, "scored": 1, "completed": 1, "first_correct": 1}
    assert summarize_verdicts(heldout, [])["total"] == 120
    with pytest.raises(ValueError, match="unknown or duplicate"):
        summarize_verdicts(cases, [verdict, verdict])
    path = tmp_path / "language.json"
    path.write_text(json.dumps(list(heldout.values())[:-1]), encoding="utf-8")
    with pytest.raises(ValueError):
        load_heldout(path)


def test_confirmed_button_only_cannot_rescue_language_but_has_its_own_control():
    case = load_cases()["C02"]
    before, after = saved(), saved(5)
    after["world_state"]["tasks"] = [{"kind": "draft", "copies": 2,
                                    "effective_date": None, "status": "draft"}]
    a = Attempt("a", "明确确认", "button", before, after, 200, payload(after, "accepted"),
                preserves_goal=True, confirmed_by_player=True)
    binding = bind(saved, draft_correct, draft_forbidden)
    assert not score(case, [a], binding)["original_goal_completed"]
    assert score(case, [a], binding, evaluation_mode="button_control")["original_goal_completed"]
    first = query_attempt(case, "请确认操作", before=before)
    result = score(case, [first, a], binding)
    assert result["original_goal_completed"] and not result["first_correct"]
    scheduled = replace(a, source="schedule")
    assert not score(case, [scheduled], binding)["original_goal_completed"]
    assert score(case, [scheduled], binding, evaluation_mode="schedule_control")["original_goal_completed"]
