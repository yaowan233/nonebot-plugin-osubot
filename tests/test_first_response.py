import asyncio

import httpx
import pytest


def _response(status_code: int, url: str) -> httpx.Response:
    return httpx.Response(status_code, request=httpx.Request("GET", url), content=str(status_code).encode())


@pytest.mark.asyncio
async def test_mirror_racer_cancels_and_awaits_losing_requests(after_nonebot_init):
    from nonebot_plugin_osubot.network.first_response import MirrorRacer

    slow_url = "https://slow.example/map"
    fast_url = "https://fast.example/map"

    class FakeClient:
        def __init__(self):
            self.slow_started = asyncio.Event()
            self.slow_cancelled = asyncio.Event()

        async def get(self, url: str, *, timeout: float):
            assert timeout == 3.0
            if url == fast_url:
                return _response(200, url)
            self.slow_started.set()
            try:
                await asyncio.Event().wait()
            except asyncio.CancelledError:
                self.slow_cancelled.set()
                raise

    client = FakeClient()
    provider_calls = 0

    async def get_client():
        nonlocal provider_calls
        provider_calls += 1
        return client

    racer = MirrorRacer(get_client, hedge_delay=0)
    response = await racer.request([slow_url, fast_url], timeout=3.0)

    assert response is not None
    assert response.request.url == fast_url
    assert client.slow_started.is_set()
    assert client.slow_cancelled.is_set()
    assert provider_calls == 1


@pytest.mark.asyncio
async def test_mirror_racer_learns_to_try_recently_healthy_origin_first(after_nonebot_init):
    from nonebot_plugin_osubot.network.first_response import MirrorRacer

    bad_url = "https://bad.example/map"
    good_url = "https://good.example/map"

    class FakeClient:
        def __init__(self):
            self.calls: list[str] = []

        async def get(self, url: str, *, timeout: float):
            self.calls.append(url)
            return _response(503 if url == bad_url else 200, url)

    client = FakeClient()

    async def get_client():
        return client

    racer = MirrorRacer(get_client, hedge_delay=1)
    first = await racer.request([bad_url, good_url])
    assert first is not None
    assert client.calls == [bad_url, good_url]

    client.calls.clear()
    second = await racer.request([bad_url, good_url])

    assert second is not None
    assert second.request.url == good_url
    assert client.calls == [good_url]


@pytest.mark.asyncio
async def test_mirror_racer_continues_after_http_error(after_nonebot_init):
    from nonebot_plugin_osubot.network.first_response import MirrorRacer

    failed_url = "https://failed.example/map"
    healthy_url = "https://healthy.example/map"

    class FakeClient:
        async def get(self, url: str, *, timeout: float):
            if url == failed_url:
                raise httpx.ConnectError("offline", request=httpx.Request("GET", url))
            return _response(200, url)

    async def get_client():
        return FakeClient()

    response = await MirrorRacer(get_client, hedge_delay=1).request([failed_url, healthy_url])

    assert response is not None
    assert response.request.url == healthy_url


@pytest.mark.asyncio
async def test_mirror_pool_is_reused_without_http2_and_closed_at_shutdown(monkeypatch):
    from unittest.mock import AsyncMock, Mock
    from nonebot_plugin_osubot import api
    from nonebot_plugin_osubot.network import manager
    from nonebot_plugin_osubot.network.first_response import mirror_racer

    main_client = AsyncMock()
    downloads = AsyncMock()
    url = "https://mirror.example/map"
    downloads.get.return_value = _response(200, url)
    create = Mock(return_value=downloads)
    monkeypatch.setattr(manager, "AsyncClient", create)
    monkeypatch.setattr(manager.network_manager, "_client", main_client)
    monkeypatch.setattr(manager.mirror_network_manager, "_client", None)
    monkeypatch.setattr(manager.image_network_manager, "close", AsyncMock())
    monkeypatch.setattr(api.osu_api_scheduler, "close", AsyncMock())
    monkeypatch.setattr(mirror_racer, "_health", {})

    try:
        for _ in range(2):
            await api.get_first_response([url])
    finally:
        await api.close_osu_api_network()

    main_client.get.assert_not_awaited()
    create.assert_called_once()
    assert create.call_args.kwargs["http2"] is False
    assert downloads.get.await_count == 2
    downloads.aclose.assert_awaited_once()


