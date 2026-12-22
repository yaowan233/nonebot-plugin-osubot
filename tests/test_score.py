"""Tests for /score command matcher."""

import base64
import pytest
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
from nonebot.adapters.onebot.v11 import Adapter as OnebotV11Adapter, Bot, Message, MessageSegment
from nonebug import App

from fake import fake_group_message_event_v11
from utils import make_mock_session, make_mock_user, patch_session

UTILS_MODULE = "nonebot_plugin_osubot.matcher.utils"
SCORE_MODULE = "nonebot_plugin_osubot.matcher.score"

FAKE_IMG = b"FAKE_IMAGE"
FAKE_IMG_B64 = base64.b64encode(FAKE_IMG).decode()


@pytest.mark.asyncio
async def test_draw_score_can_return_selected_beatmap_context():
    """The drawing layer exposes the exact score selected after filtering/indexing."""
    from nonebot_plugin_osubot.draw.score import draw_score

    score = SimpleNamespace(beatmap=SimpleNamespace(id=24680, set_id=13579))
    user = SimpleNamespace(id=114514)
    module = "nonebot_plugin_osubot.draw.score"

    with (
        patch(f"{module}.get_user_scores", new=AsyncMock(return_value=[score])),
        patch(f"{module}.get_user_info_data", new=AsyncMock(return_value=user)),
        patch(f"{module}.osu_api", new=AsyncMock(return_value={})),
        patch(f"{module}.cal_score_info", side_effect=lambda _, value, __: value),
        patch(f"{module}.draw_score_pic", new=AsyncMock(return_value=BytesIO(FAKE_IMG))),
    ):
        image, map_id, set_id = await draw_score("recent", 114514, False, "osu", [], [], return_context=True)

    assert image.getvalue() == FAKE_IMG
    assert map_id == 24680
    assert set_id == 13579


@pytest.mark.asyncio
@pytest.mark.parametrize(("project", "pool_size"), [("bp", 200), ("recent", 100), ("pr", 100)])
async def test_draw_score_can_return_selected_score_and_fetch_enough_for_mod_filter(project, pool_size):
    from nonebot_plugin_osubot.draw.score import draw_score

    score = SimpleNamespace(
        beatmap=SimpleNamespace(id=24680, set_id=13579),
        mods=[SimpleNamespace(acronym="HD")],
    )
    user = SimpleNamespace(id=114514)
    module = "nonebot_plugin_osubot.draw.score"
    get_scores = AsyncMock(return_value=[SimpleNamespace(mods=[]), score])

    with (
        patch(f"{module}.get_user_scores", new=get_scores),
        patch(f"{module}.get_user_info_data", new=AsyncMock(return_value=user)),
        patch(f"{module}.osu_api", new=AsyncMock(return_value={})),
        patch(f"{module}.cal_score_info", side_effect=lambda _, value, __: value),
        patch(f"{module}.draw_score_pic", new=AsyncMock(return_value=BytesIO(FAKE_IMG))),
    ):
        image, selected_score = await draw_score(
            project,
            114514,
            True,
            "osu",
            ["HD"],
            [],
            best=1,
            return_score=True,
        )

    assert image.getvalue() == FAKE_IMG
    assert selected_score is score
    assert get_scores.call_args.kwargs["limit"] == pool_size
    assert get_scores.call_args.kwargs["include_failed"] == (project != "pr")


