from __future__ import annotations

import asyncio
from dataclasses import dataclass
from datetime import datetime
from io import BytesIO
from math import isfinite
from pathlib import Path

from nonebot.log import logger
from osu_tools import CalculationResult

from ..api import get_server, get_user_info_data, get_user_scores
from ..exceptions import NetworkError
from ..server import GameServer, ModeVariant, Ruleset, ServerFeature
from ..file import ensure_osu_file
from ..mods import get_speed_change_labels
from ..pp import get_osu_calculator
from ..schema.score import Mod, UnifiedScore
from .bp import score_cover_data, score_cover_paths, score_player_assets
from .bp_fix_svg import render_bp_fix_svg
from .utils import gather_or_cancel


BP_WEIGHT = 0.95
MAX_FIX_ENTRIES = 12
CALCULATION_CONCURRENCY = 4


@dataclass(frozen=True, slots=True)
class FixedCandidate:
    index: int
    fixed_pp: float
    max_combo: int
    stars: float = 0.0


def _is_fixable(score: UnifiedScore, max_combo: int) -> bool:
    """Yumu BF compares both miss and low-judgement counts to the combo ceiling."""
    if max_combo <= 0:
        return False
    stats = score.statistics
    misses = stats.miss or 0
    if misses > 0 and 100 * misses <= max_combo:
        return True
    if score.ruleset_id == Ruleset.MANIA:
        low = (stats.ok or 0) + (stats.meh or 0) + misses
        return 100 * low <= 3 * max_combo
    if score.ruleset_id == Ruleset.FRUITS:
        return False
    # Kotlin roundToInt rounds half up, unlike Python's round.
    return not misses and score.max_combo < (98 * max_combo + 50) // 100


def is_fix_candidate(score: UnifiedScore) -> bool:
    """Defer the final check to the calculator when a compact or converted map lacks a reliable combo."""
    beatmap = score.beatmap
    if not score.passed or beatmap is None or score.pp is None:
        return False
    if beatmap.max_combo and not beatmap.convert:
        return _is_fixable(score, beatmap.max_combo)
    if score.ruleset_id == Ruleset.FRUITS:
        return bool(score.statistics.miss)
    return score.ruleset_id == Ruleset.MANIA or not score.is_perfect_combo


def _fc_judgements(score: UnifiedScore, lazer: bool) -> dict[str, int]:
    """Reconstruct the FC from hit counts without changing the original score."""
    stats = score.statistics.model_dump(exclude_none=True)
    maximum = score.maximum_statistics or {}
    misses = stats.get("miss", 0)
    stats["miss"] = 0
    great = stats.get("great", 0)
    if score.ruleset_id == Ruleset.MANIA:
        # Yumu's rosu path splits the remaining judgements by the original MAX:300 ratio.
        # Long-note combo ticks must never become extra key judgements.
        perfect = stats.get("perfect", 0)
        high = perfect + great
        lower = sum(stats.get(key, 0) for key in ("good", "ok", "meh"))
        total = max(high + misses, (maximum.get("perfect") or 0) - lower)
        stats["perfect"] = total * perfect // max(high, 1)
        stats["great"] = total - stats["perfect"]
    elif score.ruleset_id == Ruleset.TAIKO:
        stats["great"] = max(great + misses, (maximum.get("great") or 0) - stats.get("ok", 0))
    elif score.ruleset_id == Ruleset.FRUITS:
        # Stable counts missed droplets in miss. Lazer reports them separately.
        drops = stats.get("large_tick_miss", 0)
        fruits = misses if lazer else max(0, misses - drops)
        stats["great"] = maximum.get("great") or great + fruits
        # Legacy servers can expose droplets only as 100, 50 and katu.
        hit_drops = stats.get("large_tick_hit") or stats.get("ok", 0)
        stats["large_tick_hit"] = maximum.get("large_tick_hit") or hit_drops + drops
        stats["large_tick_miss"] = 0
        # Tiny droplets affect accuracy but never break a combo.
        stats["small_tick_hit"] = stats.get("small_tick_hit") or stats.get("meh", 0)
        stats["small_tick_miss"] = stats.get("small_tick_miss") or stats.get("good", 0)
    else:
        stats["great"] = great + misses
        stats["large_tick_hit"] = stats.get("large_tick_hit", 0) + stats.get("large_tick_miss", 0)
        stats["large_tick_miss"] = 0
        if maximum.get("slider_tail_hit"):
            stats["slider_tail_hit"] = maximum["slider_tail_hit"]
    return stats


