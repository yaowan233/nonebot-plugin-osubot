import asyncio
from io import BytesIO
from math import isfinite
from pathlib import Path

from nonebot.log import logger

from ..calculator import MapAttributes
from ..pp import cal_map_stars, get_osu_calculator, performance_components

from ..api import get_beatmapsets_info, osu_api
from ..beatmap_stats_moder import with_mods
from ..file import ensure_osu_file
from ..info.bg import prefetch_background
from ..performance import (
    PerformanceReport,
    PerformanceScenario,
    calculate_performance_report,
    format_scenario,
)
from ..schema import Beatmap
from ..schema.score import Mod
from ..schema.beatmapsets import GENRE_NAMES, LANGUAGE_NAMES
from ..utils import GM, normalize_map_mode
from .map_render import (
    duration_text,
    cached_avatar_data_uri,
    beatmap_background_data_uri,
)
from .map_svg import difficulty_window, render_map_svg
from .utils import gather_or_cancel


OBJECT_LABELS = {
    0: ("圆圈", "滑条", "转盘"),
    1: ("音符", "滚奏", "转盘"),
    2: ("水果", "果串", "香蕉"),
    3: ("单键", "长键", "其他"),
}


def _mode_stats(
    original: Beatmap, current: Beatmap, attributes: MapAttributes | None = None
) -> list[dict[str, str | float]]:
    od = {"key": "OD", "name": "判定难度", "before": original.accuracy, "after": current.accuracy}
    hp = {"key": "HP", "name": "体力消耗", "before": original.drain, "after": current.drain}
    rate = current.bpm / original.bpm if attributes and original.bpm and current.bpm else 1.0
    if attributes and attributes.great_window_ms:
        od["detail"] = f"±{attributes.great_window_ms / rate:.1f} ms"
    if current.mode_int == 1:
        return [hp, od]
    if current.mode_int == 3:
        keys = {"key": "KEYS", "name": "键位数", "before": original.cs, "after": current.cs}
        return [keys, hp, od]
    cs = {"key": "CS", "name": "圆圈大小", "before": original.cs, "after": current.cs}
    ar = {"key": "AR", "name": "接近速度", "before": original.ar, "after": current.ar}
    if attributes and attributes.radius:
        cs["detail"] = f"{attributes.radius:.1f} px"
    if attributes and attributes.preempt_ms:
        ar["detail"] = f"{attributes.preempt_ms / rate:.0f} ms"
    return [cs, hp, od, ar]


def _ruleset_map(path: Path, mode: int, mods: list[str]) -> MapAttributes:
    return get_osu_calculator().map_attributes(path, mode, mods)


def _apply_ruleset_metadata(mapinfo: Beatmap, ruleset_map: MapAttributes, mode: int, mods: list[str]) -> Beatmap:
    mapinfo.mode_int = mode
    mapinfo.mode = GM[mode]
    mapinfo.cs = ruleset_map.cs
    mapinfo.ar = ruleset_map.ar
    mapinfo.accuracy = ruleset_map.od
    mapinfo.drain = ruleset_map.hp
    mapinfo.bpm = ruleset_map.bpm

    if mode == 3:
        forced_keys = next((int(mod[0]) for mod in mods if len(mod) == 2 and mod[1] == "K" and mod[0].isdigit()), None)
        if forced_keys is not None:
            mapinfo.cs = forced_keys
        mapinfo.count_circles = ruleset_map.n_circles
        mapinfo.count_sliders = ruleset_map.n_holds
        mapinfo.count_spinners = max(ruleset_map.n_objects - ruleset_map.n_circles - ruleset_map.n_holds, 0)
    else:
        mapinfo.count_circles = ruleset_map.n_circles
        mapinfo.count_sliders = ruleset_map.n_sliders
        mapinfo.count_spinners = ruleset_map.n_spinners
    return mapinfo


