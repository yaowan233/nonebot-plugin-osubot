import asyncio
from unittest.mock import AsyncMock

import httpx
import pytest


def _response(status_code: int, *, headers: dict[str, str] | None = None) -> httpx.Response:
    return httpx.Response(
        status_code,
        headers=headers,
        request=httpx.Request("GET", "https://osu.ppy.sh/api/v2/test"),
    )


@pytest.mark.asyncio
async def test_foreground_request_is_not_blocked_by_background_work():
    from nonebot_plugin_osubot.network.scheduler import (
        OsuApiScheduler,
        RequestPriority,
        osu_api_priority,
    )

    scheduler = OsuApiScheduler(
        max_concurrency=2,
        foreground_rate=10_000,
        background_rate=10_000,
    )
    background_started = asyncio.Event()
    release_background = asyncio.Event()

    async def background_operation():
        background_started.set()
        await release_background.wait()
        return _response(200)

    async def foreground_operation():
        return _response(204)

    try:
        with osu_api_priority(RequestPriority.BACKGROUND):
            background = asyncio.create_task(scheduler.request(background_operation))
        await background_started.wait()

        foreground = await asyncio.wait_for(scheduler.request(foreground_operation), timeout=0.5)
        assert foreground.status_code == 204
        assert not background.done()

        release_background.set()
        assert (await background).status_code == 200
        assert scheduler.snapshot().completed == 2
    finally:
        release_background.set()
        await scheduler.close()


@pytest.mark.asyncio
async def test_cancelled_caller_releases_the_only_foreground_slot():
    from nonebot_plugin_osubot.network.scheduler import OsuApiScheduler

    scheduler = OsuApiScheduler(max_concurrency=2, foreground_rate=10_000)
    started = asyncio.Event()
    stopped = asyncio.Event()

    async def blocked():
        started.set()
        try:
            await asyncio.Event().wait()
        finally:
            stopped.set()

    async def next_request():
        return _response(200)

    try:
        caller = asyncio.create_task(scheduler.request(blocked))
        await asyncio.wait_for(started.wait(), timeout=1)
        caller.cancel()
        with pytest.raises(asyncio.CancelledError):
            await caller
        await asyncio.wait_for(stopped.wait(), timeout=0.5)
        assert (await asyncio.wait_for(scheduler.request(next_request), timeout=0.5)).status_code == 200
        assert scheduler.snapshot().in_flight == 0
        assert scheduler.snapshot().completed == 1
    finally:
        await scheduler.close()


@pytest.mark.asyncio
async def test_cancelled_query_does_not_continue_retrying():
    from nonebot_plugin_osubot.network.scheduler import OsuApiScheduler

    backoff = asyncio.Event()
    stopped = asyncio.Event()
    calls = 0

    async def sleep(_delay):
        backoff.set()
        try:
            await asyncio.Event().wait()
        finally:
            stopped.set()

    async def unavailable():
        nonlocal calls
        calls += 1
        return _response(503)

    scheduler = OsuApiScheduler(max_concurrency=2, sleep=sleep)
    try:
        task = asyncio.create_task(scheduler.request(unavailable))
        await asyncio.wait_for(backoff.wait(), timeout=1)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        await asyncio.wait_for(stopped.wait(), timeout=0.5)
        assert calls == 1
    finally:
        await scheduler.close()


@pytest.mark.asyncio
async def test_cancelled_operation_does_not_cancel_its_caller_or_kill_the_worker():
    from nonebot_plugin_osubot.network.scheduler import OsuApiScheduler

    scheduler = OsuApiScheduler(max_concurrency=2, foreground_rate=10_000)
    workers = []

    async def cancelled():
        workers.extend(scheduler._workers)
        raise asyncio.CancelledError

    async def next_request():
        return _response(200)

    try:
        with pytest.raises(httpx.RequestError):
            await scheduler.request(cancelled)
        assert (await asyncio.wait_for(scheduler.request(next_request), timeout=0.5)).status_code == 200
        assert scheduler._workers == workers
        assert scheduler.snapshot().failed == 1
    finally:
        await scheduler.close()


