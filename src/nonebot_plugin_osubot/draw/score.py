import asyncio
import base64
from collections.abc import Callable
from copy import copy
from io import BytesIO
from pathlib import Path
from typing import Optional
from functools import lru_cache

from PIL import Image, ImageDraw

from ..utils import FGM, NGM, normalize_map_mode
from ..mods import clock_rate, get_mods_list, get_speed_change_label
from ..exceptions import NetworkError
from ..info.bg import prefetch_background
from ..schema.user import UnifiedUser
from ..schema import Beatmap
from ..server import ServerFeature
from ..beatmap_stats_moder import with_mods
from ..pp import cal_pp, get_osu_calculator, without_relax_mods
from ..schema.score import Mod, UnifiedScore, NewStatistics
from ..score_query import map_score_to_unified
from ..api import build_unified_beatmap, get_map_scores, get_server, get_user_info_data, get_user_scores, osu_api
from ..file import ensure_osu_file, user_cache_path, team_cache_path, get_projectimg
from .utils import (
    calc_songlen,
    gather_or_cancel,
    open_user_icon,
)
from .map_render import card_background
from .score_svg import render_score_svg
from .score_details import dimensions, extra_judgements, score_analysis


_PORTRAIT_WAIT = 0.8
_portrait_tasks: dict[tuple[str, int], asyncio.Task[str | None]] = {}


def _map_score_to_unified(score, map_json: dict) -> UnifiedScore:
    """Compatibility wrapper for callers that used the old drawing helper."""
    return map_score_to_unified(score, map_json)


def _mania_ln_ratio(osu_path: str, mods: list[Mod], fallback: Beatmap, attributes=None) -> str | None:
    """Return the hold-note share for the actual mania ruleset map."""
    try:
        beatmap = attributes or get_osu_calculator().map_attributes(osu_path, 3, mods)
        holds = int(beatmap.n_holds)
        total = int(beatmap.n_objects)
    except Exception:
        holds = int(fallback.count_sliders or 0)
        total = sum(
            int(value or 0) for value in (fallback.count_circles, fallback.count_sliders, fallback.count_spinners)
        )
    if total <= 0:
        return None
    holds = max(0, min(holds, total))
    return f"{holds / total * 100:.1f}%"


async def draw_score(
    project: str,
    uid: int,
    is_lazer: bool,
    mode: str,
    mods: Optional[list[str]],
    search_condition: list,
    source: str = "osu",
    best: int = 1,
    *,
    return_context: bool = False,
    on_map_selected: Callable[[int, int | None], None] | None = None,
    return_score: bool = False,
) -> BytesIO | tuple[BytesIO, int, int] | tuple[BytesIO, UnifiedScore]:
    if project not in {"bp", "recent", "pr"}:
        raise ValueError(f"Unknown score project: {project}")
    scope = "best" if project == "bp" else "recent"
    pool_size = 200 if project == "bp" else 100
    info_task = asyncio.create_task(get_user_info_data(uid, mode, source, use_score_cache=True))
    try:
        scores = await get_user_scores(
            uid,
            mode,
            scope,
            source=source,
            legacy_only=not is_lazer,
            include_failed=project != "pr",
            limit=max(pool_size, best) if mods or search_condition else best,
        )
        if mods:
            scores = [scores[i] for i in get_mods_list(scores, mods, exact=True)]
        if search_condition:
            from .bp import filter_bp_scores

            for score in scores:
                cal_score_info(is_lazer, score, source)
            scores = await filter_bp_scores(scores, search_condition, source)
        if not 1 <= best <= len(scores):
            raise NetworkError("未查询到游玩记录")
        selected = scores[best - 1]
        if on_map_selected is not None:
            on_map_selected(selected.beatmap.id, selected.beatmap.set_id)
        image, score = await draw_selected_score(selected, uid, is_lazer, mode, source, info_task)
    finally:
        if not info_task.done():
            info_task.cancel()
        await asyncio.gather(info_task, return_exceptions=True)
    if return_context:
        return image, score.beatmap.id, score.beatmap.set_id
    if return_score:
        return image, score
    return image


