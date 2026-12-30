from typing import Literal, Optional

from .basemodel import Base


class Badge(Base):
    awarded_at: str
    description: str
    image_url: str
    url: str


class GradeCounts(Base):
    ssh: int
    ss: int
    sh: int
    s: int
    a: int


class Level(Base):
    current: int
    progress: int


class Variant(Base):
    mode: str
    variant: str
    country_rank: Optional[int] = None
    global_rank: Optional[int] = None
    pp: Optional[float] = None


class UserStatistics(Base):
    grade_counts: GradeCounts
    hit_accuracy: float
    is_ranked: bool
    level: Level
    maximum_combo: int
    play_count: int
    play_time: int
    pp: float
    ranked_score: int
    replays_watched_by_others: int
    total_hits: int
    total_score: int
    global_rank: Optional[int] = None
    country_rank: Optional[int] = None
    badges: Optional[list[Badge]] = None
    variants: Optional[list[Variant]] = None
    global_rank_percent: Optional[float] = None


class UserCompact(Base):
    avatar_url: str
    country_code: str
    default_group: str
    id: int
    is_active: bool
    is_bot: bool
    is_deleted: Optional[bool] = None
    is_online: bool
    is_supporter: bool
    last_visit: Optional[str] = None
    profile_colour: Optional[str] = None
    username: str
    statistics: Optional[UserStatistics] = None


class StatisticsRulesets(Base):
    osu: Optional[UserStatistics] = None
    taiko: Optional[UserStatistics] = None
    fruits: Optional[UserStatistics] = None
    mania: Optional[UserStatistics] = None


class User(UserCompact):
    cover_url: Optional[str] = None
    has_supported: Optional[bool] = None
    join_date: Optional[str] = None
    location: Optional[str] = None
    occupation: Optional[str] = None
    playmode: Optional[Literal["fruits", "mania", "osu", "taiko"]] = None
    playstyle: Optional[list[str]] = None
    badges: Optional[list[Badge]] = None
    statistics_rulesets: Optional[StatisticsRulesets] = None


class Team(Base):
    flag_url: Optional[str] = None
    id: int
    name: str
    short_name: str


class UserCover(Base):
    url: Optional[str] = None


class UnifiedUser(Base):
    cover: Optional[UserCover] = None
    cover_url: Optional[str] = None
    avatar_url: str
    country_code: str
    id: int
    username: str
    is_supporter: bool
    support_level: int = 0
    join_date: Optional[str] = None
    follower_count: Optional[int] = None
    mapping_follower_count: Optional[int] = None
    rank_history: Optional[dict] = None
    user_achievements: Optional[list[dict]] = None
    badges: Optional[list[Badge]] = None
    statistics: Optional[UserStatistics] = None
    team: Optional[Team] = None
