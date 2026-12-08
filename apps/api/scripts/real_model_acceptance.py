from __future__ import annotations

import asyncio
import json
import math
import os
import sys
import tempfile
import time
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace
from typing import Any

API_ROOT = Path(__file__).resolve().parents[1]
if str(API_ROOT) not in sys.path:
    sys.path.insert(0, str(API_ROOT))

import httpx as real_httpx
from fastapi.testclient import TestClient

BASE_URL = "https://api.commandcode.ai/provider/v1"
CHAT_ENDPOINT = BASE_URL + "/chat/completions"
JEV_ENDPOINT = BASE_URL + "/systemone"
PRIMARY_MODEL = "deepseek/deepseek-v4.1-flash"
JEV_MODEL = "typesafe/jev-1.14.0"
ALLOWED_JEV_MODELS = {JEV_MODEL, "typesafe/jev"}

# Conservative peak-rate preflight ceiling. Actual costs use provider usage when present.
PRIMARY_RATES = {"input": 0.30, "cached_input": 0.006, "output": 1.20}
JEV_RATES = {"input": 0.042, "cached_input": 0.0, "output": 0.0}
MAX_PROVIDER_CALLS = 8
MAX_ESTIMATED_RUN_COST_USD = 0.10
MAX_PRIMARY_OUTPUT_TOKENS = 8192
DEFAULT_PRIMARY_THINKING_OUTPUT_TOKENS = 65536


def estimate_tokens(value: str) -> int:
    cjk = 0
    other = 0
    for char in value:
        code = ord(char)
        if (
            0x3400 <= code <= 0x9FFF
            or 0xF900 <= code <= 0xFAFF
            or 0x3040 <= code <= 0x30FF
            or 0xAC00 <= code <= 0xD7AF
        ):
            cjk += 1
        elif not char.isspace():
            other += 1
    return cjk + math.ceil(other / 4)


def safe_int(*values: Any) -> int:
    for value in values:
        if value is None:
            continue
        try:
            number = int(value)
        except (TypeError, ValueError, OverflowError):
            continue
        if number >= 0:
            return number
    return 0


def usage_counts(usage: object) -> tuple[int, int, int, bool]:
    if not isinstance(usage, dict):
        return 0, 0, 0, False
    input_tokens = safe_int(
        usage.get("prompt_tokens"), usage.get("input_tokens"), usage.get("input_token_count")
    )
    output_tokens = safe_int(
        usage.get("completion_tokens"), usage.get("output_tokens"), usage.get("output_token_count")
    )
    details = usage.get("prompt_tokens_details") or usage.get("input_tokens_details") or {}
    if not isinstance(details, dict):
        details = {}
    cached = safe_int(
        details.get("cached_tokens"),
        details.get("cache_read_input_tokens"),
        usage.get("cached_input_tokens"),
        usage.get("prompt_cache_hit_tokens"),
        usage.get("cache_read_input_tokens"),
    )
    cached = min(cached, input_tokens) if input_tokens else 0
    reported = any(
        key in usage
        for key in (
            "prompt_tokens", "input_tokens", "input_token_count",
            "completion_tokens", "output_tokens", "output_token_count",
            "total_tokens", "total_token_count",
        )
    )
    return input_tokens, output_tokens, cached, reported


