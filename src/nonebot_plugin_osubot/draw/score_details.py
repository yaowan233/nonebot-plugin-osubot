"""Extra single-play statistics derived from the score and the local beatmap."""

from __future__ import annotations

from array import array
from functools import lru_cache
from pathlib import Path
from threading import Lock

from nonebot.log import logger

from ..beatmap_validation import validate_beatmap
from ..calculator import MapAttributes
from ..file import osu_file_matches_checksum
from ..pp import performance_components, score_projections
from ..schema import Beatmap
from ..schema.score import UnifiedScore


def dimensions(
    original: Beatmap, current: Beatmap, mode: int, attributes: MapAttributes | None = None, rate: float = 1.0
) -> list[dict]:
    keys = ("CS AR OD HP", "OD HP", "CS AR HP", "KEYS OD HP")[mode]
    fields = {"CS": "cs", "KEYS": "cs", "OD": "accuracy", "AR": "ar", "HP": "drain"}
    details = {}
    if attributes:
        # The playable map already includes HR/EZ/DA. Its timings are still in map time.
        if attributes.radius:
            details["CS"] = f"半径 {attributes.radius:.1f} px"
        if attributes.preempt_ms:
            details["AR"] = f"提前 {attributes.preempt_ms / rate:.0f} ms"
        if attributes.great_window_ms:
            details["OD"] = f"判定 ±{attributes.great_window_ms / rate:.1f} ms"
    rows = []
    for key in keys.split():
        after = attributes.cs if key == "KEYS" and attributes else getattr(current, fields[key])
        # A standard map's original circle size is not a key count.
        converted_keys = key == "KEYS" and getattr(original, "mode", None) == "osu"
        before = after if converted_keys else getattr(original, fields[key])
        rows.append({"key": key, "before": before, "after": after})
        if key in details:
            rows[-1]["detail"] = details[key]
    return rows


@lru_cache(maxsize=16)
def _map_timing(path: Path, modified_ns: int, size: int, taiko: bool):
    """Use object starts from the validated local .osu, omitting rolls and spinners in taiko."""
    del modified_ns, size
    times = []
    with path.open("rb") as stream:
        for line in stream:
            if line.strip() == b"[HitObjects]":
                break
        for line in stream:
            if line.startswith(b"["):
                break
            if not line.strip() or line.startswith(b"//"):
                continue
            fields = line.split(b",", 4)
            if taiko and not int(fields[3]) & 1:
                continue
            times.append(float(fields[2]))
    times.sort()
    if len(times) < 2 or times[0] == times[-1]:
        return (), ()
    length = times[-1] - times[0]
    bins = [0] * 72
    for ms in times:
        bins[min(len(bins) - 1, int((ms - times[0]) * len(bins) / length))] += 1
    return array("d", times), tuple(bins)


def _judgement_counts(score: UnifiedScore) -> tuple[int, int]:
    """Use the same judgement kinds for both sides, excluding ticks that do not advance the combo."""
    mode = score.ruleset_id % 4
    keys = (
        ("great", "ok", "meh", "miss"),
        ("great", "ok", "miss"),
        ("great", "large_tick_hit", "miss"),
        ("perfect", "great", "good", "ok", "meh", "miss"),
    )[mode]
    played = sum(getattr(score.statistics, key, 0) or 0 for key in keys)
    maximum = score.maximum_statistics or {}
    total = maximum.get("perfect" if mode == 3 else "great") or 0
    if mode == 2:
        if score.score_version != "stable":  # Stable already includes missed droplets in miss.
            played += score.statistics.large_tick_miss or 0
        total += maximum.get("large_tick_hit") or 0
    return played, total


_count_locks = tuple(Lock() for _ in range(16))


@lru_cache(maxsize=128)
def _cached_count(path: Path, checksum: str | None, mode: int, modified_ns: int, size: int) -> int:
    if not osu_file_matches_checksum(path, checksum):
        logger.debug("谱面校验值不符，跳过进度估算 {}", path)
        return 0
    try:
        validate_beatmap(path, mode)
        return len(_map_timing(path, modified_ns, size, mode == 1)[0])
    except (ValueError, IndexError, OverflowError) as error:
        # Keep a malformed revision's negative result. A changed file gets a new key.
        logger.debug("谱面物件数据无效，跳过进度估算 {}: {}", path, error)
        return 0


