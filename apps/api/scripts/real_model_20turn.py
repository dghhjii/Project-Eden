"""20 consecutive saved turns, real provider and bounded estimated cost."""
from __future__ import annotations

import json
import logging
import os
import sys
import tempfile
import time
from pathlib import Path
from types import SimpleNamespace

import real_model_acceptance as diag

TARGET = 20
LIMIT = 0.25
CALL_CAP = 80
diag.MAX_PROVIDER_CALLS = CALL_CAP
diag.MAX_ESTIMATED_RUN_COST_USD = LIMIT
ACTIONS = (
    "询问米拉当前运输受阻的原因，并听取她的意见。",
    "和米拉讨论库存管理，了解当前最紧迫的问题。",
    "调查商会最近的业务进展，核实已经掌握的线索。",
    "询问商会成员的分工和他们面对的困难。",
    "与米拉商量如何改善合作，尊重她的判断。",
)


class Guard(diag.ProviderCallGuard):
    blocked = None
    stage = "compile"

    def before(self, url, raw_body):
        # Sequential requests: release completed unused reservations, but retain
        # full reserve on unknown usage or failed transport.
        self.reserved_cost_usd = sum(
            float(r["estimated_cost_usd"] if r["estimated_cost_usd"] is not None
                  else r["preflight_upper_bound_usd"]) for r in self.calls)
        try:
            body, row = super().before(url, raw_body)
        except RuntimeError as error:
            self.blocked = str(error)
            raise
        row["stage"] = self.stage
        return body, row


class RealClient(diag.GuardedAsyncClient):
    def __init__(self, guard, **kwargs):
        # Do not override product timeouts; test the actual adapter.
        self._guard = guard
        self._inner = diag.real_httpx.AsyncClient(**kwargs)


def configure(db, key):
    os.environ.update({
        "EDEN_DATABASE_PATH": str(db),
        "LLM_BASE_URL": diag.BASE_URL, "LLM_API_KEY": key,
        "LLM_MODEL": diag.PRIMARY_MODEL,
        "LLM_CHAT_COMPLETIONS_PATH": "/chat/completions",
        "LLM_TIMEOUT_SECONDS": "240",
        "JEV_ENABLED": "true" if key else "false", "JEV_MODEL": diag.JEV_MODEL,
        "EDEN_BUDGET_ENABLED": "true" if key else "false",
        "EDEN_SESSION_BUDGET_USD": str(LIMIT),
        "EDEN_STORY_RESERVE_RATIO": "0",
        "EDEN_PRIMARY_MAX_OUTPUT_TOKENS": "8192",
        "EDEN_PRIMARY_INPUT_USD_PER_MILLION": str(diag.PRIMARY_RATES["input"]),
        "EDEN_PRIMARY_CACHED_INPUT_USD_PER_MILLION": str(diag.PRIMARY_RATES["cached_input"]),
        "EDEN_PRIMARY_OUTPUT_USD_PER_MILLION": str(diag.PRIMARY_RATES["output"]),
        "EDEN_JEV_INPUT_USD_PER_MILLION": str(diag.JEV_RATES["input"]),
        "EDEN_JEV_CACHED_INPUT_USD_PER_MILLION": str(diag.JEV_RATES["cached_input"]),
        "EDEN_JEV_OUTPUT_USD_PER_MILLION": str(diag.JEV_RATES["output"]),
    })
    os.environ.pop("JEV_API_KEY", None)


def create_fixture_session(client):
    world, _, _ = diag.build_jev_consumer_fixture()
    # F8 requires an authoritative current location even for actor-only rules.
    from app.schemas import WorldLocation
    world.world_bible.locations = [
        WorldLocation(id="port", name="港口商会", description="商会办公及练习场所")
    ]
    opening = {"chapter": "开场", "narration": world.opening_narration,
               "speaker_name": "米拉", "speaker_role": "商会管理者",
               "dialogue": world.opening_line, "choices": []}
    data = diag.require_200(client.post("/api/sessions", json={
        "world": world.model_dump(mode="json"), "opening_turn": opening,
        "title": "isolated test fixture",
    }), "CREATE_SESSION")
    return data["session_id"]


