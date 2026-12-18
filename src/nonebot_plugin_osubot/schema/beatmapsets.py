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


GENRE_NAMES = {
    0: "未分类",
    1: "未分类",
    2: "游戏音乐",
    3: "动漫",
    4: "摇滚",
    5: "流行音乐",
    6: "其他",
    7: "新奇音乐",
    9: "嘻哈",
    10: "电子音乐",
    11: "金属",
    12: "古典",
    13: "民谣",
    14: "爵士",
}
LANGUAGE_NAMES = {
    0: "其他",
    1: "其他",
    2: "英语",
    3: "日语",
    4: "中文",
    5: "纯音乐",
    6: "韩语",
    7: "法语",
    8: "德语",
    9: "瑞典语",
    10: "西班牙语",
    11: "意大利语",
    12: "俄语",
    13: "波兰语",
    14: "其他",
}
