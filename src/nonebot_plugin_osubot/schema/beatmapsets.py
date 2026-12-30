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
    max_combo: int | None = None
    playcount: int
    passcount: int
    checksum: str | None = None
    user_id: int | None = None
    owners: list[Gds] | None = None
    top_tag_ids: list[dict] | None = None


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
    ranked_date: str | None
    bpm: float
    favourite_count: int
    play_count: int | None = None
    ratings: list[int] | None = None
    pack_tags: list[str] | None = None
    hype: dict[str, int] | None = None
    video: bool
    storyboard: bool
    tags: str
    language_id: int
    genre_id: int
    beatmaps: list[BidData]
    current_nominations: list[dict] = Field(default_factory=list)
    related_users: list[dict] = Field(default_factory=list)
    related_tags: list[dict] | None = None
    nominations_summary: dict | None = None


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
