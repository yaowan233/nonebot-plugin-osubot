import asyncio
import json
from copy import copy
import threading
from datetime import datetime, timedelta
from io import BytesIO
from typing import Optional, Union

from nonebot.log import logger

from ..api import get_beatmapsets_info, get_server, get_user_info_data, get_user_scores
from ..exceptions import NetworkError
from ..file import ensure_osu_file, get_pfm_img, map_path
from ..mods import get_mods_list, get_speed_change_labels
from ..pp import cal_pp, cal_stars
from ..schema import Beatmap
from ..schema.score import UnifiedScore
from ..beatmap_stats_moder import with_mods
from ..server import ServerFeature
from .bp_svg import COVER_SIZE, render_bp_svg
from .info import _profile_background
from .score import _player_avatar_data_uri, _team_icon_data, cal_score_info, draw_selected_score
from .svg_render import thumbnail_data_uri
from ..score_filters import filter_scores_with_regex, field_name


_STAR_RATING_MODS = frozenset({"DT", "NC", "HT", "HR", "EZ", "DC", "DA"})
_CALCULATED_PP_CACHE_MAX_ENTRIES = 1024
_calculated_pp_cache: dict[tuple, float] = {}
_calculated_pp_cache_lock = threading.Lock()


def _has_star_rating_mod(score: UnifiedScore) -> bool:
    return any(mod.acronym.upper() in _STAR_RATING_MODS for mod in score.mods)


def _requires_osu_file(score: UnifiedScore) -> bool:
    return score.pp is None or _has_star_rating_mod(score)


def _calculated_pp(score: UnifiedScore, osu_file, source: str) -> float:
    stat = osu_file.stat()
    statistics = getattr(score, "statistics", None)
    if hasattr(statistics, "model_dump"):
        statistics = statistics.model_dump(mode="json")
    mods = [
        {
            "acronym": mod.acronym,
            **({"settings": mod.settings} if mod.settings else {}),
        }
        for mod in score.mods
    ]
    key = (
        str(osu_file.resolve()),
        stat.st_mtime_ns,
        stat.st_size,
        source,
        getattr(score, "ruleset_id", None),
        json.dumps(mods, ensure_ascii=True, sort_keys=True, separators=(",", ":")),
        getattr(score, "accuracy", None),
        getattr(score, "max_combo", None),
        getattr(score, "legacy_total_score", None),
        json.dumps(statistics, ensure_ascii=True, sort_keys=True, separators=(",", ":"), default=str),
    )
    with _calculated_pp_cache_lock:
        if key in _calculated_pp_cache:
            return _calculated_pp_cache[key]
    value = float(cal_pp(score, str(osu_file.absolute()), source).pp)
    with _calculated_pp_cache_lock:
        if len(_calculated_pp_cache) >= _CALCULATED_PP_CACHE_MAX_ENTRIES:
            _calculated_pp_cache.pop(next(iter(_calculated_pp_cache)))
        _calculated_pp_cache[key] = value
    return value


_LIST_ASSET_TIMEOUT = 5.0


