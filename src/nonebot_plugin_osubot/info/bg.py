import asyncio
from contextlib import asynccontextmanager
from dataclasses import dataclass
from io import BytesIO
from typing import Union

from PIL import Image, UnidentifiedImageError

from ..api import osu_api, get_map_bg
from ..exceptions import NetworkError
from ..file import re_map, map_path, download_osu


@dataclass
class BackgroundPrefetch:
    task: asyncio.Task[BytesIO | None]
    claimed: bool = False


@asynccontextmanager
async def prefetch_background(mapid: int, setid: int):
    """On a cold map, start ID-based mirrors while the caller validates the .osu file."""
    if (map_path / str(setid) / f"{mapid}.osu").exists():
        yield None
        return
    prefetch = BackgroundPrefetch(asyncio.create_task(get_map_bg(mapid, setid, None)))
    try:
        yield prefetch
    finally:
        if not prefetch.claimed:
            prefetch.task.cancel()
            await asyncio.gather(prefetch.task, return_exceptions=True)


async def _background_bytes(mapid, setid, cover, prefetch):
    if prefetch is None:
        return await get_map_bg(mapid, setid, cover)
    early = prefetch.task
    if early.done() and early.exception() is None and early.result():
        return early.result()

    # The third mirror needs the filename from the now-validated beatmap.
    named = asyncio.create_task(get_map_bg(mapid, setid, cover, named_only=True))
    # A score may already have returned the CDN cover while we finish caching the original.
    prefetch.claimed = True
    try:
        for result in asyncio.as_completed((early, named)):
            try:
                data = await result
            except Exception:
                continue
            if data:
                return data
        return None
    finally:
        early.cancel()
        named.cancel()
        await asyncio.gather(early, named, return_exceptions=True)


async def get_bg(mapid: Union[str, int], setid: int = None, prefetch: BackgroundPrefetch | None = None) -> Image.Image:
    if not setid:
        info = await osu_api("map", map_id=mapid)
        setid: int = info["beatmapset_id"]
    set_path = map_path / str(setid)
    if not set_path.exists():
        set_path.mkdir(parents=True, exist_ok=True)
    osu = map_path / str(setid) / f"{mapid}.osu"
    if not osu.exists():
        await download_osu(setid, mapid)
    revision = osu.stat().st_mtime_ns
    cover = re_map(osu)
    cover_path = map_path / str(setid) / cover
    # Backgrounds are immutable for a beatmap revision. Keep them indefinitely
    # on the hot path, but refresh when checksum validation replaced the .osu
    # file with a newer revision.
    if cover_path.exists() and cover_path.stat().st_mtime_ns < revision:
        cover_path.unlink()
    if not cover_path.exists():
        if bg := await _background_bytes(mapid, setid, cover, prefetch):
            if not osu.exists() or osu.stat().st_mtime_ns != revision:
                raise NetworkError("谱面已更新，跳过旧背景")
            with open(cover_path, "wb") as f:
                f.write(bg.getvalue())
        else:
            raise NetworkError("暂时无法下载背景图片＞︿＜")
    try:
        img = Image.open(cover_path).convert("RGBA")
    except (UnidentifiedImageError, FileNotFoundError):
        if cover_path.exists():
            cover_path.unlink()
        raise NetworkError("暂时无法下载背景图片＞︿＜")
    return img
