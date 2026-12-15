"""
成绩图（draw_score /bp1）渲染耗时 profile。

用法：
    uv run --dev python -m pytest tests/profile_render.py -q -s

单独运行 test_profile_commands 可从模拟群消息计时到 OneBot 发送接口。
需要真实 osu! API 凭据，绑定和发送端使用本地模拟，不会发出消息。
设置 OSU_PROFILE_ROUNDS=40 可轮流测 5 条命令，单独统计预热后每条命令的 P50、P95 和最慢请求。
加上 OSU_PROFILE_COLD=1 时每次请求隔离素材、谱面、资料和渲染缓存，保留进程及 HTTP 连接。

对同一用户同一模式连跑 3 次：
  hot#1  热缓存第 1 次（含原生渲染器首次加载开销）
  hot#2  热缓存第 2 次（稳定态）
  cold   冷缓存（map/user/team 缓存目录重定向到临时目录，全部重新下载）

每个阶段输出累计秒数与占总耗时的比例。
注意：部分 API 调用是并发执行的（get_user_info_data 与 get_user_scores 等），
各阶段秒数是「墙钟累计」，加总可能超过总耗时，百分比仅供量级参考。
"""

import functools
import time
from collections import defaultdict

import pytest
from nonebug import App

UID, MODE = 7562902, "osu"

_timings = defaultdict(float)
_counts = defaultdict(int)


def _reset():
    _timings.clear()
    _counts.clear()


def _rec(name, dt):
    _timings[name] += dt
    _counts[name] += 1


def _wrap_async(fn, name):
    @functools.wraps(fn)
    async def wrapper(*a, **kw):
        t = time.perf_counter()
        try:
            return await fn(*a, **kw)
        finally:
            _rec(name, time.perf_counter() - t)

    return wrapper


def _wrap_sync(fn, name):
    @functools.wraps(fn)
    def wrapper(*a, **kw):
        t = time.perf_counter()
        try:
            return fn(*a, **kw)
        finally:
            _rec(name, time.perf_counter() - t)

    return wrapper


def _install_instrumentation(monkeypatch):
    import nonebot_plugin_osubot.draw.score as score_mod
    from osu_tools import OsuCalculator

    for name in (
        "get_user_scores",
        "get_map_scores",
        "get_user_info_data",
        "osu_api",
        "ensure_osu_file",
        "card_background",
        "open_user_icon",
        "get_projectimg",
        "_owner_avatar_data",
        "_team_icon_data",
        "_cover_data_uri",
        "_player_avatar_data_uri",
        "render_score_svg",
        "draw_score_pic",
        "render_score_template",
    ):
        monkeypatch.setattr(score_mod, name, _wrap_async(getattr(score_mod, name), name))

    for name in ("cal_pp", "cal_score_info"):
        monkeypatch.setattr(score_mod, name, _wrap_sync(getattr(score_mod, name), name))

    monkeypatch.setattr(OsuCalculator, "calculate", _wrap_sync(OsuCalculator.calculate, "OsuCalculator.calculate"))

    return score_mod


_GROUPS = [
    ("网络 API", ["get_user_scores", "get_user_info_data", "osu_api", "ensure_osu_file"]),
    ("资源下载/读取", ["get_projectimg", "card_background", "open_user_icon", "_owner_avatar_data", "_team_icon_data"]),
    ("PP 计算", ["cal_pp", "OsuCalculator.calculate"]),
    ("原生 SVG 出图", ["render_score_svg"]),
    ("骨架", ["draw_score_pic", "render_score_template", "cal_score_info"]),
]


def _report(label, wall):
    print(f"\n{'=' * 60}\n[{label}] 总耗时 {wall:.2f}s\n{'-' * 60}")
    accounted_groups = 0.0
    for group, names in _GROUPS:
        total = sum(_timings[n] for n in names)
        if total <= 0:
            continue
        accounted_groups += total
        print(f"  {group:<12} {total:7.2f}s  ({total / wall * 100:5.1f}%)")
        for n in names:
            if _timings[n] > 0:
                print(f"      {n:<32} {_timings[n]:7.2f}s  x{_counts[n]}")
    other = wall - sum(
        _timings[n]
        for group, names in _GROUPS
        for n in names
        if group not in {"骨架", "网络 API"}  # 骨架互相嵌套、API 互相并发，不计入
    )
    print(f"  {'其他(残差)':<12} {other:7.2f}s  ({other / wall * 100:5.1f}%)")