def _calculate_fc(path: Path, score: UnifiedScore, lazer: bool) -> CalculationResult:
    stats = _fc_judgements(score, lazer)
    mods = list(score.mods)
    if not lazer and not any(mod.acronym == "CL" for mod in mods):
        mods.append(Mod(acronym="CL"))
    return get_osu_calculator().calculate(
        file_path=str(path),
        mode=score.ruleset_id,
        mods=mods,
        acc=score.accuracy,
        statistics=stats,
        combo=None,  # use the modded map's maximum
        legacy_total_score=score.legacy_total_score or None,
    )


async def _calculate_fixed_candidate(
    index: int,
    score: UnifiedScore,
    semaphore: asyncio.Semaphore,
    server: GameServer,
    requested_lazer: bool,
) -> FixedCandidate | None:
    beatmap = score.beatmap
    if beatmap is None:
        return None
    async with semaphore:
        try:
            osu_file = await ensure_osu_file(beatmap.set_id, beatmap.id, beatmap.checksum)
            lazer = server.descriptor.score_uses_lazer(score.score_version, requested_lazer)
            point = await asyncio.to_thread(_calculate_fc, osu_file, score, lazer)
        except Exception as error:
            logger.debug(f"BP Fix 跳过谱面 {beatmap.id}: {error}")
            return None
    if not _is_fixable(score, point.max_combo) or not isfinite(point.pp) or point.pp <= 0:
        return None
    return FixedCandidate(index=index, fixed_pp=point.pp, max_combo=point.max_combo, stars=point.stars)


def _weighted_pp(values: list[float]) -> float:
    return sum(value * BP_WEIGHT**index for index, value in enumerate(values))