async def _gather_optional_assets(tasks: list, *, batch_size: int, label: str) -> None:
    """A missing thumbnail or optional star calculation should not discard the list."""
    if not tasks:
        return
    # Leave room for multiple batches on long lists behind the shared download limits.
    budget = _LIST_ASSET_TIMEOUT * ((len(tasks) + batch_size - 1) // batch_size)
    results = await asyncio.gather(*(asyncio.wait_for(task, budget) for task in tasks), return_exceptions=True)
    failures = sum(isinstance(result, BaseException) for result in results)
    if failures:
        logger.warning(f"BP 列表有 {failures} 个{label}下载失败，已使用 API 数据继续渲染")


async def draw_bp(
    project: str,
    uid: int,
    is_lazer: bool,
    mode: str,
    mods: Optional[list],
    low_bound: int,
    high_bound: int,
    day: int,
    search_condition: list,
    source: str,
    *,
    single_if_unique: bool = False,
) -> BytesIO | tuple[BytesIO, UnifiedScore]:
    info_task = asyncio.create_task(get_user_info_data(uid, mode, source, use_score_cache=True))
    try:
        scores, selected = await select_bp_scores(
            project,
            uid,
            is_lazer,
            mode,
            mods,
            low_bound,
            high_bound,
            day,
            search_condition,
            source,
        )
        if single_if_unique and len(selected) == 1:
            return await draw_selected_score(selected[0], uid, is_lazer, mode, source, info_task)
        info = await info_task
    except BaseException:
        if not info_task.done():
            info_task.cancel()
        await asyncio.gather(info_task, return_exceptions=True)
        raise
    return await draw_pfm(
        project,
        uid,
        scores,
        selected,
        mode,
        source,
        low_bound,
        high_bound,
        day,
        info=info,
    )


async def select_bp_scores(
    project: str,
    uid: int,
    is_lazer: bool,
    mode: str,
    mods: Optional[list],
    low_bound: int,
    high_bound: int,
    day: int,
    search_condition: list,
    source: str,
) -> tuple[list[UnifiedScore], list[UnifiedScore]]:
    """Fetch and filter BP scores without rendering them."""
    api_limit = high_bound if project in {"bp", "firsts"} and not mods and not search_condition else 200
    scope = "firsts" if project == "firsts" else "best"
    scores = await get_user_scores(
        uid,
        mode,
        scope,
        source=source,
        legacy_only=not is_lazer,
        limit=api_limit,
    )
    candidates = scores
    if project == "tbp":
        cutoff = datetime.now() - timedelta(days=day)
        candidates = [score for score in candidates if score.ended_at > cutoff]
    if mods:
        mods_ls = get_mods_list(candidates, mods, exact=True)
        if low_bound > len(mods_ls):
            raise NetworkError(f"未找到开启 {'|'.join(mods)} Mods的成绩")
        candidates = [candidates[i] for i in mods_ls]
    selected = candidates if search_condition else candidates[low_bound - 1 : high_bound]
    for index, score in enumerate(selected):
        if score.mods and any(mod.acronym == "NC" for mod in score.mods):
            score.mods = [mod for mod in score.mods if mod.acronym != "DT"]
        selected[index] = cal_score_info(is_lazer, score, source)
    if search_condition:
        selected = await filter_bp_scores(selected, search_condition, source)
        selected = selected[low_bound - 1 : high_bound]
    if not selected:
        raise NetworkError("未查询到游玩记录")
    return scores, selected


_SET_FIELDS = {
    "tags": "tags",
    "any": "tags",
    "language": "language_id",
    "genre": "genre_id",
    "source": "source",
    "guest": "owners",
    "creator": "owners",
    "total": "count_circles",
    "count_circles": "count_circles",
    "count_sliders": "count_sliders",
    "count_spinners": "count_spinners",
}


_MOD_FIELDS = {"bpm", "total_length", "ar", "od", "cs", "hp"}


def _modded_view(score: UnifiedScore, stars: dict[int, float]) -> UnifiedScore:
    """Expose effective stats to the filter without changing the original map or score identity."""
    original = score.beatmap
    if not original or not score.mods:
        return score
    view = copy(score)
    view.beatmap = copy(original)
    if id(score) in stars:
        view.beatmap.stars = stars[id(score)]
    if not _has_star_rating_mod(score):
        return view
    stats = Beatmap.model_construct(
        bpm=original.bpm or 0,
        total_length=original.total_length,
        ar=original.ar or 0,
        accuracy=original.od or 0,
        cs=original.cs or 0,
        drain=original.hp or 0,
    )
    nc = any(mod.acronym == "NC" for mod in score.mods)
    mods = [mod for mod in score.mods if not (nc and mod.acronym == "DT")]
    with_mods(stats, score, mods)
    for key in _MOD_FIELDS:
        if getattr(original, key) is not None:
            setattr(view.beatmap, key, getattr(stats, {"od": "accuracy", "hp": "drain"}.get(key, key)))
    return view


async def _calculated_fields(scores, fields, source):
    """Fetch each required .osu only once. Keep API values when calculation is unavailable."""
    stars = {}
    pending = {}
    for score in scores:
        if score.beatmap and (
            ("stars" in fields and _has_star_rating_mod(score)) or ("pp" in fields and score.pp is None)
        ):
            pending.setdefault(score.beatmap.id, []).append(score)
    semaphore = asyncio.Semaphore(4)

    async def calculate(rows):
        beatmap = rows[0].beatmap
        async with semaphore:
            try:
                path = await ensure_osu_file(beatmap.set_id, beatmap.id, beatmap.checksum)
            except Exception as exc:
                logger.debug(f"无法读取筛选所需的谱面 {beatmap.id}: {exc}")
                return
            for row in rows:
                if "stars" in fields and _has_star_rating_mod(row):
                    try:
                        stars[id(row)] = await asyncio.to_thread(cal_stars, row, str(path), source)
                    except Exception as exc:
                        logger.debug(f"无法计算筛选星数 {beatmap.id}: {exc}")
                if "pp" in fields and row.pp is None:
                    try:
                        row.pp = await asyncio.to_thread(_calculated_pp, row, path, source)
                    except Exception as exc:
                        logger.debug(f"无法计算筛选 PP {beatmap.id}: {exc}")

    await asyncio.gather(*(calculate(rows) for rows in pending.values()))
    return stars


async def filter_bp_scores(scores: list[UnifiedScore], conditions: list, source: str = "osu") -> list[UnifiedScore]:
    """Run cheap predicates first, then fetch metadata and calculate only the requested attributes."""
    fields = {field_name(key, value) for key, _, value in conditions}
    required = {_SET_FIELDS[key] for key in fields if key in _SET_FIELDS}
    delayed = fields.intersection(_SET_FIELDS)
    if any(field_name(k, v) == "max_combo" and ("%" in v or "." in v) for k, _, v in conditions):
        required.add("max_combo")
        delayed.add("max_combo")
    calculated = fields.intersection({"stars"})
    if "pp" in fields and any(row.pp is None for row in scores):
        calculated.add("pp")

    def predicates(keys):
        return [item for item in conditions if field_name(item[0], item[2]) in keys]

    selected = filter_scores_with_regex(scores, predicates(fields - delayed - calculated - _MOD_FIELDS))
    if required and selected:
        await _ensure_score_metadata(selected, required)
        selected = filter_scores_with_regex(selected, predicates(delayed))
    if selected and (calculated or fields.intersection(_MOD_FIELDS)):
        stars = await _calculated_fields(selected, calculated, source) if calculated else {}
        views = [_modded_view(row, stars) for row in selected]
        matched = {id(row) for row in filter_scores_with_regex(views, predicates(calculated | _MOD_FIELDS))}
        selected = [row for row, view in zip(selected, views) if id(view) in matched]
    return selected


async def _ensure_score_tags(scores: list[UnifiedScore]) -> None:
    await _ensure_score_metadata(scores, {"tags"})


async def _ensure_score_metadata(scores: list[UnifiedScore], fields: set[str]) -> None:
    """Share one cached set request across all scores and difficulties of a song."""
    missing: dict[int, list] = {}
    for score in scores:
        beatmap = score.beatmap
        if beatmap is None:
            continue
        for field in fields:
            if getattr(beatmap, field, None) is not None:
                continue
            value = getattr(getattr(score, "beatmapset", None), field, None)
            if value is not None:
                setattr(beatmap, field, value)
        if any(getattr(beatmap, field, None) is None for field in fields):
            missing.setdefault(beatmap.set_id, []).append(beatmap)
    semaphore = asyncio.Semaphore(5)

    async def fill(set_id: int, beatmaps: list) -> None:
        async with semaphore:
            beatmapset = await get_beatmapsets_info(set_id)
        maps = {item.id: item for item in getattr(beatmapset, "beatmaps", [])}
        for beatmap in beatmaps:
            detail = maps.get(getattr(beatmap, "id", None))
            for field in ("tags", "genre_id", "language_id", "source", "title_unicode", "artist_unicode"):
                if getattr(beatmap, field, None) is None and (value := getattr(beatmapset, field, None)) is not None:
                    setattr(beatmap, field, value)
            if getattr(beatmap, "host_id", None) is None:
                beatmap.host_id = getattr(beatmapset, "user_id", None)
            if detail:
                for field in ("owners", "max_combo", "count_circles", "count_sliders", "count_spinners"):
                    if getattr(beatmap, field, None) is None:
                        setattr(beatmap, field, getattr(detail, field, None))

    results = await asyncio.gather(*(fill(sid, maps) for sid, maps in missing.items()), return_exceptions=True)
    for result in results:
        if isinstance(result, BaseException):
            raise result


async def _banner(info, source: str) -> str | None:
    # Reuse the profile artwork. A slow or missing banner falls back to the first cover.
    try:
        return await asyncio.wait_for(_profile_background(info, source), timeout=2)
    except (asyncio.TimeoutError, OSError):
        return None


async def draw_pfm(
    project: str,
    uid: int,
    score_ls: list[UnifiedScore],
    score_ls_filtered: list[UnifiedScore],
    mode: str,
    source: str,
    low_bound: int = 0,
    high_bound: int = 0,
    day: int = 0,
    *,
    info=None,
) -> Union[str, BytesIO]:
    if not score_ls_filtered:
        raise NetworkError("未查询到游玩记录")
    cover_paths = [map_path / str(score.beatmap.set_id) / "cover.jpg" for score in score_ls_filtered]
    cover_tasks = [
        get_pfm_img(
            f"https://assets.ppy.sh/beatmaps/{score.beatmap.set_id}/covers/cover.jpg",
            cover_path,
        )
        for score, cover_path in zip(score_ls_filtered, cover_paths)
        if not cover_path.exists()
    ]
    osu_tasks = [
        ensure_osu_file(score.beatmap.set_id, score.beatmap.id, score.beatmap.checksum)
        for score in score_ls_filtered
        if _requires_osu_file(score)
    ]
    resources = [
        _gather_optional_assets(cover_tasks, batch_size=10, label="封面"),
        _gather_optional_assets(osu_tasks, batch_size=5, label="谱面文件"),
    ]
    if info is None:
        info, *_ = await asyncio.gather(get_user_info_data(uid, mode, source, use_score_cache=True), *resources)
        resources = []
    avatar_data, team_data, banner, *_ = await asyncio.gather(
        _player_avatar_data_uri(info, source),
        _team_icon_data(info),
        _banner(info, source),
        *resources,
    )

    first_index = low_bound if project in {"relist", "prlist"} and low_bound else 1
    score_indices = {id(score): index for index, score in enumerate(score_ls, start=first_index)}

    def build_play(score: UnifiedScore, cover_path, fallback_index: int) -> dict:
        osu_file = map_path / str(score.beatmap.set_id) / f"{score.beatmap.id}.osu"
        stars = score.beatmap.stars
        pp = score.pp
        if osu_file.exists() and _has_star_rating_mod(score):
            try:
                stars = cal_stars(score, str(osu_file.absolute()), source)
            except Exception:
                pass
        if pp is None and osu_file.exists():
            try:
                pp = _calculated_pp(score, osu_file, source)
            except Exception:
                pass
        speed_changes = get_speed_change_labels(score.mods)
        mods = [mod.acronym for mod in score.mods]
        if "NC" in mods and "DT" in mods:
            mods.remove("DT")
        bp_index = score_indices.get(id(score), fallback_index)
        try:
            cover = thumbnail_data_uri(cover_path, max_width=COVER_SIZE[0], max_height=COVER_SIZE[1])
        except OSError:
            cover = None
        return {
            "index": bp_index,
            "title": score.beatmap.title,
            "artist": score.beatmap.artist,
            "version": score.beatmap.version,
            "cover_data": cover,
            "rank": getattr(score, "rank", None),
            "combo": getattr(score, "max_combo", None),
            "pp": pp or 0,
            "accuracy": score.accuracy,
            "stars": stars,
            "mods": mods,
            "speed_changes": speed_changes,
            "date": score.ended_at.strftime("%Y.%m.%d"),
            "score_version": (
                getattr(score, "score_version", None)
                if get_server(source).supports(ServerFeature.SCORE_VERSION)
                else None
            ),
        }

    plays = await asyncio.gather(
        *(
            asyncio.to_thread(build_play, score, cover_path, low_bound + index)
            for index, (score, cover_path) in enumerate(zip(score_ls_filtered, cover_paths))
        )
    )

    if project == "bp":
        shown_high = min(high_bound, low_bound + len(score_ls_filtered) - 1)
        section_title = "最佳成绩"
        range_label = f"BP {low_bound}–{shown_high}"
    elif project == "firsts":
        shown_high = min(high_bound, low_bound + len(score_ls_filtered) - 1)
        section_title = "第一名成绩"
        range_label = f"榜一 {low_bound}–{shown_high}"
    elif project == "prlist":
        section_title, range_label = "上传成绩", "近 24 小时"
    elif project == "relist":
        section_title, range_label = "上传成绩", "近 24 小时 · 含未通过"
    elif project == "map_scores":
        section_title = "谱面成绩"
        range_label = f"搜索结果 · {len(score_ls_filtered)} 个难度"
    else:
        section_title, range_label = "新增最佳成绩", f"近 {day} 日"
    payload = {
        "mode": mode,
        "section_title": section_title,
        "range_label": range_label,
        "generated_at": datetime.now().strftime("%Y/%m/%d %H:%M:%S"),
        "user": {
            "id": info.id,
            "name": info.username,
            "avatar_data": avatar_data,
            "banner": banner,
            "country": info.country_code,
            "support_level": info.support_level,
            "team": ({**info.team.model_dump(), "flag_data": team_data} if info.team else None),
            "statistics": info.statistics.model_dump() if info.statistics else {},
        },
        "plays": plays,
    }
    return await render_bp_svg(payload)
