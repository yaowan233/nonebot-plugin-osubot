"""Tests for /bp, /pfm (bplist), /tbp (todaybp) commands."""

import base64
import pytest
import importlib
from datetime import datetime, timedelta, timezone
from io import BytesIO
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
from nonebot.adapters.onebot.v11 import Adapter as OnebotV11Adapter, Bot, Message, MessageSegment
from nonebug import App

from fake import fake_group_message_event_v11
from utils import make_mock_session, make_mock_user, patch_session

UTILS_MODULE = "nonebot_plugin_osubot.matcher.utils"
BP_MODULE = "nonebot_plugin_osubot.matcher.bp"

# 所有绘图函数返回这段固定字节，方便预测消息内容
FAKE_IMG = b"FAKE_IMAGE"
FAKE_IMG_B64 = base64.b64encode(FAKE_IMG).decode()


def _img_msg(event):
    """构造带 reply 的图片消息（alconna 对 OB11 导出格式）。"""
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


# ---------------------------------------------------------------------------
# /bp
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_bp_not_bound(app: App):
    """/bp 1 ：用户未绑定，split_msg 会把 error 注入 state，发送提示并 finish。"""
    try:
        from nonebot_plugin_osubot.matcher.bp import bp
    except ImportError:
        pytest.skip("nonebot_plugin_osubot not available")

    import nonebot

    session = make_mock_session()
    session.scalar.return_value = None  # 未绑定

    event = fake_group_message_event_v11(message=Message("/bp 1"))

    with patch_session(UTILS_MODULE, session):
        async with app.test_matcher(bp) as ctx:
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
async def test_bp_success(app: App):
    """/bp 1 caches its beatmap for following /m and /preview commands."""
    try:
        from nonebot_plugin_osubot.matcher.bp import bp
    except ImportError:
        pytest.skip("nonebot_plugin_osubot not available")

    import nonebot

    session = make_mock_session()
    session.scalar.return_value = make_mock_user()

    event = fake_group_message_event_v11(message=Message("/bp 1"))
    map_event = fake_group_message_event_v11(message=Message("/m"))
    preview_event = fake_group_message_event_v11(message=Message("/预览"))

    with patch_session(UTILS_MODULE, session):
        with patch(
            f"{BP_MODULE}.draw_score",
            new=AsyncMock(return_value=(BytesIO(FAKE_IMG), 24680, 13579)),
        ) as draw_score:
            async with app.test_matcher(bp) as ctx:
                adapter = nonebot.get_adapter(OnebotV11Adapter)
                bot = ctx.create_bot(base=Bot, adapter=adapter)
                ctx.receive_event(bot, event)
                ctx.should_call_send(event, _img_msg(event), result={"message_id": 1})
                ctx.should_finished()

        from nonebot_plugin_osubot.matcher.map import osu_map

        with patch(
            "nonebot_plugin_osubot.matcher.map.draw_map_info",
            new=AsyncMock(return_value=BytesIO(FAKE_IMG)),
        ) as draw_map:
            async with app.test_matcher(osu_map) as ctx:
                adapter = nonebot.get_adapter(OnebotV11Adapter)
                bot = ctx.create_bot(base=Bot, adapter=adapter)
                ctx.receive_event(bot, map_event)
                ctx.should_call_send(map_event, _img_msg(map_event), result={"message_id": 1})
                ctx.should_finished()

        from nonebot_plugin_osubot.matcher.preview import generate_preview

        with (
            patch(
                "nonebot_plugin_osubot.matcher.preview.osu_api",
                new=AsyncMock(return_value={"beatmapset_id": 13579, "mode_int": 0}),
            ) as get_map,
            patch(
                "nonebot_plugin_osubot.matcher.preview.render_preview",
                new=AsyncMock(return_value=FAKE_IMG),
            ) as draw_preview,
        ):
            async with app.test_matcher(generate_preview) as ctx:
                adapter = nonebot.get_adapter(OnebotV11Adapter)
                bot = ctx.create_bot(base=Bot, adapter=adapter)
                ctx.receive_event(bot, preview_event)
                ctx.should_call_send(
                    preview_event,
                    _img_msg(preview_event)
                    + MessageSegment.text(
                        "点击预览：\nhttps://beatmap.try-z.net/?b=24680\nhttps://beatmap.try-z.net/dev/?b=24680"
                    ),
                    result={"message_id": 1},
                )
                ctx.should_finished()

    draw_map.assert_awaited_once_with("24680", [])
    get_map.assert_awaited_once_with("map", map_id=24680)
    draw_preview.assert_awaited_once_with(
        24680,
        13579,
        0,
        fmt="gif",
        mods=[],
        source_mode=0,
    )
    assert draw_score.call_args.args[2] is True