def turn_input(client, sid, revision):
    # Ten narrative turns, five server-issued local actions, five JEV intents.
    slot = revision % 4
    if slot == 0:
        data = diag.require_200(client.get(f"/api/sessions/{sid}/action-options"), "OPTIONS")
        if data["revision"] != revision - 1:
            raise AssertionError("OPTION_REVISION")
        option = next((row for row in data["options"] if row["selection"]["action_id"] == "practice"), None)
        if option is None:
            raise AssertionError("PRACTICE_OPTION_NOT_AVAILABLE")
        return "structured", {"structured_action": option["selection"]}
    if slot == 2:
        return "semantic", {"player_action": "我想练习"}
    return "narrative", {"player_action": ACTIONS[(revision // 2) % len(ACTIONS)]}


def cost(rows):
    return round(sum(float(r["estimated_cost_usd"] if r["estimated_cost_usd"] is not None
                           else r["preflight_upper_bound_usd"]) for r in rows), 8)


def summarize(rows):
    return {"calls": len(rows), "estimated_usd": cost(rows),
            "input_tokens": sum(r["input_tokens"] for r in rows),
            "output_tokens": sum(r["output_tokens"] for r in rows),
            "cached_input_tokens": sum(r["cached_input_tokens"] for r in rows),
            "usage_reported_calls": sum(bool(r["usage_reported"]) for r in rows),
            "failed_requests": sum(r["status_code"] != 200 for r in rows)}


def checkpoint(report, guard, status):
    report.update(status=status, completed_turns=len(report["turns"]),
                  calls=guard.calls, cost=summarize(guard.calls),
                  blocked_reason=guard.blocked)
    report["cost_by_provider"] = {p: summarize([r for r in guard.calls if r["provider"] == p])
                                  for p in ("deepseek", "jev")}
    report["gameplay_cost"] = summarize([r for r in guard.calls if r["stage"] != "compile"])
    report["fallback_turns"] = sum(row["fallback"] for row in report["turns"])
    path = Path(os.environ.get("EDEN_REAL_TEST_REPORT_PATH", "real-model-20turn.json"))
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)


def run(offline=False):
    key = "" if offline else os.getenv("LLM_API_KEY", "").strip()
    guard = Guard()
    report = {"target_turns": TARGET, "turns": [], "world_compile": None,
              "timeout_seconds": 240, "story_output_limit": 8192,
              "estimated_cap_usd": LIMIT, "call_cap": CALL_CAP,
              "fixture": "fixed fictional port guild; compile tested separately",
              "billing": "usage-based peak-rate estimate; unknown usage reserved, not invoice"}
    stage = "setup"
    try:
        if not offline and not key:
            raise AssertionError("MISSING_SECRET")
        with tempfile.TemporaryDirectory(prefix="eden-20turn-") as temp:
            configure(Path(temp) / "isolated.sqlite3", key)
            from app.main import app
            from app.schemas import WorldState, WorldDefinition
            from app.services import llm_client, jev_client
            from app.services.llm_client import primary_timeout_seconds

            if offline:
                for raw, expected in [("", 240), ("60", 60), ("240", 240),
                                      ("600", 600), ("0", 240), ("bad", 240)]:
                    os.environ["LLM_TIMEOUT_SECONDS"] = raw
                    assert primary_timeout_seconds() == expected
                os.environ["LLM_TIMEOUT_SECONDS"] = "240"
            assert primary_timeout_seconds() == 240
            if offline:
                def deny(**kwargs):
                    raise AssertionError("OFFLINE_NETWORK_FORBIDDEN")
                adapter = SimpleNamespace(AsyncClient=deny, Timeout=diag.real_httpx.Timeout)
            else:
                adapter = SimpleNamespace(AsyncClient=lambda **kwargs: RealClient(guard, **kwargs),
                                          Timeout=diag.real_httpx.Timeout)
            llm_client.httpx = adapter
            jev_client.httpx = adapter
            # Product errors can include raw response details. Keep CI logs sanitized.
            logging.disable(logging.CRITICAL)
            with diag.TestClient(app, raise_server_exceptions=False) as client:
                if not offline:
                    stage = "world_compile"
                    start = time.monotonic()
                    result = diag.require_200(client.post("/api/worlds/compile", json={
                        "prompt": "创建简体中文现代港口商会经营世界。玩家林澈，NPC米拉和周衡，"
                                  "至少一个组织和两个地点，精简背景及开场选择。",
                        "source_text": "", "source_name": "",
                    }), "WORLD_COMPILE")
                    world = WorldDefinition.model_validate(result["world"])
                    report["world_compile"] = {
                        "real": diag.is_primary_model(result.get("model")),
                        "latency_s": round(time.monotonic() - start, 2),
                        "characters": len(world.world_bible.characters),
                        "factions": len(world.world_bible.factions),
                        "locations": len(world.world_bible.locations),
                        "cost": summarize(guard.calls),
                    }
                    checkpoint(report, guard, "RUNNING")
                    # Keep testing gameplay even if compilation fails; report FAIL.
                stage = "create_fixture"
                sid = create_fixture_session(client)
                url = f"/api/sessions/{sid}"
                previous = WorldState.model_validate(diag.require_200(
                    client.get(url), "LOAD")["world_state"])
                for revision in range(1, TARGET + 1):
                    stage = guard.stage = f"turn-{revision}"
                    if guard.blocked:
                        break
                    kind, body = turn_input(client, sid, revision)
                    body["request_id"] = f"real20-{revision}"
                    first = len(guard.calls)
                    start = time.monotonic()
                    result = diag.require_200(client.post(url + "/turns", json=body), "SAVED_TURN")
                    state = WorldState.model_validate(result["world_state"])
                    saved = diag.require_200(client.get(url), "RELOAD")
                    assert result["turn_index"] == state.turn_index == saved["turn_count"] == revision
                    assert saved["world_state"] == result["world_state"]
                    assert saved["current_turn"] == result["turn"]
                    assert (state.day_index, state.minute_of_day) >= (previous.day_index, previous.minute_of_day)
                    assert state.model_usage_total_calls >= previous.model_usage_total_calls
                    assert len({e.id for e in state.events}) == len(state.events)
                    model = result["model"]
                    rows = guard.calls[first:]
                    fallback = model in {"local-fallback", "budget-fallback"}
                    if kind == "narrative" and not diag.is_primary_model(model):
                        fallback = True
                    if kind == "semantic" and not ("jev" in model.lower() and "local-rule-engine" in model):
                        fallback = True
                    if kind == "structured" and model != "local-rule-engine":
                        fallback = True
                    energy_before = previous.entity_attributes.get("character:hero", {}).get("energy")
                    energy_after = state.entity_attributes.get("character:hero", {}).get("energy")
                    rule_settled = (energy_before is not None and energy_after == energy_before - 1)
                    if kind in {"structured", "semantic"} and not rule_settled:
                        fallback = True
                    row = {"turn": revision, "kind": kind, "model": model,
                           "fallback": fallback, "rule_settled": rule_settled,
                           "latency_s": round(time.monotonic() - start, 2),
                           "npc_decision_count": len(state.simulation_decisions),
                           "warnings": len(result.get("state_warnings", [])),
                           "usage_tasks": sorted({entry.task_type for entry in state.model_usage
                                                  if entry.turn_index == revision}),
                           **summarize(rows)}
                    report["turns"].append(row)
                    previous = state
                    if not offline:
                        checkpoint(report, guard, "RUNNING")
                        print(f"turn={revision} kind={kind} fallback={fallback} cost={row['estimated_usd']:.6f}", flush=True)
                if offline:
                    assert len(report["turns"]) == TARGET and not guard.calls
                    assert all(r["rule_settled"] for r in report["turns"] if r["kind"] == "structured")
                    print("OFFLINE PASS: timeout config, twenty saved turns, no network.")
                    return 0
                compile_ok = report["world_compile"] is not None and report["world_compile"]["real"]
                primary_ok = any(r["kind"] == "narrative" and not r["fallback"] for r in report["turns"])
                jev_ok = any(r["kind"] == "semantic" and not r["fallback"] and r["calls"] > 0 for r in report["turns"])
                social_ok = any("social_simulation" in r["usage_tasks"] and r["npc_decision_count"] > 0 for r in report["turns"])
                report["coverage"] = {"compile_real": compile_ok, "story_real": primary_ok,
                                      "jev_route_real": jev_ok, "social_consumed": social_ok}
                passed = (len(report["turns"]) == TARGET and not guard.blocked
                          and not any(r["fallback"] for r in report["turns"])
                          and all(report["coverage"].values()))
                checkpoint(report, guard, "PASS" if passed else "FAIL")
                return 0 if passed else 1
    except Exception as error:
        report["error"] = {"stage": stage, "type": type(error).__name__,
                           "detail": str(error)[:100] if isinstance(error, AssertionError) else "sanitized"}
        if not offline:
            checkpoint(report, guard, "FAIL")
        print(f"FAIL: stage={stage} type={type(error).__name__}", flush=True)
        return 1


if __name__ == "__main__":
    raise SystemExit(run("--self-check" in sys.argv))
