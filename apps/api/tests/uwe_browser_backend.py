"""Disposable loopback browser fixture: real accepted UWE state, no providers."""
import socket
import tempfile
from pathlib import Path
import pytest
import uvicorn


def main():
    with tempfile.TemporaryDirectory(prefix="eden-uwe-browser-") as directory:
        with pytest.MonkeyPatch.context() as patch:
            patch.setenv("EDEN_DATABASE_PATH",str(Path(directory)/"fixture.sqlite"))
            patch.setenv("EDEN_BUDGET_ENABLED","false")
            from app import main as api
            from app.schemas import StateDelta,CacheMetrics
            from app.services import ame_market,jev_simulation,llm_client,story_director
            from app.services.oae_organization import CONFIG
            from app.repositories.sessions import create_session,get_session,append_turn
            from test_ame_market import base,case
            from test_uwe_evolution import society,credit,mandate
            from test_uwe_long_run import step
            from test_oae_operations import OPENING

            def forbidden(*args,**kwargs):
                raise AssertionError("UWE browser fixture forbids external network")
            class Disabled:
                configured=False
                async def complete(self,*args,**kwargs): forbidden()
                async def evaluate(self,*args,**kwargs): forbidden()
            patch.setattr(llm_client.httpx,"AsyncClient",forbidden)
            patch.setattr(jev_simulation,"JevClient",Disabled)
            patch.setattr(story_director,"OpenAICompatibleClient",Disabled)
            async def story(*args,**kwargs):
                return OPENING,StateDelta(time_advance_minutes=15),"local-fallback",CacheMetrics()
            patch.setattr(api,"direct_story_turn",story)
            w,_=case(base(demand=0,background={"production":0},credit=credit(),
                society=society(cohorts=[{"id":"owners","initial":100}],social_mandates=[
                    mandate(observers={"worker":0,"hero":0})])))
            w.world_bible.mechanics[CONFIG]["organizations"]["guild"]["assignments"]["hero"]="manager"
            sid=create_session(w,OPENING)["session_id"]
            old=get_session(sid)
            out=step(w,old["world_state"])
            assert append_turn(sid,"等待",OPENING,["等待"],out,old["turn_count"],
                runtime_metadata=old["runtime_metadata"],expected_runtime_metadata=old["runtime_metadata"])==1
            with socket.socket() as listener:
                listener.bind(("127.0.0.1",0))
                listener.listen(128)
                print(f"UWE_BROWSER_PORT={listener.getsockname()[1]}",flush=True)
                uvicorn.Server(uvicorn.Config(api.app,log_level="warning",access_log=False)).run(sockets=[listener])

if __name__=="__main__":
    main()