@pytest.mark.asyncio
async def test_scheduler_retries_429_and_5xx_but_not_404():
    from nonebot_plugin_osubot.network.scheduler import OsuApiScheduler

    delays = []

    async def fake_sleep(delay: float):
        delays.append(delay)

    scheduler = OsuApiScheduler(
        max_concurrency=2,
        foreground_rate=100_000,
        background_rate=100_000,
        max_retries=3,
        retry_base_delay=0.5,
        sleep=fake_sleep,
    )
    responses = [
        _response(429, headers={"Retry-After": "2"}),
        _response(503),
        _response(200),
    ]
    calls = 0

    async def eventually_succeeds():
        nonlocal calls
        response = responses[calls]
        calls += 1
        return response

    not_found_calls = 0

    async def not_found():
        nonlocal not_found_calls
        not_found_calls += 1
        return _response(404)

    try:
        assert (await scheduler.request(eventually_succeeds)).status_code == 200
        assert (await scheduler.request(not_found)).status_code == 404
        assert calls == 3
        assert not_found_calls == 1
        assert any(delay == pytest.approx(2.0, abs=0.01) for delay in delays)
        assert 1.0 in delays
        snapshot = scheduler.snapshot()
        assert snapshot.retried == 2
        assert snapshot.rate_limited == 1
    finally:
        await scheduler.close()


@pytest.mark.asyncio
async def test_scheduler_retries_transport_errors_and_then_propagates():
    from nonebot_plugin_osubot.network.scheduler import OsuApiScheduler

    async def fake_sleep(_delay: float):
        return None

    scheduler = OsuApiScheduler(
        max_concurrency=2,
        foreground_rate=100_000,
        background_rate=100_000,
        max_retries=2,
        sleep=fake_sleep,
    )
    calls = 0

    async def unavailable():
        nonlocal calls
        calls += 1
        raise httpx.ConnectError("offline")

    try:
        with pytest.raises(httpx.ConnectError, match="offline"):
            await scheduler.request(unavailable)
        assert calls == 3
        assert scheduler.snapshot().failed == 1
        assert scheduler.snapshot().retried == 2
    finally:
        await scheduler.close()


@pytest.mark.asyncio
async def test_background_queue_is_bounded():
    from nonebot_plugin_osubot.network.scheduler import ApiQueueFull, OsuApiScheduler, RequestPriority

    scheduler = OsuApiScheduler(
        max_concurrency=2,
        foreground_rate=10_000,
        background_rate=10_000,
        queue_size=1,
    )
    started = asyncio.Event()
    release = asyncio.Event()

    async def blocked():
        started.set()
        await release.wait()
        return _response(200)

    async def queued():
        return _response(200)

    first = asyncio.create_task(scheduler.request(blocked, priority=RequestPriority.BACKGROUND))
    second = None
    try:
        await started.wait()
        second = asyncio.create_task(scheduler.request(queued, priority=RequestPriority.BACKGROUND))
        while scheduler.snapshot().background_queued < 1:
            await asyncio.sleep(0)

        with pytest.raises(ApiQueueFull, match="background queue"):
            await scheduler.request(queued, priority=RequestPriority.BACKGROUND)
    finally:
        release.set()
        await first
        if second is not None:
            await second
        await scheduler.close()


@pytest.mark.asyncio
async def test_safe_async_get_schedules_only_official_api_requests(monkeypatch):
    import nonebot_plugin_osubot.api as api

    scheduled = []
    direct = []

    async def schedule(operation):
        scheduled.append(True)
        return _response(200)

    async def direct_get(url, headers=None, params=None):
        direct.append(url)
        return _response(200)

    monkeypatch.setattr(api.osu_api_scheduler, "request", schedule)
    monkeypatch.setattr(api, "_direct_async_get", direct_get)

    await api.safe_async_get("https://osu.ppy.sh/api/v2/users/2")
    await api.safe_async_get("https://osekai.net/medals/api/public/get_medal.php")

    assert scheduled == [True]
    assert direct == ["https://osekai.net/medals/api/public/get_medal.php"]


