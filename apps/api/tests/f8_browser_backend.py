"""Dedicated loopback-only F8 browser fixture, never a production entrypoint."""
import json
import os
import socket
import tempfile
from functools import partial
from pathlib import Path

import pytest
import uvicorn


def main():
    with tempfile.TemporaryDirectory(prefix="eden-f8-browser-") as directory:
        with pytest.MonkeyPatch.context() as patch:
            # Set the isolated database before importing the application.
            patch.setenv("EDEN_DATABASE_PATH", str(Path(directory) / "fixture.db"))
            patch.setenv("EDEN_BUDGET_ENABLED", "false")
            from app import main as api
            from app.schemas import StoryTurn, Choice
            from app.services import jev_simulation, llm_client, story_director, world_review
            from app.services.completion_port import ModelResult
            from app.services.decision_router import route_player_action
            from app.services.mock_jev_client import MockJevClient
            from test_player_relationship_evidence import make_world, relation, story
            from test_structured_actions import semantic_world
            from test_world_review_lifecycle import install_mock

            def no_http(*args, **kwargs):
                raise AssertionError("F8 browser fixture forbids external HTTP")

            patch.setattr(llm_client.httpx, "AsyncClient", no_http)

            class DisabledSocial:
                configured = False

                async def evaluate(self, *args, **kwargs):
                    raise AssertionError("social provider must not be invoked")

            patch.setattr(jev_simulation, "JevClient", DisabledSocial)
            patch.setattr(api, "review_workspace", world_review.ReviewWorkspace())
            world = make_world()
            world.world_bible.mechanics = semantic_world().world_bible.mechanics
            # Reviewed map connection: no speculative model movement to an
            # unknown or inaccessible location is needed in the browser flow.
            next(l for l in world.world_bible.locations if l.id=="harbor").connections=["archive"]
            next(l for l in world.world_bible.locations if l.id=="archive").connections=["harbor"]
            world.title = "港口浏览器验收"
            install_mock(patch, world.model_dump(mode="json"))
            jev = MockJevClient([{"answers": {"route": {
                "type": "choice", "choice": "local_1", "confidence": .95}},
                "usage": {"input_tokens": 12, "output_tokens": 2}},
                {"answers":{"route":{"type":"choice","choice":"story","confidence":.95}},
                 "usage":{"input_tokens":12,"output_tokens":2}}])
            async def route(request,*,runtime_metadata=None):
                return await route_player_action(request,runtime_metadata=runtime_metadata,
                    jev_client=jev,extended_semantics=request.player_action=="与在场人物交流")
            patch.setattr(api,"route_player_action",route)

            class Primary:
                configured = True
                model = "fake-f8-browser"

                async def complete(self, messages, **kwargs):
                    action = json.loads(messages[-1]["content"])["player_action"]
                    if action == "与在场人物交流":
                        event = story()
                        event["summary"] = "玩家与米拉讨论港口库存"
                        delta = {"time_advance_minutes": 0, "events": [event],
                                 "relationship_changes": [relation("help")],
                                 "task_updates": [{"id": "inventory-check", "title": "核对港口库存",
                                                   "owner_character_ids": ["hero", "mira"],
                                                   "location_id": "harbor", "status": "in_progress",
                                                   "progress": 40, "source_event_id": "help"}]}
                        turn = StoryTurn(chapter="港口协作", narration=event["summary"],
                                         speaker_name="米拉", speaker_role="档案管理员",
                                         dialogue="我们正在讨论库存记录。",
                                         choices=[Choice(id="archive", label="前往档案馆", intent="explore")])
                    elif action == "前往档案馆":
                        delta = {"time_advance_minutes": 15, "current_location_id": "archive"}
                        turn = StoryTurn(chapter="探索档案馆", narration="你来到档案馆。",
                                         speaker_name="旁白", speaker_role="叙事",
                                         dialogue="新的地点已开放。")
                    else:
                        raise AssertionError("unexpected story action: " + action)
                    return ModelResult(content=json.dumps({
                        "turn": turn.model_dump(mode="json"), "state_delta": delta}, ensure_ascii=False),
                        model=self.model, usage={"prompt_tokens": 20, "completion_tokens": 10})

            primary = Primary()
            patch.setattr(story_director, "OpenAICompatibleClient", lambda: primary)
            # An OS-assigned port avoids collisions with real local Eden.
            with socket.socket() as listener:
                listener.bind(("127.0.0.1", 0))
                listener.listen(128)
                port = listener.getsockname()[1]
                print(f"F8_BROWSER_PORT={port}", flush=True)
                uvicorn.Server(uvicorn.Config(api.app, log_level="warning",
                                              access_log=False)).run(sockets=[listener])


if __name__ == "__main__":
    main()