def test_map_score_conversion_keeps_pp_and_beatmap_metadata():
    from nonebot_plugin_osubot.draw.score import _map_score_to_unified
    from nonebot_plugin_osubot.schema.score import NewStatistics

    score = SimpleNamespace(
        beatmap=None,
        beatmapset=None,
        beatmap_id=114514,
        mods=[],
        ruleset_id=0,
        rank="A",
        accuracy=0.9876,
        total_score=1234567,
        ended_at="2026-08-07T00:00:00Z",
        max_combo=500,
        statistics=NewStatistics(great=1000, miss=1),
        legacy_total_score=1234567,
        legacy_score_id=None,
        passed=True,
        pp=321.45,
    )
    map_json = {
        "id": 114514,
        "beatmapset_id": 1919810,
        "version": "Insane",
        "total_length": 180,
        "mode_int": 0,
        "bpm": 200,
        "cs": 4,
        "accuracy": 8,
        "ar": 9,
        "drain": 6,
        "difficulty_rating": 5.67,
        "checksum": "0123456789abcdef0123456789abcdef",
        "user_id": 42,
        "convert": False,
        "beatmapset": {"artist": "artist", "title": "title", "creator": "mapper"},
    }

    converted = _map_score_to_unified(score, map_json)

    assert converted.pp == 321.45
    assert converted.beatmap.id == 114514
    assert converted.beatmap.set_id == 1919810
    assert converted.beatmap.version == "Insane"
    assert converted.beatmap.stars == 5.67
    assert converted.beatmap.checksum == "0123456789abcdef0123456789abcdef"
    assert converted.beatmap.artist == "artist"
    assert converted.beatmap.title == "title"
    assert converted.beatmap.creator == "mapper"


def test_mania_ln_ratio_uses_ruleset_hold_count(monkeypatch):
    from nonebot_plugin_osubot.draw import score as score_module

    calculator = SimpleNamespace(map_attributes=lambda path, mode, mods: SimpleNamespace(n_holds=75, n_objects=200))
    monkeypatch.setattr(score_module, "get_osu_calculator", lambda: calculator)
    fallback = SimpleNamespace(count_circles=80, count_sliders=20, count_spinners=0)

    assert score_module._mania_ln_ratio("map.osu", [], fallback) == "37.5%"


def test_cal_stars_uses_mod_settings_without_recalculating_pp(after_nonebot_init, tmp_path):
    from nonebot_plugin_osubot.pp import cal_stars
    from nonebot_plugin_osubot.schema.score import Mod, NewStatistics, UnifiedScore

    source = Path(__file__).parent / "fixtures" / "calculator-mania.osu"
    beatmap = tmp_path / "map.osu"
    beatmap.write_text(source.read_text(encoding="utf-8").replace("Mode: 3", "Mode: 0"), encoding="utf-8")
    base = {
        "ruleset_id": 0,
        "rank": "S",
        "accuracy": 99.0,
        "total_score": 1_000_000,
        "ended_at": "2026-01-01T00:00:00",
        "max_combo": 1000,
        "statistics": NewStatistics(great=1000),
        "passed": True,
        "pp": 123.45,
    }
    nomod = UnifiedScore(mods=[], **base)
    faster = UnifiedScore(mods=[Mod(acronym="DT", settings={"speed_change": 1.2})], **base)

    assert cal_stars(faster, str(beatmap)) > cal_stars(nomod, str(beatmap))
    assert faster.pp == 123.45


def _img_msg(event):
    return Message(
        [
            MessageSegment.reply(event.message_id),
            MessageSegment.image(file=f"base64://{FAKE_IMG_B64}"),
        ]
    )


def _text_msg(event, text):
    return Message(
        [
            MessageSegment.reply(event.message_id),
            MessageSegment.text(text),
        ]
    )


@pytest.mark.asyncio
async def test_score_not_bound(app: App):
    """/score 114514 ：用户未绑定，split_msg 注入 error，发送提示并 finish。"""
    try:
        from nonebot_plugin_osubot.matcher.score import score
    except ImportError:
        pytest.skip("nonebot_plugin_osubot not available")

    import nonebot

    session = make_mock_session()
    session.scalar.return_value = None  # 未绑定

    event = fake_group_message_event_v11(message=Message("/score 114514"))

    with patch_session(UTILS_MODULE, session):
        async with app.test_matcher(score) as ctx:
            adapter = nonebot.get_adapter(OnebotV11Adapter)
            bot = ctx.create_bot(base=Bot, adapter=adapter)
            ctx.receive_event(bot, event)
            ctx.should_call_send(
                event,
                _text_msg(event, "该账号尚未绑定，请输入 /bind 用户名 绑定账号"),
                result={"message_id": 1},
            )
            ctx.should_finished()