async def draw_selected_score(
    score: UnifiedScore,
    uid: int,
    is_lazer: bool,
    mode: str,
    source: str = "osu",
    info_task: asyncio.Task | None = None,
) -> tuple[BytesIO, UnifiedScore]:
    """Render one already-selected score without repeating list selection."""
    info, map_json = await gather_or_cancel(
        info_task if info_task is not None else get_user_info_data(uid, mode, source, use_score_cache=True),
        osu_api("map", map_id=score.beatmap.id),
    )
    # 判断是否开启lazer模式
    if get_server(source).supports(ServerFeature.LEGACY_SCORE_RULES):
        score = cal_score_info(is_lazer, score, source)
    image = await draw_score_pic(score, info, map_json, "", source)
    return image, score


async def filter_map_scores(scores, map_json, mods, conditions, is_lazer, source):
    """Keep the same candidate order for /s #n and /ss before taking a range."""
    if mods:
        scores = [scores[i] for i in get_mods_list(scores, mods, exact=True)]
    if conditions:
        from .bp import filter_bp_scores

        for score in scores:
            if score.beatmap is None:
                score.beatmap = build_unified_beatmap(score, map_json)
            cal_score_info(is_lazer, score, source)
        scores = await filter_bp_scores(scores, conditions, source)
    if not scores:
        raise NetworkError("该谱面没有符合筛选条件的成绩")
    return sorted(scores, key=lambda score: score.ended_at, reverse=True)


async def draw_score_by_id(score_id: int, *, on_map_selected: Callable[[int, int | None], None] | None = None):
    from ..api import api, api_info
    from ..schema.score import NewScore

    raw = await api_info("score", f"{api}/scores/{score_id}")
    try:
        record = NewScore.model_validate(raw)
    except ValueError as error:
        raise NetworkError("成绩数据不完整") from error
    if on_map_selected is not None:
        on_map_selected(record.beatmap_id, record.beatmap.beatmapset_id if record.beatmap else None)
    metadata, user = await gather_or_cancel(
        osu_api("map", map_id=record.beatmap_id),
        get_user_info_data(record.user_id, NGM[str(record.ruleset_id)], "osu", use_score_cache=True),
    )
    score = cal_score_info(True, map_score_to_unified(record, metadata), "osu")
    image = await draw_score_pic(score, user, metadata, record.rank_global or "", "osu")
    return image, record.beatmap_id, metadata["beatmapset_id"]


async def get_score_data(
    uid: int,
    is_lazer: bool,
    mode: Optional[str],
    mods: Optional[list[str]],
    mapid: int = 0,
    source: str = "osu",
    *,
    return_score: bool = False,
    search_condition: list | None = None,
    index: int | None = None,
    prefer_pp: bool = False,
) -> BytesIO | tuple[BytesIO, UnifiedScore]:
    map_json = await osu_api("map", map_id=mapid)
    native_mode = int(map_json["mode_int"])
    mode = NGM[normalize_map_mode(FGM[mode], native_mode, source)]
    best_only = not prefer_pp and not mods and not search_condition and index is None
    lookup, info = await gather_or_cancel(
        get_map_scores(uid, mode, map_json, source, legacy_only=not is_lazer, best_only=best_only),
        get_user_info_data(uid, mode, source, use_score_cache=True),
    )
    if not lookup.scores:
        if lookup.origin == "history":
            raise NetworkError("该谱面没有官网排行榜，且本地历史库尚未收录该成绩")
        raise NetworkError("未查询到游玩记录")
    if best_only:
        grank = lookup.position or ""
        score = max(lookup.scores, key=lambda row: row.total_score)
    else:
        grank = ""
        matches = await filter_map_scores(lookup.scores, map_json, mods, search_condition, is_lazer, source)
        if index is not None:
            if not 1 <= index <= len(matches):
                raise NetworkError(f"该谱面只有 {len(matches)} 条符合条件的成绩")
            score = matches[index - 1]
        else:
            score = max(matches, key=lambda row: (row.pp or 0, row.total_score))
    # 判断是否开启lazer模式
    if get_server(source).supports(ServerFeature.LEGACY_SCORE_RULES):
        score = cal_score_info(is_lazer, score, source)
    image = await draw_score_pic(score, info, map_json, grank, source)
    if return_score:
        return image, score
    return image


