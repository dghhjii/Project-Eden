"""One real JEV social-simulation consumer check with accepted NPC/faction decisions."""
from __future__ import annotations

import asyncio
import json
import logging
import os
import sys
import tempfile
import time
from pathlib import Path
from types import SimpleNamespace

import real_model_acceptance as diag

API_ROOT = Path(__file__).resolve().parents[1]
TESTS_ROOT = API_ROOT / "tests"
if str(API_ROOT) not in sys.path:
    sys.path.insert(0, str(API_ROOT))
if str(TESTS_ROOT) not in sys.path:
    sys.path.insert(0, str(TESTS_ROOT))

LIMIT_USD = 0.05
MAX_CALLS = 2


class SocialGuard(diag.ProviderCallGuard):
    def __init__(self):
        super().__init__()
        self.stage = "npc_social_simulation"

    def before(self, url, raw_body):
        self.reserved_cost_usd = sum(
            float(row["estimated_cost_usd"] if row["estimated_cost_usd"] is not None
                  else row["preflight_upper_bound_usd"])
            for row in self.calls
        )
        body, row = super().before(url, raw_body)
        row["stage"] = self.stage
        return body, row


class ProductionTimeoutGuardedClient(diag.GuardedAsyncClient):
    """Use JEV's actual production 45-second timeout, not a test override."""
    def __init__(self, guard, **kwargs):
        self._guard = guard
        kwargs["timeout"] = diag.real_httpx.Timeout(45.0)
        self._inner = diag.real_httpx.AsyncClient(**kwargs)


def fixture_snapshots():
    from test_local_npc_behavior import fixture
    world, base = fixture()
    worker = next(item for item in world.world_bible.characters if item.id == "worker")
    worker.simulation_tier = "supporting"
    event = next(item for item in base.events if item.id == "market-dispute")
    if "worker" not in event.known_by_character_ids:
        event.known_by_character_ids.append("worker")

    previous = base.model_copy(deep=True)
    previous.turn_index = 3
    previous.day_index = 2
    previous.minute_of_day = 1430
    previous.world_time = "第 2 天 23:50"
    previous.last_jev_evaluation_day = 2
    previous.last_jev_evaluation_turn = 3

    accepted = base.model_copy(deep=True)
    accepted.turn_index = 4
    accepted.day_index = 3
    accepted.minute_of_day = 5
    accepted.world_time = "第 3 天 00:05"
    accepted.last_jev_evaluation_day = 2
    accepted.last_jev_evaluation_turn = 3
    return world, previous, accepted


def write_report(report):
    path = Path(os.environ.get("EDEN_REAL_TEST_REPORT_PATH", "real-model-npc-social.json"))
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)


def self_check():
    from app.services.jev_simulation import build_social_decision_batch
    from app.services.local_npc_behavior import select_local_plan_starts

    world, previous, accepted = fixture_snapshots()
    local_actions = select_local_plan_starts(world, accepted)
    payload, questions, metadata = build_social_decision_batch(
        world, accepted, local_actions=local_actions,
    )
    assert local_actions and local_actions[0].character_id == "mira"
    assert "npc_worker" in questions and metadata["npc_worker"]["entity_id"] == "worker"
    assert "faction_guild" in questions and metadata["faction_guild"]["entity_id"] == "guild"
    assert questions.keys() == metadata.keys()
    assert len(json.dumps(payload, ensure_ascii=False)) < 24000
    from app.services.event_dispatcher import EventDispatcher
    dispatcher = EventDispatcher(world, previous, accepted, accepted.turn_index)
    assert dispatcher.claim(accepted) is not None
    print("OFFLINE PASS: daily-boundary dispatch, NPC and faction questions, bounded batch.")
    return 0


