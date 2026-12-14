"""Tests for recommend matcher (mayumi.xyz API)"""

import base64
import pytest
from httpx import Response
from unittest.mock import AsyncMock, patch
import nonebot
from nonebot.adapters.onebot.v11 import Adapter as OnebotV11Adapter, Bot, Message, MessageSegment
from nonebug import App

from fake import fake_group_message_event_v11
from utils import make_mock_session, make_mock_user, patch_session

UTILS_MODULE = "nonebot_plugin_osubot.matcher.utils"
RECOMMEND_MODULE = "nonebot_plugin_osubot.matcher.recommend"

FAKE_RECOMMEND_IMG = b"FAKE_RECOMMEND_IMAGE"


@pytest.fixture(autouse=True)
def clear_recommendation_cache(app):
    from nonebot_plugin_osubot.recommendation_response_cache import response_cache

    response_cache.values.clear()


def text_msg(event, text: str) -> Message:
    return Message([MessageSegment.reply(event.message_id), MessageSegment.text(text)])


def img_msg(event, raw: bytes) -> Message:
    return Message(
        [
            MessageSegment.reply(event.message_id),
            MessageSegment.image(file=f"base64://{base64.b64encode(raw).decode()}"),
        ]
    )


def make_recommend_data(player_id=3162675, mode="taiko", count=3):
    """构造 RecommendData mock 对象"""
    from nonebot_plugin_osubot.schema.alphaosu import RecommendData, RecommendItem

    items = [
        RecommendItem(
            map_id=4571494 + i,
            mod=0,
            mod_str="NM",
            stars=4.0 + i * 0.1,
            pred_pp=160.0 + i * 5,
            pred_acc=98.0 + i * 0.1,
            final_score=155.0 + i * 3,
            title=f"Test Song {i} [Oni]",
            beatmapset_id=1927114 + i,
        )
        for i in range(count)
    ]
    return RecommendData(player_id=player_id, mode=mode, recommendations=items)


def recommend_response(status_code: int = 200) -> Response:
    return Response(
        status_code,
        json={
            "player_id": 3162675,
            "mode": "taiko",
            "target": "mixed",
            "items": [
                {
                    "beatmap_id": 4571494,
                    "beatmapset_id": 1927114,
                    "mods": "NM",
                    "stars": 4.2,
                    "pred_pp": 165.0,
                    "pred_acc": 98.2,
                    "ranking_score": 160.0,
                    "artist": "Test Artist",
                    "title": "Test Song",
                    "version": "Oni",
                }
            ],
            "sections": [],
        },
    )


@pytest.mark.asyncio
async def test_recommend_api_retries_transient_server_error(app: App):
    from nonebot_plugin_osubot.api import get_recommend

    client = AsyncMock()
    client.post.side_effect = [recommend_response(503), recommend_response()]

    with (
        patch("nonebot_plugin_osubot.api.network_manager.get_client", new=AsyncMock(return_value=client)),
        patch("nonebot_plugin_osubot.api.asyncio.sleep", new=AsyncMock()) as sleep,
    ):
        data = await get_recommend(3162675, 1)

    assert len(data.recommendations or []) == 1
    assert client.post.await_count == 2
    request = client.post.call_args
    assert request.args[0].endswith("/recommend/personal/jobs")
    assert request.kwargs["json"]["mode"] == "taiko"
    assert request.kwargs["json"]["target"] == "balanced"
    assert request.kwargs["json"]["include_converts"] is True
    sleep.assert_awaited_once_with(1.0)


@pytest.mark.asyncio
async def test_recommend_api_stops_after_repeated_server_errors(app: App):
    from nonebot_plugin_osubot.api import get_recommend
    from nonebot_plugin_osubot.exceptions import NetworkError

    client = AsyncMock()
    client.post.side_effect = [recommend_response(500), recommend_response(502), recommend_response(503)]

    with (
        patch("nonebot_plugin_osubot.api.network_manager.get_client", new=AsyncMock(return_value=client)),
        patch("nonebot_plugin_osubot.api.asyncio.sleep", new=AsyncMock()) as sleep,
        pytest.raises(NetworkError, match="推荐服务繁忙"),
    ):
        await get_recommend(3162675, 1)

    assert client.post.await_count == 3
    assert sleep.await_count == 2


# ============================================================
# 未绑定账号
# ============================================================


@pytest.mark.asyncio
async def test_recommend_not_bound(app: App):
    """/推荐 未绑定账号 → 回复绑定提示"""
    try:
        from nonebot_plugin_osubot.matcher.recommend import recommend
    except ImportError:
        pytest.skip()

    session = make_mock_session()
    session.scalar.return_value = None

    event = fake_group_message_event_v11(message=Message("/推荐"))

    with patch_session(UTILS_MODULE, session):
        async with app.test_matcher(recommend) as ctx:
            adapter = nonebot.get_adapter(OnebotV11Adapter)
            bot = ctx.create_bot(base=Bot, adapter=adapter)
            ctx.receive_event(bot, event)
            ctx.should_call_send(
                event,
                text_msg(event, "该账号尚未绑定，请输入 /bind 用户名 绑定账号"),
                result={"message_id": 1},
            )
            ctx.should_finished()