class ProviderCallGuard:
    """Allow only the two approved Command Code routes, with a hard test cap."""

    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []
        self.reserved_cost_usd = 0.0

    def before(self, url: str, raw_body: object) -> tuple[dict[str, Any], dict[str, Any]]:
        if len(self.calls) >= MAX_PROVIDER_CALLS:
            raise RuntimeError("REAL_TEST_CALL_LIMIT_REACHED")
        if not isinstance(raw_body, dict):
            raise RuntimeError("REAL_TEST_INVALID_REQUEST_BODY")

        body = deepcopy(raw_body)
        model = str(body.get("model") or "")
        if url.rstrip("/") == CHAT_ENDPOINT:
            if model != PRIMARY_MODEL:
                raise RuntimeError("REAL_TEST_MODEL_ALLOWLIST_VIOLATION")
            input_text = json.dumps(body.get("messages", []), ensure_ascii=False, separators=(",", ":"))
            input_estimate = estimate_tokens(input_text)
            if body.get("max_tokens") is not None:
                requested_max = safe_int(body.get("max_tokens")) or MAX_PRIMARY_OUTPUT_TOKENS
                body["max_tokens"] = min(MAX_PRIMARY_OUTPUT_TOKENS, max(1, requested_max))
                effective_output_reserve = body["max_tokens"]
            elif "请只回复：OK" in input_text:
                # Keep the standalone connectivity probe cheap; world compilation
                # itself retains the provider's real default output budget.
                body["max_tokens"] = 32
                effective_output_reserve = 32
            else:
                # Production World Compiler omits max_tokens. DeepSeek V4.1 Flash
                # defaults to 64K in thinking mode; reserve that full ceiling
                # without changing the actual provider request body.
                effective_output_reserve = DEFAULT_PRIMARY_THINKING_OUTPUT_TOKENS
            reserve = (
                input_estimate * PRIMARY_RATES["input"]
                + effective_output_reserve * PRIMARY_RATES["output"]
            ) / 1_000_000
            provider = "deepseek"
            endpoint = "chat/completions"
            rates = PRIMARY_RATES
        elif url.rstrip("/") == JEV_ENDPOINT:
            if model not in ALLOWED_JEV_MODELS or model != JEV_MODEL:
                raise RuntimeError("REAL_TEST_MODEL_ALLOWLIST_VIOLATION")
            input_text = json.dumps(
                {"state": body.get("state"), "questions": body.get("questions")},
                ensure_ascii=False,
                separators=(",", ":"),
            )
            input_estimate = estimate_tokens(input_text)
            effective_output_reserve = 0
            reserve = input_estimate * JEV_RATES["input"] / 1_000_000
            provider = "jev"
            endpoint = "systemone"
            rates = JEV_RATES
        else:
            raise RuntimeError("REAL_TEST_ENDPOINT_ALLOWLIST_VIOLATION")

        if self.reserved_cost_usd + reserve > MAX_ESTIMATED_RUN_COST_USD:
            raise RuntimeError("REAL_TEST_ESTIMATED_COST_CAP_REACHED")
        self.reserved_cost_usd += reserve

        record = {
            "provider": provider,
            "endpoint": endpoint,
            "configured_model": model,
            "reported_model": None,
            "status_code": None,
            "latency_ms": None,
            "input_tokens": 0,
            "output_tokens": 0,
            "cached_input_tokens": 0,
            "usage_reported": False,
            "estimated_cost_usd": None,
            "cost_source": "preflight_estimate",
            "preflight_upper_bound_usd": round(reserve, 8),
            "reserved_output_tokens": effective_output_reserve,
            "request_max_tokens": body.get("max_tokens"),
            "error_type": None,
            "response_shape": None,
        }
        self.calls.append(record)
        return body, record

    def after(self, record: dict[str, Any], response: httpx.Response, elapsed_ms: float) -> None:
        record["status_code"] = response.status_code
        record["latency_ms"] = round(elapsed_ms, 1)
        if not response.is_success:
            record["error_type"] = "HTTP_ERROR"
            record["estimated_cost_usd"] = record["preflight_upper_bound_usd"]
            return
        try:
            payload = response.json()
        except Exception as error:
            record["error_type"] = type(error).__name__
            record["estimated_cost_usd"] = record["preflight_upper_bound_usd"]
            return

        if isinstance(payload, dict):
            record["reported_model"] = str(payload.get("model") or "")[:120] or None
            usage = payload.get("usage")
            choices = payload.get("choices")
            first_choice = choices[0] if isinstance(choices, list) and choices else None
            message = first_choice.get("message") if isinstance(first_choice, dict) else None
            content_value = message.get("content") if isinstance(message, dict) else None
            record["response_shape"] = {
                "top_level_keys": sorted(str(key) for key in payload.keys())[:20],
                "choices_type": type(choices).__name__,
                "choices_count": len(choices) if isinstance(choices, list) else None,
                "first_choice_keys": sorted(str(key) for key in first_choice.keys())[:20]
                if isinstance(first_choice, dict) else [],
                "finish_reason": str(first_choice.get("finish_reason") or "")[:40]
                if isinstance(first_choice, dict) else None,
                "message_keys": sorted(str(key) for key in message.keys())[:20]
                if isinstance(message, dict) else [],
                "content_type": type(content_value).__name__,
                "content_characters": len(content_value) if isinstance(content_value, str) else None,
                "has_reasoning_content": bool(message.get("reasoning_content"))
                if isinstance(message, dict) else False,
            }
        else:
            usage = None
            record["response_shape"] = {"top_level_type": type(payload).__name__}

        input_tokens, output_tokens, cached_tokens, reported = usage_counts(usage)
        record["input_tokens"] = input_tokens
        record["output_tokens"] = output_tokens
        record["cached_input_tokens"] = cached_tokens
        record["usage_reported"] = reported

        rates = PRIMARY_RATES if record["provider"] == "deepseek" else JEV_RATES
        if reported:
            ordinary = max(0, input_tokens - cached_tokens)
            cost = (
                ordinary * rates["input"]
                + cached_tokens * rates["cached_input"]
                + output_tokens * rates["output"]
            ) / 1_000_000
            record["estimated_cost_usd"] = round(cost, 8)
            record["cost_source"] = "provider_usage_at_published_rates"
        else:
            record["estimated_cost_usd"] = record["preflight_upper_bound_usd"]
            record["cost_source"] = "preflight_upper_bound"

    def transport_failed(self, record: dict[str, Any], error: Exception, elapsed_ms: float) -> None:
        record["latency_ms"] = round(elapsed_ms, 1)
        record["error_type"] = type(error).__name__
        record["estimated_cost_usd"] = record["preflight_upper_bound_usd"]