def build_bp_fix_payload(
    info,
    scores: list[UnifiedScore],
    fixed: list[FixedCandidate],
    avatar_data: str | None,
    page: int = 1,
) -> dict:
    original_pp = [float(score.pp or 0) for score in scores]
    original_sum = sum(
        score.weighted_pp if score.weighted_pp is not None else original_pp[i] * BP_WEIGHT**i
        for i, score in enumerate(scores)
    )
    hypothetical = original_pp.copy()
    for item in fixed:
        if item.fixed_pp > 0:
            hypothetical[item.index] = item.fixed_pp
    # Yumu puts fixed scores first before its stable sort, so an exact tie favours the FC.
    fixed_indices = {item.index for item in fixed if item.fixed_pp > 0}
    order = sorted(range(len(scores)), key=lambda i: (hypothetical[i], i in fixed_indices), reverse=True)
    new_rank = {index: rank for rank, index in enumerate(order, start=1)}
    weighted_gain = _weighted_pp([hypothetical[i] for i in order]) - original_sum
    current_total = float(info.statistics.pp) if info.statistics else original_sum

    entries = []
    for candidate in fixed:
        score = scores[candidate.index]
        old_pp = original_pp[candidate.index]
        if score.beatmap is None or candidate.fixed_pp <= 0:
            continue
        mods = [mod.acronym.upper() for mod in score.mods]
        entries.append(
            {
                "old_rank": candidate.index + 1,
                "new_rank": new_rank[candidate.index],
                "title": score.beatmap.title,
                "artist": score.beatmap.artist,
                "version": score.beatmap.version,
                "map_id": score.beatmap.id,
                "set_id": score.beatmap.set_id,
                "stars": candidate.stars or getattr(score.beatmap, "stars", 0),
                "mods": mods,
                "speed_changes": get_speed_change_labels(score.mods),
                "rank": score.rank,
                "accuracy": score.accuracy,
                "misses": int(score.statistics.miss or 0),
                "combo": score.max_combo,
                "max_combo": candidate.max_combo,
                "old_pp": old_pp,
                "fixed_pp": candidate.fixed_pp,
                "gain": candidate.fixed_pp - old_pp,
                "date": score.ended_at.strftime("%Y.%m.%d") if getattr(score, "ended_at", None) else "",
                "score_version": getattr(score, "score_version", None),
                "cover_data": None,
            }
        )
    entries.sort(key=lambda item: item["new_rank"])
    entry_count = len(entries)
    pages = (entry_count + MAX_FIX_ENTRIES - 1) // MAX_FIX_ENTRIES
    if pages and not 1 <= page <= pages:
        raise NetworkError(f"BP Fix 共有 {pages} 页")
    entries = entries[(page - 1) * MAX_FIX_ENTRIES : page * MAX_FIX_ENTRIES]
    if not entries:
        raise NetworkError("BP 中没有符合条件的可修复掉连成绩")

    statistics = info.statistics
    if hasattr(statistics, "model_dump"):
        statistics = statistics.model_dump()
    elif statistics is not None:
        statistics = {"pp": getattr(statistics, "pp", current_total)}
    return {
        "mode": scores[0].ruleset_id % 4 if scores else 0,
        "generated_at": datetime.now().strftime("%Y/%m/%d %H:%M:%S"),
        "score_count": len(scores),
        "user": {
            "id": info.id,
            "name": info.username,
            "country": info.country_code,
            "avatar_data": avatar_data,
            "support_level": getattr(info, "support_level", 0),
            "statistics": statistics or {},
            "team": None,
        },
        "current_pp": current_total,
        "fixed_pp": current_total + weighted_gain,
        "gain": weighted_gain,
        "candidate_count": entry_count,
        "page": page,
        "pages": pages,
        "entries": entries,
    }


async def draw_bp_fix(
    uid: int,
    is_lazer: bool,
    mode: str,
    source: str = "osu",
    *,
    page: int = 1,
) -> BytesIO:
    server = get_server(source)
    play_mode = server.parse_mode(mode)
    if not server.supports(ServerFeature.BP_FIX, play_mode):
        if play_mode.variant != ModeVariant.STANDARD:
            raise NetworkError("BP Fix 暂不支持私服 RX/AP 模式的专用 PP 算法")
        raise NetworkError(f"{server.label} 暂不支持 BP Fix")
    info, scores = await gather_or_cancel(
        get_user_info_data(uid, mode, source),
        get_user_scores(uid, mode, "best", source=source, legacy_only=not is_lazer, limit=200),
    )
    if not scores:
        raise NetworkError("未查询到 BP 成绩")

    candidate_scores = [(index, score) for index, score in enumerate(scores) if is_fix_candidate(score)]
    if not candidate_scores:
        raise NetworkError("BP 中没有符合条件的可修复掉连成绩")
    semaphore = asyncio.Semaphore(CALCULATION_CONCURRENCY)
    results = await asyncio.gather(
        *(_calculate_fixed_candidate(index, score, semaphore, server, is_lazer) for index, score in candidate_scores)
    )
    fixed = [result for result in results if result is not None]
    payload = build_bp_fix_payload(info, scores, fixed, None, page)
    entries = payload["entries"]
    assets, paths = await gather_or_cancel(
        score_player_assets(info, source),
        score_cover_paths([entry["set_id"] for entry in entries]),
    )
    payload["user"].update(assets)
    covers = await asyncio.gather(*(asyncio.to_thread(score_cover_data, path) for path in paths))
    for entry, cover in zip(entries, covers):
        entry["cover_data"] = cover
    return await render_bp_fix_svg(payload)
