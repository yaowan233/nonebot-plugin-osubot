"""Tests for the short recent/best score list commands."""

import base64
import importlib
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest
from nonebot.adapters.onebot.v11 import Adapter as OnebotV11Adapter, Bot, Message, MessageSegment
from nonebug import App

from fake import fake_group_message_event_v11
from utils import make_mock_session, make_mock_user, patch_session

PR_MODULE = "nonebot_plugin_osubot.matcher.pr"
UTILS_MODULE = "nonebot_plugin_osubot.matcher.utils"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("command", "matcher_name", "include_fails", "project", "offset", "limit", "first_index", "selected"),
    [
        ("/rl", "recent_list", True, "relist", 0, 30, 1, [1, 2, 3, 4, 5, 6]),
        ("/pl", "pass_list", False, "prlist", 0, 30, 1, [1, 2, 3, 4, 5, 6]),
        ("/rs", "recent_list", True, "relist", 0, 20, 1, [1, 2, 3, 4, 5, 6]),
        ("/ps", "pass_list", False, "prlist", 0, 20, 1, [1, 2, 3, 4, 5, 6]),
        ("/rs 5", "recent_list", True, "relist", 0, 5, 1, [1, 2, 3, 4, 5]),
        ("/ps #5", "pass_list", False, "prlist", 0, 5, 1, [1, 2, 3, 4, 5]),
        ("/rs #3-5", "recent_list", True, "relist", 2, 3, 3, [3, 4, 5]),
        ("/r 300pp+", "recent", True, "relist", 0, 100, 1, [3, 4, 5, 6]),
        ("/p +HD", "pr", False, "prlist", 0, 100, 1, [2, 4, 6]),
        ("/rs 300pp+ #2-3", "recent_list", True, "relist", 0, 100, 2, [4, 5]),
        ("/ps 300pp+ +HD", "pass_list", False, "prlist", 0, 100, 1, [4, 6]),
        ("/rs +HD +HR", "recent_list", True, "relist", 0, 100, 1, [3]),
        ("/ps m=HD pp≥300", "pass_list", False, "prlist", 0, 100, 1, [3, 4, 6]),
        ("/rs #2-3 +HD", "recent_list", True, "relist", 0, 100, 2, [4, 6]),
    ],
)
async def test_score_list_requests_selected_window(
    app: App,
    command: str,
    matcher_name: str,
    include_fails: bool,
    project: str,
    offset: int,
    limit: int,
    first_index: int,
    selected: list[int],
):
    import nonebot

    pr_module = importlib.import_module(PR_MODULE)
    matcher = getattr(pr_module, matcher_name)
    session = make_mock_session()
    session.scalar.return_value = make_mock_user()
    scores = [
        SimpleNamespace(
            id=i,
            pp=i * 100,
            mods=[SimpleNamespace(acronym="HD")] if i % 2 == 0 else [],
            beatmap=SimpleNamespace(id=120 + i, set_id=45),
        )
        for i in range(1, 7)
    ]
    scores[2].mods = [SimpleNamespace(acronym="HR"), SimpleNamespace(acronym="HD")]
    event = fake_group_message_event_v11(message=Message(command))

    with patch_session(UTILS_MODULE, session):
        with (
            patch(f"{UTILS_MODULE}.get_uid_by_name", new=AsyncMock(return_value=99)) as resolve,
            patch(
                f"{PR_MODULE}.get_user_scores", new_callable=AsyncMock, return_value=scores[offset : offset + limit]
            ) as get_scores,
            patch(f"{PR_MODULE}.cal_score_info"),
            patch(f"{PR_MODULE}.draw_score", new=AsyncMock(return_value=(b"LIST", 1, 1))),
            patch(
                f"{PR_MODULE}.draw_selected_score",
                new=AsyncMock(return_value=(b"LIST", SimpleNamespace(beatmap=SimpleNamespace(id=123, set_id=45)))),
            ) as draw_single,
            patch(f"{PR_MODULE}.draw_pfm", new=AsyncMock(return_value=b"LIST")) as draw_list,
        ):
            async with app.test_matcher(matcher) as ctx:
                adapter = nonebot.get_adapter(OnebotV11Adapter)
                bot = ctx.create_bot(base=Bot, adapter=adapter)
                ctx.receive_event(bot, event)
                ctx.should_call_send(
                    event,
                    Message(
                        [
                            MessageSegment.reply(event.message_id),
                            MessageSegment.image(file=f"base64://{base64.b64encode(b'LIST').decode()}"),
                        ]
                    ),
                    result={"message_id": 1},
                )
                ctx.should_finished()

    resolve.assert_not_awaited()
    assert get_scores.call_args.args[5:] == (include_fails, offset, limit)
    if len(selected) == 1 and command.startswith(("/rs", "/ps")):
        assert draw_single.await_args.args[0].id == selected[0]
        draw_list.assert_not_awaited()
        return
    assert draw_list.call_args.args[0] == project
    assert draw_list.call_args.kwargs["low_bound"] == first_index
    assert [score.id for score in draw_list.call_args.args[3]] == selected


@pytest.mark.asyncio
async def test_pass_list_reports_no_recent_passes_instead_of_rendering_empty_list(app: App):
    import nonebot

    pr_module = importlib.import_module(PR_MODULE)
    session = make_mock_session()
    session.scalar.return_value = make_mock_user()
    event = fake_group_message_event_v11(message=Message("/pl"))

    with patch_session(UTILS_MODULE, session):
        with (
            patch(f"{PR_MODULE}.get_user_scores", new=AsyncMock(return_value=[])),
            patch(
                f"{PR_MODULE}.draw_selected_score",
                new=AsyncMock(return_value=(b"LIST", SimpleNamespace(beatmap=SimpleNamespace(id=123, set_id=45)))),
            ) as draw_single,
            patch(f"{PR_MODULE}.draw_pfm", new=AsyncMock()) as draw_list,
        ):
            async with app.test_matcher(pr_module.pass_list) as ctx:
                adapter = nonebot.get_adapter(OnebotV11Adapter)
                bot = ctx.create_bot(base=Bot, adapter=adapter)
                ctx.receive_event(bot, event)
                ctx.should_call_send(
                    event,
                    Message(
                        [
                            MessageSegment.reply(event.message_id),
                            MessageSegment.text("在查找用户：test_player osu模式 最近1-30成绩时 未查询到游玩记录"),
                        ]
                    ),
                    result={"message_id": 1},
                )
                ctx.should_finished()

    draw_single.assert_not_awaited()
    draw_list.assert_not_awaited()