@pytest.mark.asyncio
async def test_bp_out_of_range(app: App):
    """/bp 201 ：超出范围，回复错误提示。"""
    try:
        from nonebot_plugin_osubot.matcher.bp import bp
    except ImportError:
        pytest.skip("nonebot_plugin_osubot not available")

    import nonebot

    session = make_mock_session()
    session.scalar.return_value = make_mock_user()

    event = fake_group_message_event_v11(message=Message("/bp 201"))

    with patch_session(UTILS_MODULE, session):
        async with app.test_matcher(bp) as ctx:
            adapter = nonebot.get_adapter(OnebotV11Adapter)
            bot = ctx.create_bot(base=Bot, adapter=adapter)
            ctx.receive_event(bot, event)
            ctx.should_call_send(
                event,
                _text_msg(event, "只允许查询bp 1-200 的成绩"),
                result={"message_id": 1},
            )
            ctx.should_finished()


@pytest.mark.asyncio
async def test_bp_zero(app: App):
    """/bp 0 ：为 0，同样超出范围。"""
    try:
        from nonebot_plugin_osubot.matcher.bp import bp
    except ImportError:
        pytest.skip("nonebot_plugin_osubot not available")

    import nonebot

    session = make_mock_session()
    session.scalar.return_value = make_mock_user()

    event = fake_group_message_event_v11(message=Message("/bp 0"))

    with patch_session(UTILS_MODULE, session):
        async with app.test_matcher(bp) as ctx:
            adapter = nonebot.get_adapter(OnebotV11Adapter)
            bot = ctx.create_bot(base=Bot, adapter=adapter)
            ctx.receive_event(bot, event)
            ctx.should_call_send(
                event,
                _text_msg(event, "只允许查询bp 1-200 的成绩"),
                result={"message_id": 1},
            )
            ctx.should_finished()


@pytest.mark.asyncio
async def test_bp_network_error(app: App):
    """/bp 1 ：draw_score 抛出 NetworkError，回复错误消息。"""
    try:
        from nonebot_plugin_osubot.matcher.bp import bp
        from nonebot_plugin_osubot.exceptions import NetworkError
    except ImportError:
        pytest.skip("nonebot_plugin_osubot not available")

    import nonebot

    session = make_mock_session()
    session.scalar.return_value = make_mock_user(osu_name="test_player")

    event = fake_group_message_event_v11(message=Message("/bp 1"))

    with patch_session(UTILS_MODULE, session):
        with patch(f"{BP_MODULE}.draw_score", new=AsyncMock(side_effect=NetworkError("连接超时"))):
            async with app.test_matcher(bp) as ctx:
                adapter = nonebot.get_adapter(OnebotV11Adapter)
                bot = ctx.create_bot(base=Bot, adapter=adapter)
                ctx.receive_event(bot, event)
                ctx.should_call_send(
                    event,
                    _text_msg(
                        event,
                        "在查找用户：test_player osu模式 bp1 时 连接超时",
                    ),
                    result={"message_id": 1},
                )
                ctx.should_finished()


# ---------------------------------------------------------------------------
# /pfm (bplist)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
@pytest.mark.parametrize(("command", "limit"), [("/pfm", 30), ("/bs", 20), ("/bs 5", 5), ("/bs #1", 1)])
async def test_pfm_success(app: App, command, limit):
    try:
        from nonebot_plugin_osubot.matcher.bp import pfm
    except ImportError:
        pytest.skip("nonebot_plugin_osubot not available")

    import nonebot

    session = make_mock_session()
    session.scalar.return_value = make_mock_user()

    event = fake_group_message_event_v11(message=Message(command))

    with patch_session(UTILS_MODULE, session):
        with patch(f"{BP_MODULE}.draw_bp", new=AsyncMock(return_value=BytesIO(FAKE_IMG))) as mock_draw:
            async with app.test_matcher(pfm) as ctx:
                adapter = nonebot.get_adapter(OnebotV11Adapter)
                bot = ctx.create_bot(base=Bot, adapter=adapter)
                ctx.receive_event(bot, event)
                ctx.should_call_send(event, _img_msg(event), result={"message_id": 1})
                ctx.should_finished()

    assert mock_draw.call_args.args[5:7] == (1, limit)


