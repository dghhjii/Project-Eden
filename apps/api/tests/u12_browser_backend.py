"""Loopback-only U12 browser acceptance: real API/SQLite, synthetic JEV only."""
from pathlib import Path
from tempfile import TemporaryDirectory
import socket

import pytest
import uvicorn


def main():
    with TemporaryDirectory(prefix="eden-u12-browser-") as directory:
        with pytest.MonkeyPatch.context() as patch:
            patch.setenv("EDEN_DATABASE_PATH", str(Path(directory) / "fixture.db"))
            patch.setenv("EDEN_BUDGET_ENABLED", "false")
            from app import main as api
            from app.repositories.sessions import create_session
            from app.schemas import WorldDefinition
            from app.services import decision_router, llm_client, jev_simulation
            from app.services.ure_recipe_capabilities import build_recipe_capabilities
            from app.services.world_profile import resolve_world_profile
            from test_player_relationship_evidence import make_world, opening
            from test_ure2_u10_composition_complete import _layer
            from test_ure2_u11_recipe_consumers import FakeJev, graph

            def no_http(*args, **kwargs):
                raise AssertionError("U12 fixture forbids external HTTP")

            async def no_story(*args, **kwargs):
                raise AssertionError("recipe preview/confirmation must not call story/social providers")

            patch.setattr(llm_client.httpx, "AsyncClient", no_http)
            patch.setattr(api, "direct_story_turn", no_story)
            patch.setattr(api, "run_jev_social_simulation", no_story)
            fake = FakeJev(graph())
            patch.setattr(decision_router, "JevClient", lambda: fake)

            world = make_world()
            world.title = "U12 合成工坊验收"
            template = _layer({})
            mechanics = {
                "version": 1,
                "attributes": {k: template["attributes"][k] for k in ("ore", "iron", "skill")},
                "actions": {k: template["actions"][k] for k in ("smelt", "train")},
            }
            mechanics["actions"]["train"]["reviewed_evolution"]["owner_key"] = "character:hero"
            world.world_bible.mechanics = mechanics
            world = WorldDefinition.model_validate(world.model_dump(mode="json"))
            created = create_session(world, opening())
            caps = build_recipe_capabilities(world, created["world_state"],
                resolve_world_profile(world.world_bible).rule_package, actor_key="character:hero")
            assert set(caps) == {"smelt", "train"}
            # No route override: the production preview, F2/F3 settlement and
            # SQLite audit paths are used by every browser request.
            with socket.socket() as listener:
                listener.bind(("127.0.0.1", 0))
                listener.listen(128)
                print(f"U12_BROWSER_PORT={listener.getsockname()[1]}", flush=True)
                uvicorn.Server(uvicorn.Config(api.app, log_level="warning",
                                              access_log=False)).run(sockets=[listener])


if __name__ == "__main__":
    main()