async def draw_score_pic(score_info: UnifiedScore, info: UnifiedUser, map_json, grank, source) -> BytesIO:
    original = Beatmap(**map_json)
    mapinfo = with_mods(copy(original), score_info, score_info.mods)
    # mania 转谱的键位数沿用原绘图逻辑计算。
    if score_info.ruleset_id == 3 and mapinfo.mode == "osu":
        temp_accuracy = mapinfo.accuracy
        total_objects = mapinfo.count_circles + mapinfo.count_sliders + mapinfo.count_spinners
        convert = (mapinfo.count_sliders + mapinfo.count_spinners) / total_objects if total_objects else 0
        convert_od = round(temp_accuracy)
        if convert < 0.20 or (convert < 0.30 or round(mapinfo.cs) >= 5) and convert_od > 5:
            mapinfo.cs = 7.0
        elif (convert < 0.30 or round(mapinfo.cs) >= 5) and convert_od <= 5:
            mapinfo.cs = 6.0
        elif convert > 0.60 and convert_od > 4:
            mapinfo.cs = 5.0
        elif convert > 0.60 and convert_od <= 4:
            mapinfo.cs = 4.0
        else:
            temp_accuracy += 1
            mapinfo.cs = max(4.0, min(temp_accuracy, 7.0))
    if score_info.ruleset_id % 4 == 3:
        for mod in score_info.mods:
            if mod.acronym.endswith("K") and mod.acronym[:-1].isdigit():
                mapinfo.cs = int(mod.acronym[:-1])
    return await render_score_template(score_info, info, mapinfo, grank, source, original=original)


async def _score_map_assets(score: UnifiedScore, beatmap: Beatmap, source: str):
    checksum = beatmap.checksum or getattr(score.beatmap, "checksum", None)

    def calculate(path: Path):
        osu_path = str(path.absolute())
        pp_info = cal_pp(score, osu_path, source, True)
        analysis = score_analysis(path.absolute(), score, beatmap, source, pp_info)
        ln_ratio = None
        if score.ruleset_id % 4 == 3:
            ln_ratio = _mania_ln_ratio(
                osu_path, without_relax_mods(score).mods, beatmap, getattr(pp_info, "map_attributes", None)
            )
        return pp_info, ln_ratio, analysis

    async with prefetch_background(beatmap.id, beatmap.beatmapset_id) as prefetch:
        path = await ensure_osu_file(beatmap.beatmapset_id, beatmap.id, checksum)
        return await gather_or_cancel(
            asyncio.to_thread(calculate, path), _cover_data_uri(beatmap.id, beatmap.beatmapset_id, prefetch)
        )


def _format_stat(value) -> str:
    return f"{int(value or 0):,}"


def _image_data_uri(
    image: Image.Image,
    image_format: str = "PNG",
    max_size: tuple[int, int] | None = None,
) -> str:
    output = BytesIO()
    frame = image.convert("RGBA" if image_format == "PNG" else "RGB")
    if max_size:
        frame.thumbnail(max_size, Image.Resampling.LANCZOS)
    # 不开 optimize：多轮压缩每次出图要多花几百毫秒，体积差距对内嵌 data uri 不值得
    save_options = {"quality": 85} if image_format == "JPEG" else {}
    try:
        frame.save(output, image_format, **save_options)
        return f"data:image/{image_format.lower()};base64,{base64.b64encode(output.getvalue()).decode()}"
    finally:
        frame.close()


@lru_cache(maxsize=128)
def _png_file_data_uri(path: Path) -> str:
    """Embed tiny bundled assets so native SVG rendering needs no file I/O."""
    return f"data:image/png;base64,{base64.b64encode(path.read_bytes()).decode()}"