@pytest.fixture
def startup_api(monkeypatch):
    from nonebot_plugin_osubot import api

    monkeypatch.setattr(api, "client_id", 1)
    monkeypatch.setattr(api, "key", "test")
    monkeypatch.setattr(api, "cache", {})
    monkeypatch.setattr(api, "_auth_warmup", None)
    monkeypatch.setattr(api, "_token_lock", asyncio.Lock())
    return api


async def test_startup_auth_is_nonblocking_and_shared_with_first_queries(monkeypatch, startup_api):
    import nonebot_plugin_osubot as plugin
    from nonebot_plugin_osubot import pp
    from nonebot_plugin_osubot.draw import svg_render

    api = startup_api
    monkeypatch.setattr(pp, "warm_up_pp_calculator", AsyncMock())
    monkeypatch.setattr(svg_render, "warm_up_native_renderer", AsyncMock())
    started = asyncio.Event()
    release = asyncio.Event()

    async def renew():
        started.set()
        await release.wait()
        api.cache["token"] = "ready"

    refresh = AsyncMock(side_effect=renew)
    monkeypatch.setattr(api, "renew_token", refresh)
    try:
        await asyncio.wait_for(plugin._warm_up_resources(), timeout=0.5)
        await asyncio.wait_for(started.wait(), timeout=0.5)
        warmup = api._auth_warmup
        api.start_osu_api_warmup()
        assert api._auth_warmup is warmup
        queries = [asyncio.create_task(api.get_headers()) for _ in range(3)]
        await asyncio.sleep(0)
    finally:
        release.set()
    headers = await asyncio.gather(*queries)
    await warmup
    assert all(h["Authorization"] == "Bearer ready" for h in headers)
    assert (await api.get_headers())["Authorization"] == "Bearer ready"
    refresh.assert_awaited_once()


@pytest.mark.parametrize(
    ("client", "key", "cache"), [(None, "test", {}), (1, None, {}), (1, "test", {"token": "ready"})]
)
async def test_startup_auth_skips_missing_credentials_and_cached_tokens(monkeypatch, client, key, cache):
    from nonebot_plugin_osubot import api

    monkeypatch.setattr(api, "client_id", client)
    monkeypatch.setattr(api, "key", key)
    monkeypatch.setattr(api, "cache", cache)
    monkeypatch.setattr(api, "_auth_warmup", None)
    api.start_osu_api_warmup()
    assert api._auth_warmup is None


@pytest.mark.parametrize("stall", [False, True])
async def test_startup_auth_failure_releases_lock_for_normal_retry(monkeypatch, startup_api, stall):
    api = startup_api
    monkeypatch.setattr(api, "_AUTH_WARMUP_TIMEOUT", 0.05)

    async def fail():
        if stall:
            await asyncio.Event().wait()
        raise httpx.ConnectError("offline")

    monkeypatch.setattr(api, "renew_token", fail)
    api.start_osu_api_warmup()
    await asyncio.wait_for(api._auth_warmup, timeout=0.5)
    assert not api.cache

    async def retry():
        api.cache["token"] = "retry"

    monkeypatch.setattr(api, "renew_token", retry)
    headers = await asyncio.wait_for(api.get_headers(), timeout=0.5)
    assert headers["Authorization"] == "Bearer retry"


