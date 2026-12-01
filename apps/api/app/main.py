import logging
import os
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit

from dotenv import load_dotenv, set_key

PROJECT_ROOT = Path(__file__).resolve().parents[3]
ENV_PATH = PROJECT_ROOT / ".env"
load_dotenv(dotenv_path=ENV_PATH)

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.middleware.cors import CORSMiddleware

from app.database import MAX_DATABASE_BACKUP_BYTES, create_database_backup, restore_database_backup
from app.schemas import (
    BudgetSettingsRequest,
    BudgetSettingsResponse,
    CacheMetrics,
    GameTurnRequest,
    JevSettingsRequest,
    JevSettingsResponse,
    JevTestResponse,
    ProviderSettingsRequest,
    ProviderSettingsResponse,
    ProviderTestResponse,
    GameTurnResponse,
    SessionCreateRequest,
    SessionCreateResponse,
    SessionDeleteResponse,
    SessionDetail,
    SessionListResponse,
    SessionTurnRequest,
    SessionTurnResponse,
    WorldCompileRequest,
    WorldCompileResponse,
)
from app.repositories.sources import retrieve_source_context
from app.repositories.sessions import (
    TurnRequestIdentityError,
    append_turn,
    check_turn_request,
    create_session,
    delete_session,
    get_session,
    list_sessions,
)
from app.services.story_director import direct_story_turn
from app.services.narrative_consistency import (
    AcceptedNarrativeContext,
    newly_accepted_event_ids,
    reconcile_story_turn,
)
from app.services.decision_router import (
    build_local_action_turn, finalize_local_action_turn, route_player_action,
)
from app.services.llm_client import OpenAICompatibleClient, cache_metrics_from_usage
from app.compat.legacy_runtime import project_runtime_metadata_to_legacy_state
from app.services.usage_tracking import append_model_usage, append_runtime_usage
from app.services.budget_manager import load_budget_config, prepare_budget_state, prepare_runtime_budget
from app.services.jev_client import JEV_ENDPOINT, JevClient
from app.services.social_transition import run_jev_social_simulation
from app.services.world_compiler import compile_world
from app.services.state_engine import create_initial_world_state
from app.services.state_transition import StateTransitionService
from app.services.scene_director import normalize_scene_plan

logger = logging.getLogger(__name__)

app = FastAPI(
    title="Project Eden API",
    description="Local world compiler, save system, and AI-directed story runtime for Project Eden.",
    version="0.3.0",
)

origins = [
    item.strip()
    for item in os.getenv("CORS_ORIGINS", "http://127.0.0.1:5173,http://localhost:5173").split(",")
    if item.strip()
]
app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_credentials=False,
    allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type", "Authorization"],
)


@app.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok", "service": "project-eden-api", "version": "0.3.0"}


@app.get("/api/system/backup")
def download_database_backup_endpoint() -> Response:
    try:
        payload = create_database_backup()
    except OSError:
        raise HTTPException(status_code=500, detail="创建本机存档备份失败。") from None

    timestamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    filename = f"project-eden-backup-{timestamp}.sqlite3"
    return Response(
        content=payload,
        media_type="application/vnd.sqlite3",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "Cache-Control": "no-store",
        },
    )


@app.post("/api/system/restore")
async def restore_database_backup_endpoint(request: Request) -> dict[str, int | bool]:
    content_length = request.headers.get("content-length", "")
    if content_length:
        try:
            if int(content_length) > MAX_DATABASE_BACKUP_BYTES:
                raise HTTPException(status_code=413, detail="备份文件超过 100 MB 限制。")
        except ValueError:
            raise HTTPException(status_code=400, detail="请求长度无效。") from None

    payload = bytearray()
    async for chunk in request.stream():
        payload.extend(chunk)
        if len(payload) > MAX_DATABASE_BACKUP_BYTES:
            raise HTTPException(status_code=413, detail="备份文件超过 100 MB 限制。")

    try:
        session_count = restore_database_backup(bytes(payload))
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from None
    except OSError:
        raise HTTPException(status_code=500, detail="替换本机存档数据库失败，原数据库未主动删除。") from None

    return {"restored": True, "session_count": session_count}




