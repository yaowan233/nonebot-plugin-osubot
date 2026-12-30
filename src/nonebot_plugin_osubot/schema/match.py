from datetime import datetime

from pydantic import Field, field_validator

from .user import User
from .score import Score
from .basemodel import Base
from .beatmap import BeatmapCompact


def parse_match_times(match: dict) -> tuple[datetime, datetime | None]:
    """解析比赛起止时间，保留接口返回的时区偏移。"""

    end = match.get("end_time")
    return datetime.fromisoformat(match["start_time"]), datetime.fromisoformat(end) if end else None


def normalize_mods(value) -> list[str]:
    """Normalize legacy strings and lazer mod objects to acronym strings."""
    if not value:
        return []

    result: list[str] = []
    for mod in value:
        acronym = (
            mod.get("acronym")
            if isinstance(mod, dict)
            else mod
            if isinstance(mod, str)
            else getattr(mod, "acronym", None)
        )
        if acronym:
            result.append(str(acronym))
    return result


class Game(Base):
    beatmap_id: int
    mods: list[str] = Field(default_factory=list)

    beatmap: BeatmapCompact
    scores: list[Score]
    team_type: str

    @field_validator("mods", mode="before")
    @classmethod
    def parse_mods(cls, v):
        return normalize_mods(v)


class Detail(Base):
    type: str


class Event(Base):
    id: int
    game: Game | None = None
    detail: Detail
    timestamp: str


class Match(Base):
    match: dict
    events: list[Event]
    users: list[User]
