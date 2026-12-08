"""V2-only session-owned presentation data. No legacy appearance migration."""
import base64
import binascii
import hashlib
import io
import json
import secrets
from collections import Counter
from typing import Annotated, Literal

from PIL import Image, ImageOps, UnidentifiedImageError
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from app.database import get_connection, get_database_generation

AssetId = Annotated[str, StringConstraints(pattern=r"^[a-z0-9][a-z0-9_-]{0,63}$")]
MAX_UPLOAD = 4 * 1024 * 1024
MAX_NORMALIZED = 2 * 1024 * 1024


class FullPortraitProfile(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    version: Literal[2]
    portraitId: AssetId
    source: Literal["catalog", "player-upload"]
    packVersion: AssetId
    sex: Literal["male", "female"]


class StoredPortrait(FullPortraitProfile):
    png: str | None = Field(default=None, max_length=4 * ((MAX_NORMALIZED + 2) // 3))

    @model_validator(mode="after")
    def source_data(self):
        if (self.source == "player-upload") != (self.png is not None):
            raise ValueError("Invalid portrait storage")
        if self.source == "player-upload" and (self.packVersion != "player-upload" or len(self.portraitId) != 64):
            raise ValueError("Invalid upload identifier")
        return self


class FullPortraitInitialization(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    generation: int = Field(ge=0)


class PlayerPortraitEdit(FullPortraitInitialization):
    expected_profile: FullPortraitProfile | None
    portrait_id: AssetId | None = None
    image_base64: str | None = Field(default=None, max_length=4 * ((MAX_UPLOAD + 2) // 3))
    sex: Literal["male", "female"] | None = None

    @model_validator(mode="after")
    def one_selection(self):
        if (self.portrait_id is None) == (self.image_base64 is None):
            raise ValueError("Choose one catalogue image or upload")
        if (self.image_base64 is not None) != (self.sex is not None):
            raise ValueError("Upload requires a presentation sex")
        return self


class AppearanceConflict(ValueError):
    pass


def _character_ids(raw_world):
    world = json.loads(raw_world)
    return {c["id"] for c in world["world_bible"]["characters"] if c.get("id")}


def _check_owner(connection, session_id, character_id):
    row = connection.execute(
        "SELECT w.world_json FROM game_sessions s JOIN worlds w ON w.id=s.world_id WHERE s.id=?",
        (session_id,)).fetchone()
    if row is None or character_id not in _character_ids(row[0]):
        raise KeyError("Unknown saved session or character")
    return json.loads(row[0])



def _player(world, character_id):
    matches = [c for c in world["world_bible"]["characters"]
               if c.get("name") == world.get("protagonist_name")]
    return len(matches) == 1 and matches[0].get("id") == character_id


def _profile(raw):
    if not raw:
        return None
    data = json.loads(raw)
    # Pre-release V1 records are obsolete, not migrated. Only a later explicit
    # V2 assignment replaces this presentation row, never the game snapshot.
    if isinstance(data, dict) and type(data.get("version")) is int and data["version"] == 1:
        return None
    return StoredPortrait.model_validate(data)


def _public(profile):
    return FullPortraitProfile.model_validate(profile.model_dump(exclude={"png"})) if profile else None


def _read(connection, session_id, character_id):
    row = connection.execute(
        "SELECT profile_json FROM session_appearances WHERE session_id=? AND character_id=?",
        (session_id, character_id)).fetchone()
    return _profile(row[0]) if row else None


def _write(connection, session_id, character_id, profile):
    connection.execute(
        "INSERT INTO session_appearances(session_id,character_id,profile_json) VALUES(?,?,?) "
        "ON CONFLICT(session_id,character_id) DO UPDATE SET profile_json=excluded.profile_json",
        (session_id, character_id, profile.model_dump_json()))


def _record(profile, sex=None):
    return {"generation": get_database_generation(), "profile": _public(profile),
            "sex": profile.sex if profile else sex}


def read_appearance(session_id, character_id):
    from app.repositories.full_portraits import portrait_identity
    with get_connection() as connection:
        world = _check_owner(connection, session_id, character_id)
        character = next(c for c in world["world_bible"]["characters"] if c["id"] == character_id)
        return _record(_read(connection, session_id, character_id), portrait_identity(character)[0])


def initialize_full_appearance(session_id, character_id, request: FullPortraitInitialization):
    from app.repositories.full_portraits import load_catalogue, portrait_identity
    with get_connection() as connection:
        connection.execute("BEGIN IMMEDIATE")
        if request.generation != get_database_generation():
            raise AppearanceConflict("Database generation changed")
        world = _check_owner(connection, session_id, character_id)
        character = next(c for c in world["world_bible"]["characters"] if c["id"] == character_id)
        sex, age = portrait_identity(character)
        current = _read(connection, session_id, character_id)
        if current:
            return _record(current, sex)
        if character.get("name") == world.get("protagonist_name"):
            return _record(None, sex)
        catalogue = load_catalogue() if sex else None
        candidates = [p for p in catalogue.portraits if p.sex == sex and
                      (age is None or p.age == age)] if catalogue else []
        if not candidates:
            return _record(None, sex)
        usage = Counter()
        for (raw,) in connection.execute(
                "SELECT profile_json FROM session_appearances WHERE session_id=?", (session_id,)):
            stored = _profile(raw)
            if stored and stored.source == "catalog":
                usage[stored.portraitId] += 1
        minimum = min(usage[p.id] for p in candidates)
        chosen = secrets.choice([p for p in candidates if usage[p.id] == minimum])
        profile = StoredPortrait(version=2, portraitId=chosen.id, source="catalog",
                                 packVersion=catalogue.packVersion, sex=chosen.sex)
        _write(connection, session_id, character_id, profile)
        return _record(profile)


def _decode_png(encoded):
    try:
        raw = base64.b64decode(encoded, validate=True)
        if len(raw) > MAX_NORMALIZED:
            raise ValueError("Image exceeds storage limit")
        with Image.open(io.BytesIO(raw), formats=["PNG"]) as image:
            if image.size != (512, 768) or image.mode != "RGBA" or getattr(image, "n_frames", 1) != 1:
                raise ValueError("Invalid stored PNG")
            image.load()
        return raw
    except (binascii.Error, OSError, Image.DecompressionBombError, SyntaxError) as exc:
        raise ValueError("Invalid stored image") from exc


def _normalize_upload(encoded):
    try:
        raw = base64.b64decode(encoded, validate=True)
        if not 0 < len(raw) <= MAX_UPLOAD:
            raise ValueError("Image exceeds upload limit")
        with Image.open(io.BytesIO(raw), formats=["PNG", "JPEG", "WEBP"]) as image:
            w, h = image.size
            if not (1 <= w <= 4096 and 1 <= h <= 4096 and w * h <= 4_194_304):
                raise ValueError("Image pixel limit exceeded")
            if getattr(image, "n_frames", 1) != 1:
                raise ValueError("Animated images are not supported")
            image.load()
            fitted = ImageOps.contain(ImageOps.exif_transpose(image).convert("RGBA"),
                                       (512, 768), Image.Resampling.LANCZOS)
            canvas = Image.new("RGBA", (512, 768))
            canvas.paste(fitted, ((512 - fitted.width) // 2, 768 - fitted.height))
            if canvas.getchannel("A").getbbox() is None:
                raise ValueError("Empty image")
            output = io.BytesIO()
            canvas.save(output, "PNG", optimize=True)
        png = output.getvalue()
        if len(png) > MAX_NORMALIZED:
            raise ValueError("Normalized image exceeds limit")
        return png
    except (binascii.Error, OSError, Image.DecompressionBombError, SyntaxError) as exc:
        raise ValueError("Invalid image") from exc


def edit_player_appearance(session_id, character_id, request: PlayerPortraitEdit):
    from app.repositories.full_portraits import load_catalogue
    with get_connection() as connection:
        connection.execute("BEGIN IMMEDIATE")
        if request.generation != get_database_generation():
            raise AppearanceConflict("Database generation changed")
        world = _check_owner(connection, session_id, character_id)
        if not _player(world, character_id):
            raise PermissionError("Only the uniquely identified protagonist may be edited")
        if _public(_read(connection, session_id, character_id)) != request.expected_profile:
            raise AppearanceConflict("Appearance changed; reopen editor")
        if request.portrait_id is not None:
            catalogue = load_catalogue()
            chosen = next((p for p in catalogue.portraits if p.id == request.portrait_id), None) if catalogue else None
            if chosen is None:
                raise ValueError("Unknown catalogue portrait")
            profile = StoredPortrait(version=2, portraitId=chosen.id, source="catalog",
                                     packVersion=catalogue.packVersion, sex=chosen.sex)
        else:
            png = _normalize_upload(request.image_base64)
            profile = StoredPortrait(version=2, portraitId=hashlib.sha256(png).hexdigest(),
                                     source="player-upload", packVersion="player-upload",
                                     sex=request.sex, png=base64.b64encode(png).decode("ascii"))
        _write(connection, session_id, character_id, profile)
        return _record(profile)


def read_player_image(session_id, character_id, portrait_id):
    with get_connection() as connection:
        world = _check_owner(connection, session_id, character_id)
        profile = _read(connection, session_id, character_id)
        if not _player(world, character_id) or not profile or profile.source != "player-upload" or profile.portraitId != portrait_id:
            raise KeyError("Image not found")
        png = _decode_png(profile.png)
        if hashlib.sha256(png).hexdigest() != profile.portraitId:
            raise ValueError("Invalid stored image digest")
        return png


def validate_saved_appearances(connection):
    for character_id, raw, world in connection.execute(
        "SELECT a.character_id,a.profile_json,w.world_json FROM session_appearances a "
        "JOIN game_sessions s ON a.session_id=s.id JOIN worlds w ON s.world_id=w.id"):
        if character_id not in _character_ids(world):
            raise ValueError("Invalid saved appearance owner")
        profile = _profile(raw)
        if profile and profile.source == "player-upload":
            if not _player(json.loads(world), character_id) or hashlib.sha256(_decode_png(profile.png)).hexdigest() != profile.portraitId:
                raise ValueError("Invalid saved image")