def current_provider_settings() -> ProviderSettingsResponse:
    client = OpenAICompatibleClient()
    return ProviderSettingsResponse(
        base_url=client.base_url,
        model=client.model,
        chat_completions_path=client.chat_path,
        api_key_configured=bool(client.api_key),
        configured=client.configured,
    )


@app.get("/api/settings/provider", response_model=ProviderSettingsResponse)
def get_provider_settings_endpoint() -> ProviderSettingsResponse:
    return current_provider_settings()


@app.put("/api/settings/provider", response_model=ProviderSettingsResponse)
def save_provider_settings_endpoint(
    request: ProviderSettingsRequest,
) -> ProviderSettingsResponse:
    base_url = request.base_url.strip().rstrip("/")
    if "\n" in base_url or "\r" in base_url:
        raise HTTPException(status_code=422, detail="Base URL 不能包含换行符。")
    parsed_url = urlsplit(base_url)
    if parsed_url.scheme not in {"http", "https"} or not parsed_url.netloc or parsed_url.query or parsed_url.fragment:
        raise HTTPException(
            status_code=422,
            detail="Base URL 必须是有效的 HTTP 或 HTTPS 地址。",
        )
    if parsed_url.username or parsed_url.password:
        raise HTTPException(
            status_code=422,
            detail="请不要把用户名或密码写入 Base URL。",
        )

    model = request.model.strip()
    if "\n" in model or "\r" in model:
        raise HTTPException(status_code=422, detail="模型 ID 不能包含换行符。")
    if not model:
        raise HTTPException(status_code=422, detail="请填写模型 ID。")

    chat_path = request.chat_completions_path.strip() or "/chat/completions"
    if "\n" in chat_path or "\r" in chat_path:
        raise HTTPException(status_code=422, detail="接口路径不能包含换行符。")
    parsed_path = urlsplit(chat_path)
    if (
        not chat_path.startswith("/")
        or parsed_path.scheme
        or parsed_path.netloc
        or parsed_path.query
        or parsed_path.fragment
    ):
        raise HTTPException(
            status_code=422,
            detail="接口路径必须是以 / 开头的相对路径，不能包含域名、查询参数或片段。",
        )

    api_key = request.api_key.get_secret_value().strip() if request.api_key else ""
    if len(api_key) > 1024:
        raise HTTPException(status_code=422, detail="API Key 长度超过限制。")
    if "\n" in api_key or "\r" in api_key:
        raise HTTPException(status_code=422, detail="API Key 不能包含换行符。")

    ENV_PATH.parent.mkdir(parents=True, exist_ok=True)
    set_key(str(ENV_PATH), "LLM_BASE_URL", base_url, quote_mode="always", encoding="utf-8")
    set_key(str(ENV_PATH), "LLM_MODEL", model, quote_mode="always", encoding="utf-8")
    set_key(
        str(ENV_PATH),
        "LLM_CHAT_COMPLETIONS_PATH",
        chat_path,
        quote_mode="always",
        encoding="utf-8",
    )
    os.environ["LLM_BASE_URL"] = base_url
    os.environ["LLM_MODEL"] = model
    os.environ["LLM_CHAT_COMPLETIONS_PATH"] = chat_path

    # An empty API key means "keep the key already stored on this machine".
    if api_key:
        set_key(str(ENV_PATH), "LLM_API_KEY", api_key, quote_mode="always", encoding="utf-8")
        os.environ["LLM_API_KEY"] = api_key

    try:
        if os.name != "nt":
            os.chmod(ENV_PATH, 0o600)
    except OSError:
        pass

    # The response intentionally contains only a boolean key status, never the key itself.
    return current_provider_settings()


@app.post("/api/settings/provider/test", response_model=ProviderTestResponse)
async def test_provider_connection_endpoint() -> ProviderTestResponse:
    client = OpenAICompatibleClient()
    if not client.configured:
        raise HTTPException(
            status_code=400,
            detail="模型配置尚未完整。请先填写 Base URL、模型 ID 和 API Key。",
        )

    try:
        result = await client.complete(
            [{"role": "user", "content": "请只回复：OK"}]
        )
    except Exception as error:
        error_type = type(error).__name__
        raise HTTPException(
            status_code=502,
            detail=f"连接失败（{error_type}）。请检查 Base URL、接口路径、模型 ID 和 API Key。",
        ) from None

    return ProviderTestResponse(
        ok=True,
        model=result.model,
        message="连接成功，模型已返回响应。",
        cache=cache_metrics_from_usage(result.usage),
    )