async def _cover_data_uri(map_id: int, set_id: int, prefetch=None) -> str:
    try:
        cover = await card_background(
            map_id, set_id, f"https://assets.ppy.sh/beatmaps/{set_id}/covers/cover@2x.jpg", prefetch, keep_original=True
        )
        if isinstance(cover, str):
            return cover
        try:
            return await asyncio.to_thread(_image_data_uri, cover, "JPEG", (1600, 1000))
        finally:
            cover.close()
    except Exception:
        return _image_data_uri(Image.new("RGB", (640, 360), (9, 18, 29)), "JPEG", (720, 450))


@lru_cache(maxsize=1)
def _portrait_placeholder() -> str:
    with Image.new("RGB", (96, 96), "#39353b") as image:
        draw = ImageDraw.Draw(image)
        draw.ellipse((32, 18, 64, 50), fill="#b4adb8")
        draw.ellipse((15, 56, 81, 116), fill="#b4adb8")
        return _image_data_uri(image)


async def _player_avatar_data_uri(info: UnifiedUser, source: str) -> str:
    try:
        with await asyncio.wait_for(open_user_icon(info, source), timeout=4) as player_image:
            return _image_data_uri(player_image, max_size=(128, 128))
    except Exception:
        return _portrait_placeholder()


async def _owner_avatar_data(owner_id: int) -> str:
    owner_path = user_cache_path / str(owner_id)
    owner_path.mkdir(parents=True, exist_ok=True)
    avatar_path = owner_path / "mapper_avatar.png"
    map_avatar = avatar_path.with_suffix(".jpg")
    if not avatar_path.exists() and map_avatar.exists():
        avatar_path = map_avatar
    try:
        if not avatar_path.exists():
            avatar_bytes = await asyncio.wait_for(get_projectimg(f"https://a.ppy.sh/{owner_id}"), timeout=4)
            with Image.open(avatar_bytes) as avatar:
                avatar.convert("RGBA").save(avatar_path, "PNG")
        with Image.open(avatar_path) as avatar:
            return _image_data_uri(avatar, max_size=(64, 64))
    except Exception:
        return _portrait_placeholder()


async def _team_icon_data(info: UnifiedUser) -> str | None:
    if not info.team or not info.team.flag_url:
        return None
    icon_path = team_cache_path / f"{info.team.id}.png"
    try:
        if not icon_path.exists():
            icon_bytes = await asyncio.wait_for(get_projectimg(info.team.flag_url), timeout=4)
            with Image.open(icon_bytes) as icon:
                icon.convert("RGBA").save(icon_path, "PNG")
        with Image.open(icon_path) as icon:
            return _image_data_uri(icon, max_size=(128, 64))
    except Exception:
        return None


def _portrait_task(key: tuple[str, int], loader: Callable, *args) -> asyncio.Task[str | None]:
    """Share pending downloads even after a card stops waiting for its portraits."""
    if key not in _portrait_tasks:
        task = asyncio.create_task(loader(*args))
        _portrait_tasks[key] = task

        def finished(done):
            _portrait_tasks.pop(key, None)
            if not done.cancelled():
                done.exception()  # A late failure may have no remaining waiter.

        task.add_done_callback(finished)
    return _portrait_tasks[key]


async def _score_assets(score, info, beatmap, source, owner_pairs):
    loop = asyncio.get_running_loop()
    deadline = loop.time() + _PORTRAIT_WAIT
    player = _portrait_task((f"player:{source}", info.id), _player_avatar_data_uri, info, source)
    owners = [_portrait_task(("mapper", uid), _owner_avatar_data, uid) for uid, _ in owner_pairs]
    team = _portrait_task(("team", info.team.id), _team_icon_data, info) if info.team and info.team.flag_url else None

    # The map is mandatory. Use portraits that finish during its preparation even
    # if it takes longer than the budget, without adding another full wait.
    assets = await _score_map_assets(score, beatmap, source)
    portraits = [player, *owners]
    if team is not None:
        portraits.append(team)
    done, _ = await asyncio.wait(portraits, timeout=max(0, deadline - loop.time()))

    def ready(task):
        if task in done and not task.cancelled() and task.exception() is None:
            return task.result()
        return None

    return (
        assets,
        ready(player) or _portrait_placeholder(),
        ready(team),
        [ready(task) or _portrait_placeholder() for task in owners],
    )


