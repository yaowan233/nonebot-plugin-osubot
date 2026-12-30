import datetime
from typing import Literal

from pydantic import Field, field_validator

from .basemodel import Base
from .user import UserCompact
from .beatmap import Gds, Beatmap, Beatmapset, BeatmapCompact, BeatmapsetCompact


class Statistics(Base):
    count_50: int | None = None
    count_100: int | None = None
    count_300: int | None = None
    count_geki: int | None = None
    count_katu: int | None = None
    count_miss: int | None = None


class Score(Base):
    id: int | None = None
    best_id: int | None = None
    user_id: int
    accuracy: float
    mods: list[str]
    score: int
    max_combo: int
    perfect: int
    statistics: Statistics
    passed: bool
    pp: float | None = None
    rank: str
    created_at: str
    mode: Literal["fruits", "mania", "osu", "taiko"]
    mode_int: int
    beatmap: Beatmap | None = None
    beatmapset: Beatmapset | None = None
    match: dict | None = None


class BeatmapUserScore(Base):
    position: int
    score: Score


class NewStatistics(Base):
    large_bonus: int | None = None
    small_bonus: int | None = None
    ignore_hit: int | None = None
    great: int | None = Field(default=0)
    slider_tail_hit: int | None = Field(default=0)
    large_tick_miss: int | None = Field(default=0)
    large_tick_hit: int | None = Field(default=0)
    small_tick_hit: int | None = Field(default=0)
    small_tick_miss: int | None = Field(default=0)
    miss: int | None = Field(default=0)
    ok: int | None = Field(default=0)
    meh: int | None = Field(default=0)
    good: int | None = Field(default=0)
    perfect: int | None = Field(default=0)


class Mod(Base):
    acronym: str
    settings: dict | None = None


class NewScore(Base):
    accuracy: float
    beatmap_id: int
    best_id: int | None = None
    build_id: int | None = None
    ended_at: str
    has_replay: bool
    id: int
    is_perfect_combo: bool
    legacy_perfect: bool
    legacy_score_id: int | None = None
    legacy_total_score: int | None = None
    max_combo: int
    maximum_statistics: dict | None = None
    mods: list[Mod]
    passed: bool
    playlist_item_id: int | None = None
    pp: float | None = None
    weight: dict | None = None
    preserve: bool
    rank: str
    ranked: bool
    room_id: int | None = None
    ruleset_id: int
    started_at: str | None = None
    statistics: dict | None = None
    total_score: int
    type: str
    user_id: int
    # g0v0 的 score.beatmap 是精简 Compact，官方 API 也返回 Compact；
    # 完整难度字段由 draw 层通过 /beatmaps/{id} 单独获取。
    beatmap: BeatmapCompact | None = None
    beatmapset: BeatmapsetCompact | None = None
    # current_user_attributes: Optional[int]
    position: int | None = None
    rank_country: int | None = None
    rank_global: int | None = None
    user: UserCompact | None = None


class UnifiedBeatmap(Base):
    id: int
    set_id: int
    artist: str
    title: str
    version: str
    creator: str
    tags: str | None = None
    genre_id: int | None = None
    language_id: int | None = None
    title_unicode: str | None = None
    artist_unicode: str | None = None
    source: str | None = None
    aliases: list[str] = Field(default_factory=list)
    owners: list[Gds] | None = None
    host_id: int | None = None
    total_length: int
    mode: int
    bpm: float | None = None
    cs: float | None = None
    od: float | None = None
    ar: float | None = None
    hp: float | None = None
    stars: float | None = None
    checksum: str | None = None
    user_id: int | None = None
    convert: bool | None = False
    status: str | None = None
    is_scoreable: bool | None = None
    max_combo: int | None = None
    count_circles: int | None = None
    count_sliders: int | None = None
    count_spinners: int | None = None


def normalize_nightcore(mods: list[Mod]) -> list[Mod]:
    """NC replaces a legacy DT flag, inheriting DT's speed only when NC has none."""
    if len(mods) < 2:
        return mods
    dt = next((mod for mod in mods if mod.acronym == "DT"), None)
    if dt is None or not any(mod.acronym == "NC" for mod in mods):
        return mods
    rate = (getattr(dt, "settings", None) or {}).get("speed_change")
    result = []
    for mod in mods:
        if mod.acronym == "DT":
            continue
        if mod.acronym == "NC" and rate is not None:
            settings = getattr(mod, "settings", None) or {}
            if settings.get("speed_change") is None:
                mod = Mod(acronym="NC", settings={**settings, "speed_change": rate})
        result.append(mod)
    return result


class UnifiedScore(Base):
    has_replay: bool | None = None
    elapsed_ms: int | None = None
    maximum_statistics: dict | None = None
    mods: list[Mod]
    ruleset_id: int
    rank: str
    accuracy: float
    total_score: int
    legacy_total_score: int | None = None
    ended_at: datetime.datetime
    max_combo: int
    statistics: NewStatistics
    beatmap: UnifiedBeatmap | None = None
    passed: bool
    pp: float | None = None
    weighted_pp: float | None = None
    is_perfect_combo: bool | None = None
    # g0v0 的 score.beatmapset 是精简对象，统一用 Compact 类型承载。
    beatmapset: BeatmapsetCompact | None = None
    score_version: Literal["stable", "lazer"] | None = None
    score_id: int | None = None
    user_id: int | None = None

    @field_validator("mods")
    @classmethod
    def normalize_mods(cls, mods: list[Mod]) -> list[Mod]:
        return normalize_nightcore(mods)


def get_score_version(legacy_score_id: int | None) -> Literal["stable", "lazer"]:
    """Return the official client generation that submitted a score."""
    return "stable" if legacy_score_id is not None else "lazer"