@pytest.mark.asyncio
async def test_score_no_target(app: App):
    """/score：没有参数或最近谱面时提示用户。"""
    try:
        from nonebot_plugin_osubot.matcher.score import score
    except ImportError:
        pytest.skip("nonebot_plugin_osubot not available")

    import nonebot

    session = make_mock_session()
    session.scalar.return_value = make_mock_user()

    event = fake_group_message_event_v11(message=Message("/score"))

    with patch_session(UTILS_MODULE, session):
        async with app.test_matcher(score) as ctx:
            adapter = nonebot.get_adapter(OnebotV11Adapter)
            bot = ctx.create_bot(base=Bot, adapter=adapter)
            ctx.receive_event(bot, event)
            ctx.should_call_send(
                event,
                _text_msg(event, "请输入谱面ID，或先查询一张谱面"),
                result={"message_id": 1},
            )
            ctx.should_finished()


@pytest.mark.asyncio
async def test_score_success(app: App):
    """/score 114514 ：成功查询，调用 get_score_data 并回复图片。"""
    try:
        from nonebot_plugin_osubot.matcher.score import score
    except ImportError:
        pytest.skip("nonebot_plugin_osubot not available")

    import nonebot

    session = make_mock_session()
    session.scalar.return_value = make_mock_user()

    event = fake_group_message_event_v11(message=Message("/score 114514"))

    with patch_session(UTILS_MODULE, session):
        with patch(f"{SCORE_MODULE}.get_score_data", new=AsyncMock(return_value=BytesIO(FAKE_IMG))):
            async with app.test_matcher(score) as ctx:
                adapter = nonebot.get_adapter(OnebotV11Adapter)
                bot = ctx.create_bot(base=Bot, adapter=adapter)
                ctx.receive_event(bot, event)
                ctx.should_call_send(event, _img_msg(event), result={"message_id": 1})
                ctx.should_finished()


@pytest.mark.asyncio
async def test_score_uses_last_map_when_target_is_omitted(app: App):
    from nonebot_plugin_osubot.matcher.score import score
    from nonebot_plugin_osubot.matcher.map_context import remember_map

    import nonebot

    session = make_mock_session()
    session.scalar.return_value = make_mock_user()
    event = fake_group_message_event_v11(message=Message("/sc"))
    remember_map(event, 114514)

    with patch_session(UTILS_MODULE, session):
        with patch(f"{SCORE_MODULE}.get_score_data", new=AsyncMock(return_value=BytesIO(FAKE_IMG))) as get_score:
            async with app.test_matcher(score) as ctx:
                adapter = nonebot.get_adapter(OnebotV11Adapter)
                bot = ctx.create_bot(base=Bot, adapter=adapter)
                ctx.receive_event(bot, event)
                ctx.should_call_send(event, _img_msg(event), result={"message_id": 1})
                ctx.should_finished()

    assert get_score.call_args.args[4] == "114514"


@pytest.mark.asyncio
async def test_score_network_error(app: App):
    """/score 114514 ：get_score_data 抛出 NetworkError，回复错误消息。"""
    try:
        from nonebot_plugin_osubot.matcher.score import score
        from nonebot_plugin_osubot.exceptions import NetworkError
    except ImportError:
        pytest.skip("nonebot_plugin_osubot not available")

    import nonebot

    session = make_mock_session()
    session.scalar.return_value = make_mock_user(osu_name="test_player", lazer_mode=False)

    event = fake_group_message_event_v11(message=Message("/score 114514"))

    with patch_session(UTILS_MODULE, session):
        with patch(f"{SCORE_MODULE}.get_score_data", new=AsyncMock(side_effect=NetworkError("连接超时"))):
            async with app.test_matcher(score) as ctx:
                adapter = nonebot.get_adapter(OnebotV11Adapter)
                bot = ctx.create_bot(base=Bot, adapter=adapter)
                ctx.receive_event(bot, event)
                ctx.should_call_send(
                    event,
                    _text_msg(event, "在查找用户：test_player osu模式 成绩时 连接超时"),
                    result={"message_id": 1},
                )
                ctx.should_finished()