@pytest.mark.asyncio
async def test_pfm_reversed_range_is_normalized(app: App):
    """A reversed BP range is automatically normalized."""
    try:
        from nonebot_plugin_osubot.matcher.bp import pfm
    except ImportError:
        pytest.skip("nonebot_plugin_osubot not available")

    import nonebot

    session = make_mock_session()
    session.scalar.return_value = make_mock_user()

    event = fake_group_message_event_v11(message=Message("/pfm 200-100"))

    with patch_session(UTILS_MODULE, session):
        with patch(f"{BP_MODULE}.draw_bp", new=AsyncMock(return_value=BytesIO(FAKE_IMG))) as draw:
            async with app.test_matcher(pfm) as ctx:
                adapter = nonebot.get_adapter(OnebotV11Adapter)
                bot = ctx.create_bot(base=Bot, adapter=adapter)
                ctx.receive_event(bot, event)
                ctx.should_call_send(event, _img_msg(event), result={"message_id": 1})
                ctx.should_finished()

    assert draw.call_args.args[5:7] == (100, 200)


@pytest.mark.asyncio
async def test_pfm_parses_convenient_filter_syntax(app: App):
    import nonebot

    session = make_mock_session()
    session.scalar.return_value = make_mock_user()
    event = fake_group_message_event_v11(message=Message('/bl 星数=5..7 标题~"Freedom Dive" mods!=HD tag~"anime|game"'))

    from nonebot_plugin_osubot.matcher.bp import pfm

    with patch_session(UTILS_MODULE, session):
        with patch(f"{BP_MODULE}.draw_bp", new=AsyncMock(return_value=BytesIO(FAKE_IMG))) as draw:
            async with app.test_matcher(pfm) as ctx:
                adapter = nonebot.get_adapter(OnebotV11Adapter)
                bot = ctx.create_bot(base=Bot, adapter=adapter)
                ctx.receive_event(bot, event)
                ctx.should_call_send(event, _img_msg(event), result={"message_id": 1})
                ctx.should_finished()

    assert draw.call_args.args[8] == [
        ("星数", "=", "5..7"),
        ("标题", "~", "Freedom Dive"),
        ("mods", "!=", "HD"),
        ("tag", "~", "anime|game"),
    ]
    assert draw.call_args.args[5:7] == (1, 200)


@pytest.mark.asyncio
async def test_pfm_parses_compact_filters(app: App):
    import nonebot

    session = make_mock_session()
    session.scalar.return_value = make_mock_user()
    event = fake_group_message_event_v11(message=Message("/bl 300pp+ 98a+ 5-7* fc -DT"))

    from nonebot_plugin_osubot.matcher.bp import pfm

    with patch_session(UTILS_MODULE, session):
        with patch(f"{BP_MODULE}.draw_bp", new=AsyncMock(return_value=BytesIO(FAKE_IMG))) as draw:
            async with app.test_matcher(pfm) as ctx:
                adapter = nonebot.get_adapter(OnebotV11Adapter)
                bot = ctx.create_bot(base=Bot, adapter=adapter)
                ctx.receive_event(bot, event)
                ctx.should_call_send(event, _img_msg(event), result={"message_id": 1})
                ctx.should_finished()

    assert draw.call_args.args[8] == [
        ("stars", "=", "5..7"),
        ("pp", ">=", "300"),
        ("accuracy", ">=", "98"),
        ("fc", "=", "true"),
        ("mods", "!=", "DT"),
    ]


@pytest.mark.asyncio
async def test_pfm_network_error(app: App):
    """/pfm ：draw_bp 抛出 NetworkError，回复错误消息。"""
    try:
        from nonebot_plugin_osubot.matcher.bp import pfm
        from nonebot_plugin_osubot.exceptions import NetworkError
    except ImportError:
        pytest.skip("nonebot_plugin_osubot not available")

    import nonebot

    session = make_mock_session()
    session.scalar.return_value = make_mock_user(osu_name="test_player")

    event = fake_group_message_event_v11(message=Message("/pfm"))

    with patch_session(UTILS_MODULE, session):
        with patch(f"{BP_MODULE}.draw_bp", new=AsyncMock(side_effect=NetworkError("超时"))):
            async with app.test_matcher(pfm) as ctx:
                adapter = nonebot.get_adapter(OnebotV11Adapter)
                bot = ctx.create_bot(base=Bot, adapter=adapter)
                ctx.receive_event(bot, event)
                ctx.should_call_send(
                    event,
                    _text_msg(
                        event,
                        "在查找用户：test_player osu模式 bp1-30 时 超时",
                    ),
                    result={"message_id": 1},
                )
                ctx.should_finished()