def run():
    key = os.getenv("LLM_API_KEY", "").strip()
    report = {
        "scope": "one real JEV social simulation consumer call",
        "model_allowlist": [diag.JEV_MODEL],
        "endpoint_allowlist": [diag.JEV_ENDPOINT],
        "production_jev_timeout_seconds": 45,
        "max_estimated_cost_usd": LIMIT_USD,
        "max_provider_calls": MAX_CALLS,
        "provider_calls": [],
        "accepted_decisions": [],
        "billing": "provider usage at published peak rates; estimate, not invoice",
    }
    guard = SocialGuard()
    stage = "setup"
    try:
        if not key:
            raise AssertionError("MISSING_SECRET")
        diag.MAX_PROVIDER_CALLS = MAX_CALLS
        diag.MAX_ESTIMATED_RUN_COST_USD = LIMIT_USD
        with tempfile.TemporaryDirectory(prefix="eden-npc-social-") as temporary:
            os.environ.update({
                "LLM_BASE_URL": diag.BASE_URL,
                "LLM_API_KEY": key,
                "LLM_MODEL": diag.PRIMARY_MODEL,
                "LLM_CHAT_COMPLETIONS_PATH": "/chat/completions",
                "JEV_ENABLED": "true",
                "JEV_MODEL": diag.JEV_MODEL,
                "EDEN_DATABASE_PATH": str(Path(temporary) / "npc-social.sqlite3"),
                "EDEN_BUDGET_ENABLED": "false",
                "EDEN_JEV_INPUT_USD_PER_MILLION": str(diag.JEV_RATES["input"]),
                "EDEN_JEV_CACHED_INPUT_USD_PER_MILLION": str(diag.JEV_RATES["cached_input"]),
                "EDEN_JEV_OUTPUT_USD_PER_MILLION": str(diag.JEV_RATES["output"]),
            })
            os.environ.pop("JEV_API_KEY", None)

            from app.compat.legacy_runtime import (
                project_runtime_metadata_to_legacy_state,
                runtime_metadata_from_legacy_state,
            )
            from app.services import jev_client, jev_simulation
            from app.services.event_dispatcher import EventDispatcher
            from app.services.state_transition import StateTransitionService

            world, previous, accepted = fixture_snapshots()
            runtime = runtime_metadata_from_legacy_state(accepted)
            dispatcher = EventDispatcher(world, previous, accepted, accepted.turn_index)
            if dispatcher.claim(accepted) is None:
                raise AssertionError("SOCIAL_DISPATCH_NOT_DUE")

            adapter = SimpleNamespace(
                AsyncClient=lambda **kwargs: ProductionTimeoutGuardedClient(guard, **kwargs),
                Timeout=diag.real_httpx.Timeout,
            )
            jev_client.httpx = adapter
            logging.disable(logging.CRITICAL)
            stage = "real_jev_social_simulation"
            started = time.monotonic()
            proposal = asyncio.run(jev_simulation.propose_jev_social_simulation(
                world, previous, accepted, accepted.turn_index,
                runtime_metadata=runtime, dispatcher=dispatcher,
            ))
            report["latency_seconds"] = round(time.monotonic() - started, 3)
            if proposal is None:
                raise AssertionError("SOCIAL_PROPOSAL_MISSING")
            if runtime.total_calls != 1:
                raise AssertionError("SOCIAL_USAGE_CALL_NOT_RECORDED")
            social_entries = [
                row for row in runtime.usage_ledger
                if row.turn_index == accepted.turn_index
                and row.task_type == "social_simulation"
                and row.provider == "jev"
                and row.model == diag.JEV_MODEL
            ]
            if len(social_entries) != 1:
                raise AssertionError("SOCIAL_USAGE_LEDGER_MISSING")

            stage = "authoritative_state_acceptance"
            result, warnings = StateTransitionService.apply_social_proposal(
                world, accepted, proposal, previous_state=previous,
            )
            result = project_runtime_metadata_to_legacy_state(result, runtime)
            npc_decisions = [d for d in result.simulation_decisions
                             if d.evaluated_turn == accepted.turn_index
                             and d.entity_type == "npc" and d.entity_id == "worker"]
            faction_decisions = [d for d in result.simulation_decisions
                                 if d.evaluated_turn == accepted.turn_index
                                 and d.entity_type == "faction" and d.entity_id == "guild"]
            if not npc_decisions:
                raise AssertionError("NPC_DECISION_NOT_ACCEPTED")
            if not faction_decisions:
                raise AssertionError("FACTION_DECISION_NOT_ACCEPTED")
            if result.last_jev_evaluation_turn != accepted.turn_index:
                raise AssertionError("SOCIAL_EVALUATION_WATERMARK_NOT_ACCEPTED")
            persisted_usage = [u for u in result.model_usage
                               if u.turn_index == accepted.turn_index
                               and u.task_type == "social_simulation"]
            if len(persisted_usage) != 1:
                raise AssertionError("SOCIAL_USAGE_NOT_PROJECTED_TO_SAVE")

            report.update({
                "status": "PASS",
                "task_reason": "daily_boundary",
                "question_types": ["npc_intent", "faction_strategy"],
                "question_count": 2,
                "npc_decision_count": len(npc_decisions),
                "faction_decision_count": len(faction_decisions),
                "accepted_decisions": [
                    {"entity_type": d.entity_type, "entity_id": d.entity_id,
                     "decision_type": d.decision_type, "selected_option": d.selected_option,
                     "confidence": d.confidence}
                    for d in [*npc_decisions, *faction_decisions]
                ],
                "local_npc_action_count": len(proposal.npc_actions),
                "accepted_npc_action_events": len([
                    e for e in result.events if e.event_type == "npc_action"
                    and e.turn_index == accepted.turn_index
                ]),
                "usage_entry": {
                    "provider": social_entries[0].provider,
                    "model": social_entries[0].model,
                    "input_tokens": social_entries[0].input_tokens,
                    "output_tokens": social_entries[0].output_tokens,
                    "estimated_cost_usd": social_entries[0].estimated_cost_usd,
                },
                "estimated_total_cost_usd": round(sum(
                    float(row["estimated_cost_usd"] if row["estimated_cost_usd"] is not None
                          else row["preflight_upper_bound_usd"]) for row in guard.calls
                ), 8),
                "warnings_count": len(warnings) + len(proposal.warnings),
                "provider_calls": guard.calls,
                "accepted_state_turn": result.turn_index,
                "accepted_social_evaluation_turn": result.last_jev_evaluation_turn,
            })
            write_report(report)
            print("PASS: real JEV social call, NPC + faction decisions accepted, usage ledger recorded.")
            return 0
    except Exception as error:
        report.update(status="FAIL", failure_stage=stage,
                      error_type=type(error).__name__,
                      error_code=str(error)[:100] if isinstance(error, AssertionError) else "SANITIZED")
        report["provider_calls"] = guard.calls
        report["estimated_total_cost_usd"] = round(sum(
            float(row["estimated_cost_usd"] if row["estimated_cost_usd"] is not None
                  else row["preflight_upper_bound_usd"]) for row in guard.calls
        ), 8)
        write_report(report)
        print(f"FAIL: stage={stage} type={type(error).__name__}")
        return 1


if __name__ == "__main__":
    if "--self-check" in sys.argv:
        raise SystemExit(self_check())
    raise SystemExit(run())
