import json
import asyncio
from datetime import datetime
from importlib.util import find_spec
from io import BytesIO
from types import SimpleNamespace
from contextlib import asynccontextmanager
from unittest.mock import AsyncMock, MagicMock

import pytest


pytestmark = pytest.mark.skipif(
    find_spec("langchain") is None or find_spec("nonebot_plugin_ai_groupmate") is None,
    reason="ai-groupmate agent integration is an optional dependency",
)


def test_self_reference_placeholders_fall_back_to_bound_context():
    from nonebot_plugin_osubot.agent_tools import (
        _clean_user_id,
        _clean_optional_text,
        _normalize_firsts_range,
    )

    for value in ("我", "当前用户", "current_user", "current user", "requester"):
        assert _clean_optional_text(value) is None
        assert _clean_user_id(value) is None
    assert _normalize_firsts_range("5") == (5, 5)
    assert _normalize_firsts_range("5-10") == (5, 10)


@pytest.mark.asyncio
async def test_explicit_osu_username_uses_players_preferred_mode(monkeypatch):
    from nonebot_plugin_osubot import agent_tools
    from nonebot_plugin_osubot.server import PlayMode, ResolvedServerUser

    async def fake_user(name: str):
        assert name == "miyuki"
        return ResolvedServerUser(42, "miyuki", PlayMode.parse("fruits"))

    monkeypatch.setattr(agent_tools.get_server("osu"), "resolve_user_profile", fake_user)
    user = await agent_tools._resolve_osu_user(SimpleNamespace(), "miyuki", "osu")

    assert user.user_id == 42
    assert user.default_mode == "2"


def test_osu_tool_instructions_do_not_ask_model_for_current_user_id():
    from nonebot_plugin_osubot.agent_tools import build_osu_agent_tools

    context = SimpleNamespace(user_id="12345678")
    bundle = build_osu_agent_tools(context)
    instructions = "\n".join(bundle.instructions)

    assert "发言用户 ID 已由系统在工具上下文中绑定" in instructions
    assert "禁止追问或猜测个人 ID" in instructions
    assert "不要传 username 或 target_user_id" in instructions

    bp_tool = next(tool for tool in bundle.tools if tool.name == "send_osu_bp")
    schema = bp_tool.args_schema.model_json_schema()
    assert "查询当前发言用户时必须省略" in schema["properties"]["target_user_id"]["description"]
    assert "查询当前发言用户" in schema["properties"]["username"]["description"]
    assert schema["properties"]["purpose"]["enum"] == ["view", "analyze"]
    assert "include_image_for_analysis" not in schema["properties"]
    assert any(tool.name == "get_osu_bp_data" for tool in bundle.tools)
    bp_list_tool = next(tool for tool in bundle.tools if tool.name == "send_osu_bp_list")
    bp_list_schema = bp_list_tool.args_schema.model_json_schema()
    assert bp_list_schema["properties"]["send_image"]["default"] is True
    bp_range_tool = next(tool for tool in bundle.tools if tool.name == "get_osu_bp_range")
    assert "filters" in bp_range_tool.args_schema.model_json_schema()["properties"]
    firsts_tool = next(tool for tool in bundle.tools if tool.name == "send_osu_firsts")
    assert "source" not in firsts_tool.args_schema.model_json_schema()["properties"]
    assert any(tool.name == "search_osu_beatmaps" for tool in bundle.tools)
    assert any(tool.name == "get_osu_scores_by_map_name" for tool in bundle.tools)
    assert "比较多个 BP" in instructions
    assert "要求评价、分析发挥时 purpose=analyze" in instructions
    assert "不要自行输出 Markdown 列表" in instructions

    named_score_tool = next(tool for tool in bundle.tools if tool.name == "get_osu_scores_by_map_name")
    named_schema = named_score_tool.args_schema.model_json_schema()
    assert named_schema["properties"]["purpose"]["enum"] == ["view", "analyze"]
    assert named_schema["properties"]["purpose"]["default"] == "view"


def test_agent_mention_parser_skips_bot_and_selects_group_member():
    from nonebot.adapters.onebot.v11 import Message, MessageSegment

    from fake import fake_group_message_event_v11
    from nonebot_plugin_osubot.agent_tools import (
        _extract_mentioned_user_id,
        _tool_user_id_candidates,
    )

    message = Message(
        [
            MessageSegment.at(1),
            MessageSegment.text(" 查询 "),
            MessageSegment.at(998877),
        ]
    )
    event = fake_group_message_event_v11(
        self_id=1,
        user_id=12345678,
        message=message,
        original_message=message,
    )
    context = SimpleNamespace(
        event=event,
        bot_id="1",
        user_id="12345678",
    )

    assert _extract_mentioned_user_id(context) == "998877"
    assert _tool_user_id_candidates(context) == ["998877", "12345678"]


@pytest.mark.asyncio
async def test_agent_mention_binding_wins_over_model_supplied_group_nickname(monkeypatch):
    from nonebot.adapters.onebot.v11 import Message, MessageSegment

    from fake import fake_group_message_event_v11
    from nonebot_plugin_osubot import agent_tools

    target_binding = SimpleNamespace(
        user_id="998877",
        osu_id=42,
        osu_name="target-player",
        osu_mode=2,
    )

    class FakeSession:
        async def scalar(self, _statement):
            return target_binding

    @asynccontextmanager
    async def fake_get_session():
        yield FakeSession()

    async def forbidden_username_lookup(_name: str):
        raise AssertionError("存在 @ 目标时不应按群昵称查询 osu 用户名")

    message = Message(
        [
            MessageSegment.at(1),
            MessageSegment.text(" 查一下 "),
            MessageSegment.at(998877),
        ]
    )
    event = fake_group_message_event_v11(
        self_id=1,
        user_id=12345678,
        message=message,
        original_message=message,
    )
    context = SimpleNamespace(event=event, bot_id="1", user_id="12345678")
    monkeypatch.setattr(agent_tools, "get_session", fake_get_session)
    monkeypatch.setattr(agent_tools.get_server("osu"), "resolve_user_profile", forbidden_username_lookup)

    user = await agent_tools._resolve_osu_user(
        context,
        "群里的显示昵称",
        "osu",
    )

    assert user == agent_tools.ResolvedOsuUser(42, "target-player", "2")


@pytest.mark.asyncio
async def test_unbound_mentioned_member_does_not_fall_back_to_requester(monkeypatch):
    from nonebot.adapters.onebot.v11 import Message, MessageSegment

    from fake import fake_group_message_event_v11
    from nonebot_plugin_osubot import agent_tools

    scalar_calls = 0

    class FakeSession:
        async def scalar(self, _statement):
            nonlocal scalar_calls
            scalar_calls += 1
            if scalar_calls == 1:
                return None
            return SimpleNamespace(osu_id=7, osu_name="requester", osu_mode=0)

    @asynccontextmanager
    async def fake_get_session():
        yield FakeSession()

    message = Message([MessageSegment.at(998877)])
    event = fake_group_message_event_v11(
        self_id=1,
        user_id=12345678,
        message=message,
        original_message=message,
    )
    context = SimpleNamespace(event=event, bot_id="1", user_id="12345678")
    monkeypatch.setattr(agent_tools, "get_session", fake_get_session)

    with pytest.raises(ValueError, match="被查询的群友尚未绑定"):
        await agent_tools._resolve_osu_user(context, None, "osu")

    assert scalar_calls == 1


@pytest.mark.asyncio
async def test_send_osu_bp_returns_structured_analysis_and_only_sends_once(monkeypatch):
    from nonebot_plugin_osubot import agent_tools

    score = SimpleNamespace(
        beatmap=SimpleNamespace(
            id=1,
            set_id=2,
            artist="artist",
            title="title",
            version="difficulty",
            creator="mapper",
            stars=6.543,
            bpm=180,
            total_length=120,
        ),
        statistics=SimpleNamespace(model_dump=lambda **_: {"great": 1000, "miss": 1}),
        rank="A",
        pp=321.456,
        accuracy=98.76543,
        max_combo=1234,
        mods=[SimpleNamespace(acronym="HD")],
        total_score=987654,
        ended_at=SimpleNamespace(isoformat=lambda: "2026-07-31T12:00:00"),
        score_version="lazer",
    )
    calls = {"draw": 0, "send": 0}

    async def fake_resolve(*args, **kwargs):
        return agent_tools.ResolvedOsuUser(42, "player")

    async def fake_draw(*args, **kwargs):
        calls["draw"] += 1
        return BytesIO(b"image"), score

    async def fake_send(*args, **kwargs):
        calls["send"] += 1
        return "已发送图片"

    async def fake_active(*args, **kwargs):
        return True

    monkeypatch.setattr(agent_tools, "_resolve_osu_user", fake_resolve)
    monkeypatch.setattr(agent_tools, "draw_score", fake_draw)
    monkeypatch.setattr(agent_tools, "_send_image", fake_send)
    monkeypatch.setattr(agent_tools, "is_request_active", fake_active)

    context = SimpleNamespace(
        user_id="12345678",
        request_id="request-1",
        session_id="group-1",
        send_target=None,
    )
    bundle = agent_tools.build_osu_agent_tools(context)
    bp_tool = next(tool for tool in bundle.tools if tool.name == "send_osu_bp")

    first = json.loads(await bp_tool.ainvoke({"best": 10, "purpose": "analyze"}))
    second = json.loads(await bp_tool.ainvoke({"best": 10, "purpose": "analyze"}))

    assert first["status"] == "sent"
    assert first["next_action"] == "reply_with_analysis"
    assert first["scores"][0]["score"]["miss"] == 1
    assert first["scores"][0]["score"]["pp"] == 321.46
    assert second["status"] == "already_sent"
    assert calls == {"draw": 1, "send": 1}