def _scenario_payload(report: PerformanceReport) -> dict:
    return {
        "label": format_scenario(report.scenario, report.requested.max_combo),
        "pp": report.requested.pp,
        "stars": report.requested.stars,
        "accuracy": report.scenario.accuracy,
        "pp_components": report.requested.components,
        "points": [
            {
                "accuracy": point.accuracy,
                "pp": point.pp,
                "selected": point == report.requested,
            }
            for point in report.points
        ],
    }


def _performance_payload(path: Path, mode: int, mods: list[str]) -> tuple[dict, dict]:
    calculator = get_osu_calculator()
    accuracies = (100.0, 99.0, 98.0, 96.0, 95.0, 90.0)
    results = calculator.calculate_many(
        [{"file_path": str(path), "mode": mode, "mods": mods, "acc": accuracy} for accuracy in accuracies],
        reading_at=100.0,
    )
    ss = results[0]
    original_stars = ss.stars if not mods else calculator.stars(path, mode, [])
    return {
        "stars": ss.stars,
        "original_stars": original_stars,
        "ss_pp": ss.pp,
        "max_combo": ss.max_combo,
        "pp_matrix": [
            {"accuracy": accuracy, "pp": result.pp, "selected": accuracy == 100.0}
            for accuracy, result in zip(accuracies, results)
        ],
    }, performance_components(ss, mode)


def _named_metadata(raw_set: dict, key: str, fallback: dict[int, str]) -> str:
    value = raw_set.get(key)
    if isinstance(value, dict):
        return str(value.get("name") or value.get("name_unicode") or fallback.get(int(value.get("id") or 0), "其他"))
    return fallback.get(int(raw_set.get(f"{key}_id") or 0), "其他")


def _related_user_names(raw_set: dict) -> dict[int, str]:
    return {
        user["id"]: user["username"]
        for user in raw_set.get("related_users") or []
        if user.get("id") is not None and user.get("username")
    }


def _nominations_text(raw_set: dict) -> str:
    nominations = raw_set.get("current_nominations") or []
    related_users = _related_user_names(raw_set)
    names = []
    for nomination in nominations:
        user = nomination.get("user") or {}
        name = user.get("username") or nomination.get("username") or related_users.get(nomination.get("user_id"))
        if name and name not in names:
            names.append(str(name))
    if names:
        return " / ".join(names[:3])
    summary = raw_set.get("nominations_summary") or {}
    current = summary.get("current")
    required = summary.get("required")
    if current is not None and required is not None:
        return f"{current} / {required} 已提名"
    return "暂无"


def _rating_payload(raw_set: dict) -> tuple[float | None, int, list[int]]:
    # osu! returns an unused bucket at index 0. Only scores 1–10 count.
    distribution = [int(value or 0) for value in (raw_set.get("ratings") or [])[-10:]]
    votes = sum(distribution)
    if not votes:
        return None, 0, distribution
    rating = sum(index * count for index, count in enumerate(distribution, 1)) / votes
    return rating, votes, distribution


def _community_tags(raw_set: dict, map_id: int) -> list[str]:
    # related_tags is a dictionary for the entire set. Only the selected
    # difficulty's top_tag_ids describe the patterns players voted for.
    tags = {tag["id"]: tag["name"] for tag in raw_set.get("related_tags") or [] if tag.get("name") and "id" in tag}
    selected = next((b for b in raw_set.get("beatmaps") or [] if b.get("id") == map_id), {})
    votes = sorted(selected.get("top_tag_ids") or [], key=lambda vote: vote.get("count") or 0, reverse=True)
    return [tags[vote["tag_id"]].split("/", 1)[-1] for vote in votes if vote.get("tag_id") in tags]


