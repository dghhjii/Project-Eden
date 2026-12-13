import logging
import os
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit

from dotenv import load_dotenv, set_key

PROJECT_ROOT = Path(__file__).resolve().parents[3]
ENV_PATH = PROJECT_ROOT / ".env"
load_dotenv(dotenv_path=ENV_PATH)

from fastapi import BackgroundTasks, Depends, FastAPI, HTTPException, Request, Response
from fastapi.middleware.cors import CORSMiddleware

from app.domain.source_provenance import SourceSpanMismatch
from app.services.rule_engine import ContestReviewRequired, has_directed_contest
from app.database import (MAX_DATABASE_BACKUP_BYTES, AuditStorageCapacityError, BackupExportCapacityError,
                          ContestAuditBackupIntegrityError, LegacyRecoveryBackupIntegrityError,
                          create_database_backup, restore_database_backup)
from app.schemas import (
    BudgetSettingsRequest,
    BudgetSettingsResponse,
    CacheMetrics,
    GameTurnRequest,
    ActionOptionsRequest, ActionOptionsResponse,
    JevSettingsRequest,
    JevSettingsResponse,
    JevTestResponse,
    ProviderSettingsRequest,
    ProviderSettingsResponse,
    ProviderTestResponse,
    GameTurnResponse,
    StoryTurn,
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
from app.repositories.appearances import (
    AppearanceConflict, PlayerPortraitEdit, read_appearance, edit_player_appearance,
    FullPortraitInitialization, initialize_full_appearance, read_player_image,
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
    session_view_revision,
)
from app.services.story_director import direct_story_turn
from app.services.semantic_repair import route_with_semantic_repair, runtime_semantics_enabled
from app.services.decision_router import (ActionRoute, route_player_action, is_recipe_planning_request,
                                          _explicit_recipe_request)
from app.services.ure_recipe_preview_usage import (
    saved_turn_lease, load_pending, check_preview_capacity, store_preview_usage,
    clear_committed, usage_summary,
)
from app.services.budget_manager import prepare_runtime_budget
from app.services.usage_tracking import append_runtime_usage
from app.services import legacy_recovery_review
from app.compat.legacy_runtime import (runtime_metadata_from_legacy_state,
                                      project_runtime_metadata_to_legacy_state)
from app.services.ure_dynamic_recipe import issue_recipe_offer, resolve_recipe_offer
from app.services.urc_institution import planning_request as institution_planning_request, planning_text as institution_planning_text, confirmed_proposal as confirmed_institution_proposal, issue_offer as issue_institution_offer, is_confirmation as is_institution_confirmation, resolve_offer as resolve_institution_offer
from app.services.turn_coordinator import TurnRejected, coordinate_turn
from app.services.model_attempts import (attempt_scope, bind_revision, mark_game_outcome,
                                         bind_account, account_balance, check_request_replay, recent_attempts)
from app.services.routing_telemetry import record, trace_turn
from app.services.llm_client import OpenAICompatibleClient, cache_metrics_from_usage
from app.services.budget_manager import load_budget_config
from app.services.jev_client import JEV_ENDPOINT, JevClient
from app.services.social_transition import run_jev_social_simulation
from app.services.world_compiler import compile_world
from app.services.world_review import (
    ReviewCompileRequest, ReviewEditRequest, ReviewConfirmRequest, ReviewVersionRequest,
    ReviewConflict, OrganizationReviewConflict, RequiredGameplayReviewConflict, review_workspace,
)
from app.services.state_engine import create_initial_world_state
from app.services.ure_initialization import InitializationReviewRequired, has_initialization_record
from app.services.ure_cohort_initialization import has_cohort_record
from app.services.structured_actions import action_option_groups, resolve_selection
from app.services import npl3_configuration, assistant, assistant_blueprint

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
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type", "Authorization"],
    expose_headers=["X-Eden-View-Revision"],
)


@app.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok", "service": "project-eden-api", "version": "0.3.0"}


@app.get("/api/system/backup")
def download_database_backup_endpoint() -> Response:
    try:
        payload = create_database_backup()
    except BackupExportCapacityError:
        raise HTTPException(status_code=409, detail="本机备份超过 100 MB 恢复上限，未生成文件。原存档未改动。请先另行保留原数据库，再清理不需要的存档后重试。") from None
    except AuditStorageCapacityError:
        raise HTTPException(status_code=409, detail="私有检定存档超过可恢复备份容量。") from None
    except ContestAuditBackupIntegrityError:
        raise HTTPException(status_code=409, detail="私有对抗证据无效，未生成可恢复备份。") from None
    except LegacyRecoveryBackupIntegrityError:
        raise HTTPException(status_code=409, detail="旧档升级凭证无效，未生成可恢复备份。") from None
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
        with attempt_scope("diagnostic", "primary-connection", purpose="connection_test"):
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
        with attempt_scope("diagnostic", "jev-connection", purpose="connection_test"):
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
    with attempt_scope("compile", "legacy-world", purpose="legacy_compile"):
        world, model, cache = await compile_world(request)
    return WorldCompileResponse(world=world, model=model, cache=cache)


# Historical WCS tasks remain readable and confirmed candidates reviewable.
# Only internal historical regression fixtures override this dependency.
def _legacy_construction_allowed():
    return False


@app.post("/api/worlds/blueprint")
def start_blueprint_endpoint(request: assistant_blueprint.Start):
    try:
        return review_workspace.start_blueprint(request)
    except ReviewConflict as error:
        raise HTTPException(status_code=409,detail=str(error)) from None


@app.post("/api/worlds/review/{draft_id}/assistant")
async def ask_blueprint_assistant(draft_id: str,request: assistant.RevisionQuestion):
    try:
        draft = review_workspace.blueprint_current(draft_id,request.expected_revision_id)
        # Intent and bounded fields only, not imported source text.
        answer,usage = await assistant.ask(
            request,kind="wcs",scope="blueprint-"+draft_id,generation=draft.generation,turn=None,
            baseline=0.0,limit=0.50,schema=assistant.DraftAnswer,
            context={"fields":draft.candidates["blueprint"]["fields"],
                     "readiness":draft.candidates["wcs_readiness"],
                     "player_premise":draft.request.prompt[:800]},
        )
        review_workspace.blueprint_current(draft_id,request.expected_revision_id)
        patch = answer.patch.model_dump(exclude_none=True) if answer.patch else {}
        token = assistant.issue("blueprint",draft_id,request.expected_revision_id,patch) if patch else None
        return {"reply":answer.reply,"patch":patch,"offer":token,"usage":usage}
    except (ReviewConflict,assistant.AssistantError) as error:
        raise HTTPException(status_code=409,detail=str(error)) from None


@app.post("/api/worlds/review/{draft_id}/assistant/apply")
def apply_blueprint_assistant(draft_id: str,request: assistant.Apply):
    try:
        if request.accepted is not True:
            raise assistant.AssistantError("必须明确同意该处草稿更改。")
        patch = assistant.resolve(request.offer,"blueprint",draft_id,request.expected_revision_id)
        return review_workspace.change_blueprint(draft_id,request.expected_revision_id,patch=patch)
    except (ReviewConflict,assistant.AssistantError) as error:
        raise HTTPException(status_code=409,detail=str(error)) from None


@app.post("/api/worlds/review/{draft_id}/assistant/undo")
def undo_blueprint_assistant(draft_id: str,request: ReviewVersionRequest):
    try:
        return review_workspace.change_blueprint(draft_id,request.expected_revision_id,undo=True)
    except ReviewConflict as error:
        raise HTTPException(status_code=409,detail=str(error)) from None


