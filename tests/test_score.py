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
async def test_draw_score_can_return_selected_beatmap_context(tmp_path):
    """The drawing layer exposes the exact score selected after filtering/indexing."""
    from nonebot_plugin_osubot.draw.score import draw_score

    score = SimpleNamespace(beatmap=SimpleNamespace(id=24680, set_id=13579))
    user = SimpleNamespace(id=114514)
    module = "nonebot_plugin_osubot.draw.score"

    with (
        patch(f"{module}.map_path", tmp_path),
        patch(f"{module}.get_user_scores", new=AsyncMock(return_value=[score])),
        patch(f"{module}.get_user_info_data", new=AsyncMock(return_value=user)),
        patch(f"{module}.osu_api", new=AsyncMock(return_value={})),
        patch(f"{module}.ensure_osu_file", new=AsyncMock()),
        patch(f"{module}.cal_score_info", side_effect=lambda _, value, __: value),
        patch(f"{module}.draw_score_pic", new=AsyncMock(return_value=BytesIO(FAKE_IMG))),
    ):
        image, map_id, set_id = await draw_score("recent", 114514, False, "osu", [], [], return_context=True)

    assert image.getvalue() == FAKE_IMG
    assert map_id == 24680
    assert set_id == 13579


@pytest.mark.asyncio
@pytest.mark.parametrize(("project", "pool_size"), [("bp", 200), ("recent", 100), ("pr", 100)])
async def test_draw_score_can_return_selected_score_and_fetch_enough_for_mod_filter(tmp_path, project, pool_size):
    from nonebot_plugin_osubot.draw.score import draw_score

    score = SimpleNamespace(
        beatmap=SimpleNamespace(id=24680, set_id=13579),
        mods=[SimpleNamespace(acronym="HD")],
    )
    user = SimpleNamespace(id=114514)
    module = "nonebot_plugin_osubot.draw.score"
    get_scores = AsyncMock(return_value=[SimpleNamespace(mods=[]), score])

    with (
        patch(f"{module}.map_path", tmp_path),
        patch(f"{module}.get_user_scores", new=get_scores),
        patch(f"{module}.get_user_info_data", new=AsyncMock(return_value=user)),
        patch(f"{module}.osu_api", new=AsyncMock(return_value={})),
        patch(f"{module}.ensure_osu_file", new=AsyncMock()),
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
        patch(f"{module}.map_path", tmp_path),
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
    shown = [row["pp"] for row in listing.call_args.args[0]["plays"]] if many else [pic.call_args.args[0].pp]
    assert shown == expected