@pytest.mark.asyncio
async def test_get_osu_bp_data_reads_multiple_scores_without_sending(monkeypatch):
    from nonebot_plugin_osubot import agent_tools

    async def fake_resolve(*args, **kwargs):
        return agent_tools.ResolvedOsuUser(42, "player")

    async def fake_query(*args, **kwargs):
        assert args[-1] == [1, 10]
        return [{"bp_index": 1}, {"bp_index": 10}]

    async def fake_send(*args, **kwargs):
        raise AssertionError("纯数据工具不应发送图片")

    async def fake_active(*args, **kwargs):
        return True

    monkeypatch.setattr(agent_tools, "_resolve_osu_user", fake_resolve)
    monkeypatch.setattr(agent_tools, "_query_bp_scores", fake_query)
    monkeypatch.setattr(agent_tools, "_send_image", fake_send)
    monkeypatch.setattr(agent_tools, "is_request_active", fake_active)

    context = SimpleNamespace(
        user_id="12345678",
        request_id="request-1",
        session_id="group-1",
        send_target=None,
    )
    bundle = agent_tools.build_osu_agent_tools(context)
    data_tool = next(tool for tool in bundle.tools if tool.name == "get_osu_bp_data")

    result = json.loads(await data_tool.ainvoke({"best_indices": [1, 10]}))

    assert result["status"] == "ok"
    assert result["scores"] == [{"bp_index": 1}, {"bp_index": 10}]
    assert "未发送图片" in result["message"]


@pytest.mark.asyncio
async def test_search_osu_beatmaps_returns_score_tool_candidates(monkeypatch):
    from nonebot_plugin_osubot import agent_tools

    async def fake_search(query: str):
        assert query == "Freedom Dive"
        return [
            {
                "id": 10,
                "artist": "xi",
                "title": "FREEDOM DiVE",
                "creator": "Nakagawa-Kanon",
                "status": "ranked",
                "beatmaps": [
                    {"id": 101, "mode_int": 1, "version": "Taiko Oni", "difficulty_rating": 5.1},
                    {"id": 102, "mode_int": 0, "version": "FOUR DIMENSIONS", "difficulty_rating": 7.8},
                    {"id": 103, "mode_int": 3, "version": "Another", "difficulty_rating": 6.2},
                ],
            }
        ]

    monkeypatch.setattr(agent_tools, "search_beatmapsets", fake_search)
    context = SimpleNamespace(user_id="12345678")
    bundle = agent_tools.build_osu_agent_tools(context)
    search_tool = next(tool for tool in bundle.tools if tool.name == "search_osu_beatmaps")

    result = json.loads(await search_tool.ainvoke({"query": "Freedom Dive", "mode": "3"}))

    assert result["status"] == "ok"
    assert result["mode"] == "mania"
    assert [item["beatmap_id"] for item in result["candidates"]] == [103, 102]
    assert result["candidates"][0]["difficulty"] == "Another"
    assert result["candidates"][1]["native_mode"] == "osu"


@pytest.mark.asyncio
async def test_get_osu_scores_by_map_name_sends_image_for_only_played_difficulty(monkeypatch):
    from nonebot_plugin_osubot import agent_tools
    from nonebot_plugin_osubot.exceptions import NetworkError

    async def fake_resolve(*args, **kwargs):
        return agent_tools.ResolvedOsuUser(42, "player", "3")

    async def fake_search(query: str):
        assert query == "Freedom Dive"
        return [
            {
                "id": 10,
                "artist": "xi",
                "title": "FREEDOM DiVE",
                "creator": "Nakagawa-Kanon",
                "status": "ranked",
                "beatmaps": [
                    {"id": 101, "mode_int": 3, "version": "Another", "difficulty_rating": 6.2},
                    {"id": 102, "mode_int": 0, "version": "FOUR DIMENSIONS", "difficulty_rating": 7.8},
                ],
            }
        ]

    async def fake_osu_api(project, uid, mode, map_id, **kwargs):
        assert (project, uid, mode) == ("best_score", 42, "mania")
        if map_id == 102:
            raise NetworkError("未找到该地图成绩")
        return {
            "position": 123,
            "score": {
                "rank": "A",
                "pp": 321.456,
                "accuracy": 0.987654,
                "max_combo": 1000,
                "statistics": {"miss": 2},
                "mods": [{"acronym": "HD"}],
                "total_score": 987654,
                "ended_at": "2026-08-06T00:00:00Z",
                "legacy_score_id": None,
            },
        }

    async def fake_get_score_data(*args, **kwargs):
        assert args[0] == 42
        assert args[2] == "mania"
        assert args[4] == 101
        return BytesIO(b"score-image")

    sent = []

    async def fake_send(ctx, image):
        sent.append(image.getvalue())
        return "已发送图片"

    monkeypatch.setattr(agent_tools, "_resolve_osu_user", fake_resolve)
    monkeypatch.setattr(agent_tools, "search_beatmapsets", fake_search)
    monkeypatch.setattr(agent_tools, "osu_api", fake_osu_api)
    monkeypatch.setattr(agent_tools, "get_score_data", fake_get_score_data)
    monkeypatch.setattr(agent_tools, "_send_image", fake_send)
    context = SimpleNamespace(user_id="12345678", send_target=None)
    bundle = agent_tools.build_osu_agent_tools(context)
    score_tool = next(tool for tool in bundle.tools if tool.name == "get_osu_scores_by_map_name")

    result = json.loads(await score_tool.ainvoke({"query": "Freedom Dive", "purpose": "analyze"}))

    assert result["status"] == "sent"
    assert result["player"] == "player"
    assert result["purpose"] == "analyze"
    assert result["next_action"] == "reply_with_analysis"
    assert result["selected"]["score"]["pp"] == 321.46
    assert result["selected"]["score"]["miss"] == 2
    assert result["scores"][0]["beatmap_id"] == 101
    assert result["scores"][0]["score"]["pp"] == 321.46
    assert sent == [b"score-image"]


@pytest.mark.asyncio
async def test_get_osu_scores_by_map_name_sends_image_list_when_multiple_scores_exist(monkeypatch):
    from nonebot_plugin_osubot import agent_tools

    async def fake_resolve(*args, **kwargs):
        return agent_tools.ResolvedOsuUser(42, "player", "0")

    async def fake_search(query: str):
        return [
            {
                "id": 10,
                "artist": "artist",
                "title": query,
                "creator": "mapper",
                "status": "ranked",
                "beatmaps": [
                    {"id": 101, "mode_int": 0, "version": "Hard", "difficulty_rating": 4.0},
                    {"id": 102, "mode_int": 0, "version": "Insane", "difficulty_rating": 5.0},
                ],
            }
        ]

    async def fake_osu_api(*args, **kwargs):
        map_id = args[3]
        return {
            "score": {
                "rank": "A",
                "pp": float(map_id),
                "accuracy": 0.98,
                "max_combo": 500,
                "statistics": {"miss": 1},
                "mods": [],
                "total_score": 1000000,
                "ended_at": "2026-08-06T00:00:00Z",
                "legacy_score_id": None,
            }
        }

    async def fake_draw_pfm(project, uid, scores, selected, mode, source, **kwargs):
        assert project == "map_scores"
        assert uid == 42
        assert scores == selected
        assert [score.beatmap.id for score in selected] == [101, 102]
        assert mode == "osu"
        assert source == "osu"
        return BytesIO(b"map-score-list")

    sent = []

    async def fake_send(ctx, image):
        sent.append(image.getvalue())
        return "已发送图片"

    monkeypatch.setattr(agent_tools, "_resolve_osu_user", fake_resolve)
    monkeypatch.setattr(agent_tools, "search_beatmapsets", fake_search)
    monkeypatch.setattr(agent_tools, "osu_api", fake_osu_api)
    monkeypatch.setattr(agent_tools, "draw_pfm", fake_draw_pfm)
    monkeypatch.setattr(agent_tools, "_send_image", fake_send)
    context = SimpleNamespace(user_id="12345678", send_target=None)
    bundle = agent_tools.build_osu_agent_tools(context)
    score_tool = next(tool for tool in bundle.tools if tool.name == "get_osu_scores_by_map_name")

    result = json.loads(await score_tool.ainvoke({"query": "Test Song"}))
    analysis_result = json.loads(await score_tool.ainvoke({"query": "Test Song", "purpose": "analyze"}))

    assert result["status"] == "sent"
    assert result["played_count"] == 2
    assert result["next_action"] == "finish"
    assert result["scores"] is None
    assert result["message"] == "已发送谱面成绩图片列表。"
    assert analysis_result["purpose"] == "analyze"
    assert analysis_result["next_action"] == "reply_with_analysis"
    assert [score["beatmap_id"] for score in analysis_result["scores"]] == [101, 102]
    assert [score["score"]["pp"] for score in analysis_result["scores"]] == [101.0, 102.0]
    assert sent == [b"map-score-list", b"map-score-list"]


@pytest.mark.asyncio
async def test_send_osu_bp_list_sends_single_score_when_filter_has_one_result(monkeypatch):
    from nonebot_plugin_osubot import agent_tools

    score = _make_score()

    async def fake_resolve(*args, **kwargs):
        return agent_tools.ResolvedOsuUser(42, "player", "0")

    async def fake_select(*args, **kwargs):
        return [score], [score]

    async def fake_single(*args, **kwargs):
        return BytesIO(b"single-score"), score

    sent = []

    async def fake_send(ctx, image):
        sent.append(image.getvalue())
        return "已发送图片"

    monkeypatch.setattr(agent_tools, "_resolve_osu_user", fake_resolve)
    monkeypatch.setattr(agent_tools, "select_bp_scores", fake_select)
    monkeypatch.setattr(agent_tools, "draw_selected_score", fake_single)
    monkeypatch.setattr(agent_tools, "_send_image", fake_send)
    context = SimpleNamespace(user_id="12345678", send_target=None)
    bundle = agent_tools.build_osu_agent_tools(context)
    list_tool = next(tool for tool in bundle.tools if tool.name == "send_osu_bp_list")

    result = json.loads(await list_tool.ainvoke({"filters": "300pp+"}))

    assert "筛选后只有一条成绩" in result["message"]
    assert result["status"] == "sent"
    assert sent == [b"single-score"]


