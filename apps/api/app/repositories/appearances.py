"""F11 session-owned presentation metadata, never part of WorldState or model prompts."""
import json
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, TypeAdapter, model_validator
from collections import Counter
import secrets

from app.database import get_connection, get_database_generation

AssetId = Annotated[str, StringConstraints(pattern=r"^[a-z0-9][a-z0-9_-]{0,63}$")]
Layer = Literal["hair_back", "body", "outfit", "face", "eyes", "eyebrows", "nose",
                "mouth", "hair_front", "age", "accessory_ear", "accessory_face", "accessory_head"]
REQUIRED = {"hair_back", "body", "outfit", "face", "eyes", "eyebrows", "nose", "mouth", "hair_front"}


class AppearanceProfile(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    version: Literal[1]
    packVersion: AssetId
    seed: int = Field(ge=0, le=0xffffffff)
    body: Literal["male", "female"]
    skin: AssetId
    hairColor: AssetId
    parts: dict[Layer, AssetId] = Field(max_length=13)

    @model_validator(mode="after")
    def required_parts(self):
        if not REQUIRED <= self.parts.keys():
            raise ValueError("Incomplete appearance profile")
        return self


class FullPortraitProfile(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    version: Literal[2]
    portraitId: AssetId
    source: Literal["catalog"]
    packVersion: AssetId
    sex: Literal["male", "female"]


SavedProfile = TypeAdapter(Annotated[AppearanceProfile | FullPortraitProfile, Field(discriminator="version")])


class FullPortraitInitialization(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    generation: int = Field(ge=0)


class AppearanceInitialization(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    generation: int = Field(ge=0)
    profile: AppearanceProfile


class PlayerAppearanceEdit(AppearanceInitialization):
    # Exact prior profile (including null) prevents an old editor from
    # overwriting a newer selection. Generation also fences database restore.
    expected_profile: AppearanceProfile | None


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


def read_appearance(session_id, character_id):
    with get_connection() as connection:
        _check_owner(connection, session_id, character_id)
        row = connection.execute(
            "SELECT profile_json FROM session_appearances WHERE session_id=? AND character_id=?",
            (session_id, character_id)).fetchone()
        return {"generation": get_database_generation(),
                "profile": SavedProfile.validate_json(row[0]) if row else None}


def initialize_appearance(session_id, character_id, request: AppearanceInitialization):
    with get_connection() as connection:
        connection.execute("BEGIN IMMEDIATE")
        if request.generation != get_database_generation():
            raise AppearanceConflict("Save database restored; reload before assigning appearance")
        _check_owner(connection, session_id, character_id)
        # First writer wins; a remount, retry or changed catalogue cannot reroll
        # the identity. The only source of image URLs is the front-end manifest.
        connection.execute(
            "INSERT INTO session_appearances (session_id, character_id, profile_json) VALUES (?,?,?) "
            "ON CONFLICT(session_id, character_id) DO NOTHING",
            (session_id, character_id, request.profile.model_dump_json()))
        raw = connection.execute(
            "SELECT profile_json FROM session_appearances WHERE session_id=? AND character_id=?",
            (session_id, character_id)).fetchone()[0]
        return {"generation": get_database_generation(),
                "profile": SavedProfile.validate_json(raw)}


def edit_player_appearance(session_id, character_id, request: PlayerAppearanceEdit):
    with get_connection() as connection:
        connection.execute("BEGIN IMMEDIATE")
        if request.generation != get_database_generation():
            raise AppearanceConflict("Database generation changed")
        world = _check_owner(connection, session_id, character_id)
        matches = [c for c in world["world_bible"]["characters"]
                   if c.get("name") == world.get("protagonist_name")]
        if len(matches) != 1 or matches[0].get("id") != character_id:
            raise PermissionError("Only the uniquely identified protagonist may be edited")
        row = connection.execute(
            "SELECT profile_json FROM session_appearances WHERE session_id=? AND character_id=?",
            (session_id, character_id)).fetchone()
        current = SavedProfile.validate_json(row[0]) if row else None
        if isinstance(current, FullPortraitProfile) or current != request.expected_profile:
            raise AppearanceConflict("Appearance changed; reopen editor")
        connection.execute(
            "INSERT INTO session_appearances(session_id,character_id,profile_json) VALUES(?,?,?) "
            "ON CONFLICT(session_id,character_id) DO UPDATE SET profile_json=excluded.profile_json",
            (session_id, character_id, request.profile.model_dump_json()))
        return {"generation": get_database_generation(), "profile": request.profile}


def validate_saved_appearances(connection):
    for character_id, raw, world in connection.execute(
        "SELECT a.character_id,a.profile_json,w.world_json FROM session_appearances a "
        "JOIN game_sessions s ON a.session_id=s.id JOIN worlds w ON s.world_id=w.id"):
        if character_id not in _character_ids(world):
            raise ValueError("Invalid saved appearance owner")
        SavedProfile.validate_json(raw)


def initialize_full_appearance(session_id, character_id, request: FullPortraitInitialization):
    """Choose and insert under the same SQLite transaction, never from client counts."""
    from app.repositories.full_portraits import load_catalogue, portrait_identity

    with get_connection() as connection:
        connection.execute("BEGIN IMMEDIATE")
        if request.generation != get_database_generation():
            raise AppearanceConflict("Database generation changed")
        world = _check_owner(connection, session_id, character_id)
        character = next(c for c in world["world_bible"]["characters"] if c["id"] == character_id)
        sex, age = portrait_identity(character)
        row = connection.execute(
            "SELECT profile_json FROM session_appearances WHERE session_id=? AND character_id=?",
            (session_id, character_id)).fetchone()
        if row:
            profile = SavedProfile.validate_json(row[0])
            return {"generation": get_database_generation(), "profile": profile,
                    "sex": profile.sex if isinstance(profile, FullPortraitProfile) else sex}

        # Player selection has separate authority. Do not automatically assign
        # a protagonist before the new selection UI is available.
        if character.get("name") == world.get("protagonist_name"):
            return {"generation": get_database_generation(), "profile": None, "sex": sex}
        catalogue = load_catalogue() if sex else None
        candidates = [p for p in catalogue.portraits if p.sex == sex and
                      (age is None or p.age == age)] if catalogue else []
        profile = None
        if candidates:
            usage = Counter()
            for (raw,) in connection.execute(
                    "SELECT profile_json FROM session_appearances WHERE session_id=?", (session_id,)):
                stored = SavedProfile.validate_json(raw)
                if isinstance(stored, FullPortraitProfile):
                    usage[stored.portraitId] += 1
            minimum = min(usage[p.id] for p in candidates)
            chosen = secrets.choice([p for p in candidates if usage[p.id] == minimum])
            profile = FullPortraitProfile(version=2, portraitId=chosen.id,
                                          source="catalog", packVersion=catalogue.packVersion,
                                          sex=chosen.sex)
            connection.execute(
                "INSERT INTO session_appearances(session_id,character_id,profile_json) VALUES(?,?,?)",
                (session_id, character_id, profile.model_dump_json()))
        return {"generation": get_database_generation(), "profile": profile, "sex": sex}