@app.post("/api/sessions/{session_id}/assistant")
async def ask_game_assistant(session_id: str,request: assistant.HelpQuestion):
    try:
        with saved_turn_lease(session_id,exclusive=True):
            session = get_session(session_id,read_only=True)
            if session is None:
                raise HTTPException(status_code=404,detail="存档不存在。")
            _require_saved_view(session,request)
            context,moves = assistant.saved_context(session)
            config = load_budget_config()
            if config.enabled and config.session_budget_usd <= 0:
                raise assistant.AssistantError("该存档没有许可的模型预算。")
            limit = float(config.session_budget_usd) if config.enabled else None
            answer,usage = await assistant.ask(
                request,kind="saved",scope=session_id,generation=session["database_generation"],
                turn=session["turn_count"],baseline=float(session["runtime_metadata"].budget.spent_usd),
                limit=limit,schema=assistant.HelpAnswer,context=context,
            )
            fresh = get_session(session_id,read_only=True)
            if fresh is None or _saved_view(fresh)!=request.expected_view_revision:
                raise assistant.AssistantError("求助期间存档已变化。请重新载入。")
            move = assistant.confirmable_move(answer,moves)
            token = (assistant.issue("move",session_id,request.expected_view_revision,
                                    {**move,"request_id":"assistant-move-"+assistant.token_hex(20)})
                     if move else None)
            category=answer.category if answer.category!="fix" or move else "unknown"
            return {"category":category,"reply":answer.reply,
                    "proposal_status":("offered" if move else
                                       "unavailable" if answer.proposal_intent=="confirm_move" else "not_requested"),
                    "evidence":{k:context[k] for k in ("turn","day","minute","location","present","facts","organizations","trades")},
                    "offer":{"token":token,"label":move["label"],"minutes":move["minutes"]} if move else None,
                    "usage":usage}
    except assistant.AssistantError as error:
        raise HTTPException(status_code=409,detail=str(error)) from None
    except (ValueError,TypeError,KeyError,sqlite3.Error,OSError):
        raise HTTPException(status_code=409,detail="当前存档无法安全读取；原游戏状态未被助手更改。") from None


@app.post("/api/sessions/{session_id}/assistant/execute")
async def execute_game_assistant(session_id: str,request: assistant.Execute,response: Response):
    try:
        if request.accepted is not True:
            raise assistant.AssistantError("必须明确同意这次移动。")
        move = assistant.resolve(request.offer,"move",session_id,request.expected_view_revision)
        current = get_session(session_id,read_only=True)
        if current is None:
            raise HTTPException(status_code=404,detail="存档不存在。")
        _require_saved_view(current,request)
        result = await create_session_turn_endpoint(session_id,SessionTurnRequest(
            player_action=move["command"],request_id=move["request_id"],
            expected_view_revision=request.expected_view_revision,
        ),response)
        saved = get_session(session_id,read_only=True)
        from app.services.npl3_mechanism import player
        index = current["turn_count"] + 1
        receipt = f"turn-{index}-ui-action-{index}"
        actor = player(current["world"])
        if (saved is None or saved["turn_count"]!=index or result.turn_index!=index
                or saved["world_state"].current_location_id!=move["target"]
                or not any(e.id==receipt and e.turn_index==index and e.location_id==move["target"]
                           and actor in e.participant_character_ids for e in saved["world_state"].events)):
            raise assistant.AssistantError("不能核验移动结果；请先重新载入，不要重复提交。")
        return {"status":"committed","turn":index,"location":move["label"],"receipt":receipt}
    except assistant.AssistantError as error:
        raise HTTPException(status_code=409,detail=str(error)) from None


# WCS is separate from the legacy one-shot preview; neither creates a save.
from app.services import wcs_tasks

@app.post("/api/worlds/construction")
def start_construction(request: wcs_tasks.StartRequest, background: BackgroundTasks,
                       enabled: bool = Depends(_legacy_construction_allowed)):
    if not enabled:
        raise HTTPException(status_code=410,detail="旧七阶段构筑已停用；请使用本地蓝图。")
    try:
        result,created,generation=wcs_tasks.start(request)
        if created:
            background.add_task(wcs_tasks.run_pipeline,request.task_id,generation)
        return result
    except wcs_tasks.TaskConflict as error:
        raise HTTPException(status_code=409,detail=str(error)) from None


@app.get("/api/worlds/construction/{task_id}")
def get_construction(task_id: str):
    try:
        return wcs_tasks.get(task_id)
    except KeyError:
        raise HTTPException(status_code=404,detail="构筑任务不存在。") from None
    except wcs_tasks.TaskConflict as error:
        raise HTTPException(status_code=409,detail=str(error)) from None


@app.post("/api/worlds/construction/{task_id}/resume")
def resume_construction(task_id: str, background: BackgroundTasks,
                        enabled: bool = Depends(_legacy_construction_allowed)):
    if not enabled:
        raise HTTPException(status_code=410,detail="旧七阶段构筑不再续跑；已有候选仍可读取和审核。")
    try:
        result,created,generation=wcs_tasks.resume(task_id)
        if created:
            background.add_task(wcs_tasks.run_pipeline,task_id,generation)
        return result
    except KeyError:
        raise HTTPException(status_code=404,detail="构筑任务不存在。") from None
    except wcs_tasks.TaskConflict as error:
        raise HTTPException(status_code=409,detail=str(error)) from None


@app.post("/api/worlds/construction/{task_id}/review")
def review_construction(task_id: str):
    try:
        return wcs_tasks.review(task_id)
    except KeyError:
        raise HTTPException(status_code=404,detail="构筑任务不存在。") from None
    except (wcs_tasks.TaskConflict, ReviewConflict) as error:
        raise HTTPException(status_code=409,detail=str(error)) from None


@app.post("/api/worlds/construction/{task_id}/discard")
def discard_construction(task_id: str):
    try:
        return wcs_tasks.discard(task_id)
    except KeyError:
        raise HTTPException(status_code=404,detail="构筑任务不存在。") from None
    except wcs_tasks.TaskConflict as error:
        raise HTTPException(status_code=409,detail=str(error)) from None


@app.post("/api/worlds/review/compile")
async def compile_review_endpoint(request: ReviewCompileRequest):
    try:
        with attempt_scope("compile", "review-world", purpose="legacy_compile"):
            return await review_workspace.compile(request)
    except ReviewConflict as error:
        raise HTTPException(status_code=409, detail=str(error)) from None


@app.post("/api/worlds/review/{draft_id}/edit")
def edit_review_endpoint(draft_id: str, request: ReviewEditRequest):
    try:
        return review_workspace.edit(draft_id, request)
    except OrganizationReviewConflict as error:
        raise HTTPException(status_code=409, detail=str(error),
                            headers={"X-Eden-Review-Issue": error.code}) from None
    except ReviewConflict as error:
        raise HTTPException(status_code=409, detail=str(error)) from None


@app.post("/api/worlds/review/{draft_id}/discard")
def discard_review_endpoint(draft_id: str, request: ReviewVersionRequest):
    try:
        return review_workspace.discard(draft_id, request.expected_revision_id)
    except ReviewConflict as error:
        raise HTTPException(status_code=409, detail=str(error)) from None


@app.post("/api/worlds/review/{draft_id}/confirm")
def confirm_review_endpoint(draft_id: str, request: ReviewConfirmRequest, response: Response):
    try:
        result = review_workspace.confirm(draft_id, request)
        response.headers["X-Eden-View-Revision"] = result.pop("view_revision")
        return result
    except RequiredGameplayReviewConflict as error:
        raise HTTPException(status_code=409, detail=error.detail) from None
    except ReviewConflict as error:
        raise HTTPException(status_code=409, detail=str(error)) from None