@pytest.mark.asyncio
async def test_send_osu_bp_list_keeps_list_for_multiple_results(monkeypatch):
    from nonebot_plugin_osubot import agent_tools

    scores = [SimpleNamespace(), SimpleNamespace()]

    async def fake_resolve(*args, **kwargs):
        return agent_tools.ResolvedOsuUser(42, "player", "0")

    async def fake_select(*args, **kwargs):
        return scores, scores

    async def fake_list(*args, **kwargs):
        return BytesIO(b"score-list")

    sent = []

    async def fake_send(ctx, image):
        sent.append(image.getvalue())
        return "已发送图片"

    monkeypatch.setattr(agent_tools, "_resolve_osu_user", fake_resolve)
    monkeypatch.setattr(agent_tools, "select_bp_scores", fake_select)
    monkeypatch.setattr(agent_tools, "draw_pfm", fake_list)
    monkeypatch.setattr(agent_tools, "_send_image", fake_send)
    context = SimpleNamespace(user_id="12345678", request_id=None, session_id="group-1", send_target=None)
    bundle = agent_tools.build_osu_agent_tools(context)
    list_tool = next(tool for tool in bundle.tools if tool.name == "send_osu_bp_list")

    result = await list_tool.ainvoke({"range_text": "1-2"})

    assert "bp1-2" in result
    assert sent == [b"score-list"]


@pytest.mark.asyncio
async def test_send_osu_bp_list_filter_can_skip_chat_image(monkeypatch):
    """Bot 可生成条件筛选图，但按用户意图不把图片发到聊天中。"""
    from nonebot_plugin_osubot import agent_tools

    scores = [SimpleNamespace(), SimpleNamespace()]

    async def fake_resolve(*args, **kwargs):
        return agent_tools.ResolvedOsuUser(42, "player", "0")

    async def fake_select(*args, **kwargs):
        return scores, scores

    async def fake_list(*args, **kwargs):
        return BytesIO(b"filtered-score-list")

    async def fake_send(*args, **kwargs):
        raise AssertionError("send_image=false 时不应向聊天发送图片")

    monkeypatch.setattr(agent_tools, "_resolve_osu_user", fake_resolve)
    monkeypatch.setattr(agent_tools, "select_bp_scores", fake_select)
    monkeypatch.setattr(agent_tools, "draw_pfm", fake_list)
    monkeypatch.setattr(agent_tools, "_send_image", fake_send)
    context = SimpleNamespace(user_id="12345678", request_id=None, session_id="group-1", send_target=None)
    bundle = agent_tools.build_osu_agent_tools(context)
    list_tool = next(tool for tool in bundle.tools if tool.name == "send_osu_bp_list")

    result = await list_tool.ainvoke({"filters": "300pp+", "send_image": False})

    assert isinstance(result, str)
    assert "已生成但未发送" in result


@pytest.mark.asyncio
async def test_send_osu_firsts_uses_official_firsts_and_deduplicates(monkeypatch):
    from nonebot_plugin_osubot import agent_tools

    scores = [SimpleNamespace(), SimpleNamespace()]
    calls = {"select": 0, "draw": 0, "send": 0}

    async def fake_resolve(_ctx, _username, source, _target_user_id):
        assert source == "osu"
        return agent_tools.ResolvedOsuUser(42, "player", "0")

    async def fake_select(*args):
        calls["select"] += 1
        assert args == ("firsts", 42, True, "osu", ["HD"], 1, 2, 0, [], "osu")
        return scores, scores

    async def fake_list(*args, **kwargs):
        calls["draw"] += 1
        assert args == ("firsts", 42, scores, scores, "osu", "osu", 1, 2, 0)
        assert kwargs == {}
        return BytesIO(b"firsts-list")

    async def fake_send(_ctx, image):
        calls["send"] += 1
        assert image.getvalue() == b"firsts-list"
        return "已发送图片"

    async def fake_active(*args, **kwargs):
        return True

    monkeypatch.setattr(agent_tools, "_resolve_osu_user", fake_resolve)
    monkeypatch.setattr(agent_tools, "select_bp_scores", fake_select)
    monkeypatch.setattr(agent_tools, "draw_pfm", fake_list)
    monkeypatch.setattr(agent_tools, "_send_image", fake_send)
    monkeypatch.setattr(agent_tools, "is_request_active", fake_active)
    context = SimpleNamespace(user_id="12345678", request_id="request-1", session_id="group-1", send_target=None)
    bundle = agent_tools.build_osu_agent_tools(context)
    firsts_tool = next(tool for tool in bundle.tools if tool.name == "send_osu_firsts")

    first = await firsts_tool.ainvoke({"range_text": "1-2", "mods": "HD"})
    second = await firsts_tool.ainvoke({"range_text": "1-2", "mods": "HD"})

    assert "已发送 player 的第一名成绩 1-2" in first
    assert "不再重复发送" in second
    assert calls == {"select": 2, "draw": 1, "send": 1}


def _make_score():
    return SimpleNamespace(
        beatmap=SimpleNamespace(
            id=1,
            set_id=2,
            artist="artist",
            title="title",
            version="difficulty",
            creator="mapper",
            stars=6.5,
            bpm=180,
            total_length=120,
        ),
        statistics=SimpleNamespace(model_dump=lambda **_: {"great": 1000, "miss": 1}),
        rank="A",
        pp=300.5,
        accuracy=98.76,
        max_combo=800,
        mods=[SimpleNamespace(acronym="HD")],
        total_score=900000,
        ended_at=datetime(2026, 7, 31, 12, 0, 0),
        score_version="lazer",
    )


def _make_bp_scores(count: int, hd_start: int = 0):
    scores = []
    for i in range(count):
        score = _make_score()
        score.pp = 300.0 + i
        score.accuracy = 98.0 + (i % 10) * 0.1
        score.max_combo = 800 + i
        score.beatmap = SimpleNamespace(
            id=1000 + i,
            set_id=2000 + i,
            artist="artist",
            title=f"song-{i}",
            version="Insane",
            creator="mapper",
            stars=5.0 + (i % 5) * 0.1,
            bpm=180,
            total_length=120,
        )
        score.mods = [SimpleNamespace(acronym="HD")] if i >= hd_start else []
        score.statistics = SimpleNamespace(model_dump=lambda i=i, **kwargs: {"miss": i})
        score.rank = "S" if i % 2 == 0 else "A"
        score.ended_at = datetime(2026, 7, 31, 12, 0, 0)
        scores.append(score)
    return scores


def _make_info():
    grade_counts = SimpleNamespace(ssh=1, ss=2, sh=3, s=4, a=5)
    statistics = SimpleNamespace(
        pp=9876.5,
        global_rank=123,
        country_rank=4,
        hit_accuracy=98.76,
        play_count=1234,
        total_hits=56789,
        ranked_score=111111,
        total_score=222222,
        maximum_combo=3210,
        play_time=3600,
        grade_counts=grade_counts,
    )
    info = SimpleNamespace(
        id=42,
        username="player",
        country_code="CN",
        is_supporter=True,
        follower_count=100,
        join_date="2020-01-01",
        user_achievements=[{"name": "a"}, {"name": "b"}],
        badges=[
            SimpleNamespace(description="d1", awarded_at="2026", image_url="img1", url="https://example.com/1"),
            SimpleNamespace(description="d2", awarded_at="2025", image_url="img2", url="https://example.com/2"),
        ],
        statistics=statistics,
    )
    return info


@pytest.mark.asyncio
async def test_send_osu_user_info_returns_structured_info(monkeypatch):
    from nonebot_plugin_osubot import agent_tools

    info = _make_info()
    sent = []

    async def fake_resolve(*args, **kwargs):
        return agent_tools.ResolvedOsuUser(42, "player")

    async def fake_draw(*args, **kwargs):
        assert kwargs.get("return_info") is True
        return BytesIO(b"info-image"), info

    async def fake_send(ctx, image):
        sent.append(image.getvalue())
        return "已发送图片"

    monkeypatch.setattr(agent_tools, "_resolve_osu_user", fake_resolve)
    monkeypatch.setattr(agent_tools, "draw_info", fake_draw)
    monkeypatch.setattr(agent_tools, "_send_image", fake_send)
    context = SimpleNamespace(user_id="12345678", send_target=None)
    bundle = agent_tools.build_osu_agent_tools(context)
    info_tool = next(tool for tool in bundle.tools if tool.name == "send_osu_user_info")

    result = json.loads(await info_tool.ainvoke({"username": "player"}))

    assert result["status"] == "sent"
    assert result["player"] == "player"
    assert result["mode"] == "osu"
    assert result["info"]["username"] == "player"
    assert result["info"]["statistics"]["pp"] == 9876.5
    assert result["info"]["statistics"]["global_rank"] == 123
    assert result["info"]["statistics"]["accuracy"] == 98.76
    assert result["info"]["statistics"]["grade_counts"]["ssh"] == 1
    assert result["info"]["achievement_count"] == 2
    assert result["info"]["badges"] == [
        {"description": "d1", "awarded_at": "2026", "url": "https://example.com/1"},
        {"description": "d2", "awarded_at": "2025", "url": "https://example.com/2"},
    ]
    assert sent == [b"info-image"]