async def render_score_template(
    score_info: UnifiedScore,
    info: UnifiedUser,
    mapinfo: Beatmap,
    grank,
    source: str,
    *,
    original: Beatmap | None = None,
) -> BytesIO:
    original = original or mapinfo
    server = get_server(source)
    (user_cache_path / str(info.id)).mkdir(parents=True, exist_ok=True)
    mode = score_info.ruleset_id % 4
    mode_names = ["标准模式", "太鼓模式", "接水果模式", "键盘模式"]
    mode_codes = ["STD", "TAIKO", "CTB", "MANIA"]
    stats = score_info.statistics

    if mode == 0:
        judgements = [
            ("300", stats.great),
            ("100", stats.ok),
            ("50", stats.meh),
            ("MISS", stats.miss),
        ]
        judge_cols = 2
        ratio = None
    elif mode == 1:
        judgements = [("良", stats.great), ("可", stats.ok), ("不可", stats.miss)]
        judge_cols = 3
        ratio = None
    elif mode == 2:
        judgements = [
            ("水果", stats.great),
            ("大果", stats.large_tick_hit),
            ("小果粒", stats.small_tick_hit),
            ("小果粒漏", stats.small_tick_miss),
            ("MISS", stats.miss),
        ]
        judge_cols = 2
        ratio = None
    else:
        judgements = [
            ("MAX", stats.perfect),
            ("300", stats.great),
            ("200", stats.good),
            ("100", stats.ok),
            ("50", stats.meh),
            ("MISS", stats.miss),
        ]
        judge_cols = 3
        ratio = f"{stats.perfect / stats.great:.1f} : 1" if stats.great else "∞ : 1"

    owners = list(mapinfo.owners or [])
    if not owners:
        owners = [
            {
                "id": mapinfo.beatmapset.user_id,
                "username": mapinfo.beatmapset.creator,
            }
        ]
    owner_pairs = []
    for owner in owners[:20]:
        owner_id = owner.id if hasattr(owner, "id") else owner["id"]
        username = owner.username if hasattr(owner, "username") else owner["username"]
        owner_pairs.append((owner_id, username))
    map_assets, player_avatar, team_icon, owner_avatars = await _score_assets(
        score_info, info, mapinfo, source, owner_pairs
    )
    (pp_info, ln_ratio, analysis), cover = map_assets
    # Keep recorded PP when available, but use the modded difficulty from the calculator.
    display_pp = score_info.pp if score_info.pp is not None else pp_info.pp
    api_stars = score_info.beatmap.stars if score_info.beatmap else None
    display_stars = pp_info.stars or api_stars or mapinfo.difficulty_rating or 0
    owner_data = [
        {"id": owner_id, "username": username, "avatar": avatar}
        for (owner_id, username), avatar in zip(owner_pairs, owner_avatars)
    ]

    mod_data = [{"name": mod.acronym, "speed_change": get_speed_change_label(mod)} for mod in score_info.mods]

    attributes = getattr(pp_info, "map_attributes", None)
    if attributes:
        total_objects = attributes.n_objects
        circles = attributes.n_circles
        sliders = attributes.n_holds if mode == 3 else attributes.n_sliders
    elif getattr(original, "mode_int", mode) == mode:
        circles, sliders = mapinfo.count_circles, mapinfo.count_sliders
        total_objects = circles + sliders + mapinfo.count_spinners
    else:
        # The source map's object counts are not a fallback for a different ruleset.
        circles = sliders = total_objects = None
    maximum = score_info.maximum_statistics or {}
    max_combo = pp_info.max_combo
    if (
        mode == 3
        and maximum.get("perfect")
        and (score_info.passed or (total_objects and maximum["perfect"] >= total_objects))
    ):
        max_combo = maximum["perfect"] + (maximum.get("legacy_combo_increase") or 0)
    combo = f"{score_info.max_combo:,} / {max_combo:,}x" if max_combo else f"{score_info.max_combo:,}x"
    judgement_total = sum(int(value or 0) for _, value in judgements)
    miss_count = int(stats.miss or 0)
    combo_completion = score_info.max_combo / max_combo * 100 if max_combo else None
    combo_is_full = bool(score_info.passed and max_combo and score_info.max_combo >= max_combo)
    team = info.team.model_dump() if info.team else None
    if team is not None:
        team["icon"] = team_icon
    profile_third_label = "成绩排名" if grank else "玩家等级"
    profile_third_value = (
        f"#{grank}"
        if grank
        else f"Lv.{info.statistics.level.current}"
        if info.statistics and info.statistics.level
        else "—"
    )
    rate = clock_rate(score_info.mods)
    bpm = mapinfo.bpm or (attributes.bpm * rate if attributes else None)
    active_length = getattr(original, "hit_length", None)
    original_stars = (
        original.difficulty_rating if score_info.mods and getattr(original, "mode_int", mode) == mode else None
    )
    data = {
        **analysis,
        "ss_ratio": display_pp / analysis["ss_pp"] if analysis.get("ss_pp", 0) > 0 else None,
        "dimensions": dimensions(original, mapinfo, mode, attributes, rate),
        "original_stars": original_stars,
        "hit_length": calc_songlen(active_length / rate) if active_length else None,
        "passes": getattr(mapinfo, "passcount", None),
        "plays": getattr(mapinfo, "playcount", None),
        "favourites": getattr(mapinfo.beatmapset, "favourite_count", None),
        "title_unicode": getattr(mapinfo.beatmapset, "title_unicode", None),
        "circles": circles,
        "sliders": sliders,
        "player_pp": info.statistics.pp if info.statistics else None,
        "player_acc": info.statistics.hit_accuracy if info.statistics else None,
        "extra_judgements": extra_judgements(score_info),
        "passed": score_info.passed,
        "mode_name": mode_names[mode],
        "mode_code": mode_codes[mode],
        "eyebrow": "COLLABORATIVE BEATMAP" if len(owner_data) > 1 else "BEATMAP PERFORMANCE",
        "ended_at": score_info.ended_at.strftime("%Y.%m.%d  %H:%M:%S  UTC+8"),
        "status": mapinfo.status.upper(),
        "title": mapinfo.beatmapset.title,
        "title_class": (
            "title-short"
            if len(mapinfo.beatmapset.title) <= 14
            else "title-medium"
            if len(mapinfo.beatmapset.title) <= 28
            else "title-long"
        ),
        "artist": mapinfo.beatmapset.artist,
        "version": mapinfo.version,
        "cover": cover,
        "bpm": f"{bpm:g}" if bpm is not None else "--",
        "length": calc_songlen(mapinfo.total_length),
        "objects": f"{total_objects:,}" if total_objects is not None else None,
        "map_id": mapinfo.id,
        "set_id": mapinfo.beatmapset_id,
        "avatar": player_avatar,
        "username": info.username,
        "support_level": max(0, min(5, int(info.support_level or 0))),
        "user_id": info.id,
        "country": info.country_code,
        "country_rank": info.statistics.country_rank if info.statistics else None,
        "global_rank": info.statistics.global_rank if info.statistics else None,
        "global_rank_percent": info.statistics.global_rank_percent if info.statistics else None,
        "team": team,
        "owners": owner_data,
        "mods": mod_data,
        "score": f"{(score_info.legacy_total_score or score_info.total_score):,}",
        "score_version": score_info.score_version if server.supports(ServerFeature.SCORE_VERSION) else None,
        "pp": f"{display_pp:,.2f}",
        "accuracy": f"{score_info.accuracy:.4f}" if mode == 3 else f"{score_info.accuracy:.2f}",
        "combo": combo,
        "combo_is_full": combo_is_full,
        "stars": f"{display_stars:.2f}",
        "rank": score_info.rank,
        "score_rank": grank,
        "profile_third_label": profile_third_label,
        "profile_third_value": profile_third_value,
        "judgement_total": f"{judgement_total:,}",
        "miss_rate": f"{miss_count / judgement_total * 100:.2f}%" if judgement_total else "0.00%",
        "combo_completion": f"{combo_completion:.1f}%" if combo_completion is not None else None,
        "ratio": ratio,
        "ln_ratio": ln_ratio,
        "judge_cols": judge_cols,
        "judgements": [
            {"label": label, "value": int(value or 0), "display": _format_stat(value)} for label, value in judgements
        ],
    }

    return await render_score_svg(data)