class GuardedAsyncClient:
    def __init__(self, guard: ProviderCallGuard, **kwargs: Any) -> None:
        self._guard = guard
        # The product client defaults to 60 seconds. The diagnostic temporarily
        # allows up to 180 seconds to separate provider capability from that
        # production timeout; latency remains visible in the sanitized report.
        kwargs["timeout"] = real_httpx.Timeout(180.0)
        self._inner = real_httpx.AsyncClient(**kwargs)

    async def __aenter__(self):
        await self._inner.__aenter__()
        return self

    async def __aexit__(self, exc_type, exc, traceback):
        return await self._inner.__aexit__(exc_type, exc, traceback)

    async def post(self, url: str, *, headers=None, json=None, **kwargs):
        body, record = self._guard.before(url, json)
        started = time.perf_counter()
        try:
            response = await self._inner.post(url, headers=headers, json=body, **kwargs)
        except Exception as error:
            self._guard.transport_failed(record, error, (time.perf_counter() - started) * 1000)
            raise
        self._guard.after(record, response, (time.perf_counter() - started) * 1000)
        return response


def is_primary_model(value: object) -> bool:
    model = str(value or "").lower()
    return "deepseek" in model and "v4.1" in model


def is_jev_model(value: object) -> bool:
    return str(value or "").lower() in ALLOWED_JEV_MODELS


def write_report(report: dict[str, Any]) -> None:
    calls = report.get("calls", [])
    total_cost = round(sum(float(item.get("estimated_cost_usd") or 0) for item in calls), 8)
    report["cost_summary"] = {
        "estimated_total_usd": total_cost,
        "preflight_upper_bound_usd": round(
            sum(float(item.get("preflight_upper_bound_usd") or 0) for item in calls), 8
        ),
        "provider_calls": len(calls),
        "usage_reported_calls": sum(bool(item.get("usage_reported")) for item in calls),
        "input_tokens": sum(int(item.get("input_tokens") or 0) for item in calls),
        "output_tokens": sum(int(item.get("output_tokens") or 0) for item in calls),
        "cached_input_tokens": sum(int(item.get("cached_input_tokens") or 0) for item in calls),
        "max_call_cap": MAX_PROVIDER_CALLS,
        "max_estimated_run_cost_usd": MAX_ESTIMATED_RUN_COST_USD,
    }
    report["status"] = (
        "PASS" if report.get("tests") and all(item["status"] == "PASS" for item in report["tests"])
        else "FAIL"
    )

    path = Path(os.getenv("EDEN_REAL_TEST_REPORT_PATH", "real-model-report.json"))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    summary_path = os.getenv("GITHUB_STEP_SUMMARY", "").strip()
    if summary_path:
        lines = [
            "# Project Eden — real model diagnostic",
            "",
            f"**Result: {report['status']}**",
            "",
            "| Test | Result | Evidence |",
            "|---|---|---|",
        ]
        for item in report.get("tests", []):
            lines.append(
                f"| {item['name']} | {item['status']} | {item.get('detail', item.get('error_type', ''))} |"
            )
        cost = report["cost_summary"]
        lines.extend([
            "",
            "## Cost / usage",
            "",
            f"- Estimated total: **USD {cost['estimated_total_usd']:.8f}**",
            f"- Conservative preflight ceiling used: **USD {cost['preflight_upper_bound_usd']:.8f}**",
            f"- Provider calls: {cost['provider_calls']} / {cost['max_call_cap']}",
            f"- Calls with provider usage: {cost['usage_reported_calls']}",
            f"- Tokens (input/output/cache): {cost['input_tokens']} / {cost['output_tokens']} / {cost['cached_input_tokens']}",
            "",
            "This is a usage-based estimate at published Command Code rates, not the final invoice. Reconcile it against Command Code Studio's Usage timeline.",
            "",
            "No prompts, completions, API keys, or save data are included in this report.",
        ])
        Path(summary_path).write_text("\n".join(lines) + "\n", encoding="utf-8")