@pytest.mark.asyncio
async def test_send_osu_user_info_default_no_image_block(monkeypatch):
    from nonebot_plugin_osubot import agent_tools

    info = _make_info()

    async def fake_resolve(*args, **kwargs):
        return agent_tools.ResolvedOsuUser(42, "player")

    async def fake_draw(*args, **kwargs):
        return BytesIO(b"info-image"), info

    async def fake_send(*args, **kwargs):
        return "已发送图片"

    monkeypatch.setattr(agent_tools, "_resolve_osu_user", fake_resolve)
    monkeypatch.setattr(agent_tools, "draw_info", fake_draw)
    monkeypatch.setattr(agent_tools, "_send_image", fake_send)
    context = SimpleNamespace(user_id="12345678", send_target=None)
    bundle = agent_tools.build_osu_agent_tools(context)
    info_tool = next(tool for tool in bundle.tools if tool.name == "send_osu_user_info")

    result = await info_tool.ainvoke({"username": "player"})

    assert isinstance(result, str)
    assert "image_url" not in result


@pytest.mark.asyncio
async def test_send_osu_user_info_include_image_attaches_block(monkeypatch):
    from nonebot_plugin_osubot import agent_tools

    info = _make_info()

    async def fake_resolve(*args, **kwargs):
        return agent_tools.ResolvedOsuUser(42, "player")

    async def fake_draw(*args, **kwargs):
        return BytesIO(b"info-image"), info

    async def fake_send(*args, **kwargs):
        return "已发送图片"

    monkeypatch.setattr(agent_tools, "_resolve_osu_user", fake_resolve)
    monkeypatch.setattr(agent_tools, "draw_info", fake_draw)
    monkeypatch.setattr(agent_tools, "_send_image", fake_send)
    context = SimpleNamespace(user_id="12345678", send_target=None)
    bundle = agent_tools.build_osu_agent_tools(context)
    info_tool = next(tool for tool in bundle.tools if tool.name == "send_osu_user_info")

    result = await info_tool.ainvoke({"username": "player", "include_image_for_analysis": True})

    assert isinstance(result, list)
    assert result[0]["type"] == "text"
    assert json.loads(result[0]["text"])["status"] == "sent"
    assert result[1]["type"] == "image_url"
    assert result[1]["image_url"]["url"].startswith("data:image/png;base64,")


@pytest.mark.asyncio
async def test_send_osu_recent_or_pr_returns_structured_score(monkeypatch):
    from nonebot_plugin_osubot import agent_tools

    score = _make_score()
    sent = []

    async def fake_resolve(*args, **kwargs):
        return agent_tools.ResolvedOsuUser(42, "player")

    async def fake_draw(*args, **kwargs):
        assert kwargs.get("return_score") is True
        return BytesIO(b"score-image"), score

    async def fake_send(ctx, image):
        sent.append(image.getvalue())
        return "已发送图片"

    monkeypatch.setattr(agent_tools, "_resolve_osu_user", fake_resolve)
    monkeypatch.setattr(agent_tools, "draw_score", fake_draw)
    monkeypatch.setattr(agent_tools, "_send_image", fake_send)
    context = SimpleNamespace(user_id="12345678", send_target=None)
    bundle = agent_tools.build_osu_agent_tools(context)
    recent_tool = next(tool for tool in bundle.tools if tool.name == "send_osu_recent_or_pr")

    result = json.loads(await recent_tool.ainvoke({"kind": "recent", "index": 3}))

    assert result["status"] == "sent"
    assert result["player"] == "player"
    assert result["scores"][0]["score"]["pp"] == 300.5
    assert result["scores"][0]["score"]["miss"] == 1
    assert result["scores"][0]["score"]["rank"] == "A"
    assert "bp_index" not in result["scores"][0]
    assert sent == [b"score-image"]


@pytest.mark.asyncio
@pytest.mark.parametrize("stage", ["lookup", "score"])
async def test_recent_tool_times_out_before_delivery_and_cleans_up(monkeypatch, stage):
    from nonebot_plugin_osubot import agent_tools

    stopped = asyncio.Event()

    async def block():
        try:
            await asyncio.Event().wait()
        finally:
            stopped.set()

    async def resolve(*args, **kwargs):
        if stage == "lookup":
            await block()
        return agent_tools.ResolvedOsuUser(42, "player", "3")

    async def draw(*args, **kwargs):
        await block()

    sent = AsyncMock()
    monkeypatch.setattr(agent_tools, "_recent_query_timeout", lambda: 0.04)
    monkeypatch.setattr(agent_tools, "_resolve_osu_user", resolve)
    monkeypatch.setattr(agent_tools, "draw_score", draw)
    monkeypatch.setattr(agent_tools, "_send_image", sent)
    bundle = agent_tools.build_osu_agent_tools(SimpleNamespace(user_id="1", send_target=None))
    recent = next(tool for tool in bundle.tools if tool.name == "send_osu_recent_or_pr")
    result = await asyncio.wait_for(recent.ainvoke({"kind": "recent"}), timeout=1)

    assert "超时" in result
    assert stopped.is_set()
    sent.assert_not_awaited()


@pytest.mark.asyncio
async def test_recent_tool_preserves_external_cancellation(monkeypatch):
    from nonebot_plugin_osubot import agent_tools

    started = asyncio.Event()

    async def draw(*args, **kwargs):
        started.set()
        await asyncio.Event().wait()

    user = agent_tools.ResolvedOsuUser(42, "player", "3")
    sent = AsyncMock()
    monkeypatch.setattr(agent_tools, "_resolve_osu_user", AsyncMock(return_value=user))
    monkeypatch.setattr(agent_tools, "draw_score", draw)
    monkeypatch.setattr(agent_tools, "_send_image", sent)
    bundle = agent_tools.build_osu_agent_tools(SimpleNamespace(user_id="1", send_target=None))
    recent = next(tool for tool in bundle.tools if tool.name == "send_osu_recent_or_pr")
    task = asyncio.create_task(recent.ainvoke({"kind": "recent"}))
    await asyncio.wait_for(started.wait(), timeout=1)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    sent.assert_not_awaited()


@pytest.mark.asyncio
async def test_recent_tool_skips_delivery_if_request_expired_during_draw(monkeypatch):
    from nonebot_plugin_osubot import agent_tools

    user = agent_tools.ResolvedOsuUser(42, "player", "3")
    monkeypatch.setattr(agent_tools, "_resolve_osu_user", AsyncMock(return_value=user))
    monkeypatch.setattr(agent_tools, "draw_score", AsyncMock(return_value=(BytesIO(b"image"), _make_score())))
    monkeypatch.setattr(agent_tools, "is_request_active", AsyncMock(side_effect=[True, False]))
    sent = AsyncMock()
    monkeypatch.setattr(agent_tools, "_send_image", sent)
    ctx = SimpleNamespace(user_id="1", session_id="group", request_id="obsolete", send_target=None)
    bundle = agent_tools.build_osu_agent_tools(ctx)
    recent = next(tool for tool in bundle.tools if tool.name == "send_osu_recent_or_pr")
    assert "过期" in await recent.ainvoke({"kind": "pr"})
    sent.assert_not_awaited()


@pytest.mark.asyncio
async def test_send_osu_score_returns_structured_score(monkeypatch):
    from nonebot_plugin_osubot import agent_tools

    score = _make_score()
    sent = []

    async def fake_resolve(*args, **kwargs):
        return agent_tools.ResolvedOsuUser(42, "player")

    async def fake_score_data(*args, **kwargs):
        assert kwargs.get("return_score") is True
        return BytesIO(b"score-image"), score

    async def fake_send(ctx, image):
        sent.append(image.getvalue())
        return "已发送图片"

    monkeypatch.setattr(agent_tools, "_resolve_osu_user", fake_resolve)
    monkeypatch.setattr(agent_tools, "get_score_data", fake_score_data)
    monkeypatch.setattr(agent_tools, "_send_image", fake_send)
    context = SimpleNamespace(user_id="12345678", send_target=None)
    bundle = agent_tools.build_osu_agent_tools(context)
    score_tool = next(tool for tool in bundle.tools if tool.name == "send_osu_score")

    result = json.loads(await score_tool.ainvoke({"beatmap_id": "114514"}))

    assert result["status"] == "sent"
    assert result["player"] == "player"
    assert result["scores"][0]["score"]["pp"] == 300.5
    assert result["scores"][0]["beatmap"]["id"] == 1
    assert "bp_index" not in result["scores"][0]
    assert sent == [b"score-image"]


@pytest.mark.asyncio
async def test_send_osu_bp_list_single_result_returns_structured_score(monkeypatch):
    from nonebot_plugin_osubot import agent_tools

    score = _make_score()
    sent = []

    async def fake_resolve(*args, **kwargs):
        return agent_tools.ResolvedOsuUser(42, "player", "0")

    async def fake_select(*args, **kwargs):
        return [score], [score]

    async def fake_single(*args, **kwargs):
        return BytesIO(b"single-score"), score

    async def fake_send(ctx, image):
        sent.append(image.getvalue())
        return "已发送图片"

    monkeypatch.setattr(agent_tools, "_resolve_osu_user", fake_resolve)
    monkeypatch.setattr(agent_tools, "select_bp_scores", fake_select)
    monkeypatch.setattr(agent_tools, "draw_selected_score", fake_single)
    monkeypatch.setattr(agent_tools, "_send_image", fake_send)
    context = SimpleNamespace(user_id="12345678", send_target=None)
    bundle = agent_tools.build_osu_agent_tools(context)
    list_tool = next(tool for tool in bundle.tools if tool.name == "send_osu_bp_list")

    result = json.loads(await list_tool.ainvoke({"filters": "300pp+"}))

    assert result["status"] == "sent"
    assert result["scores"][0]["score"]["pp"] == 300.5
    assert "筛选后只有一条成绩" in result["message"]
    assert sent == [b"single-score"]