@pytest.mark.asyncio
async def test_score_list_success(app: App):
    from nonebot_plugin_osubot.matcher.score import score_history

    import nonebot

    session = make_mock_session()
    session.scalar.return_value = make_mock_user()
    event = fake_group_message_event_v11(message=Message("/sl 114514 2-5"))

    with patch_session(UTILS_MODULE, session):
        with patch(f"{SCORE_MODULE}.draw_score_history", new=AsyncMock(return_value=BytesIO(FAKE_IMG))) as draw:
            async with app.test_matcher(score_history) as ctx:
                adapter = nonebot.get_adapter(OnebotV11Adapter)
                bot = ctx.create_bot(base=Bot, adapter=adapter)
                ctx.receive_event(bot, event)
                ctx.should_call_send(event, _img_msg(event), result={"message_id": 1})
                ctx.should_finished()

    assert draw.call_args.args[4] == "114514"
    assert draw.call_args.args[6] == "2-5"


@pytest.mark.asyncio
async def test_score_list_uses_last_map(app: App):
    from nonebot_plugin_osubot.matcher.score import score_history
    from nonebot_plugin_osubot.matcher.map_context import remember_map

    import nonebot

    session = make_mock_session()
    session.scalar.return_value = make_mock_user()
    event = fake_group_message_event_v11(message=Message("/sl"))
    remember_map(event, 1919810)

    with patch_session(UTILS_MODULE, session):
        with patch(f"{SCORE_MODULE}.draw_score_history", new=AsyncMock(return_value=BytesIO(FAKE_IMG))) as draw:
            async with app.test_matcher(score_history) as ctx:
                adapter = nonebot.get_adapter(OnebotV11Adapter)
                bot = ctx.create_bot(base=Bot, adapter=adapter)
                ctx.receive_event(bot, event)
                ctx.should_call_send(event, _img_msg(event), result={"message_id": 1})
                ctx.should_finished()

    assert draw.call_args.args[4] == "1919810"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("command", "expected"),
    [
        ("/s 123 acc≥98", [450]),
        ("/s +HD", [350]),
        ("/s 123 acc>=98 #1", [350]),
        ("/ss 123 #1 98a+", [350]),
        ("/ss 123 98a+ #2-2", [450]),
        ("/ss mod=HD acc>=98", [350, 450]),
    ],
)
async def test_map_search_filters_before_best_or_range(app: App, tmp_path, command, expected):
    import nonebot
    from datetime import datetime, timedelta
    from nonebot_plugin_osubot.matcher.map_context import remember_map
    from nonebot_plugin_osubot.matcher.score import score, score_history
    from nonebot_plugin_osubot.schema.score import Mod, NewStatistics, UnifiedScore

    session = make_mock_session()
    session.scalar.return_value = make_mock_user()
    event = fake_group_message_event_v11(message=Message(command))
    remember_map(event, 123)
    rows = [
        UnifiedScore(
            mods=[Mod(acronym=m) for m in mods],
            ruleset_id=0,
            accuracy=acc,
            pp=pp,
            rank="S",
            ended_at=datetime.now() - timedelta(hours=i),
            total_score=10000 - i,
            max_combo=1,
            statistics=NewStatistics(),
            passed=True,
        )
        for i, (acc, pp, mods) in enumerate([(95, 500, []), (99, 350, ["HD", "CL"]), (98, 450, ["HR", "HD"])])
    ]
    many = command.startswith("/ss")
    module = "nonebot_plugin_osubot.draw." + ("score_history" if many else "score")
    lookup = SimpleNamespace(scores=rows, position=1, origin="official")
    metadata = {
        "id": 123,
        "mode_int": 0,
        "beatmapset_id": 42,
        "version": "Hard",
        "difficulty_rating": 5,
        "bpm": 180,
        "checksum": None,
        "beatmapset": SimpleNamespace(title="Song", artist="Artist", creator="Host", covers=SimpleNamespace(cover="")),
    }
    user = SimpleNamespace(id=1, username="test", country_code="CN", statistics=None)
    with (
        patch_session(UTILS_MODULE, session),
        patch(f"{UTILS_MODULE}.get_uid_by_name", new=AsyncMock(return_value=99)) as resolve,
        patch(f"{module}.get_map_scores", new=AsyncMock(return_value=lookup)) as fetch,
        patch(f"{module}.osu_api", new=AsyncMock(return_value=metadata)),
        patch(f"{module}.get_user_info_data", new=AsyncMock(return_value=user)),
        patch(f"{module}.ensure_osu_file", new=AsyncMock()),
        patch(f"{module}.Beatmap", return_value=SimpleNamespace(**metadata)),
        patch(f"{module}._player_avatar_data_uri", new=AsyncMock(return_value="")),
        patch("nonebot_plugin_osubot.draw.score_history.map_path", tmp_path),
        patch("nonebot_plugin_osubot.draw.score.user_cache_path", tmp_path),
        patch("nonebot_plugin_osubot.draw.score.draw_score_pic", new=AsyncMock(return_value=BytesIO(FAKE_IMG))) as pic,
        patch("nonebot_plugin_osubot.draw.score_history.get_pfm_img", new=AsyncMock()),
        patch("nonebot_plugin_osubot.draw.score_history.cal_stars", return_value=5),
        patch(
            "nonebot_plugin_osubot.draw.score_history.render_score_history_svg",
            new=AsyncMock(return_value=BytesIO(FAKE_IMG)),
        ) as listing,
    ):
        async with app.test_matcher(score_history if many else score) as ctx:
            bot = ctx.create_bot(base=Bot, adapter=nonebot.get_adapter(OnebotV11Adapter))
            ctx.receive_event(bot, event)
            ctx.should_call_send(event, _img_msg(event), result={"message_id": 1})
            ctx.should_finished()
    resolve.assert_not_awaited()
    assert not fetch.call_args.kwargs.get("best_only")
    assert fetch.call_args.args[2]["id"] == 123
    shown = (
        [row["pp"] for row in listing.call_args.args[0]["plays"]]
        if many and len(expected) > 1
        else [pic.call_args.args[0].pp]
    )
    assert shown == expected