# ============================================================
# API 返回空推荐列表
# ============================================================


@pytest.mark.asyncio
async def test_recommend_empty_list(app: App):
    """/推荐 API 返回空列表 → 回复暂无推荐"""
    try:
        from nonebot_plugin_osubot.matcher.recommend import recommend
        from nonebot_plugin_osubot.schema.alphaosu import RecommendData
    except ImportError:
        pytest.skip()

    session = make_mock_session()
    session.scalar.return_value = make_mock_user(osu_id=3162675, osu_mode=1)

    empty_data = RecommendData(player_id=3162675, mode="taiko", recommendations=[])

    event = fake_group_message_event_v11(message=Message("/推荐"))

    with patch_session(UTILS_MODULE, session):
        with patch(f"{RECOMMEND_MODULE}.get_recommend", new=AsyncMock(return_value=empty_data)):
            async with app.test_matcher(recommend) as ctx:
                adapter = nonebot.get_adapter(OnebotV11Adapter)
                bot = ctx.create_bot(base=Bot, adapter=adapter)
                ctx.receive_event(bot, event)
                ctx.should_call_send(
                    event,
                    text_msg(event, "暂时没有找到符合条件的推荐谱面，可以换一种推荐目标后再试。"),
                    result={"message_id": 1},
                )


@pytest.mark.asyncio
async def test_recommend_keeps_supported_targets_and_ignores_legacy_farm_items(app: App):
    from nonebot_plugin_osubot import api
    from nonebot_plugin_osubot.matcher.recommend import RECOMMEND_TARGET_ALIASES

    for alias in ("farm", "吃分", "刷分", "pp", "涨pp"):
        assert alias not in RECOMMEND_TARGET_ALIASES
        assert api._recommend_target(alias) == "mixed"
    assert {api._recommend_target(key) for key in ("综合", "高难", "练习")} == {"mixed", "peak", "style"}

    response = recommend_response().json()
    valid = response["items"][0]
    retired = dict(valid, beatmap_id=2, target="farm")
    response["items"].append(retired)
    response["sections"] = [
        {"key": "overall", "title": "综合推荐", "items": [valid, retired]},
        {"key": "farm", "title": "刷分推荐", "items": [dict(valid, beatmap_id=3)]},
    ]
    with patch.object(api, "_request_recommend", AsyncMock(return_value=Response(200, json=response))) as request:
        data = await api.get_recommend(3162675, 1, "farm")
    assert request.call_args.kwargs["params"]["target"] == "balanced"
    assert [item.map_id for item in data.recommendations] == [4571494]
    assert [section.key for section in data.sections] == ["overall"]
    assert [item.map_id for item in data.sections[0].items] == [4571494]
    item = data.recommendations[0]
    assert (item.song_title, item.artist, item.version) == ("Test Song", "Test Artist", "Oni")
    assert item.title == "Test Artist - Test Song [Oni]"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("mode", "reason", "filters", "message"),
    [
        (
            2,
            "insufficient_reference_players",
            {},
            "能和你的 CTB 最佳成绩匹配、又有历史成绩可供参考的玩家太少，暂时无法推荐谱面。",
        ),
        (2, "no_supported_peer_maps", {}, "找到了和你有共同 BP 的玩家，但他们的历史成绩还不足以支持这次谱面推荐。"),
        (1, "insufficient_comparable_scores", {}, "太鼓 推荐需要至少 5 条可比较的最佳成绩，目前可用的记录还不够。"),
        (
            3,
            "insufficient_key_history",
            {"key_counts": [7]},
            "本次 Mania 7K 推荐缺少同键数的可比成绩，暂时无法判断适合你的谱面。",
        ),
        (
            3,
            "no_recommendation_from_peer_maps",
            {"key_count": 4},
            "找到了可供参考的玩家成绩，但在这些谱面里，暂时没有选出适合本次 Mania 4K 推荐的图。",
        ),
        (0, "insufficient_bp_opportunity", {}, "已评估的候选谱面都没有达到本次推荐所需的上分条件。"),
        (0, "unknown_reason", {}, "暂时没有找到符合条件的推荐谱面，可以换一种推荐目标后再试。"),
    ],
)
async def test_recommend_empty_reason(app: App, mode, reason, filters, message):
    from nonebot_plugin_osubot.matcher.recommend import recommend

    session = make_mock_session()
    session.scalar.return_value = make_mock_user(osu_id=31127143, osu_mode=mode)
    event = fake_group_message_event_v11(message=Message("/推荐"))
    response = Response(200, json={"items": [], "empty_reason": reason, "applied_request": filters})
    with (
        patch_session(UTILS_MODULE, session),
        patch("nonebot_plugin_osubot.api._request_recommend", return_value=response),
    ):
        async with app.test_matcher(recommend) as ctx:
            bot = ctx.create_bot(base=Bot, adapter=nonebot.get_adapter(OnebotV11Adapter))
            ctx.receive_event(bot, event)
            ctx.should_call_send(
                event,
                text_msg(event, message),
                result={"message_id": 1},
            )