@pytest.mark.asyncio
async def test_profile_draw_score(app: App, monkeypatch, tmp_path):
    score_mod = _install_instrumentation(monkeypatch)

    async def run_once():
        t = time.perf_counter()
        await score_mod.draw_score(
            project="bp",
            uid=UID,
            is_lazer=True,
            mode=MODE,
            mods=[],
            search_condition=[],
            source="osu",
            best=1,
        )
        return time.perf_counter() - t

    wall = await run_once()
    _report("hot#1 热缓存第1次", wall)

    _reset()
    wall = await run_once()
    _report("hot#2 热缓存第2次", wall)

    _reset()
    import nonebot_plugin_osubot.file as file_mod
    import nonebot_plugin_osubot.draw.utils as utils_mod
    import nonebot_plugin_osubot.info.bg as bg_mod

    for mod in (file_mod, score_mod, utils_mod, bg_mod):
        monkeypatch.setattr(mod, "map_path", tmp_path / "map", raising=False)
        monkeypatch.setattr(mod, "user_cache_path", tmp_path / "user", raising=False)
        monkeypatch.setattr(mod, "team_cache_path", tmp_path / "team", raising=False)
    wall = await run_once()
    _report("cold 冷缓存(全部重新下载)", wall)


@pytest.mark.asyncio
async def test_profile_bmap(app: App, monkeypatch):
    import nonebot_plugin_osubot.api as api_mod
    import nonebot_plugin_osubot.draw.bmap as bmap_mod
    import nonebot_plugin_osubot.draw.map_render as map_render_mod

    local_timings = defaultdict(float)
    local_counts = defaultdict(int)

    def wrap_async(module, name):
        original = getattr(module, name)

        @functools.wraps(original)
        async def wrapper(*args, **kwargs):
            started = time.perf_counter()
            try:
                return await original(*args, **kwargs)
            finally:
                local_timings[name] += time.perf_counter() - started
                local_counts[name] += 1

        monkeypatch.setattr(module, name, wrapper)

    for module, name in (
        (api_mod, "_fetch_beatmapset"),
        (bmap_mod, "get_beatmapsets_info"),
        (bmap_mod, "_avatar_data_uri"),
        (bmap_mod, "beatmap_background_data_uri"),
        (bmap_mod, "render_map_template"),
        (map_render_mod, "get_bg"),
    ):
        wrap_async(module, name)

    async def run_once(label):
        local_timings.clear()
        local_counts.clear()
        started = time.perf_counter()
        await bmap_mod.draw_bmap_info(691220)
        wall = time.perf_counter() - started
        print(f"\n[bmap {label}] {wall:.3f}s")
        for name, elapsed in sorted(local_timings.items(), key=lambda item: item[1], reverse=True):
            print(f"  {name:<32} {elapsed:.3f}s x{local_counts[name]}")

    await run_once("cold-process")
    await run_once("hot")


@pytest.mark.asyncio
async def test_profile_map(app: App, monkeypatch):
    import nonebot_plugin_osubot.draw.map as map_mod
    import nonebot_plugin_osubot.draw.svg_render as svg_render_mod

    local_timings = defaultdict(float)
    local_counts = defaultdict(int)

    def wrap_async(name):
        original = getattr(map_mod, name)

        @functools.wraps(original)
        async def wrapper(*args, **kwargs):
            started = time.perf_counter()
            try:
                return await original(*args, **kwargs)
            finally:
                local_timings[name] += time.perf_counter() - started
                local_counts[name] += 1

        monkeypatch.setattr(map_mod, name, wrapper)

    def wrap_sync(name):
        original = getattr(map_mod, name)

        @functools.wraps(original)
        def wrapper(*args, **kwargs):
            started = time.perf_counter()
            try:
                return original(*args, **kwargs)
            finally:
                local_timings[name] += time.perf_counter() - started
                local_counts[name] += 1

        monkeypatch.setattr(map_mod, name, wrapper)

    for name in (
        "osu_api",
        "ensure_osu_file",
        "beatmap_background_data_uri",
        "cached_avatar_data_uri",
        "render_map_svg",
    ):
        wrap_async(name)
    for name in ("_ruleset_map", "_performance_payload", "with_mods"):
        wrap_sync(name)

    original_svg_to_bytes = svg_render_mod.svg_to_bytes

    @functools.wraps(original_svg_to_bytes)
    def profiled_svg_to_bytes(*args, **kwargs):
        started = time.perf_counter()
        try:
            return original_svg_to_bytes(*args, **kwargs)
        finally:
            local_timings["svg_to_bytes"] += time.perf_counter() - started
            local_counts["svg_to_bytes"] += 1

    monkeypatch.setattr(svg_render_mod, "svg_to_bytes", profiled_svg_to_bytes)

    async def run_once(label):
        local_timings.clear()
        local_counts.clear()
        started = time.perf_counter()
        await map_mod.draw_map_info(1462799, ["HD", "DT"])
        wall = time.perf_counter() - started
        print(f"\n[map {label}] {wall:.3f}s")
        for name, elapsed in sorted(local_timings.items(), key=lambda item: item[1], reverse=True):
            print(f"  {name:<32} {elapsed:.3f}s x{local_counts[name]}")

    await run_once("cold-process")
    await run_once("hot")