def _range_context():
    return SimpleNamespace(
        user_id="12345678",
        request_id="request-1",
        session_id="group-1",
        send_target=None,
    )


def _install_range_mocks(monkeypatch, scores, cal_identity=True):
    from nonebot_plugin_osubot import agent_tools

    async def fake_resolve(*args, **kwargs):
        return agent_tools.ResolvedOsuUser(42, "player")

    async def fake_active(*args, **kwargs):
        return True

    async def fake_send(*args, **kwargs):
        raise AssertionError("纯数据工具不应发送图片")

    monkeypatch.setattr(agent_tools, "_resolve_osu_user", fake_resolve)
    monkeypatch.setattr(agent_tools, "is_request_active", fake_active)
    monkeypatch.setattr(agent_tools, "get_user_scores", fake_get_user_scores(scores))
    monkeypatch.setattr(agent_tools, "_send_image", fake_send)
    if cal_identity:
        monkeypatch.setattr(agent_tools, "cal_score_info", lambda lazer, score, source: score)


def fake_get_user_scores(scores):
    async def _fake(*args, **kwargs):
        return list(scores)

    return _fake


@pytest.mark.asyncio
async def test_get_osu_bp_range_returns_compact_page(monkeypatch):
    from nonebot_plugin_osubot import agent_tools

    scores = _make_bp_scores(50)
    _install_range_mocks(monkeypatch, scores)
    context = _range_context()
    bundle = agent_tools.build_osu_agent_tools(context)
    range_tool = next(tool for tool in bundle.tools if tool.name == "get_osu_bp_range")

    result = json.loads(await range_tool.ainvoke({"range_text": "1-20"}))

    assert result["status"] == "ok"
    assert result["player"] == "player"
    assert result["mode"] == "osu"
    assert result["total"] == 50
    assert result["range"] == [1, 20]
    assert result["has_more"] is True
    assert result["next_start"] == 21
    assert len(result["scores"]) == 20
    first = result["scores"][0]
    assert first["index"] == 1
    assert first["title"] == "song-0"
    assert first["pp"] == 300.0
    assert first["accuracy"] == 98.0
    assert first["combo"] == 800
    assert first["mods"] == ["HD"]
    assert len(json.dumps(result, ensure_ascii=False)) < 5000


@pytest.mark.asyncio
async def test_get_osu_bp_range_rejects_wide_range(monkeypatch):
    from nonebot_plugin_osubot import agent_tools

    scores = _make_bp_scores(50)
    _install_range_mocks(monkeypatch, scores)
    context = _range_context()
    bundle = agent_tools.build_osu_agent_tools(context)
    range_tool = next(tool for tool in bundle.tools if tool.name == "get_osu_bp_range")

    result = json.loads(await range_tool.ainvoke({"range_text": "1-30"}))

    assert result["status"] == "failed"
    assert "最多读取 20 条" in result["message"]


@pytest.mark.asyncio
async def test_get_osu_bp_range_last_page_has_no_more(monkeypatch):
    from nonebot_plugin_osubot import agent_tools

    scores = _make_bp_scores(50)
    _install_range_mocks(monkeypatch, scores)
    context = _range_context()
    bundle = agent_tools.build_osu_agent_tools(context)
    range_tool = next(tool for tool in bundle.tools if tool.name == "get_osu_bp_range")

    result = json.loads(await range_tool.ainvoke({"range_text": "41-60"}))

    assert result["status"] == "ok"
    assert result["range"] == [41, 50]
    assert result["has_more"] is False
    assert "next_start" not in result
    assert len(result["scores"]) == 10


@pytest.mark.asyncio
async def test_get_osu_bp_range_caches_bp_list_across_pages(monkeypatch):
    from nonebot_plugin_osubot import agent_tools

    scores = _make_bp_scores(50)
    calls = {"fetch": 0}

    async def counting_get(*args, **kwargs):
        calls["fetch"] += 1
        return list(scores)

    _install_range_mocks(monkeypatch, scores)
    monkeypatch.setattr(agent_tools, "get_user_scores", counting_get)
    context = _range_context()
    bundle = agent_tools.build_osu_agent_tools(context)
    range_tool = next(tool for tool in bundle.tools if tool.name == "get_osu_bp_range")

    first = json.loads(await range_tool.ainvoke({"range_text": "1-20"}))
    second = json.loads(await range_tool.ainvoke({"range_text": "21-40"}))

    assert first["status"] == "ok"
    assert second["status"] == "ok"
    assert calls == {"fetch": 1}


@pytest.mark.asyncio
async def test_get_osu_bp_range_mods_filter(monkeypatch):
    from nonebot_plugin_osubot import agent_tools

    scores = _make_bp_scores(50, hd_start=3)
    _install_range_mocks(monkeypatch, scores)
    context = _range_context()
    bundle = agent_tools.build_osu_agent_tools(context)
    range_tool = next(tool for tool in bundle.tools if tool.name == "get_osu_bp_range")

    result = json.loads(await range_tool.ainvoke({"range_text": "1-20", "mods": "HD"}))

    assert result["status"] == "ok"
    assert result["total"] == 47
    assert len(result["scores"]) == 20
    assert all(item["mods"] == ["HD"] for item in result["scores"])
    assert result["scores"][0]["title"] == "song-3"


@pytest.mark.asyncio
async def test_get_osu_bp_range_filters_for_text_only_analysis(monkeypatch):
    """纯文本模型可分页读取条件筛选后的结构化成绩，且不会发送图片。"""
    from nonebot_plugin_osubot import agent_tools

    scores = _make_bp_scores(50)
    _install_range_mocks(monkeypatch, scores)
    context = _range_context()
    bundle = agent_tools.build_osu_agent_tools(context)
    range_tool = next(tool for tool in bundle.tools if tool.name == "get_osu_bp_range")

    result = json.loads(await range_tool.ainvoke({"range_text": "1-20", "filters": "310pp+"}))

    assert result["status"] == "ok", result
    assert result["total"] == 40
    assert result["has_more"] is True
    assert result["next_start"] == 21
    assert len(result["scores"]) == 20
    assert result["scores"][0]["title"] == "song-10"
    assert result["scores"][0]["pp"] == 310.0


@pytest.mark.asyncio
async def test_get_osu_bp_range_fetches_tags_for_analysis(monkeypatch):
    from nonebot_plugin_osubot import agent_tools
    import nonebot_plugin_osubot.draw.bp as bp

    scores = _make_bp_scores(3)
    for score in scores:
        score.beatmap.tags = None
    scores[2].beatmap.tags = "english"
    fetched = []

    async def fetch_tags(set_id):
        fetched.append(set_id)
        return SimpleNamespace(tags="japanese anime")

    _install_range_mocks(monkeypatch, scores)
    monkeypatch.setattr(bp, "get_beatmapsets_info", fetch_tags)
    bundle = agent_tools.build_osu_agent_tools(_range_context())
    range_tool = next(tool for tool in bundle.tools if tool.name == "get_osu_bp_range")
    result = json.loads(await range_tool.ainvoke({"range_text": "1-20", "filters": "tag=anime"}))

    assert result["status"] == "ok", result
    assert result["total"] == 2
    assert [item["title"] for item in result["scores"]] == ["song-0", "song-1"]
    assert set(fetched) == {scores[0].beatmap.set_id, scores[1].beatmap.set_id}
    assert "tag=anime" in range_tool.args_schema.model_json_schema()["properties"]["filters"]["description"]


@pytest.mark.asyncio
async def test_send_osu_bp_list_dedups_repeat_list_image(monkeypatch):
    from nonebot_plugin_osubot import agent_tools

    scores = [SimpleNamespace(), SimpleNamespace()]

    async def fake_resolve(*args, **kwargs):
        return agent_tools.ResolvedOsuUser(42, "player", "0")

    async def fake_select(*args, **kwargs):
        return scores, scores

    async def fake_list(*args, **kwargs):
        return BytesIO(b"score-list")

    sent = []

    async def fake_send(ctx, image):
        sent.append(image.getvalue())
        return "已发送图片"

    async def fake_active(*args, **kwargs):
        return True

    monkeypatch.setattr(agent_tools, "_resolve_osu_user", fake_resolve)
    monkeypatch.setattr(agent_tools, "select_bp_scores", fake_select)
    monkeypatch.setattr(agent_tools, "draw_pfm", fake_list)
    monkeypatch.setattr(agent_tools, "_send_image", fake_send)
    monkeypatch.setattr(agent_tools, "is_request_active", fake_active)
    context = SimpleNamespace(user_id="12345678", request_id="request-1", session_id="group-1", send_target=None)
    bundle = agent_tools.build_osu_agent_tools(context)
    list_tool = next(tool for tool in bundle.tools if tool.name == "send_osu_bp_list")

    first = await list_tool.ainvoke({"range_text": "1-2"})
    second = await list_tool.ainvoke({"range_text": "1-2"})

    assert "已发送" in first
    assert "不再重复发送" in second
    assert sent == [b"score-list"]


