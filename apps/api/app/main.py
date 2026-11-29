import os

from dotenv import load_dotenv

load_dotenv()

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware

from app.schemas import (
    GameTurnRequest,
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
from app.repositories.sessions import (
    append_turn,
    create_session,
    delete_session,
    get_session,
    list_sessions,
)
from app.services.story_director import direct_story_turn
from app.services.world_compiler import compile_world

app = FastAPI(
    title="Project Eden API",
    description="Local world compiler, save system, and AI-directed story runtime for Project Eden.",
    version="0.2.0",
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
    allow_methods=["GET", "POST", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type", "Authorization"],
)


@app.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok", "service": "project-eden-api", "version": "0.2.0"}


@app.post("/api/worlds/compile", response_model=WorldCompileResponse)
async def compile_world_endpoint(request: WorldCompileRequest) -> WorldCompileResponse:
    world, model, cache = await compile_world(request)
    return WorldCompileResponse(world=world, model=model, cache=cache)


@app.post("/api/game/turn", response_model=GameTurnResponse)
async def game_turn_endpoint(request: GameTurnRequest) -> GameTurnResponse:
    turn, model, cache = await direct_story_turn(request)
    return GameTurnResponse(turn=turn, model=model, cache=cache)


@app.post("/api/sessions", response_model=SessionCreateResponse)
def create_session_endpoint(request: SessionCreateRequest) -> SessionCreateResponse:
    created = create_session(request.world, request.opening_turn, request.title)
    return SessionCreateResponse(**created)


@app.get("/api/sessions", response_model=SessionListResponse)
def list_sessions_endpoint() -> SessionListResponse:
    return SessionListResponse(sessions=list_sessions())


@app.get("/api/sessions/{session_id}", response_model=SessionDetail)
def get_session_endpoint(session_id: str) -> SessionDetail:
    session = get_session(session_id)
    if session is None:
        raise HTTPException(status_code=404, detail="存档不存在或已被删除。")
    return SessionDetail(**session)


@app.post("/api/sessions/{session_id}/turns", response_model=SessionTurnResponse)
async def create_session_turn_endpoint(
    session_id: str,
    request: SessionTurnRequest,
) -> SessionTurnResponse:
    session = get_session(session_id)
    if session is None:
        raise HTTPException(status_code=404, detail="存档不存在或已被删除。")

    game_request = GameTurnRequest(
        world=session["world"],
        history=session["history"],
        player_action=request.player_action,
    )
    turn, model, cache = await direct_story_turn(game_request)
    next_history = [*session["history"], request.player_action]
    turn_index = append_turn(
        session_id=session_id,
        player_action=request.player_action,
        turn=turn,
        history=next_history,
        expected_turn_count=session["turn_count"],
    )
    if turn_index is None:
        raise HTTPException(
            status_code=409,
            detail="存档已在其他操作中更新，请重新载入后继续。",
        )

    return SessionTurnResponse(
        turn=turn,
        model=model,
        cache=cache,
        session_id=session_id,
        turn_index=turn_index,
    )


@app.delete("/api/sessions/{session_id}", response_model=SessionDeleteResponse)
def delete_session_endpoint(session_id: str) -> SessionDeleteResponse:
    return SessionDeleteResponse(deleted=delete_session(session_id))
