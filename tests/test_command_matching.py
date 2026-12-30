from contextlib import AsyncExitStack
from unittest.mock import AsyncMock

import nonebot
import pytest
from nonebot.adapters.onebot.v11 import Adapter, Bot, Message, MessageSegment

from fake import fake_group_message_event_v11


def test_osubot_registers_only_alconna_matchers(after_nonebot_init):
    from nonebot_plugin_alconna import AlconnaMatcher

    matchers = nonebot.get_plugin("nonebot_plugin_osubot").matcher
    assert matchers
    assert all(issubclass(matcher, AlconnaMatcher) for matcher in matchers)


async def test_unrelated_commands_skip_rule_dependencies(after_nonebot_init, monkeypatch):
    from nonebot.rule import Rule
    from nonebot_plugin_osubot.matcher.bp import bp

    bot = Bot(nonebot.get_adapter(Adapter), "1")
    run_rule = AsyncMock(return_value=False)
    monkeypatch.setattr(Rule, "__call__", run_rule)
    async with AsyncExitStack() as stack:
        for text in ("/查卡 1", "/bpa", "/bp分析", "群聊消息"):
            event = fake_group_message_event_v11(message=Message(text))
            assert not await bp.check_rule(bot, event, {}, stack, {})
        run_rule.assert_not_awaited()
        await bp.check_rule(bot, fake_group_message_event_v11(message=Message("/bp+HD")), {}, stack, {})
        run_rule.assert_awaited_once()


@pytest.mark.parametrize(("tail", "head"), [(" +HD", "/bp"), ("+HD", "/bp"), ("：m", "/bp"), ("a", "/bpa")])
async def test_command_boundary_across_text_segments(tail, head):
    from nonebot_plugin_osubot.matcher.registration import _first_word

    message = Message([MessageSegment.text("/bp"), MessageSegment.text(tail)])
    assert await _first_word(fake_group_message_event_v11(message=message)) == head


@pytest.mark.parametrize(
    ("command", "text"),
    [
        ("bp", "/bpHD"),
        ("bp", "/bppeppy+HD"),
        ("bp", "/bp玩家"),
        ("bp", Message("/bp") + MessageSegment.at(123)),
        ("bp", "/bpa"),
        ("osu_map", "/mode"),
        ("osu_map", "/mappeppy"),
        ("info", '"/info" peppy'),
        ("info", "/information:m"),
        ("info", "/infopeppy"),
        ("info", "/infoéclair"),
        ("recommend", "/推荐谱面列表"),
        ("convert", "/cvset 123"),
        ("unbind", "/unbind peppy"),
        ("unbind", "/unbind+HD"),
        ("unbind", "/ub3"),
    ],
)
async def test_commands_reject_partial_heads_and_unexpected_arguments(app, command, text):
    from nonebot_plugin_osubot.matcher.bind import unbind
    from nonebot_plugin_osubot.matcher.bp import bp
    from nonebot_plugin_osubot.matcher.info import info
    from nonebot_plugin_osubot.matcher.map import osu_map
    from nonebot_plugin_osubot.matcher.map_convert import convert
    from nonebot_plugin_osubot.matcher.recommend import recommend

    matchers = {
        "bp": bp,
        "info": info,
        "osu_map": osu_map,
        "recommend": recommend,
        "convert": convert,
        "unbind": unbind,
    }
    matcher = matchers[command]
    async with app.test_matcher(matcher) as ctx:
        bot = ctx.create_bot(base=Bot, adapter=nonebot.get_adapter(Adapter))
        ctx.receive_event(bot, fake_group_message_event_v11(message=Message(text)))
        ctx.should_not_pass_rule(matcher)