@pytest.mark.asyncio
async def test_send_osu_bp_list_dedup_normalizes_mod_order(monkeypatch):
    from nonebot_plugin_osubot import agent_tools

    scores = [SimpleNamespace(), SimpleNamespace()]

    async def fake_resolve(*args, **kwargs):
        return agent_tools.ResolvedOsuUser(42, "player", "0")

    async def fake_select(*args, **kwargs):
        return scores, scores

    async def fake_list(*args, **kwargs):
        return BytesIO(b"score-list")

    sent = []

    async def fake_send(ctx, image):
        sent.append(image.getvalue())
        return "已发送图片"

    async def fake_active(*args, **kwargs):
        return True

    monkeypatch.setattr(agent_tools, "_resolve_osu_user", fake_resolve)
    monkeypatch.setattr(agent_tools, "select_bp_scores", fake_select)
    monkeypatch.setattr(agent_tools, "draw_pfm", fake_list)
    monkeypatch.setattr(agent_tools, "_send_image", fake_send)
    monkeypatch.setattr(agent_tools, "is_request_active", fake_active)
    context = SimpleNamespace(user_id="12345678", request_id="request-1", session_id="group-1", send_target=None)
    bundle = agent_tools.build_osu_agent_tools(context)
    list_tool = next(tool for tool in bundle.tools if tool.name == "send_osu_bp_list")

    first = await list_tool.ainvoke({"range_text": "1-2", "mods": "HDHR"})
    second = await list_tool.ainvoke({"range_text": "1-2", "mods": "HRHD"})

    assert "已发送" in first
    assert "不再重复发送" in second
    assert sent == [b"score-list"]


def test_score_summaries_filter_cl_mod_as_nm():
    from nonebot_plugin_osubot.agent_tools import _compact_score_summary, _score_to_bp_summary

    score = _make_score()
    score.mods = [SimpleNamespace(acronym="CL")]

    full = _score_to_bp_summary(score, 1)
    compact = _compact_score_summary(score, 1)

    assert full["score"]["mods"] == ["NM"]
    assert compact["mods"] == ["NM"]


@pytest.mark.asyncio
async def test_instructions_contain_bp_analysis_recipe():
    from nonebot_plugin_osubot.agent_tools import build_osu_agent_tools

    context = SimpleNamespace(user_id="12345678")
    bundle = build_osu_agent_tools(context)
    instructions = "\n".join(bundle.instructions)
    tool_names = {tool.name for tool in bundle.tools}

    assert "get_osu_bp_range" in tool_names
    assert "send_osu_firsts" in tool_names
    assert "只要求分析或明确不要发图时跳过发图" in instructions
    assert "调用 send_osu_bp_list 并设 send_image=true" in instructions
    assert "next_start 续读" in instructions
    assert "读到 has_more=false" in instructions
    assert "范围宽度必须 ≤20" in instructions
    assert "最多传 10 个 BP 序号" in instructions
    assert "不要把 BP1/最好成绩误当成榜一" in instructions
    assert "‘最近一天/最近24小时’=`24h`" in instructions
    assert "不要依赖图片或模型的多模态能力" in instructions
    assert "get_osu_bp_range.filters 获取结构化数据" in instructions


def _history_points(count: int = 25):
    return [(3000.0 + i * 20.0, f"2026-01-{(i % 28) + 1:02d}", 1000 - i * 5) for i in range(count)]


class _FakeScalars:
    def all(self):
        return []


class _FakeSession:
    async def scalars(self, *args, **kwargs):
        return _FakeScalars()


class _FakeSessionCM:
    async def __aenter__(self):
        return _FakeSession()

    async def __aexit__(self, *args):
        return False


def _install_history_mocks(monkeypatch, points, include_image=False):
    from nonebot_plugin_osubot import agent_tools

    async def fake_resolve(*args, **kwargs):
        return agent_tools.ResolvedOsuUser(42, "player")

    async def fake_merge(*args, **kwargs):
        return list(points), True

    async def fake_draw(*args, **kwargs):
        return BytesIO(b"history-image")

    sent = []

    async def fake_send(ctx, image):
        sent.append(image.getvalue())
        return "已发送图片"

    monkeypatch.setattr(agent_tools, "_resolve_osu_user", fake_resolve)
    monkeypatch.setattr(agent_tools, "get_session", lambda: _FakeSessionCM())
    monkeypatch.setattr(agent_tools, "merge_osutrack_history", fake_merge)
    monkeypatch.setattr(agent_tools, "draw_history_plot", fake_draw)
    monkeypatch.setattr(agent_tools, "_send_image", fake_send)
    return sent


@pytest.mark.asyncio
async def test_send_osu_history_returns_structured_data(monkeypatch):
    from nonebot_plugin_osubot import agent_tools

    points = _history_points(25)
    sent = _install_history_mocks(monkeypatch, points)
    context = SimpleNamespace(user_id="12345678", send_target=None)
    bundle = agent_tools.build_osu_agent_tools(context)
    history_tool = next(tool for tool in bundle.tools if tool.name == "send_osu_history")

    raw = await history_tool.ainvoke({"day": 0})
    result = json.loads(raw)

    assert isinstance(raw, str)
    assert result["status"] == "sent"
    assert result["player"] == "player"
    assert result["mode"] == "osu"
    history = result["history"]
    assert history["points"] == 25
    assert history["span"] == {"from": points[0][1], "to": points[-1][1]}
    assert history["pp"]["first"] == 3000.0
    assert history["pp"]["last"] == 3480.0
    assert history["pp"]["change"] == 480.0
    assert history["rank"]["first"] == 1000
    assert history["rank"]["last"] == 880
    assert history["rank"]["best"] == 880
    assert history["rank"]["delta"] == -120
    assert history["rank"]["gain"] == 120
    assert len(history["recent"]) == 20
    assert sent == [b"history-image"]


@pytest.mark.asyncio
async def test_send_osu_history_include_image_attaches_block(monkeypatch):
    from nonebot_plugin_osubot import agent_tools

    points = _history_points(5)
    sent = _install_history_mocks(monkeypatch, points)
    context = SimpleNamespace(user_id="12345678", send_target=None)
    bundle = agent_tools.build_osu_agent_tools(context)
    history_tool = next(tool for tool in bundle.tools if tool.name == "send_osu_history")

    raw = await history_tool.ainvoke({"day": 0, "include_image_for_analysis": True})

    assert isinstance(raw, list)
    assert raw[0]["type"] == "text"
    assert json.loads(raw[0]["text"])["status"] == "sent"
    assert raw[1]["type"] == "image_url"
    assert raw[1]["image_url"]["url"].startswith("data:image/png;base64,")
    assert sent == [b"history-image"]


@pytest.mark.asyncio
async def test_send_osu_recommend_returns_structured_data(monkeypatch):
    from nonebot_plugin_osubot import agent_tools
    from nonebot_plugin_osubot.schema.alphaosu import RecommendData, RecommendItem, RecommendSection

    recommend_data = RecommendData(
        player_id=42,
        mode="osu",
        target="mixed",
        recommendations=[
            RecommendItem(
                map_id=101,
                mod=0,
                mod_str="NM",
                stars=5.2,
                pred_pp=320.5,
                pred_acc=98.3,
                final_score=100,
                title="artist - song [Insane]",
                beatmapset_id=10,
                url="https://osu.ppy.sh/b/101",
            ),
            RecommendItem(
                map_id=102,
                mod=8,
                mod_str="HD",
                stars=5.8,
                pred_pp=350.0,
                pred_acc=97.5,
                final_score=100,
                title="artist2 - song2 [Another]",
                beatmapset_id=11,
                url=None,
            ),
        ],
        sections=[
            RecommendSection(
                key="overall",
                title="综合推荐",
                items=[
                    RecommendItem(
                        map_id=i,
                        mod=0,
                        mod_str="NM",
                        stars=4.0,
                        pred_pp=200.0,
                        pred_acc=99.0,
                        final_score=100,
                        title=f"artist - song{i} [Hard]",
                        beatmapset_id=i,
                        url=None,
                    )
                    for i in range(103, 107)
                ],
            ),
        ],
    )
    sent = []

    async def fake_resolve(*args, **kwargs):
        return agent_tools.ResolvedOsuUser(42, "player")

    async def fake_recommend(*args, **kwargs):
        assert kwargs["filters"].max_length == 180
        assert kwargs["filters"].mods == ["NM"]
        return recommend_data

    async def fake_draw(*args, **kwargs):
        return BytesIO(b"recommend-image")

    async def fake_send(ctx, image):
        sent.append(image.getvalue())
        return "已发送图片"

    monkeypatch.setattr(agent_tools, "_resolve_osu_user", fake_resolve)
    monkeypatch.setattr(agent_tools, "get_recommend", fake_recommend)
    monkeypatch.setattr(agent_tools, "draw_recommend", fake_draw)
    monkeypatch.setattr(agent_tools, "_send_image", fake_send)
    context = SimpleNamespace(user_id="12345678", send_target=None)
    bundle = agent_tools.build_osu_agent_tools(context)
    recommend_tool = next(tool for tool in bundle.tools if tool.name == "send_osu_recommend")

    schema = recommend_tool.args_schema.model_json_schema()
    assert "filters" in schema["properties"]
    raw = await recommend_tool.ainvoke({"target": "mixed", "filters": {"max_length": 180, "mods": ["NM"]}})
    result = json.loads(raw)

    assert isinstance(raw, str)
    assert result["status"] == "sent"
    assert result["player"] == "player"
    assert result["mode"] == "osu"
    recommend = result["recommend"]
    assert recommend["target"] == "mixed"
    assert len(recommend["recommendations"]) == 2
    assert recommend["recommendations"][0]["title"] == "artist - song [Insane]"
    assert recommend["recommendations"][0]["pred_pp"] == 320.5
    assert recommend["recommendations"][0]["mod"] == "NM"
    assert recommend["sections"][0]["title"] == "综合推荐"
    assert recommend["sections"][0]["count"] == 4
    assert len(recommend["sections"][0]["top"]) == 3
    assert sent == [b"recommend-image"]