def add_test(report: dict[str, Any], name: str, detail: str) -> None:
    report.setdefault("tests", []).append({"name": name, "status": "PASS", "detail": detail})


def fail_test(report: dict[str, Any], name: str, error: Exception) -> None:
    report.setdefault("tests", []).append({
        "name": name,
        "status": "FAIL",
        "error_type": type(error).__name__,
        "detail": str(error)[:160] if isinstance(error, (AssertionError, ValueError)) else "See sanitized call record",
    })


def require_200(response, label: str) -> dict[str, Any]:
    if response.status_code != 200:
        raise AssertionError(f"{label}_HTTP_{response.status_code}")
    payload = response.json()
    if not isinstance(payload, dict):
        raise AssertionError(f"{label}_INVALID_JSON")
    return payload


def build_jev_consumer_fixture():
    from app.schemas import (
        CharacterProfile,
        FactionStateRecord,
        GameTurnRequest,
        WorldBible,
        WorldDefinition,
        WorldEventRecord,
        WorldFaction,
        WorldState,
    )

    world = WorldDefinition(
        id="real-model-jev-world",
        title="港口商会联调世界",
        tagline="用于真实 JEV 决策链路验证。",
        premise="港口商会面临连续运输阻碍，需要成员根据已知信息作出判断。",
        setting="虚构现代港口城市。",
        protagonist_name="主角",
        protagonist_role="商会新人",
        opening_narration="商会刚收到一份运输受阻的报告。",
        opening_line="我们先从最简单的事情开始。",
        world_bible=WorldBible(
            genre="现代经营",
            era="当代",
            tone="写实",
            factions=[
                WorldFaction(
                    id="guild",
                    name="港口商会",
                    goal="保障货物运输、库存和商会长期稳定。",
                    leader="米拉",
                    methods="调整分工、协调运输、管理库存。",
                    resources=["资金"],
                )
            ],
            characters=[
                CharacterProfile(
                    id="hero",
                    name="主角",
                    role="商会新人",
                    simulation_tier="core",
                ),
                CharacterProfile(
                    id="mira",
                    name="米拉",
                    role="商会管理者",
                    motivation="维持商会稳定，避免库存和成员利益受损。",
                    personality=["谨慎", "务实"],
                    faction_ids=["guild"],
                    simulation_tier="supporting",
                ),
            ],
            mechanics={
                "version": 1,
                "attributes": {
                    "energy": {
                        "label": "精力",
                        "kind": "integer",
                        "default": 50,
                        "minimum": 0,
                        "maximum": 100,
                    },
                    "skill": {
                        "label": "熟练度",
                        "kind": "integer",
                        "default": 10,
                        "minimum": 0,
                        "maximum": 100,
                    },
                },
                "actions": {
                    "practice": {
                        "label": "练习",
                        "requires_target": False,
                        "distinct_target": True,
                        "same_location": False,
                        "conditions": [],
                        "costs": [
                            {"role": "actor", "attribute": "energy", "op": "add", "value": -1}
                        ],
                        "success_effects": [
                            {"role": "actor", "attribute": "skill", "op": "add", "value": 1}
                        ],
                        "failure_effects": [],
                        "success_percent": 50,
                        "minutes": 15,
                    }
                },
            },
        ),
    )

    state = WorldState(
        schema_version=14,
        turn_index=3,
        world_time="第 1 天 23:50",
        day_index=1,
        minute_of_day=1430,
        events=[
            WorldEventRecord(
                id="market-disruption",
                turn_index=2,
                day_index=1,
                minute_of_day=1100,
                world_time="第 1 天 18:20",
                summary="港口货物运输再次受阻，库存即将耗尽，成员要求调整仓储与运输分工。",
                known_by_character_ids=["mira"],
                importance=4,
            )
        ],
        faction_states=[
            FactionStateRecord(
                faction_id="guild",
                member_character_ids=["mira"],
                influence=55,
                cohesion=62,
                resource_levels={"资金": 48},
                last_updated_turn=0,
            )
        ],
        entity_attributes={"character:hero": {"energy": 50, "skill": 10}},
    )
    return world, state, GameTurnRequest(
        world=world,
        world_state=state,
        player_action="我想练习",
    )



