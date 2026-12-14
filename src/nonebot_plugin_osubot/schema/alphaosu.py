from typing import Optional

from pydantic import Field

from .basemodel import Base


class RecommendItem(Base):
    map_id: int
    mod: int
    mod_str: str
    stars: float
    pred_pp: float
    pred_acc: float
    final_score: float
    title: str
    song_title: str = ""
    artist: str = ""
    version: str = ""
    beatmapset_id: int = 0
    url: Optional[str] = None
    evidence_count: Optional[int] = None
    target: Optional[str] = None
    weighted_gain: Optional[float] = None
    evidence_line: str = ""
    bpm: Optional[float] = None
    duration_seconds: Optional[float] = None
    key_count: Optional[int] = None
    feature_values: dict[str, float] = Field(default_factory=dict)


class RecommendSection(Base):
    key: str
    title: str
    items: list[RecommendItem]


class RecommendData(Base):
    player_id: Optional[int] = None
    mode: Optional[str] = None
    target: Optional[str] = None
    recommendations: Optional[list[RecommendItem]] = None
    sections: Optional[list[RecommendSection]] = None
    detail: Optional[str] = None
    applied_filters: dict = Field(default_factory=dict)
    empty_reason: Optional[str] = None

    @property
    def empty_message(self) -> str | None:
        if not self.empty_reason:
            return None
        mode = {"fruits": "CTB", "mania": "Mania", "taiko": "太鼓", "osu": "STD"}.get(self.mode)
        if mode is None:
            return None
        if self.mode == "mania":
            keys = self.applied_filters.get("key_counts") or [self.applied_filters.get("key_count")]
            labels = [f"{key}K" for key in keys if isinstance(key, int) and 1 <= key <= 18]
            if labels:
                mode += " " + "/".join(labels)
        if self.empty_reason == "insufficient_reference_players":
            return f"能和你的 {mode} 最佳成绩匹配、又有历史成绩可供参考的玩家太少，暂时无法推荐谱面。"
        if self.empty_reason == "insufficient_comparable_scores":
            return f"{mode} 推荐需要至少 5 条可比较的最佳成绩，目前可用的记录还不够。"
        if self.empty_reason == "no_supported_peer_maps":
            return "找到了和你有共同 BP 的玩家，但他们的历史成绩还不足以支持这次谱面推荐。"
        if self.empty_reason == "insufficient_peer_evidence":
            return f"现有的玩家成绩不足以支持符合本次条件的 {mode} 谱面推荐。"
        if self.empty_reason == "no_recommendation_from_peer_maps":
            return f"找到了可供参考的玩家成绩，但在这些谱面里，暂时没有选出适合本次 {mode} 推荐的图。"
        if self.empty_reason == "insufficient_key_history" and self.mode == "mania":
            return f"本次 {mode} 推荐缺少同键数的可比成绩，暂时无法判断适合你的谱面。"
        if self.empty_reason == "no_matching_candidates":
            return f"本次 {mode} 推荐没有找到符合当前条件的候选谱面。"
        if self.mode == "osu":
            return {
                "no_bp_gain_or_reference_players": "候选谱面的预测上分机会不足，也没有匹配到可供参考的玩家。",
                "insufficient_bp_opportunity": "已评估的候选谱面都没有达到本次推荐所需的上分条件。",
                "insufficient_mod_evidence": "候选谱面在相应 Mod 下的成绩记录不足，暂时无法推荐。",
            }.get(self.empty_reason)
        return None