@pytest.mark.asyncio
async def test_recommend_detail_response(app: App):
    """/推荐 API 返回 detail（不在模型中）→ 回复暂无推荐"""
    try:
        from nonebot_plugin_osubot.matcher.recommend import recommend
        from nonebot_plugin_osubot.schema.alphaosu import RecommendData
    except ImportError:
        pytest.skip()

    session = make_mock_session()
    session.scalar.return_value = make_mock_user(osu_id=114514, osu_mode=0)

    detail_data = RecommendData(detail="该玩家不在模型中，暂无推荐")

    event = fake_group_message_event_v11(message=Message("/recommend"))

    with patch_session(UTILS_MODULE, session):
        with patch(f"{RECOMMEND_MODULE}.get_recommend", new=AsyncMock(return_value=detail_data)):
            async with app.test_matcher(recommend) as ctx:
                adapter = nonebot.get_adapter(OnebotV11Adapter)
                bot = ctx.create_bot(base=Bot, adapter=adapter)
                ctx.receive_event(bot, event)
                ctx.should_call_send(
                    event,
                    text_msg(event, "暂时没有找到符合条件的推荐谱面，可以换一种推荐目标后再试。"),
                    result={"message_id": 1},
                )


# ============================================================
# 正常推荐（taiko 模式）
# ============================================================


@pytest.mark.asyncio
async def test_recommend_success_taiko(app: App):
    """/推荐 taiko模式 成功 → 发送推荐图片"""
    try:
        from nonebot_plugin_osubot.matcher.recommend import recommend
    except ImportError:
        pytest.skip()

    session = make_mock_session()
    session.scalar.return_value = make_mock_user(osu_id=3162675, osu_mode=1)

    recommend_data = make_recommend_data(mode="taiko", count=5)

    event = fake_group_message_event_v11(message=Message("/推荐"))

    with patch_session(UTILS_MODULE, session):
        with patch(f"{RECOMMEND_MODULE}.get_recommend", new=AsyncMock(return_value=recommend_data)):
            with patch(f"{RECOMMEND_MODULE}.draw_recommend", new=AsyncMock(return_value=FAKE_RECOMMEND_IMG)):
                async with app.test_matcher(recommend) as ctx:
                    adapter = nonebot.get_adapter(OnebotV11Adapter)
                    bot = ctx.create_bot(base=Bot, adapter=adapter)
                    ctx.receive_event(bot, event)
                    ctx.should_call_send(
                        event,
                        img_msg(event, FAKE_RECOMMEND_IMG),
                        result={"message_id": 1},
                    )


# ============================================================
# 正常推荐（osu 模式）
# ============================================================


@pytest.mark.asyncio
async def test_recommend_success_osu(app: App):
    """/recommend osu模式 成功 → 发送推荐图片"""
    try:
        from nonebot_plugin_osubot.matcher.recommend import recommend
    except ImportError:
        pytest.skip()

    session = make_mock_session()
    session.scalar.return_value = make_mock_user(osu_id=114514, osu_mode=0)

    recommend_data = make_recommend_data(player_id=114514, mode="osu", count=10)

    event = fake_group_message_event_v11(message=Message("/recommend"))

    with patch_session(UTILS_MODULE, session):
        with patch(f"{RECOMMEND_MODULE}.get_recommend", new=AsyncMock(return_value=recommend_data)):
            with patch(f"{RECOMMEND_MODULE}.draw_recommend", new=AsyncMock(return_value=FAKE_RECOMMEND_IMG)):
                async with app.test_matcher(recommend) as ctx:
                    adapter = nonebot.get_adapter(OnebotV11Adapter)
                    bot = ctx.create_bot(base=Bot, adapter=adapter)
                    ctx.receive_event(bot, event)
                    ctx.should_call_send(
                        event,
                        img_msg(event, FAKE_RECOMMEND_IMG),
                        result={"message_id": 1},
                    )


# ============================================================
# 网络错误
# ============================================================


@pytest.mark.asyncio
async def test_recommend_network_error(app: App):
    """/推荐 get_recommend 抛出网络异常 → 回复错误信息"""
    try:
        from nonebot_plugin_osubot.matcher.recommend import recommend
        from nonebot_plugin_osubot.exceptions import NetworkError
    except ImportError:
        pytest.skip()

    session = make_mock_session()
    session.scalar.return_value = make_mock_user(osu_id=3162675, osu_name="TestPlayer", osu_mode=1)

    event = fake_group_message_event_v11(message=Message("/推荐"))

    with patch_session(UTILS_MODULE, session):
        with patch(
            f"{RECOMMEND_MODULE}.get_recommend",
            new=AsyncMock(side_effect=NetworkError("连接超时")),
        ):
            async with app.test_matcher(recommend) as ctx:
                adapter = nonebot.get_adapter(OnebotV11Adapter)
                bot = ctx.create_bot(base=Bot, adapter=adapter)
                ctx.receive_event(bot, event)
                ctx.should_call_send(
                    event,
                    text_msg(event, "在查找用户：TestPlayer taiko模式时 连接超时"),
                    result={"message_id": 1},
                )