@app.post("/api/sessions/{session_id}/legacy-recovery/preview")
def preview_legacy_recovery(session_id: str):
    try:
        return legacy_recovery_review.preview(session_id)
    except KeyError:
        raise HTTPException(status_code=404,detail="存档不存在。") from None
    except legacy_recovery_review.UpgradeConflict as error:
        raise HTTPException(status_code=409,detail=str(error)) from None
    except ValueError:
        raise HTTPException(status_code=409,detail="存档暂不可审核升级。") from None


@app.post("/api/sessions/{session_id}/legacy-recovery/confirm")
def confirm_legacy_recovery(session_id: str, request: legacy_recovery_review.ConfirmUpgrade):
    try:
        return legacy_recovery_review.confirm(session_id,request)
    except KeyError:
        raise HTTPException(status_code=404,detail="存档不存在。") from None
    except legacy_recovery_review.UpgradeConflict as error:
        raise HTTPException(status_code=409,detail=str(error)) from None
    except ValueError:
        raise HTTPException(status_code=409,detail="存档暂不可确认升级。") from None


@app.get("/api/sessions/{session_id}/world-review")
def get_world_review_endpoint(session_id: str):
    session = _load_session_or_conflict(session_id)
    if session is None:
        raise HTTPException(status_code=404, detail="存档不存在。")
    receipt = session["world_review"]
    return {"status": "user_confirmed" if receipt is not None else "legacy_unreviewed",
            "review": receipt}


def _turn_rejected_http_error(error: TurnRejected) -> HTTPException:
    detail = (
        "当前状态无法通过回合校验，本回合未提交。"
        if error.reason == "primary_rejected"
        else "回合状态编号不一致，本回合未提交。"
    )
    return HTTPException(status_code=409, detail=detail)


def _ephemeral_snapshot(world, state):
    from app.services.oae2_compaction import has_base
    if has_base(state):
        raise HTTPException(status_code=409, detail="压缩的组织事实必须来自正式存档。")
    from app.services.npl3_loop_memory import ARCHIVE
    if any(ARCHIVE in row.components for row in state.entity_states):
        raise HTTPException(status_code=409,detail="跨时间线记忆必须来自正式存档，临时快照不能提交轮回档案。")
    from app.services.npl_dsl_compiler import validate_snapshot as validate_n06_snapshot
    try:
        validate_n06_snapshot(world, state)
    except (ValueError, TypeError, KeyError) as error:
        raise HTTPException(status_code=409, detail="N06 剧情程序定义或快照无效。") from error
    if (state.turn_index == 0 and not state.current_location_id
            and not state.explored_location_ids and not state.events):
        if has_initialization_record(world) or has_cohort_record(world):
            raise HTTPException(status_code=409, detail="请使用已确认校准的新存档初始快照；临时空白请求不能确认审核。")
        return create_initial_world_state(world)
    return state


def _structured_route_or_conflict(world, state, selection, scope, *, contest_review=None):
    if selection is None:
        return None
    binding = resolve_recipe_offer(world, state, selection, scope=scope)
    if binding is not None:
        return ActionRoute(mode="local", reason="deterministic_rule", action_id=binding.rule_id,
                           action_label=binding.rule.label, confidence=1.0, model="local-rule-engine",
                           task_category="deterministic_rule", initial_route="local",
                           eligibility_reason="exact_rule", dynamic_recipe=binding)
    from app.services.action_confirmation import resolve as resolve_confirmation
    recognized,route = resolve_confirmation(world,state,selection,scope,contest_review=contest_review)
    if not recognized:
        route = resolve_selection(world, state, selection, scope, contest_review=contest_review)
    if route is None:
        raise HTTPException(status_code=409, detail={
            "code": "invalid_action_option",
            "message": "行动选项已失效或不可执行，请刷新当前选项。",
        })
    return route


def _saved_option_scope(session_id, session):
    return ("saved", session_id, session["database_generation"])


def _saved_view(session):
    # This is an HTTP transport token, not part of the restorable game facts.
    return session_view_revision(session["session_id"], session["world_id"],
                                 session["turn_count"], session["database_generation"])


@app.post("/api/game/narrative-programs/{program_id}/preview")
def preview_ephemeral_narrative_program(program_id: str, request: ActionOptionsRequest):
    """Read-only N07 root decision; never accept a caller-supplied observer."""
    from app.services.npl_condition_evaluator import player_preview
    state = _ephemeral_snapshot(request.world, request.world_state)
    try:
        return player_preview(request.world, state, program_id)
    except (ValueError, TypeError, KeyError):
        raise HTTPException(status_code=409, detail="剧情程序当前不可预览。") from None


@app.get("/api/sessions/{session_id}/narrative-programs/{program_id}/preview")
def preview_saved_narrative_program(session_id: str, program_id: str):
    """A real read-only repository connection; do not repair or advance saves."""
    from app.services.npl_condition_evaluator import player_preview
    try:
        session = get_session(session_id, read_only=True)
        if session is None:
            raise HTTPException(status_code=404, detail="存档不存在或已被删除。")
        state = session["world_state"]
        if state.turn_index != session["turn_count"]:
            raise ValueError("inconsistent saved revision")
        return player_preview(session["world"], state, program_id)
    except (ValueError, TypeError, KeyError):
        raise HTTPException(status_code=409, detail="剧情程序当前不可预览。") from None


@app.post("/api/game/action-options", response_model=ActionOptionsResponse, response_model_exclude_none=True)
def game_action_options_endpoint(request: ActionOptionsRequest, page: int | None = None, q: str = "") -> ActionOptionsResponse:
    state = _ephemeral_snapshot(request.world, request.world_state)
    if page is not None:
        if not 0<=page<=8 or len(q)>80: raise HTTPException(status_code=422,detail="行动目录查询无效。")
        from app.services.structured_actions import catalogue_page
        options,promotions,next_page=catalogue_page(request.world,state,("ephemeral",),page=page,query=q)
        return ActionOptionsResponse(revision=state.turn_index,options=list(options),cohort_promotions=list(promotions),next_page=next_page)
    options, cohort_promotions = action_option_groups(request.world, state, ("ephemeral",))
    return ActionOptionsResponse(revision=state.turn_index,
        options=list(options), cohort_promotions=list(cohort_promotions))


@app.get("/api/sessions/{session_id}/action-options", response_model=ActionOptionsResponse, response_model_exclude_none=True)
def saved_action_options_endpoint(session_id: str, page: int | None = None, q: str = "") -> ActionOptionsResponse:
    session = _load_session_or_conflict(session_id)
    if session is None:
        raise HTTPException(status_code=404, detail="存档不存在或已被删除。")
    state = session["world_state"]
    if state.turn_index != session["turn_count"]:
        raise HTTPException(status_code=409, detail="存档回合编号不一致。")
    if page is not None:
        if not 0<=page<=8 or len(q)>80: raise HTTPException(status_code=422,detail="行动目录查询无效。")
        from app.services.structured_actions import catalogue_page
        options,promotions,next_page=catalogue_page(session["world"],state,_saved_option_scope(session_id,session),page=page,query=q,contest_review=session["world_review"])
        return ActionOptionsResponse(revision=state.turn_index,options=list(options),cohort_promotions=list(promotions),next_page=next_page)
    options, cohort_promotions = action_option_groups(
        session["world"], state, _saved_option_scope(session_id, session),
        contest_review=session["world_review"],
    )
    return ActionOptionsResponse(revision=state.turn_index,
        options=list(options), cohort_promotions=list(cohort_promotions))


