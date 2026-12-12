"""Browser fixture for the optional W3 upgrade, with private temporary SQLite."""
from pathlib import Path
import socket
import tempfile
import pytest
import uvicorn


def main():
    with tempfile.TemporaryDirectory(prefix="eden-recovery-browser-") as scratch, pytest.MonkeyPatch.context() as patch:
        patch.setenv("EDEN_DATABASE_PATH",str(Path(scratch)/"fixture.sqlite"))
        patch.delenv("LLM_API_KEY",raising=False)
        patch.delenv("JEV_API_KEY",raising=False)
        from app import main as api
        from app.services import llm_client
        from app.repositories.sessions import create_session
        from test_f6_exit_matrix import NEUTRAL
        from test_structured_actions import world_fixture

        def forbidden(*args, **kwargs):
            raise AssertionError("legacy recovery uses no provider")
        patch.setattr(llm_client.httpx,"AsyncClient",forbidden)
        world=world_fixture(resource="energy",label="精力",consumer="消耗精力")
        world.world_bible.mechanics["attributes"]["energy"]["default"]=0
        create_session(world,NEUTRAL,"合成旧存档")
        with socket.socket() as listener:
            listener.bind(("127.0.0.1",0))
            listener.listen(64)
            print(f"RECOVERY_BROWSER_PORT={listener.getsockname()[1]}",flush=True)
            uvicorn.Server(uvicorn.Config(api.app,log_level="warning",access_log=False)).run(sockets=[listener])


if __name__=="__main__":
    main()
