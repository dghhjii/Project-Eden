"""F11 V2 local catalogue and conservative presentation-only identity matching."""
from pathlib import Path
import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.database import PROJECT_ROOT
from app.repositories.appearances import AssetId

Sex = Literal["male", "female"]
Age = Literal["young", "middle", "old"]
MANIFEST = PROJECT_ROOT / "apps/web/public/assets/eden-pack/full-portraits/manifest.json"
MAX_MANIFEST_BYTES = 4_000_000


class PortraitEntry(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    id: AssetId
    sex: Sex
    age: Age
    src: str
    width: Literal[512]
    height: Literal[768]
    sha256: str = Field(pattern=r"^[a-f0-9]{64}$")

    @model_validator(mode="after")
    def local_path(self):
        if self.src != f"/assets/eden-pack/full-portraits/{self.sex}/{self.id}.png":
            raise ValueError("Invalid portrait path")
        return self


class PortraitCatalogue(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    version: Literal[2]
    packVersion: AssetId
    portraits: list[PortraitEntry] = Field(min_length=1, max_length=10000)

    @model_validator(mode="after")
    def unique_entries(self):
        ids = {p.id for p in self.portraits}
        paths = {p.src for p in self.portraits}
        hashes = {p.sha256 for p in self.portraits}
        if len(ids) != len(self.portraits):
            raise ValueError("Duplicate portrait id")
        if len(paths) != len(self.portraits):
            raise ValueError("Duplicate portrait path")
        if len(hashes) != len(self.portraits):
            raise ValueError("Duplicate portrait hash")
        return self


def load_catalogue() -> PortraitCatalogue | None:
    try:
        with MANIFEST.open("rb") as source:
            data = source.read(MAX_MANIFEST_BYTES + 1)
        if len(data) > MAX_MANIFEST_BYTES:
            return None
        return PortraitCatalogue.model_validate_json(data)
    except (OSError, ValueError):
        return None


# Existing CharacterProfile has no typed sex/age. Only explicit labels in its
# authoritative appearance description are used. No name/role inference or
# writes to world facts. Both sex and age stage must be known before assignment.
_SEX = re.compile(r"(?:^|[；;，,。\s])性别\s*[:：]\s*(男(?:性)?|女(?:性)?)(?=$|[；;，,。\s])")
_AGE = re.compile(r"(?:^|[；;，,。\s])年龄\s*[:：]\s*(\d{1,3})\s*岁?(?=$|[；;，,。\s])")
_STAGE = re.compile(r"(?:^|[；;，,。\s])(?:外观)?年龄段\s*[:：]\s*(青年|中年|老年|儿童|少年)(?=$|[；;，,。\s])")


def portrait_identity(character: dict) -> tuple[Sex | None, Age | None]:
    description = character.get("appearance") or ""
    if not isinstance(description, str):
        return None, None
    sexes = {"male" if v.startswith("男") else "female" for v in _SEX.findall(description)}
    ages = {int(v) for v in _AGE.findall(description)}
    stages = set(_STAGE.findall(description))
    sex = next(iter(sexes)) if len(sexes) == 1 else None
    years = next(iter(ages)) if len(ages) == 1 else None
    age = None
    if years is not None and 18 <= years <= 150:
        age = "young" if years < 40 else "middle" if years < 65 else "old"
    # A known minor is not assigned an adult portrait by this initial slice.
    if any(value < 18 for value in ages) or stages & {"儿童", "少年"}:
        return None, None
    if len(ages) > 1:
        return sex, None
    if len(stages) == 1:
        age = {"青年": "young", "中年": "middle", "老年": "old"}.get(next(iter(stages)))
    elif len(stages) > 1:
        age = None
    return sex, age