def _cold_card_cache(patch, directory):
    """Give one query fresh content caches while keeping the bot running."""
    from pathlib import Path
    from nonebot_plugin_osubot import api, file, pp
    from nonebot_plugin_osubot.draw import bp, card_theme, info, info_svg, map_render, score, svg_render, utils
    from nonebot_plugin_osubot.info import bg

    for name in ("map_path", "user_cache_path", "team_cache_path", "badge_cache_path"):
        path = Path(directory) / name
        path.mkdir()
        for module in (file, bg, score, bp, info, map_render, utils):
            if hasattr(module, name):
                patch.setattr(module, name, path)
    for name in ("_score_profiles", "map_cache", "beatmapset_cache"):
        patch.setattr(api, name, {})
    patch.setattr(svg_render, "_geometry_cache", {})
    for func in (
        pp._cal_stars_cached,
        card_theme._ambient,
        card_theme.stage_jpeg,
        info_svg._profile_cover,
        svg_render._fitted_background_jpeg,
    ):
        func.cache_clear()


@pytest.mark.asyncio
async def test_profile_commands(app: App, monkeypatch):
    """Profile real matcher, API, drawing and OneBot image export without contacting a chat."""
    import asyncio
    import json
    import os
    from math import ceil
    from tempfile import TemporaryDirectory
    from statistics import median

    import nonebot
    from nonebot.adapters.onebot.v11 import Adapter, Bot, Message
    from fake import fake_group_message_event_v11
    from utils import make_mock_session, make_mock_user, patch_session
    from nonebot_plugin_osubot.matcher.bp import bp, pfm
    from nonebot_plugin_osubot.matcher.info import info
    from nonebot_plugin_osubot.matcher.map import osu_map
    from nonebot_plugin_osubot.matcher.score import score

    import nonebot_plugin_osubot.draw.info as info_mod
    import nonebot_plugin_osubot.draw.bp as bp_mod
    import nonebot_plugin_osubot.draw.map as map_mod

    _install_instrumentation(monkeypatch)
    render_info = info_mod.render_info_svg
    assets = {}

    async def count_assets(data):
        for name, field in (("badges", "image_data"), ("best_plays", "cover_data")):
            rows = data.get(name) or []
            assets[name] = f"{sum(bool(row.get(field)) for row in rows)}/{len(rows)}"
        return await render_info(data)

    render_list = bp_mod.render_bp_svg

    async def count_list_assets(data):
        rows = data["plays"]
        assets["best_plays"] = f"{sum(bool(row.get('cover_data')) for row in rows)}/{len(rows)}"
        assets["banner"] = int(bool(data["user"].get("banner")))
        return await render_list(data)

    monkeypatch.setattr(bp_mod, "render_bp_svg", count_list_assets)
    monkeypatch.setattr(info_mod, "render_info_svg", count_assets)
    for module, names in (
        (
            info_mod,
            (
                "get_user_info_data",
                "get_user_scores",
                "_profile_background",
                "make_badge_cache_file",
                "ensure_osu_file",
                "get_pfm_img",
                "render_info_svg",
                "save_user_info_snapshot",
            ),
        ),
        (bp_mod, ("get_user_info_data", "get_user_scores", "get_pfm_img", "ensure_osu_file", "render_bp_svg")),
        (map_mod, ("get_beatmapsets_info", "beatmap_background_data_uri", "cached_avatar_data_uri", "render_map_svg")),
    ):
        for name in names:
            monkeypatch.setattr(module, name, _wrap_async(getattr(module, name), name))
    session = make_mock_session()
    session.scalar.return_value = make_mock_user(osu_id=UID, lazer_mode=True)
    adapter = nonebot.get_adapter(Adapter)

    async def measure(matcher, command, label):
        event = fake_group_message_event_v11(message=Message(command))
        sent = []

        async def capture(event, message, **kwargs):
            image = next((segment for segment in message if segment.type == "image"), None)
            assert image is not None, f"{command} did not produce an image"
            size = len(json.dumps(image.data))
            sent.append((time.perf_counter(), size))
            return {"message_id": 1}

        _reset()
        assets.clear()
        async with app.test_matcher(matcher) as ctx:
            bot = ctx.create_bot(base=Bot, adapter=adapter)
            monkeypatch.setattr(bot, "send", capture)
            ctx.receive_event(bot, event)
            ctx.should_finished()
            started = time.perf_counter()

        assert len(sent) == 1
        finished, size = sent[0]
        elapsed = finished - started
        detail = ""
        if matcher in (bp, score):
            scores_time = _timings["get_user_scores"] + _timings["get_map_scores"]
            detail = (
                f" user={_timings['get_user_info_data']:.3f} scores={scores_time:.3f}"
                f" map={_timings['osu_api']:.3f} file={_timings['ensure_osu_file']:.3f}"
                f" pp={_timings['cal_pp']:.3f} bg={_timings['card_background']:.3f}"
                f" svg={_timings['render_score_svg']:.3f}"
            )
        else:
            detail = "".join(f" {k}={v:.3f}x{_counts[k]}" for k, v in _timings.items())
        if matcher in (info, pfm):
            detail += "".join(f" {k}={v}" for k, v in assets.items())
        print(f"OSU_PERF {command} {label} total={elapsed:.3f}s bytes={size}{detail}", flush=True)
        return elapsed

    with patch_session("nonebot_plugin_osubot.matcher.utils", session):
        rounds = int(os.getenv("OSU_PROFILE_ROUNDS", "0"))
        if rounds:
            if rounds < 20:
                raise ValueError("P95 requires at least 20 rounds per command")
            commands = ((bp, "/bp 1"), (score, "/s"), (osu_map, "/map"), (info, "/info"), (pfm, "/pfm 1-5"))
            cold = os.getenv("OSU_PROFILE_COLD") == "1"
            timings = {command: [] for _, command in commands}
            if not cold:
                for matcher, command in commands:
                    await measure(matcher, command, "first")
            failures = 0
            for index in range(rounds):
                for matcher, command in commands:
                    label = f"sample{index + 1}"
                    if cold:
                        with TemporaryDirectory() as directory, monkeypatch.context() as patch:
                            _cold_card_cache(patch, directory)
                            start = time.perf_counter()
                            try:
                                elapsed = await asyncio.wait_for(measure(matcher, command, label), timeout=25)
                            except (Exception, pytest.fail.Exception) as error:
                                print(
                                    f"OSU_PERF {command} {label} failed={type(error).__name__}"
                                    f" elapsed={time.perf_counter() - start:.3f}s",
                                    flush=True,
                                )
                                failures += 1
                                continue
                    else:
                        elapsed = await measure(matcher, command, label)
                    timings[command].append(elapsed)
            timings["all"] = [elapsed for samples in timings.values() for elapsed in samples]
            for command, values in timings.items():
                if not values:
                    continue
                p95 = sorted(values)[ceil(0.95 * len(values)) - 1]
                print(
                    f"OSU_PERF {command} n={len(values)} p50={median(values):.3f}s"
                    f" p95={p95:.3f}s max={max(values):.3f}s"
                )
            assert not failures, f"{failures} command failures"
            return
        await measure(bp, "/bp 1", "first")
        for matcher, command in ((bp, "/bp 1"), (score, "/s")):
            samples = [await measure(matcher, command, f"warm{i}") for i in range(1, 4)]
            print(f"OSU_PERF {command} median={median(samples):.3f}s")
        for matcher, command in ((osu_map, "/map"), (info, "/info"), (pfm, "/pfm 1-5")):
            await measure(matcher, command, "first")
            await measure(matcher, command, "repeat")
            if matcher is info:
                await measure(matcher, command, "warm")
