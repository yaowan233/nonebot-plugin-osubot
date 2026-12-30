from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from .user import Badge, Level, GradeCounts


class Statistics(BaseModel):
    """用户统计数据"""

    level: Level
    global_rank: int | None = None  # 全球排名
    global_rank_percent: float | None = None  # 全球排名百分比
    country_rank: int | None = None  # 国家/地区排名
    pp: float
    grade_counts: GradeCounts
    ranked_score: int
    hit_accuracy: float
    play_count: int
    total_score: int
    total_hits: int
    play_time: int
    maximum_combo: int
    replays_watched_by_others: int


class Team(BaseModel):
    """用户战队信息（为绘图用途专门创建的模型，若无数据则为 null）"""

    model_config = ConfigDict(extra="allow")

    name: str
    flag_url: str | None = None


class DrawBestPlay(BaseModel):
    title: str
    artist: str
    version: str
    cover_url: str
    pp: float
    accuracy: float
    stars: float
    rank: str
    mods: list[str]
    speed_changes: dict[str, str] = Field(default_factory=dict)
    ended_at: datetime


class DrawUser(BaseModel):
    """Osu! 用户信息根模型"""

    id: int
    username: str
    avatar_url: str
    country_code: str  # e.g., "AU"
    support_level: int = 0
    join_date: str | None = None
    follower_count: int | None = None
    achievement_count: int = 0
    rank_history: list[int] = Field(default_factory=list)
    best_plays: list[DrawBestPlay] = Field(default_factory=list)
    team: Team | None = None
    footer: str  # e.g., "2025/11/07 14:11:45 | 数据对比于4天前"
    mode: str  # e.g., "STD"
    badges: list[Badge] | None = None
    statistics: Statistics | None = None
    rank_change: str | None = None
    country_rank_change: str | None = None
    pp_change: str | None = None
    acc_change: str | None = None
    pc_change: str | None = None
    hits_change: str | None = None
    ranked_score_change: str | None = None
    total_score_change: str | None = None
    xh_change: str | None = None
    x_change: str | None = None
    sh_change: str | None = None
    s_change: str | None = None
    a_change: str | None = None
    play_time_change: str | None = None
    badge_count_change: str | None = None
