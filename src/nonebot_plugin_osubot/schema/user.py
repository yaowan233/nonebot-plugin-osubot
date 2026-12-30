from typing import Literal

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
    country_rank: int | None = None
    global_rank: int | None = None
    pp: float | None = None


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
    global_rank: int | None = None
    country_rank: int | None = None
    badges: list[Badge] | None = None
    variants: list[Variant] | None = None
    global_rank_percent: float | None = None


class UserCompact(Base):
    avatar_url: str
    country_code: str
    default_group: str
    id: int
    is_active: bool
    is_bot: bool
    is_deleted: bool | None = None
    is_online: bool
    is_supporter: bool
    last_visit: str | None = None
    profile_colour: str | None = None
    username: str
    statistics: UserStatistics | None = None


class StatisticsRulesets(Base):
    osu: UserStatistics | None = None
    taiko: UserStatistics | None = None
    fruits: UserStatistics | None = None
    mania: UserStatistics | None = None


class User(UserCompact):
    cover_url: str | None = None
    has_supported: bool | None = None
    join_date: str | None = None
    location: str | None = None
    occupation: str | None = None
    playmode: Literal["fruits", "mania", "osu", "taiko"] | None = None
    playstyle: list[str] | None = None
    badges: list[Badge] | None = None
    statistics_rulesets: StatisticsRulesets | None = None


class Team(Base):
    flag_url: str | None = None
    id: int
    name: str
    short_name: str


class UserCover(Base):
    url: str | None = None


class UnifiedUser(Base):
    cover: UserCover | None = None
    cover_url: str | None = None
    avatar_url: str
    country_code: str
    id: int
    username: str
    is_supporter: bool
    support_level: int = 0
    join_date: str | None = None
    follower_count: int | None = None
    mapping_follower_count: int | None = None
    rank_history: dict | None = None
    user_achievements: list[dict] | None = None
    badges: list[Badge] | None = None
    statistics: UserStatistics | None = None
    team: Team | None = None
