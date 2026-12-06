"""N14-03 browser backend: real F5 review + N02 grant + URE2 saved action.

Loopback-only fixture. F5 compiler, primary completion and JEV are fake;
SQLite is disposable. No real provider, external HTTP, or player save is used.
"""
import json
import socket
import tempfile
from functools import partial
from pathlib import Path

import pytest
import uvicorn
from fastapi.testclient import TestClient


def main():
    with tempfile.TemporaryDirectory(prefix="eden-n14-browser-") as directory:
        with pytest.MonkeyPatch.context() as patch:
            patch.setenv("EDEN_DATABASE_PATH", str(Path(directory) / "fixture.db"))
            patch.setenv("EDEN_BUDGET_ENABLED", "false")

            from app import main as api
            from app.schemas import StoryTurn
            from app.services import jev_simulation, llm_client, world_review
            from app.services.completion_port import ModelResult
            from app.services.decision_router import ActionRoute
            from app.services.mock_jev_client import MockJevClient
            from app.services.social_transition import run_jev_social_simulation
            from app.services.story_director import direct_story_turn
            from test_npl2_n14_ure_bridge import _world_with_npl_ure_bridge
            from test_world_review_lifecycle import (
                compile_draft, confirm, edit, install_mock, ok, receipt,
            )

            def no_http(*args, **kwargs):
                raise AssertionError("N14 browser fixture forbids external HTTP")

            patch.setattr(llm_client.httpx, "AsyncClient", no_http)

            class DisabledSocial:
                configured = False

                async def evaluate(self, *args, **kwargs):
                    raise AssertionError("live social provider must not be invoked")

            patch.setattr(jev_simulation, "JevClient", DisabledSocial)
            patch.setattr(api, "review_workspace", world_review.ReviewWorkspace())

            world = _world_with_npl_ure_bridge()
            compiler = install_mock(patch, world.model_dump(mode="json"))

            class Primary:
                configured = True
                model = "fake-n14-browser"

                def __init__(self):
                    self.calls = []

                async def complete(self, messages, **kwargs):
                    action = json.loads(messages[-1]["content"])["player_action"]
                    self.calls.append(action)
                    if action == "使用矿石":
                        narration = "你检查了矿石储备，并尝试使用矿石。"
                        dialogue = "现有矿石不足，先确认补给情况。"
                        delta = {
                            "time_advance_minutes": 0,
                            "rule_actions": [{
                                "action_id": "use_ore",
                                "summary": "使用矿石",
                            }],
                        }
                    elif action == "冶炼矿石":
                        narration = "冶炼工序已经完成，新的产物已入库。"
                        dialogue = "铁锭和炉渣都已记录。"
                        delta = {"time_advance_minutes": 0}
                    else:
                        raise AssertionError("unexpected N14 browser action: " + action)

                    turn = StoryTurn(
                        chapter="港口冶炼工坊",
                        narration=narration,
                        speaker_name=world.protagonist_name,
                        speaker_role=world.protagonist_role,
                        dialogue=dialogue,
                        choices=[],
                    )
                    return ModelResult(
                        content=json.dumps({
                            "turn": turn.model_dump(mode="json"),
                            "state_delta": delta,
                        }, ensure_ascii=False),
                        model=self.model,
                        usage={"prompt_tokens": 20, "completion_tokens": 10},
                    )

            primary = Primary()

            async def fake_route(request, *, runtime_metadata=None):
                return ActionRoute(mode="deepseek", reason="fake N14 browser route")

            director_reply = {
                "answers": {
                    "director_opportunity": {
                        "choice": "grant:ore",
                        "confidence": 0.95,
                    },
                },
                "usage": {"input_tokens": 20, "output_tokens": 2},
            }
            director = MockJevClient([director_reply] * 8)
            social = MockJevClient(configured=False)

            patch.setattr(api, "route_player_action", fake_route)
            patch.setattr(
                api, "direct_story_turn",
                partial(direct_story_turn, completion_client=primary),
            )
            patch.setattr(
                api, "run_jev_social_simulation",
                partial(run_jev_social_simulation, jev_client=social),
            )
            patch.setattr(
                api, "coordinate_turn",
                partial(api.coordinate_turn, director_port=director),
            )

            with TestClient(api.app, raise_server_exceptions=False) as client:
                pending = ok(compile_draft(client, source=""))
                reviewed = ok(edit(client, pending, world.model_dump(mode="json")))
                created = ok(confirm(client, reviewed))
                session_id = created["session_id"]
                assert receipt(client, session_id)["status"] == "user_confirmed"
                assert len(compiler.calls) == 1

                session_path = f"/api/sessions/{session_id}"
                initial = ok(client.get(session_path))
                assert initial["world_state"]["turn_index"] == 0
                assert initial["world_state"]["entity_attributes"]["character:hero"] == {
                    "ore": 0, "flux": 10, "iron": 0, "slag": 0,
                }
                options = ok(client.get(session_path + "/action-options"))
                assert not any(
                    item["selection"]["action_id"] == "smelt"
                    for item in options["options"]
                )

                print(f"N14_BROWSER_SESSION={session_id}", flush=True)

            # The browser drives both turns against this same reviewed session.
            with socket.socket() as listener:
                listener.bind(("127.0.0.1", 0))
                listener.listen(128)
                port = listener.getsockname()[1]
                print(f"N14_BROWSER_PORT={port}", flush=True)
                uvicorn.Server(uvicorn.Config(
                    api.app, log_level="warning", access_log=False,
                )).run(sockets=[listener])


if __name__ == "__main__":
    main()