@pytest.mark.parametrize(
    ("text", "expected_name", "expected_args"),
    [
        ("/bp", "bp", ""),
        ("/bp +HD", "bp", "+HD"),
        ("/bp+HD", "bp", "+HD"),
        ("/bp5", "bp", "5"),
        ("/bp#2", "bp", "#2"),
        ("/bp＆gu", "bp", "＆gu"),
        ("/bp＋HD", "bp", "＋HD"),
        ("/bp peppy", "bp", "peppy"),
        ("/info:m", "info", ":m"),
        ("/info：m", "info", "：m"),
        ("/cv--set 123", "cv", "--set 123"),
        ("/bpa +HD", "bpa", "+HD"),
        ("/bpa+HD", "bpa", "+HD"),
        ("/bp分析 ：m", "bp分析", "：m"),
        ("/bp分析：m", "bp分析", "：m"),
        ("/tbp #2", "tbp", "#2"),
        ("/mode :4 &sb", "mode", ":4 &sb"),
        ("/mode:4 &sb", "mode", ":4 &sb"),
        ("/m 123", "m", "123"),
        ("/m123", "m", "123"),
        ("/推荐谱面 ＆gu", "推荐谱面", "＆gu"),
        ("/推荐谱面＆gu", "推荐谱面", "＆gu"),
    ],
)
async def test_only_the_intended_command_matches(app, text, expected_name, expected_args):
    from nonebot_plugin_alconna import UniMessage
    from nonebot_plugin_osubot.matcher.bp import bp, tbp
    from nonebot_plugin_osubot.matcher.bp_analyze import bp_analyze
    from nonebot_plugin_osubot.matcher.info import info
    from nonebot_plugin_osubot.matcher.map import osu_map
    from nonebot_plugin_osubot.matcher.map_convert import convert
    from nonebot_plugin_osubot.matcher.recommend import recommend
    from nonebot_plugin_osubot.matcher.registration import _command_args, _first_word
    from nonebot_plugin_osubot.matcher.update_mode import update_mode

    bot = Bot(nonebot.get_adapter(Adapter), "1")
    event = fake_group_message_event_v11(message=Message(text))
    matched = []
    async with AsyncExitStack() as stack:
        for matcher in (bp, bp_analyze, tbp, info, osu_map, convert, update_mode, recommend):
            state = {}
            if await matcher.check_rule(bot, event, state, stack, {}):
                args = await _command_args(UniMessage(text), await _first_word(event))
                matched.append((state["command_name"], args.extract_plain_text()))
    assert matched == [(expected_name, expected_args)]


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("/b 5", "bp"),
        ("/bs 300pp+", "pfm"),
        ("/ba", "bpa"),
        ("/bf", "fix"),
        ("/t #2", "tbp"),
        ("/r 3", "recent"),
        ("/rs", "rl"),
        ("/p 2", "pr"),
        ("/ps", "pl"),
        ("/s 123", "score"),
        ("/ss 123", "scorelist"),
        ("/bi peppy", "bind"),
        ("/ub", "unbind"),
        ("/mo m", "更新模式"),
        ("/sm", "更新模式"),
        ("/i peppy", "info"),
        ("/h bs", "osuhelp"),
        ("/a 123", "au"),
        ("/gb", "getbg"),
        ("/j", "推荐"),
        ("/rec peak", "推荐"),
        ("/mra 123", "rating"),
        ("/ra 123", "回放分析"),
        ("/b5", "bp"),
        ("/bs+HD", "pfm"),
        ("/bp分析：m", "bpa"),
        ("/推荐成就#3", "achrec"),
        ("/rscore", None),
        ("/b_foo", None),
        ("/b+foobar", None),
        ("/b5+HDfoo", None),
        ("/b:3foo", None),
        ("/b&foobar", None),
        ("/bp5+HDHR:3&sb", "bp"),
        ("/bs+4K", "pfm"),
        ("/b123abc", None),
        ("/map2foo", None),
        ("/b-v2", None),
        ("/i_foo", None),
        ("/map!foo", None),
        ("/best 5", "bp"),
        ("/bests", "pfm"),
        ("/recents", "rl"),
        ("/pass", "pr"),
        ("/passes", "pl"),
        ("/scores 123", "scorelist"),
        ("/audio 123", "au"),
        ("/BS", "pfm"),
        ("/s https://osu.ppy.sh/b/123", "score"),
        ("/map https://osu.ppy.sh/b/123 +HD", "map"),
        ("/s:4", "score"),
        ("/ss:4", "scorelist"),
        ("/infopeppy", None),
        ("/ub peppy", None),
    ],
)
async def test_yumu_aliases_have_unique_exact_routes(app, text, expected):
    bot = Bot(nonebot.get_adapter(Adapter), "1")
    event = fake_group_message_event_v11(message=Message(text))
    matched = []
    async with AsyncExitStack() as stack:
        for matcher in nonebot.get_plugin("nonebot_plugin_osubot").matcher:
            if matcher.command().meta.hide and matcher.command().command != "beatmap_url":
                continue
            state = {}
            if await matcher.check_rule(bot, event, state, stack, {}):
                matched.append(state.get("canonical_command", "beatmap_url"))
    assert matched == ([] if expected is None else [expected])