@pytest.mark.asyncio
async def test_score_calculation_and_cover_fetch_overlap(tmp_path, monkeypatch):
    import asyncio
    import threading
    from nonebot_plugin_osubot.draw import score as module
    from nonebot_plugin_osubot.schema.score import UnifiedScore, NewStatistics

    row = UnifiedScore(
        ruleset_id=0,
        rank="S",
        accuracy=99,
        total_score=123456,
        ended_at="2026-01-01T00:00:00",
        max_combo=100,
        statistics=NewStatistics(great=100),
        passed=True,
        pp=300,
        mods=[],
    )
    info = SimpleNamespace(id=1, username="tester", team=None, support_level=0, country_code="CN", statistics=None)
    metadata = {
        "id": 2,
        "beatmapset_id": 3,
        "accuracy": 8,
        "ar": 9,
        "cs": 4,
        "drain": 6,
        "difficulty_rating": 5,
        "mode": "osu",
        "bpm": 180,
        "total_length": 90,
        "count_circles": 100,
        "count_sliders": 0,
        "count_spinners": 0,
        "owners": [],
        "version": "Hard",
        "status": "ranked",
        "checksum": "revision",
        "beatmapset": SimpleNamespace(user_id=4, creator="mapper", artist="artist", title="title"),
    }
    loop_thread = threading.get_ident()
    loop = asyncio.get_running_loop()
    calculating = asyncio.Event()
    cover_started = threading.Event()

    def calculate(*args):
        assert threading.get_ident() != loop_thread
        loop.call_soon_threadsafe(calculating.set)
        assert cover_started.wait(timeout=2)
        return SimpleNamespace(pp=301, stars=5.1, max_combo=100)

    async def cover(*args):
        cover_started.set()
        await asyncio.wait_for(calculating.wait(), timeout=2)
        return "cover"

    from nonebot_plugin_osubot.info import bg

    monkeypatch.setattr(bg, "get_map_bg", AsyncMock(return_value=None))
    ensure = AsyncMock(return_value=tmp_path / "2.osu")
    monkeypatch.setattr(module, "ensure_osu_file", ensure)
    monkeypatch.setattr(module, "user_cache_path", tmp_path)
    monkeypatch.setattr(module, "Beatmap", SimpleNamespace)
    monkeypatch.setattr(module, "cal_pp", calculate)
    monkeypatch.setattr("nonebot_plugin_osubot.draw.score_details.score_projections", lambda *_: (350, 400))
    monkeypatch.setattr(module, "_cover_data_uri", cover)
    monkeypatch.setattr(module, "_owner_avatar_data", AsyncMock(return_value="owner"))
    monkeypatch.setattr(module, "_player_avatar_data_uri", AsyncMock(return_value="player"))
    render = AsyncMock(return_value=BytesIO(FAKE_IMG))
    monkeypatch.setattr(module, "render_score_svg", render)
    await module.draw_score_pic(row, info, metadata, "", "osu")
    ensure.assert_awaited_once_with(3, 2, "revision")
    data = render.await_args.args[0]
    assert data["cover"] == "cover"
    assert data["pp"] == "300.00"
    assert data["stars"] == "5.10"
    assert data["ss_ratio"] == 0.75
    assert data["fc_pp"] == 350
    assert data["bpm"] == "180"
    assert "beat_ms" not in data
    assert data["dimensions"][1] == {"key": "AR", "before": 9, "after": 9}