@app.post("/api/game/ui-actions")
def ephemeral_ui_actions(request: ActionOptionsRequest, all_information: bool = False, opportunities: bool = False, institutions: bool = False, focus: str = "", person: str = ""):
    from app.services.ui_actions import catalogue
    state=_ephemeral_snapshot(request.world,request.world_state)
    try:
        return catalogue(request.world,state,all_information=all_information,include_opportunities=opportunities,institutions=institutions,focus=focus,person=person)
    except (ValueError,TypeError,KeyError,AttributeError,StopIteration):
        raise HTTPException(status_code=409,detail="当前行动菜单不可用。") from None


@app.get("/api/sessions/{session_id}/ui-actions")
def saved_ui_actions(session_id: str, all_information: bool = False, opportunities: bool = False, institutions: bool = False, focus: str = "", person: str = ""):
    from app.services.ui_actions import catalogue
    session=get_session(session_id,read_only=True)
    if session is None:
        raise HTTPException(status_code=404,detail="存档不存在。")
    try:
        return catalogue(session["world"],session["world_state"],all_information=all_information,include_opportunities=opportunities,institutions=institutions,focus=focus,person=person)
    except (ValueError,TypeError,KeyError,AttributeError,StopIteration):
        raise HTTPException(status_code=409,detail="当前行动菜单不可用。") from None


@app.post("/api/game/ui-roster")
def ephemeral_ui_roster(request: ActionOptionsRequest, all_information: bool = False):
    from app.services.ui_roster import project
    try:
        return project(request.world,_ephemeral_snapshot(request.world,request.world_state),all_information=all_information)
    except (ValueError,TypeError,KeyError,StopIteration):
        raise HTTPException(status_code=409,detail="运行时目录不可用。") from None


@app.get("/api/sessions/{session_id}/ui-roster")
def saved_ui_roster(session_id: str, all_information: bool = False):
    from app.services.ui_roster import project
    session=get_session(session_id,read_only=True)
    if session is None:
        raise HTTPException(status_code=404,detail="存档不存在。")
    try:
        return project(session["world"],session["world_state"],all_information=all_information)
    except (ValueError,TypeError,KeyError,StopIteration):
        raise HTTPException(status_code=409,detail="运行时目录不可用。") from None


@app.post("/api/game/ui-information")
def ephemeral_ui_information(request: ActionOptionsRequest, all_information: bool = False, evolution: bool = False, characters: bool = False, processes: bool = False, settlements: bool = False, institutions: bool = False):
    from app.services.ui_information import project
    state=_ephemeral_snapshot(request.world,request.world_state)
    try:
        return project(request.world,state,all_information=all_information,include_evolution=evolution,include_characters=characters,include_processes=processes,include_settlements=settlements,include_institutions=institutions)
    except (ValueError,TypeError,KeyError,StopIteration):
        raise HTTPException(status_code=409,detail="世界信息当前不可用。") from None


@app.get("/api/sessions/{session_id}/ui-information")
def saved_ui_information(session_id: str, all_information: bool = False, evolution: bool = False, characters: bool = False, processes: bool = False, settlements: bool = False, institutions: bool = False):
    from app.services.ui_information import project
    session=get_session(session_id,read_only=True)
    if session is None:
        raise HTTPException(status_code=404,detail="存档不存在。")
    try:
        return project(session["world"],session["world_state"],all_information=all_information,include_evolution=evolution,include_characters=characters,include_processes=processes,include_settlements=settlements,include_institutions=institutions,scope=("saved",session_id))
    except (ValueError,TypeError,KeyError,StopIteration):
        raise HTTPException(status_code=409,detail="世界信息当前不可用。") from None


@app.post("/api/game/mechanisms")
def ephemeral_mechanisms(request: ActionOptionsRequest):
    state=_ephemeral_snapshot(request.world,request.world_state)
    try:
        return npl3_configuration.panel(request.world,state)
    except (ValueError,TypeError,KeyError):
        raise HTTPException(status_code=409,detail="机制面板当前不可用。") from None


@app.get("/api/sessions/{session_id}/mechanisms")
def saved_mechanisms(session_id: str):
    try:
        session=get_session(session_id,read_only=True)
        if session is None:
            raise HTTPException(status_code=404,detail="存档不存在。")
        from app.repositories.npl3_checkpoints import panel as rewind_panel
        data=npl3_configuration.panel(session["world"],session["world_state"])
        data["rewinds"]=rewind_panel(session)
        return data
    except (ValueError,TypeError,KeyError):
        raise HTTPException(status_code=409,detail="机制面板当前不可用。") from None


@app.post("/api/game/mechanisms/design")
async def design_ephemeral_mechanism(request: npl3_configuration.EphemeralDesignInput):
    with attempt_scope("ephemeral", request.world.id):
        return await _design_ephemeral_with_attempt_scope(request)


async def _design_ephemeral_with_attempt_scope(request):
    state=_ephemeral_snapshot(request.world,request.world_state)
    bind_revision(state.turn_index + 1)
    try:
        npl3_configuration.panel(request.world,state)
        prior=runtime_metadata_from_legacy_state(state)
        runtime=prepare_runtime_budget(prior,state.turn_index)
        result=await npl3_configuration.propose(request.world,state,request,runtime,JevClient())
        if result.usage is not None or result.estimated_cost_usd is not None:
            append_runtime_usage(runtime,turn_index=state.turn_index+1,provider="jev",
                task_type="action_routing",model=result.model,usage=result.usage,
                estimated_cost_usd=result.estimated_cost_usd)
        projected=project_runtime_metadata_to_legacy_state(state,runtime)
        mark_game_outcome("read_only")
        return {**npl3_configuration.issue(request.world,projected,result,("ephemeral","ephemeral")),
                "world_state":projected.model_dump(mode="json"),"usage":usage_summary(runtime,prior)}
    except (ValueError,TypeError,KeyError,StopIteration):
        raise HTTPException(status_code=409,detail="机制配置预览无效。") from None


@app.post("/api/sessions/{session_id}/mechanisms/design")
async def design_saved_mechanism(session_id: str, request: npl3_configuration.DesignInput):
    # Exactly the existing read-only planning lease and technical usage journal.
    # The fictional snapshot, turn history and SQLite state remain unchanged.
    try:
        with saved_turn_lease(session_id,exclusive=True):
            session=get_session(session_id,read_only=True)
            if session is None:
                raise HTTPException(status_code=404,detail="存档不存在。")
            world,state=session["world"],session["world_state"]
            npl3_configuration.panel(world,state)
            if request.request_id is not None and not check_turn_request(
                    session_id,request.request_id,"机制设计 "+request.key,
                    expected_database_generation=session["database_generation"],read_only=True):
                raise ValueError("stale configuration preview")
            pending,journal=load_pending(session_id,session)
            check_preview_capacity(session,pending,journal,request.request_id)
            with attempt_scope("saved", session_id, request.request_id):
                bind_revision(session["turn_count"]+1, session["database_generation"])
                bind_account(float(pending.budget.spent_usd))
                check_request_replay()
                result=await npl3_configuration.propose(world,state,request,
                    prepare_runtime_budget(pending,state.turn_index),JevClient())
                runtime=store_preview_usage(session_id,session,pending,journal,request.request_id,result)
                fresh=get_session(session_id,read_only=True)
                if (fresh is None or fresh["database_generation"]!=session["database_generation"]
                        or fresh["world"]!=world or fresh["world_state"]!=state
                        or fresh["runtime_metadata"]!=session["runtime_metadata"]):
                    raise ValueError("stale configuration preview")
                mark_game_outcome("read_only")
                return {**npl3_configuration.issue(world,state,result,("saved",session_id)),
                        "usage":usage_summary(runtime,session["runtime_metadata"])}
    except TurnRequestIdentityError as exc:
        raise _turn_identity_http_error(exc) from exc
    except (ValueError,TypeError,KeyError,StopIteration,OSError,sqlite3.Error):
        raise HTTPException(status_code=409,detail="机制配置预览不可用，存档未提交。") from None