def current_budget_settings() -> BudgetSettingsResponse:
    config = load_budget_config()
    return BudgetSettingsResponse(
        enabled=config.enabled,
        session_budget_usd=float(config.session_budget_usd),
        max_primary_output_tokens=config.max_primary_output_tokens,
        story_reserve_ratio=float(config.story_reserve_ratio),
        primary={
            "input_usd_per_million": float(config.primary.input_usd_per_million) if config.primary.input_usd_per_million is not None else None,
            "cached_input_usd_per_million": float(config.primary.cached_input_usd_per_million) if config.primary.cached_input_usd_per_million is not None else None,
            "output_usd_per_million": float(config.primary.output_usd_per_million) if config.primary.output_usd_per_million is not None else None,
        },
        jev={
            "input_usd_per_million": float(config.jev.input_usd_per_million) if config.jev.input_usd_per_million is not None else None,
            "cached_input_usd_per_million": float(config.jev.cached_input_usd_per_million) if config.jev.cached_input_usd_per_million is not None else None,
            "output_usd_per_million": float(config.jev.output_usd_per_million) if config.jev.output_usd_per_million is not None else None,
        },
        primary_pricing_complete=config.primary.complete,
        jev_pricing_complete=config.jev.complete,
    )


@app.get("/api/settings/budget", response_model=BudgetSettingsResponse)
def get_budget_settings_endpoint() -> BudgetSettingsResponse:
    return current_budget_settings()


@app.put("/api/settings/budget", response_model=BudgetSettingsResponse)
def save_budget_settings_endpoint(request: BudgetSettingsRequest) -> BudgetSettingsResponse:
    if request.enabled and request.session_budget_usd <= 0:
        raise HTTPException(status_code=422, detail="启用预算保护时，单存档预算必须大于 0。")
    if request.enabled and (
        request.primary.input_usd_per_million is None
        or request.primary.output_usd_per_million is None
    ):
        raise HTTPException(
            status_code=422,
            detail="启用预算保护前，请填写主模型输入和输出单价；价格未知时不能安全执行预算限制。",
        )

    values: dict[str, str] = {
        "EDEN_BUDGET_ENABLED": "true" if request.enabled else "false",
        "EDEN_SESSION_BUDGET_USD": str(request.session_budget_usd),
        "EDEN_PRIMARY_MAX_OUTPUT_TOKENS": str(request.max_primary_output_tokens),
        "EDEN_STORY_RESERVE_RATIO": str(request.story_reserve_ratio),
    }
    for provider_name, pricing in (("PRIMARY", request.primary), ("JEV", request.jev)):
        values[f"EDEN_{provider_name}_INPUT_USD_PER_MILLION"] = (
            "" if pricing.input_usd_per_million is None else str(pricing.input_usd_per_million)
        )
        values[f"EDEN_{provider_name}_CACHED_INPUT_USD_PER_MILLION"] = (
            "" if pricing.cached_input_usd_per_million is None else str(pricing.cached_input_usd_per_million)
        )
        values[f"EDEN_{provider_name}_OUTPUT_USD_PER_MILLION"] = (
            "" if pricing.output_usd_per_million is None else str(pricing.output_usd_per_million)
        )

    ENV_PATH.parent.mkdir(parents=True, exist_ok=True)
    for key, value in values.items():
        set_key(str(ENV_PATH), key, value, quote_mode="always", encoding="utf-8")
        os.environ[key] = value
    try:
        if os.name != "nt":
            os.chmod(ENV_PATH, 0o600)
    except OSError:
        pass
    return current_budget_settings()


def current_jev_settings() -> JevSettingsResponse:
    client = JevClient()
    return JevSettingsResponse(
        enabled=client.enabled,
        model=client.model,
        api_key_configured=client.available,
        api_key_source=client.api_key_source,
        configured=client.configured,
        endpoint=JEV_ENDPOINT,
    )


@app.get("/api/settings/jev", response_model=JevSettingsResponse)
def get_jev_settings_endpoint() -> JevSettingsResponse:
    return current_jev_settings()


