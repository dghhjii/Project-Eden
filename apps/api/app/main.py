import os

from dotenv import load_dotenv

load_dotenv()

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.schemas import (
    GameTurnRequest,
    GameTurnResponse,
    WorldCompileRequest,
    WorldCompileResponse,
)
from app.services.story_director import direct_story_turn
from app.services.world_compiler import compile_world

app = FastAPI(
    title="Project Eden API",
    description="World compiler and AI-directed story runtime for Project Eden.",
    version="0.1.0",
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
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["Content-Type", "Authorization"],
)


@app.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok", "service": "project-eden-api", "version": "0.1.0"}


@app.post("/api/worlds/compile", response_model=WorldCompileResponse)
async def compile_world_endpoint(request: WorldCompileRequest) -> WorldCompileResponse:
    world, model, cache = await compile_world(request)
    return WorldCompileResponse(world=world, model=model, cache=cache)


@app.post("/api/game/turn", response_model=GameTurnResponse)
async def game_turn_endpoint(request: GameTurnRequest) -> GameTurnResponse:
    turn, model, cache = await direct_story_turn(request)
    return GameTurnResponse(turn=turn, model=model, cache=cache)