@pytest.mark.asyncio
async def test_mirror_racer_falls_back_on_semaphore_over_release(monkeypatch, tmp_path):
    from unittest.mock import AsyncMock
    from nonebot_plugin_osubot import file
    from nonebot_plugin_osubot.network.first_response import mirror_racer

    monkeypatch.setattr(file, "map_path", tmp_path)
    monkeypatch.setattr(mirror_racer, "_health", {})
    attempted = []

    async def transport(request: httpx.Request):
        attempted.append(request.url.host)
        if request.url.host == "osu.ppy.sh":
            raise ValueError("semaphore released too many times")
        return httpx.Response(200, content=b"osu file format v14")

    async with httpx.AsyncClient(transport=httpx.MockTransport(transport)) as client:
        monkeypatch.setattr(mirror_racer, "_client_provider", AsyncMock(return_value=client))
        path = await file.ensure_osu_file(123, 456)

    assert attempted == ["osu.ppy.sh", "osu.direct"]
    assert path.read_bytes() == b"osu file format v14"


@pytest.mark.asyncio
async def test_mirror_racer_propagates_unrelated_value_errors(mirror_client):
    from nonebot_plugin_osubot.network.first_response import get_first_response

    mirror_client.get.side_effect = ValueError("invalid request")
    with pytest.raises(ValueError, match="invalid request"):
        await get_first_response(["https://mirror.example/map"])


@pytest.mark.asyncio
async def test_cancelling_mirror_race_cleans_up_every_request(after_nonebot_init):
    from nonebot_plugin_osubot.network.first_response import MirrorRacer

    class BlockingClient:
        def __init__(self):
            self.started = 0
            self.all_started = asyncio.Event()
            self.cancelled = 0

        async def get(self, url: str, *, timeout: float):
            self.started += 1
            if self.started == 2:
                self.all_started.set()
            try:
                await asyncio.Event().wait()
            except asyncio.CancelledError:
                self.cancelled += 1
                raise

    client = BlockingClient()

    async def get_client():
        return client

    task = asyncio.create_task(
        MirrorRacer(get_client, hedge_delay=0).request(["https://one.example/map", "https://two.example/map"])
    )
    await asyncio.wait_for(client.all_started.wait(), timeout=1)
    task.cancel()

    with pytest.raises(asyncio.CancelledError):
        await task

    assert client.cancelled == 2


@pytest.mark.asyncio
async def test_repeated_403_stops_redundant_mirror_probes_temporarily(after_nonebot_init):
    from nonebot_plugin_osubot.network.first_response import MirrorRacer

    now = 10.0
    denied = "https://denied.example"
    good = "https://other.example/2"
    calls = []

    class FakeClient:
        async def get(self, url, *, timeout):
            calls.append(url)
            if url.endswith("/missing"):
                return _response(404, url)
            if url.startswith(denied):
                return _response(403, url)
            await asyncio.sleep(0.01)
            return _response(200, url)

    async def get_client():
        return FakeClient()

    racer = MirrorRacer(get_client, hedge_delay=0, clock=lambda: now)
    for index in (1, 2):
        assert await racer.request([f"{denied}/{index}"]) is None
    calls.clear()
    assert (await racer.request([f"{denied}/3", good])).status_code == 200
    assert calls == [good]

    # A single required origin remains usable. Alternate mirrors can be probed again later.
    assert await racer.request([f"{denied}/4"]) is None
    assert calls[-1] == f"{denied}/4"
    # If every healthy mirror fails, keep the last fallback available.
    missing = "https://other.example/missing"
    assert await racer.request([f"{denied}/other", missing]) is None
    assert calls[-2:] == [missing, f"{denied}/other"]
    now += 61
    assert (await racer.request([f"{denied}/5", good])).status_code == 200
    assert f"{denied}/5" in calls


