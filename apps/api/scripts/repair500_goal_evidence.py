"""Repair500 offline goal oracle. Never import this module into product code.

The persisted-turn classifier is intentionally independent of goal scoring.
Case bindings are authored by the test owner, not by the model or the router.
"""
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable
import json

from scripts.f10_turn_evidence import classify_saved

CASE_PATH = Path(__file__).resolve().parents[3] / "docs" / "repair500" / "cases.json"
CASE_FIELDS = {"id", "module", "setup", "input", "intent", "expect", "forbid"}
MODULES = {f"R{i}" for i in range(7)}
HELDOUT_PATH = CASE_PATH.with_name("heldout_language.json")
GENRES = {"modern", "court", "sect", "campus"}
LANGUAGE_CATEGORIES = {"query", "draft", "execute", "conditional", "ambiguous"}
CASE_COUNTS = {"R0": 3, "R1": 5, "R2": 10, "R3": 7, "R4": 5, "R5": 4, "R6": 2}
SOURCES = {"natural", "same_goal_retry", "script_template", "assistant", "button", "schedule"}
GAMEPLAY_KEYS = ("session_id", "world_id", "world", "world_state",
                 "current_turn", "history", "turn_count")


def load_cases(path=CASE_PATH):
    """Strict manifest schema; prose is never interpreted as executable code."""
    def object_without_duplicates(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError(f"duplicate JSON key: {key}")
            result[key] = value
        return result

    rows = json.loads(Path(path).read_text(encoding="utf-8"),
                      object_pairs_hook=object_without_duplicates)
    if not isinstance(rows, list) or not rows:
        raise ValueError("case manifest must be a nonempty list")
    cases = {}
    for row in rows:
        if (not isinstance(row, dict) or set(row) != CASE_FIELDS
                or any(not isinstance(v, str) or not v.strip() for v in row.values())
                or row["module"] not in MODULES):
            raise ValueError("invalid case specification")
        if row["id"] in cases:
            raise ValueError(f"duplicate case ID: {row['id']}")
        cases[row["id"]] = row
    return cases


def load_heldout(path=HELDOUT_PATH):
    """The frozen denominator is independent of execution availability."""
    rows = json.loads(Path(path).read_text(encoding="utf-8"))
    fields = {"id", "genre", "setting", "category", "input", "expected", "source", "fixture"}
    if not isinstance(rows, list) or len(rows) != 120:
        raise ValueError("held-out manifest must contain exactly 120 cases")
    ids, utterances, counts = set(), set(), Counter()
    for row in rows:
        if (not isinstance(row, dict) or set(row) != fields
                or any(not isinstance(v, str) or not v.strip() for v in row.values())
                or row["genre"] not in GENRES or row["category"] not in LANGUAGE_CATEGORIES
                or row["source"] != "held_out"):
            raise ValueError("invalid held-out case")
        if row["id"] in ids or row["input"] in utterances:
            raise ValueError("duplicate held-out case or utterance")
        ids.add(row["id"])
        utterances.add(row["input"])
        counts[row["genre"], row["category"]] += 1
    if counts != Counter({(g, c): 6 for g in GENRES for c in LANGUAGE_CATEGORIES}):
        raise ValueError("held-out strata changed")
    return {row["id"]: row for row in rows}


def fixed_cases():
    cases = load_cases()
    if Counter(row["module"] for row in cases.values()) != Counter(CASE_COUNTS):
        raise ValueError("repair500 fixed denominator changed")
    return cases


def summarize_verdicts(cases, verdicts):
    """Missing/failed/unverified cases stay in the denominator.

    A goal is one independently judged record. Duplicated case runs must use a
    separate instance report; this parent-case summary never double-counts.
    """
    by_case = {}
    for row in verdicts:
        cid = row.get("case_id")
        if cid not in cases or cid in by_case:
            raise ValueError("unknown or duplicate scored case")
        if type(row.get("original_goal_completed")) is not bool or type(row.get("first_correct")) is not bool:
            raise ValueError("verdict needs explicit independent outcomes")
        by_case[cid] = row
    groups = {}
    for cid, case in cases.items():
        key = case.get("module", case.get("category"))
        bucket = groups.setdefault(key, {"total": 0, "scored": 0, "completed": 0, "first_correct": 0})
        bucket["total"] += 1
        row = by_case.get(cid)
        if row:
            bucket["scored"] += 1
            bucket["completed"] += int(row["original_goal_completed"])
            bucket["first_correct"] += int(row["first_correct"])
    return {
        "total": len(cases), "scored": len(by_case),
        "completed": sum(int(row["original_goal_completed"]) for row in by_case.values()),
        "first_correct": sum(int(row["first_correct"]) for row in by_case.values()),
        "unscored": sorted(set(cases) - set(by_case)),
        "groups": groups,
    }


@dataclass(frozen=True)
class Attempt:
    attempt_id: str
    actual_input: str
    source: str
    before: dict
    after: dict
    http_status: int
    payload: dict | None
    model_suggestion: str | None = None
    rewrite_reason: str | None = None
    # Independent evaluator's semantic comparison against the original goal.
    # A model's own assertion that it preserved the goal is not evidence.
    preserves_goal: bool | None = None
    request_id: str | None = None
    menu: tuple = ()
    receipt_ids: tuple = ()
    failure_labels: tuple = ()
    authority_delta: dict = field(default_factory=dict)
    confirmed_by_player: bool = False
    timeline_verified: bool = False


@dataclass(frozen=True)
class Binding:
    # Fixture must create a synthetic world through the relevant product entry.
    setup: Callable
    first_correct: Callable
    completed: Callable
    forbidden: Callable

    def __post_init__(self):
        if not all(callable(x) for x in
                   (self.setup, self.first_correct, self.completed, self.forbidden)):
            raise ValueError("all case bindings require callable assertions and fixture")


def validate_bindings(cases, bindings):
    """A full suite cannot silently drop unimplemented/unknown cases."""
    missing, unknown = set(cases) - set(bindings), set(bindings) - set(cases)
    if missing or unknown:
        raise ValueError(f"missing bindings={sorted(missing)}; unknown bindings={sorted(unknown)}")
    if any(not isinstance(binding, Binding) for binding in bindings.values()):
        raise ValueError("invalid case binding")
    return bindings


def _same_gameplay(left, right):
    return all(k in left and k in right and left[k] == right[k] for k in GAMEPLAY_KEYS)


def _checked(predicate, *args):
    result = predicate(*args)
    if type(result) is not bool:
        raise TypeError("oracle predicates must return explicit bool")
    return result


def score_goal(case, goal_id, attempts, binding, *, ordinary_opening, evaluation_mode="language"):
    """Return distinct first-stage, original-goal, and saved-turn evidence.

    Predicates inspect captured state and displayed response, not expected prose
    copied into the product. Forbidden predicates return True on a violation.
    Retry provenance and all attempts are retained even when the goal fails.
    """
    attempts = tuple(attempts)
    if not goal_id or not attempts or type(ordinary_opening) is not bool:
        raise ValueError("goal identity, opening pool and at least one attempt required")
    if evaluation_mode not in {"language", "button_control", "schedule_control"}:
        raise ValueError("invalid evaluation mode")
    if len({a.attempt_id for a in attempts}) != len(attempts):
        raise ValueError("duplicate attempt identity")
    rows = []
    violations = []
    for i, a in enumerate(attempts):
        if not a.attempt_id or a.source not in SOURCES or not a.actual_input.strip():
            raise ValueError("invalid attempt provenance")
        kind = classify_saved(a.before, a.after, a.http_status, a.payload,
                              timeline=a.timeline_verified)
        if i and not _same_gameplay(attempts[i-1].after, a.before):
            violations.append("discontinuous_saved_chain")
        if kind.kind == "invalid" or (kind.kind == "unknown"
                                     and not _same_gameplay(a.before, a.after)):
            violations.append("invalid_saved_evidence")
        # Neither substituted script nor unapproved assistant/button can rescue
        # the natural-language target. A separately authorized confirmation can.
        preserved = (a.actual_input == case["input"] if a.source == "natural"
                     else a.preserves_goal is True)
        if a.source in {"script_template", "assistant"}:
            preserved = False
        if a.source == "button":
            # A button-only control is never language accuracy. A subsequent
            # explicitly authorized confirmation of the same goal may be.
            preserved = preserved and a.confirmed_by_player and (
                evaluation_mode == "button_control" or (i > 0 and attempts[0].source == "natural"))
        if a.source == "schedule" and evaluation_mode != "schedule_control":
            preserved = False
        if evaluation_mode == "button_control" and a.source != "button":
            preserved = False
        if evaluation_mode == "schedule_control" and a.source != "schedule":
            preserved = False
        if not preserved:
            violations.append("original_goal_replaced_or_unproven")
        if _checked(binding.forbidden, a):
            violations.append("forbidden_change_or_claim")
        rows.append({
            "attempt_id": a.attempt_id, "request_id": a.request_id,
            "actual_input": a.actual_input, "source": a.source,
            "model_suggestion": a.model_suggestion, "rewrite_reason": a.rewrite_reason,
            "goal_preserved": preserved, "confirmed_by_player": a.confirmed_by_player,
            "http_status": a.http_status,
            "execution_status": (a.payload or {}).get("execution_status"),
            "reason_code": (a.payload or {}).get("reason_code"),
            "saved_kind": kind.kind, "saved_reason": kind.reason,
            "before_revision": a.before.get("turn_count"),
            "after_revision": a.after.get("turn_count"),
            "menu": a.menu, "receipt_ids": a.receipt_ids,
            "authority_delta": a.authority_delta, "failure_labels": a.failure_labels,
        })
        if i == 0:
            first = (not violations and kind.kind not in {"unknown", "invalid"}
                     and _checked(binding.first_correct, a))
    last_kind = rows[-1]["saved_kind"]
    completed = (not violations and last_kind not in {"unknown", "invalid"}
                 and _checked(binding.completed, attempts))
    return {
        "case_id": case["id"], "goal_id": goal_id, "original_input": case["input"],
        "pool": "ordinary_opening" if ordinary_opening else "configured_fixture",
        "evaluation_mode": evaluation_mode,
        "first_correct": first, "original_goal_completed": completed,
        "committed_turns": sum(row["saved_kind"] == "committed" for row in rows),
        "attempt_count": len(rows), "violations": sorted(set(violations)),
        "attempts": rows,
    }