def _turn_response_fields(route, *, final_route="deepseek", read_only=False, preview=False,
                          confirmation_scope=None, confirmation_request_id=None):
    if route is None:
        disposition = "execute" if final_route == "local" else "display"
        reason_code = "local_command" if final_route == "local" else "story_turn"
        provider_attempted = False
        recognized_action = None
    else:
        disposition = route.disposition or ("execute" if route.mode == "local" else "display")
        reason_code = route.reason_code or route.reason
        provider_attempted = route.provider_attempted
        recognized_action = route.action_label or route.semantic_candidate_label or None
    if read_only:
        execution_status = "read_only"
    elif preview:
        execution_status = "preview"
    elif disposition in {"confirm", "need_input", "reject", "unresolved", "unavailable"}:
        execution_status = "not_executed"
    else:
        execution_status = "accepted"
    confirmation=None
    if route is not None and read_only and disposition=="confirm" and confirmation_scope is not None:
        from app.services.action_confirmation import issue
        confirmation=issue(route.semantic_confirmation_option,confirmation_scope,confirmation_request_id)
    return {
        "disposition": disposition,
        "reason_code": reason_code,
        "execution_status": execution_status,
        "provider_attempted": provider_attempted,
        "recognized_action": recognized_action,
        "required_arguments": list(route.required_arguments) if route is not None else [],
        "confirmation_option": confirmation,
    }


def _preview_turn(request, route, *, scope=("ephemeral",)):
    if route.institution_planning_only:
        from app.schemas import Choice
        candidate=confirmed_institution_proposal(request,request.world_state,route.institution_proposal)
        confirmation=issue_institution_offer(request,candidate,scope=scope)
        return StoryTurn(chapter="制度行动建议", narration=("尚未执行。建议："+candidate.description if candidate else "没有仍然有效的明确建议，未执行任何制度行动。"),
            speaker_name=request.world.protagonist_name,speaker_role=request.world.protagonist_role,
            dialogue="核对条款后自行选择执行。" if candidate else "请调整请求或查看当前制度行动。",
            choices=[Choice(id="urc-institution-"+candidate.fingerprint[:20],label=confirmation,intent="organization")] if confirmation else [])
    return StoryTurn(chapter="组合方案", narration="已检查可用规则，尚未执行任何组合。",
                     speaker_name=request.world.protagonist_name,
                     speaker_role=request.world.protagonist_role,
                     dialogue="请确认方案后再执行。" if route.recipe_proposal else "目前没有可确认的组合方案。",
                     choices=[])


async def _read_only_recipe_route(request, metadata, *, saved_scope=True):
    runtime = prepare_runtime_budget(metadata, request.world_state.turn_index)
    from app.services.jse_composition import explicit_plan, plan_view
    if explicit_plan(request.player_action):
        # Deterministic planning admission must not depend on the provider
        # or a configured routing adapter. Unavailable plans are read-only.
        from app.services.decision_router import ActionRoute
        return ActionRoute(mode="deepseek",reason="local_read_only",
            model="local-rule-engine",recipe_planning_only=True,disposition="preview",
            recipe_proposal=plan_view(request,saved=saved_scope))
    if saved_scope:
        route = await route_player_action(request, runtime_metadata=runtime)
    else:
        projected = project_runtime_metadata_to_legacy_state(request.world_state, runtime)
        route = await route_player_action(request.model_copy(update={"world_state": projected}))
    if not (route.recipe_planning_only or route.institution_planning_only):
        raise HTTPException(status_code=409, detail="规划请求不符合组合提议准入条件。")
    return route


def _configured_npl_recipe_port():
    """Supply only configured N13 transport; preserve local director choices."""
    port = JevClient()
    return port if port.configured else None


@app.post("/api/game/turn", response_model=GameTurnResponse)
@trace_turn("ephemeral")
async def game_turn_endpoint(request: GameTurnRequest) -> GameTurnResponse:
    with attempt_scope("ephemeral", request.world.id):
        return await _game_turn_with_attempt_scope(request)


async def _game_turn_with_attempt_scope(request: GameTurnRequest) -> GameTurnResponse:
    current_state = _ephemeral_snapshot(request.world, request.world_state)
    bind_revision(current_state.turn_index + 1)
    preview_request = request.model_copy(update={"world_state": current_state})
    if request.structured_action is None and not request.player_action.strip().startswith("机制 ") and (is_recipe_planning_request(preview_request) or institution_planning_request(preview_request)):
        prior = runtime_metadata_from_legacy_state(current_state)
        route = await _read_only_recipe_route(preview_request, prior, saved_scope=False)
        runtime = prepare_runtime_budget(prior, current_state.turn_index)
        if route.usage is not None or route.estimated_cost_usd is not None:
            append_runtime_usage(runtime, turn_index=current_state.turn_index + 1,
                                 provider="jev", task_type="action_routing", model=route.model,
                                 usage=route.usage, estimated_cost_usd=route.estimated_cost_usd)
        projected = project_runtime_metadata_to_legacy_state(current_state, runtime)
        mark_game_outcome("read_only")
        return GameTurnResponse(turn=_preview_turn(preview_request, route), world_state=projected,
            model=route.model, cache=CacheMetrics(), recipe_usage=usage_summary(runtime, prior),
            recipe_proposal=issue_recipe_offer(request.world, current_state, route.recipe_proposal,
                                               scope=("ephemeral",)),
            **_turn_response_fields(route, preview=True))
    if request.structured_action is None and is_institution_confirmation(request.player_action):
        command=resolve_institution_offer(request.world,current_state,request.player_action,scope=("ephemeral",))
        if command is None:
            raise HTTPException(status_code=409,detail="制度建议已失效，请重新预览。")
        request=request.model_copy(update={"player_action":command})
    structured_route = _structured_route_or_conflict(
        request.world, current_state, request.structured_action, ("ephemeral",))
    request = request.model_copy(update={"world_state": current_state, "structured_action": None,
        "player_action": structured_route.action_label if structured_route else request.player_action})
    request._action_scope = ("ephemeral",)
    prior_runtime = runtime_metadata_from_legacy_state(current_state)
    try:
        candidate = await coordinate_turn(
            request, direct_story=direct_story_turn, run_social=run_jev_social_simulation,
            recipe_port=_configured_npl_recipe_port(),
            ephemeral_semantic_route=_route_runtime_player,
            replay_scope=("ephemeral", "ephemeral"),
            **({"structured_route": structured_route} if structured_route is not None else {}),
        )
    except TurnRejected as error:
        raise _turn_rejected_http_error(error) from None
    if candidate.semantic_read_only:
        after_runtime = runtime_metadata_from_legacy_state(candidate.world_state)
        mark_game_outcome("read_only")
        record("turn_end", "ephemeral_read_only")
        return GameTurnResponse(
            turn=candidate.turn, world_state=candidate.world_state,
            model=candidate.model, cache=candidate.cache, state_warnings=candidate.state_warnings,
            recipe_usage={**usage_summary(after_runtime, prior_runtime),
                          "semantic_read_only": True},
            **_turn_response_fields(candidate.route_decision, final_route=candidate.final_route,
                                    read_only=True, confirmation_scope=("ephemeral",)),
        )
    response = GameTurnResponse(
        turn=candidate.turn,
        world_state=candidate.world_state,
        state_warnings=candidate.state_warnings,
        npl_composition_observations=list(candidate.npl_composition_observations),
        model=candidate.model,
        cache=candidate.cache,
        recipe_proposal=(issue_recipe_offer(request.world, candidate.world_state,
                                             candidate.route_decision.recipe_proposal, scope=("ephemeral",))
                         if candidate.route_decision is not None else None),
        **_turn_response_fields(candidate.route_decision, final_route=candidate.final_route),
    )
    mark_game_outcome("not_applicable")
    record("turn_end", "ephemeral_returned")
    return response


