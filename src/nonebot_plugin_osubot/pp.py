import json
import threading
from functools import lru_cache
from itertools import islice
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


def cal_pp(score: UnifiedScore, path: str, source: str = "osu") -> CalculationResult:
    score = normalize_score_for_pp(score, source)
    c = get_osu_calculator()
    res = c.calculate(
        path,
        score.ruleset_id % 4,
        score.mods,
        score.accuracy,
        score.max_combo,
        legacy_total_score=score.legacy_total_score,
        statistics=score.statistics,
    )
    return res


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


def get_if_pp_ss_pp(score: UnifiedScore, path: str, source: str = "osu") -> tuple:
    c = get_osu_calculator()
    total = c.map_attributes(path, score.ruleset_id % 4, score.mods).n_objects
    score = normalize_score_for_pp(score, source)
    if not is_ppysb_relax_score(score, source):
        score = score.model_copy(deep=True)
    if score.ruleset_id % 4 == 2:
        missed_fruits = score.statistics.miss or 0
        score.statistics.great = (score.statistics.great or 0) + missed_fruits
        score.statistics.miss = 0
        caught = (
            (score.statistics.great or 0)
            + (score.statistics.large_tick_hit or 0)
            + (score.statistics.small_tick_hit or 0)
        )
        total_catchables = caught + (score.statistics.small_tick_miss or 0)
        fc_accuracy = caught / total_catchables * 100 if total_catchables else 100
        if_pp = c.calculate(
            path,
            score.ruleset_id % 4,
            score.mods,
            fc_accuracy,
            statistics=score.statistics,
        ).pp
        ss_pp = c.calculate(path, score.ruleset_id % 4, score.mods, 100).pp
        return str(int(round(if_pp, 0))), str(int(round(ss_pp, 0)))
    passed = score.statistics.great + score.statistics.miss + score.statistics.ok + score.statistics.meh
    n300 = score.statistics.great + total - passed
    count_hits = total - score.statistics.miss
    ratio = 1 - n300 / count_hits
    new100s = int(ratio * score.statistics.miss)
    n300 += score.statistics.miss - new100s
    n100 = new100s + score.statistics.ok
    n300 = max(n300, 0)  # 确保n300不会为负数 只有在 std 需要计算正确的 ifpp
    score.statistics.miss = 0
    score.statistics.ok = n100
    score.statistics.great = n300
    if_pp = c.calculate(
        path,
        score.ruleset_id % 4,
        score.mods,
        score.accuracy,
        legacy_total_score=score.legacy_total_score,
        statistics=score.statistics,
    ).pp
    ss_pp = c.calculate(path, score.ruleset_id % 4, score.mods, 100).pp
    return str(int(round(if_pp, 0))), str(int(round(ss_pp, 0)))


def get_ss_pp(path: str, ruleset_id: int, mods: list[str], source: str = "osu") -> CalculationResult:
    c = get_osu_calculator()
    mods = normalize_mods_for_pp(mods, source, ruleset_id)
    res = c.calculate(path, ruleset_id % 4, acc=100, mods=mods)
    return res


async def warm_up_pp_calculator():
    """后台预热 pp 计算器：osu_tools 首次调用有近 2s 初始化开销，提前到启动时完成。"""
    import asyncio

    from .file import map_path

    try:
        osu_files = await asyncio.to_thread(lambda: list(islice(map_path.glob("*/*.osu"), 1)))
        if not osu_files:
            return
        path = str(osu_files[0].absolute())

        def _warm():
            get_osu_calculator().calculate(path, 0, [], 100)

        await asyncio.to_thread(_warm)
    except Exception as e:
        logger.debug(f"pp 计算器预热失败（不影响使用）: {e}")
