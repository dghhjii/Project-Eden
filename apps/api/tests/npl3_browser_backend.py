"""NPL3 browser fixture: isolated real SQLite/F3; external network forbidden."""
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
import socket
import pytest
import uvicorn


def main():
    with TemporaryDirectory(prefix="eden-npl3-browser-") as directory:
        with pytest.MonkeyPatch.context() as patch:
            patch.setenv("EDEN_DATABASE_PATH",str(Path(directory)/"fixture.db"))
            patch.setenv("EDEN_BUDGET_ENABLED","false")
            patch.setenv("JEV_ENABLED","false")
            from app import main as api
            from app.repositories.sessions import create_session
            from app.services import llm_client,jev_simulation,world_compiler
            from test_npl3_configuration import OfflineJev
            from test_npl3_presentation import case
            from test_npl3_mechanism import OPENING

            def no_http(*args,**kwargs):
                raise AssertionError("NPL3 fixture forbids external HTTP")

            async def no_story(*args,**kwargs):
                raise AssertionError("explicit mechanism and auto-action must not call prose")

            patch.setattr(llm_client.httpx,"AsyncClient",no_http)
            patch.setattr(api,"direct_story_turn",no_story)
            patch.setattr(api,"JevClient",OfflineJev)
            patch.setattr(jev_simulation,"JevClient",OfflineJev)
            # Only the compiler output is a deterministic synthetic fixture.
            # The review revision, confirmation, save and reset stay real.
            compile_candidate=world_compiler.compile_world_candidate
            class Disabled:
                configured=False
            patch.setattr(world_compiler,"OpenAICompatibleClient",Disabled)
            async def synthetic_compile(request):
                candidate=await compile_candidate(request)
                fixture,_=case()
                fixture.id=candidate.world.id
                return replace(candidate,world=fixture)
            patch.setattr(world_compiler,"compile_world_candidate",synthetic_compile)
            world,_=case()
            from app.domain.entities import EntityDefinition,EntityRef,EntityProvenance,ComponentInstance
            from app.repositories.npl3_checkpoints import KIND,CONFIG
            world.world_bible.entities.append(EntityDefinition(ref=EntityRef(kind=KIND,id="rewind"),name="回溯",
                provenance=EntityProvenance(note="Synthetic reviewed browser rewind policy"),
                components={CONFIG:ComponentInstance(type_id=CONFIG,data={"owner_id":"hero","max_turn_distance":8})}))
            create_session(world,OPENING)
            with socket.socket() as listener:
                listener.bind(("127.0.0.1",0))
                listener.listen(128)
                print(f"NPL3_BROWSER_PORT={listener.getsockname()[1]}",flush=True)
                uvicorn.Server(uvicorn.Config(api.app,log_level="warning",access_log=False)).run(sockets=[listener])


if __name__=="__main__":
    main()