def _verified_count(path: Path, checksum: str | None, mode: int) -> int:
    try:
        stat = path.stat()
        with _count_locks[hash(path) % len(_count_locks)]:
            return _cached_count(path, checksum, mode, stat.st_mtime_ns, stat.st_size)
    except FileNotFoundError:
        return 0
    except OSError as error:
        # A temporary I/O failure must not poison the cache.
        logger.debug("无法读取谱面物件数 {}: {}", path, error)
        return 0


def recent_progress(score: UnifiedScore, path: Path) -> float | None:
    """Estimate progress for an unsuccessful list entry without downloading a map."""
    if score.passed and score.rank != "F":
        return None
    beatmap = score.beatmap
    if score.elapsed_ms is not None and beatmap and beatmap.total_length > 0:
        return min(1.0, max(0.0, score.elapsed_ms / (beatmap.total_length * 1000)))

    played, total = _judgement_counts(score)
    mode = score.ruleset_id % 4
    native = beatmap is not None and not beatmap.convert and beatmap.mode == mode
    # A failed stable play can report maximum_statistics for only the played prefix.
    if score.score_version == "stable" and total == played:
        total = 0
    if native and mode != 2:
        count = beatmap.count_circles or 0
        if mode != 1:
            count += beatmap.count_sliders or 0
        if mode == 0:
            count += beatmap.count_spinners or 0
        if not count and total <= played:
            count = _verified_count(path, beatmap.checksum, mode)
        total = max(total, count)
    if mode in (1, 2) and native:
        total = max(total, beatmap.max_combo or 0)
    if not total or played > total:
        return None
    return played / total


def timeline(path: Path, score: UnifiedScore, native: str) -> dict:
    mode = score.ruleset_id % 4
    try:
        stat = path.stat()
        times, density = _map_timing(path, stat.st_mtime_ns, stat.st_size, native == "taiko")
    except (OSError, IndexError, ValueError, OverflowError) as exc:
        logger.debug("无法读取谱面时间轴 {}: {}", path, exc)
        times, density = (), ()
    converted = native != ("osu", "taiko", "fruits", "mania")[mode]
    result = {"density": density, "converted": converted, "fail_position": None, "judged_fraction": None}
    if score.passed:
        return result

    played, total = _judgement_counts(score)
    # Converted maps and nested objects can have a different judgement timeline.
    if not converted and mode != 2 and times and played <= len(times) and total in (0, played, len(times)):
        result["fail_position"] = (times[played - 1] - times[0]) / (times[-1] - times[0]) if played else 0.0
    else:
        result["judged_fraction"] = recent_progress(score, path)
    return result


def score_analysis(path: Path, score: UnifiedScore, beatmap: Beatmap, source: str, result) -> dict:
    mode = score.ruleset_id % 4
    details = timeline(path, score, beatmap.mode)
    if mode in (0, 1) and hasattr(result, "pp_aim"):
        parts = performance_components(result, mode)
        details["components"] = {name: value for name, value in parts.items() if value > 0 and name != "catch"}
    effective = getattr(result, "effective_miss_count", None)
    if mode in (0, 1) and effective is not None and abs(effective - (score.statistics.miss or 0)) >= 0.01:
        details["effective_misses"] = effective
    attributes = getattr(result, "map_attributes", None)
    if mode == 1:
        objects = attributes.n_circles if attributes else beatmap.count_circles if beatmap.mode == "taiko" else 0
    elif mode == 3:
        objects = attributes.n_objects if attributes else 0
    else:
        objects = beatmap.count_circles + beatmap.count_sliders + beatmap.count_spinners
    try:
        details["fc_pp"], details["ss_pp"] = score_projections(score, str(path), source, objects)
    except Exception as exc:
        # A missing hypothetical result must not hide a valid recorded play.
        logger.debug("成绩图 PP 推演不可用: {}", exc)
    return details


def extra_judgements(score: UnifiedScore) -> list[str]:
    if score.score_version != "lazer":
        return []
    labels = (
        (
            ("large_tick_hit", "节点"),
            ("slider_tail_hit", "滑条尾"),
            ("large_bonus", "大加分"),
            ("small_bonus", "小加分"),
        ),
        (("large_bonus", "大加分"), ("small_bonus", "小加分"), ("ignore_hit", "额外命中")),
        (("large_tick_miss", "大果漏接"), ("large_bonus", "香蕉")),
        (),
    )[score.ruleset_id % 4]
    items = []
    for key, label in labels:
        value = getattr(score.statistics, key)
        maximum = (score.maximum_statistics or {}).get(key)
        if maximum:
            items.append(f"{label} {value or 0:,}/{maximum:,}")
        elif value:
            items.append(f"{label} {value:,}")
    return items