@pytest.mark.asyncio
async def test_send_osu_bp_analysis_returns_structured_data(monkeypatch):
    from nonebot_plugin_osubot import agent_tools

    bpa_data = {
        "stats": {
            "profile_pp": 1357.65,
            "weighted_pp": 1000.0,
            "total_pp": 1200.0,
            "bp_count": 50,
            "avg_acc": 98.5,
            "avg_stars": 6.2,
            "avg_bpm": 180.0,
            "top_mod": "HD",
            "top_mapper": "mapper",
        },
        "star_scatter": [
            {"name": "XH", "color": "#c7eaf5", "data": [[6.0, 300.0], [6.5, 320.0]]},
            {"name": "A", "color": "#84d61c", "data": [[7.0, 250.0]]},
            {"name": "D", "color": "#f55757", "data": []},
        ],
        "mod_pp_ls": [{"name": "HD", "value": 500.0}, {"name": "DT", "value": 300.0}],
        "mapper_pp_ls": [{"name": "mapper", "value": 800.0}],
        "pp_ls": [],
        "length_ls": [],
        "acc_ls": [],
        "bpm_ls": [],
        "date_ls": [],
    }
    sent = []

    async def fake_resolve(*args, **kwargs):
        return agent_tools.ResolvedOsuUser(42, "player")

    async def fake_scores(*args, **kwargs):
        return [SimpleNamespace(mods=[SimpleNamespace(acronym="HD")], beatmap=None)]

    async def fake_bpa(scores, source, *, user_id, mode):
        assert (user_id, mode, source) == (42, "osu", "osu")
        return bpa_data

    async def fake_draw(*args, **kwargs):
        return BytesIO(b"bpa-image")

    async def fake_send(ctx, image):
        sent.append(image.getvalue())
        return "已发送图片"

    monkeypatch.setattr(agent_tools, "_resolve_osu_user", fake_resolve)
    monkeypatch.setattr(agent_tools, "get_user_scores", fake_scores)
    monkeypatch.setattr(agent_tools, "cal_score_info", lambda is_lazer, score, source: score)
    monkeypatch.setattr(agent_tools, "build_bpa_data", fake_bpa)
    monkeypatch.setattr(agent_tools, "draw_bpa_plot", fake_draw)
    monkeypatch.setattr(agent_tools, "_send_image", fake_send)
    context = SimpleNamespace(user_id="12345678", send_target=None)
    bundle = agent_tools.build_osu_agent_tools(context)
    bpa_tool = next(tool for tool in bundle.tools if tool.name == "send_osu_bp_analysis")

    raw = await bpa_tool.ainvoke({})
    result = json.loads(raw)

    assert isinstance(raw, str)
    assert result["status"] == "sent"
    assert result["player"] == "player"
    assert result["mode"] == "osu"
    bpa = result["bpa"]
    assert bpa["stats"]["profile_pp"] == 1357.65
    assert bpa["stats"]["weighted_pp"] == 1000.0
    assert bpa["stats"]["top_mod"] == "HD"
    ranks = bpa["rank_distribution"]
    assert [item["rank"] for item in ranks] == ["XH", "A"]
    assert ranks[0]["count"] == 2
    assert ranks[0]["avg_stars"] == 6.25
    assert ranks[0]["avg_pp"] == 310.0
    assert bpa["mod_pp_contribution"] == [{"name": "HD", "value": 500.0}, {"name": "DT", "value": 300.0}]
    assert bpa["top_mappers"] == [{"name": "mapper", "value": 800.0}]
    assert sent == [b"bpa-image"]


def _match_history_data():
    return {
        "match_id": "12345",
        "title": "Lobby vs Match",
        "team_type": "team-vs",
        "is_team": True,
        "red_name": "红队",
        "blue_name": "蓝队",
        "red_wins": 2,
        "blue_wins": 1,
        "game_count": 3,
        "player_count": 6,
        "team_size": 3,
        "duration": 2400,
        "time_range": "2026/01/01 12:00—13:00",
        "complete": True,
        "games": [
            {
                "index": 1,
                "map_id": 101,
                "title": "song",
                "version": "Insane",
                "creator": "mapper",
                "cover": "",
                "stars": 5.5,
                "winner": "red",
                "red_score": 300,
                "blue_score": 200,
                "players": [
                    {
                        "user_id": 1,
                        "name": "alice",
                        "avatar": "",
                        "team": "red",
                        "score": 100,
                        "accuracy": 98.5,
                        "combo": 500,
                        "mods": ["HD"],
                    },
                    {
                        "user_id": 2,
                        "name": "bob",
                        "avatar": "",
                        "team": "blue",
                        "score": 90,
                        "accuracy": 97.0,
                        "combo": 400,
                        "mods": [],
                    },
                ],
                "red_players": [],
                "blue_players": [],
            }
        ],
    }


def _match_rating_data():
    return {
        "match_id": "12345",
        "title": "Lobby vs Match",
        "time_range": "2026/01/01 12:00—13:00",
        "team_type": "team-vs",
        "algorithm": "OSUPLUS",
        "game_count": 3,
        "player_count": 2,
        "players": [
            {
                "rank": 1,
                "name": "alice",
                "team": "red",
                "rating": 2.34,
                "total_score": 5000,
                "average_score": 1666.67,
                "wins": 2,
                "losses": 1,
                "played": 3,
                "win_rate": 0.6667,
                "record_text": "2W—1L · 66.7%",
            },
            {
                "rank": 2,
                "name": "bob",
                "team": "blue",
                "rating": 1.2,
                "total_score": 3000,
                "average_score": 1000.0,
                "wins": 1,
                "losses": 2,
                "played": 3,
                "win_rate": 0.3333,
                "record_text": "1W—2L · 33.3%",
            },
        ],
        "mvp": {
            "rank": 1,
            "name": "alice",
            "team": "red",
            "rating": 2.34,
            "total_score": 5000,
            "average_score": 1666.67,
            "wins": 2,
            "losses": 1,
            "played": 3,
            "win_rate": 0.6667,
            "record_text": "2W—1L · 66.7%",
        },
        "max_top1_count": 0,
        "max_total_score": 5000,
        "average_rating": 1.77,
        "red_name": "红队",
        "blue_name": "蓝队",
        "red_wins": 2,
        "blue_wins": 1,
        "red_players": [],
        "blue_players": [],
        "team_size": 3,
    }


@pytest.mark.asyncio
async def test_send_osu_match_history_returns_structured_data(monkeypatch):
    from nonebot_plugin_osubot import agent_tools

    sent = []

    async def fake_draw(*args, **kwargs):
        assert kwargs.get("return_data") is True
        return BytesIO(b"match-image"), _match_history_data()

    async def fake_send(ctx, image):
        sent.append(image.getvalue())
        return "已发送图片"

    monkeypatch.setattr(agent_tools, "draw_match_history", fake_draw)
    monkeypatch.setattr(agent_tools, "_send_image", fake_send)
    context = SimpleNamespace(user_id="12345678", send_target=None)
    bundle = agent_tools.build_osu_agent_tools(context)
    match_tool = next(tool for tool in bundle.tools if tool.name == "send_osu_match_history")

    raw = await match_tool.ainvoke({"match_id": "12345"})
    result = json.loads(raw)

    assert isinstance(raw, str)
    assert result["status"] == "sent"
    match = result["match"]
    assert match["title"] == "Lobby vs Match"
    assert match["red_wins"] == 2
    assert match["blue_wins"] == 1
    assert match["game_count"] == 3
    assert match["team_size"] == 3
    game = match["games"][0]
    assert game["map"] == "song [Insane]"
    assert game["winner"] == "red"
    assert game["red_score"] == 300
    assert game["mvp"]["name"] == "alice"
    assert game["mvp"]["accuracy"] == 98.5
    assert game["mvp"]["mods"] == ["HD"]
    assert sent == [b"match-image"]


@pytest.mark.asyncio
async def test_send_osu_match_rating_returns_structured_data(monkeypatch):
    from nonebot_plugin_osubot import agent_tools

    sent = []

    async def fake_draw(*args, **kwargs):
        assert kwargs.get("return_data") is True
        return BytesIO(b"rating-image"), _match_rating_data()

    async def fake_send(ctx, image):
        sent.append(image.getvalue())
        return "已发送图片"

    monkeypatch.setattr(agent_tools, "draw_rating", fake_draw)
    monkeypatch.setattr(agent_tools, "_send_image", fake_send)
    context = SimpleNamespace(user_id="12345678", send_target=None)
    bundle = agent_tools.build_osu_agent_tools(context)
    rating_tool = next(tool for tool in bundle.tools if tool.name == "send_osu_match_rating")

    raw = await rating_tool.ainvoke({"match_id": "12345"})
    result = json.loads(raw)

    assert isinstance(raw, str)
    assert result["status"] == "sent"
    rating = result["rating"]
    assert rating["algorithm"] == "OSUPLUS"
    assert rating["average_rating"] == 1.77
    assert rating["red_wins"] == 2
    assert rating["mvp"]["name"] == "alice"
    assert rating["mvp"]["rating"] == 2.34
    assert rating["mvp"]["win_rate"] == 66.67
    assert len(rating["players"]) == 2
    assert rating["players"][0]["wins"] == 2
    assert rating["players"][0]["losses"] == 1
    assert "top1_rate" not in rating["players"][0]
    assert sent == [b"rating-image"]


@pytest.mark.asyncio
async def test_draw_preview_uses_unified_renderer_for_catch(monkeypatch):
    from nonebot_plugin_osubot import agent_tools

    calls = []

    async def fake_osu_api(project: str, **kwargs):
        assert project == "map"
        assert kwargs == {"map_id": 123}
        return {"beatmapset_id": 456, "mode_int": 2}

    async def fake_render_preview(bid, sid, mode, **kwargs):
        calls.append((bid, sid, mode, kwargs))
        return b"native-catch-preview"

    monkeypatch.setattr(agent_tools, "osu_api", fake_osu_api)
    monkeypatch.setattr(agent_tools, "render_preview", fake_render_preview, raising=False)
    assert not hasattr(agent_tools, "draw_cath_preview")

    image, extra_text = await agent_tools._draw_preview("123", "2", "", False)

    assert image == b"native-catch-preview"
    assert extra_text is None
    assert calls == [
        (
            123,
            456,
            2,
            {
                "fmt": "png",
                "mods": [],
                "source_mode": 2,
                "full_image": False,
            },
        )
    ]