def self_check() -> int:
    """Validate imports, schemas, routing fixtures and consumers without network calls."""
    try:
        with tempfile.TemporaryDirectory(prefix="eden-real-model-self-check-") as temporary:
            os.environ["LLM_BASE_URL"] = BASE_URL
            os.environ["LLM_API_KEY"] = "self-check-only-not-a-real-key"
            os.environ["LLM_MODEL"] = PRIMARY_MODEL
            os.environ["LLM_CHAT_COMPLETIONS_PATH"] = "/chat/completions"
            os.environ["JEV_ENABLED"] = "true"
            os.environ["JEV_MODEL"] = JEV_MODEL
            os.environ.pop("JEV_API_KEY", None)
            os.environ["EDEN_DATABASE_PATH"] = str(Path(temporary) / "self-check.sqlite3")
            os.environ["EDEN_BUDGET_ENABLED"] = "true"
            os.environ["EDEN_SESSION_BUDGET_USD"] = "0.10"
            os.environ["EDEN_PRIMARY_INPUT_USD_PER_MILLION"] = str(PRIMARY_RATES["input"])
            os.environ["EDEN_PRIMARY_CACHED_INPUT_USD_PER_MILLION"] = str(PRIMARY_RATES["cached_input"])
            os.environ["EDEN_PRIMARY_OUTPUT_USD_PER_MILLION"] = str(PRIMARY_RATES["output"])
            os.environ["EDEN_JEV_INPUT_USD_PER_MILLION"] = str(JEV_RATES["input"])
            os.environ["EDEN_JEV_CACHED_INPUT_USD_PER_MILLION"] = str(JEV_RATES["cached_input"])
            os.environ["EDEN_JEV_OUTPUT_USD_PER_MILLION"] = str(JEV_RATES["output"])

            from fastapi.testclient import TestClient
            from app.main import app
            from app.services.decision_router import route_player_action
            from app.services.jev_client import JevClient
            from app.services.jev_simulation import build_social_decision_batch
            from app.services.llm_client import OpenAICompatibleClient
            from app.services.task_routing import classify_player_task
            from app.services.world_profile import resolve_world_profile

            world, state, request = build_jev_consumer_fixture()
            profile = resolve_world_profile(world.world_bible)
            if profile.rule_package is None or "practice" not in profile.rule_package.actions:
                raise AssertionError("SELF_CHECK_RULE_PACKAGE_INVALID")
            eligibility = classify_player_task(request)
            if eligibility.route != "jev" or eligibility.category != "structured_intent":
                raise AssertionError("SELF_CHECK_PLAYER_ROUTE_NOT_JEV")

            payload, questions, metadata = build_social_decision_batch(world, state)
            if not questions or list(questions) != list(metadata):
                raise AssertionError("SELF_CHECK_SOCIAL_BATCH_INVALID")
            if "faction_guild" not in questions or "npc_mira" not in questions:
                raise AssertionError("SELF_CHECK_FACTION_OR_NPC_QUESTION_MISSING")

            primary = OpenAICompatibleClient()
            jev = JevClient()
            if not primary.configured or primary.model != PRIMARY_MODEL:
                raise AssertionError("SELF_CHECK_PRIMARY_CLIENT_CONFIGURATION_INVALID")
            if not jev.configured or jev.model != JEV_MODEL or jev.api_key_source != "shared_command_code":
                raise AssertionError("SELF_CHECK_JEV_CLIENT_CONFIGURATION_INVALID")

            with TestClient(app, raise_server_exceptions=False) as client:
                health = client.get("/api/health")
                if health.status_code != 200:
                    raise AssertionError("SELF_CHECK_API_HEALTH_FAILED")

        print(
            "REAL_MODEL_SELF_CHECK_PASS: API imports, model allowlist, JEV player route, "
            "NPC/faction batch and isolated health check validated; no provider HTTP request made."
        )
        return 0
    except Exception as error:
        print(f"REAL_MODEL_SELF_CHECK_FAIL: {type(error).__name__}")
        return 1