@pytest.mark.asyncio
async def test_map_score_lookup_overlaps_user_lookup(monkeypatch):
    import asyncio
    from nonebot_plugin_osubot.draw import score as module
    from test_bp_filters import make_score

    player_ready = asyncio.Event()
    lookup_started = asyncio.Event()

    async def player(*args, **kwargs):
        player_ready.set()
        await asyncio.wait_for(lookup_started.wait(), timeout=2)
        return SimpleNamespace(id=1)

    async def lookup(*args, **kwargs):
        lookup_started.set()
        await asyncio.wait_for(player_ready.wait(), timeout=2)
        return SimpleNamespace(scores=[make_score(ruleset_id=0)], position=1)

    monkeypatch.setattr(module, "osu_api", AsyncMock(return_value={"mode_int": 0, "beatmapset_id": 1}))
    monkeypatch.setattr(module, "get_map_scores", lookup)
    monkeypatch.setattr(module, "get_user_info_data", player)
    monkeypatch.setattr(module, "draw_score_pic", AsyncMock(return_value=BytesIO(FAKE_IMG)))
    image = await module.get_score_data(123, True, "osu", [], 456)
    assert image.getvalue() == FAKE_IMG


@pytest.mark.asyncio
async def test_pp_startup_initializes_calculator_even_without_cached_maps(monkeypatch, tmp_path):
    import threading
    import asyncio
    from nonebot_plugin_osubot import file, pp

    # Let the app's startup hook finish before replacing the calculator factory.
    await asyncio.gather(
        *(t for t in asyncio.all_tasks() if getattr(t.get_coro(), "__name__", "") == "warm_up_pp_calculator")
    )
    workers = []

    def initialize():
        workers.append(threading.get_ident())

    monkeypatch.setattr(file, "map_path", tmp_path)
    monkeypatch.setattr(pp, "get_osu_calculator", initialize)
    await pp.warm_up_pp_calculator()
    assert len(workers) == 1
    assert workers[0] != threading.get_ident()