@pytest.mark.asyncio
@pytest.mark.parametrize(("retry", "seconds"), [("12", 12), ("", 60), ("invalid", 60)])
async def test_rate_limited_mirror_stays_paused_across_map_downloads(after_nonebot_init, retry, seconds):
    from nonebot_plugin_osubot.network.first_response import MirrorRacer

    now = 100.0
    calls = []
    limited = "https://busy.example"
    good = "https://other.example/2"

    class FakeClient:
        async def get(self, url, *, timeout):
            calls.append(url)
            if len(calls) == 1:
                return httpx.Response(429, headers={"Retry-After": retry})
            return _response(200, url)

    async def client():
        return FakeClient()

    racer = MirrorRacer(client, clock=lambda: now)
    assert await racer.request([f"{limited}/1"]) is None
    now += seconds - 1
    assert await racer.request([f"{limited}/2"]) is None
    assert (await racer.request([f"{limited}/2", good])).request.url == good
    assert calls == [f"{limited}/1", good]
    now += 1
    assert (await racer.request([f"{limited}/3"])).status_code == 200


@pytest.fixture
def mirror_client(after_nonebot_init, monkeypatch):
    from unittest.mock import AsyncMock

    from nonebot_plugin_osubot.network.first_response import mirror_racer

    client = AsyncMock()
    monkeypatch.setattr(mirror_racer, "_client_provider", AsyncMock(return_value=client))
    monkeypatch.setattr(mirror_racer, "_health", {})
    return client


@pytest.mark.asyncio
async def test_named_background_prefers_sayobot_even_after_fast_map_download(mirror_client):
    from nonebot_plugin_osubot.api import get_map_bg
    from nonebot_plugin_osubot.network.first_response import get_first_response

    mirror_client.get.return_value = httpx.Response(200, content=b"image")
    await get_first_response(["https://osu.direct/api/osu/2"])
    mirror_client.get.reset_mock()

    result = await get_map_bg(2, 1, "bg #1.jpg")

    assert result.getvalue() == b"image"
    mirror_client.get.assert_awaited_once_with("https://dl.sayobot.cn/beatmaps/files/1/bg%20%231.jpg", timeout=10.0)


@pytest.mark.asyncio
async def test_id_prefetch_uses_osu_direct_without_racing_catboy(mirror_client, monkeypatch):
    from nonebot_plugin_osubot.api import get_map_bg
    from nonebot_plugin_osubot.network.first_response import mirror_racer

    async def download(url, *, timeout):
        await asyncio.sleep(0.01)
        return _response(200, url)

    monkeypatch.setattr(mirror_racer, "_hedge_delay", 0)
    mirror_client.get.side_effect = download
    assert await get_map_bg(2, 1, None)
    mirror_client.get.assert_awaited_once_with("https://osu.direct/api/media/background/2", timeout=10.0)


@pytest.mark.asyncio
async def test_background_falls_back_in_order_and_obeys_retry_after(mirror_client):
    from nonebot_plugin_osubot.api import get_map_bg

    mirror_client.get.side_effect = [
        httpx.Response(429, headers={"Retry-After": "60"}),
        httpx.Response(404),
        httpx.Response(200, content=b"fallback"),
        httpx.Response(200, content=b"direct"),
    ]
    assert (await get_map_bg(2, 1, "bg.jpg")).getvalue() == b"fallback"
    assert (await get_map_bg(3, 1, "bg.jpg")).getvalue() == b"direct"
    assert [call.args[0] for call in mirror_client.get.await_args_list] == [
        "https://dl.sayobot.cn/beatmaps/files/1/bg.jpg",
        "https://osu.direct/api/media/background/2",
        "https://catboy.best/preview/background/2",
        "https://osu.direct/api/media/background/3",
    ]