def run() -> int:
    if "--self-check" in sys.argv:
        return self_check()
    jev_only = "--jev-only" in sys.argv
    api_key = os.getenv("LLM_API_KEY", "").strip()
    report: dict[str, Any] = {
        "baseline": "F9 accepted SHA 7f2d9e16974e300a97e53104d1b55ebca21b8b07",
        "configured_models": {"primary": PRIMARY_MODEL, "jev": JEV_MODEL},
        "provider_base_url": BASE_URL,
        "scope": "isolated JEV-only consumer diagnostic" if jev_only else "isolated one-off diagnostic; not formal F10 acceptance",
        "tests": [],
        "calls": [],
        "pricing_basis": {
            "deepseek_v4_1_flash_usd_per_1m": PRIMARY_RATES,
            "typesafe_jev_1_14_0_usd_per_1m": JEV_RATES,
            "deepseek_default_thinking_output_tokens": DEFAULT_PRIMARY_THINKING_OUTPUT_TOKENS,
            "product_primary_timeout_seconds": 60,
            "diagnostic_timeout_seconds": 180,
            "note": "DeepSeek uses conservative peak rates for the preflight cap; actual rates vary by peak/off-peak window. World Compiler omits max_tokens in production and therefore uses the provider default.",
        },
    }

    if not api_key:
        report["tests"].append({
            "name": "secret_preflight",
            "status": "FAIL",
            "error_type": "MissingSecret",
            "detail": "Add EDEN_TEST_API_KEY in repository Actions Secrets; no provider request was made.",
        })
        write_report(report)
        return 2

    if len(api_key) > 1024 or "\n" in api_key or "\r" in api_key:
        report["tests"].append({
            "name": "secret_preflight",
            "status": "FAIL",
            "error_type": "InvalidSecret",
            "detail": "Secret format rejected locally; no provider request was made.",
        })
        write_report(report)
        return 2

    guard = ProviderCallGuard()
    try:
        with tempfile.TemporaryDirectory(prefix="eden-real-model-") as temporary:
            os.environ["LLM_BASE_URL"] = BASE_URL
            os.environ["LLM_API_KEY"] = api_key
            os.environ["LLM_MODEL"] = PRIMARY_MODEL
            os.environ["LLM_CHAT_COMPLETIONS_PATH"] = "/chat/completions"
            os.environ["JEV_ENABLED"] = "true"
            os.environ["JEV_MODEL"] = JEV_MODEL
            os.environ.pop("JEV_API_KEY", None)
            os.environ["EDEN_DATABASE_PATH"] = str(Path(temporary) / "isolated.sqlite3")

            os.environ["EDEN_BUDGET_ENABLED"] = "true"
            os.environ["EDEN_SESSION_BUDGET_USD"] = "0.10"
            os.environ["EDEN_STORY_RESERVE_RATIO"] = "0.2"
            os.environ["EDEN_PRIMARY_MAX_OUTPUT_TOKENS"] = str(MAX_PRIMARY_OUTPUT_TOKENS)
            os.environ["EDEN_PRIMARY_INPUT_USD_PER_MILLION"] = str(PRIMARY_RATES["input"])
            os.environ["EDEN_PRIMARY_CACHED_INPUT_USD_PER_MILLION"] = str(PRIMARY_RATES["cached_input"])
            os.environ["EDEN_PRIMARY_OUTPUT_USD_PER_MILLION"] = str(PRIMARY_RATES["output"])
            os.environ["EDEN_JEV_INPUT_USD_PER_MILLION"] = str(JEV_RATES["input"])
            os.environ["EDEN_JEV_CACHED_INPUT_USD_PER_MILLION"] = str(JEV_RATES["cached_input"])
            os.environ["EDEN_JEV_OUTPUT_USD_PER_MILLION"] = str(JEV_RATES["output"])

            from app.services import jev_client as jev_client_module
            from app.services import llm_client as llm_client_module
            from app.domain.runtime import SessionRuntimeMetadata
            from app.main import app
            from app.schemas import WorldDefinition
            from app.services.budget_manager import prepare_runtime_budget
            from app.services.decision_router import route_player_action
            from app.services.social_transition import run_jev_social_simulation
            from app.services.state_engine import create_initial_world_state
            from app.services.story_director import direct_story_turn
            from app.services.turn_coordinator import coordinate_turn

            guarded_httpx = SimpleNamespace(
                AsyncClient=lambda **kwargs: GuardedAsyncClient(guard, **kwargs),
                Timeout=real_httpx.Timeout,
            )
            llm_client_module.httpx = guarded_httpx
            jev_client_module.httpx = guarded_httpx

            with TestClient(app, raise_server_exceptions=False) as client:
                if not jev_only:
                    # 1. Real DeepSeek provider connectivity.
                    try:
                        data = require_200(client.post("/api/settings/provider/test"), "DEEPSEEK_SMOKE")
                        if not data.get("ok") or not is_primary_model(data.get("model")):
                            raise AssertionError("DEEPSEEK_SMOKE_MODEL_OR_RESPONSE_INVALID")
                        if not data.get("cache", {}).get("usage_reported"):
                            raise AssertionError("DEEPSEEK_SMOKE_USAGE_MISSING")
                        add_test(report, "deepseek_provider_connectivity", "Real Chat Completions response and usage received.")
                    except Exception as error:
                        fail_test(report, "deepseek_provider_connectivity", error)
    
    
                # 2. Real TypeSafe JEV SystemOne connectivity.
                try:
                    data = require_200(client.post("/api/settings/jev/test"), "JEV_SMOKE")
                    if not data.get("ok") or not is_jev_model(data.get("model")):
                        raise AssertionError("JEV_SMOKE_MODEL_OR_RESPONSE_INVALID")
                    add_test(
                        report,
                        "jev_systemone_connectivity",
                        f"Typed decision response received; input_tokens={data.get('input_tokens', 0)}.",
                    )
                except Exception as error:
                    fail_test(report, "jev_systemone_connectivity", error)

                if not jev_only:
                    # 3. Actual World Compiler request and schema validation.
                    compiled_world = None
                    if any(item["name"] == "deepseek_provider_connectivity" and item["status"] == "PASS"
                           for item in report["tests"]):
                        try:
                            data = require_200(
                                client.post(
                                    "/api/worlds/compile",
                                    json={
                                        "prompt": (
                                            "创建一个简体中文、现代港口商会经营题材的精简可玩世界。"
                                            "玩家姓名必须是林澈；至少两名成年 NPC，其中包括商会管理者米拉和仓库主管周衡；"
                                            "至少一个商会组织和两个地点（港口仓库、商会办公室）；"
                                            "提供简短世界背景、开场旁白、引导对白和三个可执行的初始选择。"
                                            "实体 ID 必须唯一，内容精简，严格输出 Project Eden 世界结构所需字段。"
                                        ),
                                        "source_text": "",
                                        "source_name": "",
                                    },
                                ),
                                "WORLD_COMPILE",
                            )
                            if not is_primary_model(data.get("model")):
                                raise AssertionError("WORLD_COMPILE_USED_FALLBACK_OR_WRONG_MODEL")
                            compiled_world = WorldDefinition.model_validate(data["world"])
                            characters = compiled_world.world_bible.characters
                            if len(characters) < 2 or not compiled_world.world_bible.factions or not compiled_world.world_bible.locations:
                                raise AssertionError("WORLD_COMPILE_MISSING_REQUIRED_ENTITIES")
                            if not any(item.name == compiled_world.protagonist_name for item in characters):
                                raise AssertionError("WORLD_COMPILE_PROTAGONIST_NOT_BOUND")
                            if not data.get("cache", {}).get("usage_reported"):
                                raise AssertionError("WORLD_COMPILE_USAGE_MISSING")
                            add_test(
                                report,
                                "world_compiler_real_generation",
                                f"DeepSeek generated a typed world: {len(characters)} characters, "
                                f"{len(compiled_world.world_bible.factions)} factions, "
                                f"{len(compiled_world.world_bible.locations)} locations.",
                            )
                        except Exception as error:
                            fail_test(report, "world_compiler_real_generation", error)
                    else:
                        report["tests"].append({
                            "name": "world_compiler_real_generation",
                            "status": "SKIPPED",
                            "detail": "DeepSeek connectivity prerequisite failed.",
                        })
    
    
                if not jev_only:
                    # 4. Actual story turn through the public game API and StateTransitionService.
                    if compiled_world is not None:
                        try:
                            initial_state = create_initial_world_state(compiled_world)
                            call_start = len(guard.calls)
                            response = client.post(
                                "/api/game/turn",
                                json={
                                    "world": compiled_world.model_dump(mode="json"),
                                    "world_state": initial_state.model_dump(mode="json"),
                                    "history": [],
                                    "player_action": "我不想立即采取行动；先分析商会货运受阻的原因，并解释各方立场。",
                                },
                            )
                            data = require_200(response, "STORY_TURN")
                            if not is_primary_model(data.get("model")):
                                raise AssertionError("STORY_TURN_USED_FALLBACK_OR_WRONG_MODEL")
                            if not data.get("cache", {}).get("usage_reported"):
                                raise AssertionError("STORY_TURN_USAGE_MISSING")
                            if int(data.get("world_state", {}).get("turn_index", -1)) != initial_state.turn_index + 1:
                                raise AssertionError("STORY_TURN_NOT_ACCEPTED_BY_STATE_ENGINE")
                            turn = data.get("turn") or {}
                            if not turn.get("narration") or not turn.get("dialogue"):
                                raise AssertionError("STORY_TURN_TEXT_FIELDS_EMPTY")
                            story_calls = [
                                item for item in guard.calls[call_start:]
                                if item["provider"] == "deepseek" and item.get("status_code") == 200
                            ]
                            if not story_calls:
                                raise AssertionError("STORY_DIRECTOR_NOT_CALLED")
                            add_test(
                                report,
                                "story_director_and_state_acceptance",
                                f"Real DeepSeek story turn accepted; turn_index={data['world_state']['turn_index']}.",
                            )
                        except Exception as error:
                            fail_test(report, "story_director_and_state_acceptance", error)
                    else:
                        report["tests"].append({
                            "name": "story_director_and_state_acceptance",
                            "status": "SKIPPED",
                            "detail": "World Compiler prerequisite failed.",
                        })


            # 5–6. Actual JEV route -> local rule execution -> JEV NPC/faction batch.
            if any(item["name"] == "jev_systemone_connectivity" and item["status"] == "PASS"
                   for item in report["tests"]):
                try:
                    world, state, request = build_jev_consumer_fixture()
                    runtime = prepare_runtime_budget(SessionRuntimeMetadata(), state.turn_index)
                    call_start = len(guard.calls)

                    async def execute_real_turn():
                        return await coordinate_turn(
                            request,
                            direct_story=direct_story_turn,
                            run_social=run_jev_social_simulation,
                            route_player=route_player_action,
                            runtime_metadata=runtime,
                        )

                    candidate = asyncio.run(execute_real_turn())
                    route = candidate.route_decision
                    if route is None or route.mode != "local" or route.reason != "jev_confirmed_simple_action":
                        raise AssertionError(
                            "JEV_DID_NOT_CONFIRM_CLEAR_RULE_ACTION:"
                            + (str(route.reason) if route is not None else "NO_ROUTE")
                        )
                    if candidate.world_state.turn_index != state.turn_index + 1:
                        raise AssertionError("LOCAL_RULE_TURN_NOT_ACCEPTED")
                    if candidate.world_state.day_index != 2 or candidate.world_state.minute_of_day != 5:
                        raise AssertionError("LOCAL_RULE_TIME_ADVANCE_INVALID")
                    hero = candidate.world_state.entity_attributes.get("character:hero", {})
                    if hero.get("energy") != 49:
                        raise AssertionError("LOCAL_RULE_COST_NOT_SETTLED")
                    metadata = candidate.runtime_metadata
                    ledger_tasks = {entry.task_type for entry in metadata.usage_ledger}
                    if not {"action_routing", "social_simulation"}.issubset(ledger_tasks):
                        raise AssertionError("JEV_USAGE_LEDGER_MISSING_EXPECTED_TASKS")
                    if not candidate.world_state.simulation_decisions:
                        raise AssertionError("JEV_NPC_FACTION_DECISIONS_NOT_CONSUMED")
                    jev_calls = [
                        item for item in guard.calls[call_start:]
                        if item["provider"] == "jev" and item.get("status_code") == 200
                    ]
                    if len(jev_calls) < 2:
                        raise AssertionError("EXPECTED_JEV_ROUTE_AND_SOCIAL_BATCH_NOT_BOTH_CALLED")
                    add_test(
                        report,
                        "jev_player_action_routing_and_local_execution",
                        "JEV confirmed the clear action; local rule settled energy 50 to 49 and advanced time.",
                    )
                    add_test(
                        report,
                        "jev_npc_faction_simulation_consumption",
                        f"JEV social batch was consumed; {len(candidate.world_state.simulation_decisions)} "
                        f"typed decisions recorded, with usage ledger entries {sorted(ledger_tasks)}.",
                    )
                except Exception as error:
                    fail_test(report, "jev_player_action_routing_and_local_execution", error)
                    fail_test(report, "jev_npc_faction_simulation_consumption", error)
            else:
                report["tests"].append({
                    "name": "jev_player_action_routing_and_local_execution",
                    "status": "SKIPPED",
                    "detail": "JEV connectivity prerequisite failed.",
                })
                report["tests"].append({
                    "name": "jev_npc_faction_simulation_consumption",
                    "status": "SKIPPED",
                    "detail": "JEV connectivity prerequisite failed.",
                })

            report["calls"] = guard.calls
            report["preflight_reserved_cost_usd"] = round(guard.reserved_cost_usd, 8)
            report["secret_handling"] = "Secret read only from environment; never logged or written to files."
            report["database"] = "Temporary SQLite only; deleted when the job exits."
            report["provider_allowlist"] = [PRIMARY_MODEL, JEV_MODEL]
            write_report(report)
            return 0 if report["status"] == "PASS" else 1

    except Exception as error:
        report.setdefault("tests", []).append({
            "name": "harness_execution",
            "status": "FAIL",
            "error_type": type(error).__name__,
            "detail": "Harness stopped before completion; inspect sanitized call records.",
        })
        report["calls"] = guard.calls
        report["preflight_reserved_cost_usd"] = round(guard.reserved_cost_usd, 8)
        write_report(report)
        return 1


if __name__ == "__main__":
    raise SystemExit(run())