async def _route_runtime_player(request, *, runtime_metadata=None):
    return await route_with_semantic_repair(request, runtime_metadata=runtime_metadata,
                                            route_call=route_player_action)


@app.post("/api/sessions", response_model=SessionCreateResponse)
def create_session_endpoint(request: SessionCreateRequest, response: Response) -> SessionCreateResponse:
    from app.services.npl_dsl_compiler import ProgramReviewRequired
    try:
        created = create_session(
            request.world,
            request.opening_turn,
            request.title,
            request.source_text,
            request.source_name,
        )
    except SourceSpanMismatch as error:
        raise HTTPException(status_code=422, detail="来源坐标与原文不匹配。") from error
    except InitializationReviewRequired as error:
        raise HTTPException(status_code=409, detail="初始数值配置必须经当前世界审核确认。") from error
    except ContestReviewRequired:
        raise HTTPException(status_code=409, detail="竞赛配置必须经当前世界审核确认。") from None
    except ProgramReviewRequired:
        raise HTTPException(status_code=409, detail="N06 剧情程序必须经当前世界审核确认。") from None
    except AuditStorageCapacityError:
        raise HTTPException(status_code=409, detail="存档容量已达可恢复备份上限，未创建新存档。") from None
    response.headers["X-Eden-View-Revision"] = created["view_revision"]
    return SessionCreateResponse(**created)


@app.get("/api/sessions", response_model=SessionListResponse)
def list_sessions_endpoint() -> SessionListResponse:
    return SessionListResponse(sessions=list_sessions())


@app.get("/api/sessions/{session_id}", response_model=SessionDetail)
def get_session_endpoint(session_id: str, response: Response) -> SessionDetail:
    session = _load_session_or_conflict(session_id)
    if session is None:
        raise HTTPException(status_code=404, detail="存档不存在或已被删除。")
    response.headers["X-Eden-View-Revision"] = _saved_view(session)
    return SessionDetail(**session)


@app.get("/api/sessions/{session_id}/model-budget")
def session_model_budget(session_id: str):
    # Technical facts are separate from the immutable fictional snapshot.
    session = get_session(session_id, read_only=True)
    if session is None:
        raise HTTPException(status_code=404, detail="存档不存在。")
    metadata = session["runtime_metadata"]
    pending_conflict = False
    try:
        pending, _ = load_pending(session_id, session)
    except (ValueError, OSError):
        pending = metadata
        pending_conflict = True
    effective, unknown, attempts = account_balance("saved", session_id, float(pending.budget.spent_usd))
    config = prepare_runtime_budget(pending, session["turn_count"]).budget
    return {"session_id": session_id, "projected_spent_usd": float(metadata.budget.spent_usd),
            "effective_spent_usd": effective, "unpriced_attempts": unknown, "attempts": attempts,
            "recent_attempts": recent_attempts("saved", session_id), "pending_conflict": pending_conflict,
            "limit_usd": config.limit_usd, "budget_enabled": config.enabled,
            "remaining_usd": (0.0 if unknown else round(max(0.0, float(config.limit_usd)-effective), 8))
                if config.enabled and config.limit_usd is not None else None}


from pydantic import BaseModel, Field, StrictInt


class UiSaveTitle(BaseModel):
    title: str = Field(min_length=1,max_length=80)


class UiSaveSnapshot(UiSaveTitle):
    expected_revision: StrictInt = Field(ge=0)


@app.get("/api/sessions/{session_id}/history")
def ui_session_history(session_id: str,before: int | None = None,limit: int = 30):
    from app.repositories.ui_save_slots import history_page
    try:
        return history_page(session_id,before,limit)
    except KeyError:
        raise HTTPException(status_code=404,detail="存档不存在。") from None
    except (ValueError,TypeError):
        raise HTTPException(status_code=409,detail="历史记录不可用。") from None


@app.patch("/api/sessions/{session_id}/title")
def ui_rename_session(session_id: str,request: UiSaveTitle):
    from app.repositories.ui_save_slots import rename,SlotConflict
    try:
        return rename(session_id,request.title)
    except KeyError:
        raise HTTPException(status_code=404,detail="存档不存在。") from None
    except SlotConflict as exc:
        raise HTTPException(status_code=409,detail=str(exc)) from None


@app.post("/api/sessions/{session_id}/snapshot")
def ui_snapshot_session(session_id: str,request: UiSaveSnapshot):
    from app.repositories.ui_save_slots import snapshot,SlotConflict
    try:
        return snapshot(session_id,request.title,request.expected_revision)
    except KeyError:
        raise HTTPException(status_code=404,detail="存档不存在。") from None
    except SlotConflict as exc:
        raise HTTPException(status_code=409,detail=str(exc)) from None
    except (ValueError,TypeError):
        raise HTTPException(status_code=409,detail="存档正在使用、版本不一致或含不可复制的权威证据。请使用完整数据库备份。") from None


@app.get("/api/sessions/{session_id}/appearances/{character_id}")
def get_saved_appearance(session_id: str, character_id: str):
    try:
        return read_appearance(session_id, character_id)
    except KeyError:
        raise HTTPException(status_code=404, detail="存档或角色不存在。") from None
    except ValueError:
        raise HTTPException(status_code=409, detail="外貌记录不可用。") from None


@app.put("/api/sessions/{session_id}/appearances/{character_id}/full")
def initialize_saved_full_appearance(session_id: str, character_id: str,
                                     request: FullPortraitInitialization):
    try:
        return initialize_full_appearance(session_id, character_id, request)
    except KeyError:
        raise HTTPException(status_code=404, detail="存档或角色不存在。") from None
    except (AppearanceConflict, ValueError):
        raise HTTPException(status_code=409, detail="外貌记录冲突，请重新读取存档。") from None


@app.patch("/api/sessions/{session_id}/appearances/{character_id}")
def edit_saved_player_appearance(session_id: str, character_id: str, request: PlayerPortraitEdit):
    try:
        return edit_player_appearance(session_id, character_id, request)
    except KeyError:
        raise HTTPException(status_code=404, detail="存档或角色不存在。") from None
    except PermissionError:
        raise HTTPException(status_code=403, detail="只能编辑唯一确定的玩家角色。") from None
    except (AppearanceConflict, ValueError):
        raise HTTPException(status_code=409, detail="外貌已变化，请重新打开编辑器。") from None


@app.get("/api/sessions/{session_id}/appearances/{character_id}/image/{portrait_id}")
def get_player_portrait_image(session_id: str, character_id: str, portrait_id: str):
    try:
        png = read_player_image(session_id, character_id, portrait_id)
    except (KeyError, ValueError):
        raise HTTPException(status_code=404, detail="图片不存在或不可用。") from None
    return Response(png, media_type="image/png", headers={
        "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"})