def _difficulty_list(api_map: Beatmap, raw_set: dict, original_stars: float) -> list[dict]:
    # Keep the website's native difficulty order stable when applying mods or converting.
    difficulties = [
        {
            "id": item.get("id"),
            "checksum": item.get("checksum"),
            "version": item.get("version") or "Difficulty",
            "mode": item.get("mode_int", api_map.mode_int),
            "stars": float(item.get("difficulty_rating") or 0),
            "current": item.get("id") == api_map.id,
            "owners": [owner["username"] for owner in item.get("owners") or [] if owner.get("username")],
        }
        for item in raw_set.get("beatmaps") or []
    ]
    if not any(item["current"] for item in difficulties):
        difficulties.append(
            {
                "id": api_map.id,
                "version": api_map.version,
                "mode": api_map.mode_int,
                "stars": api_map.difficulty_rating or original_stars,
                "current": True,
                "owners": [owner.username for owner in api_map.owners or []],
            }
        )
    return sorted(difficulties, key=lambda item: (item["mode"], item["stars"]))


async def _resolve_difficulties(
    api_map: Beatmap, raw_set: dict, performance: dict, mods: list[str], target_mode: int | None
) -> list[dict]:
    difficulties = _difficulty_list(api_map, raw_set, performance["original_stars"])
    active, visible = difficulty_window(difficulties)
    selected = difficulties[active]
    selected["stars"] = performance["stars"]

    async def resolve(item: dict) -> None:
        native = item["mode"]
        mode = int(normalize_map_mode(target_mode, native)) if target_mode is not None else native
        if item is selected:
            item["mode"] = mode
            return
        if not mods and mode == native:
            return
        try:
            path = await asyncio.wait_for(
                ensure_osu_file(api_map.beatmapset_id, item["id"], item["checksum"]), timeout=5
            )
            stars = await asyncio.to_thread(cal_map_stars, path, mode, mods)
            if not isfinite(stars) or stars < 0:
                raise ValueError("无效的难度星级")
        except Exception as exc:
            logger.debug(f"同组难度 {item['id']} 星级计算失败，保留原谱星级：{exc}")
            item["fallback"] = True
            return
        item.update(mode=mode, stars=stars)

    await asyncio.gather(*(resolve(item) for item in visible))
    return difficulties


def _calculate_map(path: Path, mode: int, mods: list[str]):
    original = _ruleset_map(path, mode, [])
    current = _ruleset_map(path, mode, mods) if mods else original
    performance, components = _performance_payload(path, mode, mods)
    return original, current, performance, components


