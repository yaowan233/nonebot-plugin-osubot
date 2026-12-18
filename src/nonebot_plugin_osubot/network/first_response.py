from __future__ import annotations

import asyncio
from collections import deque
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from time import monotonic
from urllib.parse import urlsplit

import httpx
from nonebot.log import logger

from .auto_retry import RetryPolicy
from .manager import mirror_network_manager


@dataclass
class _MirrorHealth:
    reliability: float = 0.5
    latency: float | None = None
    forbidden_count: int = 0
    skip_until: float = 0.0
    rate_limited_until: float = 0.0

    def record(self, *, success: bool, latency: float) -> None:
        # Exponential moving averages favour recent observations without
        # permanently penalising a mirror for one temporary outage.
        weight = 0.2
        self.reliability = self.reliability * (1 - weight) + float(success) * weight
        self.latency = latency if self.latency is None else self.latency * (1 - weight) + latency * weight


@dataclass(frozen=True)
class _FetchResult:
    url: str
    response: httpx.Response | None
    latency: float


class MirrorRacer:
    """Return the first healthy mirror response and own all task cleanup."""

    def __init__(
        self,
        client_provider: Callable[[], Awaitable[httpx.AsyncClient]],
        *,
        hedge_delay: float = 0.15,
        clock: Callable[[], float] = monotonic,
        preferred_hosts: Sequence[str] = (),
        fallback_hosts: Sequence[str] = (),
    ):
        self._client_provider = client_provider
        self._hedge_delay = max(0.0, hedge_delay)
        self._clock = clock
        self._preferred_hosts = frozenset(preferred_hosts)
        self._fallback_hosts = frozenset(fallback_hosts)
        self._health: dict[str, _MirrorHealth] = {}

    async def request(self, urls: Sequence[str], *, timeout: float = 10.0) -> httpx.Response | None:
        if not urls:
            return None

        client = await self._client_provider()
        active, deferred = self._ordered_urls(urls)
        # Deferred mirrors are last-resort fallbacks, never parallel probes.
        remaining = deque(active + deferred)
        tasks: set[asyncio.Task[_FetchResult]] = set()
        all_tasks: list[asyncio.Task[_FetchResult]] = []

        def start_next() -> bool:
            # A concurrent list request may have received a 429 since we ranked these mirrors.
            while remaining and (not tasks or len(remaining) > len(deferred)):
                url = remaining.popleft()
                health = self._health.get(self._origin(url))
                if health is None or health.rate_limited_until <= self._clock():
                    break
            else:
                return False
            task = asyncio.create_task(
                self._fetch(client, url, timeout),
                name=f"osubot-mirror-{urlsplit(url).netloc}",
            )
            tasks.add(task)
            all_tasks.append(task)
            return True

        start_next()
        try:
            while tasks:
                done, pending = await asyncio.wait(
                    tasks,
                    timeout=self._hedge_delay if len(remaining) > len(deferred) else None,
                    return_when=asyncio.FIRST_COMPLETED,
                )
                tasks = set(pending)

                if not done:
                    start_next()
                    continue

                for task in done:
                    result = task.result()
                    if result.response is not None and result.response.status_code == 200:
                        return result.response

                # Do not wait for the hedge delay when every active mirror has
                # already failed; start the next fallback immediately.
                if not tasks:
                    start_next()
            return None
        finally:
            for task in all_tasks:
                if not task.done():
                    task.cancel()
            if all_tasks:
                await asyncio.gather(*all_tasks, return_exceptions=True)

    async def _fetch(self, client: httpx.AsyncClient, url: str, timeout: float) -> _FetchResult:
        started_at = self._clock()
        try:
            response = await client.get(url, timeout=timeout)
        except asyncio.CancelledError:
            raise
        except (httpx.HTTPError, ValueError) as error:
            # AnyIO reports an HTTP/2 stream over-release outside httpx's error hierarchy.
            if isinstance(error, ValueError) and str(error) != "semaphore released too many times":
                raise
            logger.debug(f"镜像请求失败: {url} ({error})")
            response = None
        result = _FetchResult(url=url, response=response, latency=max(0.0, self._clock() - started_at))
        # Record denials even if a different mirror wins the race in the same loop iteration.
        self._record(result, success=response is not None and response.status_code == 200)
        return result

    def _ordered_urls(self, urls: Sequence[str]) -> tuple[list[str], list[str]]:
        now = self._clock()
        preferred, active, deferred, fallback = [], [], [], []
        for url in sorted(dict.fromkeys(urls), key=self._rank):
            host = urlsplit(url).hostname
            health = self._health.get(self._origin(url))
            if host in self._fallback_hosts:
                fallback.append(url)
            elif health and health.skip_until > now:
                deferred.append(url)
            elif host in self._preferred_hosts:
                preferred.append(url)
            else:
                active.append(url)
        return preferred + active, deferred + fallback

    def _rank(self, url: str) -> tuple[float, float]:
        health = self._health.get(self._origin(url))
        if health is None:
            return (-0.5, float("inf"))
        return (-health.reliability, health.latency if health.latency is not None else float("inf"))

    def _record(self, result: _FetchResult, *, success: bool) -> None:
        health = self._health.setdefault(self._origin(result.url), _MirrorHealth())
        health.record(success=success, latency=result.latency)
        if result.response is not None and result.response.status_code == 429:
            delay = RetryPolicy.parse_retry_after(result.response.headers.get("Retry-After", ""))
            resume_at = self._clock() + (60 if delay is None else delay)
            health.rate_limited_until = max(health.rate_limited_until, resume_at)
            return
        # One forbidden file can be map-specific. Repeated denials make speculative requests wasteful.
        if result.response is not None and result.response.status_code == 403:
            health.forbidden_count += 1
            if health.forbidden_count >= 2:
                health.skip_until = self._clock() + 60
        else:
            health.forbidden_count = 0
            health.skip_until = 0.0

    @staticmethod
    def _origin(url: str) -> str:
        parsed = urlsplit(url)
        return f"{parsed.scheme}://{parsed.netloc}".casefold()


mirror_racer = MirrorRacer(
    mirror_network_manager.get_client,
    preferred_hosts=("dl.sayobot.cn",),
    fallback_hosts=("catboy.best",),
)


async def get_first_response(urls: list[str], timeout: float = 10.0) -> httpx.Response | None:
    return await mirror_racer.request(urls, timeout=timeout)