async def test_shutdown_cancels_inflight_startup_auth(monkeypatch, startup_api):
    api = startup_api
    started = asyncio.Event()

    async def stalled():
        started.set()
        await asyncio.Event().wait()

    monkeypatch.setattr(api, "renew_token", stalled)
    for pool in (api.osu_api_scheduler, api.network_manager, api.image_network_manager, api.mirror_network_manager):
        monkeypatch.setattr(pool, "close", AsyncMock())
    api.start_osu_api_warmup()
    await asyncio.wait_for(started.wait(), timeout=0.5)
    task = api._auth_warmup
    await asyncio.wait_for(api.close_osu_api_network(), timeout=0.5)
    assert task.cancelled()
    assert api._auth_warmup is None
    assert not api._token_lock.locked()


@pytest.mark.asyncio
async def test_concurrent_header_requests_share_one_token_refresh(monkeypatch):
    import nonebot_plugin_osubot.api as api

    calls = 0
    api.cache.clear()

    async def renew():
        nonlocal calls
        calls += 1
        await asyncio.sleep(0.01)
        api.cache["token"] = "shared-token"

    monkeypatch.setattr(api, "renew_token", renew)
    try:
        headers = await asyncio.gather(*(api.get_headers() for _ in range(10)))
    finally:
        api.cache.clear()

    assert calls == 1
    assert {item["Authorization"] for item in headers} == {"Bearer shared-token"}


@pytest.mark.asyncio
async def test_shared_client_negotiates_http2_with_http1_fallback(monkeypatch):
    from unittest.mock import Mock
    from nonebot_plugin_osubot.network import manager

    create = Mock()
    monkeypatch.setattr(manager, "AsyncClient", create)
    network = manager.NetworkManager()
    first, second = await asyncio.gather(network.get_client(), network.get_client())
    assert first is second
    create.assert_called_once()
    assert create.call_args.kwargs["http2"] is True
    assert create.call_args.kwargs.get("http1", True)


@pytest.mark.asyncio
async def test_official_json_read_has_shorter_timeout_than_file_downloads(monkeypatch):
    from unittest.mock import AsyncMock
    from nonebot_plugin_osubot import api

    async def schedule(operation):
        return await operation()

    client = AsyncMock()
    monkeypatch.setattr(api.network_manager, "get_client", AsyncMock(return_value=client))
    monkeypatch.setattr(api.osu_api_scheduler, "request", schedule)
    await api.safe_async_get("https://osu.ppy.sh/api/v2/beatmaps/1")
    assert client.get.await_args.kwargs["timeout"] == 8.0


@pytest.mark.asyncio
@pytest.mark.parametrize("cancel", [True, False])
async def test_stalled_image_pool_recovers_without_closing_other_downloads(monkeypatch, cancel):
    from unittest.mock import AsyncMock, Mock
    from nonebot_plugin_osubot.network import manager

    started = asyncio.Event()
    waiting = asyncio.Event()
    release = asyncio.Event()

    async def get(url, **kwargs):
        if url == "normal":
            started.set()
            await release.wait()
            return "complete"
        if cancel:
            waiting.set()
            await asyncio.Event().wait()
        raise httpx.ReadTimeout("image stalled")

    old = AsyncMock()
    old.get.side_effect = get
    fresh = AsyncMock()
    fresh.get.return_value = "recovered"
    monkeypatch.setattr(manager, "AsyncClient", Mock(side_effect=[old, fresh]))
    pool = manager.ImageNetworkManager()
    normal = asyncio.create_task(pool.get("normal"))
    await asyncio.wait_for(started.wait(), 1)
    stalled = asyncio.create_task(pool.get("stalled"))
    if cancel:
        await asyncio.wait_for(waiting.wait(), 1)
        stalled.cancel()
    with pytest.raises(asyncio.CancelledError if cancel else httpx.ReadTimeout):
        await stalled
    assert await pool.get("next") == "recovered"
    old.aclose.assert_not_awaited()
    release.set()
    assert await normal == "complete"
    old.aclose.assert_awaited_once()
    await pool.close()
    fresh.aclose.assert_awaited_once()
