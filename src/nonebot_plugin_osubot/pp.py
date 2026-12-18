import json
import threading
from functools import lru_cache
from pathlib import Path

from osu_tools import CalculationResult
from .calculator import CachedOsuCalculator
from nonebot.log import logger

from .server import RelaxEncoding
from .schema.score import Mod, UnifiedScore


PPYSB_RELAX_RULESETS = {4, 5, 6}
RELAX_MODS = {"RX", "RX2", "AP"}

# osu-tools supports retaining decoded beatmaps and difficulty attributes, but
# constructing a fresh calculator for every derived value disabled that cache.
# A score card calculates the same map/mod combination several times (current,
# FC, SS and target accuracies), so keep one process-local calculator.


_calculator: CachedOsuCalculator | None = None
_calculator_init_lock = threading.Lock()


def get_osu_calculator() -> CachedOsuCalculator:
    global _calculator
    if _calculator is None:
        with _calculator_init_lock:
            if _calculator is None:
                _calculator = CachedOsuCalculator()
    return _calculator


def _mod_has_relax(mod: Mod | str) -> bool:
    return (mod.acronym if isinstance(mod, Mod) else str(mod)) in RELAX_MODS


def is_ppysb_relax_score(score: UnifiedScore, source: str) -> bool:
    from .api import get_server

    encoding = get_server(source).descriptor.relax_encoding
    if encoding == RelaxEncoding.RULESET_ID:
        return score.ruleset_id in PPYSB_RELAX_RULESETS
    if encoding == RelaxEncoding.MOD:
        return any(_mod_has_relax(m) for m in score.mods)
    return False


def normalize_mods_for_pp(mods: list[Mod] | list[str], source: str, ruleset_id: int):
    from .api import get_server

    encoding = get_server(source).descriptor.relax_encoding
    is_relax = encoding == RelaxEncoding.RULESET_ID and ruleset_id in PPYSB_RELAX_RULESETS
    is_relax = is_relax or encoding == RelaxEncoding.MOD and any(_mod_has_relax(m) for m in mods)
    if is_relax:
        return [mod for mod in mods if not _mod_has_relax(mod)]
    return mods


def without_relax_mods(score: UnifiedScore) -> UnifiedScore:
    """返回移除了 RX/AP 系 mod 的成绩深拷贝，用于推演非 relax 的 pp 值。

    g0v0/ppysb 的 RX/AP 成绩 mods 含 RX/RX2/AP，本地计算器按普通规则处理这些 mod；
    推演（96%/98% ACC、IF FC、SS PP）时移除后按普通规则计算，得到该谱面
    不带 relax 的 pp 值（如 HDHRRX 成绩显示 HDHR 的推演）。
    始终返回副本，避免推演函数改写原成绩的 statistics。
    """
    mods = score.mods
    copy = score.model_copy(deep=True)
    if any(_mod_has_relax(mod) for mod in mods):
        copy.mods = [mod for mod in copy.mods if not _mod_has_relax(mod)]
    return copy


def normalize_score_for_pp(score: UnifiedScore, source: str = "osu") -> UnifiedScore:
    if not is_ppysb_relax_score(score, source):
        return score
    score = score.model_copy(deep=True)
    score.mods = normalize_mods_for_pp(score.mods, source, score.ruleset_id)
    return score


def cal_pp(score: UnifiedScore, path: str, source: str = "osu", detailed: bool = False) -> CalculationResult:
    score = normalize_score_for_pp(score, source)
    c = get_osu_calculator()
    request = {
        "file_path": path,
        "mode": score.ruleset_id % 4,
        "mods": score.mods,
        "acc": score.accuracy,
        "combo": score.max_combo,
        "legacy_total_score": score.legacy_total_score,
        "statistics": score.statistics,
    }
    if detailed:
        return c.calculate_many([request], reading_at=score.accuracy, include_map_attributes=True)[0]
    return c.calculate(**request)


@lru_cache(maxsize=1024)
def _cal_stars_cached(
    path: str,
    modified_ns: int,
    file_size: int,
    mode: int,
    mods_json: str,
) -> float:
    del modified_ns, file_size  # They are part of the cache key for revision invalidation.
    mods = json.loads(mods_json)
    return get_osu_calculator().stars(path, mode, mods)


def cal_stars(score: UnifiedScore, path: str, source: str = "osu") -> float:
    """Calculate only the modded star rating with the osu-tools difficulty calculator.

    Score-list renderers already receive the official PP value from the API.
    Using osu-tools there would calculate performance again and serialize all
    list entries behind its shared pythonnet lock, while only difficulty is
    needed for display.
    """
    score = normalize_score_for_pp(score, source)
    return cal_map_stars(path, score.ruleset_id % 4, score.mods)


def cal_map_stars(path: str | Path, mode: int, mods: list[Mod] | list[str]) -> float:
    """Share cached difficulty calculations between beatmap cards and score lists."""
    serialized = [
        {"acronym": mod}
        if isinstance(mod, str)
        else {
            "acronym": mod.acronym,
            **({"settings": mod.settings} if mod.settings else {}),
        }
        for mod in mods
    ]
    resolved = Path(path).resolve()
    stat = resolved.stat()
    mods_json = json.dumps(serialized, ensure_ascii=True, sort_keys=True, separators=(",", ":"))
    return _cal_stars_cached(
        str(resolved),
        stat.st_mtime_ns,
        stat.st_size,
        mode,
        mods_json,
    )


