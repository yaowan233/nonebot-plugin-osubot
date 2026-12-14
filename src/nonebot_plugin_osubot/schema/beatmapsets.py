from typing import Optional

from pydantic import Field

from .beatmap import Gds
from .basemodel import Base


class BidData(Base):
    id: int
    mode_int: int
    version: str
    total_length: int
    cs: float
    ar: float
    accuracy: float
    drain: float
    difficulty_rating: float
    count_circles: int
    count_sliders: int
    count_spinners: int
    max_combo: Optional[int] = None
    playcount: int
    passcount: int
    checksum: Optional[str] = None
    user_id: Optional[int] = None
    owners: Optional[list[Gds]] = None
    top_tag_ids: Optional[list[dict]] = None


class BeatmapSets(Base):
    id: int
    ranked: int
    title: str
    artist: str
    title_unicode: str
    artist_unicode: str
    creator: str
    user_id: int
    source: str
    last_updated: str
    ranked_date: Optional[str]
    bpm: float
    favourite_count: int
    play_count: Optional[int] = None
    ratings: Optional[list[int]] = None
    pack_tags: Optional[list[str]] = None
    hype: Optional[dict[str, int]] = None
    video: bool
    storyboard: bool
    tags: str
    language_id: int
    genre_id: int
    beatmaps: list[BidData]
    current_nominations: list[dict] = Field(default_factory=list)
    related_users: list[dict] = Field(default_factory=list)
    related_tags: Optional[list[dict]] = None
    nominations_summary: Optional[dict] = None