def test_match_player_summary_includes_top1_rate_for_head_to_head():
    from nonebot_plugin_osubot.agent_tools import _match_player_summary

    player = {
        "rank": 1,
        "name": "carol",
        "team": "none",
        "rating": 3.0,
        "total_score": 1000,
        "average_score": 500,
        "played": 4,
        "top1_count": 3,
        "top1_rate": 0.75,
    }
    summary = _match_player_summary(player)

    assert summary["top1_rate"] == 75.0
    assert "wins" not in summary
    assert "win_rate" not in summary


@pytest.fixture
def replay_agent(monkeypatch, tmp_path):
    from nonebot_plugin_osubot import agent_tools
    from nonebot_plugin_osubot.draw.replay import ReplayPreview

    output = tmp_path / "replay.png"
    output.write_bytes(b"replay-image")
    replay_info = {
        "player": "player",
        "rulesetId": 3,
        "state": {"accuracy": 0.98, "max_combo": 123, "statistics": {"great": 99, "miss": 1}},
    }
    renderer = AsyncMock(return_value=ReplayPreview(output, replay_info, {"meta-data": {"title": "song"}}))
    resolve = AsyncMock(return_value=agent_tools.ResolvedOsuUser(42, "player", "3"))
    send = AsyncMock()
    monkeypatch.setattr(agent_tools, "render_replay_with_core", renderer)
    monkeypatch.setattr(agent_tools, "_resolve_osu_user", resolve)
    monkeypatch.setattr(agent_tools.UniMessage, "send", send)
    context = SimpleNamespace(user_id="12345678", request_id=None, bot_id="bot", event=None, send_target="target")
    bundle = agent_tools.build_osu_agent_tools(context)
    replay_tool = next(item for item in bundle.tools if item.name == "send_osu_replay_analysis")
    return SimpleNamespace(
        module=agent_tools,
        tool=replay_tool,
        renderer=renderer,
        resolve=resolve,
        send=send,
        context=context,
        bundle=bundle,
        preview=renderer.return_value,
    )


def test_replay_tool_exposes_options_and_analysis_instructions(replay_agent):
    properties = replay_agent.tool.args_schema.model_json_schema()["properties"]
    assert properties["send_media"]["default"] is True
    assert properties["include_fails"]["default"] is False
    assert "查询当前发言用户时必须省略" in properties["target_user_id"]["description"]
    assert "source" not in properties
    instructions = "\n".join(replay_agent.bundle.instructions)
    assert "send_osu_replay_analysis" in instructions
    assert "最近一条已通过成绩" in instructions
    assert "不要编造数据中没有" in instructions


@pytest.mark.asyncio
async def test_replay_tool_defaults_to_bound_user_mode_and_recent_pass(replay_agent):
    result = json.loads(await replay_agent.tool.ainvoke({}))

    replay_agent.resolve.assert_awaited_once_with(replay_agent.context, None, "osu", None)
    options = replay_agent.renderer.call_args.kwargs
    assert options["user"] == "42"
    assert options["mode"] == "mania"
    assert options["include_fails"] is False
    assert options["score_select"] is None
    assert result["status"] == "sent"
    assert result["media_sent"] is True
    assert result["replay"]["state"]["statistics"]["miss"] == 1
    assert "98.00%" in result["summary"]
    replay_agent.send.assert_awaited_once_with(target="target")


@pytest.mark.asyncio
@pytest.mark.parametrize("score_id", ["123", "https://osu.ppy.sh/scores/123"])
async def test_replay_tool_accepts_score_id_and_link_without_binding(replay_agent, score_id):
    result = json.loads(await replay_agent.tool.ainvoke({"score_id": score_id, "send_media": False}))

    replay_agent.resolve.assert_not_awaited()
    assert replay_agent.renderer.call_args.kwargs["score_id"] == "123"
    assert replay_agent.renderer.call_args.kwargs["user"] is None
    assert replay_agent.renderer.call_args.kwargs["mode"] is None
    assert result["status"] == "ok"
    assert result["media_sent"] is False
    assert result["replay"]["state"]["accuracy"] == 0.98
    replay_agent.send.assert_not_awaited()


@pytest.mark.asyncio
async def test_replay_tool_passes_player_target_mode_fail_and_clip_options(replay_agent):
    result = json.loads(
        await replay_agent.tool.ainvoke(
            {
                "username": "peppy",
                "target_user_id": "998877",
                "beatmap_id": "123",
                "mode": "catch",
                "score_select": "recent",
                "include_fails": True,
                "format": "gif",
                "times": "30",
                "duration": 5,
            }
        )
    )

    replay_agent.resolve.assert_awaited_once_with(replay_agent.context, "peppy", "osu", "998877")
    options = replay_agent.renderer.call_args.kwargs
    assert options["bid"] == "123"
    assert options["mode"] == "fruits"
    assert options["score_select"] == "recent"
    assert options["include_fails"] is True
    assert options["fmt"] == "gif"
    assert options["times"] == "30"
    assert options["duration"] == 5
    assert result["status"] == "sent"


@pytest.mark.asyncio
async def test_replay_tool_sends_video_with_default_ten_second_clip(replay_agent, monkeypatch):
    video_path = replay_agent.preview.path.with_suffix(".mp4")
    video_path.write_bytes(b"video")
    replay_agent.preview.path = video_path
    video = MagicMock(wraps=replay_agent.module.UniMessage.video)
    monkeypatch.setattr(replay_agent.module.UniMessage, "video", video)

    result = json.loads(await replay_agent.tool.ainvoke({"score_id": "123", "format": "mp4"}))

    options = replay_agent.renderer.call_args.kwargs
    assert options["times"] == "0"
    assert options["duration"] == 10
    video.assert_called_once_with(raw=b"video", name="replay.mp4")
    assert result["status"] == "sent"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "arguments",
    [
        {"score_id": "123", "username": "peppy"},
        {"score_id": "123", "mode": "mania"},
        {"score_id": "https://osu.ppy.sh/scores/osu/123"},
        {"score_select": "best"},
        {"score_select": "best", "beatmap_id": "123", "include_fails": True},
        {"format": "gif", "duration": 31},
        {"format": "mp4", "times": "0+30"},
    ],
)
async def test_replay_tool_rejects_invalid_requests_before_rendering(replay_agent, arguments):
    result = json.loads(await replay_agent.tool.ainvoke(arguments))

    assert result["status"] == "failed"
    replay_agent.renderer.assert_not_awaited()
    replay_agent.send.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize("expired_after_render", [False, True])
async def test_replay_tool_does_not_send_for_expired_request(replay_agent, monkeypatch, expired_after_render):
    replay_agent.context.request_id = "request"
    active = AsyncMock(side_effect=[True, False] if expired_after_render else [False])
    monkeypatch.setattr(replay_agent.module, "_is_context_request_active", active)

    result = json.loads(await replay_agent.tool.ainvoke({"score_id": "123"}))

    assert result["status"] == "expired"
    assert replay_agent.renderer.await_count == int(expired_after_render)
    replay_agent.send.assert_not_awaited()


@pytest.mark.asyncio
async def test_replay_tool_reports_missing_replay_without_sending(replay_agent):
    from nonebot_plugin_osubot.draw.core_preview import CorePreviewError

    replay_agent.renderer.side_effect = CorePreviewError("no replay available")
    result = json.loads(await replay_agent.tool.ainvoke({"score_id": "123"}))

    assert result["status"] == "failed"
    assert "no replay available" in result["message"]
    replay_agent.send.assert_not_awaited()


@pytest.mark.asyncio
async def test_agent_help_lists_replay_topic(replay_agent):
    help_tool = next(item for item in replay_agent.bundle.tools if item.name == "get_osubot_command_help")
    assert "replay" in help_tool.description
    assert "/回放分析" in await help_tool.ainvoke({"topic": "replay"})


@pytest.mark.asyncio
async def test_replay_tool_reads_uploaded_file_without_account_lookup(replay_agent, monkeypatch):
    uploaded = AsyncMock(return_value=replay_agent.preview)
    replay_agent.context.bot = object()
    replay_agent.context.event = object()
    monkeypatch.setattr(replay_agent.module, "analyse_replay_upload", uploaded)
    result = json.loads(
        await replay_agent.tool.ainvoke({"use_uploaded_replay": True, "send_media": False, "format": "png"})
    )

    assert result["status"] == "ok"
    assert result["replay"]["player"] == "player"
    replay_agent.resolve.assert_not_awaited()
    replay_agent.renderer.assert_not_awaited()
    uploaded.assert_awaited_once()
    assert uploaded.call_args.args[:2] == (replay_agent.context.bot, replay_agent.context.event)
    assert uploaded.call_args.args[2].fmt == "png"


@pytest.mark.asyncio
@pytest.mark.parametrize("arguments", [{"score_id": "123"}, {"mode": "mania"}, {"username": "peppy"}])
async def test_uploaded_replay_tool_rejects_online_source_options(replay_agent, arguments):
    result = json.loads(await replay_agent.tool.ainvoke({"use_uploaded_replay": True, **arguments}))
    assert result["status"] == "failed"
    replay_agent.resolve.assert_not_awaited()
    replay_agent.renderer.assert_not_awaited()
