from typing import Literal

from .user import User
from .basemodel import Base


class Covers(Base):
    cover: str
    card: str
    list: str
    slimcover: str


class Gds(Base):
    id: int
    username: str


class BeatmapsetCompact(Base):
    artist: str
    artist_unicode: str
    covers: Covers
    creator: str
    favourite_count: int
    id: int
    nsfw: bool
    play_count: int
    preview_url: str
    source: str
    title: str
    title_unicode: str
    beatmapset_id: int | None = None
    user_id: int
    status: str
    video: bool
    converts: str | None = None
    description: str | None = None
    has_favourited: bool | None = None
    language: str | dict | None = None
    genre_id: int | None = None
    language_id: int | None = None
    aliases: list[str] | None = None
    tags: str | None = None
    user: User | None = None
    total_length: int | None = None


class Beatmapset(BeatmapsetCompact):
    bpm: float | None = None
    can_be_hyped: bool | None = None
    ranked: int | None = None
    ranked_date: str | None = None


class BeatmapCompact(Base):
    """谱面精简对象。

    官方 osu! API 的 compact 包含完整难度字段；g0v0 的 score.beatmap 是更精简的
    子集（缺 cs/ar/od/bpm/count_* 等）。为兼容 g0v0，全部难度字段放宽为 Optional，
    缺失值由上游 draw 层通过 /beatmaps/{id} 完整谱面兜底。
    """

    owners: list[Gds] | None = None
    beatmapset_id: int | None = None
    difficulty_rating: float | None = None
    id: int
    mode: Literal["fruits", "mania", "osu", "taiko"] | None = None
    status: str | None = None
    total_length: float | None = None
    user_id: int | None = None
    version: str | None = None
    beatmapset: Beatmapset | None = None
    checksum: str | None = None
    max_combo: int | None = None
    accuracy: float | None = None
    ar: float | None = None
    bpm: float | None = None
    convert: bool | None = None
    count_circles: int | None = None
    count_sliders: int | None = None
    count_spinners: int | None = None
    cs: float | None = None
    drain: float | None = None
    hit_length: int | None = None
    is_scoreable: bool | None = None
    last_updated: str | None = None
    mode_int: int | None = None
    passcount: int | None = None
    playcount: int | None = None
    ranked: int | None = None
    url: str | None = None


class Beatmap(BeatmapCompact):
    accuracy: float
    ar: float
    bpm: float | None = None
    convert: bool
    count_circles: int
    count_sliders: int
    count_spinners: int
    cs: float
    deleted_at: str | None = None
    drain: float
    hit_length: int
    is_scoreable: bool
    last_updated: str
    mode_int: int
    passcount: int
    playcount: int
    ranked: int
    url: str


class BackgroundsAttributes(Base):
    url: str
    user: dict


class SeasonalBackgrounds(Base):
    ends_at: str
    backgrounds: list[BackgroundsAttributes]
