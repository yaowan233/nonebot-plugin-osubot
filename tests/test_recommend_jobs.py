from unittest.mock import AsyncMock, patch

import pytest
from httpx import Request, Response


@pytest.mark.parametrize(
    ("mode", "target", "limit"),
    [
        ("osu", None, 50),
        ("1", "综合", 50),
        ("fruits", "普通", 50),
        ("3", "balanced", 50),
        ("2", "peak", 12),
        ("mania", "style", 12),
    ],
)
async def test_recommend_result_limit(app, mode, target, limit):
    from nonebot_plugin_osubot import api

    request = AsyncMock(return_value=Response(200, json={"items": []}))
    with (
        patch.object(api.plugin_config, "osu_recommend_result_limit", 12),
        patch.object(api, "_request_recommend", request),
    ):
        result = await api.get_recommend(992050, mode, target, filters={"min_stars": 4})
    body = request.await_args.kwargs["params"]
    assert body["result_limit"] == limit
    assert body["min_stars"] == 4
    assert result.applied_filters == body


async def test_ctb_recommendation_mods_and_explicit_limit(app):
    from nonebot_plugin_osubot import api

    items = [{"beatmap_id": i, "beatmapset_id": 5, "mods": mod} for i, mod in enumerate(("EZ", "EZDT"), 1)]
    request = AsyncMock(return_value=Response(200, json={"items": items}))
    with patch.object(api, "_request_recommend", request):
        result = await api.get_recommend(992051, "2", filters={"result_limit": 2})
    body = request.await_args.kwargs["params"]
    assert body["result_limit"] == 2
    assert {"EZ", "EZDT"}.issubset(body["mods"])
    assert [item.mod for item in result.recommendations] == [2, 66]


@pytest.mark.asyncio
async def test_background_job_polls_without_resubmitting(app):
    from nonebot_plugin_osubot import api

    client = AsyncMock()
    client.post.return_value = Response(202, json={"job_id": "abc", "status": "queued"})
    client.get.side_effect = [
        Response(200, json={"job_id": "abc", "status": "running"}, request=Request("GET", "http://test/abc")),
        Response(
            200,
            json={"job_id": "abc", "status": "ready", "result": {"items": []}},
            request=Request("GET", "http://test/abc"),
        ),
    ]
    with (
        patch.object(api.network_manager, "get_client", AsyncMock(return_value=client)),
        patch.object(api.asyncio, "sleep", AsyncMock()),
    ):
        result = await api.get_recommend(992001, "mania")
    assert result.recommendations == []
    assert client.post.await_count == 1
    assert client.get.await_count == 2
    assert client.get.call_args.args[0].endswith("/recommend/personal/jobs/abc")


@pytest.mark.asyncio
async def test_failed_job_reports_error_without_restarting(app):
    from nonebot_plugin_osubot import api
    from nonebot_plugin_osubot.exceptions import NetworkError

    client = AsyncMock()
    client.post.return_value = Response(202, json={"job_id": "abc", "status": "failed", "error": "后台准备失败"})
    with (
        patch.object(api.network_manager, "get_client", AsyncMock(return_value=client)),
        pytest.raises(NetworkError, match="后台准备失败"),
    ):
        await api.get_recommend(992002, "mania")
    assert client.post.await_count == 1
    client.get.assert_not_awaited()