def _load_session_or_conflict(session_id: str, *, recent_scene_history: bool = False):
    try:
        if recent_scene_history:
            return get_session(session_id, include_recent_scene_history=True)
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


def _require_saved_view(session, request) -> None:
    if (request.expected_view_revision is not None
            and request.expected_view_revision != _saved_view(session)):
        raise HTTPException(status_code=409, detail={
            "code": "stale_saved_view",
            "message": "当前页面的存档已经更新。请重新载入后再决定是否执行。",
            "reload_required": True,
        })


@app.post("/api/sessions/{session_id}/turns", response_model=SessionTurnResponse)
@trace_turn("saved")
async def create_session_turn_endpoint(
    session_id: str,
    request: SessionTurnRequest,
    response: Response,
) -> SessionTurnResponse:
    from app.repositories.npl3_checkpoints import parse_command as parse_rewind, execute as execute_rewind
    rewind=parse_rewind(request.player_action) if request.structured_action is None else None
    try:
        with saved_turn_lease(session_id, exclusive=(rewind is not None or (request.structured_action is None
                and ((runtime_semantics_enabled() and not request.player_action.strip().startswith("机制 "))
                     or _explicit_recipe_request(request.player_action)
                     or institution_planning_text(request.player_action))))):
            if rewind is not None:
                with attempt_scope("saved", session_id, request.request_id):
                    check_request_replay()
                    if request.expected_view_revision is not None:
                        prior = _load_session_or_conflict(session_id)
                        if prior is None:
                            raise HTTPException(status_code=404, detail="存档不存在或已被删除。")
                        # Rewind uses its canonical command identity regardless of presentation style.
                        if request.request_id is not None and not check_turn_request(
                                session_id, request.request_id, f"机制 {rewind[0]} {rewind[1]}",
                                expected_database_generation=prior["database_generation"], read_only=True):
                            raise HTTPException(status_code=409, detail="存档已更新。")
                        _require_saved_view(prior, request)
                    session=execute_rewind(session_id,*rewind,request_id=request.request_id)
                response.headers["X-Eden-View-Revision"] = _saved_view(session)
                return SessionTurnResponse(turn=session['current_turn'],world_state=session['world_state'],
                    session_id=session_id,turn_index=session['turn_count'],model='local-rule-engine',cache=CacheMetrics(),
                    rewind_history=session['history'],view_revision=_saved_view(session))
            with attempt_scope("saved", session_id, request.request_id):
                result = await _create_session_turn(session_id, request)
                if result.view_revision is not None:
                    response.headers["X-Eden-View-Revision"] = result.view_revision
                return result
    except TurnRequestIdentityError as exc:
        raise _turn_identity_http_error(exc) from exc
    except sqlite3.Error as exc:
        # A failed SQLite write is a server/storage failure, not a stale request.
        # Preserve the independent fee receipt and the existing F3 rollback.
        logger.warning("Saved turn storage failure (%s)", type(exc).__name__)
        raise HTTPException(status_code=500, detail="存档数据库操作失败，请重新载入当前存档。") from None
    except (ValueError, OSError) as exc:
        raise HTTPException(status_code=409, detail="存档或规划用量账本暂不可用，本回合未提交。") from exc