@app.put("/api/settings/jev", response_model=JevSettingsResponse)
def save_jev_settings_endpoint(request: JevSettingsRequest) -> JevSettingsResponse:
    api_key = request.api_key.get_secret_value().strip() if request.api_key else ""
    if len(api_key) > 1024 or "\n" in api_key or "\r" in api_key:
        raise HTTPException(status_code=422, detail="JEV API Key 无效或长度超过限制。")

    ENV_PATH.parent.mkdir(parents=True, exist_ok=True)
    enabled_value = "true" if request.enabled else "false"
    set_key(str(ENV_PATH), "JEV_ENABLED", enabled_value, quote_mode="always", encoding="utf-8")
    set_key(str(ENV_PATH), "JEV_MODEL", request.model, quote_mode="always", encoding="utf-8")
    os.environ["JEV_ENABLED"] = enabled_value
    os.environ["JEV_MODEL"] = request.model
    if api_key:
        set_key(str(ENV_PATH), "JEV_API_KEY", api_key, quote_mode="always", encoding="utf-8")
        os.environ["JEV_API_KEY"] = api_key

    try:
        if os.name != "nt":
            os.chmod(ENV_PATH, 0o600)
    except OSError:
        pass
    return current_jev_settings()


@app.post("/api/settings/jev/test", response_model=JevTestResponse)
async def test_jev_connection_endpoint() -> JevTestResponse:
    client = JevClient()
    if not client.available:
        raise HTTPException(
            status_code=400,
            detail=(
                "尚未配置 Command Code Provider API Key。若主模型 Base URL 为 "
                "https://api.commandcode.ai/provider/v1，可自动复用主模型密钥；"
                "否则请在 JEV API Key 中单独填写。"
            ),
        )
    try:
        result = await client.test_connection()
    except Exception as error:
        logger.warning("JEV connection test failed (%s)", type(error).__name__)
        raise HTTPException(
            status_code=502,
            detail=f"JEV 连接测试失败（{type(error).__name__}）。请检查 Command Code API Key 和套餐 API 权限。",
        ) from None

    usage_metrics = cache_metrics_from_usage(result.usage)
    return JevTestResponse(
        ok=True,
        model=result.model,
        message="JEV 连接成功，结构化概率判断已返回。",
        input_tokens=usage_metrics["input_tokens"],
        output_tokens=usage_metrics["output_tokens"],
    )


@app.post("/api/worlds/compile", response_model=WorldCompileResponse)
async def compile_world_endpoint(request: WorldCompileRequest) -> WorldCompileResponse:
    world, model, cache = await compile_world(request)
    return WorldCompileResponse(world=world, model=model, cache=cache)


@app.post("/api/game/turn", response_model=GameTurnResponse)
async def game_turn_endpoint(request: GameTurnRequest) -> GameTurnResponse:
    current_state = request.world_state
    if (
        current_state.turn_index == 0
        and not current_state.current_location_id
        and not current_state.explored_location_ids
        and not current_state.events
    ):
        current_state = create_initial_world_state(request.world)
    current_state = prepare_budget_state(current_state)
    request = request.model_copy(update={"world_state": current_state})
    turn, delta, model, cache = await direct_story_turn(request)
    turn_index = current_state.turn_index + 1
    outcome = StateTransitionService.apply_with_outcome(
        request.world,
        current_state,
        delta,
        turn_index,
    )
    if outcome.status == "rejected":
        raise HTTPException(status_code=409, detail="当前状态无法通过回合校验，本回合未提交。")
    next_state, warnings = outcome.state, list(outcome.warnings)
    accepted_proposal_event_ids = newly_accepted_event_ids(current_state, next_state)
    if model not in {"local-fallback", "budget-fallback"}:
        append_model_usage(
            next_state,
            turn_index=turn_index,
            provider="primary",
            task_type="story_turn",
            model=model,
            usage=cache.model_dump(),
            estimated_cost_usd=cache.estimated_cost_usd,
        )
    if cache.budget_blocked:
        warnings.append("本存档预算不足，已跳过主模型调用并使用本地剧情回退。")
        jev_warnings = ["主剧情预算保护已触发，本轮同时暂停后台 JEV 社会模拟。"]
    else:
        next_state, jev_warnings = await run_jev_social_simulation(
            request.world, current_state, next_state, turn_index
        )
    if next_state.turn_index != turn_index:
        raise HTTPException(status_code=409, detail="回合状态编号不一致，本回合未提交。")
    warnings.extend(jev_warnings)
    turn = reconcile_story_turn(
        turn,
        AcceptedNarrativeContext(
            world=request.world,
            current_state=current_state,
            proposed_delta=delta,
            accepted_state=next_state,
            accepted_proposal_event_ids=accepted_proposal_event_ids,
            proposal_receipts=outcome.receipts,
        ),
    )
    turn = normalize_scene_plan(request.world, next_state, turn)
    return GameTurnResponse(
        turn=turn,
        world_state=next_state,
        state_warnings=warnings,
        model=model,
        cache=cache,
    )