def get_pp_components(score: UnifiedScore, path: str, source: str = "osu") -> dict[str, float]:
    return performance_components(cal_pp(score, path, source), score.ruleset_id % 4)


def performance_components(result: CalculationResult, mode: int) -> dict[str, float]:
    return {
        "aim": result.pp_aim,
        "speed": result.pp_speed,
        "accuracy": result.pp_acc,
        "flashlight": result.pp_flashlight,
        "reading": result.pp_reading,
        "difficulty": result.pp_difficulty,
        "catch": result.pp if mode == 2 else 0.0,
    }


def _fc_statistics(score: UnifiedScore, objects: int) -> tuple[dict, float] | None:
    """Fill misses and unplayed objects with best judgements. Keep completed lower hits."""
    mode = score.ruleset_id % 4
    stats = score.statistics.model_dump(exclude_none=True)
    maximum = score.maximum_statistics or {}
    if mode == 2:
        # Tiny droplets affect accuracy, but do not break a catch combo.
        if not score.passed and (not maximum.get("great") or score.score_version == "stable"):
            return None
        fruits = maximum.get("great") or stats.get("great", 0) + stats.get("miss", 0)
        drops = maximum.get("large_tick_hit") or stats.get("large_tick_hit", 0) + stats.get("large_tick_miss", 0)
        missed = stats.get("small_tick_miss", 0)
        tiny = maximum.get("small_tick_hit") or stats.get("small_tick_hit", 0) + missed
        total = fruits + drops + tiny
        if not total or missed > tiny:
            return None
        return {
            "great": fruits,
            "large_tick_hit": drops,
            "small_tick_hit": tiny - missed,
            "small_tick_miss": missed,
        }, 100 * (total - missed) / total

    best = "perfect" if mode == 3 else "great"
    weights = ({"ok": 2, "meh": 1}, {"ok": 3}, {}, {"great": 6, "good": 4, "ok": 2, "meh": 1})[mode]
    hits = {key: stats.get(key, 0) for key in weights}
    lower = sum(hits.values())
    played = stats.get(best, 0) + lower + stats.get("miss", 0)
    total = maximum.get(best) or (played if score.passed else 0)
    if objects and (mode == 0 or not score.passed):
        total = objects
    elif not score.passed and score.score_version == "stable" and total == played:
        return None
    if not total or total < played:
        return None
    hits[best] = total - lower
    if mode == 0:
        for key in ("slider_tail_hit", "large_tick_hit"):
            hits[key] = maximum.get(key) or stats.get(key, 0)
    lost = sum((6 - weight) * hits[key] for key, weight in weights.items())
    max_points = 300 * total
    if mode == 0 and score.score_version != "stable" and not any(mod.acronym == "CL" for mod in score.mods):
        max_points += 150 * hits["slider_tail_hit"] + 30 * hits["large_tick_hit"]
    return hits, 100 * (1 - 50 * lost / max_points)


def score_projections(score: UnifiedScore, path: str, source: str, objects: int) -> tuple[float | None, float]:
    """Batch full-combo and perfect projections on the existing prepared map."""
    score = normalize_score_for_pp(score, source)
    mode = score.ruleset_id % 4
    base = {"file_path": path, "mode": mode, "mods": score.mods}
    maximum = dict(score.maximum_statistics or {})
    if objects and (mode == 0 or (mode in {1, 3} and not score.passed)):
        maximum["perfect" if mode == 3 else "great"] = objects
    elif not score.passed and score.score_version == "stable":
        # A failed stable record may only describe the played prefix.
        maximum = {}
    requests = [{**base, "acc": 100.0, "statistics": maximum or None}]
    fc = _fc_statistics(score, objects)
    if fc:
        requests.append({**base, "acc": fc[1], "statistics": fc[0]})
    results = get_osu_calculator().calculate_many(requests)
    return (results[1].pp if fc else None), results[0].pp


def get_if_pp_ss_pp(score: UnifiedScore, path: str, source: str = "osu") -> tuple:
    mode = score.ruleset_id % 4
    attributes = get_osu_calculator().map_attributes(path, mode, score.mods)
    objects = attributes.n_circles if mode == 1 else attributes.n_objects
    fc, ss = score_projections(score, path, source, objects)
    return str(round(fc)) if fc is not None else "—", str(round(ss))


def get_ss_pp(path: str, ruleset_id: int, mods: list[str], source: str = "osu") -> CalculationResult:
    c = get_osu_calculator()
    mods = normalize_mods_for_pp(mods, source, ruleset_id)
    res = c.calculate(path, ruleset_id % 4, acc=100, mods=mods)
    return res


async def warm_up_pp_calculator():
    """后台预热 pp 计算器：osu_tools 首次调用有近 2s 初始化开销，提前到启动时完成。"""
    import asyncio

    from .file import map_path

    def _warm():
        # 首次安装也要提前加载运行时，无需为了预热下载谱面。
        calculator = get_osu_calculator()
        sample = next(map_path.glob("*/*.osu"), None)
        if sample is not None:
            calculator.calculate(str(sample.absolute()), 0, [], 100)

    try:
        await asyncio.to_thread(_warm)
    except Exception as e:
        logger.debug(f"pp 计算器预热失败（不影响使用）: {e}")