async def _create_session_turn(session_id, request):
    potential_preview = (request.structured_action is None and not request.player_action.strip().startswith("机制 ")
                         and (_explicit_recipe_request(request.player_action) or institution_planning_text(request.player_action)))
    session = (get_session(session_id, read_only=True) if potential_preview else _load_session_or_conflict(session_id, recent_scene_history=True))
    if session is None:
        raise HTTPException(status_code=404, detail="存档不存在或已被删除。")
    bind_revision(session["turn_count"] + 1, session["database_generation"])
    if potential_preview:
        preview = GameTurnRequest(world=session["world"], world_state=session["world_state"],
                                  history=session["history"], player_action=request.player_action,
                                  director_style=request.director_style)
        if is_recipe_planning_request(preview) or institution_planning_request(preview):
            if request.request_id is not None and not check_turn_request(
                    session_id, request.request_id, request.player_action,
                    director_preference=request.director_preference,
                    director_style=request.director_style,
                    expected_database_generation=session["database_generation"], read_only=True):
                raise HTTPException(status_code=409, detail="存档已更新。")
            _require_saved_view(session, request)
            pending, journal = load_pending(session_id, session)
            check_preview_capacity(session, pending, journal, request.request_id)
            bind_account(float(pending.budget.spent_usd))
            check_request_replay()
            route = await _read_only_recipe_route(preview, pending)
            runtime = store_preview_usage(session_id, session, pending, journal, request.request_id, route)
            fresh = get_session(session_id, read_only=True)
            if (fresh is None or fresh["database_generation"] != session["database_generation"]
                    or fresh["world_state"] != session["world_state"] or fresh["world"] != session["world"]
                    or fresh["runtime_metadata"] != session["runtime_metadata"]
                    or fresh["turn_count"] != session["turn_count"]):
                raise HTTPException(status_code=409, detail="规划期间存档已更新。")
            mark_game_outcome("read_only")
            return SessionTurnResponse(turn=_preview_turn(preview, route, scope=_saved_option_scope(session_id, session)), world_state=session["world_state"],
                model=route.model, cache=CacheMetrics(), recipe_usage=usage_summary(runtime, session["runtime_metadata"]),
                recipe_proposal=issue_recipe_offer(session["world"], session["world_state"], route.recipe_proposal,
                                                   scope=_saved_option_scope(session_id, session)),
                session_id=session_id, turn_index=session["turn_count"], view_revision=_saved_view(session),
                **_turn_response_fields(route, preview=True))
        session = _load_session_or_conflict(session_id, recent_scene_history=True)
        if session is None:
            raise HTTPException(status_code=404, detail="存档不存在。")
    bind_revision(session["turn_count"] + 1, session["database_generation"])
    pending_runtime, pending_journal = load_pending(session_id, session)
    bind_account(float(pending_runtime.budget.spent_usd))
    if pending_journal is not None and request.request_id is not None:
        from app.services.ure_recipe_preview_usage import _digest as preview_request_digest
        if preview_request_digest(request.request_id) in pending_journal["requests"]:
            raise HTTPException(status_code=409, detail="此只读请求已处理，请使用新的请求 ID。")
    structured_identity = ({"structured_action": request.structured_action}
                           if request.structured_action is not None else {})
    if request.request_id is not None:
        try:
            if not check_turn_request(
                session_id, request.request_id, request.player_action,
                director_preference=request.director_preference,
                director_style=request.director_style,
                expected_database_generation=session["database_generation"],
                **structured_identity,
            ):
                raise HTTPException(
                    status_code=409,
                    detail="存档已在其他操作中更新，请重新载入后继续。",
                )
        except TurnRequestIdentityError as error:
            raise _turn_identity_http_error(error) from None
    check_request_replay()
    _require_saved_view(session, request)
    if session["world_state"].turn_index != session["turn_count"]:
        raise HTTPException(status_code=409, detail="存档回合编号不一致，本回合未提交。")

    structured_route = _structured_route_or_conflict(
        session["world"], session["world_state"], request.structured_action,
        _saved_option_scope(session_id, session), contest_review=session["world_review"])
    player_action = structured_route.action_label if structured_route else request.player_action
    execution_action=player_action
    if structured_route is None and is_institution_confirmation(player_action):
        execution_action=resolve_institution_offer(session["world"],session["world_state"],player_action,
            scope=_saved_option_scope(session_id,session))
        if execution_action is None:
            raise HTTPException(status_code=409,detail="制度建议已失效，请重新预览。")
    current_location = next(
        (
            location.name
            for location in session["world"].world_bible.locations
            if location.id == session["world_state"].current_location_id
        ),
        "",
    )
    # Reserve the current action in full. Recent actions and scene identity
    # precede bounded prose, so long generated text cannot erase the action.
    retrieval_context = " ".join([
        *reversed(session["history"][-2:]),
        session["current_turn"].speaker_name[:120],
        session["current_turn"].chapter[:120],
        current_location[:120],
        session["current_turn"].narration[:300],
        session["current_turn"].dialogue[:300],
    ])[:1_200 - len(player_action)]
    source_context = ([] if player_action.strip().startswith("机制 ") else retrieve_source_context(
        session_id, player_action, context=retrieval_context,
    ))
    game_request = GameTurnRequest(
        world=session["world"],
        world_state=session["world_state"],
        source_context=source_context,
        history=session["history"],
        player_action=execution_action,
        director_preference=request.director_preference,
        director_style=request.director_style,
    )
    game_request._accepted_scene_history = tuple(session.get("recent_scene_history", ()))
    game_request._action_scope = _saved_option_scope(session_id, session)
    if request.structured_action is None and runtime_semantics_enabled():
        from app.services.task_routing import classify_player_task
        if classify_player_task(game_request).route != "local":
            # Reserve the maximum bounded JEV -> DeepSeek -> JEV path plus one
            # optional read-only literary response before any external call.
            check_preview_capacity(session, pending_runtime, pending_journal,
                                   request.request_id, reserve=4)
    try:
        candidate = await coordinate_turn(
            game_request,
            direct_story=direct_story_turn,
            run_social=run_jev_social_simulation,
            route_player=_route_runtime_player,
            runtime_metadata=pending_runtime,
            recipe_port=_configured_npl_recipe_port(),
            replay_scope=("saved", session_id),
            world_review=session["world_review"],
            **({"contest_review": session["world_review"]} if structured_route is not None and structured_route.contest_target_key else {}),
            **({"structured_route": structured_route} if structured_route is not None else {}),
        )
    except TurnRejected as error:
        raise _turn_rejected_http_error(error) from None
    if candidate.semantic_read_only:
        if candidate.runtime_metadata is None:
            raise RuntimeError("Read-only saved candidate has no runtime metadata")
        route = candidate.route_decision
        pure_display = (request.structured_action is None and route is not None
                        and route.reason == "local_read_only" and route.disposition == "display"
                        and not route.provider_attempted and candidate.runtime_metadata == pending_runtime
                        and candidate.world_state.turn_index == session["turn_count"])
        # An exact deterministic display has no effect, no approval token and
        # no technical cost to reconcile. It stays replayable, unlike any
        # model-backed or actionable preview; never evict their fee fences.
        runtime = pending_runtime if pure_display else store_preview_usage(
            session_id, session, pending_runtime, pending_journal, request.request_id,
            route, runtime_metadata=candidate.runtime_metadata,
        )
        fresh = get_session(session_id, read_only=True)
        if (fresh is None or fresh["database_generation"] != session["database_generation"]
                or fresh["world_state"] != session["world_state"] or fresh["world"] != session["world"]
                or fresh["runtime_metadata"] != session["runtime_metadata"]
                or fresh["turn_count"] != session["turn_count"]):
            raise HTTPException(status_code=409, detail="语义判断期间存档已更新。")
        mark_game_outcome("read_only")
        record("turn_end", "saved_read_only")
        return SessionTurnResponse(
            turn=candidate.turn, world_state=session["world_state"], model=candidate.model,
            cache=candidate.cache, state_warnings=candidate.state_warnings,
            session_id=session_id, turn_index=session["turn_count"], view_revision=_saved_view(session),
            recipe_usage={**usage_summary(runtime, session["runtime_metadata"]),
                          "semantic_read_only": True},
            **_turn_response_fields(candidate.route_decision, final_route=candidate.final_route,
                                    read_only=True, confirmation_scope=_saved_option_scope(session_id,session),
                                    confirmation_request_id=request.request_id),
        )
    # Only the saved-turn caller commits. Never fall back to legacy runtime
    # metadata here: the captured typed authority must survive the candidate.
    if candidate.route_decision is not None and (candidate.route_decision.recipe_planning_only or candidate.route_decision.institution_planning_only):
        raise HTTPException(status_code=409, detail="规划必须走只读入口。")
    if candidate.runtime_metadata is None:
        raise RuntimeError("Saved turn candidate has no runtime metadata")
    compacted_state = []
    next_history = [*session["history"], "已确认自定义机制配置" if player_action.strip().startswith("机制 配置 ") else player_action]
    try:
        turn_index = append_turn(
            session_id=session_id,
            player_action=player_action,
            turn=candidate.turn,
            history=next_history,
            world_state=candidate.world_state,
            committed_compacted_state=compacted_state,
            expected_turn_count=session["turn_count"],
            request_id=request.request_id,
            director_preference=request.director_preference,
            director_style=request.director_style,
            runtime_metadata=candidate.runtime_metadata,
            expected_database_generation=session["database_generation"],
            expected_runtime_metadata=session["runtime_metadata"],
            expected_world_record_id=session["world_id"],
            **({"graded_audits": candidate.graded_audits} if candidate.graded_audits else {}),
            **({"contest_audits": candidate.contest_audits} if candidate.contest_audits else {}),
            **({"composition_audits": candidate.composition_audits} if candidate.composition_audits else {}),
            **structured_identity,
        )
    except TurnRequestIdentityError as error:
        raise _turn_identity_http_error(error) from None
    except AuditStorageCapacityError:
        raise HTTPException(status_code=409, detail={"code": "audit_backup_capacity",
            "message": "存档容量已达可恢复备份上限，本回合未提交。"}) from None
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

    # append_turn returned a committed revision; candidate-ready is not commit.
    mark_game_outcome("committed")
    clear_committed(session_id, pending_journal)
    record("turn_end", "saved_committed")
    if turn_index==0:
        restored=get_session(session_id)
        if restored is None or restored["turn_count"]!=0:
            raise HTTPException(status_code=409,detail="存档已更新，请重新载入。")
        # Return the actual opening, not the abandoned candidate's narrative.
        # No player-facing notice identifying the hidden NPC or its memories.
        return SessionTurnResponse(turn=restored["current_turn"],world_state=restored["world_state"],
            session_id=session_id,turn_index=0,model=candidate.model,cache=candidate.cache,
            rewind_history=restored["history"],view_revision=_saved_view(restored))
    committed_state = compacted_state[0] if compacted_state else candidate.world_state
    return SessionTurnResponse(
        turn=candidate.turn,
        world_state=committed_state,
        state_warnings=candidate.state_warnings,
        npl_composition_observations=list(candidate.npl_composition_observations),
        model=candidate.model,
        cache=candidate.cache,
        recipe_proposal=(issue_recipe_offer(session["world"], committed_state,
                                             candidate.route_decision.recipe_proposal,
                                             scope=_saved_option_scope(session_id, session))
                         if candidate.route_decision is not None else None),
        session_id=session_id,
        turn_index=turn_index,
        view_revision=session_view_revision(session_id, session["world_id"], turn_index,
                                            session["database_generation"]),
        **_turn_response_fields(candidate.route_decision, final_route=candidate.final_route),
    )


@app.delete("/api/sessions/{session_id}", response_model=SessionDeleteResponse)
def delete_session_endpoint(session_id: str) -> SessionDeleteResponse:
    return SessionDeleteResponse(deleted=delete_session(session_id))
