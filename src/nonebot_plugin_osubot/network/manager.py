import httpx
import asyncio
from ..config import Config
from httpx import AsyncClient
from nonebot import get_plugin_config


plugin_config = get_plugin_config(Config)
proxy = plugin_config.osu_proxy


class NetworkManager:
    def __init__(self, *, http2: bool = True):
        self._http2 = http2
        self._client = None
        self._lock = asyncio.Lock()

    async def get_client(self) -> AsyncClient:
        if self._client is None:
            async with self._lock:
                if self._client is None:
                    self._client = AsyncClient(
                        proxy=proxy,
                        http2=self._http2,
                        follow_redirects=True,
                        limits=httpx.Limits(max_keepalive_connections=20, max_connections=100, keepalive_expiry=30),
                        timeout=httpx.Timeout(30.0),
                    )
        return self._client

    async def close(self) -> None:
        async with self._lock:
            client, self._client = self._client, None
        if client is not None:
            await client.aclose()


class ImageNetworkManager(NetworkManager):
    """Retire a stalled pool without interrupting other images already being downloaded."""

    def __init__(self):
        super().__init__()
        self._active: dict[AsyncClient, int] = {}

    async def get(self, url: str) -> httpx.Response:
        client = await self.get_client()
        self._active[client] = self._active.get(client, 0) + 1
        try:
            return await client.get(url, timeout=4.0)
        except (asyncio.CancelledError, httpx.TransportError):
            if self._client is client:
                self._client = None
            raise
        finally:
            self._active[client] -= 1
            if not self._active[client]:
                del self._active[client]
                if client is not self._client:
                    await client.aclose()


network_manager = NetworkManager()
image_network_manager = ImageNetworkManager()
# Mirror races cancel losing requests. Cancelling HTTP/2 setup in httpcore 1.0.9
# can leave the connection's stream semaphore invalid for the next request.
mirror_network_manager = NetworkManager(http2=False)