@app.post("/api/sessions", response_model=SessionCreateResponse)
def create_session_endpoint(request: SessionCreateRequest) -> SessionCreateResponse:
    created = create_session(
        request.world,
        request.opening_turn,
        request.title,
        request.source_text,
        request.source_name,
    )
    return SessionCreateResponse(**created)


@app.get("/api/sessions", response_model=SessionListResponse)
def list_sessions_endpoint() -> SessionListResponse:
    return SessionListResponse(sessions=list_sessions())


@app.get("/api/sessions/{session_id}", response_model=SessionDetail)
def get_session_endpoint(session_id: str) -> SessionDetail:
    session = _load_session_or_conflict(session_id)
    if session is None:
        raise HTTPException(status_code=404, detail="存档不存在或已被删除。")
    return SessionDetail(**session)


def _load_session_or_conflict(session_id: str):
    try:
        return get_session(session_id)
    except ValueError:
        raise HTTPException(
            status_code=409, detail={"code": "invalid_save_snapshot",
                                     "message": "存档数据损坏或版本不兼容，未修改存档。"},
        ) from None


def _turn_identity_http_error(error: TurnRequestIdentityError) -> HTTPException:
    duplicate = error.code == "request_already_committed"
    return HTTPException(
        status_code=409,
        detail={
            "code": error.code,
            "message": (
                "此请求已提交，请重新载入当前存档。"
                if duplicate
                else "请求 ID 已被不同的行动使用，请勿复用。"
            ),
            "turn_index": error.turn_index,
            "reload_required": duplicate,
        },
    )