# ---------------------------------------------------------------------------
# /tbp (todaybp)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
@pytest.mark.parametrize(("command", "days"), [("/tbp", 1), ("/t 7", 7), ("/t ＃7", 7)])
async def test_tbp_success(app: App, command, days):
    """/tbp ：调用 draw_bp project=tbp，回复图片。"""
    try:
        from nonebot_plugin_osubot.matcher.bp import tbp
    except ImportError:
        pytest.skip("nonebot_plugin_osubot not available")

    import nonebot

    session = make_mock_session()
    session.scalar.return_value = make_mock_user()

    event = fake_group_message_event_v11(message=Message(command))

    with patch_session(UTILS_MODULE, session):
        with patch(f"{BP_MODULE}.draw_bp", new=AsyncMock(return_value=BytesIO(FAKE_IMG))) as mock_draw:
            async with app.test_matcher(tbp) as ctx:
                adapter = nonebot.get_adapter(OnebotV11Adapter)
                bot = ctx.create_bot(base=Bot, adapter=adapter)
                ctx.receive_event(bot, event)
                ctx.should_call_send(event, _img_msg(event), result={"message_id": 1})
                ctx.should_finished()

    # 验证 project 参数是 "tbp"
    mock_draw.assert_awaited_once()
    assert mock_draw.call_args[0][0] == "tbp"
    assert mock_draw.call_args[0][7] == days


@pytest.fixture
def tbp_now():
    """固定 UTC 主机时间，成绩则和 UnifiedScore 一样使用无时区的 UTC+8 时间。"""
    utc_now = datetime(2026, 1, 1, 16, 30, tzinfo=timezone.utc)
    with patch("nonebot_plugin_osubot.draw.bp.datetime") as clock:
        clock.now.side_effect = lambda tz=None: utc_now.astimezone(tz) if tz else utc_now.replace(tzinfo=None)
        yield datetime(2026, 1, 2, 0, 30)


@pytest.mark.asyncio
async def test_tbp_one_day_filter_uses_exact_24_hours(app: App, tbp_now):
    """day=1 只保留最近 24 小时内的最佳成绩。"""
    draw_bp_module = importlib.import_module("nonebot_plugin_osubot.draw.bp")
    recent = SimpleNamespace(ended_at=tbp_now - timedelta(hours=23), mods=[])
    cutoff = SimpleNamespace(ended_at=tbp_now - timedelta(hours=24), mods=[])
    expired = SimpleNamespace(ended_at=tbp_now - timedelta(hours=25), mods=[])

    with (
        patch.object(
            draw_bp_module,
            "get_user_scores",
            new=AsyncMock(return_value=[recent, cutoff, expired]),
        ),
        patch.object(draw_bp_module, "cal_score_info", side_effect=lambda _, score, __: score),
        patch.object(draw_bp_module, "get_user_info_data", new=AsyncMock(return_value=SimpleNamespace())),
        patch.object(
            draw_bp_module,
            "draw_pfm",
            new=AsyncMock(return_value=BytesIO(FAKE_IMG)),
        ) as mock_draw_pfm,
    ):
        await draw_bp_module.draw_bp("tbp", 1, False, "osu", [], 1, 200, 1, [], "osu")

    assert mock_draw_pfm.call_args.args[3] == [recent]


@pytest.mark.asyncio
async def test_tbp_applies_date_mods_and_range_in_order(app: App, tbp_now):
    """Recent BP queries keep their Mods and BP range filters."""
    draw_bp_module = importlib.import_module("nonebot_plugin_osubot.draw.bp")
    recent_hd = SimpleNamespace(
        ended_at=tbp_now - timedelta(hours=1),
        mods=[SimpleNamespace(acronym="HD")],
    )
    recent_nm = SimpleNamespace(ended_at=tbp_now - timedelta(hours=2), mods=[])
    expired_hd = SimpleNamespace(
        ended_at=tbp_now - timedelta(days=2),
        mods=[SimpleNamespace(acronym="HD")],
    )

    with (
        patch.object(
            draw_bp_module,
            "get_user_scores",
            new=AsyncMock(return_value=[recent_hd, recent_nm, expired_hd]),
        ),
        patch.object(draw_bp_module, "cal_score_info", side_effect=lambda _, score, __: score),
        patch.object(draw_bp_module, "get_user_info_data", new=AsyncMock(return_value=SimpleNamespace())),
        patch.object(
            draw_bp_module,
            "draw_pfm",
            new=AsyncMock(return_value=BytesIO(FAKE_IMG)),
        ) as mock_draw_pfm,
    ):
        await draw_bp_module.draw_bp("tbp", 1, False, "osu", ["HD"], 1, 1, 1, [], "osu")

    assert mock_draw_pfm.call_args.args[3] == [recent_hd]