async def draw_map_info(
    mapid: int,
    mods: list[str],
    target_mode: int | None = None,
    *,
    scenario: PerformanceScenario | None = None,
) -> BytesIO:
    raw_map = await osu_api("map", map_id=mapid)
    api_map = Beatmap(**raw_map)
    beatmapset = api_map.beatmapset
    if beatmapset is None:
        raise ValueError("谱面信息缺少谱面组数据")

    mod_names = [name.upper() for name in mods if name.upper() != "NM"]
    mode = int(normalize_map_mode(target_mode, api_map.mode_int)) if target_mode is not None else api_map.mode_int

    async def load_set():
        try:
            return await get_beatmapsets_info(api_map.beatmapset_id)
        except Exception:
            return None

    async def prepare_map():
        async with prefetch_background(api_map.id, api_map.beatmapset_id) as prefetch:
            path = await ensure_osu_file(api_map.beatmapset_id, mapid, api_map.checksum)
            calculation, cover = await gather_or_cancel(
                asyncio.to_thread(_calculate_map, path, mode, mod_names),
                beatmap_background_data_uri(
                    api_map.id,
                    api_map.beatmapset_id,
                    f"https://assets.ppy.sh/beatmaps/{api_map.beatmapset_id}/covers/cover@2x.jpg",
                    prefetch,
                ),
            )
        return path, calculation, cover

    full_beatmapset, avatar, prepared = await gather_or_cancel(
        load_set(), cached_avatar_data_uri(beatmapset.user_id), prepare_map()
    )
    osu_file, (original_ruleset, current_ruleset, performance, pp_components), cover = prepared
    original = _apply_ruleset_metadata(api_map.model_copy(deep=True), original_ruleset, mode, [])
    current = _apply_ruleset_metadata(
        api_map.model_copy(deep=True),
        current_ruleset,
        mode,
        mod_names,
    )
    current = with_mods(current, None, [Mod(acronym=name) for name in mod_names])

    raw_set = raw_map.get("beatmapset") or {}
    rating, rating_votes, rating_distribution = _rating_payload(raw_set)
    failtimes = raw_map.get("failtimes") or {}
    set_details = full_beatmapset.model_dump() if full_beatmapset is not None else raw_set
    owners = api_map.owners or []
    # The stored creator credit can predate a rename. Use the same account name as the difficulty tabs.
    mapper_names = _related_user_names(set_details)
    mapper_names.update({owner.id: owner.username for owner in owners if owner.username})
    difficulties_task = _resolve_difficulties(api_map, set_details, performance, mod_names, target_mode)
    scenario_report = None
    if scenario is None:
        difficulties = await difficulties_task
    else:
        difficulties, scenario_report = await gather_or_cancel(
            difficulties_task,
            asyncio.to_thread(calculate_performance_report, osu_file, mode, mod_names, scenario),
        )
    length_ratio = current.total_length / original.total_length if original.total_length else 1.0

    payload = {
        "set": {
            "id": beatmapset.id,
            "title": beatmapset.title,
            "title_unicode": beatmapset.title_unicode,
            "artist": beatmapset.artist,
            "artist_unicode": beatmapset.artist_unicode,
            "creator": mapper_names.get(beatmapset.user_id, beatmapset.creator),
            "user_id": beatmapset.user_id,
            "source": beatmapset.source,
            "status": original.status,
            "ranked_date": (beatmapset.ranked_date or "")[:10].replace("-", "."),
            "plays": beatmapset.play_count,
            "favourites": beatmapset.favourite_count,
            "tags": beatmapset.tags.split() if beatmapset.tags else [],
            "community_tags": _community_tags(set_details, api_map.id),
            "genre": _named_metadata(raw_set, "genre", GENRE_NAMES),
            "language": _named_metadata(raw_set, "language", LANGUAGE_NAMES),
            "nominations": _nominations_text(set_details),
            "cover": cover,
            "avatar": avatar,
        },
        "map": {
            "id": current.id,
            "version": current.version,
            "owners": [owner.username for owner in owners]
            if any(owner.id != beatmapset.user_id for owner in owners)
            else [],
            "mode_int": current.mode_int,
            "lazer_only": bool(raw_map.get("lazer_only")),
            "converted": current.mode_int != api_map.mode_int,
            "stars": performance["stars"],
            "original_stars": performance["original_stars"],
            "ss_pp": performance["ss_pp"],
            "pp_components": pp_components,
            "pp_matrix": performance["pp_matrix"],
            "bpm": current.bpm or 0,
            "original_bpm": original.bpm or 0,
            "duration": duration_text(current.total_length),
            "drain_duration": duration_text(original.hit_length * length_ratio),
            "max_combo": performance["max_combo"],
            "objects": current.count_circles + current.count_sliders + current.count_spinners,
            "circles": current.count_circles,
            "sliders": current.count_sliders,
            "spinners": current.count_spinners,
            "plays": current.playcount,
            "passes": current.passcount,
            "mods": mod_names,
            "stats": _mode_stats(original, current, current_ruleset),
            "object_labels": OBJECT_LABELS[mode],
            "rating": rating,
            "rating_votes": rating_votes,
            "rating_distribution": rating_distribution,
            "fail_points": failtimes.get("fail") or [],
            "exit_points": failtimes.get("exit") or [],
        },
        "difficulties": difficulties,
        "scenario": _scenario_payload(scenario_report) if scenario_report is not None else None,
    }
    return await render_map_svg(payload)