@app.post("/api/sessions/{session_id}/turns", response_model=SessionTurnResponse)
async def create_session_turn_endpoint(
    session_id: str,
    request: SessionTurnRequest,
) -> SessionTurnResponse:
    session = _load_session_or_conflict(session_id)
    if session is None:
        raise HTTPException(status_code=404, detail="存档不存在或已被删除。")
    if request.request_id is not None:
        try:
            if not check_turn_request(
                session_id, request.request_id, request.player_action,
                expected_database_generation=session["database_generation"],
            ):
                raise HTTPException(
                    status_code=409,
                    detail="存档已在其他操作中更新，请重新载入后继续。",
                )
        except TurnRequestIdentityError as error:
            raise _turn_identity_http_error(error) from None
    if session["world_state"].turn_index != session["turn_count"]:
        raise HTTPException(status_code=409, detail="存档回合编号不一致，本回合未提交。")

    current_location = next(
        (
            location.name
            for location in session["world"].world_bible.locations
            if location.id == session["world_state"].current_location_id
        ),
        "",
    )
    retrieval_query = " ".join(
        [
            request.player_action,
            session["current_turn"].speaker_name,
            session["current_turn"].chapter,
            current_location,
            session["current_turn"].narration,
            session["current_turn"].dialogue,
            *session["history"][-2:],
        ]
    )[-1_200:]
    source_context = retrieve_source_context(session_id, retrieval_query)
    runtime = prepare_runtime_budget(
        session["runtime_metadata"], session["world_state"].turn_index
    )
    current_state = project_runtime_metadata_to_legacy_state(session["world_state"], runtime)
    turn_index = session["turn_count"] + 1
    game_request = GameTurnRequest(
        world=session["world"],
        world_state=current_state,
        source_context=source_context,
        history=session["history"],
        player_action=request.player_action,
    )
    route = await route_player_action(game_request, runtime_metadata=runtime)
    if route.usage is not None or route.estimated_cost_usd is not None:
        append_runtime_usage(
            runtime,
            turn_index=turn_index,
            provider="jev",
            task_type="action_routing",
            model=route.model,
            usage=route.usage,
            estimated_cost_usd=route.estimated_cost_usd,
        )
    current_state = project_runtime_metadata_to_legacy_state(current_state, runtime)
    game_request.world_state = current_state
    if route.mode == "local":
        turn, delta = build_local_action_turn(game_request, route)
        model = f"{route.model} + local-rule-engine"
        cache = CacheMetrics()
    else:
        turn, delta, model, cache = await direct_story_turn(game_request, runtime_metadata=runtime)
    outcome = StateTransitionService.apply_with_outcome(
        session["world"],
        current_state,
        delta,
        turn_index,
    )
    if outcome.status == "rejected":
        raise HTTPException(status_code=409, detail="当前状态无法通过回合校验，本回合未提交。")
    next_state, warnings = outcome.state, list(outcome.warnings)
    accepted_proposal_event_ids = newly_accepted_event_ids(current_state, next_state)
    if route.mode != "local" and route.reason == "jev_unavailable":
        warnings.append("JEV 决策路由不可用，已交由主叙事模型处理本回合。")
    elif route.mode != "local" and route.reason == "budget_skipped_jev":
        warnings.append("预算保护已跳过 JEV 行动路由，继续检查主叙事模型预算。")
    if route.mode != "local" and model not in {"local-fallback", "budget-fallback"}:
        append_runtime_usage(
            runtime,
            turn_index=turn_index,
            provider="primary",
            task_type="story_turn",
            model=model,
            usage=cache.model_dump(),
            estimated_cost_usd=cache.estimated_cost_usd,
        )
    next_state = project_runtime_metadata_to_legacy_state(next_state, runtime)
    if cache.budget_blocked:
        warnings.append("本存档预算不足，已跳过主模型调用并使用本地剧情回退。")
        jev_warnings = ["主剧情预算保护已触发，本轮同时暂停后台 JEV 社会模拟。"]
    else:
        next_state, jev_warnings = await run_jev_social_simulation(
            session["world"], current_state, next_state, turn_index,
            runtime_metadata=runtime,
        )
    # Rule/narrative state cannot replace the independent runtime ledger.
    next_state = project_runtime_metadata_to_legacy_state(next_state, runtime)
    if next_state.turn_index != turn_index:
        raise HTTPException(status_code=409, detail="回合状态编号不一致，本回合未提交。")
    warnings.extend(jev_warnings)
    narrative_context = AcceptedNarrativeContext(
        world=session["world"],
        current_state=current_state,
        proposed_delta=delta,
        accepted_state=next_state,
        accepted_proposal_event_ids=accepted_proposal_event_ids,
        proposal_receipts=outcome.receipts,
    )
    if route.mode == "local":
        turn = finalize_local_action_turn(turn, route, narrative_context)
    turn = reconcile_story_turn(turn, narrative_context)
    turn = normalize_scene_plan(session["world"], next_state, turn)
    next_history = [*session["history"], request.player_action]
    try:
        turn_index = append_turn(
            session_id=session_id,
            player_action=request.player_action,
            turn=turn,
            history=next_history,
            world_state=next_state,
            expected_turn_count=session["turn_count"],
            request_id=request.request_id,
            runtime_metadata=runtime,
            expected_database_generation=session["database_generation"],
            expected_runtime_metadata=session["runtime_metadata"],
        )
    except TurnRequestIdentityError as error:
        raise _turn_identity_http_error(error) from None
    except ValueError:
        raise HTTPException(
            status_code=409, detail={"code": "invalid_save_snapshot",
                                     "message": "存档运行时数据冲突或损坏，本回合未提交。"},
        ) from None
    if turn_index is None:
        raise HTTPException(
            status_code=409,
            detail="存档已在其他操作中更新，请重新载入后继续。",
        )

    return SessionTurnResponse(
        turn=turn,
        world_state=next_state,
        state_warnings=warnings,
        model=model,
        cache=cache,
        session_id=session_id,
        turn_index=turn_index,
    )


@app.delete("/api/sessions/{session_id}", response_model=SessionDeleteResponse)
def delete_session_endpoint(session_id: str) -> SessionDeleteResponse:
    return SessionDeleteResponse(deleted=delete_session(session_id))