# ---------------------------------------------------------------------------
# /first (first-place scores)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_first_defaults_to_first_30_scores(app: App):
    from nonebot_plugin_osubot.matcher.bp import first

    import nonebot

    session = make_mock_session()
    session.scalar.return_value = make_mock_user()
    event = fake_group_message_event_v11(message=Message("/first"))

    with patch_session(UTILS_MODULE, session):
        with patch(f"{BP_MODULE}.draw_bp", new=AsyncMock(return_value=BytesIO(FAKE_IMG))) as draw:
            async with app.test_matcher(first) as ctx:
                adapter = nonebot.get_adapter(OnebotV11Adapter)
                bot = ctx.create_bot(base=Bot, adapter=adapter)
                ctx.receive_event(bot, event)
                ctx.should_call_send(event, _img_msg(event), result={"message_id": 1})
                ctx.should_finished()

    assert draw.call_args.args[0] == "firsts"
    assert draw.call_args.args[5:7] == (1, 30)


@pytest.mark.asyncio
async def test_first_accepts_one_score_index(app: App):
    from nonebot_plugin_osubot.matcher.bp import first

    import nonebot

    session = make_mock_session()
    session.scalar.return_value = make_mock_user()
    event = fake_group_message_event_v11(message=Message("/first 5"))

    with patch_session(UTILS_MODULE, session):
        with patch(f"{BP_MODULE}.draw_bp", new=AsyncMock(return_value=BytesIO(FAKE_IMG))) as draw:
            async with app.test_matcher(first) as ctx:
                adapter = nonebot.get_adapter(OnebotV11Adapter)
                bot = ctx.create_bot(base=Bot, adapter=adapter)
                ctx.receive_event(bot, event)
                ctx.should_call_send(event, _img_msg(event), result={"message_id": 1})
                ctx.should_finished()

    assert draw.call_args.args[5:7] == (5, 5)


@pytest.mark.asyncio
async def test_first_rejects_ppysb_source(app: App):
    from nonebot_plugin_osubot.matcher.bp import first

    import nonebot

    session = make_mock_session()
    session.scalar.return_value = make_mock_user()
    event = fake_group_message_event_v11(message=Message("/first &sb"))

    with patch_session(UTILS_MODULE, session):
        async with app.test_matcher(first) as ctx:
            adapter = nonebot.get_adapter(OnebotV11Adapter)
            bot = ctx.create_bot(base=Bot, adapter=adapter)
            ctx.receive_event(bot, event)
            ctx.should_call_send(
                event,
                _text_msg(event, "第一名成绩仅支持 osu! 官网查询"),
                result={"message_id": 1},
            )
            ctx.should_finished()


@pytest.mark.asyncio
async def test_single_filtered_bp_keeps_group_map_context(app: App):
    import nonebot
    from nonebot_plugin_osubot.matcher.bp import bp
    from nonebot_plugin_osubot.matcher.map_context import get_last_map_id
    from test_bp_filters import make_score

    event = fake_group_message_event_v11(message=Message("/b +HDHR rank>=A"))
    session = make_mock_session()
    session.scalar.return_value = make_mock_user()
    selected = make_score(ruleset_id=0)
    scores = [make_score(ruleset_id=0, rank="B"), selected]
    module = "nonebot_plugin_osubot.draw.bp"
    with (
        patch_session(UTILS_MODULE, session),
        patch(f"{module}.get_user_info_data", new=AsyncMock()),
        patch(f"{module}.get_user_scores", new=AsyncMock(return_value=scores)),
        patch(f"{module}.draw_pfm", new=AsyncMock(return_value=BytesIO(FAKE_IMG))),
        patch(f"{module}.draw_selected_score", new=AsyncMock(return_value=(BytesIO(FAKE_IMG), selected))),
    ):
        async with app.test_matcher(bp) as ctx:
            bot = ctx.create_bot(base=Bot, adapter=nonebot.get_adapter(OnebotV11Adapter))
            ctx.receive_event(bot, event)
            ctx.should_call_send(event, _img_msg(event), result={"message_id": 1})
            ctx.should_finished()

    assert get_last_map_id(event) == "123"