def cal_legacy_acc(statistics: NewStatistics) -> float | None:
    great = statistics.great or 0
    good = statistics.good or 0
    ok = statistics.ok or 0
    meh = statistics.meh or 0
    perfect = statistics.perfect or 0
    miss = statistics.miss or 0
    num = great + good + ok + meh + perfect + miss
    if num == 0:
        return None
    return (perfect * 300 + great * 300 + good * 200 + ok * 100 + meh * 50) / (num * 300) * 100


def cal_legacy_rank(score_info: UnifiedScore, is_hidden: bool):
    if not score_info.passed:
        return "F"
    great = score_info.statistics.great or 0
    miss = score_info.statistics.miss or 0
    meh = score_info.statistics.meh or 0
    ok = score_info.statistics.ok or 0

    if score_info.ruleset_id in {0, 4, 8}:
        max_combo = great + ok + meh + miss
    elif score_info.ruleset_id in {1, 5}:
        max_combo = great + ok + miss
    else:
        max_combo = score_info.max_combo

    max_combo_90 = max_combo * 0.9
    max_combo_80 = max_combo * 0.8
    max_combo_70 = max_combo * 0.7
    max_combo_60 = max_combo * 0.6
    max_combo_1_percent = max_combo * 0.01

    if score_info.accuracy >= 100:
        return "XH" if is_hidden else "X"

    if score_info.ruleset_id == 3:
        if score_info.accuracy >= 95:
            return "SH" if is_hidden else "S"
        elif score_info.accuracy >= 90:
            return "A"
        elif score_info.accuracy >= 80:
            return "B"
        elif score_info.accuracy >= 70:
            return "C"
        else:
            return "D"

    elif score_info.ruleset_id in {2, 6}:
        if score_info.accuracy >= 98:
            return "SH" if is_hidden else "S"
        elif score_info.accuracy >= 94:
            return "A"
        elif score_info.accuracy >= 90:
            return "B"
        elif score_info.accuracy >= 85:
            return "C"
        else:
            return "D"

    elif score_info.ruleset_id in {1, 5}:
        if great >= max_combo_90 and miss == 0:
            return "SH" if is_hidden else "S"
        elif (great >= max_combo_80 and miss == 0) or great >= max_combo_90:
            return "A"
        elif (great >= max_combo_70 and miss == 0) or great >= max_combo_80:
            return "B"
        elif great >= max_combo_60:
            return "C"
        else:
            return "D"

    elif score_info.ruleset_id in {0, 4, 8}:
        if great >= max_combo_90 and meh <= max_combo_1_percent and miss == 0:
            return "SH" if is_hidden else "S"
        elif (great >= max_combo_80 and miss == 0) or great >= max_combo_90:
            return "A"
        elif (great >= max_combo_70 and miss == 0) or great >= max_combo_80:
            return "B"
        elif great >= max_combo_60:
            return "C"
        else:
            return "D"

    else:
        return "N/A"


def cal_score_info(is_lazer: bool, score_info: UnifiedScore, source: str = "osu") -> UnifiedScore:
    score_version = getattr(score_info, "score_version", None)
    is_stable_score = score_version == "stable" or (score_version is None and not is_lazer)
    uses_legacy_rules = get_server(source).supports(ServerFeature.LEGACY_SCORE_RULES)
    if score_info.ruleset_id == 3 and is_stable_score and uses_legacy_rules:
        legacy_accuracy = cal_legacy_acc(score_info.statistics)
        if legacy_accuracy is not None:
            score_info.accuracy = legacy_accuracy
    if is_stable_score and uses_legacy_rules:
        is_hidden = any(i in score_info.mods for i in (Mod(acronym="HD"), Mod(acronym="FL"), Mod(acronym="FI")))
        score_info.rank = cal_legacy_rank(score_info, is_hidden)
    return score_info