@pytest.mark.asyncio
async def test_repeat_score_cards_refresh_plays_and_reuse_only_matching_profile(monkeypatch):
    from nonebot_plugin_osubot import api
    from nonebot_plugin_osubot.draw import score as module

    monkeypatch.setattr(api, "_score_profiles", {})
    uid = 4526200
    user = SimpleNamespace(id=uid)
    profile = AsyncMock(return_value=user)
    monkeypatch.setattr(api.get_server("osu"), "get_user", profile)
    monkeypatch.setattr(api, "save_user_info_snapshot", AsyncMock())
    rows = [SimpleNamespace(beatmap=SimpleNamespace(id=i)) for i in range(3)]
    scores = AsyncMock(side_effect=[[row] for row in rows])
    monkeypatch.setattr(module, "get_user_scores", scores)
    monkeypatch.setattr(module, "osu_api", AsyncMock(return_value={}))
    monkeypatch.setattr(module, "cal_score_info", lambda _, row, __: row)
    monkeypatch.setattr(module, "draw_score_pic", AsyncMock(return_value=BytesIO(FAKE_IMG)))

    for row, mode in zip(rows, ("osu", "osu", "mania")):
        _, selected = await module.draw_score("recent", uid, True, mode, [], [], return_score=True)
        assert selected is row
    assert scores.await_count == 3
    assert profile.await_count == 2
    await api.get_user_info_data(uid, "osu")
    assert profile.await_count == 3


@pytest.mark.asyncio
async def test_failed_score_lookup_stops_pending_profile_request(monkeypatch):
    import asyncio
    from nonebot_plugin_osubot.draw import score as module
    from nonebot_plugin_osubot.exceptions import NetworkError

    started = asyncio.Event()
    stopped = asyncio.Event()

    async def profile(*args, **kwargs):
        started.set()
        try:
            await asyncio.Event().wait()
        finally:
            stopped.set()

    async def lookup(*args, **kwargs):
        await asyncio.wait_for(started.wait(), timeout=2)
        raise NetworkError("no score")

    monkeypatch.setattr(module, "osu_api", AsyncMock(return_value={"mode_int": 0}))
    monkeypatch.setattr(module, "get_user_info_data", profile)
    monkeypatch.setattr(module, "get_map_scores", lookup)
    with pytest.raises(NetworkError, match="no score"):
        await module.get_score_data(123, True, "osu", [], 456)
    assert stopped.is_set()


@pytest.mark.asyncio
@pytest.mark.parametrize("prefetch_ready", [True, False], ids=["prefetch-first", "validation-first"])
async def test_missing_score_map_downloads_background_during_file_validation(tmp_path, monkeypatch, prefetch_ready):
    import asyncio
    from nonebot_plugin_osubot.draw import map_render, score
    from nonebot_plugin_osubot.info import bg
    from PIL import Image

    fetching = asyncio.Event()
    named_requested = asyncio.Event()
    path = tmp_path / "1" / "2.osu"
    path.parent.mkdir()

    async def background(map_id, set_id, name, *, named_only=False):
        assert (map_id, set_id) == (2, 1)
        if named_only:
            assert name == "bg.jpg"
            assert path.is_file()
            named_requested.set()
            return None
        assert name is None
        fetching.set()
        if not prefetch_ready:
            # Keep the ID-based download in flight until the filename mirror is requested.
            await asyncio.wait_for(named_requested.wait(), 2)
        stream = BytesIO()
        Image.new("RGB", (80, 80), "red").save(stream, "JPEG")
        return stream

    async def ensure(*args):
        await asyncio.wait_for(fetching.wait(), 2)
        path.write_text('0,0,"bg.jpg",0,0', encoding="utf8")
        return path

    fallback = AsyncMock(side_effect=AssertionError("unexpected CDN fallback"))
    monkeypatch.setattr(map_render, "remote_image_data_uri", fallback)
    monkeypatch.setattr(bg, "map_path", tmp_path)
    monkeypatch.setattr(bg, "get_map_bg", background)
    monkeypatch.setattr(score, "ensure_osu_file", ensure)
    monkeypatch.setattr(score, "cal_pp", lambda *_: object())
    monkeypatch.setattr(score, "score_analysis", lambda *_: {})
    beatmap = SimpleNamespace(id=2, beatmapset_id=1, checksum="new")
    row = SimpleNamespace(ruleset_id=0)
    _, cover = await score._score_map_assets(row, beatmap, "osu")
    assert named_requested.is_set() == (not prefetch_ready)
    fallback.assert_not_awaited()
    assert cover.startswith("data:image/jpeg")
    assert (path.parent / "bg.jpg").is_file()


