"""Disposable F11 browser server. Real application + SQLite, synthetic images only."""
import hashlib
import json
import socket
import tempfile
from pathlib import Path

import pytest
import uvicorn
from PIL import Image, ImageDraw
from fastapi import HTTPException
from fastapi.responses import FileResponse


def main():
    with tempfile.TemporaryDirectory(prefix="eden-f11-browser-") as directory:
        root = Path(directory)
        with pytest.MonkeyPatch.context() as patch:
            patch.setenv("EDEN_DATABASE_PATH", str(root / "fixture.db"))
            patch.setenv("EDEN_BUDGET_ENABLED", "false")
            from app import main as api
            from app.database import PROJECT_ROOT
            from app.repositories import full_portraits
            from app.repositories.sessions import create_session
            from app.schemas import CharacterProfile, SceneCharacterPlan, ScenePlan
            from app.services import llm_client
            from app.services.scene_director import normalize_scene_plan
            from app.schemas import WorldState
            from test_scene_director import make_world, make_turn

            def no_http(*args, **kwargs):
                raise AssertionError("F11 fixture forbids external HTTP")

            patch.setattr(llm_client.httpx, "AsyncClient", no_http)
            files = {}
            entries = []
            for key, sex, age, color in [
                ("fixture_a", "female", "young", (30, 130, 220, 255)),
                ("fixture_b", "female", "young", (220, 50, 100, 255)),
                ("fixture_c", "male", "old", (120, 200, 60, 255)),
                ("fixture_missing", "male", "middle", (200, 110, 40, 255)),
            ]:
                file = root / (key + ".png")
                image = Image.new("RGBA", (512, 768))
                ImageDraw.Draw(image).rectangle((100, 50, 411, 767), fill=color)
                image.save(file, "PNG")
                url = f"/assets/eden-pack/full-portraits/{sex}/{key}.png"
                entries.append({"id": key, "sex": sex, "age": age, "src": url,
                                "width": 512, "height": 768,
                                "sha256": hashlib.sha256(file.read_bytes()).hexdigest()})
                if key != "fixture_missing":
                    files[(sex, key + ".png")] = file
            manifest = root / "manifest.json"
            manifest.write_text(json.dumps({"version": 2, "packVersion": "fixture-only",
                                             "portraits": entries}), encoding="utf-8")
            patch.setattr(full_portraits, "MANIFEST", manifest)

            @api.app.get("/assets/eden-pack/full-portraits/manifest.json")
            def test_catalogue():
                return FileResponse(manifest, media_type="application/json")

            @api.app.get("/assets/eden-pack/full-portraits/{sex}/{filename}")
            def test_image(sex: str, filename: str):
                file = files.get((sex, filename))
                if sex == "placeholders" and filename in {"male.png", "female.png"}:
                    file = PROJECT_ROOT / "apps/web/public/assets/eden-pack/full-portraits/placeholders" / filename
                if file is None or not file.is_file():
                    raise HTTPException(status_code=404)
                return FileResponse(file, media_type="image/png")

            world = make_world()
            world.id = "f11-browser-fixture"
            world.world_bible.characters[1].appearance = "性别：女；年龄段：青年；"
            world.world_bible.characters.extend([
                CharacterProfile(id="npc_two", name="青年乙", appearance="性别：女；年龄段：青年；"),
                CharacterProfile(id="npc_old", name="老年丙", appearance="性别：男；年龄段：老年；"),
                CharacterProfile(id="npc_missing", name="中年丁", appearance="性别：男；年龄段：中年；"),
            ])
            # Deliberate duplicate display name: only the actual speaker ID may be highlighted.
            world.world_bible.characters[2].name = world.world_bible.characters[1].name
            slots = ("far_left", "left", "center", "right", "far_right")
            scene = ScenePlan(background_location_id="harbor", characters=[
                SceneCharacterPlan(character_id=c.id, slot=slot)
                for c, slot in zip(world.world_bible.characters, slots)
            ])
            turn = make_turn(scene)
            turn.speaker_name = world.world_bible.characters[1].name
            turn = normalize_scene_plan(world, WorldState(current_location_id="harbor"), turn)
            create_session(world, turn)
            with socket.socket() as listener:
                listener.bind(("127.0.0.1", 0))
                listener.listen(128)
                print(f"F11_BROWSER_PORT={listener.getsockname()[1]}", flush=True)
                uvicorn.Server(uvicorn.Config(api.app, log_level="warning",
                                              access_log=False)).run(sockets=[listener])


if __name__ == "__main__":
    main()