@pytest.mark.asyncio
async def test_slow_score_portraits_populate_cache_after_reply_without_duplicate_requests(tmp_path, monkeypatch):
    import asyncio
    from PIL import Image
    from nonebot_plugin_osubot.draw import score, utils

    player = SimpleNamespace(id=10, avatar_url="player", team=SimpleNamespace(id=11, flag_url="flag"))
    release = asyncio.Event()
    requests = []

    async def download(url):
        requests.append(url)
        await release.wait()
        data = BytesIO()
        Image.new("RGB", (20, 20), "red").save(data, "PNG")
        data.seek(0)
        return data

    for module in (score, utils):
        monkeypatch.setattr(module, "user_cache_path", tmp_path)
        monkeypatch.setattr(module, "get_projectimg", download)
    monkeypatch.setattr(score, "team_cache_path", tmp_path)
    monkeypatch.setattr(score, "_score_map_assets", AsyncMock(return_value="map"))
    monkeypatch.setattr(score, "_PORTRAIT_WAIT", 0.01)

    async def render():
        return await asyncio.wait_for(score._score_assets(None, player, None, "osu", [(12, "mapper")]), 1)

    try:
        first = await render()
        assert first == await render()
        assert first == ("map", score._portrait_placeholder(), None, [score._portrait_placeholder()])
        assert sorted(requests) == ["flag", "https://a.ppy.sh/12", "player"]
        assert not (tmp_path / "10" / "icon_osu.png").exists()
    finally:
        release.set()
        await asyncio.gather(*score._portrait_tasks.values())
    assert not score._portrait_tasks
    assert (tmp_path / "10" / "icon_osu.png").exists()
    assert (tmp_path / "11.png").exists()
    assert (tmp_path / "12" / "mapper_avatar.png").exists()
    monkeypatch.setattr(score, "_PORTRAIT_WAIT", 0.8)
    _, avatar, flag, owners = await render()
    assert avatar != first[1]
    assert flag
    assert owners != first[3]
    assert len(requests) == 3


@pytest.mark.asyncio
async def test_score_keeps_portraits_that_arrive_while_map_is_still_loading(monkeypatch):
    import asyncio
    from nonebot_plugin_osubot.draw import score

    ready = asyncio.Event()

    async def player(*args):
        await asyncio.sleep(0)
        ready.set()
        return "portrait"

    async def prepare(*args):
        await asyncio.wait_for(ready.wait(), 1)
        return "map"

    monkeypatch.setattr(score, "_PORTRAIT_WAIT", 0)
    monkeypatch.setattr(score, "_player_avatar_data_uri", player)
    monkeypatch.setattr(score, "_owner_avatar_data", AsyncMock(return_value="mapper"))
    monkeypatch.setattr(score, "_score_map_assets", prepare)
    user = SimpleNamespace(id=1, team=None)
    assets = await score._score_assets(None, user, None, "osu", [(123, "author")])
    assert assets == ("map", "portrait", None, ["mapper"])
